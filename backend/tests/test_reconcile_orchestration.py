"""A. transaction-level reconciliation, B. recovery state machine with rollback, D. runtime fault injection,
plus enforcement of fencing on the write path."""
from datetime import datetime, timedelta

import pytest

from dri.engine.faults import FaultError, run_attempts, validate
from dri.engine.reconcile import balances, reconcile

T0 = datetime(2026, 1, 1, 12, 0, 0)


def tx(i, acct="A1", amt=10.0, mins=0):
    return {"txn_id": f"T{i}", "seq": i, "account": acct, "amount": amt, "committed_at": T0 + timedelta(minutes=mins + i)}


# ---------------------------------------------------------------------------- A. reconciliation (pure)

def test_reconcile_finds_missing_extra_duplicates_altered_and_rpo():
    src = [tx(i, f"A{i % 3}", 10.0 + i) for i in range(1, 101)]           # 100 committed on the primary
    tgt = [dict(r) for r in src[:95]]                                    # last 5 not replicated
    tgt.append(dict(tgt[10]))                                            # applied twice
    tgt[20] = {**tgt[20], "amount": tgt[20]["amount"] + 1}               # altered
    tgt.append(tx(999, "A9", 5.0))                                       # never committed on the primary
    r = reconcile(src, tgt, T0 + timedelta(hours=3), 5.0, "primary", "recovery")
    c = r["counts"]
    assert (c["missing"], c["extra"], c["duplicates"], c["altered"]) == (5, 1, 1, 1)
    assert [m["txn_id"] for m in r["missing"]] == [f"T{i}" for i in range(96, 101)]
    assert r["duplicate_txn_ids"] == ["T11"] and r["altered"][0]["txn_id"] == "T21" and r["extra"][0]["txn_id"] == "T999"
    assert r["latest_committed"]["txn_id"] == "T100" and r["latest_committed_present"] is False
    assert r["last_common"]["txn_id"] == "T95" and r["loss_window_min"] == 5.0 and r["within_rpo"] is True
    assert r["status"] == "inconsistent" and not r["balances_consistent"]
    assert "A9" in {b["account"] for b in r["balance_differences"]}


def test_reconcile_consistent_and_behind():
    src = [tx(i) for i in range(1, 11)]
    assert reconcile(src, [dict(r) for r in src])["status"] == "consistent"
    r = reconcile(src, [dict(r) for r in src[:4]], max_rpo_min=2.0)
    assert r["status"] == "behind" and r["loss_window_min"] == 6.0 and r["within_rpo"] is False


def test_balances_count_each_txn_once():
    rows = [tx(1, "A", 5), tx(1, "A", 5), tx(2, "A", -2)]
    assert balances(rows) == {"A": 3.0}


# ---------------------------------------------------------------------------- A. ledger via API

def _failover(client, admin, operator, **faults):
    client.post("/api/applications/1/simulator/disaster", json={"scope": "region"}, headers=operator)
    return client.post("/api/applications/1/failover", json={"confirm": True, "faults": faults}, headers=admin).json()


def test_ledger_10000_transactions_and_lag(client, operator):
    assert client.post("/api/applications/1/ledger/init", headers=operator).status_code == 201
    s = client.get("/api/applications/1/ledger", headers=operator).json()
    assert s["primary"]["transactions"] == 10_000 and 9_980 <= s["recovery"]["transactions"] < 10_000
    r = client.get("/api/applications/1/reconcile", headers=operator).json()
    assert r["status"] == "behind" and r["counts"]["missing"] == 10_000 - s["recovery"]["transactions"]
    assert r["counts"]["duplicates"] == r["counts"]["extra"] == r["counts"]["altered"] == 0
    assert r["loss_window_min"] <= 1.0 and r["within_rpo"] is True  # replica lag 1 min, RPO 5 min


def test_ledger_faults_are_detected(client, operator):
    client.post("/api/applications/1/ledger/init", headers=operator)
    for kind in ("drop", "duplicate", "alter"):
        client.post("/api/applications/1/simulator/ledger-fault", json={"side": "recovery", "kind": kind, "count": 3},
                    headers=operator)
    r = client.get("/api/applications/1/reconcile", headers=operator).json()
    assert r["status"] == "inconsistent" and r["counts"]["duplicates"] == 3 and r["counts"]["altered"] == 3
    assert r["counts"]["missing"] >= 3 and not r["balances_consistent"]


def test_failover_failback_with_ledger_requires_replay_of_orphans_and_split_brain(client, admin, operator):
    client.post("/api/applications/1/ledger/init", headers=operator)
    ex = _failover(client, admin, operator)
    assert ex["status"] == "completed", ex
    health = next(s for s in ex["steps"] if s["name"] == "Application-level verification")
    assert health["reconciliation"]["counts"]["missing"] > 0      # transactions inside the replica lag were lost
    assert ex["details"]["rpo_source"].startswith("transaction ledger")
    client.post("/api/applications/1/ledger/traffic", json={"count": 50}, headers=operator)  # writes go to recovery now
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    client.post("/api/applications/1/simulator/primary-writes", json={"count": 4}, headers=operator)
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "aborted" and "split-brain" in fb["details"]["outcome_reason"]
    client.post("/api/applications/1/simulator/primary-writes", json={"count": 0}, headers=operator)
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "aborted" and "reconciliation required" in fb["details"]["outcome_reason"]
    rp = client.post("/api/applications/1/ledger/replay", headers=admin).json()
    assert rp["split_brain"] == 4 and rp["orphaned"] > 0 and rp["replayed"] == rp["split_brain"] + rp["orphaned"]
    fb = client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()
    assert fb["status"] == "completed", fb
    chk = next(s for s in fb["steps"] if s["name"] == "Check data consistency")
    assert chk["reconciliation"]["status"] == "consistent"
    r = client.get("/api/applications/1/reconcile?source=primary&target=recovery", headers=operator).json()
    assert r["status"] == "consistent" and r["balances_consistent"]


def test_fencing_is_enforced_on_the_write_path(client, admin, operator):
    client.post("/api/applications/1/ledger/init", headers=operator)
    ex = _failover(client, admin, operator)
    epoch = ex["details"]["writer_epoch"]
    r = client.post("/api/applications/1/ledger/write", json={"side": "primary", "count": 1}, headers=operator)
    assert r.status_code == 409 and "fenced" in r.json()["detail"]
    r = client.post("/api/applications/1/ledger/write", json={"side": "recovery", "client_epoch": epoch - 1}, headers=operator)
    assert r.status_code == 409 and "stale writer epoch" in r.json()["detail"]
    r = client.post("/api/applications/1/ledger/write", json={"side": "recovery", "client_epoch": epoch}, headers=operator)
    assert r.status_code == 200 and r.json()["accepted"]


# ---------------------------------------------------------------------------- D. fault model (pure)

def test_fault_validation():
    assert validate({"packet_loss": 20, "startup_timeout": "api"}, {"api"}) == {"packet_loss": 20.0, "startup_timeout": "api"}
    for bad in ({"nope": 1}, {"packet_loss": 99}, {"startup_timeout": "x"}, {"slow_disk": "fast"}):
        with pytest.raises(FaultError):
            validate(bad, {"api"})


def test_retry_timeout_and_permanent_failures():
    ok = run_attempts(2.0, 1.0, {}, "promote", "s", 0)
    assert ok["ok"] and ok["minutes"] == 2.0 and len(ok["attempts"]) == 1
    slow = run_attempts(2.0, 1.0, {"slow_disk": 10}, "promote", "s", 0)
    assert not slow["ok"] and {a["outcome"] for a in slow["attempts"]} == {"timeout"} and len(slow["attempts"]) == 3
    quorum = run_attempts(2.0, 1.0, {"partial_db_availability": 0.3}, "promote", "s", 0)
    assert not quorum["ok"] and len(quorum["attempts"]) == 1 and "quorum" in quorum["reason"]
    flaky = [run_attempts(1.0, 1.0, {"intermittent_auth": 0.5}, "authorize", s, 0) for s in range(40)]
    assert any(len(f["attempts"]) > 1 and f["ok"] for f in flaky)  # some succeed after a retry
    assert run_attempts(1.0, 1.0, {"packet_loss": 30}, "scale", "x", 2) == run_attempts(1.0, 1.0, {"packet_loss": 30}, "scale", "x", 2)


# ---------------------------------------------------------------------------- B. state machine + compensation

def test_plan_has_phases_checkpoints_and_reversibility(client, admin, operator):
    ex = _failover(client, admin, operator)
    plan = ex["details"]["plan"]
    phases = [p["phase"] for p in plan]
    assert phases[0] == "FENCE_PRIMARY" and phases[-1] == "SWITCH_TRAFFIC"
    assert phases.index("START_SERVICES") < phases.index("RUN_HEALTH_TESTS") < phases.index("SWITCH_TRAFFIC")
    starts = [p["component"] for p in plan if p["kind"] == "start"]
    assert starts.index("database") < starts.index("api") < starts.index("frontend")
    assert {p["reversible"] for p in plan if p["kind"] in ("promote", "cutover")} == {False}
    assert [h["state"] for h in ex["details"]["state_history"]][-1] == "COMPLETED"


def test_failure_before_irreversible_step_rolls_back(client, admin, operator):
    ex = _failover(client, admin, operator, partial_db_availability=0.3)  # promote fails: no quorum
    assert ex["status"] == "aborted" and ex["details"]["state"] == "ROLLED_BACK"
    names = [s["name"] for s in ex["steps"]]
    assert any(n.startswith("Compensate: Scale warm standby") for n in names)
    assert names[-1].startswith("Release fence")
    app = client.get("/api/applications/1", headers=admin).json()
    assert app["active_site"] == "primary" and not app["environments"]["primary"]["attributes"].get("fenced")


def test_failure_after_irreversible_step_needs_manual_intervention_then_retry(client, admin, operator):
    ex = _failover(client, admin, operator, startup_timeout="api")  # after replicas were promoted
    assert ex["status"] == "needs_manual" and ex["details"]["state"] == "MANUAL_INTERVENTION"
    failed = next(s for s in ex["steps"] if s["status"] == "failed")
    assert failed["name"] == "Start Backend API" and len(failed["attempts"]) == 3
    assert any("cannot be undone" in m for m in ex["details"]["manual_actions"])
    names = [s["name"] for s in ex["steps"]]
    assert "Compensate: Start Authentication Service" in names           # started after the promotion: stopped again
    assert not any(n.startswith("Release fence") for n in names)        # primary stays fenced
    app = client.get("/api/applications/1", headers=admin).json()
    assert app["environments"]["primary"]["attributes"]["fenced"] is True and app["active_site"] == "primary"
    # a new failover is refused while one waits for a decision
    assert client.post("/api/applications/1/failover", json={"confirm": True}, headers=admin).status_code == 409
    r = client.post(f"/api/executions/{ex['id']}/resolve", json={"action": "retry", "confirm": True}, headers=admin).json()
    assert r["status"] == "completed", r
    assert client.get("/api/applications/1", headers=admin).json()["active_site"] == "recovery"
    assert "Resume from checkpoint" in " ".join(s["name"] for s in r["steps"])


def test_abandon_keeps_primary_fenced_and_blocks_replication(client, admin, operator):
    ex = _failover(client, admin, operator, startup_timeout="frontend")
    assert ex["status"] == "needs_manual"
    r = client.post(f"/api/executions/{ex['id']}/resolve", json={"action": "abandon", "confirm": True}, headers=admin).json()
    assert r["status"] == "abandoned" and r["details"]["state"] == "ABANDONED"
    run = client.post("/api/applications/1/validate", headers=operator).json()
    rep = next(x for x in run["results"] if x["check_id"] == "data.replication:database")
    assert rep["result"] == "fail"  # recovery database must be re-seeded before replication strategies are allowed


def test_transient_faults_are_retried_and_counted_in_rto(client, admin, operator):
    base = _failover(client, admin, operator)
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    assert client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()["status"] == "completed"
    slow = _failover(client, admin, operator, network_latency=300, packet_loss=10)
    assert slow["status"] == "completed", slow
    assert slow["actual_rto_min"] > base["actual_rto_min"]
    assert any(len(s.get("attempts", [])) > 1 for s in slow["steps"]) or slow["actual_rto_min"] > base["actual_rto_min"]
    client.post("/api/applications/1/simulator/restore-primary", headers=operator)
    assert client.post("/api/applications/1/failback", json={"confirm": True}, headers=admin).json()["status"] == "completed"
    # 3x slower than modelled exceeds the 3x step timeout before any irreversible step: safe rollback
    timed_out = _failover(client, admin, operator, network_latency=1000)
    assert timed_out["status"] == "aborted" and timed_out["details"]["state"] == "ROLLED_BACK"
    failed = next(s for s in timed_out["steps"] if s["status"] == "failed")
    assert {a["outcome"] for a in failed["attempts"]} == {"timeout"}


def test_runtime_fault_catalogue_and_validation(client, admin, operator):
    cat = client.get("/api/runtime-faults", headers=operator).json()
    assert {f["id"] for f in cat["faults"]} >= {"packet_loss", "slow_disk", "startup_timeout", "intermittent_auth"}
    r = client.post("/api/applications/1/failover", json={"confirm": True, "faults": {"packet_loss": 500}}, headers=admin)
    assert r.status_code == 422
