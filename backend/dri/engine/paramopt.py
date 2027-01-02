"""Parametric recovery-strategy optimization.

Decision variables
  replication family:  standby fraction f in [0, 1]      (1 = full standby, 0.25 = default warm standby, 0 = pilot light)
  backup family:       backup interval i in BACKUP_INTERVALS_MIN (minutes)

  minimize   C_total(x)
  subject to RTO(x) <= RTO_max, RPO(x) <= RPO_max, C_total(x) <= budget, risk(x) <= risk_max,
             vCPU to allocate at failover <= available recovery vCPU,
             no mandatory blocker that applies to the family.

One model.  Every candidate, including the three fixed strategies used for comparison, is evaluated by the same function:
the same cost estimator (cost.estimate, which prices backup runs for every backup-based strategy), the same step plan
(optimizer.plan_steps), the same risk rule and the same PLANNING RPO:
  replication: observed replica lag (unbounded if replication is broken),
  backup:      backup interval (worst-case data loss once backups run at that interval), only if a valid backup exists.
The readiness evaluator answers a different question ("can we recover right now?") and therefore uses the age of the
latest valid backup; both numbers are reported.

Interpolation models.  Step times between the measured anchors are a modelling assumption:
  linear        piecewise linear through full (f=1), warm (f=f_warm) and pilot light (f=0, provisioning + warm scale-up)
  conservative  no improvement until the next anchor is reached: between anchors the slower anchor's times apply
Savings found only between anchors therefore lie in [saving_conservative, saving_linear]. Both are reported.

Exactness.  Exhaustive enumeration is exact on the grid. Feasibility is monotone in f (RTO, risk and vCPU needed do not
increase with f; cost does not decrease), which is checked at run time; when it holds, the lower feasibility boundary is
refined by bisection, so the reported replication optimum is the continuous minimum to within 1e-6.
"""
from __future__ import annotations

import math

from .checks import BackupVerifier, CheckResult, has_usable_recovery_point, run_checks
from .cost import estimate
from .optimizer import DEFAULT_STRATEGIES, FAIL_RISK, WARN_RISK, plan_steps, predict_rpo
from .state import AppState, Strategy

BACKUP_INTERVALS_MIN = (5, 10, 15, 30, 60, 120, 240, 720, 1440)
RTO_SWEEP_MIN = (5, 8, 10, 12, 15, 20, 30, 45, 60, 90)
MODELS = ("linear", "conservative")
EPS = 1e-9
METHOD = ("exhaustive enumeration over a bounded grid (standby fraction step {step:g}; backup intervals "
          + ", ".join(map(str, BACKUP_INTERVALS_MIN)) + " min), then bisection of the feasibility boundary in the standby "
          "fraction; ranking cost, risk, RTO")


def _defaults(typ: str) -> dict:
    return dict(next(d for d in DEFAULT_STRATEGIES if d["type"] == typ)["params"])


def _anchor(state: AppState, typ: str) -> dict:
    s = next((s for s in state.strategies if s.type == typ), None)
    return {**_defaults(typ), **(s.params if s else {})}


def _anchors(state: AppState) -> dict:
    """full = the application's full standby; warm = the DEFAULT warm profile (the application's warm strategy is what an
    optimum gets applied to, so the model must not move when it is); pilot = provisioning + warm scale-up."""
    full, bk, warm = _anchor(state, "full_standby"), _anchor(state, "backup_restore"), _defaults("warm_standby")
    fw = min(0.999, max(0.001, float(warm.get("standby_fraction", 0.25))))
    pilot = {**warm, "standby_fraction": 0.0,
             "scale_min": float(warm.get("scale_min", 0) or 0) + float(bk.get("provision_min", 0) or 0)}
    full_risk, warm_risk = float(full.get("base_risk", 0)), float(warm.get("base_risk", 0))
    pilot["base_risk"] = min(100.0, warm_risk + (warm_risk - full_risk) * fw / (1.0 - fw))
    return {"full": {**full, "standby_fraction": 1.0}, "warm": {**warm, "standby_fraction": fw}, "pilot": pilot, "fw": fw}


TIME_KEYS = ("scale_min", "promote_min", "verify_min", "cutover_min", "base_risk")


def replication_params(state: AppState, f: float, model: str = "linear") -> dict:
    a = _anchors(state)
    fw, full, warm, pilot = a["fw"], a["full"], a["warm"], a["pilot"]
    f = min(1.0, max(0.0, float(f)))
    out = {"standby_fraction": round(f, 6), "uses_replication": True}
    for k in TIME_KEYS:
        hi, mid, lo = float(full.get(k, 0) or 0), float(warm.get(k, 0) or 0), float(pilot.get(k, 0) or 0)
        if model == "conservative":
            v = hi if f >= 1.0 - EPS else mid if f >= fw - EPS else lo
        elif f >= fw:
            v = mid + (hi - mid) * (f - fw) / (1.0 - fw)
        else:
            v = lo + (mid - lo) * f / fw
        out[k] = round(max(0.0, min(100.0, v) if k == "base_risk" else v), 6)
    return out


def _family_results(results: list[CheckResult], family: str):
    typ = "warm_standby" if family == "replication" else "backup_restore"
    return [r for r in results if r.applies_to(typ) and r.check_id != "infrastructure.capacity"]


def evaluate_candidate(state: AppState, family: str, params: dict, results: list[CheckResult], bv: BackupVerifier,
                       label: str | None = None) -> dict:
    """The single model used for every candidate, fixed strategies included."""
    typ = "warm_standby" if family == "replication" else "backup_restore"
    s = Strategy(-1, typ, family, params)
    steps = plan_steps(state, s, bv)
    rto = round(sum(x["predicted_min"] for x in steps), 6)
    if family == "replication":
        rpo = predict_rpo(state, s, bv)
        observed = rpo
    else:
        has_valid = all(has_usable_recovery_point(state, c, bv) for c in state.components.values() if c.is_data)
        rpo = float(params.get("backup_interval_min", 60.0)) if has_valid else math.inf
        observed = predict_rpo(state, s, bv)
    cost = estimate(state, s)
    applicable = _family_results(results, family)
    warns = sum(r.status == "warn" for r in applicable)
    soft = sum(r.status == "fail" and not r.mandatory for r in applicable)
    risk = min(100.0, float(params.get("base_risk", 0)) + WARN_RISK * warns + FAIL_RISK * soft)
    hosted = sum(c.recovery_vcpu for c in state.components.values() if c.is_hosted)
    need = round(hosted * (1.0 - float(params.get("standby_fraction", 0.0))), 6)
    c = {"family": family, "standby_fraction": float(params.get("standby_fraction", 0.0)) if family == "replication" else 0.0,
         "backup_interval_min": float(params["backup_interval_min"]) if family == "backup" else None,
         "params": params, "rto": rto, "rpo": None if math.isinf(rpo) else round(rpo, 4), "rpo_unbounded": math.isinf(rpo),
         "observed_rpo": None if math.isinf(observed) else round(observed, 2),
         "cost": cost["total"], "cost_detail": cost, "risk": round(risk, 4), "vcpu_at_failover": need,
         "available_vcpu": float(state.recovery_env.attributes.get("available_vcpu", 0)),
         "blockers": [r.check_id for r in applicable if r.is_blocker], "steps": steps}
    c["label"] = label or _label(c)
    return c


def violations(c: dict, pol: dict) -> list[str]:
    v = []
    if c["rto"] > pol["max_rto_min"] + EPS:
        v.append("RTO")
    if c["rpo_unbounded"] or c["rpo"] > pol["max_rpo_min"] + EPS:
        v.append("RPO")
    if c["cost"] > pol["budget"] + EPS:
        v.append("Budget")
    if c["risk"] > pol["max_risk"] + EPS:
        v.append("Risk")
    if c["vcpu_at_failover"] > c["available_vcpu"] + EPS:
        v.append("Capacity")
    if c["blockers"]:
        v.append("Mandatory checks")
    return v


def _label(c: dict) -> str:
    if c["family"] == "backup":
        return f"Backup restore, backups every {c['backup_interval_min']:g} min"
    f = c["standby_fraction"]
    kind = "full standby" if f >= 0.9995 else "pilot light" if f <= 0.0005 else "warm standby"
    return f"Replication + {kind} at {round(f * 100, 2):g}% capacity"


def _rank(c):
    return (c["cost"], c["risk"], c["rto"])


def _pareto(cands: list[dict]) -> list[dict]:
    def key(c):
        return (c["cost"], c["rto"], math.inf if c["rpo_unbounded"] else c["rpo"], c["risk"])
    pts = [(key(c), c) for c in cands]
    front, seen = [], set()
    for k, c in sorted(pts, key=lambda p: p[0]):
        if any(all(o <= s for o, s in zip(k2, k)) and k2 != k for k2, _ in pts) or k in seen:
            continue
        seen.add(k)
        front.append(c)
    return front


def _slim(c: dict, pol: dict) -> dict:
    v = violations(c, pol)
    return {"label": c["label"], "family": c["family"], "standby_fraction": c["standby_fraction"],
            "backup_interval_min": c["backup_interval_min"], "rto": round(c["rto"], 3), "rpo": c["rpo"],
            "rpo_unbounded": c["rpo_unbounded"], "cost": c["cost"], "risk": round(c["risk"], 2),
            "vcpu_at_failover": round(c["vcpu_at_failover"], 3), "feasible": not v, "violations": v}


def fixed_candidates(state: AppState, results, bv) -> list[dict]:
    """The application's three fixed strategies, evaluated by the same model as every other candidate."""
    out = []
    for s in state.strategies:
        p = {**_defaults(s.type), **s.params}
        fam = "backup" if not p.get("uses_replication") else "replication"
        if fam == "backup":
            p = {**p, "standby_fraction": 0.0}
        out.append({**evaluate_candidate(state, fam, p, results, bv, label=s.name), "type": s.type, "name": s.name})
    return out


def _monotone(cands: list[dict]) -> bool:
    for a, b in zip(cands, cands[1:]):  # sorted by f ascending
        if b["cost"] < a["cost"] - 1e-6 or b["rto"] > a["rto"] + 1e-6 or b["risk"] > a["risk"] + 1e-6 \
                or b["vcpu_at_failover"] > a["vcpu_at_failover"] + 1e-6:
            return False
    return True


def _refine(state, pol, results, bv, model, lo_f, hi_f) -> dict | None:
    """Smallest feasible f in (lo_f, hi_f], given lo_f infeasible and hi_f feasible and monotone feasibility."""
    def cand(f):
        return evaluate_candidate(state, "replication", replication_params(state, f, model), results, bv)
    lo, hi = lo_f, hi_f
    for _ in range(60):
        if hi - lo <= 1e-6:
            break
        mid = (lo + hi) / 2
        if violations(cand(mid), pol):
            lo = mid
        else:
            hi = mid
    c = cand(hi)
    return None if violations(c, pol) else c


def _search_model(state, pol, results, bv, step, model):
    n = int(round(1.0 / step))
    rep = [evaluate_candidate(state, "replication", replication_params(state, i / n, model), results, bv) for i in range(n + 1)]
    bk = _anchor(state, "backup_restore")
    bkc = [evaluate_candidate(state, "backup", {**bk, "uses_replication": False, "standby_fraction": 0.0,
                                                "backup_interval_min": float(iv)}, results, bv) for iv in BACKUP_INTERVALS_MIN]
    monotone = _monotone(rep)
    feas_rep = [c for c in rep if not violations(c, pol)]
    best_rep_grid = min(feas_rep, key=_rank) if feas_rep else None
    best_rep, refined = best_rep_grid, False
    if best_rep_grid and monotone:
        i = rep.index(best_rep_grid)
        if i > 0 and violations(rep[i - 1], pol) and model == "linear":
            r = _refine(state, pol, results, bv, model, rep[i - 1]["standby_fraction"], best_rep_grid["standby_fraction"])
            if r and _rank(r) <= _rank(best_rep_grid):
                best_rep, refined = r, True
    feas_bk = [c for c in bkc if not violations(c, pol)]
    pool = ([best_rep] if best_rep else []) + feas_bk
    best = min(pool, key=_rank) if pool else None
    return {"rep": rep, "bk": bkc, "best": best, "best_grid": min([c for c in [best_rep_grid] + feas_bk if c], key=_rank, default=None),
            "monotone": monotone, "refined": refined and best is best_rep}


def search(state: AppState, policy: dict | None = None, step: float = 0.01, results: list[CheckResult] | None = None,
           bv: BackupVerifier | None = None, include_sweep: bool = True) -> dict:
    bv = bv or BackupVerifier()
    results = run_checks(state, verifier=bv) if results is None else results
    pol = {**{k: float(v) for k, v in state.policy.items() if k != "currency"}, **{k: float(v) for k, v in (policy or {}).items()}}
    pol.setdefault("max_risk", 60.0)
    cur = state.policy.get("currency", "INR")

    fixed = fixed_candidates(state, results, bv)
    fixed_feasible = sorted((c for c in fixed if not violations(c, pol)), key=_rank)
    fixed_best = fixed_feasible[0] if fixed_feasible else None
    runs = {m: _search_model(state, pol, results, bv, step, m) for m in MODELS}
    lin, con = runs["linear"], runs["conservative"]
    cands = lin["rep"] + lin["bk"]
    best = lin["best"]

    def saving(b):
        return round(fixed_best["cost"] - b["cost"], 2) if b and fixed_best else None

    out = {
        "policy": {**pol, "currency": cur},
        "method": METHOD.format(step=step),
        "model": ("One model for all candidates (cost.estimate incl. backup runs, plan_steps, risk rule, planning RPO). "
                  "Replication family: step times piecewise linear through this application's full standby (f=1), the default "
                  "warm-standby profile (f=0.25: scale 8, verify 1.5, cutover 1.5 min, risk 20) and a pilot light (f=0) whose "
                  "scale-up = backup-restore provisioning + warm scale-up; planning RPO = observed replica lag. Backup family: "
                  "planning RPO = backup interval. Anchors are model assumptions, not measurements; see 'conservative'."),
        "candidates_evaluated": len(cands),
        "feasible_count": sum(not violations(c, pol) for c in cands),
        "monotone": lin["monotone"],
        "refined": lin["refined"],
        "optimum": None,
        "fixed_strategies": [{**_slim(c, pol), "type": c["type"], "name": c["name"], "observed_rpo": c["observed_rpo"]} for c in fixed],
        "fixed_strategy_optimum": ({"type": fixed_best["type"], "name": fixed_best["name"], "cost": fixed_best["cost"],
                                    "rto": round(fixed_best["rto"], 3), "rpo": fixed_best["rpo"], "risk": fixed_best["risk"]}
                                   if fixed_best else None),
        "comparison_basis": "fixed strategies evaluated with the same model and planning RPO as the search",
        "conservative": ({**_slim(con["best"], pol), "saving_vs_fixed": saving(con["best"])} if con["best"] else None),
        "saving_range": None,
        "pareto_front": [_slim(c, pol) for c in _pareto([c for c in cands if not c["blockers"]])],
        "curve": [_slim(c, pol) for c in lin["rep"] if round(c["standby_fraction"] * 100, 6) % 5 == 0] + [_slim(c, pol) for c in lin["bk"]],
    }
    if best:
        fam = sorted((c for c in cands if c["family"] == best["family"]),
                     key=lambda c: c["standby_fraction"] if c["family"] == "replication" else -c["backup_interval_min"])
        cheaper = [c for c in fam if c["cost"] < best["cost"] - 1e-9]
        binding = violations(max(cheaper, key=lambda c: c["cost"]), pol) if cheaper else []
        marginal = None
        if best["family"] == "replication" and best["standby_fraction"] < 1.0:
            nxt = evaluate_candidate(state, "replication", replication_params(state, min(1.0, best["standby_fraction"] + step)),
                                     results, bv)
            d_rto = best["rto"] - nxt["rto"]
            if d_rto > 1e-9:
                marginal = round((nxt["cost"] - best["cost"]) / d_rto, 2)
        s_lin, s_con = saving(best), saving(con["best"])
        out["saving_range"] = ([min(s_con, s_lin), max(s_con, s_lin)] if s_lin is not None and s_con is not None else None)
        out["optimum"] = {**_slim(best, pol), "params": best["params"], "steps": best["steps"], "cost_detail": best["cost_detail"],
                          "observed_rpo": best["observed_rpo"], "binding_constraints": binding,
                          "marginal_cost_per_rto_min": marginal, "saving_vs_fixed": s_lin,
                          "grid_optimum": _slim(lin["best_grid"], pol) if lin["best_grid"] else None,
                          "explanation": _explain(best, binding, marginal, fixed_best, s_lin, out["saving_range"], cur, lin["refined"])}
        if best["family"] == "replication":
            # round the standby fraction UP to 4 decimals so the applied setting still meets the RTO (RTO is monotone in f)
            f_apply = min(1.0, math.ceil(best["standby_fraction"] * 10000 - 1e-9) / 10000)
            p = replication_params(state, f_apply)
            p = {**p, **{k: math.ceil(p[k] * 10000 - 1e-9) / 10000 for k in TIME_KEYS}}  # never optimistic after rounding
            applied = evaluate_candidate(state, "replication", p, results, bv)
            out["optimum"]["apply_to"] = {"strategy_type": "warm_standby",
                                          "params": {k: p[k] for k in ("standby_fraction",) + TIME_KEYS},
                                          "cost": applied["cost"], "rto": round(applied["rto"], 3),
                                          "feasible": not violations(applied, pol)}
        else:
            out["optimum"]["apply_to"] = {"strategy_type": "backup_restore",
                                          "params": {"backup_interval_min": best["backup_interval_min"]},
                                          "cost": best["cost"], "rto": round(best["rto"], 3), "feasible": True}
    else:
        reasons = {}
        for c in cands:
            for v in violations(c, pol):
                reasons[v] = reasons.get(v, 0) + 1
        out["infeasible_reasons"] = reasons
    if include_sweep:
        sweep = []
        for r in RTO_SWEEP_MIN:
            o = search(state, {**pol, "max_rto_min": float(r)}, step, results, bv, include_sweep=False)
            fo = o["fixed_strategy_optimum"]
            sweep.append({"max_rto_min": r,
                          "parametric": ({"label": o["optimum"]["label"], "cost": o["optimum"]["cost"], "rto": o["optimum"]["rto"]}
                                         if o["optimum"] else None),
                          "conservative": ({"label": o["conservative"]["label"], "cost": o["conservative"]["cost"]}
                                           if o["conservative"] else None),
                          "fixed": ({"name": fo["name"], "cost": fo["cost"], "rto": fo["rto"]} if fo else None)})
        out["rto_sweep"] = sweep
    return out


def _explain(best, binding, marginal, fixed_best, saving, rng, cur, refined) -> list[str]:
    e = [f"Cheapest feasible configuration: {best['label']} at {best['cost']:g} {cur}/month "
         f"(RTO {best['rto']:.3f} min, planning RPO {best['rpo'] if best['rpo'] is not None else 'unbounded'} min, risk {best['risk']:g})."]
    if refined:
        e.append("The standby fraction was refined by bisection between grid points: this is the continuous optimum.")
    e.append("Binding constraint(s): " + ", ".join(binding) + ". Any cheaper setting in this family violates them."
             if binding else "No constraint is binding: this is the cheapest setting in its family.")
    if marginal is not None:
        e.append(f"Each further minute of RTO reduction costs about {marginal:g} {cur}/month (marginal cost).")
    if fixed_best and saving is not None:
        e.append(f"Saves {saving:g} {cur}/month compared with the best fixed strategy ({fixed_best['name']}, {fixed_best['cost']:g}), "
                 "evaluated with the same model." if saving > 0.005 else
                 f"Matches the best fixed strategy ({fixed_best['name']}); the fixed strategy is already optimal for this policy.")
        if rng and rng[0] != rng[1]:
            e.append(f"The saving depends on the interpolation assumption: {rng[0]:g} (conservative) to {rng[1]:g} (linear) {cur}/month.")
    elif not fixed_best:
        e.append("None of the three fixed strategies is feasible for this policy; the parametric search found one.")
    return e
