"""One test (or more) per PRD v3 acceptance criterion AC-01 .. AC-15."""
import copy

from dri.seed import DEMO_APP

from .conftest import check, resource_id, strategy


def new_app_payload(name="Orders Service", **policy):
    p = copy.deepcopy(DEMO_APP)
    p["name"] = name
    p["policy"].update(policy)
    return p


# AC-01 / AC-02 -------------------------------------------------------------

def test_ac01_ac02_register_application_with_primary_and_recovery(client, operator):
    r = client.post("/api/applications", json=new_app_payload(), headers=operator)
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["environments"]["primary"]["provider"] == "aws"
    assert a["environments"]["recovery"]["provider"] == "azure"
    assert a["environments"]["primary"]["simulation_mode"] is True
    assert a["policy"]["max_rto_min"] == 15 and a["policy"]["max_rpo_min"] == 5 and a["policy"]["budget"] == 500
    assert {c["key"] for c in a["components"]} == {"frontend", "api", "database", "auth", "payment"}
    assert all({"primary", "recovery"} <= set(c["resources"]) for c in a["components"])
    db = next(c for c in a["components"] if c["key"] == "database")
    assert len(db["backups"]) == 1 and len(db["backups"][0]["sha256"]) == 64
    assert len(a["strategies"]) == 3


def test_ac01_registration_validation(client, operator):
    bad = new_app_payload("Bad1")
    bad["dependencies"].append({"source": "database", "target": "frontend"})  # cycle
    assert client.post("/api/applications", json=bad, headers=operator).status_code == 422
    bad = new_app_payload("Bad2")
    bad["dependencies"].append({"source": "api", "target": "nope"})
    assert client.post("/api/applications", json=bad, headers=operator).status_code == 422
    dup = new_app_payload("Banking API")
    assert client.post("/api/applications", json=dup, headers=operator).status_code == 409


# AC-03 ---------------------------------------------------------------------

def test_ac03_dependency_graph_order_and_criticality(client, viewer):
    g = client.get("/api/applications/1/graph", headers=viewer).json()
    assert len(g["nodes"]) == 5 and len(g["edges"]) == 4
    order = g["recovery_order"]
    assert order.index("database") < order.index("api") < order.index("frontend")
    assert order.index("auth") < order.index("api")
    assert set(g["critical_components"]) == {"frontend", "api", "database", "auth"}
    assert "payment" not in g["critical_components"]
    assert g["entry_points"] == ["frontend"]
    assert g["recovery_stages"][-1] == ["frontend"]


def test_ac03_cycle_rejected_on_add(client, operator):
    r = client.post("/api/applications/1/dependencies", json={"source": "database", "target": "frontend"}, headers=operator)
    assert r.status_code == 422 and "cycle" in r.text


# AC-04 / AC-05 -------------------------------------------------------------

def test_ac04_critical_dependency_failure_detected(client, operator):
    sim = client.post("/api/applications/1/simulations", json={"scenario": "database_failure", "parameters": {"side": "recovery"}},
                      headers=operator).json()
    o = sim["predicted_outcome"]
    assert o["final_decision"] == "RECOVERY_BLOCKED"
    assert any(b["check_id"] == "network.dependency:api->database" for b in o["readiness"]["blockers"])
    assert set(o["recovery_impact"]["unavailable"]) == {"database", "api", "frontend"}


def test_ac05_mandatory_failure_blocks_even_with_high_score(client, operator, app_detail):
    """Invalid recovery credential on one component: score stays high but recovery is blocked."""
    rid = resource_id(app_detail, "database", "recovery")
    r = client.patch(f"/api/resources/{rid}", json={"attributes": {"credential_valid": False}}, headers=operator).json()
    rd = r["validation_run"]["readiness"]
    assert rd["score"] >= 75, rd["score"]
    assert rd["status"] == "Blocked" and rd["approved"] is False
    assert r["validation_run"]["final_decision"] == "RECOVERY_BLOCKED"
    assert all(not s["feasible"] for s in r["validation_run"]["optimization"]["strategies"])


# AC-06 ---------------------------------------------------------------------

def test_ac06_readiness_has_explanations(client, operator):
    run = client.post("/api/applications/1/validate", headers=operator).json()
    rd = run["readiness"]
    assert len(rd["explanation"]) == 7
    assert set(rd["category_scores"]) == {"backup", "data", "infrastructure", "network", "security", "configuration", "application"}
    assert all(r["message"] for r in run["results"])
    assert all(r["recommendation"] for r in run["results"] if r["result"] != "pass")


# AC-07 / AC-08 / AC-09 -----------------------------------------------------

def test_ac07_three_strategies_compared_and_cheapest_feasible_selected(client, operator):
    run = client.post("/api/applications/1/validate", headers=operator).json()
    opt = run["optimization"]
    assert {s["type"] for s in opt["strategies"]} == {"full_standby", "warm_standby", "backup_restore"}
    assert opt["selected_strategy"] == "warm_standby"
    assert any("Budget" in x for x in strategy(opt, "full_standby")["rejection_reasons"])
    assert opt["explanation"][0].startswith("Selected Partial / warm standby")


def test_ac08_rto_and_rpo_violations_rejected(client, operator):
    run = client.post("/api/applications/1/validate", headers=operator).json()
    br = strategy(run, "backup_restore")
    assert not br["feasible"]
    assert any(x.startswith("RTO:") for x in br["rejection_reasons"])
    assert any(x.startswith("RPO:") for x in br["rejection_reasons"])
    sim = client.post("/api/applications/1/simulations", json={"scenario": "replication_delay", "parameters": {"lag_min": 20}},
                      headers=operator).json()["predicted_outcome"]
    for s in sim["optimization"]["strategies"]:
        if s["type"] in ("full_standby", "warm_standby"):
            assert any(x.startswith("RPO:") for x in s["rejection_reasons"])


def test_ac09_no_feasible_strategy_reported(client, operator):
    r = client.put("/api/applications/1/policy", json={"max_rto_min": 15, "max_rpo_min": 5, "budget": 50}, headers=operator)
    assert r.status_code == 200
    run = client.post("/api/applications/1/validate", headers=operator).json()
    assert run["optimization"]["selected_strategy"] is None
    assert run["optimization"]["decision"] == "no_feasible_strategy"
    assert run["final_decision"] == "NO_FEASIBLE_STRATEGY"
    assert "No feasible strategy" in run["optimization"]["explanation"][0]


# AC-10 ---------------------------------------------------------------------

def test_ac10_simulations_reproducible(client, operator):
    for scenario in ("high_latency", "backup_corruption", "capacity_shortage"):
        s = client.post("/api/applications/1/simulations", json={"scenario": scenario}, headers=operator).json()
        rp = client.post(f"/api/simulations/{s['id']}/replay", headers=operator).json()
        assert rp["reproducible"] is True, scenario


# AC-11 ---------------------------------------------------------------------

def test_ac11_backup_integrity_evidence(client, operator, app_detail):
    b = next(c for c in app_detail["components"] if c["key"] == "database")["backups"][0]
    v = client.post(f"/api/backups/{b['id']}/verify", headers=operator).json()
    assert v["integrity_status"] == "valid" and v["verification"]["actual_sha256"] == b["sha256"]
    ev = client.get("/api/applications/1/evidence", headers=operator).json()
    assert any(e["evidence_type"] == "backup_verification" and e["ref_id"] == b["id"] for e in ev)


def test_ac11_corrupted_backup_rejected(client, operator):
    o = client.post("/api/applications/1/simulations", json={"scenario": "backup_corruption"}, headers=operator).json()["predicted_outcome"]
    fc = next(f for f in o["failed_checks"] if f["check_id"] == "backup.integrity:database")
    assert fc["evidence"]["exists"] and fc["evidence"]["actual_sha256"] != fc["evidence"]["expected_sha256"]
    br = next(s for s in o["optimization"]["strategies"] if s["type"] == "backup_restore")
    assert any(x.startswith("Mandatory checks") for x in br["rejection_reasons"])


# AC-12 ---------------------------------------------------------------------

def test_ac12_report_contains_failed_checks_and_recommendations(client, operator, app_detail):
    rid = resource_id(app_detail, "api", "recovery")
    r = client.patch(f"/api/resources/{rid}", json={"attributes": {"config": {"DB_URL": "ref://x"}}}, headers=operator).json()
    run_id = r["validation_run"]["id"]
    rep = client.get(f"/api/validation-runs/{run_id}/report", headers=operator).json()
    ids = {f["check_id"] for f in rep["failed_checks"]}
    assert "configuration.required:api" in ids and "application.e2e" in ids
    assert rep["readiness"]["recommendations"]
    assert rep["simulated"] is True and rep["evidence"]["record_hash"]
    pdf = client.get(f"/api/validation-runs/{run_id}/report?format=pdf", headers=operator)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content[:5] == b"%PDF-"


# AC-13 ---------------------------------------------------------------------

def test_ac13_change_triggers_targeted_validation(client, operator, app_detail):
    full = client.post("/api/applications/1/validate", headers=operator).json()
    rid = resource_id(app_detail, "auth", "recovery")
    r = client.patch(f"/api/resources/{rid}", json={"attributes": {"credential_valid": False}}, headers=operator).json()
    run = r["validation_run"]
    assert run["kind"] == "targeted"
    assert 0 < run["checks_executed"] < full["checks_total"]
    plan = run["readiness"]["targeted_plan"]
    assert set(plan["categories"]) == {"security", "application"}
    assert check(run, "security.secret:auth")["result"] == "fail"
    assert check(run, "security.secret:auth")["executed"] is True
    assert check(run, "backup.integrity:database")["executed"] is False  # carried over, not re-run
    assert r["changes"][0]["change_type"] == "credential_valid" and r["changes"][0]["validation_run_id"] == run["id"]


def test_ac13_out_of_band_change_detected_by_scan(client, operator, app_detail):
    client.post("/api/applications/1/validate", headers=operator)
    rid = resource_id(app_detail, "database", "primary")
    client.patch(f"/api/simulator/resource/{rid}", json={"attributes": {"schema_version": "v2"}}, headers=operator)
    s = client.post("/api/applications/1/changes/scan", headers=operator).json()
    assert [c["change_type"] for c in s["changes"]] == ["schema_version"]
    assert s["changes"][0]["source"] == "scan"
    assert check(s["validation_run"], "data.schema:database")["result"] == "fail"
    again = client.post("/api/applications/1/changes/scan", headers=operator).json()
    assert again["changes"] == []


# AC-14 ---------------------------------------------------------------------

def test_ac14_local_only_no_cloud_credentials(client, viewer):
    a = client.get("/api/applications/1", headers=viewer).json()
    assert all(e["simulation_mode"] for e in a["environments"].values())
    blob = str(a)
    assert "AKIA" not in blob  # no AWS access keys anywhere
    for c in a["components"]:
        for res in c["resources"].values():
            for k, v in (res["attributes"].get("config") or {}).items():
                assert str(v).startswith("ref://"), (k, v)


def test_ac14_inline_secret_rejected(client, operator, app_detail):
    rid = resource_id(app_detail, "api", "recovery")
    r = client.patch(f"/api/resources/{rid}", json={"attributes": {"config": {"DB_PASSWORD": "hunter2"}}}, headers=operator)
    assert r.status_code == 422


# AC-15 ---------------------------------------------------------------------

def test_ac15_simulated_and_actual_distinguished(client, admin, operator):
    sim = client.post("/api/applications/1/simulations", json={"scenario": "aws_region_outage"}, headers=operator).json()
    assert sim["simulated"] is True and sim["predicted_outcome"]["label"].startswith("SIMULATED")
    ex = client.post("/api/applications/1/failover", json={"confirm": True, "reason": "drill"}, headers=admin).json()
    assert ex["simulated"] is True and ex["timing_source"] == "simulated_clock"
    rep = client.get(f"/api/executions/{ex['id']}/report", headers=admin).json()
    assert rep["notice"].startswith("SIMULATION MODE")


# Safety: destructive actions need explicit authorization (PRD safety rules)

def test_destructive_actions_need_role_and_confirmation(client, operator, admin):
    assert client.post("/api/applications/1/failover", json={"confirm": True}, headers=operator).status_code == 403
    assert client.post("/api/applications/1/failover", json={"confirm": False}, headers=admin).status_code == 400
    assert client.delete("/api/applications/1", headers=admin).status_code == 400
    assert client.get("/api/applications").status_code == 401
