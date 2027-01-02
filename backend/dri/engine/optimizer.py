"""Recovery Strategy Optimization Engine.

minimize  C_total = C_standby + C_transfer + C_recovery
subject to RTO <= RTO_max, RPO <= RPO_max, C_total <= budget, risk <= risk_max,
           and no mandatory blocker (capacity, dependencies, integrity, security) applies to the strategy.

With a small discrete set of strategies an exhaustive constraint filter followed by a
lexicographic ranking (cost, risk, RTO) is exact, so no solver library is required.
"""
from __future__ import annotations

import math

from .checks import BackupVerifier, CheckResult, external_backup, external_recovery_point
from .cost import estimate
from .state import AppState, Strategy

DEFAULT_STRATEGIES = [
    {"type": "full_standby", "name": "Full standby", "params": {
        "standby_fraction": 1.0, "uses_replication": True, "promote_min": 1.0, "verify_min": 1.0, "cutover_min": 1.0,
        "base_risk": 10}},
    {"type": "warm_standby", "name": "Partial / warm standby", "params": {
        "standby_fraction": 0.25, "uses_replication": True, "scale_min": 8.0, "promote_min": 1.0, "verify_min": 1.5,
        "cutover_min": 1.5, "base_risk": 20}},
    {"type": "backup_restore", "name": "Backup restoration", "params": {
        "standby_fraction": 0.0, "uses_replication": False, "provision_min": 10.0, "restore_gb_per_min": 2.0,
        "verify_min": 3.0, "cutover_min": 2.0, "base_risk": 35, "backup_interval_min": 60.0}},
]
WARN_RISK = 5
FAIL_RISK = 10
LATENCY_BASELINE_MS = 50
LATENCY_SCALE_MS = 500


def latency_factor(state: AppState) -> float:
    lat = float(state.recovery_env.attributes.get("latency_ms", 0))
    return round(1.0 + max(0.0, lat - LATENCY_BASELINE_MS) / LATENCY_SCALE_MS, 4)


def plan_steps(state: AppState, s: Strategy, bv: BackupVerifier | None = None) -> list[dict]:
    """Ordered recovery steps with predicted durations (minutes). Shared by the optimizer and the orchestrator."""
    bv = bv or BackupVerifier()
    p = s.params
    f = latency_factor(state)
    data = sorted((c for c in state.components.values() if c.is_data), key=lambda c: c.key)
    steps: list[dict] = []

    def add(name, kind, minutes, component=None, **extra):
        steps.append({"name": name, "kind": kind, "component": component, "predicted_min": round(float(minutes) * f, 3), **extra})

    if p.get("provision_min"):
        add("Provision recovery infrastructure in recovery cloud", "provision", p["provision_min"])
    if p.get("scale_min"):
        add("Scale warm standby to production capacity", "scale", p["scale_min"])
    if p.get("uses_replication"):
        if data:
            add("Promote recovery replicas to primary", "promote", p.get("promote_min", 1.0),
                components=[c.key for c in data])
    else:
        rate = float(p.get("restore_gb_per_min", 1.0)) or 1.0
        for c in data:
            b = bv.latest_valid(state, c.id)
            add(f"Restore {c.name} from backup", "restore", c.data_size_gb / rate, c.key, backup_id=b.id if b else None)
    add("Start and health-check components in dependency order", "verify", p.get("verify_min", 1.0))
    add("Redirect traffic (DNS cutover)", "cutover", p.get("cutover_min", 1.0))
    return steps


def predict_rpo(state: AppState, s: Strategy, bv: BackupVerifier | None = None) -> float:
    bv = bv or BackupVerifier()
    data = [c for c in state.components.values() if c.is_data]
    if not data:
        return 0.0
    worst = 0.0
    for c in data:
        if s.params.get("uses_replication"):
            if c.recovery.get("replication_status", "healthy") != "healthy":
                return math.inf
            worst = max(worst, float(c.recovery.get("replication_lag_min", 0.0)))
        else:
            ext = external_backup(c)
            if ext is not None:  # backup verified outside DRIT (see checks.external_backup)
                rp = external_recovery_point(ext)
                if rp is None:
                    return math.inf
                worst = max(worst, (state.now - rp).total_seconds() / 60.0)
                continue
            b = bv.latest_valid(state, c.id)
            if b is None:
                return math.inf
            worst = max(worst, (state.now - b.created_at).total_seconds() / 60.0)
    return round(worst, 2)


def _num(x: float):
    return None if x is None or math.isinf(x) else round(x, 2)


def evaluate(state: AppState, results: list[CheckResult], bv: BackupVerifier | None = None) -> dict:
    bv = bv or BackupVerifier()
    pol = state.policy
    rto_max, rpo_max, budget, risk_max = (float(pol["max_rto_min"]), float(pol["max_rpo_min"]),
                                          float(pol["budget"]), float(pol.get("max_risk", 60)))
    rows = []
    for s in state.strategies:
        steps = plan_steps(state, s, bv)
        rto = round(sum(x["predicted_min"] for x in steps), 2)
        rpo = predict_rpo(state, s, bv)
        cost = estimate(state, s)
        applicable = [r for r in results if r.applies_to(s.type)]
        warns = sum(r.status == "warn" for r in applicable)
        soft_fails = sum(r.status == "fail" and not r.mandatory for r in applicable)
        risk = min(100, float(s.params.get("base_risk", 0)) + WARN_RISK * warns + FAIL_RISK * soft_fails)
        blockers = [r for r in applicable if r.is_blocker]

        reasons = []
        constraints = [
            {"name": "RTO", "ok": rto <= rto_max, "value": rto, "limit": rto_max,
             "detail": f"predicted RTO {rto:g} min {'<=' if rto <= rto_max else '>'} max {rto_max:g} min"},
            {"name": "RPO", "ok": rpo <= rpo_max, "value": _num(rpo), "limit": rpo_max,
             "detail": (f"predicted RPO {rpo:g} min {'<=' if rpo <= rpo_max else '>'} max {rpo_max:g} min"
                        if not math.isinf(rpo) else "no usable recovery point (RPO unbounded)")},
            {"name": "Budget", "ok": cost["total"] <= budget, "value": cost["total"], "limit": budget,
             "detail": f"estimated cost {cost['total']:g} {cost['currency']} {'<=' if cost['total'] <= budget else '>'} budget {budget:g}"},
            {"name": "Risk", "ok": risk <= risk_max, "value": risk, "limit": risk_max,
             "detail": f"operational risk {risk:g} {'<=' if risk <= risk_max else '>'} max {risk_max:g}"},
            {"name": "Mandatory checks", "ok": not blockers, "value": len(blockers), "limit": 0,
             "detail": "no mandatory blockers" if not blockers else "; ".join(b.message for b in blockers)},
        ]
        for c in constraints:
            if not c["ok"]:
                reasons.append(f"{c['name']}: {c['detail']}")
        rows.append({
            "strategy_id": s.id, "type": s.type, "name": s.name,
            "predicted_rto_min": rto, "predicted_rpo_min": _num(rpo), "rpo_unbounded": math.isinf(rpo),
            "cost": cost, "risk": risk, "risk_inputs": {"base": s.params.get("base_risk", 0), "warnings": warns, "soft_failures": soft_fails},
            "constraints": constraints, "feasible": not reasons, "rejection_reasons": reasons,
            "blocker_check_ids": [b.check_id for b in blockers], "steps": steps,
        })

    feasible = sorted((r for r in rows if r["feasible"]), key=lambda r: (r["cost"]["total"], r["risk"], r["predicted_rto_min"], r["type"]))
    for i, r in enumerate(feasible):
        r["rank"] = i + 1
    selected = feasible[0] if feasible else None
    expl = []
    if selected:
        expl.append(f"Selected {selected['name']}: lowest-cost feasible strategy ({selected['cost']['total']:g} "
                    f"{selected['cost']['currency']}, RTO {selected['predicted_rto_min']:g} min, RPO {selected['predicted_rpo_min']:g} min, risk {selected['risk']:g}).")
        for r in feasible[1:]:
            expl.append(f"{r['name']} is feasible but ranked #{r['rank']} (cost {r['cost']['total']:g}, risk {r['risk']:g}).")
    else:
        expl.append("No feasible strategy: recovery requirements cannot currently be met. No unsafe option was selected.")
    for r in rows:
        if not r["feasible"]:
            expl.append(f"{r['name']} rejected - " + " | ".join(r["rejection_reasons"]))
    out = {
        "policy": {"max_rto_min": rto_max, "max_rpo_min": rpo_max, "budget": budget, "max_risk": risk_max,
                   "currency": pol.get("currency", "INR")},
        "latency_factor": latency_factor(state),
        "strategies": rows,
        "selected_strategy": selected["type"] if selected else None,
        "decision": "feasible_strategy_selected" if selected else "no_feasible_strategy",
        "explanation": expl,
        "method": "deterministic constraint filter + lexicographic ranking (cost, risk, RTO)",
    }
    out["decision_record"] = decision_record(out, results)
    return out


def _fmt(x):
    return "unbounded" if x is None else f"{x:g}"


def decision_record(opt: dict, results: list[CheckResult]) -> dict:
    """Structured answer to: what was considered, which constraints held or failed, why this strategy, and what
    would have to change for another strategy to be selected (minimal single changes)."""
    pol, cur = opt["policy"], opt["policy"]["currency"]
    rows = opt["strategies"]
    sel = next((r for r in rows if r["type"] == opt["selected_strategy"]), None)
    considered = {
        "policy": {k: pol[k] for k in ("max_rto_min", "max_rpo_min", "budget", "max_risk")},
        "checks": {"total": len(results), "passed": sum(r.status == "pass" for r in results),
                   "warnings": sum(r.status == "warn" for r in results), "failed": sum(r.status == "fail" for r in results)},
        "latency_factor": opt["latency_factor"],
        "inputs": ["observed replica lag", "age and integrity of the latest valid backup (restore-tested)",
                   "recovery-cloud capacity, network, credentials, permissions and DNS",
                   "dependency order and per-step recovery times", "illustrative pricing inputs"],
        "ranking": "among feasible strategies: lowest monthly cost, then lowest risk, then lowest RTO",
    }
    per = []
    for r in rows:
        c = {x["name"]: x for x in r["constraints"]}
        satisfied = [f"{x['name']}: {x['detail']}" for x in r["constraints"] if x["ok"]]
        violated = [f"{x['name']}: {x['detail']}" for x in r["constraints"] if not x["ok"]]
        changes = []
        if not c["RTO"]["ok"]:
            changes.append({"constraint": "RTO", "change": f"allow max RTO >= {r['predicted_rto_min']:g} min (now {pol['max_rto_min']:g})",
                            "or": "shorten its recovery steps (e.g. faster restore throughput or pre-provisioned capacity)"})
        if not c["RPO"]["ok"]:
            changes.append({"constraint": "RPO", "change": (f"allow max RPO >= {_fmt(r['predicted_rpo_min'])} min (now {pol['max_rpo_min']:g})"
                                                            if not r["rpo_unbounded"] else "provide a usable recovery point"),
                            "or": "take backups more often or fix replication lag"})
        if not c["Budget"]["ok"]:
            changes.append({"constraint": "Budget", "change": f"raise the budget to >= {r['cost']['total']:g} {cur}/month (now {pol['budget']:g})",
                            "or": "lower standby size or pricing inputs"})
        if not c["Risk"]["ok"]:
            changes.append({"constraint": "Risk", "change": f"allow max risk >= {r['risk']:g} (now {pol['max_risk']:g})",
                            "or": "resolve the warnings that add risk"})
        if not c["Mandatory checks"]["ok"]:
            changes.append({"constraint": "Mandatory checks", "change": "fix: " + ", ".join(r["blocker_check_ids"]),
                            "or": None})
        if r["feasible"] and sel and r["type"] != sel["type"]:
            gap = round(r["cost"]["total"] - sel["cost"]["total"], 2)
            changes.append({"constraint": "Ranking", "change": (f"it is feasible but costs {gap:g} {cur}/month more than "
                                                               f"{sel['name']}; it would be selected if {sel['name']} became infeasible "
                                                               "or its cost rose above this one"), "or": None})
        per.append({"type": r["type"], "name": r["name"], "status": "selected" if sel and r["type"] == sel["type"]
                    else "feasible" if r["feasible"] else "rejected",
                    "estimates": {"rto_min": r["predicted_rto_min"], "rpo_min": r["predicted_rpo_min"],
                                  "cost": r["cost"]["total"], "risk": r["risk"]},
                    "satisfied": satisfied, "violated": violated, "to_select_this": changes})
    if sel:
        slack = {"RTO": round(pol["max_rto_min"] - sel["predicted_rto_min"], 2),
                 "RPO": None if sel["rpo_unbounded"] else round(pol["max_rpo_min"] - sel["predicted_rpo_min"], 2),
                 "Budget": round(pol["budget"] - sel["cost"]["total"], 2), "Risk": round(pol["max_risk"] - sel["risk"], 2)}
        others = [p for p in per if p["type"] != sel["type"]]
        why_not = "; ".join(f"{p['name']} " + ("is feasible but more expensive" if p["status"] == "feasible"
                                               else "violates " + ", ".join(v.split(':')[0] for v in p["violated"]))
                            for p in others)
        summary = (f"{sel['name']} was selected because its estimated recovery time is {sel['predicted_rto_min']:g} min "
                   f"(limit {pol['max_rto_min']:g}), estimated data loss is {_fmt(sel['predicted_rpo_min'])} min "
                   f"(limit {pol['max_rpo_min']:g}) and monthly cost is {sel['cost']['total']:g} {cur} "
                   f"(budget {pol['budget']:g}), the lowest cost among strategies that meet every constraint. {why_not}.")
        stays = [f"max RTO stays >= {sel['predicted_rto_min']:g} min", f"budget stays >= {sel['cost']['total']:g} {cur}",
                 f"max risk stays >= {sel['risk']:g}"]
        if not sel["rpo_unbounded"]:
            stays.insert(1, f"max RPO stays >= {sel['predicted_rpo_min']:g} min")
        selected_block = {"type": sel["type"], "summary": summary, "slack": slack, "remains_selected_while": stays,
                          "binding": min(((k, v) for k, v in slack.items() if v is not None), key=lambda kv: kv[1])[0]}
    else:
        selected_block = {"type": None, "summary": "No strategy meets every constraint, so none was selected and recovery "
                          "is not approved. The smallest changes that would make one feasible are listed per strategy.",
                          "slack": None, "remains_selected_while": [], "binding": None}
    return {"considered": considered, "selected": selected_block, "strategies": per}


def final_decision(readiness: dict, optimization: dict) -> str:
    if not readiness["approved"]:
        return "RECOVERY_BLOCKED"
    if optimization["selected_strategy"] is None:
        return "NO_FEASIBLE_STRATEGY"
    return "RECOVERY_APPROVABLE"
