"""external_backup: a backup taken and verified outside DRIT (experiments/live) feeds the same three backup checks and
the backup-restore RPO. Components without the attribute keep using DRIT's own backups."""
import math
from datetime import timedelta

from dri.engine.checks import external_backup_state, has_usable_recovery_point, run_checks, BackupVerifier
from dri.engine.optimizer import predict_rpo
from dri.engine.state import AppState, Comp, Env, Strategy

from .conftest import check, resource_id


def _state(ext, now):
    db = Comp(id=1, key="db", name="DB", type="database", data_size_gb=0.01, primary={"external_backup": ext} if ext else {},
              recovery={})
    return AppState(app_id=1, name="t", active_site="primary", now=now, policy={"max_rto_min": 60, "max_rpo_min": 10,
                    "budget": 1e6, "max_risk": 60}, pricing={}, primary_env=Env(1, "primary", "aws", "a"),
                    recovery_env=Env(2, "recovery", "aws", "b", {"available_vcpu": 8}), components={1: db}, dependencies=[],
                    backups=[], strategies=[Strategy(1, "backup_restore", "b", {"uses_replication": False})])


def _ext(now, minutes_ago=2, **kw):
    return {"file": "gitea-x.dump", "created_at": (now - timedelta(minutes=minutes_ago)).isoformat() + "Z", "size_bytes": 1000,
            "sha256": "ab" * 32, "checksum_matches": True, "archive_valid": True, "restore_test": "pass",
            "restore_detail": "ok", **kw}


def _by_id(results):
    return {r.check_id: r for r in results if r.category == "backup"}


def test_external_backup_checks_and_rpo():
    from dri.db import utcnow
    now = utcnow()
    st = _state(_ext(now), now)
    r = _by_id(run_checks(st))
    assert [r[k].status for k in ("backup.integrity:db", "backup.restore_test:db", "backup.freshness:db")] == ["pass"] * 3
    assert r["backup.integrity:db"].evidence["source"] == "external"
    assert math.isclose(predict_rpo(st, st.strategies[0]), 2.0, abs_tol=0.05)
    assert has_usable_recovery_point(st, st.components[1], BackupVerifier())

    st = _state(_ext(now, restore_test="fail", restore_detail="no Gitea tables"), now)
    r = _by_id(run_checks(st))
    assert r["backup.integrity:db"].status == "pass" and r["backup.restore_test:db"].is_blocker
    assert r["backup.restore_test:db"].scope == ["backup_restore"]
    assert math.isinf(predict_rpo(st, st.strategies[0]))

    st = _state(_ext(now, size_bytes=0, archive_valid=False, archive_detail="pg_restore --list failed"), now)
    r = _by_id(run_checks(st))
    assert r["backup.integrity:db"].status == "fail" and "empty" in r["backup.integrity:db"].message
    assert "backup.restore_test:db" not in r  # like DRIT's own backups: no restore test of an untrusted file

    st = _state(_ext(now, minutes_ago=25), now)
    r = _by_id(run_checks(st))
    assert r["backup.freshness:db"].status == "warn" and math.isclose(predict_rpo(st, st.strategies[0]), 25.0, abs_tol=0.05)

    st = _state(_ext(now, restore_test="not_run"), now)
    assert _by_id(run_checks(st))["backup.restore_test:db"].status == "warn"

    st = _state({"file": None, "created_at": None}, now)
    assert _by_id(run_checks(st))["backup.integrity:db"].status == "fail"
    assert not external_backup_state({"file": "x", "created_at": "not a date"})["exists"]


def test_without_the_attribute_drit_backups_are_used(client, operator, app_detail):
    run = client.post("/api/applications/1/validate", headers=operator).json()
    assert check(run, "backup.integrity:database")["evidence"].get("source") is None
    assert check(run, "backup.integrity:database")["evidence"]["backup_id"]


def test_external_backup_through_the_api(client, operator, app_detail):
    from dri.db import utcnow
    rid = resource_id(app_detail, "database", "primary")
    ext = _ext(utcnow(), restore_test="fail", restore_detail="restore into a throwaway database found no tables")
    r = client.patch(f"/api/resources/{rid}", json={"attributes": {"external_backup": ext}}, headers=operator)
    assert r.status_code == 200, r.text
    run = client.post("/api/applications/1/validate", headers=operator).json()
    c = check(run, "backup.restore_test:database")
    assert c["result"] == "fail" and "found no tables" in c["message"]
    assert run["final_decision"] == "RECOVERY_APPROVABLE" and run["selected_strategy"] != "backup_restore"
