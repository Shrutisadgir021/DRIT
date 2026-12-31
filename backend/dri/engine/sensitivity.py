"""Sensitivity of the recovery decision to the business requirements (RTO, RPO, budget).

For each policy the full pipeline is re-evaluated (checks, three fixed strategies, parametric search), so the answer to
"what if RTO becomes 8 min, RPO 2 min and the budget 800?" is the same decision the product would make.

  what_if        current vs proposed policy, with the decision record of each
  one_at_a_time  each requirement swept alone (others at current values); breakpoints where the selection changes
  grid           every combination of the RTO x RPO x budget grids (fixed selection, parametric optimum, cost)
"""
from __future__ import annotations

from .checks import BackupVerifier, run_checks
from .optimizer import evaluate, final_decision
from .readiness import assess

RTO_GRID = (5, 8, 10, 12, 15, 20, 30, 45, 60)
RPO_GRID = (1, 2, 5, 15, 30, 60, 120)
BUDGET_GRID = (100, 300, 500, 800, 1200, 2000)


class _Ctx:
    def __init__(self, state):
        self.state, self.bv, self.results = state, BackupVerifier(), {}

    def checks(self, rpo):
        if rpo not in self.results:  # backup freshness depends on the RPO limit
            s = self._with(max_rpo_min=rpo)
            self.results[rpo] = run_checks(s, verifier=self.bv)
        return self.results[rpo]

    def _with(self, **pol):
        s = self.state.clone()
        s.policy = {**s.policy, **{k: float(v) for k, v in pol.items()}}
        return s

    def decide(self, rto, rpo, budget, parametric=True):
        from .paramopt import search
        s = self._with(max_rto_min=rto, max_rpo_min=rpo, budget=budget)
        res = self.checks(rpo)
        opt = evaluate(s, res, self.bv)
        rd = assess(res)
        sel = next((r for r in opt["strategies"] if r["type"] == opt["selected_strategy"]), None)
        out = {"max_rto_min": rto, "max_rpo_min": rpo, "budget": budget, "final_decision": final_decision(rd, opt),
               "selected": sel["type"] if sel else None, "selected_cost": sel["cost"]["total"] if sel else None,
               "selected_rto": sel["predicted_rto_min"] if sel else None,
               "violations": {r["type"]: [x["name"] for x in r["constraints"] if not x["ok"]] for r in opt["strategies"]}}
        if parametric:
            p = search(s, None, results=res, bv=self.bv, include_sweep=False)
            out["parametric"] = p["optimum"]["label"] if p["optimum"] else None
            out["parametric_cost"] = p["optimum"]["cost"] if p["optimum"] else None
            out["parametric_conservative_cost"] = p["conservative"]["cost"] if p["conservative"] else None
        return out, opt


def _breakpoints(rows, key):
    out = []
    for a, b in zip(rows, rows[1:]):
        if (a["selected"], a["parametric"]) != (b["selected"], b["parametric"]):
            out.append({"between": [a[key], b[key]], "from": {"fixed": a["selected"], "parametric": a["parametric"]},
                        "to": {"fixed": b["selected"], "parametric": b["parametric"]}})
    return out


def analyse(state, what_if: dict | None = None, grid: bool = True) -> dict:
    ctx = _Ctx(state)
    pol = state.policy
    cur = (float(pol["max_rto_min"]), float(pol["max_rpo_min"]), float(pol["budget"]))
    base, base_opt = ctx.decide(*cur)
    out = {"current": {**base, "decision_record": base_opt["decision_record"]}, "currency": pol.get("currency", "INR")}
    if what_if:
        new = (float(what_if.get("max_rto_min", cur[0])), float(what_if.get("max_rpo_min", cur[1])),
               float(what_if.get("budget", cur[2])))
        w, w_opt = ctx.decide(*new)
        changes = []
        if w["selected"] != base["selected"]:
            changes.append(f"selected fixed strategy changes from {base['selected'] or 'none'} to {w['selected'] or 'none'}")
        if w["parametric"] != base["parametric"]:
            changes.append(f"parametric optimum changes from {base['parametric'] or 'none'} to {w['parametric'] or 'none'}")
        if (w["selected_cost"] or 0) != (base["selected_cost"] or 0):
            changes.append(f"monthly cost of the selected fixed strategy: {base['selected_cost']} -> {w['selected_cost']}")
        if w["final_decision"] != base["final_decision"]:
            changes.append(f"decision changes from {base['final_decision']} to {w['final_decision']}")
        out["what_if"] = {**w, "decision_record": w_opt["decision_record"],
                          "still_suitable": base["selected"] is not None and w["selected"] == base["selected"],
                          "changes": changes or ["no change: the current selection remains optimal"]}
    sweeps = {}
    for key, values, idx in (("max_rto_min", RTO_GRID, 0), ("max_rpo_min", RPO_GRID, 1), ("budget", BUDGET_GRID, 2)):
        rows = []
        for v in values:
            args = list(cur)
            args[idx] = float(v)
            rows.append(ctx.decide(*args)[0])
        sweeps[key] = {"rows": rows, "breakpoints": _breakpoints(rows, key)}
    out["one_at_a_time"] = sweeps
    if grid:
        g = [ctx.decide(r, p, b, parametric=True)[0] for r in RTO_GRID for p in RPO_GRID for b in BUDGET_GRID]
        feasible = [x for x in g if x["selected"]]
        out["grid"] = {"rows": g, "dimensions": {"max_rto_min": list(RTO_GRID), "max_rpo_min": list(RPO_GRID),
                                                  "budget": list(BUDGET_GRID)},
                       "summary": {"policies": len(g), "fixed_feasible": len(feasible),
                                   "parametric_feasible": sum(x["parametric"] is not None for x in g),
                                   "selected_counts": {t: sum(x["selected"] == t for x in g)
                                                       for t in sorted({x["selected"] for x in feasible})}}}
    out["method"] = ("every policy re-evaluated with the full pipeline: readiness checks (backup freshness depends on the "
                     "RPO limit), the three fixed strategies and the parametric search; costs use illustrative pricing")
    return out
