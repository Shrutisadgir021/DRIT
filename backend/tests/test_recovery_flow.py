import pytest

from dri import db as dbmod
from dri.models import EvidenceRecord

from .conftest import resource_id


def test_full_failover_failback_cycle(client, admin, operator):
    d = client.post("/api/applications/1/simulator/disaster", json={"scope": "region"}, headers=operator).json()
    assert d["primary_impact"]["application_availability"] == "unavailable"
    ex = client.post("/api/applications/1/failover", json={"confirm": True, "reason": "AWS region outage"}, headers=admin).json()
    assert ex["status"] == "completed", ex
    assert ex["strategy"] == "warm_standby"
    assert ex["predicted_rto_min"] == 12.0
    assert ex["actual_rto_min"] is not None and ex["actual_rto_min"] >= 0.9 * ex["predicted_rto_min"]
    assert "rto_prediction_error_min" in ex["details"]
    names = [s["name"] for s in ex["steps"]]
    assert names.index("Application-level verification") < names.index("Redirect traffic (DNS cutover)")
    app = client.get("/api/applications/1", headers=admin).json()
    assert app["active_site"] == "recovery"
    assert app["environments"]["recovery"]["attributes"]["serving_traffic"] is True

    # second failover refused
    assert client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin).status_code == 409
    # failback refused while primary is still down
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "aborted" and "primary not stable" in fb["details"]["outcome_reason"]
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    fb = client.post("/api/applications/1/failback", json={"confirm": True, "reason": "primary recovered"}, headers=admin).json()
    assert fb["status"] == "completed", fb
    assert client.get("/api/applications/1", headers=admin).json()["active_site"] == "primary"
    pdf = client.get(f"/api/executions/{fb['id']}/report?format=pdf", headers=admin)
    assert pdf.content[:5] == b"%PDF-"


def test_failover_rejected_when_blocked(client, admin, operator, app_detail):
    env_id = app_detail["environments"]["recovery"]["id"]
    client.patch(f"/api/environments/{env_id}", json={"attributes": {"credential_valid": False}}, headers=operator)
    ex = client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin).json()
    assert ex["status"] == "rejected"
    assert "service principal" in ex["details"]["outcome_reason"]
    assert client.get("/api/applications/1", headers=admin).json()["active_site"] == "primary"


def test_failover_backup_restore_restores_and_verifies_in_sandbox(client, admin, operator):
    # make backup_restore the only feasible strategy: generous RTO/RPO, small budget, fresh backup
    client.put("/api/applications/1/policy", json={"max_rto_min": 60, "max_rpo_min": 120, "budget": 200}, headers=operator)
    client.post("/api/applications/1/backups", json={"component": "database"}, headers=operator)
    ex = client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin).json()
    assert ex["status"] == "completed", ex
    assert ex["strategy"] == "backup_restore"
    restore = next(s for s in ex["steps"] if s.get("kind") == "restore")
    assert "SHA-256 verified" in restore["detail"] and "sandbox_wall_clock_ms" in restore


def test_capacity_shortage_prefers_full_standby_when_budget_allows(client, operator):
    client.put("/api/applications/1/policy", json={"max_rto_min": 15, "max_rpo_min": 5, "budget": 2000}, headers=operator)
    o = client.post("/api/applications/1/simulations", json={"scenario": "capacity_shortage", "parameters": {"available_vcpu": 4}},
                    headers=operator).json()["predicted_outcome"]
    assert o["optimization"]["selected_strategy"] == "full_standby"
    warm = next(s for s in o["optimization"]["strategies"] if s["type"] == "warm_standby")
    assert any("capacity" in x.lower() for x in warm["rejection_reasons"])


@pytest.mark.parametrize("scenario,params,expect", [
    ("aws_region_outage", {}, "RECOVERY_APPROVABLE"),
    ("primary_service_failure", {"component": "api"}, "RECOVERY_APPROVABLE"),
    ("database_failure", {"side": "primary"}, "RECOVERY_APPROVABLE"),
    ("database_failure", {"side": "recovery"}, "RECOVERY_BLOCKED"),
    ("network_interruption", {}, "RECOVERY_BLOCKED"),
    ("high_latency", {"latency_ms": 300}, "NO_FEASIBLE_STRATEGY"),
    ("invalid_credentials", {}, "RECOVERY_BLOCKED"),
    ("missing_dns", {}, "RECOVERY_BLOCKED"),
    ("replication_delay", {"lag_min": 20}, "NO_FEASIBLE_STRATEGY"),
    ("capacity_shortage", {"available_vcpu": 4}, "NO_FEASIBLE_STRATEGY"),
    ("auth_outage", {}, "RECOVERY_BLOCKED"),
    ("backup_corruption", {}, "RECOVERY_APPROVABLE"),  # replication strategies remain valid; backup_restore rejected
    ("missing_configuration", {"component": "api", "key": "DB_URL"}, "RECOVERY_BLOCKED"),
])
def test_all_scenarios(client, operator, scenario, params, expect):
    r = client.post("/api/applications/1/simulations", json={"scenario": scenario, "parameters": params}, headers=operator)
    assert r.status_code == 201, r.text
    o = r.json()["predicted_outcome"]
    assert o["final_decision"] == expect, (scenario, o["summary"])
    assert o["simulated"] is True


def test_simulation_does_not_mutate_persisted_state(client, operator, admin):
    before = client.get("/api/applications/1", headers=admin).json()
    for s in ("aws_region_outage", "backup_corruption", "invalid_credentials"):
        client.post("/api/applications/1/simulations", json={"scenario": s}, headers=operator)
    after = client.get("/api/applications/1", headers=admin).json()
    assert before["components"] == after["components"] and before["environments"] == after["environments"]
    b = next(c for c in after["components"] if c["key"] == "database")["backups"][0]
    assert client.post(f"/api/backups/{b['id']}/verify", headers=operator).json()["integrity_status"] == "valid"


def test_bad_scenario_inputs(client, operator):
    assert client.post("/api/applications/1/simulations", json={"scenario": "nope"}, headers=operator).status_code == 422
    assert client.post("/api/applications/1/simulations", json={"scenario": "high_latency", "parameters": {"latency_ms": "x"}},
                       headers=operator).status_code == 422
    assert client.post("/api/applications/1/simulations", json={"scenario": "database_failure", "parameters": {"bogus": 1}},
                       headers=operator).status_code == 422


def test_evidence_chain_detects_tampering(client, operator):
    client.post("/api/applications/1/validate", headers=operator)
    client.post("/api/applications/1/simulations", json={"scenario": "auth_outage"}, headers=operator)
    v = client.get("/api/evidence-chain/verify", headers=operator).json()
    assert v["valid"] and v["records_checked"] >= 2
    with dbmod.SessionLocal() as s:
        rec = s.get(EvidenceRecord, 1)
        rec.payload = {**rec.payload, "final_decision": "TAMPERED"}
        s.commit()
    v = client.get("/api/evidence-chain/verify", headers=operator).json()
    assert v["valid"] is False and v["first_invalid_id"] == 1


def test_rbac_and_auth(client, viewer, operator):
    assert client.post("/api/applications/1/validate", headers=viewer).status_code == 403
    assert client.get("/api/audit", headers=operator).status_code == 403
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    assert client.get("/api/applications", headers={"Authorization": "Bearer garbage"}).status_code == 401
    client.post("/api/auth/logout", headers=viewer)
    assert client.get("/api/auth/me", headers=viewer).status_code == 401


def test_schema_change_on_primary_blocks_replication_strategies(client, operator, app_detail):
    rid = resource_id(app_detail, "database", "primary")
    r = client.patch(f"/api/resources/{rid}", json={"attributes": {"schema_version": "v2"}}, headers=operator).json()
    run = r["validation_run"]
    opt = run["optimization"]
    for t in ("full_standby", "warm_standby"):
        s = next(x for x in opt["strategies"] if x["type"] == t)
        assert "data.schema:database" in s["blocker_check_ids"]
    assert run["readiness"]["status"] != "Blocked"  # scoped blocker, not global


def test_metrics_endpoint(client, operator):
    client.post("/api/applications/1/validate", headers=operator)
    m = client.get("/metrics").text
    assert "dri_validations_total" in m and 'dri_readiness_score{application="Banking API"}' in m
