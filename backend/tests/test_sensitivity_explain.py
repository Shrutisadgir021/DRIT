"""C. sensitivity analysis and E. decision explainability."""


def test_decision_record_answers_the_five_questions(client, operator):
    run = client.post("/api/applications/1/validate", headers=operator).json()
    rec = run["optimization"]["decision_record"]
    assert rec["considered"]["policy"]["max_rto_min"] == 15 and rec["considered"]["checks"]["total"] == len(run["results"])
    sel = rec["selected"]
    assert sel["type"] == "warm_standby"
    assert "12 min" in sel["summary"] and "285.7" in sel["summary"]
    assert "Backup restoration violates RTO" in sel["summary"] and "Full standby violates Budget" in sel["summary"]
    assert sel["slack"]["RTO"] == 3.0 and sel["binding"] in sel["slack"]
    by = {s["type"]: s for s in rec["strategies"]}
    assert by["warm_standby"]["status"] == "selected" and not by["warm_standby"]["violated"]
    full = by["full_standby"]
    assert full["status"] == "rejected" and any(v.startswith("Budget") for v in full["violated"])
    assert any(c["constraint"] == "Budget" and "1014.7" in c["change"] for c in full["to_select_this"])
    br = by["backup_restore"]
    assert {c["constraint"] for c in br["to_select_this"]} >= {"RTO", "RPO"}


def test_decision_record_when_nothing_is_feasible(client, operator):
    client.put("/api/applications/1/policy", json={"max_rto_min": 3, "max_rpo_min": 5, "budget": 500}, headers=operator)
    run = client.post("/api/applications/1/validate", headers=operator).json()
    rec = run["optimization"]["decision_record"]
    assert rec["selected"]["type"] is None and all(s["to_select_this"] for s in rec["strategies"])


def test_what_if_user_scenario_rto8_rpo2_budget800(client, operator):
    r = client.post("/api/applications/1/optimize/sensitivity", json={"max_rto_min": 8, "max_rpo_min": 2, "budget": 800,
                                                                      "grid": False}, headers=operator).json()
    assert r["current"]["selected"] == "warm_standby"
    w = r["what_if"]
    assert w["selected"] is None and w["still_suitable"] is False   # no fixed strategy reaches RTO 8 within 800
    assert w["parametric"] is not None and w["parametric_cost"] <= 800  # a larger warm standby does
    assert any("decision changes" in c for c in w["changes"])
    assert w["decision_record"]["selected"]["type"] is None


def test_one_at_a_time_breakpoints_and_grid(client, operator):
    r = client.post("/api/applications/1/optimize/sensitivity", json={}, headers=operator).json()
    rto = r["one_at_a_time"]["max_rto_min"]
    assert len(rto["rows"]) == 9 and rto["breakpoints"]
    costs = [x["parametric_cost"] for x in rto["rows"] if x["parametric_cost"] is not None]
    assert costs == sorted(costs, reverse=True)  # looser RTO never costs more
    b = r["one_at_a_time"]["budget"]["rows"]
    assert b[0]["selected"] is None and b[-1]["selected"] is not None
    g = r["grid"]
    assert g["summary"]["policies"] == 9 * 7 * 6 and g["summary"]["parametric_feasible"] >= g["summary"]["fixed_feasible"]
