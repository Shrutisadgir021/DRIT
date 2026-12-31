"""Background job logic (run directly, without a broker) and system/metrics endpoints."""
from dri import tasks

from .conftest import resource_id


def test_scheduled_drift_scan_detects_out_of_band_change(client, operator, app_detail):
    client.post("/api/applications/1/validate", headers=operator)
    rid = resource_id(app_detail, "api", "recovery")
    client.patch(f"/api/simulator/resource/{rid}", json={"attributes": {"can_start": False}}, headers=operator)
    out = tasks.drift_scan_all()
    assert out == [{"application_id": 1, "changes": 1, "validation_run_id": out[0]["validation_run_id"]}]
    run = client.get(f"/api/validation-runs/{out[0]['validation_run_id']}", headers=operator).json()
    assert run["kind"] == "targeted" and run["final_decision"] == "RECOVERY_BLOCKED"
    changes = client.get("/api/applications/1/changes", headers=operator).json()
    assert changes[0]["source"] == "scan" and changes[0]["change_type"] == "can_start"
    assert tasks.drift_scan_all()[0]["changes"] == 0  # nothing new


def test_full_validation_records_drift_instead_of_absorbing_it(client, operator, app_detail):
    client.post("/api/applications/1/validate", headers=operator)
    rid = resource_id(app_detail, "auth", "recovery")
    client.patch(f"/api/simulator/resource/{rid}", json={"attributes": {"credential_valid": False}}, headers=operator)
    out = tasks.full_validation_all()  # the scheduled full run happens before any drift scan
    changes = client.get("/api/applications/1/changes", headers=operator).json()
    assert changes[0]["source"] == "scan" and changes[0]["change_type"] == "credential_valid"
    assert changes[0]["validation_run_id"] == out[0]["validation_run_id"]
    run = client.get(f"/api/validation-runs/{out[0]['validation_run_id']}", headers=operator).json()
    assert "out-of-band change" in run["trigger"] and run["final_decision"] == "RECOVERY_BLOCKED"


def test_failback_sync_is_not_reported_as_drift(client, admin, operator):
    client.post("/api/applications/1/simulator/disaster", json={"scope": "region"}, headers=operator)
    client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin)
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    assert client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()["status"] == "completed"
    assert tasks.drift_scan_all()[0]["changes"] == 0


def test_scheduled_full_validation(client, operator):
    out = tasks.full_validation_all()
    assert out[0]["final_decision"] == "RECOVERY_APPROVABLE"
    runs = client.get("/api/applications/1/validation-runs", headers=operator).json()
    assert runs[0]["trigger"] == "scheduled full validation"
    audit = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    log = client.get("/api/audit", headers={"Authorization": f"Bearer {audit}"}).json()
    assert any(entry["actor"] == "scheduler" for entry in log)


def test_validate_app_task(client, operator):
    r = tasks.validate_app(1, "tester", "unit test")
    assert r["final_decision"] == "RECOVERY_APPROVABLE"


def test_local_mode_reports_jobs_disabled(client, operator):
    s = client.get("/api/system", headers=operator).json()
    assert s["database"] in ("sqlite", "postgresql") and s["jobs"]["enabled"] is False
    assert client.post("/api/applications/1/validate/async", headers=operator).status_code == 503


def test_metrics_reflect_database_state(client, operator):
    tasks.full_validation_all()  # work done outside the API request path
    m = client.get("/metrics").text
    assert 'dri_recovery_approved{application="Banking API"} 1.0' in m
    assert 'dri_validation_runs_stored{kind="full"} 1.0' in m
    assert "dri_evidence_records" in m
