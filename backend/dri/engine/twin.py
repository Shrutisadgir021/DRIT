"""DR Digital Twin: predict a recovery, rehearse it, and measure how good the prediction was.

Model.  The twin's model of the application is the AppState as monitoring reports it (components, dependency
graph, capacity, replication state, configuration, credentials, backups). Failure scenarios, alone or combined,
are applied to an isolated copy.

Predict.  On that observed model the twin runs the full readiness + optimization pipeline and then a Monte Carlo
simulation of the selected recovery plan: each step's duration is the modelled duration times a factor drawn from
the twin's uncertainty model. The uncertainty model starts as a stated prior and is CALIBRATED from earlier
rehearsals and failover drills (empirical actual/predicted ratios per step kind).

Rehearse.  The rehearsal executes every candidate recovery plan step by step against the TRUE state in a sandbox:
real backup restores and SQL test transactions (trust engine), capacity allocation, authorization, replica promotion,
service start-up in dependency order and DNS cutover. Step durations come from the same simulated clock as the
failover orchestrator. Hidden faults represent conditions monitoring does not report (e.g. a replica that reports
1 min lag but is 20 min behind); they change only the true state, so the twin can be wrong, and that error is measured.

Compare.  Predicted vs actual: success (confusion matrix), RTO point error, whether the actual RTO fell inside the
predicted p10-p90 interval, and RPO error.

Everything here is SIMULATED. No cloud API is called.
"""
from __future__ import annotations

import hashlib
import math
import random
import shutil
import statistics
import uuid
from itertools import combinations
from pathlib import Path

from .checks import BackupVerifier, credential_state, path_test
from .graph import entry_points
from .optimizer import latency_factor
from .pipeline import evaluate_state
from .simulator import SCENARIOS, ScenarioError, apply_scenario, resolve_params
from .state import AppState
from .trust import measured, restore_test, summarize

TWIN_LABEL = ("SIMULATED: digital-twin prediction and sandbox rehearsal in a controlled simulation environment. "
              "Step durations come from a simulated clock; restore steps add the restore time measured on this machine. "
              "This is not a prediction of real AWS/Azure recovery.")
MAX_SCENARIOS = 4
DEFAULT_SAMPLES = 2000
MIN_CALIBRATION_SAMPLES = 5
# prior uncertainty of the uncalibrated twin: modelled duration +/- 15 %, uniform
PRIOR_LOW, PRIOR_HIGH = 0.85, 1.15

HIDDEN_FAULTS = {
    "misreported_replication_lag": {
        "name": "Replica lag under-reported by monitoring",
        "expected": "Twin predicts a small RPO; the rehearsal measures the true lag and can miss the RPO.",
        "params": {"true_lag_min": {"type": "number", "default": 20}}},
    "slow_restore_throughput": {
        "name": "Real restore throughput lower than modelled",
        "expected": "Backup restoration takes longer than predicted.",
        "params": {"factor": {"type": "number", "default": 0.4}}},
    "slow_cloud_provisioning": {
        "name": "Recovery-cloud provisioning / scaling slower than modelled",
        "expected": "Provision and scale steps take longer than predicted.",
        "params": {"factor": {"type": "number", "default": 1.8}}},
    "dns_propagation_delay": {
        "name": "DNS propagation slower than modelled",
        "expected": "Cutover takes extra minutes.",
        "params": {"extra_min": {"type": "number", "default": 4}}},
}


class TwinError(ValueError):
    pass


def clock_factor(seed: int | str, i: int) -> float:
    """Simulated clock: same distribution as the failover orchestrator (uniform 0.90-1.25, deterministic)."""
    u = int(hashlib.sha256(f"rehearsal:{seed}:{i}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return round(0.9 + 0.35 * u, 4)


# ---------------------------------------------------------------------------- composing scenarios


def _resolve_hidden(h: dict) -> tuple[str, dict]:
    hid = h.get("fault")
    if hid not in HIDDEN_FAULTS:
        raise TwinError(f"unknown hidden fault '{hid}'")
    spec = HIDDEN_FAULTS[hid]["params"]
    params = dict(h.get("parameters") or {})
    unknown = set(params) - set(spec)
    if unknown:
        raise TwinError(f"unknown parameter(s) for {hid}: {', '.join(sorted(unknown))}")
    out = {}
    for k, sp in spec.items():
        try:
            v = float(sp["default"] if params.get(k) is None else params[k])
        except (TypeError, ValueError):
            raise TwinError(f"{k} must be a number") from None
        if v < 0 or (k == "factor" and v == 0):
            raise TwinError(f"{k} must be > 0" if k == "factor" else f"{k} must be >= 0")
        out[k] = v
    return hid, out


def compose(base: AppState, scenarios: list[dict], hidden: list[dict], sandbox: Path) -> dict:
    """Apply scenarios (observed by monitoring) and hidden faults (truth only) to an isolated copy."""
    if len(scenarios) > MAX_SCENARIOS or len(hidden) > MAX_SCENARIOS:
        raise TwinError(f"at most {MAX_SCENARIOS} scenarios and {MAX_SCENARIOS} hidden faults can be combined")
    state = base.clone()
    mutations, resolved = [], []
    for sc in scenarios:
        sid = sc.get("scenario")
        try:
            p = resolve_params(state, sid, sc.get("parameters"))
            mutations += apply_scenario(state, sid, p, sandbox)
        except ScenarioError as e:
            raise TwinError(str(e)) from None
        resolved.append({"scenario": sid, "parameters": p})
    truth = {"replication_lag": {}, "restore_rate_factor": 1.0, "step_factor": {}, "step_extra_min": {}}
    hidden_resolved, hidden_log = [], []
    for h in hidden:
        hid, p = _resolve_hidden(h)
        hidden_resolved.append({"fault": hid, "parameters": p})
        if hid == "misreported_replication_lag":
            for c in state.components.values():
                if c.type == "database":
                    truth["replication_lag"][c.key] = p["true_lag_min"]
            hidden_log.append(f"Hidden: replicas are really {p['true_lag_min']:g} min behind; monitoring still reports the old lag.")
        elif hid == "slow_restore_throughput":
            truth["restore_rate_factor"] *= p["factor"]
            hidden_log.append(f"Hidden: real restore throughput is {p['factor']:g} x the modelled rate.")
        elif hid == "slow_cloud_provisioning":
            for k in ("provision", "scale"):
                truth["step_factor"][k] = truth["step_factor"].get(k, 1.0) * p["factor"]
            hidden_log.append(f"Hidden: provisioning and scaling take {p['factor']:g} x the modelled time.")
        elif hid == "dns_propagation_delay":
            truth["step_extra_min"]["cutover"] = truth["step_extra_min"].get("cutover", 0.0) + p["extra_min"]
            hidden_log.append(f"Hidden: DNS cutover needs {p['extra_min']:g} extra min to propagate.")
    return {"state": state, "mutations": mutations, "scenarios": resolved, "hidden": hidden_resolved,
            "hidden_log": hidden_log, "truth": truth}


# ---------------------------------------------------------------------------- calibration


def calibration_from(samples: list[dict]) -> dict:
    """samples: [{kind, predicted, actual}] -> per step kind: n, mean ratio, p10, p90, ratios."""
    by: dict[str, list[float]] = {}
    for s in samples:
        if s.get("predicted") and s["predicted"] > 0 and s.get("actual") is not None:
            by.setdefault(s["kind"], []).append(float(s["actual"]) / float(s["predicted"]))
    out = {}
    for k, rs in sorted(by.items()):
        rs_sorted = sorted(rs)
        out[k] = {"n": len(rs), "mean_ratio": round(statistics.fmean(rs), 4),
                  "p10": round(_quantile(rs_sorted, 0.1), 4), "p90": round(_quantile(rs_sorted, 0.9), 4),
                  "ratios": [round(r, 4) for r in rs[-500:]]}
    return out


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return math.nan
    pos = q * (len(sorted_vals) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _calibrated(cal: dict, kind: str) -> dict | None:
    c = (cal or {}).get(kind)
    return c if c and c["n"] >= MIN_CALIBRATION_SAMPLES else None


# ---------------------------------------------------------------------------- prediction


MIN_CONFORMAL = 10
CONFORMAL_ALPHA = 0.2           # 80 % interval, same nominal level as p10-p90
UNSEEN_PRIOR = (1, 19)           # Beta prior on "a plan the twin approves fails for a reason it cannot see": 5 %


def history_from(comparisons: list[dict], drills: list[dict] | None = None) -> dict:
    """What the twin learns from earlier rehearsals (and failover drills):
    steps          actual/predicted ratio per step kind (calibrates the Monte Carlo)
    rto_ratios     actual / modelled (uncalibrated) total RTO of the selected plan (split-conformal interval)
    rpo_residuals  actual - predicted RPO (minutes)
    unseen         n approved plans, k of them did not complete or missed RTO/RPO (failures the twin could not observe);
                   P(unseen failure) = (k + 1) / (n + 20), a Beta(1, 19) prior updated with this history"""
    samples, rto_ratios, rpo_res, n, k = [], [], [], 0, 0
    for c in comparisons:
        samples += c.get("step_ratios", [])
        r = c.get("rto_base_ratio", c.get("rto_ratio"))
        if r is not None:
            rto_ratios.append(float(r))
        if c.get("rpo_error_min") is not None:
            rpo_res.append(float(c["rpo_error_min"]))
        if c.get("predicted_success"):
            n += 1
            # approved plans that did not meet the objectives: failures the twin could not see (e.g. hidden faults)
            k += 1 if (c.get("selected_completed") is False or c.get("actual_success") is False) else 0
    for d in drills or []:
        samples += d.get("step_ratios", [])
        if d.get("rto_ratio") is not None:  # drills: actual / modelled RTO, same definition as rto_base_ratio
            rto_ratios.append(float(d["rto_ratio"]))
    return {"steps": calibration_from(samples), "rto_ratios": rto_ratios, "rpo_residuals": rpo_res,
            "unseen": {"n": n, "k": k}}


def _hist(calibration: dict | None) -> dict:
    """Accept either a history dict or (backward compatible) a bare step calibration."""
    if calibration and "steps" in calibration:
        return calibration
    return {"steps": calibration or {}, "rto_ratios": [], "rpo_residuals": [], "unseen": {"n": 0, "k": 0}}


def conformal_interval(point: float, ratios: list[float], alpha: float = CONFORMAL_ALPHA) -> dict | None:
    """Split-conformal prediction interval for total RTO from earlier actual/predicted ratios.
    Finite-sample coverage >= 1 - alpha if past and future runs are exchangeable."""
    n = len(ratios)
    if n < MIN_CONFORMAL:
        return None
    r = sorted(ratios)
    lo_k = math.floor((n + 1) * alpha / 2)
    hi_k = math.ceil((n + 1) * (1 - alpha / 2))
    if lo_k < 1 or hi_k > n:
        return None
    return {"low": round(point * r[lo_k - 1], 3), "high": round(point * r[hi_k - 1], 3), "n": n, "level": 1 - alpha}


def monte_carlo(steps: list[dict], max_rto: float, calibration: dict | None, samples: int, seed: str,
                max_rpo: float | None = None, rpo: float | None = None, rpo_residuals: list[float] | None = None) -> dict:
    cal = _hist(calibration)["steps"]
    rng = random.Random(seed)
    used = {}
    point = 0.0
    for st in steps:
        c = _calibrated(cal, st["kind"])
        used[st["kind"]] = "calibrated" if c else "prior"
        point += st["predicted_min"] * (c["mean_ratio"] if c else 1.0)
    use_rpo = rpo_residuals if rpo_residuals and len(rpo_residuals) >= MIN_CALIBRATION_SAMPLES else None
    totals, ok_rto, ok_both = [], 0, 0
    for _ in range(samples):
        t = 0.0
        for st in steps:
            c = _calibrated(cal, st["kind"])
            f = rng.choice(c["ratios"]) if c else rng.uniform(PRIOR_LOW, PRIOR_HIGH)
            t += st["predicted_min"] * f
        totals.append(t)
        meets_rto = t <= max_rto + 1e-9
        ok_rto += meets_rto
        if rpo is None or max_rpo is None:
            ok_both += meets_rto
        else:
            r = rpo + (rng.choice(use_rpo) if use_rpo else 0.0)
            ok_both += meets_rto and r <= max_rpo + 1e-9
    totals.sort()
    n = len(totals) or 1
    return {"rto_point": round(point, 3), "rto_mean": round(statistics.fmean(totals), 3) if totals else 0.0,
            "rto_p10": round(_quantile(totals, 0.1), 3) if totals else 0.0,
            "rto_p50": round(_quantile(totals, 0.5), 3) if totals else 0.0,
            "rto_p90": round(_quantile(totals, 0.9), 3) if totals else 0.0,
            "p_meets_rto": round(ok_rto / n, 4), "p_meets_rto_and_rpo": round(ok_both / n, 4),
            "samples": samples, "uncertainty_source": {**used, "rpo": "calibrated" if use_rpo else "point"}}


def predict(observed: AppState, calibration: dict | None = None, samples: int = DEFAULT_SAMPLES, seed: str = "twin") -> dict:
    h = _hist(calibration)
    ev = evaluate_state(observed)
    opt, rd = ev["optimization"], ev["readiness"]
    max_rto, max_rpo = float(observed.policy["max_rto_min"]), float(observed.policy["max_rpo_min"])
    plans = []
    for s in opt["strategies"]:
        rpo = None if s["rpo_unbounded"] else s["predicted_rpo_min"]
        mc = monte_carlo(s["steps"], max_rto, h, samples, f"{seed}:{s['type']}", max_rpo, rpo,
                         h["rpo_residuals"] if s["type"] != "backup_restore" else None)
        conf = conformal_interval(s["predicted_rto_min"], h["rto_ratios"])  # residuals are relative to the model RTO
        plans.append({"type": s["type"], "name": s["name"], "feasible": s["feasible"], "cost": s["cost"]["total"],
                      "predicted_rto_min": s["predicted_rto_min"], "predicted_rpo_min": s["predicted_rpo_min"],
                      "rpo_unbounded": s["rpo_unbounded"], "rejection_reasons": s["rejection_reasons"], **mc,
                      "rto_conformal": conf})
    sel = next((p for p in plans if p["type"] == opt["selected_strategy"]), None)
    approvable = ev["final_decision"] == "RECOVERY_APPROVABLE"
    a0, b0 = UNSEEN_PRIOR
    p_unseen = (h["unseen"]["k"] + a0) / (h["unseen"]["n"] + a0 + b0)
    p_success = round((1 - p_unseen) * sel["p_meets_rto_and_rpo"], 4) if approvable and sel else 0.0
    return {
        "policy": {"max_rto_min": max_rto, "max_rpo_min": max_rpo, "budget": float(observed.policy["budget"])},
        "final_decision": ev["final_decision"], "selected_strategy": opt["selected_strategy"],
        "readiness": {"score": rd["score"], "status": rd["status"], "blockers": [b["message"] for b in rd["blockers"]]},
        "predicts_success": approvable,
        "p_success": p_success,
        "p_success_model": {"p_meets_rto_and_rpo": sel["p_meets_rto_and_rpo"] if sel else None,
                            "p_unseen_failure": round(p_unseen, 4),
                            "unseen_basis": (f"Beta({a0},{b0}) prior + {h['unseen']['k']} of {h['unseen']['n']} approved plans "
                                             "that did not complete or missed their objectives (hidden faults)")},
        "selected": sel, "plans": plans, "explanation": opt["explanation"],
        "history_size": {"step_samples": sum(v["n"] for v in h["steps"].values()), "rto_ratios": len(h["rto_ratios"]),
                         "rpo_residuals": len(h["rpo_residuals"]), "approved_runs": h["unseen"]["n"]},
        "_strategies": opt["strategies"],  # internal: step plans for the rehearsal (removed before returning)
    }


# ---------------------------------------------------------------------------- rehearsal (ground truth)


def _authorize(true: AppState) -> str | None:
    env = true.recovery_env.attributes
    if not env.get("network_up", True):
        return "recovery cloud network unreachable"
    st, detail = credential_state(env, true.now)
    if st == "fail":
        return f"recovery cloud rejected the service principal ({detail})"
    missing = sorted(set(env.get("required_permissions", [])) - set(env.get("granted_permissions", [])))
    if missing:
        return f"recovery role is missing permissions: {', '.join(missing)}"
    return None


def rehearse_plan(true: AppState, truth: dict, strategy: dict, params: dict, seed, bv: BackupVerifier,
                  restore_engine=None) -> dict:
    """Execute one recovery plan step by step on the true state. Returns steps, actual RTO/RPO, success."""
    steps = []
    data = sorted((c for c in true.components.values() if c.is_data), key=lambda c: c.key)
    f_lat = latency_factor(true)
    measured_rpo = []
    failed = None

    def done(i, st, actual, detail, **kw):
        steps.append({"step": i + 1, "name": st["name"], "kind": st["kind"], "status": "done", "predicted_min": st["predicted_min"],
                      "actual_min": round(actual, 3), "detail": detail, **kw})

    def fail(i, st, detail, **kw):
        steps.append({"step": i + 1, "name": st["name"], "kind": st["kind"], "status": "failed", "predicted_min": st["predicted_min"],
                      "actual_min": None, "detail": detail, **kw})
        return detail

    why = _authorize(true)
    if why:
        failed = why
        steps.append({"step": 0, "name": "Authorize against the recovery cloud", "kind": "authorize", "status": "failed",
                      "predicted_min": 0.0, "actual_min": None, "detail": why})
    hosted = sum(c.recovery_vcpu for c in true.components.values() if c.is_hosted)
    need = hosted * (1.0 - float(params.get("standby_fraction", 0.0)))
    avail = float(true.recovery_env.attributes.get("available_vcpu", 0))
    for i, st in enumerate(strategy["steps"]):
        if failed:
            break
        k = st["kind"]
        clock = clock_factor(seed, i) * truth["step_factor"].get(k, 1.0)
        actual = st["predicted_min"] * clock + truth["step_extra_min"].get(k, 0.0)
        if k in ("provision", "scale"):
            if need > avail + 1e-9:
                failed = fail(i, st, f"capacity allocation failed: {need:g} vCPU requested, {avail:g} available")
                continue
            done(i, st, actual, f"{need:g} vCPU allocated in the recovery cloud")
        elif k == "promote":
            bad = []
            for c in data:
                if c.type != "database":
                    continue
                if c.recovery.get("status", "healthy") != "healthy":
                    bad.append(f"{c.name} replica is {c.recovery.get('status')}")
                elif c.recovery.get("replication_status", "healthy") != "healthy":
                    bad.append(f"{c.name} replication is {c.recovery.get('replication_status')}")
                elif c.primary.get("schema_version") != c.recovery.get("schema_version"):
                    bad.append(f"{c.name} replica schema {c.recovery.get('schema_version')} != {c.primary.get('schema_version')}")
                else:
                    measured_rpo.append(float(truth["replication_lag"].get(c.key, c.recovery.get("replication_lag_min", 0.0))))
            if bad:
                failed = fail(i, st, "replica promotion failed: " + "; ".join(bad))
                continue
            done(i, st, actual, "replicas promoted; data-loss window = true replica lag")
        elif k == "restore":
            c = true.comp_by_key(st["component"])
            b = next((x for x in true.backups if x.id == st.get("backup_id")), None)
            if b is None:
                failed = fail(i, st, "no recovery point to restore")
                continue
            v = bv.verify(b)
            if not v["valid"]:
                failed = fail(i, st, "backup failed SHA-256 verification")
                continue
            rep = restore_test(b.path, c.primary.get("schema_version") if c.type == "database" else None, true.now,
                               restore_engine)
            rate = float(params.get("restore_gb_per_min", 1.0)) * truth["restore_rate_factor"]
            # real, measured part of the restore (excluded in research runs so that results are bit-for-bit reproducible)
            wall_min = ((rep["timings"].get("total_ms") or 0.0) / 60000.0) if truth.get("include_measured_time", True) else 0.0
            actual = (c.data_size_gb / rate) * f_lat * clock_factor(seed, i) + truth["step_extra_min"].get(k, 0.0) + wall_min
            if not rep["valid"]:
                failed = fail(i, st, "restored data failed the restore test", restore_test=summarize(rep))
                continue
            if rep["measured_rpo_min"] is not None:
                measured_rpo.append(rep["measured_rpo_min"])
            done(i, st, actual, f"{rep['restored_rows']} rows restored into {rep['engine_label']} and verified; "
                 "test transactions passed", restore_test=summarize(rep), restore_measured=measured(rep),
                 actual_sources={"simulated_clock_min": round(actual - wall_min, 4), "measured_restore_min": round(wall_min, 6)})
        elif k == "verify":
            pt = path_test(true, "recovery")
            if not pt["passed"]:
                failed = fail(i, st, "services did not come up healthy: " + "; ".join(pt["failures"]))
                continue
            done(i, st, actual, "all services started in dependency order and passed health checks")
        elif k == "cutover":
            ents = [true.components[e] for e in entry_points(true)]
            missing = [c.name for c in ents if not c.recovery.get("dns_configured", True)]
            if missing:
                failed = fail(i, st, "DNS cutover failed: no failover record for " + ", ".join(missing))
                continue
            done(i, st, actual, "traffic redirected (simulated)")
        else:
            done(i, st, actual, "")
    completed = failed is None
    rto = round(sum(s["actual_min"] or 0 for s in steps), 3) if completed else None
    rpo = round(max(measured_rpo), 2) if completed and measured_rpo else (0.0 if completed else None)
    pol = true.policy
    within = bool(completed and rto <= float(pol["max_rto_min"]) + 1e-9 and rpo <= float(pol["max_rpo_min"]) + 1e-9)
    return {"type": strategy["type"], "name": strategy["name"], "completed": completed, "failure": failed,
            "actual_rto_min": rto, "actual_rpo_min": rpo, "within_objectives": within,
            "within_budget": strategy["cost"]["total"] <= float(pol["budget"]) + 1e-9, "steps": steps}


def rehearse(true: AppState, truth: dict, strategies: list[dict], seed, restore_engine=None) -> list[dict]:
    bv = BackupVerifier()
    params = {s.type: s.params for s in true.strategies}
    return [rehearse_plan(true, truth, s, params.get(s["type"], {}), seed, bv, restore_engine) for s in strategies]


# ---------------------------------------------------------------------------- compare


def compare(prediction: dict, rehearsals: list[dict]) -> dict:
    sel_type = prediction["selected_strategy"]
    by = {r["type"]: r for r in rehearsals}
    any_ok = any(r["within_objectives"] and r["within_budget"] for r in rehearsals)
    if sel_type:
        actual_success = by[sel_type]["within_objectives"]
    else:
        actual_success = any_ok
    pred = prediction["predicts_success"]
    cls = ("TP" if pred and actual_success else "FP" if pred else "FN" if actual_success else "TN")
    out = {"predicted_success": pred, "actual_success": actual_success, "outcome": cls,
           "correct": cls in ("TP", "TN"), "any_plan_would_succeed": any_ok, "rto_error_min": None, "rto_abs_pct_error": None,
           "rto_in_p10_p90": None, "rto_in_conformal": None, "rto_ratio": None, "rpo_error_min": None, "step_ratios": [],
           "p_success": prediction.get("p_success"), "selected_completed": by[sel_type]["completed"] if sel_type else None}
    if sel_type:
        r, p = by[sel_type], prediction["selected"]
        if r["completed"]:
            err = r["actual_rto_min"] - p["rto_point"]
            out["rto_error_min"] = round(err, 3)
            out["rto_ratio"] = round(r["actual_rto_min"] / p["rto_point"], 6) if p["rto_point"] else None
            # residual against the MODEL's RTO (independent of calibration), so conformal residuals stay exchangeable
            out["rto_base_ratio"] = (round(r["actual_rto_min"] / p["predicted_rto_min"], 6)
                                     if p.get("predicted_rto_min") else None)
            out["rto_abs_pct_error"] = round(100 * abs(err) / r["actual_rto_min"], 2) if r["actual_rto_min"] else None
            out["rto_in_p10_p90"] = p["rto_p10"] - 1e-9 <= r["actual_rto_min"] <= p["rto_p90"] + 1e-9
            cf = p.get("rto_conformal")
            if cf:
                out["rto_in_conformal"] = cf["low"] - 1e-9 <= r["actual_rto_min"] <= cf["high"] + 1e-9
                out["conformal_width"] = round(cf["high"] - cf["low"], 3)
            if p["predicted_rpo_min"] is not None and r["actual_rpo_min"] is not None:
                out["rpo_error_min"] = round(r["actual_rpo_min"] - p["predicted_rpo_min"], 2)
            out["step_ratios"] = [{"kind": s["kind"], "predicted": s["predicted_min"], "actual": s["actual_min"]}
                                  for s in r["steps"] if s["status"] == "done" and s["predicted_min"] > 0]
            if pred and not actual_success:
                pol = prediction["policy"]
                why = []
                if r["actual_rto_min"] > pol["max_rto_min"] + 1e-9:
                    why.append(f"actual RTO {r['actual_rto_min']:g} min > {pol['max_rto_min']:g} min (predicted {p['rto_point']:g})")
                if r["actual_rpo_min"] > pol["max_rpo_min"] + 1e-9:
                    why.append(f"actual RPO {r['actual_rpo_min']:g} min > {pol['max_rpo_min']:g} min "
                               f"(predicted {p['predicted_rpo_min']})")
                out["why_prediction_failed"] = "recovery completed but missed objectives: " + "; ".join(why)
        elif pred:
            out["why_prediction_failed"] = r["failure"]
    return out


def run_twin(base: AppState, scenarios: list[dict], hidden: list[dict], sandbox_root: Path, calibration: dict | None = None,
             seed: int | str = 1, samples: int = DEFAULT_SAMPLES, rehearse_too: bool = True, restore_engine=None,
             include_measured_time: bool = True) -> dict:
    sandbox = Path(sandbox_root) / f"twin_{uuid.uuid4().hex}"
    try:
        comp = compose(base, scenarios, hidden, sandbox)
        observed = comp["state"]
        pred = predict(observed, calibration, samples, seed=f"{seed}")
        strategies = pred.pop("_strategies")
        out = {"label": TWIN_LABEL, "simulated": True, "reference_time": base.now.isoformat() + "Z",
               "scenarios": comp["scenarios"], "hidden": comp["hidden"], "mutations": comp["mutations"],
               "hidden_mutations": comp["hidden_log"], "seed": seed,
               "calibration_in_use": {k: {kk: v[kk] for kk in ("n", "mean_ratio", "p10", "p90")}
                                      for k, v in _hist(calibration)["steps"].items() if v["n"] >= MIN_CALIBRATION_SAMPLES},
               "prediction": pred}
        if rehearse_too:
            truth = {**comp["truth"], "include_measured_time": include_measured_time}
            rh = rehearse(observed, truth, strategies, seed, restore_engine)
            out["restore_engine"] = (restore_engine.label if restore_engine else "SQLite in-memory database")
            out["rehearsal"] = rh
            out["comparison"] = compare(pred, rh)
        return out
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


# ---------------------------------------------------------------------------- compound-failure matrix


def compound_matrix(base: AppState, sandbox_root: Path, scenario_ids: list[str] | None = None) -> dict:
    """Decision for every single scenario and every pair. Flags pairs that fail although each single one is recoverable."""
    ids = list(scenario_ids or SCENARIOS)
    unknown = [s for s in ids if s not in SCENARIOS]
    if unknown:
        raise TwinError(f"unknown scenario(s): {', '.join(unknown)}")
    single = {}
    for s in ids:
        try:
            r = run_twin(base, [{"scenario": s}], [], sandbox_root, rehearse_too=False, samples=200)
            single[s] = {"decision": r["prediction"]["final_decision"], "strategy": r["prediction"]["selected_strategy"]}
        except TwinError as e:
            single[s] = {"decision": "NOT_APPLICABLE", "strategy": None, "error": str(e)}
    pairs = []
    for a, b in combinations(ids, 2):
        try:
            r = run_twin(base, [{"scenario": a}, {"scenario": b}], [], sandbox_root, rehearse_too=False, samples=200)
        except TwinError as e:  # e.g. two corruptions of the same backup file cannot both be applied
            pairs.append({"a": a, "b": b, "decision": "NOT_APPLICABLE", "strategy": None, "emergent": False, "error": str(e)})
            continue
        d = r["prediction"]["final_decision"]
        both_ok = single[a]["decision"] == "RECOVERY_APPROVABLE" and single[b]["decision"] == "RECOVERY_APPROVABLE"
        pairs.append({"a": a, "b": b, "decision": d, "strategy": r["prediction"]["selected_strategy"],
                      "emergent": both_ok and d != "RECOVERY_APPROVABLE"})
    valid = [p for p in pairs if p["decision"] != "NOT_APPLICABLE"]
    return {"label": TWIN_LABEL, "scenarios": ids, "single": single, "pairs": pairs,
            "summary": {"pairs": len(valid), "not_applicable": len(pairs) - len(valid),
                        "pairs_approvable": sum(p["decision"] == "RECOVERY_APPROVABLE" for p in valid),
                        "single_approvable": sum(v["decision"] == "RECOVERY_APPROVABLE" for v in single.values()),
                        "emergent_failures": sum(p["emergent"] for p in valid)}}


# ---------------------------------------------------------------------------- accuracy over many runs


def accuracy(comparisons: list[dict]) -> dict:
    n = len(comparisons)
    cm = {k: sum(c["outcome"] == k for c in comparisons) for k in ("TP", "FP", "TN", "FN")}
    rto_err = [c["rto_error_min"] for c in comparisons if c.get("rto_error_min") is not None]
    pct = [c["rto_abs_pct_error"] for c in comparisons if c.get("rto_abs_pct_error") is not None]
    cov = [c["rto_in_p10_p90"] for c in comparisons if c.get("rto_in_p10_p90") is not None]
    rpo = [c["rpo_error_min"] for c in comparisons if c.get("rpo_error_min") is not None]
    prec = cm["TP"] / (cm["TP"] + cm["FP"]) if cm["TP"] + cm["FP"] else None
    rec = cm["TP"] / (cm["TP"] + cm["FN"]) if cm["TP"] + cm["FN"] else None
    mae = statistics.fmean(abs(e) for e in rto_err) if rto_err else None
    probs = [(float(c["p_success"]), 1.0 if c["actual_success"] else 0.0) for c in comparisons if c.get("p_success") is not None]
    conf = [c["rto_in_conformal"] for c in comparisons if c.get("rto_in_conformal") is not None]
    widths = [c["conformal_width"] for c in comparisons if c.get("conformal_width") is not None]
    bins = []
    for lo, hi in ((0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0001)):
        b = [(p, y) for p, y in probs if lo <= p < hi]
        if b:
            bins.append({"bin": f"{lo:.1f}-{min(hi, 1.0):.1f}", "n": len(b), "mean_predicted": round(statistics.fmean(p for p, _ in b), 4),
                         "observed_rate": round(statistics.fmean(y for _, y in b), 4)})
    extra = {"brier": round(statistics.fmean((p - y) ** 2 for p, y in probs), 4) if probs else None,
             "brier_baseline": (round(statistics.fmean((statistics.fmean(y for _, y in probs) - y) ** 2 for _, y in probs), 4)
                                if probs else None),
             "reliability": bins,
             "conformal_coverage": round(sum(conf) / len(conf), 4) if conf else None, "conformal_samples": len(conf),
             "conformal_width_mean": round(statistics.fmean(widths), 3) if widths else None}
    return {"runs": n, "confusion": cm, **extra,
            "accuracy": round((cm["TP"] + cm["TN"]) / n, 4) if n else None,
            "precision": round(prec, 4) if prec is not None else None,
            "recall": round(rec, 4) if rec is not None else None,
            "rto_samples": len(rto_err),
            "rto_mae_min": round(mae, 3) if mae is not None else None,
            "rto_mae_ci95": bootstrap_ci([abs(e) for e in rto_err]) if len(rto_err) >= 5 else None,
            "rto_bias_min": round(statistics.fmean(rto_err), 3) if rto_err else None,
            "rto_mape_pct": round(statistics.fmean(pct), 2) if pct else None,
            "interval_coverage": round(sum(cov) / len(cov), 4) if cov else None,
            "rpo_mae_min": round(statistics.fmean(abs(e) for e in rpo), 3) if rpo else None}


def bootstrap_ci(vals: list[float], reps: int = 1000, seed: int = 7) -> list[float]:
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choice(vals) for _ in vals) for _ in range(reps))
    return [round(_quantile(means, 0.025), 3), round(_quantile(means, 0.975), 3)]
