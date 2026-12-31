"""Priority 4: failover safety (fencing, single recovery at a time, split-brain, real consistency check)."""
from dri import orchestrator
from dri.db import SessionLocal, utcnow
from dri.models import RecoveryExecution

from .conftest import resource_id


def _envs(client, h):
    return client.get("/api/applications/1", headers=h).json()["environments"]


def _failover(client, admin, operator):
    client.post("/api/applications/1/simulator/disaster", json={"scope": "region"}, headers=operator)
    ex = client.post("/api/applications/1/failover", json={"confirm": True, "reason": "drill"}, headers=admin).json()
    assert ex["status"] == "completed", ex
    return ex


def test_failover_fences_primary_before_promotion_and_cutover(client, admin, operator):
    ex = _failover(client, admin, operator)
    names = [s["name"] for s in ex["steps"]]
    fence = names.index("Fence old primary before promotion")
    assert fence < names.index("Promote recovery replicas to primary") < names.index("Redirect traffic (DNS cutover)")
    epoch = ex["details"]["writer_epoch"]
    e = _envs(client, admin)
    assert e["primary"]["attributes"]["fenced"] is True and e["primary"]["attributes"]["fence_epoch"] == epoch
    assert e["recovery"]["attributes"]["writer_epoch"] == epoch and e["recovery"]["attributes"]["fenced"] is False


def test_split_brain_writes_block_failback_until_reconciled(client, admin, operator):
    _failover(client, admin, operator)
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    w = client.post("/api/applications/1/simulator/primary-writes", json={"count": 7}, headers=operator).json()
    assert w["writes_since_fence"] == 7
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "aborted" and "split-brain" in fb["details"]["outcome_reason"]
    assert client.get("/api/applications/1", headers=admin).json()["active_site"] == "recovery"  # nothing moved
    client.post("/api/applications/1/simulator/primary-writes", json={"count": 0}, headers=operator)  # reconciled
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "completed", fb
    e = _envs(client, admin)
    assert e["primary"]["attributes"]["fenced"] is False and e["recovery"]["attributes"]["fenced"] is True
    assert e["primary"]["attributes"]["writer_epoch"] == fb["details"]["writer_epoch"] > 1


def test_primary_writes_simulator_requires_a_fence(client, operator):
    assert client.post("/api/applications/1/simulator/primary-writes", json={"count": 1}, headers=operator).status_code == 409


def test_failback_consistency_uses_real_data_and_detects_transfer_faults(client, admin, operator, app_detail):
    _failover(client, admin, operator)
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    rid = resource_id(app_detail, "database", "recovery")
    client.patch(f"/api/simulator/resource/{rid}", json={"attributes": {"sync_fault": "drop_row"}}, headers=operator)
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "aborted" and "data consistency check failed" in fb["details"]["outcome_reason"]
    sync = next(s for s in fb["steps"] if s["name"] == "Synchronize data recovery -> primary")
    db_sync = sync["sync"]["database"]
    assert not db_sync["valid"] and {c["id"] for c in db_sync["checks"] if c["status"] == "fail"} >= {"row_count", "rows_sha256"}
    client.patch(f"/api/simulator/resource/{rid}", json={"attributes": {"sync_fault": None}}, headers=operator)
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "completed", fb
    check = next(s for s in fb["steps"] if s["name"] == "Check data consistency")
    assert check["status"] == "done" and len(check["row_digests"]["database"]) == 64
    app = client.get("/api/applications/1", headers=admin).json()
    db = next(c for c in app["components"] if c["key"] == "database")
    assert db["resources"]["primary"]["attributes"]["row_checksum"] == check["row_digests"]["database"][:16]
    assert db["resources"]["primary"]["attributes"]["row_checksum"] == db["resources"]["recovery"]["attributes"]["row_checksum"]


def test_second_recovery_while_one_runs_gets_409(client, admin, operator):
    client.post("/api/applications/1/simulator/disaster", json={"scope": "region"}, headers=operator)
    with SessionLocal() as s:
        with orchestrator.recovery_lock(s, 1):
            r = client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin)
            assert r.status_code == 409 and "in progress" in r.json()["detail"]
    assert client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin).json()["status"] == "completed"


def test_running_execution_row_blocks_and_stale_one_is_cleared(client, admin, operator):
    from datetime import timedelta
    client.post("/api/applications/1/simulator/disaster", json={"scope": "region"}, headers=operator)
    with SessionLocal() as s:
        s.add(RecoveryExecution(application_id=1, kind="failover", status="running", started_at=utcnow()))
        s.commit()
    r = client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin)
    assert r.status_code == 409 and "still running" in r.json()["detail"]
    with SessionLocal() as s:
        ex = s.query(RecoveryExecution).filter_by(status="running").one()
        ex.started_at = utcnow() - timedelta(hours=2)
        s.commit()
    assert client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin).json()["status"] == "completed"
    with SessionLocal() as s:
        assert s.query(RecoveryExecution).filter_by(status="running").count() == 0


def test_aborted_failover_releases_the_fence(client, admin, operator):
    # backup-restore only, then the restore fails: the primary must not stay fenced
    client.put("/api/applications/1/policy", json={"max_rto_min": 60, "max_rpo_min": 120, "budget": 200}, headers=operator)
    client.post("/api/applications/1/backups", json={"component": "database"}, headers=operator)
    from dri.models import Backup
    with SessionLocal() as s:
        b = s.query(Backup).order_by(Backup.id.desc()).first()
        orig = b.path
    orchestrator_restore = orchestrator.restore_test

    def failing(path, *a, **k):
        rep = orchestrator_restore(path, *a, **k)
        rep["valid"] = False
        rep["checks"].append({"id": "injected", "name": "Injected failure", "status": "fail", "detail": "test"})
        return rep
    orchestrator.restore_test = failing
    try:
        ex = client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin).json()
    finally:
        orchestrator.restore_test = orchestrator_restore
    assert ex["status"] == "aborted", ex
    assert any(s["name"].startswith("Release fence") for s in ex["steps"])
    e = _envs(client, admin)
    assert not e["primary"]["attributes"].get("fenced") and client.get("/api/applications/1", headers=admin).json()["active_site"] == "primary"
    assert orig


def test_fence_attributes_are_not_drift_and_not_patchable(client, admin, operator, app_detail):
    _failover(client, admin, operator)
    env_id = app_detail["environments"]["primary"]["id"]
    r = client.patch(f"/api/environments/{env_id}", json={"attributes": {"fenced": False}}, headers=operator)
    assert r.status_code == 422
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    assert client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()["status"] == "completed"
    s = client.post("/api/applications/1/changes/scan", headers=operator).json()
    assert not any(c["change_type"] in orchestrator.FENCE_KEYS for c in s["changes"])
