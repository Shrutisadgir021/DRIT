"""Configuration management, users/accounts, overview, jobs and research endpoints used by the dashboard."""
from .conftest import _login


def _app(client, h):
    return client.get("/api/applications/1", headers=h).json()


def _strategy(app, t):
    return next(s for s in app["strategies"] if s["type"] == t)


def test_policy_update_revalidates(client, operator):
    r = client.put("/api/applications/1/policy", json={"max_rto_min": 15, "max_rpo_min": 5, "budget": 50}, headers=operator).json()
    run = client.get(f"/api/validation-runs/{r['validation_run_id']}", headers=operator).json()
    assert run["final_decision"] == "NO_FEASIBLE_STRATEGY" and run["trigger"].startswith("configuration change")


def test_pricing_validation(client, operator):
    bad = {"max_rto_min": 15, "max_rpo_min": 5, "budget": 500, "pricing": {"vcpu_hour": -1}}
    assert client.put("/api/applications/1/policy", json=bad, headers=operator).status_code == 422
    bad["pricing"] = {"nonsense": 1}
    assert client.put("/api/applications/1/policy", json=bad, headers=operator).status_code == 422
    ok = {"max_rto_min": 15, "max_rpo_min": 5, "budget": 500, "pricing": {"vcpu_hour": 0.05}}
    r = client.put("/api/applications/1/policy", json=ok, headers=operator).json()
    run = client.get(f"/api/validation-runs/{r['validation_run_id']}", headers=operator).json()
    full = next(s for s in run["optimization"]["strategies"] if s["type"] == "full_standby")
    assert full["cost"]["total"] < 500 and full["feasible"]  # cheaper compute makes full standby affordable
    feasible = [s for s in run["optimization"]["strategies"] if s["feasible"]]
    cheapest = min(feasible, key=lambda s: s["cost"]["total"])
    assert run["optimization"]["selected_strategy"] == cheapest["type"]  # still the cheapest feasible one


def test_strategy_update_changes_decision(client, operator):
    warm = _strategy(_app(client, operator), "warm_standby")
    r = client.patch(f"/api/applications/1/strategies/{warm['id']}", json={"params": {"scale_min": 30}}, headers=operator)
    assert r.status_code == 200, r.text
    run = client.get(f"/api/validation-runs/{r.json()['validation_run_id']}", headers=operator).json()
    w = next(s for s in run["optimization"]["strategies"] if s["type"] == "warm_standby")
    assert w["predicted_rto_min"] == 34 and not w["feasible"]
    bad = client.patch(f"/api/applications/1/strategies/{warm['id']}", json={"params": {"uses_replication": False}}, headers=operator)
    assert bad.status_code == 422
    bad = client.patch(f"/api/applications/1/strategies/{warm['id']}", json={"params": {"standby_fraction": 2}}, headers=operator)
    assert bad.status_code == 422


def test_component_add_update_remove(client, operator):
    r = client.post("/api/applications/1/components", headers=operator, json={
        "key": "cache", "name": "Redis cache", "type": "storage", "recovery_vcpu": 1, "data_size_gb": 2})
    assert r.status_code == 201
    cache = next(c for c in r.json()["components"] if c["key"] == "cache")
    client.post("/api/applications/1/dependencies", json={"source": "api", "target": "cache", "criticality": "optional"}, headers=operator)
    api = next(c for c in _app(client, operator)["components"] if c["key"] == "api")
    # add a required key only on primary: classic prod-vs-DR config drift
    r = client.patch(f"/api/components/{api['id']}", headers=operator,
                     json={"required_config": api["required_config"] + ["FEATURE_FLAGS"], "add_config_to_recovery": False})
    run = client.get(f"/api/validation-runs/{r.json()['validation_run_id']}", headers=operator).json()
    cfg = next(x for x in run["results"] if x["check_id"] == "configuration.required:api")
    assert cfg["result"] == "fail" and "FEATURE_FLAGS" in cfg["message"]
    assert run["final_decision"] == "RECOVERY_BLOCKED"  # e2e transaction fails on missing config
    assert client.delete(f"/api/applications/1/components/{cache['id']}", headers=operator).status_code == 400
    r = client.delete(f"/api/applications/1/components/{cache['id']}?confirm=true", headers=operator)
    assert r.status_code == 200
    a = _app(client, operator)
    assert "cache" not in {c["key"] for c in a["components"]}
    assert all("cache" not in (d["source"], d["target"]) for d in a["dependencies"])


def test_dependency_removal_revalidates_graph(client, operator):
    a = _app(client, operator)
    dep = next(d for d in a["dependencies"] if d["source"] == "api" and d["target"] == "auth")
    r = client.delete(f"/api/applications/1/dependencies/{dep['id']}", headers=operator).json()
    g = client.get("/api/applications/1/graph", headers=operator).json()
    assert dep["id"] not in {e["id"] for e in g["edges"]}
    assert "auth" in g["entry_points"]  # nothing depends on it any more
    run = client.get(f"/api/validation-runs/{r['validation_run_id']}", headers=operator).json()
    assert "network.dependency:api->auth" not in {x["check_id"] for x in run["results"]}


def test_users_and_password(client, admin):
    r = client.post("/api/users", json={"username": "alice", "password": "short", "role": "operator"}, headers=admin)
    assert r.status_code == 422
    r = client.post("/api/users", json={"username": "alice", "password": "alicepass1", "role": "operator"}, headers=admin)
    assert r.status_code == 201
    uid = r.json()["id"]
    assert client.post("/api/users", json={"username": "alice", "password": "alicepass1"}, headers=admin).status_code == 409
    alice = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"username": "alice", "password": "alicepass1"}).json()["token"]}
    assert client.post("/api/applications/1/validate", headers=alice).status_code == 200
    assert client.get("/api/users", headers=alice).status_code == 403
    # own password change: wrong current rejected, then success; old password stops working
    assert client.post("/api/auth/password", json={"current_password": "x", "new_password": "newalice99"}, headers=alice).status_code == 400
    assert client.post("/api/auth/password", json={"current_password": "alicepass1", "new_password": "newalice99"}, headers=alice).status_code == 200
    assert client.post("/api/auth/login", json={"username": "alice", "password": "alicepass1"}).status_code == 401
    assert client.get("/api/auth/me", headers=alice).status_code == 200  # current session kept
    # admin demotes then resets password -> alice's sessions revoked
    client.patch(f"/api/users/{uid}", json={"role": "viewer", "password": "resetpass1"}, headers=admin)
    assert client.get("/api/auth/me", headers=alice).status_code == 401
    assert client.delete(f"/api/users/{uid}", headers=admin).status_code == 200


def test_last_admin_protected(client, admin):
    me = next(u for u in client.get("/api/users", headers=admin).json() if u["username"] == "admin")
    assert client.patch(f"/api/users/{me['id']}", json={"role": "viewer"}, headers=admin).status_code == 409
    assert client.delete(f"/api/users/{me['id']}", headers=admin).status_code == 409


def test_overview(client, viewer, operator):
    client.post("/api/applications/1/validate", headers=operator)
    o = client.get("/api/overview", headers=viewer).json()
    a = o["applications"][0]
    assert a["final_decision"] == "RECOVERY_APPROVABLE" and a["selected_strategy"] == "warm_standby"
    assert a["readiness"]["score"] > 90 and a["blockers"] == []
    assert o["activity"][0]["application"] == "Banking API"


def test_run_jobs_inline(client, admin, operator):
    assert client.post("/api/jobs/run/drift-scan", headers=operator).status_code == 403
    r = client.post("/api/jobs/run/full-validation", headers=admin).json()
    assert r["mode"] == "inline" and r["result"][0]["final_decision"] == "RECOVERY_APPROVABLE"
    r = client.post("/api/jobs/run/drift-scan", headers=admin).json()
    assert r["result"][0]["changes"] == 0
    assert client.post("/api/jobs/run/nope", headers=admin).status_code == 404


def test_research(client, operator):
    before = client.get("/api/applications/1", headers=operator).json()
    r = client.post("/api/applications/1/research", headers=operator).json()
    s = r["summary"]
    assert r["simulated"] is True
    assert s["h1_scenarios"] == 12 and s["h1_missed_by_infra_only"] >= 5
    assert s["h3_changes"] >= 8 and s["h3_same_blockers"] == s["h3_changes"]
    assert s["h3_targeted_checks"] < s["h3_full_checks"]
    after = client.get("/api/applications/1", headers=operator).json()
    assert before["components"] == after["components"] and before["environments"] == after["environments"]


def test_system_links(client, viewer):
    s = client.get("/api/system", headers=viewer).json()
    assert s["links"]["api_docs"] == "/docs" and "grafana" in s["links"]
