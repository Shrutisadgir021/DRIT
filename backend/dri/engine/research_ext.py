"""Research evaluation H6-H7 (SIMULATED), computed on isolated copies. Never touches persisted state.

H6  The optimizer's strategy choice vs simple fixed policies (always full standby, always warm standby, always backup
    restore, cheapest strategy ignoring constraints) over the RTO x RPO x budget grid of sensitivity.py and every
    failure scenario (plus the healthy state).
H7  Generalisation: every scenario on applications the decision logic was not tuned on. Each outcome is compared with
    the scenario's documented intent (simulator.SCENARIOS[...]["expected"]), turned into explicit conditions below.

Both use the same checks, cost, RPO and risk model as the product; nothing here changes the engine's behaviour.
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from .checks import BackupVerifier, run_checks
from .graph import build_graph, recovery_order, recovery_stages
from .optimizer import evaluate
from .pipeline import evaluate_state
from .sensitivity import BUDGET_GRID, RPO_GRID, RTO_GRID
from .simulator import SCENARIOS, ScenarioError, apply_scenario, resolve_params, run_simulation
from .state import REPLICATION_STRATEGIES, AppState
from .util import sha256_hex

NOTICE = ("SIMULATION results computed on isolated digital-twin copies of the applications. They are inputs to the "
          "research evaluation, not real AWS/Azure measurements.")

# ---------------------------------------------------------------------------- H6: DRIT vs fixed policies

NO_FAILURE = "no_failure"
H6_POLICIES = ("drit", "always_full_standby", "always_warm_standby", "always_backup_restore", "cheapest_ignoring_constraints")
H6_BASELINES = H6_POLICIES[1:]
H6_LABELS = {"drit": "DRIT optimizer", "always_full_standby": "Always full standby",
             "always_warm_standby": "Always warm standby", "always_backup_restore": "Always backup restore",
             "cheapest_ignoring_constraints": "Cheapest, ignoring constraints"}
H6_CONSTRAINTS = {"RTO": "RTO", "RPO": "RPO", "Budget": "Budget", "Risk": "Risk", "Mandatory checks": "Mandatory"}
H6_MATERIAL = 0.01  # same 1 % threshold as H2b
H6_MAX_COUNTER_EXAMPLES = 20


def _choices(opt: dict) -> tuple[dict, dict]:
    """The plan each policy picks (strategy type or None) and the evaluated strategy rows by type."""
    rows = {r["type"]: r for r in opt["strategies"]}
    cheapest = min(rows.values(), key=lambda r: (r["cost"]["total"], r["type"]))["type"] if rows else None
    return {"drit": opt["selected_strategy"],
            "always_full_standby": "full_standby" if "full_standby" in rows else None,
            "always_warm_standby": "warm_standby" if "warm_standby" in rows else None,
            "always_backup_restore": "backup_restore" if "backup_restore" in rows else None,
            "cheapest_ignoring_constraints": cheapest}, rows


def run_h6(state: AppState, sandbox: Path, scenarios: tuple | None = None, rto_grid: tuple = RTO_GRID,
           rpo_grid: tuple = RPO_GRID, budget_grid: tuple = BUDGET_GRID) -> dict:
    """Every (scenario, max RTO, max RPO, budget) case is evaluated once with the product's checks and optimizer; each
    policy then picks a plan from the same three evaluated strategies, so all policies share one cost/RPO/risk model."""
    scenarios = tuple(scenarios) if scenarios is not None else (NO_FAILURE, *SCENARIOS)
    base_policy = dict(state.policy)
    cases = []
    for sc in scenarios:
        s = state.clone()
        box = Path(sandbox) / f"h6_{uuid.uuid4().hex}"
        try:
            if sc != NO_FAILURE:
                apply_scenario(s, sc, resolve_params(s, sc, {}), box)
            bv = BackupVerifier()
            for rpo in rpo_grid:
                s.policy = {**base_policy, "max_rpo_min": float(rpo)}
                results = run_checks(s, verifier=bv)  # backup freshness and replica-lag warnings depend on the RPO limit
                for rto in rto_grid:
                    for budget in budget_grid:
                        s.policy = {**base_policy, "max_rto_min": float(rto), "max_rpo_min": float(rpo), "budget": float(budget)}
                        choice, rows = _choices(evaluate(s, results, bv))
                        case = {"scenario": sc, "max_rto_min": rto, "max_rpo_min": rpo, "budget": budget,
                                "any_feasible": any(r["feasible"] for r in rows.values())}
                        for p, t in choice.items():
                            r = rows.get(t) if t else None
                            case[p] = t
                            case[f"{p}_cost"] = r["cost"]["total"] if r else None
                            case[f"{p}_violated"] = "+".join(H6_CONSTRAINTS[c["name"]] for c in r["constraints"]
                                                             if not c["ok"]) if r else ""
                        cases.append(case)
        finally:
            shutil.rmtree(box, ignore_errors=True)
    return _h6_summarise(cases, scenarios, rto_grid, rpo_grid, budget_grid)


def _violations(case: dict, p: str) -> list[str]:
    v = case[f"{p}_violated"]
    return v.split("+") if v else []


def _mean(xs):
    return round(sum(xs) / len(xs), 2) if xs else None


def _h6_summarise(cases, scenarios, rto_grid, rpo_grid, budget_grid) -> dict:
    n = len(cases)
    metrics = {}
    for p in H6_POLICIES:
        chosen = [c for c in cases if c[p]]
        viol = {k: sum(k in _violations(c, p) for c in chosen) for k in H6_CONSTRAINTS.values()}
        three = [c for c in chosen if not {"RTO", "RPO", "Budget"} & set(_violations(c, p))]
        feasible = [c for c in chosen if not _violations(c, p)]
        m = {"policy": p, "label": H6_LABELS[p], "cases": n, "plan_chosen": len(chosen),
             "meets_rto": sum("RTO" not in _violations(c, p) for c in chosen),
             "meets_rpo": sum("RPO" not in _violations(c, p) for c in chosen),
             "meets_budget": sum("Budget" not in _violations(c, p) for c in chosen),
             "meets_rto_rpo_budget": len(three), "fully_feasible": len(feasible),
             "share_meets_rto_rpo_budget": round(len(three) / n, 4) if n else None,
             "share_fully_feasible": round(len(feasible) / n, 4) if n else None,
             "cases_with_violation": len(chosen) - len(feasible),
             "violations": viol, "violations_total": sum(viol.values()),
             "mean_cost_of_chosen_plans": _mean([c[f"{p}_cost"] for c in chosen]),
             "mean_cost_of_feasible_plans": _mean([c[f"{p}_cost"] for c in feasible])}
        if p != "drit":
            both = [c for c in feasible if c["drit"] and not _violations(c, "drit")]
            sav = [round(c[f"{p}_cost"] - c["drit_cost"], 2) for c in both]
            m.update({"both_feasible": len(both), "mean_saving_of_drit": _mean(sav),
                      "drit_cheaper_count": sum(s >= H6_MATERIAL * c[f"{p}_cost"] for s, c in zip(sav, both)),
                      "drit_same_cost_count": sum(s == 0 for s in sav),
                      "drit_more_expensive_count": sum(s < 0 for s in sav)})
        metrics[p] = m

    # hypothesis: (i) DRIT never selects a plan that violates a constraint; (ii) it selects a plan whenever one of the
    # strategies is feasible; (iii) its plan is never more expensive than a fixed policy's plan that is also feasible
    counter = []
    for c in cases:
        dv = _violations(c, "drit")
        if c["drit"] and dv:
            counter.append({"case": _case_label(c), "violation": f"DRIT selected {c['drit']} violating {'+'.join(dv)}"})
        if c["any_feasible"] and not c["drit"]:
            counter.append({"case": _case_label(c), "violation": "a feasible strategy existed but DRIT selected none"})
        for p in H6_BASELINES:
            if c[p] and not _violations(c, p) and c["drit"] and c[f"{p}_cost"] < c["drit_cost"]:
                counter.append({"case": _case_label(c), "violation": f"{p} ({c[p]}, {c[f'{p}_cost']}) is feasible and cheaper "
                                                                     f"than DRIT ({c['drit']}, {c['drit_cost']})"})
    i = sum(bool(c["drit"] and _violations(c, "drit")) for c in cases)
    ii = sum(bool(c["any_feasible"] and not c["drit"]) for c in cases)
    iii = sum(metrics[p]["drit_more_expensive_count"] for p in H6_BASELINES)
    held = i == 0 and ii == 0 and iii == 0

    per_scenario = []
    for sc in scenarios:
        cs = [c for c in cases if c["scenario"] == sc]
        row = {"scenario": sc, "cases": len(cs), "cases_with_a_feasible_strategy": sum(c["any_feasible"] for c in cs),
               "drit_selected": {t: sum(c["drit"] == t for c in cs) for t in ("full_standby", "warm_standby", "backup_restore")},
               "drit_no_plan": sum(c["drit"] is None for c in cs)}
        for p in H6_BASELINES:
            row[f"{p}_violating"] = sum(bool(c[p] and _violations(c, p)) for c in cs)
        per_scenario.append(row)

    no_feasible = sum(not c["any_feasible"] for c in cases)
    same_as_backup = sum(c["cheapest_ignoring_constraints"] == c["always_backup_restore"] for c in cases)
    return {
        "simulated": True, "notice": NOTICE,
        "hypothesis": ("DRIT never selects a plan that violates a constraint, selects a plan whenever at least one strategy "
                       "is feasible, and is never more expensive than a fixed policy whose plan is also feasible."),
        "hypothesis_held": held,
        "hypothesis_checks": {"drit_infeasible_selections": i, "drit_missed_feasible": ii, "drit_more_expensive_than_feasible_baseline": iii},
        "counter_examples": counter[:H6_MAX_COUNTER_EXAMPLES], "counter_examples_total": len(counter),
        "grid": {"max_rto_min": list(rto_grid), "max_rpo_min": list(rpo_grid), "budget": list(budget_grid),
                 "source": "engine/sensitivity.py RTO_GRID x RPO_GRID x BUDGET_GRID"},
        "scenarios": list(scenarios), "policies": metrics, "per_scenario": per_scenario,
        "definition": ("case = one scenario (or the healthy state) x one (max RTO, max RPO, budget) policy; max risk stays "
                       "at the application's value. Every policy picks one of the same three evaluated strategies. 'meets' "
                       "shares are over ALL cases (a policy that picks no plan does not meet anything); 'fully feasible' "
                       "also requires the risk limit and no mandatory blocker for that strategy; a violation is one violated "
                       "constraint of the chosen plan (RTO, RPO, Budget, Risk, Mandatory). Saving of DRIT vs a baseline = "
                       "baseline cost - DRIT cost, averaged over cases where BOTH plans are fully feasible (denominator "
                       "both_feasible); 'DRIT cheaper' = saving >= 1% of the baseline cost."),
        "note": ("DRIT searches the same three strategies exhaustively, so (i)-(iii) hold by construction if the "
                 "implementation is correct; the experiment checks that and quantifies what the fixed policies cost or violate."),
        "cases": cases, "cases_sha256": sha256_hex(cases),
        "summary": {"h6_cases": n, "h6_scenarios": len(scenarios), "h6_policies_grid": len(rto_grid) * len(rpo_grid) * len(budget_grid),
                    "h6_cases_without_feasible_strategy": no_feasible, "h6_hypothesis_held": held,
                    "h6_drit_infeasible_selections": i, "h6_drit_missed_feasible": ii, "h6_drit_more_expensive": iii,
                    "h6_cheapest_equals_backup_restore": same_as_backup},
    }


def _case_label(c: dict) -> str:
    return f"{c['scenario']} @ RTO {c['max_rto_min']}, RPO {c['max_rpo_min']}, budget {c['budget']}"


# ---------------------------------------------------------------------------- H7: generalisation across applications

def _check_ids(o: dict, status: str) -> set[str]:
    return {c["check_id"] for c in o["failed_checks"] if c["status"] == status}


def _critical_dependents(state: AppState, comp_id: int) -> set[int]:
    """Components that transitively depend on comp_id through critical edges (independent of graph.failure_impact)."""
    out, frontier = set(), {comp_id}
    while frontier:
        nxt = {d.source for d in state.dependencies if d.target in frontier and d.criticality == "critical"} - out - {comp_id}
        out |= nxt
        frontier = nxt
    return out


def _has_rejection(row: dict | None, prefix: str) -> bool:
    return row is None or any(r.startswith(prefix) for r in row["rejection_reasons"])


def expectation(scenario: str, state: AppState, base: dict, o: dict) -> dict:
    """Explicit conditions derived from simulator.SCENARIOS[scenario]['expected'] for this application.
    `base` describes the healthy application (decision, per-strategy RTO/RPO); `o` is the simulation outcome."""
    fails, warns = _check_ids(o, "fail"), _check_ids(o, "warn")
    dec, sel = o["final_decision"], o["optimization"]["selected_strategy"]
    st = {s["type"]: s for s in o["optimization"]["strategies"]}
    p = o["parameters"]
    blocked = "RECOVERY_BLOCKED"
    conds: list[tuple[str, bool]] = []
    decision = "any"
    if scenario == "aws_region_outage":
        decision = f"unchanged from healthy baseline ({base['decision']})"
        conds = [(f"decision == {base['decision']} (only the primary failed)", dec == base["decision"]),
                 ("primary application unavailable", o["primary_impact"]["application_availability"] == "unavailable")]
    elif scenario in ("primary_service_failure", "database_failure"):
        c = state.comp_by_key(p["component"])
        want = sorted({c.key} | {state.components[i].key for i in _critical_dependents(state, c.id)})
        decision = f"unchanged from healthy baseline ({base['decision']})"
        conds = [(f"primary impact lists {c.key} as failed", o["primary_impact"]["failed"] == [c.key]),
                 (f"primary impact: unavailable = {want} (component + critical dependents)", o["primary_impact"]["unavailable"] == want),
                 (f"decision == {base['decision']} (recovery side untouched)", dec == base["decision"])]
    elif scenario == "network_interruption":
        decision = blocked
        conds = [("decision RECOVERY_BLOCKED", dec == blocked), ("network.environment fails", "network.environment" in fails)]
    elif scenario == "high_latency":
        repl = [t for t in st if t in REPLICATION_STRATEGIES and base["rpo"].get(t) is not None]
        has_db = any(c.type == "database" for c in state.components.values())
        conds = [("predicted RTO of every strategy above the healthy baseline",
                  all(st[t]["predicted_rto_min"] > base["rto"][t] for t in st)),
                 ("replica lag (RPO of replication strategies) above the healthy baseline",
                  (not has_db) or all(st[t]["predicted_rpo_min"] is not None and st[t]["predicted_rpo_min"] > base["rpo"][t] for t in repl)),
                 ("network.latency warns", "network.latency" in warns)]
    elif scenario == "invalid_credentials":
        decision = blocked
        conds = [("decision RECOVERY_BLOCKED", dec == blocked),
                 ("security.service_principal fails", "security.service_principal" in fails)]
    elif scenario == "missing_dns":
        decision = blocked
        conds = [("decision RECOVERY_BLOCKED", dec == blocked), (f"network.dns:{p['component']} fails", f"network.dns:{p['component']}" in fails)]
    elif scenario == "replication_delay":
        lag, rpo_max = float(p["lag_min"]), float(state.policy["max_rpo_min"])
        repl = [t for t in st if t in REPLICATION_STRATEGIES]
        conds = [(f"replication strategies predict RPO {lag:g} min", all(st[t]["predicted_rpo_min"] == lag for t in repl))]
        if lag > rpo_max:
            decision = "not approvable via a replication strategy"
            conds += [(f"replication strategies rejected for RPO ({lag:g} > {rpo_max:g})", all(_has_rejection(st[t], "RPO") for t in repl)),
                      ("no replication-based plan selected", sel not in repl)]
    elif scenario == "capacity_shortage":
        avail = float(p["available_vcpu"])
        hosted = sum(c.recovery_vcpu for c in state.components.values() if c.is_hosted)
        need = {s.type: hosted * (1.0 - float(s.params.get("standby_fraction", 0.0))) for s in state.strategies}
        short = sorted(t for t, v in need.items() if v > avail)
        decision = f"no plan among {short}" if short else "any"
        conds = [(f"strategies needing > {avail:g} vCPU at failover rejected by a mandatory check: {short}",
                  all(t not in st or (_has_rejection(st[t], "Mandatory checks") and not st[t]["feasible"]) for t in short)),
                 ("none of them selected", sel not in short)]
        if short:
            conds.append(("infrastructure.capacity fails", "infrastructure.capacity" in fails))
    elif scenario == "auth_outage":
        c = state.comp_by_key(p["component"])
        crit = sorted(state.components[d.source].key for d in state.dependencies if d.target == c.id and d.criticality == "critical")
        if crit:
            decision = blocked
            conds = [("decision RECOVERY_BLOCKED", dec == blocked)] + [
                (f"network.dependency:{k}->{c.key} fails", f"network.dependency:{k}->{c.key}" in fails) for k in crit]
        else:
            decision = "not blocked (only optional dependents)"
            conds = [("decision is not RECOVERY_BLOCKED", dec != blocked)]
    elif scenario == "backup_corruption":
        k = p["component"]
        decision = "not approvable via backup_restore"
        conds = [(f"backup.integrity:{k} fails", f"backup.integrity:{k}" in fails),
                 ("backup_restore rejected by a mandatory check", _has_rejection(st.get("backup_restore"), "Mandatory checks")),
                 ("backup_restore not selected", sel != "backup_restore")]
    elif scenario == "missing_configuration":
        k = p["component"]
        decision = blocked
        conds = [(f"configuration.required:{k} fails", f"configuration.required:{k}" in fails),
                 ("application.e2e fails", "application.e2e" in fails), ("decision RECOVERY_BLOCKED", dec == blocked)]
    elif scenario == "silent_backup_corruption":
        k = p["component"]
        decision = "not approvable via backup_restore"
        conds = [(f"backup.integrity:{k} passes (checksum still matches)", f"backup.integrity:{k}" not in fails),
                 (f"backup.restore_test:{k} fails", f"backup.restore_test:{k}" in fails),
                 ("backup_restore rejected by a mandatory check", _has_rejection(st.get("backup_restore"), "Mandatory checks")),
                 ("backup_restore not selected", sel != "backup_restore")]
    else:
        raise ValueError(f"no expectation defined for scenario '{scenario}'")
    return {"intent": SCENARIOS[scenario]["expected"], "expected_decision": decision,
            "conditions": [d for d, _ in conds], "met": all(ok for _, ok in conds),
            "failed_conditions": [d for d, ok in conds if not ok]}


def recovery_order_check(state: AppState) -> dict:
    """Does the dependency-aware recovery order (graph.recovery_order, used by the orchestrator) agree with the graph's
    stages? Stages are recomputed here independently (level = 1 + deepest dependency) and compared."""
    g = build_graph(state)
    order, stages = recovery_order(state, g), recovery_stages(state, g)
    key = lambda n: state.components[n].key  # noqa: E731
    pos = {n: i for i, n in enumerate(order)}
    deps = {cid: [d.target for d in state.dependencies if d.source == cid] for cid in state.components}
    level: dict[int, int] = {}

    def lv(n):
        if n not in level:
            level[n] = 0 if not deps[n] else 1 + max(lv(d) for d in deps[n])
        return level[n]

    expected = {}
    for n in state.components:
        expected.setdefault(lv(n), []).append(key(n))
    expected_stages = [sorted(expected[k]) for k in sorted(expected)]
    stage_of = {n: i for i, s in enumerate(stages) for n in s}
    out = {"order": [key(n) for n in order], "stages": [[key(n) for n in s] for s in stages],
           "complete": sorted(order) == sorted(state.components),
           "dependencies_first": all(pos[d.target] < pos[d.source] for d in state.dependencies),
           "stages_match_independent_levels": [[key(n) for n in s] for s in stages] == expected_stages,
           "order_follows_stages": all(stage_of[a] <= stage_of[b] for a, b in zip(order, order[1:]))}
    out["matches"] = all(out[k] for k in ("complete", "dependencies_first", "stages_match_independent_levels", "order_follows_stages"))
    return out


DECISIONS = ("RECOVERY_APPROVABLE", "RECOVERY_BLOCKED", "NO_FEASIBLE_STRATEGY")


def _h7_app(source: str, tuned_on: bool, state: AppState, sandbox: Path) -> dict:
    from .research import input_fingerprint
    ev = evaluate_state(state.clone())
    rd, opt = ev["readiness"], ev["optimization"]
    srows = {s["type"]: s for s in opt["strategies"]}
    sel = srows.get(opt["selected_strategy"])
    base = {"decision": ev["final_decision"], "readiness_score": rd["score"], "readiness_status": rd["status"],
            "selected": opt["selected_strategy"], "selected_cost": sel["cost"]["total"] if sel else None,
            "rto": {t: r["predicted_rto_min"] for t, r in srows.items()},
            "rpo": {t: r["predicted_rpo_min"] for t, r in srows.items()},
            "cost": {t: r["cost"]["total"] for t, r in srows.items()}}
    rows = []
    for sc in SCENARIOS:
        try:
            o = run_simulation(state, sc, {}, sandbox)["outcome"]
        except ScenarioError as e:
            rows.append({"scenario": sc, "applicable": False, "reason": str(e)})
            continue
        e = expectation(sc, state, base, o)
        rows.append({"scenario": sc, "applicable": True, "parameters": o["parameters"], "decision": o["final_decision"],
                     "readiness_score": o["readiness"]["score"], "readiness_status": o["readiness"]["status"],
                     "selected": o["optimization"]["selected_strategy"], **e})
    app = [r for r in rows if r["applicable"]]
    comps = sorted(state.components.values(), key=lambda c: c.key)
    return {"application": state.name, "source": source, "tuned_on": tuned_on, "input_sha256": input_fingerprint(state),
            "components": [{"key": c.key, "type": c.type} for c in comps],
            "dependencies": sorted(f"{state.components[d.source].key}->{state.components[d.target].key} ({d.criticality})"
                                   for d in state.dependencies),
            "policy": {k: state.policy[k] for k in ("max_rto_min", "max_rpo_min", "budget", "max_risk")},
            "baseline": base, "recovery_order": recovery_order_check(state), "scenarios": rows,
            "summary": {"applicable": len(app), "not_applicable": [r["scenario"] for r in rows if not r["applicable"]],
                        "decisions": {d: sum(r["decision"] == d for r in app) for d in DECISIONS},
                        "selected": {t: sum(r["selected"] == t for r in app) for t in ("full_standby", "warm_standby", "backup_restore")}
                        | {"none": sum(r["selected"] is None for r in app)},
                        "mean_readiness_score": round(sum(r["readiness_score"] for r in app) / len(app), 2) if app else None,
                        "expected_met": sum(r["met"] for r in app),
                        "mismatches": [{"scenario": r["scenario"], "failed_conditions": r["failed_conditions"]}
                                       for r in app if not r["met"]]}}


def run_h7(apps: list[tuple[str, bool, AppState]], sandbox: Path) -> dict:
    """apps: (source, tuned_on, state). The hypothesis is judged on the applications the logic was NOT tuned on."""
    per_app = [_h7_app(src, tuned, st, sandbox) for src, tuned, st in apps]
    new = [a for a in per_app if not a["tuned_on"]]
    runs = sum(a["summary"]["applicable"] for a in new)
    met = sum(a["summary"]["expected_met"] for a in new)
    order_ok = all(a["recovery_order"]["matches"] for a in per_app)
    return {
        "simulated": True, "notice": NOTICE,
        "hypothesis": ("On applications it was not tuned on, the decision logic produces the outcome each scenario's documented "
                       "intent prescribes (simulator.SCENARIOS[...]['expected'], made explicit as conditions), and the "
                       "dependency-aware recovery order agrees with the graph's stages."),
        "hypothesis_held": runs > 0 and met == runs and order_ok,
        "definition": ("each scenario runs with its default parameters on an isolated copy of each application; 'expected' is "
                       "a list of explicit conditions per scenario (see engine/research_ext.expectation); a scenario is not "
                       "applicable when the application lacks the component it targets (ScenarioError). Applications come "
                       "from seed.py (Banking API, the application the logic was developed on) and experiments/apps/*.json."),
        "applications": per_app,
        "summary": {"h7_applications": len(per_app), "h7_untuned_applications": len(new), "h7_untuned_runs": runs,
                    "h7_untuned_expected_met": met, "h7_recovery_order_matches_all": order_ok,
                    "h7_hypothesis_held": runs > 0 and met == runs and order_ok,
                    "h7_reference_app_expected_met": sum(a["summary"]["expected_met"] for a in per_app if a["tuned_on"]),
                    "h7_reference_app_runs": sum(a["summary"]["applicable"] for a in per_app if a["tuned_on"])},
    }


def extension_results(h6: dict, h7: dict) -> dict:
    """What h6_h7_results_sha256 covers: H6 without its per-case table (covered by H6.cases_sha256) and H7."""
    return {"H6": {k: v for k, v in h6.items() if k != "cases"}, "H7": h7}
