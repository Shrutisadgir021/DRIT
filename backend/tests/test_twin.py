"""Priority 3: digital-twin accuracy (conformal intervals, success probability, honest evaluation)."""
import random

import pytest

from dri.engine.twin import (MIN_CONFORMAL, UNSEEN_PRIOR, accuracy, conformal_interval, history_from, monte_carlo,
                             predict, run_twin)
from dri.services import load_state


@pytest.fixture()
def st(client):
    from dri.db import SessionLocal
    from dri.models import Application
    with SessionLocal() as s:
        return load_state(s, s.get(Application, 1))


def test_conformal_interval_needs_enough_history_and_uses_order_statistics():
    assert conformal_interval(10.0, [1.0] * (MIN_CONFORMAL - 1)) is None
    r = [0.9 + 0.01 * i for i in range(19)]  # n=19, alpha=0.2 -> ranks floor(2)=2 and ceil(18)=18
    ci = conformal_interval(10.0, r)
    assert ci["n"] == 19 and ci["low"] == pytest.approx(10 * r[1]) and ci["high"] == pytest.approx(10 * r[17])


def test_conformal_interval_has_nominal_coverage_on_exchangeable_data():
    rng = random.Random(3)
    hits = trials = 0
    for _ in range(400):
        hist = [rng.uniform(0.9, 1.25) for _ in range(30)]
        new = rng.uniform(0.9, 1.25)
        ci = conformal_interval(1.0, hist)
        trials += 1
        hits += ci["low"] <= new <= ci["high"]
    assert 0.74 <= hits / trials <= 0.92  # nominal 80 %, finite-sample guarantee >= 80 % in expectation


def test_success_probability_includes_unseen_failures_and_rpo(st):
    p = predict(st, None, samples=400, seed="t")
    a, b = UNSEEN_PRIOR
    assert p["predicts_success"]
    assert p["p_success"] == pytest.approx((1 - a / (a + b)) * p["selected"]["p_meets_rto_and_rpo"], abs=1e-4)
    # an RPO residual history that pushes the RPO over the limit lowers P(success)
    h = history_from([{"rpo_error_min": 10.0, "predicted_success": True, "selected_completed": True}] * 6)
    p2 = predict(st, h, samples=400, seed="t")
    assert p2["selected"]["p_meets_rto_and_rpo"] < p["selected"]["p_meets_rto_and_rpo"]
    # many approved plans that did not complete raise the unseen-failure estimate
    h3 = history_from([{"predicted_success": True, "selected_completed": False}] * 20)
    assert predict(st, h3, samples=200, seed="t")["p_success_model"]["p_unseen_failure"] > 0.4


def test_monte_carlo_is_deterministic_per_seed():
    steps = [{"kind": "scale", "predicted_min": 8.0}, {"kind": "cutover", "predicted_min": 2.0}]
    a = monte_carlo(steps, 11, None, 500, "s1")
    assert a == monte_carlo(steps, 11, None, 500, "s1")
    assert a != monte_carlo(steps, 11, None, 500, "s2")
    assert a["rto_p10"] <= a["rto_p50"] <= a["rto_p90"]


def test_accuracy_reports_brier_reliability_and_conformal():
    cmps = [{"outcome": "TP", "actual_success": True, "p_success": 0.9, "rto_error_min": 0.5, "rto_in_p10_p90": True,
             "rto_in_conformal": True, "conformal_width": 2.0},
            {"outcome": "FP", "actual_success": False, "p_success": 0.8, "rto_error_min": 3.0, "rto_in_p10_p90": False,
             "rto_in_conformal": False, "conformal_width": 2.0},
            {"outcome": "TN", "actual_success": False, "p_success": 0.0}]
    a = accuracy(cmps)
    assert a["brier"] == pytest.approx(((0.1) ** 2 + 0.8 ** 2 + 0) / 3, abs=1e-4)
    assert a["conformal_coverage"] == 0.5 and a["conformal_samples"] == 2
    assert {b["bin"] for b in a["reliability"]} == {"0.0-0.2", "0.8-1.0"}
    assert a["brier_baseline"] is not None


def test_rehearsal_records_measured_restore_time(st, tmp_path):
    r = run_twin(st, [], [], tmp_path, None, seed=4, samples=200)
    br = next(x for x in r["rehearsal"] if x["type"] == "backup_restore")
    step = next(s for s in br["steps"] if s["kind"] == "restore")
    assert step["status"] == "done"
    assert step["actual_sources"]["measured_restore_min"] > 0 and step["restore_measured"]["total_ms"] > 0
    assert r["comparison"]["p_success"] is not None and r["comparison"]["rto_ratio"] is not None


def test_api_conformal_kicks_in_after_history_and_accuracy_endpoint(client, operator):
    for i in range(MIN_CONFORMAL + 1):
        r = client.post("/api/applications/1/twin/rehearse", json={"scenarios": [{"scenario": "aws_region_outage"}], "seed": i,
                                                                  "samples": 200}, headers=operator)
        assert r.status_code == 201, r.text
    p = client.post("/api/applications/1/twin/predict", json={"scenarios": [], "samples": 200}, headers=operator).json()
    cf = p["prediction"]["selected"]["rto_conformal"]
    assert cf and cf["n"] >= MIN_CONFORMAL and cf["low"] < cf["high"]
    # same scenario, same model: the interval is built around the model RTO and should contain typical rehearsals
    assert cf["low"] <= 12.0 * 1.25 and cf["high"] >= 12.0 * 0.9
    acc = client.get("/api/applications/1/twin/accuracy", headers=operator).json()
    assert acc["overall"]["runs"] == MIN_CONFORMAL + 1 and acc["overall"]["brier"] is not None
    assert acc["history"]["rto_ratios"] >= MIN_CONFORMAL and "synthetic" in acc["ground_truth"]


def test_h4_cross_validation_is_out_of_sample(st, tmp_path):
    from dri.engine.research import H4_FOLDS, run_h4
    r = run_h4(st, tmp_path, samples=100, seed_blocks=(7,))
    assert r["folds"] == H4_FOLDS and len(r["runs_calibrated"]) == r["cases"] == len(r["runs_uncalibrated"])
    folds = {x["fold"] for x in r["runs_calibrated"]}
    assert folds == set(range(H4_FOLDS))
    s = r["summary"]
    for k in ("h4_brier_calibrated", "h4_conformal_coverage", "h4_rto_mae_calibrated", "h4_decision_accuracy"):
        assert s[k] is not None, k
    assert "synthetic" in r["ground_truth"]
