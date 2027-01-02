"""Case studies: DRIT applied to public postmortems (GitLab 2017, Facebook 2021, Atlassian 2022).

Each definition in experiments/case_studies/<id>.json holds
  application   an ApplicationIn payload (the same one tools/register_case_studies.py sends to the running stack)
  provenance    one entry per modelled value: {"source", "quote_or_section"} for documented facts and/or
                {"assumption"} for values the postmortem does not give
  time_points   moments from the postmortem expressed as DRIT state changes (existing simulator scenarios, attribute
                changes, recovery points, strategy parameters) on top of the registered (T0) state
  comparison    questions with the postmortem's answer and selectors into DRIT's results; every selector carries the
                expected value, so the narrative cannot silently drift from what DRIT computes
  gaps          documented failure factors DRIT has no (or only a partial) check for

Like the H7 applications (experiment_apps.py), each application is registered in a private in-memory database with
the normal registration code path; nothing is written to the product database. These are models built from public
postmortems, not the companies' real infrastructure.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from datetime import timedelta
from pathlib import Path

from .engine.depanalysis import impact_of
from .engine.graph import failure_impact, side_failures
from .engine.optimizer import DEFAULT_STRATEGIES, latency_factor
from .engine.pipeline import evaluate_state
from .engine.simulator import apply_scenario, resolve_params
from .engine.state import AppState, BackupInfo
from .engine.util import sha256_hex
from .experiment_apps import build_state
from .schemas import ApplicationIn

CASE_DIR = Path(__file__).resolve().parents[2] / "experiments" / "case_studies"
CASE_IDS = ("gitlab_2017", "facebook_2021", "atlassian_2022")
ROLES = ("timeline", "variant", "sensitivity")
OPS = ("scenario", "set_attributes", "set_recovery_points", "set_strategy_params")
ANALYSES = ("impact", "rto_break_even")
NOTICE = ("SIMULATION on models built from public postmortems. They are not the companies' real infrastructure and "
          "this work is not affiliated with GitLab, Facebook/Meta or Atlassian. Values marked as assumptions are not from "
          "the sources. DRIT's numbers are predictions of its own model, not measurements.")
FIRST_SYNTHETIC_BACKUP_ID = 1001


class CaseError(ValueError):
    pass


# ---------------------------------------------------------------------------- definitions and provenance


def provenance_paths(app: dict) -> list[str]:
    """Every modelled value of an ApplicationIn payload that needs a provenance entry (labels excluded)."""
    out = []
    for side in ("primary", "recovery"):
        e = app[side]
        out += [f"{side}.{k}" for k in ("provider", "region", "account_reference") if k in e]
        out += [f"{side}.attributes.{k}" for k in (e.get("attributes") or {})]
    for k, v in app["policy"].items():
        out += [f"policy.pricing.{p}" for p in v] if k == "pricing" else [f"policy.{k}"]
    for c in app["components"]:
        base = f"components.{c['key']}"
        out.append(base)
        out += [f"{base}.{k}" for k in ("type", "required_config", "recovery_vcpu", "data_size_gb") if k in c]
        for side in ("primary_attributes", "recovery_attributes"):
            out += [f"{base}.{side}.{k}" for k in (c.get(side) or {})]
    out += [f"dependencies.{d['source']}->{d['target']}" for d in app.get("dependencies", [])]
    if app.get("strategies") is None:
        out.append("strategies")  # the DRIT default strategy set is itself a modelling assumption
    for s in app.get("strategies") or []:
        out.append(f"strategies.{s['type']}")
        out += [f"strategies.{s['type']}.params.{k}" for k in (s.get("params") or {})]
    out += [k for k in ("create_initial_backups", "initial_backup_age_min") if k in app]
    return out


def provenance_problems(p, sources: list[str], where: str) -> list[str]:
    """A provenance entry cites a listed source with a quote/section, states an assumption, or both."""
    if not isinstance(p, dict):
        return [f"{where}: provenance missing"]
    cited = bool(p.get("source")) and bool(str(p.get("quote_or_section", "")).strip())
    assumed = bool(str(p.get("assumption", "")).strip())
    probs = []
    if not (cited or assumed):
        probs.append(f"{where}: provenance needs source + quote_or_section, or assumption")
    if p.get("source") and p["source"] not in sources:
        probs.append(f"{where}: source {p['source']} is not one of the case's sources")
    if p.get("source") and not cited:
        probs.append(f"{where}: source without quote_or_section")
    return probs


def definition_problems(d: dict) -> list[str]:
    probs: list[str] = []
    if not d.get("experiment_only"):
        probs.append("experiment_only must be true")
    sources = d.get("sources") or []
    if not sources or not all(str(s).startswith("https://") for s in sources):
        probs.append("sources must be a non-empty list of https URLs")
    app = d.get("application") or {}
    try:
        ApplicationIn.model_validate(app)
    except Exception as e:  # pydantic.ValidationError
        return probs + [f"application is not a valid ApplicationIn payload: {e}"]
    for s in sources:
        if s not in app.get("description", ""):
            probs.append(f"application.description must name the source {s}")
    prov = d.get("provenance") or {}
    for path in provenance_paths(app):
        probs += provenance_problems(prov.get(path), sources, f"provenance[{path}]")
    ids: list[str] = []
    for tp in d.get("time_points") or []:
        w = f"time_points[{tp.get('id')}]"
        if tp.get("role") not in ROLES:
            probs.append(f"{w}: role must be one of {ROLES}")
        if tp.get("based_on") is not None and tp["based_on"] not in ids:
            probs.append(f"{w}: based_on must name an earlier time point")
        probs += provenance_problems(tp.get("provenance"), sources, w)
        for i, ch in enumerate(tp.get("state_changes") or []):
            if ch.get("op") not in OPS:
                probs.append(f"{w}.state_changes[{i}]: op must be one of {OPS}")
            probs += provenance_problems(ch.get("provenance"), sources, f"{w}.state_changes[{i}]")
        for i, an in enumerate(tp.get("analyses") or []):
            if an.get("type") not in ANALYSES:
                probs.append(f"{w}.analyses[{i}]: type must be one of {ANALYSES}")
            probs += provenance_problems(an.get("provenance"), sources, f"{w}.analyses[{i}]")
        ids.append(tp.get("id"))
    if len(ids) != len(set(ids)) or not ids or ids[0] != "T0" or d["time_points"][0].get("state_changes"):
        probs.append("time point ids must be unique and the first one must be T0 (the registered state, no changes)")
    for i, row in enumerate(d.get("comparison") or []):
        if row.get("source") not in sources:
            probs.append(f"comparison[{i}]: source must be one of the case's sources")
        for sel in row.get("drit") or []:
            if sel.get("tp") not in ids:
                probs.append(f"comparison[{i}]: unknown time point {sel.get('tp')}")
    for i, g in enumerate(d.get("gaps") or []):
        if g.get("source") not in sources or g.get("coverage") not in ("none", "partial"):
            probs.append(f"gaps[{i}]: needs one of the case's sources and coverage none|partial")
    return probs


def load_case(case_id: str, directory: Path = CASE_DIR) -> dict:
    p = Path(directory) / f"{case_id}.json"
    raw = p.read_bytes()
    d = json.loads(raw.decode("utf-8"))
    probs = definition_problems(d)
    if probs:
        raise CaseError(f"{p.name}: " + "; ".join(probs))
    return {**d, "file": p.name, "sha256": hashlib.sha256(raw).hexdigest()}


def load_cases(directory: Path = CASE_DIR) -> list[dict]:
    return [load_case(c, directory) for c in CASE_IDS]


def assumptions_of(d: dict) -> list[dict]:
    """Every value that rests (partly) on an assumption, with the reason."""
    out = [{"what": k, "assumption": v["assumption"]} for k, v in d["provenance"].items() if v.get("assumption")]
    for tp in d["time_points"]:
        if tp["provenance"].get("assumption"):
            out.append({"what": f"time point {tp['id']}", "assumption": tp["provenance"]["assumption"]})
        for i, ch in enumerate(tp.get("state_changes") or []):
            if ch["provenance"].get("assumption"):
                out.append({"what": f"time point {tp['id']}, change {i + 1} ({ch['op']})", "assumption": ch["provenance"]["assumption"]})
    return out


# ---------------------------------------------------------------------------- state changes


def _sides(side: str) -> list[str]:
    return ["primary", "recovery"] if side == "both" else [side]


def apply_change(state: AppState, ch: dict, templates: dict[str, BackupInfo], sandbox: Path) -> list[str]:
    op = ch["op"]
    if op == "scenario":
        params = resolve_params(state, ch["scenario"], ch.get("parameters"))
        return [f"[scenario {ch['scenario']}] " + m for m in apply_scenario(state, ch["scenario"], params, sandbox)]
    if op == "set_attributes":
        if "component" in ch:
            c = state.comp_by_key(ch["component"])
            if c is None:
                raise CaseError(f"unknown component {ch['component']}")
            targets = [(f"{c.name} ({s})", c.side(s)) for s in _sides(ch["side"])]
        else:
            targets = [(f"{s} environment", state.env(s).attributes) for s in _sides(ch["environment"])]
        for _, attrs in targets:
            for k, v in ch["attributes"].items():
                if v is None:
                    attrs.pop(k, None)
                else:
                    attrs[k] = v
        return [f"{label}: " + ", ".join(f"{k}={json.dumps(v)}" for k, v in ch["attributes"].items()) for label, _ in targets]
    if op == "set_recovery_points":
        c = state.comp_by_key(ch["component"])
        if c is None or c.key not in templates:
            raise CaseError(f"{ch['component']} is not a data component")
        t = templates[c.key]
        state.backups = [b for b in state.backups if b.component_id != c.id]
        nid = max([b.id for b in state.backups] + [FIRST_SYNTHETIC_BACKUP_ID - 1]) + 1
        for i, p in enumerate(ch["points"]):
            # a real, valid dump written by the registration code path (registry.create_backup); only its age differs
            state.backups.append(BackupInfo(nid + i, c.id, t.path, t.sha256, t.size_bytes,
                                            state.now - timedelta(minutes=float(p["age_min"]))))
        pts = "; ".join(f"{p['label']} ({float(p['age_min']):g} min old)" for p in ch["points"]) or "none"
        return [f"Recovery points of {c.name}: {pts}."]
    if op == "set_strategy_params":
        s = next((x for x in state.strategies if x.type == ch["strategy"]), None)
        if s is None:
            raise CaseError(f"strategy {ch['strategy']} is not defined")
        s.params.update(ch["params"])
        return [f"Strategy {s.name}: " + ", ".join(f"{k}={v}" for k, v in ch["params"].items()) + "."]
    raise CaseError(f"unknown op {op}")


# ---------------------------------------------------------------------------- evaluation


def _strategy_row(s: dict) -> dict:
    return {"type": s["type"], "name": s["name"], "predicted_rto_min": s["predicted_rto_min"],
            "predicted_rpo_min": s["predicted_rpo_min"], "rpo_unbounded": s["rpo_unbounded"], "feasible": s["feasible"],
            "risk": s["risk"], "cost": s["cost"]["total"], "rejection_reasons": s["rejection_reasons"],
            "blocker_check_ids": s["blocker_check_ids"]}


def evaluate_point(state: AppState) -> dict:
    """Full validation (checks -> readiness -> optimizer -> decision), as POST /validate computes it."""
    ev = evaluate_state(state)
    rd, opt = ev["readiness"], ev["optimization"]
    checks = sorted(({"check_id": r.check_id, "status": r.status, "mandatory": r.mandatory, "scope": r.scope,
                      "message": r.message} for r in ev["results"]), key=lambda r: r["check_id"])
    return {
        "readiness": {k: rd[k] for k in ("score", "status", "band", "approved", "counts")},
        "decision": ev["final_decision"],
        "selected_strategy": opt["selected_strategy"],
        "explanation": opt["explanation"],
        "selected_summary": opt["decision_record"]["selected"]["summary"],
        "checks": checks,
        "strategies": [_strategy_row(s) for s in opt["strategies"]],
        "primary_impact": failure_impact(state, side_failures(state, "primary")),
        "recovery_impact": failure_impact(state, side_failures(state, "recovery")),
    }


def run_analysis(state: AppState, an: dict) -> dict:
    if an["type"] == "impact":
        return {"type": "impact", "input": {"failed": an["failed"], "side": an.get("side", "recovery")},
                "result": impact_of(state, an["failed"], an.get("side", "recovery"))}
    # rto_break_even: total data size at which the restore-based RTO reaches each target, with the same step model
    s = next(x for x in state.strategies if x.type == an["strategy"])
    p = s.params
    f = latency_factor(state)
    fixed = sum(float(p.get(k) or 0) for k in ("provision_min", "scale_min", "verify_min", "cutover_min"))
    rate = float(p.get("restore_gb_per_min", 1.0)) or 1.0
    modelled = sum(c.data_size_gb for c in state.components.values() if c.is_data)
    rows = []
    for t in an["targets_min"]:
        need = max(0.0, (float(t) / f - fixed) * rate)
        rows.append({"target_min": t, "required_total_data_gb": round(need, 1),
                     "times_modelled_size": round(need / modelled, 2) if modelled else None})
    return {"type": "rto_break_even", "input": {"strategy": s.type, "targets_min": an["targets_min"]},
            "result": {"restore_gb_per_min": rate, "fixed_steps_min": fixed, "latency_factor": f,
                       "modelled_total_data_gb": modelled, "rows": rows}}


def point_fingerprint(outcome: dict) -> str:
    return sha256_hex(outcome)


def run_case(d: dict, data_dir: Path) -> dict:
    """Register the application privately (as experiment_apps.build_state does for H7), then evaluate every time point."""
    data_dir = Path(data_dir)
    base = build_state(d, data_dir / "registered")
    tdef = copy.deepcopy(d)
    tdef["application"]["create_initial_backups"] = True
    tdef["application"]["initial_backup_age_min"] = 0
    tmpl = build_state(tdef, data_dir / "templates")
    templates = {tmpl.components[b.component_id].key: b for b in tmpl.backups}
    states: dict[str, AppState] = {}
    points = []
    for tp in d["time_points"]:
        st = (states[tp["based_on"]] if tp.get("based_on") else base).clone()
        mutations = []
        for ch in tp.get("state_changes") or []:
            mutations += apply_change(st, ch, templates, data_dir / "sandbox" / tp["id"])
        states[tp["id"]] = st
        outcome = evaluate_point(st)
        points.append({"id": tp["id"], "role": tp["role"], "based_on": tp.get("based_on"), "at": tp["at"],
                       "label": tp["label"], "mutations": mutations, "outcome": outcome,
                       "outcome_sha256": point_fingerprint(outcome),
                       "analyses": [run_analysis(st, an) for an in tp.get("analyses") or []]})
    return {"id": d["case_study"], "title": d["title"], "company": d["company"], "sources": d["sources"], "file": d["file"],
            "definition_sha256": d["sha256"], "application_name": d["application"]["name"], "notes": d["notes"],
            "time_points": points}


# ---------------------------------------------------------------------------- comparison selectors


def _num_eq(a, b) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return math.isclose(float(a), float(b), abs_tol=0.01)


def _fmt_min(x) -> str:
    return "unbounded" if x is None else f"{x:g} min"


def strategy_verdict(s: dict) -> str:
    """'feasible' or the rejection reasons, with mandatory blockers shortened to their check ids."""
    if s["feasible"]:
        return "feasible"
    reasons = [("blocked by " + ", ".join(f"`{c}`" for c in s["blocker_check_ids"])) if r.startswith("Mandatory checks:") else r
               for r in s["rejection_reasons"]]
    return "rejected: " + "; ".join(reasons)


def evidence(sel: dict, points: dict[str, dict]) -> tuple[str, list[str]]:
    """(text, problems) for one selector of a comparison row."""
    tp = points[sel["tp"]]
    o = tp["outcome"]
    probs: list[str] = []
    if "check" in sel:
        r = next((c for c in o["checks"] if c["check_id"] == sel["check"]), None)
        status = r["status"] if r else "absent"
        if sel.get("expect") and sel["expect"] != status:
            probs.append(f"{sel['tp']} {sel['check']}: expected {sel['expect']}, DRIT reports {status}")
        text = f"{sel['tp']}: `{sel['check']}` **{status.upper()}**" + (f": {r['message']}" if r else "")
        return text, probs
    if "decision" in sel:
        if o["decision"] != sel["decision"]:
            probs.append(f"{sel['tp']}: expected decision {sel['decision']}, DRIT reports {o['decision']}")
        sel_txt = f" (selected: {o['selected_strategy']})" if o["selected_strategy"] else ""
        return f"{sel['tp']}: decision **{o['decision']}**{sel_txt}, readiness {o['readiness']['score']:g} ({o['readiness']['status']})", probs
    if "strategy" in sel:
        s = next((x for x in o["strategies"] if x["type"] == sel["strategy"]), None)
        if s is None:
            return f"{sel['tp']}: strategy {sel['strategy']} not defined", [f"{sel['tp']}: unknown strategy {sel['strategy']}"]
        for k, v in (sel.get("expect") or {}).items():
            if not _num_eq(s.get(k), v):
                probs.append(f"{sel['tp']} {sel['strategy']}.{k}: expected {v}, DRIT reports {s.get(k)}")
        return (f"{sel['tp']}: {s['name']}: predicted RTO {_fmt_min(s['predicted_rto_min'])}, "
                f"RPO {_fmt_min(s['predicted_rpo_min'])}; {strategy_verdict(s)}"), probs
    if "same_as" in sel:
        same = tp["outcome_sha256"] == points[sel["same_as"]]["outcome_sha256"]
        if not same:
            probs.append(f"{sel['tp']}: expected the same outcome as {sel['same_as']}")
        return (f"{sel['tp']}: {'identical to' if same else 'differs from'} {sel['same_as']} (readiness, decision, every "
                f"check and every strategy estimate)"), probs
    if "analysis" in sel:
        an = next((a for a in tp["analyses"] if a["type"] == sel["analysis"]), None)
        if an is None:
            return f"{sel['tp']}: no {sel['analysis']} analysis", [f"{sel['tp']}: missing analysis {sel['analysis']}"]
        r = an["result"]
        if an["type"] == "impact":
            for k in sel.get("expect_unavailable", []):
                if k not in r["unavailable"]:
                    probs.append(f"{sel['tp']} impact: expected {k} unavailable")
            for k in sel.get("expect_not_unavailable", []):
                if k in r["unavailable"]:
                    probs.append(f"{sel['tp']} impact: expected {k} not unavailable")
            return (f"{sel['tp']}: what-if `{', '.join(an['input']['failed'])}` fails -> unavailable: "
                    f"{', '.join(r['unavailable'])}; entry points lost: {', '.join(r['entry_points_lost']) or 'none'}; "
                    f"still available: {', '.join(r['still_available']) or 'none'}"), probs
        rows = "; ".join(f"RTO {x['target_min']:g} min needs >= {x['required_total_data_gb']:g} GB "
                         f"({x['times_modelled_size']:g} x the modelled {r['modelled_total_data_gb']:g} GB)" for x in r["rows"])
        return (f"{sel['tp']}: break-even at {r['restore_gb_per_min']:g} GB/min restore and {r['fixed_steps_min']:g} min "
                f"fixed steps: {rows}"), probs
    return f"{sel['tp']}: unknown selector", [f"unknown selector {sel}"]


def compare(d: dict, case_result: dict) -> tuple[list[dict], list[str]]:
    points = {p["id"]: p for p in case_result["time_points"]}
    rows, probs = [], []
    for row in d["comparison"]:
        ev = []
        for sel in row["drit"]:
            text, pr = evidence(sel, points)
            ev.append(text)
            probs += [f"{d['case_study']}: {x}" for x in pr]
        rows.append({"question": row["question"], "postmortem": row["postmortem"], "source": row["source"],
                     "drit": ev, "verdict": row["verdict"], "assumption_note": row["assumption_note"]})
    return rows, probs


def run_all(data_dir: Path, directory: Path = CASE_DIR) -> dict:
    """Every case, on private in-memory databases under data_dir. Deterministic for the same definitions and code."""
    cases, problems = [], []
    defs = load_cases(directory)
    for d in defs:
        r = run_case(d, Path(data_dir) / d["case_study"])
        r["comparison"], pr = compare(d, r)
        r["gaps"] = d["gaps"]
        r["assumptions"] = assumptions_of(d)
        problems += pr
        cases.append(r)
    return {"notice": NOTICE, "cases": cases, "consolidated_gaps": consolidate_gaps(cases),
            "drit_defaults": drit_defaults(), "expectation_mismatches": problems,
            "input_sha256": sha256_hex({d["file"]: d["sha256"] for d in defs})}


def consolidate_gaps(cases: list[dict]) -> list[dict]:
    by: dict[str, dict] = {}
    for c in cases:
        for g in c["gaps"]:
            e = by.setdefault(g["theme"], {"theme": g["theme"], "cases": [], "coverage": set(), "needed_checks": []})
            if c["id"] not in e["cases"]:
                e["cases"].append(c["id"])
            e["coverage"].add(g["coverage"])
            if g["needed_check"] not in e["needed_checks"]:
                e["needed_checks"].append(g["needed_check"])
    out = []
    for k in sorted(by):
        e = by[k]
        out.append({**e, "coverage": "partial" if "partial" in e["coverage"] else "none"})
    return out


def drit_defaults() -> dict:
    """Registration defaults that apply wherever a definition is silent (tool assumptions, not postmortem facts)."""
    from .engine.cost import DEFAULT_PRICING
    from .registry import default_env_attributes, default_resource_attributes
    from .schemas import ComponentIn
    env = {k: v for k, v in default_env_attributes("recovery").items() if k != "credential_expires_at"}
    env["credential_expires_at"] = "registration time + 90 days"
    comp = {t: ComponentIn(key="x", name="x", type=t) for t in ("compute", "database", "identity")}
    return {
        "recovery_environment": env,
        "recovery_resources": {t: {k: v for k, v in default_resource_attributes(c, "recovery", False).items()
                                   if k != "row_checksum"} for t, c in comp.items()},
        "entry_point_recovery_resources": {"dns_configured": True},
        "strategies": {s["type"]: s["params"] for s in DEFAULT_STRATEGIES},
        "pricing": dict(DEFAULT_PRICING),
        "restore_test": "the latest backup of each data component is restored into an in-memory SQLite database and "
                        "checked against its manifest (row count, content hash, control total) plus test transactions",
    }


def hashable(res: dict) -> dict:
    return {k: v for k, v in res.items() if k != "manifest"}
