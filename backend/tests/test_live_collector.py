"""tools/live_collector.py: the pure mapping from REAL probe results to DRIT attributes (no Docker needed), and the
full path sample observations -> attribute patches -> DRIT validation through the API."""
import copy
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("live_collector", Path(__file__).resolve().parents[2] / "tools" / "live_collector.py")
lc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lc)

NOW = datetime.now(timezone.utc)


def _iso_epoch(minutes_ago: float) -> float:
    return (NOW - timedelta(minutes=minutes_ago)).timestamp()


def _gitea_env(host: str, passwd: bool = True) -> dict:
    env = {"GITEA__database__DB_TYPE": "postgres", "GITEA__database__HOST": host, "GITEA__database__NAME": "gitea",
           "GITEA__database__USER": "gitea", "GITEA__database__PASSWD": "<set>" if passwd else "",
           "GITEA__security__INSTALL_LOCK": "true", "GITEA__security__SECRET_KEY": "<set>",
           "GITEA__server__ROOT_URL": "http://127.0.0.1:3080/"}
    return env


def _container(status="running", env=None, fp=None, ip=None, cpus=1):
    return {"exists": True, "status": status, "running": status == "running", "image_present": True, "env": env or {},
            "secret_fp": fp or {}, "nano_cpus": int(cpus * 1e9), "ip": ip, "static_ip": ip, "oom_killed": False}


FP = {"GITEA__database__PASSWD": "aaaa", "GITEA__security__SECRET_KEY": "bbbb"}


def healthy_obs() -> dict:
    """What Prober.collect() returns for the healthy deployment (values shaped like a real run)."""
    C = {
        lc.C_PG_PRIMARY: _container(ip=lc.IP[lc.C_PG_PRIMARY]),
        lc.C_PG_REPLICA: _container(ip=lc.IP[lc.C_PG_REPLICA]),
        lc.C_GITEA: _container(env=_gitea_env("172.29.37.10:5432"), fp=dict(FP), ip=lc.IP[lc.C_GITEA]),
        lc.C_GITEA_RECOVERY: _container("created", _gitea_env("172.29.37.20:5432"), dict(FP), lc.IP[lc.C_GITEA_RECOVERY]),
        lc.C_BACKUP: _container(), lc.C_RESTORE: _container(), lc.C_REPO_SYNC: _container(), lc.C_PROXY: _container(cpus=0.5),
    }
    return {
        "collected_at": lc.iso(NOW.timestamp()),
        "docker": {"reachable": True, "ncpu": 12},
        "containers": C, "network_exists": True,
        "volumes": {"drit-live-gitea-data": True, "drit-live-gitea-recovery-data": True, "drit-live-backups": True},
        "http": {"gitea_primary": {"status": 200}, "gitea_recovery": {"status": None}, "entry": {"status": 200}},
        "entry": {"admin_ok": True, "upstreams": [lc.GITEA_PRIMARY_UPSTREAM]},
        "pg": {"primary": {"reachable": True, "in_recovery": False, "current_lsn": "0/3000100",
                           "walsenders": [{"client_addr": lc.IP[lc.C_PG_REPLICA], "state": "streaming"}],
                           "gitea_version": 343, "db_size_bytes": 12_000_000, "gitea_login_ok": True, "superuser_ok": True},
               "replica": {"reachable": True, "in_recovery": True, "replay_lsn": "0/3000100", "receive_lsn": "0/3000100",
                           "replay_delay_s": 42.0, "wal_receiver_status": "streaming", "gitea_version": 343,
                           "gitea_login_ok": True, "superuser_ok": True}},
        "latency_ms": 0.123, "primary_latency_ms": 0.101, "recovery_site_reachable": True,
        "backup": {"count": 3, "newest": {"file": "gitea-20270102T120000Z.dump", "mtime": _iso_epoch(2), "size": 380000,
                                          "sha256": "ab" * 32, "recorded_sha256": "ab" * 32, "list_ok": True,
                                          "list_detail": "pg_restore --list: 1150 TOC entries",
                                          "restore": {"status": "pass", "detail": "restored; 4 users, 4 repositories",
                                                      "schema_version": "gitea-migration-343"}}},
        "repos": {"observed": True, "dst_readable": True, "marker": {"epoch": _iso_epoch(0.5), "src_count": 4, "dst_count": 4},
                  "src_count": 4, "dst_count": 4, "size_bytes": 900_000, "manifest_sha256": "cd" * 32,
                  "fsck": {"status": "pass", "detail": "git fsck: 4 repositories clean"}},
        "permissions": {p: True for p in lc.REQUIRED_PERMISSIONS},
    }


def test_healthy_observations_map_to_a_healthy_recovery_side():
    m = lc.map_observations(healthy_obs())
    r = m["resources"]
    assert r["db"]["recovery"]["replication_status"] == "healthy"
    assert r["db"]["recovery"]["replication_lag_min"] == 0.0  # 0 bytes behind: the replay age of 42 s is not lag
    assert r["db"]["primary"]["schema_version"] == r["db"]["recovery"]["schema_version"] == "gitea-migration-343"
    assert r["db"]["primary"]["row_checksum"] is None and r["db"]["recovery"]["row_checksum"] is None  # drop DRIT defaults
    eb = r["db"]["primary"]["external_backup"]
    assert eb["archive_valid"] and eb["checksum_matches"] and eb["restore_test"] == "pass" and eb["size_bytes"] == 380000
    assert r["entry"]["recovery"]["dns_configured"] is True and r["entry"]["primary"]["status"] == "healthy"
    g = r["gitea"]["recovery"]
    assert g["status"] == "healthy" and g["can_start"] and g["standby"].startswith("cold standby")
    assert g["config"]["GITEA__database__PASSWD"].startswith("secret://")  # secrets are references, never values
    assert g["config"]["GITEA__database__HOST"].startswith("ref://")
    assert g["config_version"] == r["gitea"]["primary"]["config_version"]  # HOST differs per site and is excluded
    assert r["repos"]["primary"]["external_backup"]["restore_test"] == "pass"
    env = m["environments"]["recovery"]
    assert env["available_vcpu"] == 12 and env["latency_ms"] == 0.1 and env["credential_expires_at"] is None
    assert env["granted_permissions"] == lc.REQUIRED_PERMISSIONS
    assert m["components"]["db"] == {"data_size_gb": 0.012, "recovery_vcpu": 1}


def test_blocked_replication_is_broken_and_lag_comes_from_the_replica():
    o = healthy_obs()
    o["pg"]["primary"].update(current_lsn="0/3F00000", walsenders=[])
    o["pg"]["replica"].update(replay_lsn="0/3000100", wal_receiver_status=None, replay_delay_s=45.0)
    rec = lc.map_observations(o)["resources"]["db"]["recovery"]
    assert rec["replication_status"] == "broken"
    assert rec["replication_lag_min"] == 0.75
    assert "wal sender" in rec["replication_detail"]


def test_primary_down_uses_the_last_seen_position_or_reports_unknown():
    first = lc.map_observations(healthy_obs())
    o = healthy_obs()
    o["pg"]["primary"] = {"reachable": False}
    o["containers"][lc.C_PG_PRIMARY]["status"] = "exited"
    o["http"]["gitea_primary"] = {"status": 500}
    m = lc.map_observations(o, first["prev"])
    rec, prim = m["resources"]["db"]["recovery"], m["resources"]["db"]["primary"]
    assert rec["replication_status"] == "healthy" and rec["replication_lag_min"] == 0.0
    assert prim["status"] == "down" and "schema_version" not in prim and "credential_valid" not in prim  # kept, not invented
    assert m["resources"]["gitea"]["primary"]["status"] == "down"
    assert lc.map_observations(o)["resources"]["db"]["recovery"]["replication_status"] == "unknown"
    behind = copy.deepcopy(o)
    behind["pg"]["replica"]["replay_lsn"] = "0/2000000"
    assert lc.map_observations(behind, first["prev"])["resources"]["db"]["recovery"]["replication_status"] == "behind_lost_primary"


def test_missing_recovery_secret_and_different_secret_are_visible():
    o = healthy_obs()
    o["containers"][lc.C_GITEA_RECOVERY]["env"] = _gitea_env("172.29.37.20:5432", passwd=False)
    o["containers"][lc.C_GITEA_RECOVERY]["secret_fp"] = {"GITEA__security__SECRET_KEY": "bbbb"}
    g = lc.map_observations(o)["resources"]["gitea"]
    assert "GITEA__database__PASSWD" not in g["recovery"]["config"]
    assert g["recovery"]["config_version"] != g["primary"]["config_version"]
    o2 = healthy_obs()
    o2["containers"][lc.C_GITEA_RECOVERY]["secret_fp"] = {**FP, "GITEA__security__SECRET_KEY": "other"}
    g2 = lc.map_observations(o2)["resources"]["gitea"]
    assert set(g2["recovery"]["config"]) == set(lc.GITEA_REQUIRED_CONFIG)
    assert g2["recovery"]["config_version"] != g2["primary"]["config_version"]


def test_entry_point_on_a_dead_target_and_missing_recovery_container():
    o = healthy_obs()
    o["entry"]["upstreams"] = ["172.29.37.99:3000"]
    o["http"]["entry"] = {"status": 502}
    e = lc.map_observations(o)["resources"]["entry"]
    assert e["primary"]["status"] == "down" and e["primary"]["reachable"] is True
    assert "unknown target" in e["primary"]["entry_target"] and e["recovery"]["dns_configured"] is True
    o["containers"][lc.C_GITEA_RECOVERY] = {"exists": False}
    m = lc.map_observations(o)
    assert m["resources"]["entry"]["recovery"]["dns_configured"] is False
    assert m["resources"]["gitea"]["recovery"]["can_start"] is False


def test_backup_reports():
    o = healthy_obs()
    o["backup"]["newest"]["restore"] = {"status": "fail", "detail": "restore test failed (exit 12): QUERY_FAILED relation"}
    assert lc.map_observations(o)["resources"]["db"]["primary"]["external_backup"]["restore_test"] == "fail"
    o["backup"]["newest"]["recorded_sha256"] = "00" * 32
    assert lc.map_observations(o)["resources"]["db"]["primary"]["external_backup"]["checksum_matches"] is False
    o = healthy_obs()
    o["backup"]["newest"]["restore"]["schema_version"] = "gitea-migration-300"  # restores, but an older schema
    assert lc.map_observations(o)["resources"]["db"]["primary"]["external_backup"]["restore_test"] == "fail"
    o["backup"] = {"count": 0, "newest": None}
    assert lc.map_observations(o)["resources"]["db"]["primary"]["external_backup"]["file"] is None
    o["backup"] = {"error": "restore-check is not running"}
    assert "external_backup" not in lc.map_observations(o)["resources"]["db"]["primary"]


def test_attribute_patch_only_sends_changes():
    cur = {"status": "healthy", "row_checksum": "x", "lag": 1}
    assert lc.attribute_patch(cur, {"status": "healthy", "row_checksum": None, "lag": 2, "gone": None}) == {
        "row_checksum": None, "lag": 2}


# ----------------------------------------------------------------------------- through the DRIT API


class _ApiDrit:
    """live_collector.Drit backed by the FastAPI test client."""

    def __init__(self, client, headers):
        self.client, self.headers = client, headers

    def call(self, method, path, body=None):
        r = self.client.request(method, "/api" + path, json=body, headers=self.headers)
        assert r.status_code < 300, r.text
        return r.json()


def _register_and_push(client, operator, obs, prev=None):
    drit = _ApiDrit(client, operator)
    app = drit.call("POST", "/applications", lc.registration_payload())
    mapped = lc.map_observations(obs, prev)
    calls = lc.push(drit, app["id"], mapped)
    return drit, app["id"], calls, lc.run_summary(drit.call("POST", f"/applications/{app['id']}/validate"))


def test_healthy_sample_is_approvable_with_warm_standby(client, operator):
    drit, app_id, calls, s = _register_and_push(client, operator, healthy_obs())
    assert calls and s["failing"] == [] and s["warnings"] == []
    assert s["final_decision"] == "RECOVERY_APPROVABLE" and s["selected_strategy"] == "warm_standby"
    bk = next(x for x in s["strategies"] if x["type"] == "backup_restore")
    assert not bk["feasible"] and any("RTO" in r for r in bk["rejection_reasons"])  # 15.x min > 14 min policy
    again = lc.push(drit, app_id, lc.map_observations(healthy_obs()))
    assert again == []  # nothing changed, nothing sent
    detail = drit.call("GET", f"/applications/{app_id}")
    db = next(c for c in detail["components"] if c["key"] == "db")
    assert "row_checksum" not in db["resources"]["primary"]["attributes"]


@pytest.mark.parametrize("case,expect_fail,decision", [
    ("replication_blocked", "data.replication:db", "NO_FEASIBLE_STRATEGY"),
    ("wrong_database_dump", "backup.restore_test:db", "RECOVERY_APPROVABLE"),
    ("recovery_secret_missing", "configuration.required:gitea", "RECOVERY_BLOCKED"),
])
def test_real_faults_reach_the_right_checks(client, operator, case, expect_fail, decision):
    o = healthy_obs()
    if case == "replication_blocked":
        o["pg"]["primary"].update(current_lsn="0/3F00000", walsenders=[])
        o["pg"]["replica"].update(wal_receiver_status=None, replay_delay_s=45.0)
    elif case == "wrong_database_dump":
        o["backup"]["newest"]["restore"] = {"status": "fail", "detail": "QUERY_FAILED relation version does not exist"}
    else:
        o["containers"][lc.C_GITEA_RECOVERY]["env"] = _gitea_env("172.29.37.20:5432", passwd=False)
    _, _, _, s = _register_and_push(client, operator, o)
    assert expect_fail in {f["check_id"] for f in s["failing"]}
    assert s["final_decision"] == decision


def test_stale_backup_warns(client, operator):
    o = healthy_obs()
    o["backup"]["newest"]["mtime"] = _iso_epoch(11)
    _, _, _, s = _register_and_push(client, operator, o)
    assert "backup.freshness:db" in {w["check_id"] for w in s["warnings"]}
    assert s["final_decision"] == "RECOVERY_APPROVABLE" and s["selected_strategy"] == "warm_standby"
