"""H6 (DRIT vs fixed policies) and H7 (generalisation to experiment-only applications): small, fast checks."""
from datetime import timedelta

from sqlalchemy import select

from dri import config
from dri.engine.research import hashable_results
from dri.engine.research_ext import (H6_BASELINES, expectation, extension_results, recovery_order_check, run_h6,
                                     run_h7)
from dri.experiment_apps import build_state, load_definitions
from dri.services import load_state


def _state(client):
    from dri.db import SessionLocal
    from dri.models import Application
    with SessionLocal() as s:
        st = load_state(s, s.get(Application, 1))
    st.now = max(b.created_at for b in st.backups) + timedelta(minutes=60)
    return st


def test_experiment_apps_are_valid_isolated_and_not_seeded(client, tmp_path):
    from dri.db import SessionLocal
    from dri.models import Application
    defs = load_definitions()
    assert [d["file"] for d in defs] == ["ecommerce.json", "saas_analytics.json"]
    assert all(d["experiment_only"] and len(d["sha256"]) == 64 for d in defs)
    before = config._settings
    st = build_state(defs[0], tmp_path / "apps")
    assert config._settings is before  # global settings restored
    assert st.name == "E-commerce" and {c.type for c in st.components.values()} == {"compute", "database", "external_api"}
    db = st.comp_by_key("orders_db")
    latest = st.backups_for(db.id)[0]
    assert str(tmp_path / "apps") in latest.path and st.now - latest.created_at == timedelta(minutes=60)
    assert [s.type for s in st.strategies] == ["full_standby", "warm_standby", "backup_restore"]
    saas = build_state(defs[1], tmp_path / "apps")
    assert {c.key for c in saas.components.values() if c.is_data} == {"objects", "warehouse"} and len(saas.backups) == 2
    with SessionLocal() as s:  # the product database still holds only the seeded Banking API
        assert [a.name for a in s.scalars(select(Application))] == ["Banking API"]


def test_h6_small_grid(client, tmp_path):
    r = run_h6(_state(client), tmp_path, scenarios=("no_failure", "capacity_shortage"), rto_grid=(10, 15), rpo_grid=(5,),
               budget_grid=(300, 1200))
    assert r["summary"]["h6_cases"] == len(r["cases"]) == 8
    assert r["hypothesis_held"] and r["counter_examples"] == [] and r["summary"]["h6_drit_infeasible_selections"] == 0
    pol = r["policies"]
    assert pol["drit"]["cases_with_violation"] == 0
    assert pol["always_full_standby"]["violations"]["Budget"] == 4  # 1014.7 > 300 in both states and both RTO limits
    for p in H6_BASELINES:
        assert pol[p]["both_feasible"] <= pol[p]["fully_feasible"] and pol[p]["drit_more_expensive_count"] == 0
    c = next(c for c in r["cases"] if c["scenario"] == "no_failure" and c["max_rto_min"] == 15 and c["budget"] == 300)
    assert c["drit"] == "warm_standby" and c["drit_cost"] == 285.7 and c["always_full_standby_violated"] == "Budget"
    c = next(c for c in r["cases"] if c["scenario"] == "no_failure" and c["max_rto_min"] == 10 and c["budget"] == 300)
    assert c["drit"] is None and not c["any_feasible"] and "RTO" in c["always_warm_standby_violated"]
    ext = extension_results(r, {})
    assert "cases" not in ext["H6"] and ext["H6"]["cases_sha256"] == r["cases_sha256"]


def test_h7_runs_every_applicable_scenario_and_is_deterministic(client, tmp_path):
    defs = load_definitions()
    apps = [("backend/dri/seed.py", True, _state(client))]
    apps += [(d["file"], False, build_state(d, tmp_path / "apps")) for d in defs]
    r1 = run_h7(apps, tmp_path / "sb1")
    by = {a["application"]: a for a in r1["applications"]}
    assert set(by) == {"Banking API", "E-commerce", "SaaS Analytics"}
    ecom = {x["scenario"]: x for x in by["E-commerce"]["scenarios"]}
    assert ecom["auth_outage"]["applicable"] is False  # no identity component
    assert by["E-commerce"]["summary"]["applicable"] == 12 and by["SaaS Analytics"]["summary"]["applicable"] == 13
    for a in r1["applications"]:
        assert a["recovery_order"]["matches"], a["recovery_order"]
        net = next(x for x in a["scenarios"] if x["scenario"] == "network_interruption")
        assert net["decision"] == "RECOVERY_BLOCKED" and net["met"]
    r2 = run_h7(apps, tmp_path / "sb2")
    assert hashable_results(r1) == hashable_results(r2)


def test_expectation_reports_failed_conditions(client):
    o = {"final_decision": "RECOVERY_APPROVABLE", "failed_checks": [], "parameters": {"side": "recovery"},
         "optimization": {"selected_strategy": "warm_standby", "strategies": []}, "primary_impact": {}}
    e = expectation("network_interruption", _state(client), {"decision": "RECOVERY_APPROVABLE"}, o)
    assert not e["met"] and e["failed_conditions"] == ["decision RECOVERY_BLOCKED", "network.environment fails"]
    assert e["intent"] == "Detect connectivity failure."


def test_recovery_order_check_on_banking(client):
    o = recovery_order_check(_state(client))
    assert o["order"] == ["auth", "database", "payment", "api", "frontend"]
    assert o["stages"] == [["auth", "database", "payment"], ["api"], ["frontend"]] and o["matches"]
