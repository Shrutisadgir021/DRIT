"""Priority 2: optimizer correctness."""
import math

import pytest

from dri.engine.checks import BackupVerifier, run_checks
from dri.engine.cost import estimate
from dri.engine.optimizer import evaluate, plan_steps
from dri.engine.paramopt import (BACKUP_INTERVALS_MIN, evaluate_candidate, fixed_candidates, replication_params, search,
                                 violations)
from dri.engine.state import Strategy
from dri.services import load_state


@pytest.fixture()
def st(client):
    from dri.db import SessionLocal
    from dri.models import Application
    with SessionLocal() as s:
        return load_state(s, s.get(Application, 1))


@pytest.fixture()
def ctx(st):
    bv = BackupVerifier()
    return st, run_checks(st, verifier=bv), bv


def pol(st, **kw):
    p = {k: float(v) for k, v in st.policy.items() if k != "currency"}
    p.setdefault("max_risk", 60.0)
    return {**p, **{k: float(v) for k, v in kw.items()}}


def test_anchors_reproduce_fixed_strategies_exactly(ctx):
    st, res, bv = ctx
    ev = evaluate(st, res, bv)
    by = {s["type"]: s for s in ev["strategies"]}
    for c in fixed_candidates(st, res, bv):
        o = by[c["type"]]
        assert c["cost"] == o["cost"]["total"], c["type"]
        assert math.isclose(c["rto"], o["predicted_rto_min"], abs_tol=1e-6), c["type"]
        assert math.isclose(c["risk"], o["risk"], abs_tol=1e-9), c["type"]
    # the linear model passes through the full-standby and default warm anchors
    full = evaluate_candidate(st, "replication", replication_params(st, 1.0), res, bv)
    warm = evaluate_candidate(st, "replication", replication_params(st, 0.25), res, bv)
    assert full["cost"] == by["full_standby"]["cost"]["total"] and math.isclose(full["rto"], by["full_standby"]["predicted_rto_min"])
    assert warm["cost"] == by["warm_standby"]["cost"]["total"] and math.isclose(warm["rto"], by["warm_standby"]["predicted_rto_min"])


def test_backup_runs_are_priced_in_both_optimizers(ctx):
    st, res, bv = ctx
    br = next(s for s in st.strategies if s.type == "backup_restore")
    e = estimate(st, br)
    assert e["breakdown"]["backup_operations"] > 0
    e5 = estimate(st, Strategy(-1, "backup_restore", "x", {**br.params, "backup_interval_min": 5}))
    assert e5["total"] > e["total"]  # more frequent backups cost more
    rep = estimate(st, next(s for s in st.strategies if s.type == "warm_standby"))
    assert "backup_operations" not in rep["breakdown"]


@pytest.mark.parametrize("model", ["linear", "conservative"])
def test_monotone_in_standby_fraction(ctx, model):
    st, res, bv = ctx
    cs = [evaluate_candidate(st, "replication", replication_params(st, i / 100, model), res, bv) for i in range(101)]
    for a, b in zip(cs, cs[1:]):
        assert b["cost"] >= a["cost"] - 1e-9
        assert b["rto"] <= a["rto"] + 1e-9
        assert b["risk"] <= a["risk"] + 1e-9
        assert b["vcpu_at_failover"] <= a["vcpu_at_failover"] + 1e-9


def test_conservative_never_beats_linear(ctx):
    st, res, bv = ctx
    for i in range(101):
        lin = evaluate_candidate(st, "replication", replication_params(st, i / 100, "linear"), res, bv)
        con = evaluate_candidate(st, "replication", replication_params(st, i / 100, "conservative"), res, bv)
        assert con["rto"] >= lin["rto"] - 1e-9 and con["risk"] >= lin["risk"] - 1e-9


def _brute(st, res, bv, p, n=2000):
    """Independent reference: dense enumeration, no bisection, no shared ranking code."""
    best = None
    for i in range(n + 1):
        c = evaluate_candidate(st, "replication", replication_params(st, i / n), res, bv)
        if not violations(c, p) and (best is None or c["cost"] < best["cost"]):
            best = c
    for iv in BACKUP_INTERVALS_MIN:
        bk = next(s for s in st.strategies if s.type == "backup_restore").params
        c = evaluate_candidate(st, "backup", {**bk, "standby_fraction": 0.0, "backup_interval_min": float(iv)}, res, bv)
        if not violations(c, p) and (best is None or c["cost"] < best["cost"]):
            best = c
    return best


@pytest.mark.parametrize("rto,budget,rpo", [(15, 500, 5), (10, 800, 5), (12, 300, 5), (20, 300, 5), (8, 300, 5),
                                            (60, 300, 120), (45, 150, 60), (5, 2000, 5)])
def test_optimum_matches_brute_force_and_is_feasible(ctx, rto, budget, rpo):
    st, res, bv = ctx
    p = pol(st, max_rto_min=rto, budget=budget, max_rpo_min=rpo)
    o = search(st, {"max_rto_min": rto, "budget": budget, "max_rpo_min": rpo}, results=res, bv=bv, include_sweep=False)
    ref = _brute(st, res, bv, p)
    if ref is None:
        assert o["optimum"] is None and o["infeasible_reasons"]
        return
    assert o["optimum"] is not None
    opt = o["optimum"]
    assert opt["feasible"] and not opt["violations"]
    assert opt["rto"] <= rto + 1e-6 and opt["cost"] <= budget + 1e-6 and opt["rpo"] <= rpo + 1e-6
    # the refined optimum is at least as cheap as a 2000-point brute force, and never cheaper than the true minimum
    # by more than one fine-grid step of cost
    assert opt["cost"] <= ref["cost"] + 1e-6
    step_cost = abs(evaluate_candidate(st, "replication", replication_params(st, 0.0005), res, bv)["cost"]
                    - evaluate_candidate(st, "replication", replication_params(st, 0.0), res, bv)["cost"])
    assert opt["cost"] >= ref["cost"] - step_cost - 0.01


def test_loosening_a_limit_never_raises_the_optimum_cost(ctx):
    st, res, bv = ctx
    prev = math.inf
    for rto in (8, 10, 12, 15, 20, 30, 60):
        o = search(st, {"max_rto_min": rto}, results=res, bv=bv, include_sweep=False)
        c = o["optimum"]["cost"] if o["optimum"] else math.inf
        assert c <= prev + 1e-9
        prev = c
    prev = math.inf
    for budget in (100, 300, 500, 1000, 2000):
        o = search(st, {"max_rto_min": 10, "budget": budget}, results=res, bv=bv, include_sweep=False)
        c = o["optimum"]["cost"] if o["optimum"] else math.inf
        assert c <= prev + 1e-9
        prev = c


def test_saving_is_reported_as_a_range_and_conservative_matches_anchors(ctx):
    st, res, bv = ctx
    o = search(st, results=res, bv=bv, include_sweep=False)
    lo, hi = o["saving_range"]
    assert lo <= hi
    assert o["conservative"]["saving_vs_fixed"] == lo or o["optimum"]["saving_vs_fixed"] == lo
    assert o["monotone"] is True and o["refined"] is True
    # conservative model: optimum sits on an anchor, so it can never beat the best fixed strategy here
    assert o["conservative"]["cost"] >= o["fixed_strategy_optimum"]["cost"] - 1e-6


def test_infeasible_policy_returns_reasons(ctx):
    st, res, bv = ctx
    o = search(st, {"max_rto_min": 1, "budget": 10}, results=res, bv=bv, include_sweep=False)
    assert o["optimum"] is None and {"RTO", "Budget"} <= set(o["infeasible_reasons"])


def test_capacity_constraint_respected(ctx):
    st, res, bv = ctx
    st.recovery_env.attributes["available_vcpu"] = 2
    o = search(st, {"max_rto_min": 30, "budget": 2000}, results=run_checks(st, verifier=bv), bv=bv, include_sweep=False)
    if o["optimum"]:
        assert o["optimum"]["vcpu_at_failover"] <= 2 + 1e-9


def test_api_parametric_and_apply(client, operator):
    r = client.post("/api/applications/1/optimize/parametric", json={}, headers=operator).json()
    assert r["optimum"]["feasible"] and r["comparison_basis"] and r["saving_range"]
    ap = r["optimum"]["apply_to"]
    app = client.get("/api/applications/1", headers=operator).json()
    sid = next(s["id"] for s in app["strategies"] if s["type"] == ap["strategy_type"])
    assert client.patch(f"/api/applications/1/strategies/{sid}", json={"params": ap["params"]}, headers=operator).status_code == 200
    run = client.post("/api/applications/1/validate", headers=operator).json()
    sel = next(s for s in run["optimization"]["strategies"] if s["type"] == run["optimization"]["selected_strategy"])
    # after applying, the readiness optimizer selects the applied configuration at the predicted cost
    assert ap["feasible"]
    assert math.isclose(sel["cost"]["total"], ap["cost"], abs_tol=0.01)
    assert abs(ap["cost"] - r["optimum"]["cost"]) < 0.2  # rounding the fraction up to 4 decimals costs < 0.2/month
    assert sel["predicted_rto_min"] <= 15


def test_plan_steps_unchanged_for_fixed_strategies(ctx):
    st, res, bv = ctx
    warm = next(s for s in st.strategies if s.type == "warm_standby")
    assert round(sum(x["predicted_min"] for x in plan_steps(st, warm, bv)), 2) == 12.0
