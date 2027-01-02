"""GET /api/applications/{id}/drift-since-approval."""
from .conftest import resource_id

URL = "/api/applications/1/drift-since-approval"


def test_never_approved(client, operator, viewer, app_detail):
    r = client.get(URL, headers=viewer)
    assert r.status_code == 200
    d = r.json()
    assert d["approved_run"] is None and d["latest_run"] is None and d["never_approved"] is True
    assert d["message"].startswith("never approved") and d["checks_changed"] == [] and d["changes"] == []
    # first validation is already blocked (the change runs a full validation: no baseline)
    rid = resource_id(app_detail, "auth", "recovery")
    client.patch(f"/api/resources/{rid}", json={"attributes": {"credential_valid": False}}, headers=operator)
    d = client.get(URL, headers=viewer).json()
    assert d["approved_run"] is None and d["never_approved"] is True and d["message"].startswith("never approved")
    assert d["latest_run"]["final_decision"] == "RECOVERY_BLOCKED"
    assert d["decision"] == {"before": None, "after": "RECOVERY_BLOCKED", "changed": None}


def test_drift_after_approval(client, operator, viewer, app_detail):
    approved = client.post("/api/applications/1/validate", headers=operator).json()
    assert approved["final_decision"] == "RECOVERY_APPROVABLE"
    d = client.get(URL, headers=viewer).json()
    assert d["approved_run"]["id"] == approved["id"] and d["same_run"] is True
    assert d["checks_changed"] == [] and d["changes"] == [] and d["decision"]["changed"] is False

    # managed change that blocks recovery, then an out-of-band change found by a scan
    rid = resource_id(app_detail, "auth", "recovery")
    broken = client.patch(f"/api/resources/{rid}", json={"attributes": {"credential_valid": False}}, headers=operator).json()
    env_id = app_detail["environments"]["recovery"]["id"]
    client.patch(f"/api/simulator/environment/{env_id}", json={"attributes": {"available_vcpu": 64}}, headers=operator)
    scan = client.post("/api/applications/1/changes/scan", headers=operator).json()
    latest_id = scan["validation_run"]["id"]

    d = client.get(URL, headers=viewer).json()
    assert d["never_approved"] is False and d["same_run"] is False
    assert d["approved_run"]["id"] == approved["id"] and d["latest_run"]["id"] == latest_id
    assert d["decision"] == {"before": "RECOVERY_APPROVABLE", "after": "RECOVERY_BLOCKED", "changed": True}
    assert d["readiness"]["before"] == approved["readiness"]["score"]
    assert d["readiness"]["delta"] == round(d["readiness"]["after"] - d["readiness"]["before"], 2)
    chk = next(c for c in d["checks_changed"] if c["check_id"] == "security.secret:auth")
    assert (chk["before"], chk["after"]) == ("pass", "fail") and chk["name"]
    kinds = {(c["change_type"], c["source"]) for c in d["changes"]}
    assert ("credential_valid", "managed") in kinds and ("available_vcpu", "scan") in kinds
    assert {c["validation_run_id"] for c in d["changes"]} == {broken["validation_run"]["id"], latest_id}
    assert d["simulated"] is True

    # fixed again: the new approval is the baseline, nothing has drifted
    client.patch(f"/api/resources/{rid}", json={"attributes": {"credential_valid": True}}, headers=operator)
    d = client.get(URL, headers=viewer).json()
    assert d["same_run"] is True and d["approved_run"]["id"] == d["latest_run"]["id"] != approved["id"]
    assert d["checks_changed"] == [] and d["changes"] == []


def test_drift_unknown_app_and_auth(client, viewer):
    assert client.get("/api/applications/999/drift-since-approval", headers=viewer).status_code == 404
    assert client.get(URL).status_code == 401
