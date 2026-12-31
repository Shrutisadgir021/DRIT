"""Research additions: unseen fault types, calibration curve, measured block, denominators, database version."""
from datetime import timedelta

from dri.engine.research import run_h2b, run_h4, run_measured
from dri.engine.trust import restore_test
from dri.services import load_state


def _state(client):
    from dri.db import SessionLocal
    from dri.models import Application
    with SessionLocal() as s:
        st = load_state(s, s.get(Application, 1))
    st.now = max(b.created_at for b in st.backups) + timedelta(minutes=60)
    return st


def test_h4_reports_unseen_fault_types_calibration_curve_and_scope(client, tmp_path):
    r = run_h4(_state(client), tmp_path, samples=100, seed_blocks=(5,))
    u = r["unseen_fault_types"]
    assert u["runs"] and all("hidden" in x["case"] for x in u["runs"]) and u["accuracy"]["runs"] == len(u["runs"])
    assert r["calibration_curve"] and all({"bin", "n", "mean_predicted", "observed_rate"} <= set(b) for b in r["calibration_curve"])
    assert "NOT a claim about real AWS/Azure" in r["scope"]
    assert r["summary"]["h4_unseen_accuracy"] is not None


def test_h2b_states_denominators(client):
    r = run_h2b(_state(client))
    s = r["summary"]
    # rounding-level savings (bisection landing at 24.99 % instead of the 25 % anchor) are not counted as cheaper
    anchor_rows = [x for x in r["policies"] if x["max_rto_min"] == 12 and x["fixed"]]
    assert anchor_rows and not any(x["materially_cheaper"] for x in anchor_rows)
    assert "1% of the baseline" in s["h2b_definition"]
    assert s["h2b_both_feasible"] >= s["h2b_cheaper_count"] and s["h2b_both_feasible_conservative"] >= s["h2b_cheaper_count_conservative"]
    assert "denominator" in s["h2b_definition"] and "same cost/RPO/risk model" in s["h2b_definition"]


def test_measured_block_is_real_and_separate(client):
    m = run_measured(_state(client), None, runs=5)
    assert m["available"] and m["valid_runs"] == 5 and m["rows"] == 500
    assert m["total_ms"]["mean"] > 0 and len(m["total_ms"]["ci95_mean"]) == 2 and "measured" in m["note"]


def test_research_manifest_records_database_version(client, operator):
    app = client.get("/api/applications/1", headers=operator).json()
    rp = next(c for c in app["components"] if c["key"] == "database")["backups"][0]["recovery_point"]
    r = client.post("/api/applications/1/research", json={"reference_time": rp, "h4_seed_blocks": [9]}, headers=operator).json()
    db = r["manifest"]["environment"]["database"]
    assert db["dialect"] in ("sqlite", "postgresql") and db["version"]
    assert r["measured"]["available"] and "verified" in r["manifest"]["status"]


def test_restore_test_runs_five_application_transactions(tmp_path):
    from .test_restore_engines import NOW, write_dump
    rep = restore_test(write_dump(tmp_path), "v1", NOW)
    names = [t["name"] for t in rep["transactions"]]
    assert len(names) == 5 and "Overdraft is rejected" in names and {t["status"] for t in rep["transactions"]} == {"pass"}
