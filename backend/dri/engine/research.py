"""Research evaluation computed on isolated copies of the application. Never touches persisted state.

H1  Blockers missed by an infrastructure-health-only baseline.
H2  Cost of the selected strategy vs an always-full-standby baseline.
H2b Parametric strategy search vs choosing among the three fixed strategies, over a grid of policies.
H3  Change-triggered targeted validation vs full validation (checks executed, time, same blockers?).
H4  Digital-twin prediction accuracy against sandbox rehearsals, before and after calibration (out-of-sample).
H5  Backup faults detected by checksum verification vs by a restore test with test transactions.
"""
from __future__ import annotations

import time
from pathlib import Path

from .changes import Change, merge_results, plan_targeted
from .checks import BackupVerifier, run_checks
from .graph import entry_points
from .pipeline import evaluate_state
from .simulator import PRD_SCENARIOS, run_simulation
from .state import AppState

NOTICE = ("SIMULATION results computed on an isolated digital-twin copy of this application. "
          "They are inputs to the research evaluation, not real AWS/Azure measurements.")


def infra_only_recoverable(outcome: dict) -> bool:
    """Baseline: recoverable if hosted recovery resources can start, the recovery network is up and no
    dependency target is down. It ignores credentials, DNS, config, data/replication, capacity and latency."""
    for c in outcome["failed_checks"]:
        if c["status"] != "fail":
            continue
        if c["check_id"].startswith(("infrastructure.startable", "network.environment")):
            return False
        if c["check_id"].startswith("network.dependency") and "is down" in c["message"]:
            return False
    return True


def _blockers(ev: dict) -> list[str]:
    rd = ev["readiness"]
    return sorted(b["check_id"] for b in rd["blockers"] + rd["scoped_blockers"])


def change_templates(state: AppState, limit: int = 12) -> list[dict]:
    out: list[dict] = []
    rec = state.recovery_env.attributes

    def add(label, target, side, attrs):
        out.append({"label": label, "target": target, "side": side, "attrs": attrs})

    add("Recovery service principal revoked", "environment", "recovery", {"credential_valid": False})
    if rec.get("required_permissions"):
        add("Recovery role loses permissions", "environment", "recovery", {"granted_permissions": rec["required_permissions"][:1]})
    add("Recovery capacity reduced to 2 vCPU", "environment", "recovery", {"available_vcpu": 2})
    entries = set(entry_points(state))
    for c in sorted(state.components.values(), key=lambda c: c.key):
        if "credential_valid" in c.recovery:
            add(f"{c.name}: recovery secret rotated", c.id, "recovery", {"credential_valid": False})
        if c.type == "database":
            add(f"{c.name}: schema migrated on primary only", c.id, "primary",
                {"schema_version": f"{c.primary.get('schema_version', 'v1')}-next"})
        if c.is_hosted:
            add(f"{c.name}: recovery image missing", c.id, "recovery", {"can_start": False})
        if c.id in entries:
            add(f"{c.name}: failover DNS record removed", c.id, "recovery", {"dns_configured": False})
    return out[:limit]


def _apply(state: AppState, t: dict) -> list[Change]:
    if t["target"] == "environment":
        attrs, cid, kind = state.env(t["side"]).attributes, None, "environment"
    else:
        attrs, cid, kind = state.components[t["target"]].side(t["side"]), t["target"], "resource"
    changes = []
    for k, v in t["attrs"].items():
        changes.append(Change(kind, t["side"], k, attrs.get(k), v, cid))
        attrs[k] = v
    return changes


VOLATILE_KEYS = {"targeted_ms", "full_ms", "ms", "restore_ms", "timings", "measured", "restore_measured", "manifest",
                 "restore_rows_per_s"}


def strip_volatile(obj):
    """The result without wall-clock measurements (which legitimately differ between runs)."""
    if isinstance(obj, dict):
        return {k: strip_volatile(v) for k, v in obj.items() if k not in VOLATILE_KEYS and not k.endswith("_ms")}
    if isinstance(obj, list):
        return [strip_volatile(v) for v in obj]
    return obj


def hashable_results(res: dict) -> dict:
    """What results_sha256 covers: everything except the manifest, wall-clock timings and the absolute reference
    time (recorded in the manifest; results themselves only depend on times relative to it)."""
    return strip_volatile({k: v for k, v in res.items() if k not in ("manifest", "reference_time")})


def code_fingerprint() -> dict:
    """SHA-256 over the engine/backend sources (no git repository is available)."""
    import hashlib
    pkg = Path(__file__).resolve().parent.parent
    files = sorted(p for p in pkg.rglob("*.py") if "__pycache__" not in p.parts)
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(pkg).as_posix().encode())
        h.update(b"\0")
        h.update(p.read_bytes())
    return {"sha256": h.hexdigest(), "files": len(files), "scope": "backend/dri/**/*.py"}


def environment_info() -> dict:
    import platform
    from importlib import metadata
    pk = {}
    for name in ("fastapi", "SQLAlchemy", "networkx", "pydantic", "psycopg", "reportlab", "celery"):
        try:
            pk[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pk[name] = None
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": platform.platform(), "packages": pk}


def input_fingerprint(state: AppState) -> str:
    """Hash of the experiment input. Backup files are represented by their age at the reference time, not by their
    path or bytes (those differ between seeded databases)."""
    from .util import sha256_hex
    d = state.to_dict()
    d["backups"] = [{"component_id": b["component_id"], "age_min": round((state.now - b2.created_at).total_seconds() / 60, 1)}
                    for b, b2 in zip(d["backups"], state.backups)]
    d.pop("now", None)
    return sha256_hex(_relative_times(d, state.now))


def _relative_times(obj, now):
    """Absolute timestamps (e.g. credential expiry set at seeding time) as minutes relative to the reference time."""
    from datetime import datetime
    if isinstance(obj, dict):
        return {k: _relative_times(v, now) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_relative_times(v, now) for v in obj]
    if isinstance(obj, str) and len(obj) >= 19 and obj[4] == "-" and obj[10] == "T":
        try:
            dt = datetime.fromisoformat(obj.replace("Z", "+00:00"))
        except ValueError:
            return obj
        if dt.tzinfo is not None:
            dt = (dt - dt.utcoffset()).replace(tzinfo=None)
        return {"relative_min": round((dt - now).total_seconds() / 60, 0)}
    return obj


def run_research(state: AppState, sandbox: Path, h4_seed_blocks: tuple | None = None, restore_engine=None,
                 database: dict | None = None) -> dict:
    from .util import sha256_hex
    res = _run_research(state, sandbox, tuple(h4_seed_blocks or H4_SEED_BLOCKS), restore_engine)
    res["manifest"] = {
        "code": code_fingerprint(), "environment": {**environment_info(), "database": database or {}},
        "status": "verified by automated tests (see tests/test_research_repro.py) and `run_experiments.py --check`",
        "reference_time": state.now.isoformat() + "Z", "input_sha256": input_fingerprint(state),
        "seeds": {"h4_seed_blocks": list(h4_seed_blocks or H4_SEED_BLOCKS), "h4_rehearsal_offset_calibrated": 50_000,
                  "monte_carlo": "string seeds '<run seed>:<strategy>'", "h4_monte_carlo_samples": 500},
        "parameters": {"h2b_max_rto_min": list(H2B_RTO), "h2b_budget": list(H2B_BUDGET), "h4_folds": H4_FOLDS,
                       "h4_baseline_cases": H4_BASELINE_SEEDS, "conformal_alpha": 0.2, "paramopt_step": 0.01},
        "results_sha256": sha256_hex(hashable_results(res)),
        "volatile_fields_excluded": sorted(VOLATILE_KEYS) + ["*_ms", "reference_time"],
        "note": "re-running with the same code, inputs, seeds and reference time must reproduce results_sha256",
    }
    return res


def _run_research(state: AppState, sandbox: Path, h4_seed_blocks: tuple, restore_engine=None) -> dict:
    # H1 + H2 --------------------------------------------------------------
    h1, h2 = [], []
    for sc in PRD_SCENARIOS:
        o = run_simulation(state, sc, {}, sandbox)["outcome"]
        approvable = o["final_decision"] == "RECOVERY_APPROVABLE"
        infra_ok = infra_only_recoverable(o)
        h1.append({"scenario": sc, "name": o["scenario_name"], "dri_decision": o["final_decision"],
                   "infra_only_says_recoverable": infra_ok, "missed_by_infra_only": infra_ok and not approvable,
                   "blockers": [b["check_id"] for b in o["readiness"]["blockers"]]})
        st = {s["type"]: s for s in o["optimization"]["strategies"]}
        sel = o["optimization"]["selected_strategy"]
        full = st.get("full_standby")
        h2.append({"scenario": sc, "selected": sel, "selected_cost": st[sel]["cost"] if sel else None,
                   "full_standby_cost": full["cost"] if full else None,
                   "full_standby_feasible": full["feasible"] if full else None,
                   "saving": round(full["cost"] - st[sel]["cost"], 2) if sel and full else None})

    # H3 -------------------------------------------------------------------
    baseline = run_checks(state.clone(), verifier=BackupVerifier())
    h3 = []
    for t in change_templates(state):
        s = state.clone()
        changes = _apply(s, t)
        t0 = time.perf_counter()
        plan = plan_targeted(s, changes)
        fresh = run_checks(s, categories=set(plan["categories"]), component_ids=set(plan["component_ids"]),
                           include_env=plan["include_env"], verifier=BackupVerifier())
        ev_t = evaluate_state(s, merge_results(baseline, fresh, plan))
        targeted_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        full = run_checks(s, verifier=BackupVerifier())
        ev_f = evaluate_state(s, full)
        full_ms = (time.perf_counter() - t0) * 1000
        h3.append({"change": t["label"], "targeted_checks": len(fresh), "full_checks": len(full),
                   "targeted_ms": round(targeted_ms, 3), "full_ms": round(full_ms, 3),
                   "same_blockers": _blockers(ev_t) == _blockers(ev_f),
                   "same_decision": ev_t["final_decision"] == ev_f["final_decision"],
                   "decision": ev_f["final_decision"], "blockers": _blockers(ev_f),
                   "categories": plan["categories"]})

    missed = sum(x["missed_by_infra_only"] for x in h1)
    tc, fc = sum(x["targeted_checks"] for x in h3), sum(x["full_checks"] for x in h3)
    savings = [x["saving"] for x in h2 if x["saving"] is not None]
    h2b = run_h2b(state)
    h4 = run_h4(state, sandbox, seed_blocks=h4_seed_blocks)
    h5 = run_h5(state, sandbox)
    measured_block = run_measured(state, restore_engine)
    return {
        "simulated": True, "notice": NOTICE, "reference_time": state.now.isoformat() + "Z", "application": state.name,
        "summary": {
            "h1_missed_by_infra_only": missed, "h1_scenarios": len(h1),
            "h2_approvable_scenarios": len(savings), "h2_avg_saving_vs_full_standby": round(sum(savings) / len(savings), 2) if savings else None,
            "h3_targeted_checks": tc, "h3_full_checks": fc,
            "h3_check_reduction_pct": round(100 * (1 - tc / fc), 1) if fc else None,
            "h3_same_blockers": sum(x["same_blockers"] for x in h3), "h3_changes": len(h3),
            **h2b["summary"], **h4["summary"], **h5["summary"],
        },
        "H1": h1, "H2": h2, "H3": h3, "H2b": h2b, "H4": h4, "H5": h5,
        "measured": measured_block,
    }


MEASURED_RUNS = 20


def run_measured(state: AppState, restore_engine=None, runs: int = MEASURED_RUNS) -> dict:
    """Real wall-clock measurements on THIS machine: the restore test of the latest database backup, repeated.
    These are measured, not simulated, and are reported separately from H4 (whose ground truth is synthetic).
    They are excluded from results_sha256 because wall-clock times legitimately differ between runs."""
    import statistics

    from .trust import restore_test
    from .twin import bootstrap_ci
    db_comp = next((c for c in sorted(state.components.values(), key=lambda c: c.key) if c.type == "database"), None)
    if db_comp is None or not state.backups_for(db_comp.id):
        return {"available": False}
    b = state.backups_for(db_comp.id)[0]
    reps = [restore_test(b.path, db_comp.primary.get("schema_version"), state.now, restore_engine) for _ in range(runs)]
    ok = [r for r in reps if r["valid"]]
    out = {"available": True, "engine": reps[0]["engine_label"], "runs": runs, "valid_runs": len(ok),
           "rows": reps[0]["restored_rows"], "note": ("measured on this machine for the demo dump (500 rows). The twin's "
                                                      "restore model is for the modelled 40 GB database; these numbers "
                                                      "validate the restore pipeline, not the 40 GB duration.")}
    for k in ("total_ms", "create_ms", "restore_ms", "verify_ms", "transactions_ms", "drop_ms"):
        v = [r["timings"].get(k) for r in ok if r["timings"].get(k) is not None]
        if v:
            out[k] = {"mean": round(statistics.fmean(v), 3), "median": round(statistics.median(v), 3),
                      "p90": round(sorted(v)[int(0.9 * (len(v) - 1))], 3), "ci95_mean": bootstrap_ci(v)}
    if ok and out.get("restore_ms"):
        out["restore_rows_per_s"] = round(out["rows"] / (out["restore_ms"]["mean"] / 1000), 1) if out["restore_ms"]["mean"] else None
    return out


# ---------------------------------------------------------------------------- H2b: parametric vs fixed strategies

H2B_MATERIAL = 0.01
H2B_RTO = (8, 10, 12, 15, 20, 30, 45)
H2B_BUDGET = (300, 500, 800, 1200)


def run_h2b(state: AppState) -> dict:
    """Over a grid of policies: does searching the strategy parameters find cheaper or more feasible plans
    than choosing among the three fixed strategies? Same state, same checks, same cost model."""
    from .paramopt import search
    bv = BackupVerifier()
    results = run_checks(state, verifier=bv)
    rows = []
    for rto in H2B_RTO:
        for budget in H2B_BUDGET:
            o = search(state, {"max_rto_min": float(rto), "budget": float(budget)}, step=0.01, results=results, bv=bv,
                       include_sweep=False)
            p, f, k = o["optimum"], o["fixed_strategy_optimum"], o["conservative"]
            rows.append({"max_rto_min": rto, "budget": budget,
                         "parametric": p["label"] if p else None, "parametric_cost": p["cost"] if p else None,
                         "conservative": k["label"] if k else None, "conservative_cost": k["cost"] if k else None,
                         "fixed": f["name"] if f else None, "fixed_cost": f["cost"] if f else None,
                         "saving": round(f["cost"] - p["cost"], 2) if p and f else None,
                         "saving_conservative": round(f["cost"] - k["cost"], 2) if k and f else None,
                         "only_parametric_feasible": bool(p and not f),
                         "only_parametric_feasible_conservative": bool(k and not f)})
    both = [r for r in rows if r["saving"] is not None]
    both_c = [r for r in rows if r["saving_conservative"] is not None]
    for r in rows:  # material = at least 1 % of the baseline cost (rounding-level differences do not count)
        r["materially_cheaper"] = bool(r["saving"] is not None and r["saving"] >= H2B_MATERIAL * r["fixed_cost"])
        r["materially_cheaper_conservative"] = bool(r["saving_conservative"] is not None
                                                    and r["saving_conservative"] >= H2B_MATERIAL * r["fixed_cost"])
    return {"policies": rows, "comparison_basis": "same cost, RPO and risk model for fixed and parametric candidates",
            "summary": {
                "h2b_policies": len(rows),
                "h2b_parametric_feasible": sum(r["parametric"] is not None for r in rows),
                "h2b_fixed_feasible": sum(r["fixed"] is not None for r in rows),
                "h2b_only_parametric_feasible": sum(r["only_parametric_feasible"] for r in rows),
                "h2b_only_parametric_feasible_conservative": sum(r["only_parametric_feasible_conservative"] for r in rows),
                "h2b_avg_saving_when_both_feasible": round(sum(r["saving"] for r in both) / len(both), 2) if both else None,
                "h2b_avg_saving_conservative": round(sum(r["saving_conservative"] for r in both_c) / len(both_c), 2) if both_c else None,
                "h2b_cheaper_count": sum(r["materially_cheaper"] for r in both),
                "h2b_cheaper_count_conservative": sum(r["materially_cheaper_conservative"] for r in both_c),
                # denominators, stated explicitly
                "h2b_both_feasible": len(both), "h2b_both_feasible_conservative": len(both_c),
                "h2b_definition": ("baseline = cheapest of the application's 3 fixed strategies that meets every constraint, "
                                   "evaluated with the same cost/RPO/risk model; saving = baseline cost - search cost; "
                                   "'cheaper' = saving >= 1% of the baseline cost; averages and counts are over policies where "
                                   "BOTH the baseline and the search are feasible (denominator h2b_both_feasible)")}}


# ---------------------------------------------------------------------------- H4: digital-twin prediction accuracy

H4_BASELINE_SEEDS = 8


def h4_cases() -> list[dict]:
    from .simulator import SCENARIOS
    from .twin import HIDDEN_FAULTS
    cases = [{"label": "no failure", "scenarios": [], "hidden": []} for _ in range(H4_BASELINE_SEEDS)]
    cases += [{"label": s, "scenarios": [{"scenario": s}], "hidden": []} for s in SCENARIOS]
    cases += [{"label": f"hidden: {h}", "scenarios": [], "hidden": [{"fault": h}]} for h in HIDDEN_FAULTS]
    cases += [
        {"label": "aws_region_outage + hidden slow provisioning", "scenarios": [{"scenario": "aws_region_outage"}],
         "hidden": [{"fault": "slow_cloud_provisioning", "parameters": {"factor": 1.3}}]},
        {"label": "aws_region_outage + hidden lag", "scenarios": [{"scenario": "aws_region_outage"}],
         "hidden": [{"fault": "misreported_replication_lag"}]},
        {"label": "backup_corruption + replication_delay", "scenarios": [{"scenario": "backup_corruption"},
                                                                         {"scenario": "replication_delay"}], "hidden": []},
        {"label": "high_latency(150) + missing_dns", "scenarios": [{"scenario": "high_latency", "parameters": {"latency_ms": 150}},
                                                                   {"scenario": "missing_dns"}], "hidden": []},
    ]
    return cases


H4_FOLDS = 4
H4_SEED_BLOCKS = (1, 100_001, 200_001)


def _h4_row(c, r):
    p, cmp = r["prediction"], r["comparison"]
    sel = p["selected"]
    return {"case": c["label"], "fold": c["fold"], "predicted_decision": p["final_decision"], "strategy": p["selected_strategy"],
            "p_success": p["p_success"], "predicted_rto": sel["rto_point"] if sel else None,
            "p10": sel["rto_p10"] if sel else None, "p90": sel["rto_p90"] if sel else None,
            "conformal": sel.get("rto_conformal") if sel else None,
            "actual_rto": next((x["actual_rto_min"] for x in r["rehearsal"] if x["type"] == p["selected_strategy"]), None),
            "outcome": cmp["outcome"], "rto_error_min": cmp["rto_error_min"], "in_interval": cmp["rto_in_p10_p90"],
            "in_conformal": cmp["rto_in_conformal"], "why_prediction_failed": cmp.get("why_prediction_failed"), "_cmp": cmp}


def run_h4(state: AppState, sandbox: Path, samples: int = 500, seed_blocks: tuple = H4_SEED_BLOCKS) -> dict:
    """Grouped k-fold cross-validation, repeated over seed blocks.

    Phase A: the uncalibrated twin predicts every case; each prediction is rehearsed (seeds s0+i).
    Phase B: for each fold, the twin's history (step calibration, conformal residuals, RPO residuals, unseen-failure
    rate) is learned ONLY from phase-A runs of the other folds; the held-out cases are then predicted and rehearsed with
    new seeds (s0+50_000+i). Every calibrated prediction is therefore out-of-sample in both case and seed.
    Cases with the same label are one group (the 8 no-failure cases are separate groups so each fold sees some)."""
    from .twin import accuracy, bootstrap_ci, history_from, run_twin
    base_cases = h4_cases()
    labels, seen = [], {}
    for c in base_cases:
        lab = c["label"]
        if lab == "no failure":
            seen[lab] = seen.get(lab, 0) + 1
            lab = f"no failure #{seen['no failure']}"
        labels.append(lab)
    groups = sorted(set(labels))
    fold_of = {g: i % H4_FOLDS for i, g in enumerate(groups)}
    cases = [{**c, "label": lab, "fold": fold_of[lab]} for c, lab in zip(base_cases, labels)]

    blocks = []
    for s0 in seed_blocks:
        a = [_h4_row(c, run_twin(state, c["scenarios"], c["hidden"], sandbox, None, seed=s0 + i, samples=samples,
                                 include_measured_time=False))
             for i, c in enumerate(cases)]
        b = []
        for k in range(H4_FOLDS):
            hist = history_from([x["_cmp"] for x in a if x["fold"] != k])
            for i, c in enumerate(cases):
                if c["fold"] == k:
                    b.append(_h4_row(c, run_twin(state, c["scenarios"], c["hidden"], sandbox, hist,
                                                 seed=s0 + 50_000 + i, samples=samples, include_measured_time=False)))
        # unseen fault types: learn only from cases WITHOUT hidden faults, evaluate on the hidden-fault cases
        seen = history_from([x["_cmp"] for x, c in zip(a, cases) if not c["hidden"]])
        unseen = [_h4_row(c, run_twin(state, c["scenarios"], c["hidden"], sandbox, seen, seed=s0 + 70_000 + i,
                                      samples=samples, include_measured_time=False))
                  for i, c in enumerate(cases) if c["hidden"]]
        blocks.append({"seed0": s0, "a": a, "b": b, "acc_a": accuracy([x["_cmp"] for x in a]),
                       "acc_b": accuracy([x["_cmp"] for x in b]), "unseen": unseen,
                       "acc_unseen": accuracy([x["_cmp"] for x in unseen]),
                       "calibration": history_from([x["_cmp"] for x in a])["steps"]})
    pooled_a = accuracy([x["_cmp"] for bl in blocks for x in bl["a"]])
    pooled_b = accuracy([x["_cmp"] for bl in blocks for x in bl["b"]])
    pooled_unseen = accuracy([x["_cmp"] for bl in blocks for x in bl["unseen"]])

    def spread(key, which):
        vals = [bl[which][key] for bl in blocks if bl[which][key] is not None]
        return {"mean": round(sum(vals) / len(vals), 4), "min": min(vals), "max": max(vals), "per_block": vals} if vals else None

    per_block = {k: {"uncalibrated": spread(k, "acc_a"), "calibrated": spread(k, "acc_b")}
                 for k in ("accuracy", "rto_mae_min", "interval_coverage", "conformal_coverage", "brier")}
    # paired comparison of absolute RTO error per case and seed block (same case, uncalibrated vs calibrated)
    paired = []
    for bl in blocks:
        ua = {x["case"]: x for x in bl["a"]}
        for x in bl["b"]:
            u = ua[x["case"]]
            if x["rto_error_min"] is not None and u["rto_error_min"] is not None:
                paired.append(abs(u["rto_error_min"]) - abs(x["rto_error_min"]))
    improvement = {"n": len(paired), "mean_abs_error_reduction_min": round(sum(paired) / len(paired), 4) if paired else None,
                   "ci95": bootstrap_ci(paired) if len(paired) >= 5 else None,
                   "share_improved": round(sum(d > 0 for d in paired) / len(paired), 4) if paired else None}
    first = blocks[0]
    a_rows, b_rows, u_rows = first["a"], first["b"], first["unseen"]
    for bl in blocks:
        for x in bl["a"] + bl["b"] + bl["unseen"]:
            x.pop("_cmp", None)
    return {"cases": len(cases), "folds": H4_FOLDS, "seed_blocks": list(seed_blocks),
            "uncalibrated": pooled_a, "calibrated": pooled_b, "per_block": per_block, "paired_improvement": improvement,
            "unseen_fault_types": {"accuracy": pooled_unseen, "runs": u_rows,
                                   "design": "calibrated only on cases without hidden faults; evaluated on every hidden-fault case"},
            "calibration_curve": pooled_b["reliability"],
            "scope": ("predicts recovery outcomes in this controlled simulation environment; it is NOT a claim about "
                      "real AWS/Azure recovery"),
            "calibration": {k: {kk: v[kk] for kk in ("n", "mean_ratio", "p10", "p90")} for k, v in first["calibration"].items()},
            "runs_uncalibrated": a_rows, "runs_calibrated": sorted(b_rows, key=lambda x: x["case"]),
            "ground_truth": ("synthetic: rehearsal step times = model x deterministic per-seed clock factor in [0.90, 1.25] "
                             "(the twin's prior is uniform [0.85, 1.15]) plus hidden faults. Measured restore wall-clock time "
                             "is excluded here so the experiment is bit-for-bit reproducible (it is included in API rehearsals)."),
            "summary": {"h4_cases": len(cases), "h4_folds": H4_FOLDS, "h4_seed_blocks": len(seed_blocks),
                        "h4_decision_accuracy": pooled_b["accuracy"],
                        "h4_false_positives": pooled_b["confusion"]["FP"], "h4_false_negatives": pooled_b["confusion"]["FN"],
                        "h4_rto_mae_uncalibrated": pooled_a["rto_mae_min"], "h4_rto_mae_calibrated": pooled_b["rto_mae_min"],
                        "h4_rto_mae_reduction_ci95": improvement["ci95"],
                        "h4_coverage_uncalibrated": pooled_a["interval_coverage"], "h4_coverage_calibrated": pooled_b["interval_coverage"],
                        "h4_conformal_coverage": pooled_b["conformal_coverage"],
                        "h4_brier_uncalibrated": pooled_a["brier"], "h4_brier_calibrated": pooled_b["brier"],
                        "h4_unseen_accuracy": pooled_unseen["accuracy"], "h4_unseen_brier": pooled_unseen["brier"],
                        "h4_unseen_false_positives": pooled_unseen["confusion"]["FP"]}}


# ---------------------------------------------------------------------------- H5: recovery trust

def run_h5(state: AppState, sandbox: Path) -> dict:
    """Which backup faults does checksum verification catch, and which only a restore test catches?"""
    import hashlib
    import json
    import shutil
    import uuid

    from .simulator import apply_scenario, resolve_params
    from .trust import restore_test
    db = next((c for c in sorted(state.components.values(), key=lambda c: c.key) if c.type == "database"), None)
    if db is None or not state.backups_for(db.id):
        return {"rows": [], "summary": {"h5_faults": 0, "h5_detected_by_checksum": 0, "h5_detected_by_restore_test": 0,
                                        "h5_false_alarms": 0}}
    box = Path(sandbox) / f"h5_{uuid.uuid4().hex}"
    rows = []
    try:
        variants = [("no fault", None, None), ("byte flipped after backup", "backup_corruption", {}),
                    ("truncated dump, checksum taken after damage", "silent_backup_corruption", {"mode": "truncated"}),
                    ("altered row, checksum taken after damage", "silent_backup_corruption", {"mode": "altered_row"})]
        for fmt in ("with source manifest", "legacy dump (no manifest)"):
            for label, sc, params in variants:
                s = state.clone()
                b = s.backups_for(db.id)[0]
                if fmt.startswith("legacy"):
                    try:
                        doc = json.loads(Path(b.path).read_bytes().decode("utf-8"))
                    except (OSError, ValueError, UnicodeDecodeError):
                        continue
                    doc.pop("manifest", None)
                    doc["format"] = "dri-simulated-dump/1"
                    box.mkdir(parents=True, exist_ok=True)
                    dst = box / f"legacy_{uuid.uuid4().hex}.json"
                    content = json.dumps(doc, sort_keys=True).encode()
                    dst.write_bytes(content)
                    b.path, b.sha256, b.size_bytes = str(dst), hashlib.sha256(content).hexdigest(), len(content)
                if sc:
                    apply_scenario(s, sc, resolve_params(s, sc, params), box / uuid.uuid4().hex)
                b = s.backups_for(db.id)[0]
                cs_ok = BackupVerifier().verify(b)["valid"]
                rt = restore_test(b.path, db.primary.get("schema_version"), s.now) if cs_ok else None
                full_ok = bool(cs_ok and rt and rt["valid"])
                faulty = sc is not None
                rows.append({"dump": fmt, "fault": label, "faulty": faulty,
                             "checksum_says_valid": cs_ok, "restore_test_says_valid": full_ok,
                             "detected_by_checksum": faulty and not cs_ok, "detected_by_restore_test": faulty and not full_ok,
                             "false_alarm": (not faulty) and not full_ok,
                             "failed_checks": [c["id"] for c in (rt["checks"] if rt else []) if c["status"] == "fail"]})
    finally:
        shutil.rmtree(box, ignore_errors=True)
    faults = [r for r in rows if r["faulty"]]
    return {"rows": rows, "summary": {
        "h5_faults": len(faults),
        "h5_detected_by_checksum": sum(r["detected_by_checksum"] for r in faults),
        "h5_detected_by_restore_test": sum(r["detected_by_restore_test"] for r in faults),
        "h5_false_alarms": sum(r["false_alarm"] for r in rows)}}
