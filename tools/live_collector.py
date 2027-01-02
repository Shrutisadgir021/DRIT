#!/usr/bin/env python3
"""Live collector: read the REAL state of the drit-live Gitea deployment (experiments/live) and push it into DRIT.

What it reads (nothing is simulated):
  * Docker Engine API over the mounted socket: container state/health, image presence, environment keys, CPU limits,
    the drit-live-net network, engine NCPU; `docker exec` into drit-live-restore-check (backup listing, pg_restore
    --list, a real restore test into a throwaway database) and drit-live-repo-sync (git repository copy, git fsck).
  * HTTP: Gitea /api/healthz on each site and through the entry point; the Caddy admin API (current upstream).
  * PostgreSQL (psycopg): pg_is_in_recovery, pg_current_wal_lsn, pg_stat_replication on the primary,
    pg_last_wal_replay_lsn / pg_last_xact_replay_timestamp / pg_stat_wal_receiver on the replica, Gitea's schema
    version (table `version`), database size, a login as the gitea role on each site.

How it maps them: see map_observations() and the table in experiments/live/README.md. The mapping is a pure function
(tested in backend/tests/test_live_collector.py without Docker).

What it writes: only through DRIT's REST API, as the operator account, and only for the application named APP_NAME:
POST /api/applications (once, if missing), PATCH /api/resources/{id}, PATCH /api/environments/{id},
PATCH /api/components/{id} (CPU limit / database size), POST /api/applications/{id}/validate.

Usage (inside the drit-live network, e.g. the `collector` service of experiments/live/compose.yaml):
  python tools/live_collector.py --once
  python tools/live_collector.py --loop 60
Stdlib only, plus psycopg (present in the DRIT API image).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
import json
import math
import os
import re
import socket
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

APP_NAME = "Live: Gitea on this PC (real state)"
APP_DESCRIPTION = ("Real open-source application running locally in Docker; state collected from the running containers "
                   "by tools/live_collector.py. Local containers, not a cloud.")
REPORTED_BY = "tools/live_collector.py"

# ----------------------------------------------------------------------------- topology (experiments/live/compose.yaml)
NETWORK = "drit-live-net"
C_PG_PRIMARY, C_PG_REPLICA = "drit-live-pg-primary", "drit-live-pg-replica"
C_GITEA, C_GITEA_RECOVERY = "drit-live-gitea", "drit-live-gitea-recovery"
C_BACKUP, C_RESTORE, C_REPO_SYNC, C_PROXY = "drit-live-backup", "drit-live-restore-check", "drit-live-repo-sync", "drit-live-proxy"
ALL_CONTAINERS = (C_PG_PRIMARY, C_PG_REPLICA, C_GITEA, C_GITEA_RECOVERY, C_BACKUP, C_RESTORE, C_REPO_SYNC, C_PROXY)
IP = {C_PG_PRIMARY: "172.29.37.10", C_GITEA: "172.29.37.11", C_BACKUP: "172.29.37.12", C_PG_REPLICA: "172.29.37.20",
      C_GITEA_RECOVERY: "172.29.37.21", C_RESTORE: "172.29.37.22", C_REPO_SYNC: "172.29.37.23", C_PROXY: "172.29.37.30"}
GITEA_PRIMARY_UPSTREAM = f"{IP[C_GITEA]}:3000"
GITEA_RECOVERY_UPSTREAM = f"{IP[C_GITEA_RECOVERY]}:3000"
PROXY_ADMIN = f"http://{IP[C_PROXY]}:2019"
PROXY_ID = "entry_proxy"

# Gitea settings the recovery Gitea needs (environment variables of the container)
GITEA_REQUIRED_CONFIG = ["GITEA__database__DB_TYPE", "GITEA__database__HOST", "GITEA__database__NAME",
                         "GITEA__database__USER", "GITEA__database__PASSWD", "GITEA__security__INSTALL_LOCK",
                         "GITEA__security__SECRET_KEY", "GITEA__server__ROOT_URL"]
SITE_SPECIFIC_CONFIG = {"GITEA__database__HOST"}  # legitimately different per site; excluded from config_version
SENSITIVE_RE = re.compile(r"(SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|PRIVATE_KEY|CREDENTIAL)", re.I)
REQUIRED_PERMISSIONS = ["docker.inspect", "docker.exec", "docker.start", "database.promote", "entry.switch"]

POLICY = {"max_rto_min": 14, "max_rpo_min": 10, "budget": 1000000, "max_risk": 60, "currency": "INR"}

# ----------------------------------------------------------------------------- helpers


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def lsn_int(s: str | None) -> int | None:
    if not s:
        return None
    hi, lo = s.split("/")
    return (int(hi, 16) << 32) + int(lo, 16)


def short_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


# ----------------------------------------------------------------------------- DRIT registration payload


def registration_payload() -> dict:
    """The application as DRIT sees it. Structure only: every attribute is overwritten by the first collection."""
    env = {"provider": "aws", "account_reference": "local-docker (not a cloud; provider field is a required placeholder)"}
    return {
        "name": APP_NAME,
        "owner": "experiments/live (local Docker)",
        "description": APP_DESCRIPTION,
        "primary": {**env, "region": "local-docker-site-primary", "attributes": {"network_up": True, "latency_ms": 0}},
        "recovery": {**env, "region": "local-docker-site-recovery",
                     "attributes": {"network_up": True, "latency_ms": 0, "available_vcpu": 0, "credential_valid": True,
                                    "required_permissions": list(REQUIRED_PERMISSIONS), "granted_permissions": []}},
        "policy": dict(POLICY),
        "components": [
            {"key": "entry", "name": "Entry point (Caddy reverse proxy, stands in for DNS)", "type": "compute",
             "recovery_vcpu": 0},
            {"key": "gitea", "name": "Gitea 1.27.3 application", "type": "compute",
             "required_config": list(GITEA_REQUIRED_CONFIG), "recovery_vcpu": 1},
            {"key": "db", "name": "PostgreSQL 16 (Gitea database)", "type": "database", "recovery_vcpu": 1,
             "data_size_gb": 0.01},
            {"key": "repos", "name": "Gitea git repositories (files on disk)", "type": "storage", "recovery_vcpu": 0,
             "data_size_gb": 0.001},
        ],
        "dependencies": [{"source": "entry", "target": "gitea", "criticality": "critical"},
                         {"source": "gitea", "target": "db", "criticality": "critical"},
                         {"source": "gitea", "target": "repos", "criticality": "critical"}],
        "strategies": [
            {"type": "warm_standby", "name": "Promote replica, start recovery Gitea, switch entry point",
             "params": {}},
            {"type": "backup_restore", "name": "Restore the newest pg_dump on the recovery site",
             "params": {"backup_interval_min": 5}},
        ],
        "create_initial_backups": False,
    }


# ----------------------------------------------------------------------------- pure mapping: observations -> DRIT


def config_refs(container: str, env: dict) -> dict:
    """Required Gitea keys that are present and non-empty, as references (values never leave the collector)."""
    out = {}
    for k in GITEA_REQUIRED_CONFIG:
        if env.get(k) not in (None, ""):
            scheme = "secret" if SENSITIVE_RE.search(k) else "ref"
            out[k] = f"{scheme}://docker/{container}/env/{k}"
    return out


def config_version(env: dict, secret_fp: dict | None = None, primary_secret_fp: dict | None = None) -> str | None:
    """Short hash of the required, not site-specific settings. Plain settings are hashed by value; for a secret only
    'missing', 'same as primary' or 'differs from primary' enters the hash (the collector never stores secret values)."""
    secret_fp = secret_fp or {}
    ref = secret_fp if primary_secret_fp is None else primary_secret_fp
    items = []
    for k in GITEA_REQUIRED_CONFIG:
        if k in SITE_SPECIFIC_CONFIG:
            continue
        if SENSITIVE_RE.search(k):
            if env.get(k) in (None, ""):
                items.append((k, "missing"))
            else:
                items.append((k, "same" if secret_fp.get(k) == ref.get(k) else "differs"))
        else:
            items.append((k, env.get(k) or ""))
    if not any(env.get(k) for k in GITEA_REQUIRED_CONFIG):
        return None
    return short_hash(json.dumps(items))


def replication_state(p: dict, r: dict, prev: dict | None, replica_ip: str, observed_at: str) -> dict:
    """Replication status and lag of the recovery replica from REAL observations.

    Returns {"status", "lag_min" (None = not measurable, keep the old value), "detail", "prev" (state to remember)}.
    """
    prev = dict(prev or {})
    if not r.get("reachable"):
        return {"status": "broken", "lag_min": None, "detail": "replica is not reachable", "prev": prev}
    if r.get("in_recovery") is False:
        return {"status": "not_replicating", "lag_min": None,
                "detail": "replica is no longer in recovery (it was promoted); nothing replicates to it", "prev": prev}
    if p.get("reachable") and p.get("in_recovery") is False and p.get("current_lsn"):
        cur, rep = lsn_int(p["current_lsn"]), lsn_int(r.get("replay_lsn"))
        behind = max(0, cur - rep) if (cur is not None and rep is not None) else None
        if behind == 0:
            lag_s = 0.0
        elif r.get("replay_delay_s") is not None:
            lag_s = max(0.0, float(r["replay_delay_s"]))
        else:
            lag_s = None
        senders = [w for w in p.get("walsenders") or [] if w.get("client_addr") == replica_ip]
        sender_streaming = any(w.get("state") == "streaming" for w in senders)
        receiver = r.get("wal_receiver_status")
        lag_min = None if lag_s is None else round(lag_s / 60.0, 2)
        prev.update({"primary_lsn": p["current_lsn"], "at": observed_at, "lag_min": lag_min})
        where = f"primary at {p['current_lsn']}, replica replayed {r.get('replay_lsn')} ({behind} bytes behind)"
        if sender_streaming and receiver == "streaming":
            return {"status": "healthy", "lag_min": lag_min, "detail": f"streaming; {where}", "prev": prev}
        sender = ", ".join(f"{w.get('state')}" for w in senders) or "none"
        return {"status": "broken", "lag_min": lag_min,
                "detail": f"not streaming: primary wal sender for {replica_ip}: {sender}; replica wal receiver: "
                          f"{receiver or 'none'}; {where}", "prev": prev}
    # the primary is unreachable (or is itself in recovery): judge the replica against the last position we saw
    last = prev.get("primary_lsn")
    if last and lsn_int(r.get("replay_lsn")) is not None and lsn_int(r["replay_lsn"]) >= lsn_int(last):
        return {"status": "healthy", "lag_min": prev.get("lag_min"),
                "detail": f"primary unreachable; replica is intact and replayed {r['replay_lsn']}, at or beyond the last "
                          f"primary position seen ({last} at {prev.get('at')}); lag shown is the lag measured then",
                "prev": prev}
    if last:
        return {"status": "behind_lost_primary", "lag_min": None,
                "detail": f"primary unreachable; replica replayed {r.get('replay_lsn')}, behind the last primary position "
                          f"seen ({last} at {prev.get('at')})", "prev": prev}
    return {"status": "unknown", "lag_min": None,
            "detail": "primary unreachable and no earlier observation of the primary's WAL position", "prev": prev}


def backup_report(b: dict, primary_schema: str | None) -> dict | None:
    """external_backup attribute (read by DRIT's backup checks, see dri/engine/checks.py external_backup)."""
    if b.get("error"):
        return None  # not observable this time: keep the last report
    newest = b.get("newest")
    base = {"reported_by": f"{REPORTED_BY}: pg_restore --list and a restore into a throwaway database on {C_RESTORE}"}
    if not newest:
        return {**base, "file": None, "created_at": None, "size_bytes": 0, "archive_valid": False,
                "archive_detail": "no gitea-*.dump file in the backup volume", "restore_test": "not_run",
                "restore_detail": "nothing to restore"}
    recorded = newest.get("recorded_sha256")
    rt = newest.get("restore") or {}
    detail = rt.get("detail") or "not run"
    status = rt.get("status") or "not_run"
    if status == "pass" and primary_schema and rt.get("schema_version") and rt["schema_version"] != primary_schema:
        status, detail = "fail", f"{detail}; restored schema {rt['schema_version']} differs from production {primary_schema}"
    return {**base, "file": newest["file"], "created_at": iso(newest["mtime"]), "size_bytes": int(newest["size"]),
            "sha256": newest.get("sha256"), "checksum_matches": bool(recorded) and recorded == newest.get("sha256"),
            "archive_valid": bool(newest.get("list_ok")),
            "archive_detail": newest.get("list_detail"), "restore_test": status, "restore_detail": detail}


def repo_copy_report(rp: dict) -> dict | None:
    """external_backup attribute for the git repository files: the copy on the recovery site, checked with git fsck."""
    if rp.get("error") or not rp.get("observed"):
        return None
    marker = rp.get("marker")
    base = {"reported_by": f"{REPORTED_BY}: repository copy made by {C_REPO_SYNC}, checked with git fsck"}
    if not marker:
        return {**base, "file": None, "created_at": None, "size_bytes": 0, "archive_valid": False,
                "archive_detail": "no completed copy on the recovery volume", "restore_test": "not_run",
                "restore_detail": "nothing to check"}
    src_now, dst = rp.get("src_count"), rp.get("dst_count")
    ok_count = dst is not None and dst > 0 and src_now is not None and dst >= src_now
    fsck = rp.get("fsck") or {}
    return {**base, "file": f"git/repositories ({dst} repositories)", "created_at": iso(marker["epoch"]),
            "size_bytes": int(rp.get("size_bytes") or 0), "sha256": rp.get("manifest_sha256"),
            "archive_valid": ok_count,
            "archive_detail": f"{dst} repositories on the recovery volume, {src_now} on the primary volume",
            "restore_test": fsck.get("status", "not_run"), "restore_detail": fsck.get("detail", "not run")}


def map_observations(obs: dict, prev: dict | None = None) -> dict:
    """REAL observations -> DRIT attribute updates. Pure function (no I/O).

    Returns {"environments": {side: attrs}, "resources": {comp_key: {side: attrs}}, "components": {comp_key: fields},
             "prev": state to remember, "notes": [...]}. An attribute value None means "remove it"; a key that is absent
    is left unchanged (used when a signal cannot be observed this time).
    """
    prev = dict(prev or {})
    cont = obs.get("containers") or {}
    http_ = obs.get("http") or {}
    pg = obs.get("pg") or {}
    notes: list[str] = []

    def c(name):
        return cont.get(name) or {"exists": False}

    def running(name):
        return c(name).get("status") == "running"

    def startable(name):
        return bool(c(name).get("exists") and c(name).get("image_present"))

    def http_status(key):
        return (http_.get(key) or {}).get("status")

    res: dict[str, dict[str, dict]] = {"entry": {}, "gitea": {}, "db": {}, "repos": {}}
    comps: dict[str, dict] = {}

    # ---- entry point (one Caddy proxy; both sides read the same container)
    entry = obs.get("entry") or {}
    ups = entry.get("upstreams") or []
    target = ups[0] if len(ups) == 1 else (", ".join(ups) if ups else None)
    role = ("primary Gitea" if target == GITEA_PRIMARY_UPSTREAM else "recovery Gitea" if target == GITEA_RECOVERY_UPSTREAM
            else "unknown target")
    e2e = http_status("entry")
    proxy_up = running(C_PROXY)
    # the proxy itself answers (admin API) -> reachable; it serves Gitea end to end (HTTP 200) -> healthy
    proxy_answers = bool(proxy_up and (entry.get("admin_ok") or e2e is not None))
    res["entry"]["primary"] = {
        "status": "healthy" if proxy_up and e2e == 200 else "down", "reachable": proxy_answers,
        "can_start": startable(C_PROXY), "entry_target": f"{target} ({role})" if target else "unknown",
        "entry_http_status": e2e}
    rec_ip = (c(C_GITEA_RECOVERY).get("static_ip") or c(C_GITEA_RECOVERY).get("ip"))
    switchable = bool(entry.get("admin_ok") and c(C_GITEA_RECOVERY).get("exists") and rec_ip == IP[C_GITEA_RECOVERY])
    res["entry"]["recovery"] = {
        "status": "healthy" if proxy_up else "down", "reachable": proxy_answers,
        "can_start": startable(C_PROXY), "dns_configured": switchable}
    if not switchable:
        notes.append("entry point cannot be switched to the recovery Gitea (admin API or recovery container missing)")

    # ---- Gitea
    gp, gr = c(C_GITEA), c(C_GITEA_RECOVERY)
    hp = http_status("gitea_primary")
    res["gitea"]["primary"] = {"status": "healthy" if running(C_GITEA) and hp == 200 else "down",
                               "reachable": hp is not None, "can_start": startable(C_GITEA),
                               "config": config_refs(C_GITEA, gp.get("env") or {}),
                               "config_version": config_version(gp.get("env") or {}, gp.get("secret_fp"))}
    if gr.get("exists"):
        hr = http_status("gitea_recovery")
        if running(C_GITEA_RECOVERY):
            st, standby = ("healthy" if hr == 200 else "down"), "running"
        elif gr.get("status") in ("created", "exited") and not gr.get("oom_killed"):
            st, standby = "healthy", f"cold standby (container {gr.get('status')}, not running)"
        else:
            st, standby = "down", f"container {gr.get('status')}"
        res["gitea"]["recovery"] = {"status": st, "standby": standby,
                                    "reachable": bool(rec_ip == IP[C_GITEA_RECOVERY] and obs.get("recovery_site_reachable")),
                                    "can_start": startable(C_GITEA_RECOVERY),
                                    "config": config_refs(C_GITEA_RECOVERY, gr.get("env") or {}),
                                    "config_version": config_version(gr.get("env") or {}, gr.get("secret_fp"),
                                                                     gp.get("secret_fp") if gp.get("exists") else None)}
        if gr.get("nano_cpus"):
            comps["gitea"] = {"recovery_vcpu": int(math.ceil(gr["nano_cpus"] / 1e9))}
    else:
        res["gitea"]["recovery"] = {"status": "down", "standby": "recovery container does not exist", "reachable": False,
                                    "can_start": False, "config": {}, "config_version": None}
        notes.append(f"{C_GITEA_RECOVERY} does not exist: run compose --profile failover create gitea-recovery")

    # ---- database
    P, R = pg.get("primary") or {}, pg.get("replica") or {}
    dbp = {"status": "healthy" if P.get("reachable") and P.get("in_recovery") is False
           else ("down" if not P.get("reachable") else "degraded"),
           "reachable": bool(P.get("reachable")), "can_start": startable(C_PG_PRIMARY), "row_checksum": None}
    if P.get("gitea_version") is not None:
        dbp["schema_version"] = f"gitea-migration-{P['gitea_version']}"
    if P.get("reachable"):
        dbp["credential_valid"] = bool(P.get("gitea_login_ok"))
    bk = backup_report(obs.get("backup") or {}, dbp.get("schema_version") or prev.get("primary_schema"))
    if bk is not None:
        dbp["external_backup"] = bk
    if dbp.get("schema_version"):
        prev["primary_schema"] = dbp["schema_version"]
    res["db"]["primary"] = dbp

    rep = replication_state(P, R, prev.get("replication"), IP[C_PG_REPLICA], obs.get("collected_at") or "")
    prev["replication"] = rep["prev"]
    dbr = {"status": "healthy" if R.get("reachable") else "down", "reachable": bool(R.get("reachable")),
           "can_start": startable(C_PG_REPLICA), "replication_status": rep["status"],
           "replication_detail": rep["detail"], "row_checksum": None}
    if rep["lag_min"] is not None:
        dbr["replication_lag_min"] = rep["lag_min"]
    if R.get("gitea_version") is not None:
        dbr["schema_version"] = f"gitea-migration-{R['gitea_version']}"
    if R.get("reachable"):
        dbr["credential_valid"] = bool(R.get("gitea_login_ok"))
    res["db"]["recovery"] = dbr
    dbc = {}
    if P.get("db_size_bytes"):
        dbc["data_size_gb"] = round(P["db_size_bytes"] / 1e9, 4)
    if c(C_PG_REPLICA).get("nano_cpus"):
        dbc["recovery_vcpu"] = int(math.ceil(c(C_PG_REPLICA)["nano_cpus"] / 1e9))
    if dbc:
        comps["db"] = dbc

    # ---- git repositories (files on disk, copied to the recovery volume by repo-sync)
    rp = obs.get("repos") or {}
    rpp = {"status": "healthy" if running(C_GITEA) else "down", "reachable": running(C_GITEA),
           "can_start": bool(obs.get("volumes", {}).get("drit-live-gitea-data"))}
    rc = repo_copy_report(rp)
    if rc is not None:
        rpp["external_backup"] = rc
    res["repos"]["primary"] = rpp
    if rp.get("observed"):
        res["repos"]["recovery"] = {"status": "healthy" if rp.get("dst_readable") else "down",
                                    "reachable": bool(rp.get("dst_readable")),
                                    "can_start": bool(obs.get("volumes", {}).get("drit-live-gitea-recovery-data"))}
    else:
        notes.append(f"{C_REPO_SYNC} not running: repository copy not observable, recovery-side repos attributes kept")
    if rp.get("size_bytes"):
        comps["repos"] = {"data_size_gb": round(rp["size_bytes"] / 1e9, 4)}

    # ---- environments
    dk = obs.get("docker") or {}
    perms = obs.get("permissions") or {}
    envs = {
        "primary": {"network_up": bool(obs.get("network_exists"))},
        "recovery": {"network_up": bool(obs.get("network_exists") and obs.get("recovery_site_reachable")),
                     "credential_valid": bool(dk.get("reachable")), "credential_expires_at": None,
                     "required_permissions": list(REQUIRED_PERMISSIONS),
                     "granted_permissions": [p for p in REQUIRED_PERMISSIONS if perms.get(p)]},
    }
    if obs.get("latency_ms") is not None:
        envs["recovery"]["latency_ms"] = round(float(obs["latency_ms"]), 1)
    if obs.get("primary_latency_ms") is not None:
        envs["primary"]["latency_ms"] = round(float(obs["primary_latency_ms"]), 1)
    if dk.get("ncpu"):
        envs["recovery"]["available_vcpu"] = int(dk["ncpu"])
    for side in ("primary", "recovery"):
        for k in res:
            res[k].setdefault(side, {})
        for k in list(res):
            res[k][side]["live_source"] = REPORTED_BY
    return {"environments": envs, "resources": res, "components": comps, "prev": prev, "notes": notes}


def attribute_patch(current: dict, desired: dict) -> dict:
    """Keys whose value must change (None = remove). Keys absent from `desired` are left alone."""
    out = {}
    for k, v in desired.items():
        if v is None:
            if k in current:
                out[k] = None
        elif current.get(k) != v:
            out[k] = v
    return out


def run_summary(run: dict) -> dict:
    """Readiness, decision and failing/warning checks of a DRIT validation run (GET/POST ... validate)."""
    rd = run.get("readiness") or {}
    results = run.get("results") or []
    strategies = [{"type": s["type"], "feasible": s["feasible"], "predicted_rto_min": s["predicted_rto_min"],
                   "predicted_rpo_min": s["predicted_rpo_min"], "rejection_reasons": s["rejection_reasons"]}
                  for s in (run.get("optimization") or {}).get("strategies", [])]
    return {"run_id": run.get("id"), "readiness_score": rd.get("score"), "readiness_status": rd.get("status"),
            "approved": rd.get("approved"), "final_decision": run.get("final_decision"),
            "selected_strategy": run.get("selected_strategy"),
            "failing": [{"check_id": r["check_id"], "mandatory": r["mandatory"], "scope": r["scope"], "message": r["message"]}
                        for r in results if r["result"] == "fail"],
            "warnings": [{"check_id": r["check_id"], "message": r["message"]} for r in results if r["result"] == "warn"],
            "checks_total": len(results), "strategies": strategies}


# ----------------------------------------------------------------------------- probes (I/O)


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._path)
        self.sock = s


class Docker:
    """Minimal Docker Engine API client over the unix socket (stdlib only)."""

    def __init__(self, sock: str = "/var/run/docker.sock"):
        self.sock = sock

    def request(self, method: str, path: str, body=None, timeout: float = 30.0) -> tuple[int, bytes]:
        conn = _UnixHTTPConnection(self.sock, timeout)
        try:
            data = json.dumps(body).encode() if body is not None else None
            conn.request(method, path, body=data, headers={"Content-Type": "application/json", "Host": "docker"})
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def get(self, path: str, timeout: float = 30.0):
        st, raw = self.request("GET", path, timeout=timeout)
        return st, (json.loads(raw) if raw and st < 300 else None)

    def exec(self, container: str, cmd: list[str], user: str | None = None, timeout: float = 300.0) -> tuple[int, str, str]:
        body = {"AttachStdout": True, "AttachStderr": True, "Cmd": cmd}
        if user:
            body["User"] = user
        st, raw = self.request("POST", f"/containers/{container}/exec", body, timeout=30)
        if st != 201:
            raise RuntimeError(f"exec create in {container} failed: HTTP {st} {raw[:200]!r}")
        eid = json.loads(raw)["Id"]
        st, raw = self.request("POST", f"/exec/{eid}/start", {"Detach": False, "Tty": False}, timeout=timeout)
        out, err, i = bytearray(), bytearray(), 0
        while i + 8 <= len(raw):
            kind, size = raw[i], int.from_bytes(raw[i + 4:i + 8], "big")
            (out if kind == 1 else err).extend(raw[i + 8:i + 8 + size])
            i += 8 + size
        _, info = self.get(f"/exec/{eid}/json")
        return int((info or {}).get("ExitCode") or 0), out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _http(url: str, timeout: float = 3.0, method: str = "GET", body=None) -> tuple[int | None, str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed local addresses)
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, TimeoutError):
        return None, ""


def tcp_ms(ip: str, port: int, timeout: float = 1.0) -> float | None:
    t = time.perf_counter()
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return (time.perf_counter() - t) * 1000
    except OSError:
        return None


class Prober:
    def __init__(self, docker: Docker, pg_password: str, gitea_db_password: str, restore_cache: dict | None = None):
        self.d = docker
        self.pg_password = pg_password
        self.gitea_db_password = gitea_db_password
        self.restore_cache = restore_cache if restore_cache is not None else {}
        self._fp_key = os.urandom(16)

    # --- docker
    def container(self, name: str) -> dict:
        st, j = self.d.get(f"/containers/{name}/json")
        if st != 200 or not j:
            return {"exists": False}
        state = j.get("State") or {}
        net = ((j.get("NetworkSettings") or {}).get("Networks") or {}).get(NETWORK) or {}
        static = net.get("IPAMConfig") or {}  # also present for created-but-never-started containers
        env, secret_fp = {}, {}
        for kv in (j.get("Config") or {}).get("Env") or []:
            k, _, v = kv.partition("=")
            if not k.startswith("GITEA__"):
                continue
            if SENSITIVE_RE.search(k):
                # never keep a secret value: presence only, plus a per-run keyed fingerprint so the mapping can tell
                # whether the recovery value equals the primary value (the key is random per Prober instance)
                env[k] = "<set>" if v else ""
                if v:
                    secret_fp[k] = hmac.new(self._fp_key, v.encode(), hashlib.sha256).hexdigest()[:16]
            else:
                env[k] = v
        image = (j.get("Config") or {}).get("Image")
        ist, _ = self.d.get(f"/images/{image}/json") if image else (404, None)
        return {"exists": True, "status": state.get("Status"), "running": bool(state.get("Running")),
                "health": (state.get("Health") or {}).get("Status"), "exit_code": state.get("ExitCode"),
                "oom_killed": bool(state.get("OOMKilled")), "started_at": state.get("StartedAt"),
                "image": image, "image_present": ist == 200, "env": env, "secret_fp": secret_fp,
                "nano_cpus": (j.get("HostConfig") or {}).get("NanoCpus") or 0,
                "ip": net.get("IPAddress") or None, "static_ip": static.get("IPv4Address") or None}

    # --- postgres
    def _pg(self, ip: str, user: str, password: str, db: str = "gitea"):
        import psycopg  # noqa: PLC0415  (only needed for real probes)
        return psycopg.connect(host=ip, port=5432, user=user, password=password, dbname=db, connect_timeout=3,
                               autocommit=True, application_name="drit-live-collector")

    def _login_ok(self, ip: str) -> bool:
        try:
            with self._pg(ip, "gitea", self.gitea_db_password) as c:
                c.execute("SELECT 1")
            return True
        except Exception:  # noqa: BLE001
            return False

    def pg_primary(self) -> dict:
        ip = IP[C_PG_PRIMARY]
        out = {"reachable": False}
        try:
            with self._pg(ip, "postgres", self.pg_password) as c:
                out["reachable"] = True
                out["in_recovery"] = c.execute("SELECT pg_is_in_recovery()").fetchone()[0]
                if not out["in_recovery"]:
                    out["current_lsn"] = c.execute("SELECT pg_current_wal_lsn()::text").fetchone()[0]
                out["walsenders"] = [{"client_addr": a, "state": s, "replay_lsn": rl,
                                      "replay_lag_s": float(lag) if lag is not None else None}
                                     for a, s, rl, lag in c.execute(
                                         "SELECT host(client_addr), state, replay_lsn::text, EXTRACT(epoch FROM replay_lag) "
                                         "FROM pg_stat_replication").fetchall()]
                out["db_size_bytes"] = c.execute("SELECT pg_database_size('gitea')").fetchone()[0]
                out["superuser_ok"] = c.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user").fetchone()[0]
                try:
                    out["gitea_version"] = c.execute("SELECT version FROM version").fetchone()[0]
                except Exception as e:  # noqa: BLE001
                    out["gitea_version_error"] = str(e)[:200]
        except Exception as e:  # noqa: BLE001
            out["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        if out["reachable"]:
            out["gitea_login_ok"] = self._login_ok(ip)
        return out

    def pg_replica(self) -> dict:
        ip = IP[C_PG_REPLICA]
        out = {"reachable": False}
        try:
            with self._pg(ip, "postgres", self.pg_password) as c:
                out["reachable"] = True
                row = c.execute("SELECT pg_is_in_recovery(), pg_last_wal_receive_lsn()::text, pg_last_wal_replay_lsn()::text, "
                                "EXTRACT(epoch FROM clock_timestamp() - pg_last_xact_replay_timestamp()), "
                                "(SELECT status FROM pg_stat_wal_receiver LIMIT 1)").fetchone()
                out.update({"in_recovery": row[0], "receive_lsn": row[1], "replay_lsn": row[2],
                            "replay_delay_s": float(row[3]) if row[3] is not None else None, "wal_receiver_status": row[4]})
                out["superuser_ok"] = c.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user").fetchone()[0]
                try:
                    out["gitea_version"] = c.execute("SELECT version FROM version").fetchone()[0]
                except Exception as e:  # noqa: BLE001
                    out["gitea_version_error"] = str(e)[:200]
        except Exception as e:  # noqa: BLE001
            out["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        if out["reachable"]:
            out["gitea_login_ok"] = self._login_ok(ip)
        return out

    def pg_pair(self) -> tuple[dict, dict]:
        """Primary then replica; if the replica is behind, re-sample (an in-flight commit is not lag)."""
        p, r = self.pg_primary(), self.pg_replica()
        for _ in range(3):
            cur, rep = lsn_int(p.get("current_lsn")), lsn_int(r.get("replay_lsn"))
            if cur is None or rep is None or rep >= cur:
                break
            time.sleep(0.3)
            r2 = self.pg_replica()
            if not r2.get("reachable"):
                break
            r = r2
        return p, r

    # --- backups (files in the drit-live-backups volume, read through the restore sandbox container)
    RESTORE_SH = r"""
set -u
F="$1"; DB="drit_rt_$(date +%s)_$$"
createdb -U postgres "$DB" || { echo "CREATEDB_FAILED"; exit 10; }
trap 'dropdb -U postgres --if-exists "$DB" >/dev/null 2>&1' EXIT
if ! pg_restore -U postgres -d "$DB" --no-owner --no-privileges --exit-on-error "$F" 2>/tmp/rt.err; then
  echo "RESTORE_FAILED $(tail -c 300 /tmp/rt.err | tr '\n' ' ')"; exit 11
fi
psql -U postgres -d "$DB" -At -F '|' -v ON_ERROR_STOP=1 -c "SELECT (SELECT version FROM version), (SELECT count(*) FROM \"user\" WHERE type = 0), (SELECT count(*) FROM repository), (SELECT count(*) FROM issue), (SELECT count(*) FROM comment), (SELECT count(*) FROM issue i LEFT JOIN repository r ON r.id = i.repo_id WHERE r.id IS NULL)" 2>/tmp/q.err || { echo "QUERY_FAILED $(tail -c 300 /tmp/q.err | tr '\n' ' ')"; exit 12; }
"""

    def backups(self, restore: bool = True) -> dict:
        c = self.container(C_RESTORE)
        if not c.get("running"):
            return {"error": f"{C_RESTORE} is not running", "job": self.container(C_BACKUP).get("status")}
        try:
            rc, out, err = self.d.exec(C_RESTORE, ["sh", "-c", "find /backups -maxdepth 1 -name 'gitea-*.dump' -printf '%T@ %s %f\\n'; "
                                                   "tail -n 3 /backups/backup.log 2>/dev/null | sed 's/^/LOG /'"], user="postgres")
        except Exception as e:  # noqa: BLE001
            return {"error": f"exec failed: {e}"}
        files, log = [], []
        for line in out.splitlines():
            if line.startswith("LOG "):
                log.append(line[4:])
                continue
            parts = line.split(" ", 2)
            if len(parts) == 3:
                files.append({"mtime": float(parts[0]), "size": int(parts[1]), "file": parts[2]})
        files.sort(key=lambda f: f["mtime"], reverse=True)
        res = {"count": len(files), "job_status": self.container(C_BACKUP).get("status"), "log_tail": log, "newest": None}
        if not files:
            return res
        n = dict(files[0])
        path = f"/backups/{n['file']}"
        _, out, _ = self.d.exec(C_RESTORE, ["sh", "-c", 'sha256sum "$1" | cut -d" " -f1; cat "$1.sha256" 2>/dev/null || true',
                                            "sh", path], user="postgres")
        lines = out.split()
        n["sha256"] = lines[0] if lines else None
        n["recorded_sha256"] = lines[1] if len(lines) > 1 else None
        rc, out, err = self.d.exec(C_RESTORE, ["sh", "-c", 'pg_restore --list "$1" > /tmp/toc.txt 2>/tmp/toc.err; rc=$?; '
                                               'echo "$rc $(grep -vc "^;" /tmp/toc.txt)"; tail -c 200 /tmp/toc.err', "sh", path],
                                   user="postgres")
        first = (out.splitlines() or ["1 0"])[0].split()
        n["list_ok"] = first[0] == "0"
        toc = int(first[1]) if len(first) > 1 and first[1].isdigit() else 0
        n["list_detail"] = (f"pg_restore --list: {toc} TOC entries" if n["list_ok"]
                            else "pg_restore --list failed: " + " ".join(out.splitlines()[1:])[:200])
        if restore and n["list_ok"]:
            key = n["sha256"]
            if key in self.restore_cache:
                n["restore"] = dict(self.restore_cache[key], cached=True)
            else:
                t0 = time.perf_counter()
                rc, out, err = self.d.exec(C_RESTORE, ["sh", "-c", self.RESTORE_SH, "sh", path], user="postgres", timeout=900)
                secs = round(time.perf_counter() - t0, 3)
                n["restore"] = self._restore_result(rc, out, secs)
                self.restore_cache[key] = n["restore"]
        elif restore:
            n["restore"] = {"status": "fail", "detail": "archive is not readable by pg_restore"}
        res["newest"] = n
        return res

    @staticmethod
    def _restore_result(rc: int, out: str, secs: float) -> dict:
        line = (out.strip().splitlines() or [""])[-1]
        if rc != 0:
            return {"status": "fail", "detail": f"restore test failed (exit {rc}): {line[:300]}", "seconds": secs}
        parts = line.split("|")
        if len(parts) != 6:
            return {"status": "fail", "detail": f"unexpected query output: {line[:200]}", "seconds": secs}
        version, users, repos, issues, comments, orphans = parts
        counts = {"users": int(users), "repositories": int(repos), "issues": int(issues), "comments": int(comments),
                  "orphan_issues": int(orphans)}
        problems = [f"no {k}" for k in ("users", "repositories") if counts[k] < 1]
        if counts["orphan_issues"]:
            problems.append(f"{counts['orphan_issues']} issues without a repository")
        detail = (f"pg_restore into a throwaway database, then SQL checks: Gitea schema version {version}, "
                  f"{counts['users']} users, {counts['repositories']} repositories, {counts['issues']} issues, "
                  f"{counts['comments']} comments, {counts['orphan_issues']} orphan issues")
        return {"status": "fail" if problems else "pass", "detail": detail + ("; " + "; ".join(problems) if problems else ""),
                "schema_version": f"gitea-migration-{version}", "counts": counts, "seconds": secs}

    # --- git repositories copy (recovery volume, read through the repo-sync container)
    REPOS_SH = r"""
cat /dst/.drit-live-repo-sync 2>/dev/null | sed 's/^/MARKER /'
echo "SRC $(find /src/git/repositories -mindepth 2 -maxdepth 2 -type d -name '*.git' 2>/dev/null | wc -l)"
echo "DST $(find /dst/git/repositories -mindepth 2 -maxdepth 2 -type d -name '*.git' 2>/dev/null | wc -l)"
[ -d /dst/git/repositories ] && echo "DSTOK 1"
echo "SIZE $(du -sk /dst/git/repositories 2>/dev/null | cut -f1)"
echo "MANIFEST $(cd /dst/git/repositories 2>/dev/null && find . -type f -exec stat -c '%n %s' {} + | sort | sha256sum | cut -d' ' -f1)"
ok=0; bad=""
for r in $(find /dst/git/repositories -mindepth 2 -maxdepth 2 -type d -name '*.git' 2>/dev/null); do
  if git -c safe.directory='*' -C "$r" fsck --no-progress >/dev/null 2>&1; then ok=$((ok+1)); else bad="$bad ${r#/dst/git/repositories/}"; fi
done
echo "FSCK $ok$bad"
"""

    def repos(self) -> dict:
        c = self.container(C_REPO_SYNC)
        if not c.get("running"):
            return {"observed": False, "sync_status": c.get("status")}
        try:
            rc, out, err = self.d.exec(C_REPO_SYNC, ["sh", "-c", self.REPOS_SH], timeout=300)
        except Exception as e:  # noqa: BLE001
            return {"observed": False, "error": str(e)}
        res = {"observed": True, "sync_status": "running", "marker": None, "dst_readable": False}
        for line in out.splitlines():
            k, _, v = line.partition(" ")
            if k == "MARKER":
                p = v.split()
                if len(p) == 3:
                    res["marker"] = {"epoch": float(p[0]), "src_count": int(p[1]), "dst_count": int(p[2])}
            elif k == "SRC":
                res["src_count"] = int(v or 0)
            elif k == "DST":
                res["dst_count"] = int(v or 0)
            elif k == "DSTOK":
                res["dst_readable"] = True
            elif k == "SIZE" and v.strip().isdigit():
                res["size_bytes"] = int(v) * 1024
            elif k == "MANIFEST":
                res["manifest_sha256"] = v.strip() or None
            elif k == "FSCK":
                p = v.split()
                okn, badl = int(p[0]) if p else 0, p[1:]
                res["fsck"] = {"status": "pass" if okn > 0 and not badl else "fail",
                               "detail": f"git fsck: {okn} repositories clean" + (f"; failed: {', '.join(badl)}" if badl else "")}
        return res

    # --- entry point
    def entry(self) -> dict:
        st, body = _http(f"{PROXY_ADMIN}/id/{PROXY_ID}/upstreams")
        out = {"admin_ok": st == 200}
        if st == 200:
            try:
                out["upstreams"] = [u.get("dial") for u in json.loads(body)]
            except ValueError:
                out["admin_ok"] = False
        return out

    def collect(self, restore: bool = True) -> dict:
        t0 = time.time()
        obs: dict = {"collected_at": iso(t0)}
        try:
            st, v = self.d.get("/version", timeout=5)
            st2, info = self.d.get("/info", timeout=10)
            obs["docker"] = {"reachable": st == 200, "server_version": (v or {}).get("Version"),
                             "ncpu": (info or {}).get("NCPU"), "mem_total_bytes": (info or {}).get("MemTotal"),
                             "operating_system": (info or {}).get("OperatingSystem")}
        except OSError as e:
            obs["docker"] = {"reachable": False, "error": str(e)}
        if not obs["docker"]["reachable"]:
            obs["containers"] = {}
        else:
            obs["containers"] = {n: self.container(n) for n in ALL_CONTAINERS}
            obs["network_exists"] = self.d.get(f"/networks/{NETWORK}")[0] == 200
            obs["volumes"] = {v: self.d.get(f"/volumes/{v}")[0] == 200
                              for v in ("drit-live-gitea-data", "drit-live-gitea-recovery-data", "drit-live-backups")}
        obs["http"] = {}
        for key, url in (("gitea_primary", f"http://{IP[C_GITEA]}:3000/api/healthz"),
                         ("gitea_recovery", f"http://{IP[C_GITEA_RECOVERY]}:3000/api/healthz"),
                         ("entry", f"http://{IP[C_PROXY]}/api/healthz")):
            if key == "gitea_recovery" and not (obs["containers"].get(C_GITEA_RECOVERY) or {}).get("running"):
                obs["http"][key] = {"status": None, "skipped": "container not running"}
                continue
            s, b = _http(url, timeout=5.0)
            obs["http"][key] = {"status": s, "body": b[:200]}
        obs["entry"] = self.entry()
        p, r = self.pg_pair()
        obs["pg"] = {"primary": p, "replica": r}
        rtt = [x for x in (tcp_ms(IP[C_PG_REPLICA], 5432) for _ in range(5)) if x is not None]
        if not rtt:
            rtt = [x for x in (tcp_ms(IP[C_RESTORE], 5432) for _ in range(5)) if x is not None]
        obs["latency_ms"] = round(statistics.median(rtt), 3) if rtt else None
        obs["recovery_site_reachable"] = bool(rtt)
        prt = [x for x in (tcp_ms(IP[C_PG_PRIMARY], 5432) for _ in range(3)) if x is not None]
        obs["primary_latency_ms"] = round(statistics.median(prt), 3) if prt else None
        obs["backup"] = self.backups(restore=restore) if obs["docker"]["reachable"] else {"error": "docker unreachable"}
        obs["repos"] = self.repos() if obs["docker"]["reachable"] else {"observed": False}
        exec_ok = obs["backup"].get("error") is None
        obs["permissions"] = {"docker.inspect": obs["docker"]["reachable"], "docker.exec": exec_ok,
                              "docker.start": obs["docker"]["reachable"],  # the socket grants all or nothing
                              "database.promote": bool(r.get("superuser_ok")), "entry.switch": obs["entry"]["admin_ok"]}
        obs["collect_seconds"] = round(time.time() - t0, 3)
        return obs


# ----------------------------------------------------------------------------- DRIT REST client


class Drit:
    def __init__(self, base_url: str, username: str, password: str):
        self.base = base_url.rstrip("/") + "/api"
        self.username, self.password = username, password
        self.token: str | None = None

    def call(self, method: str, path: str, body=None, timeout: float = 180):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (URL given by the operator)
                raw = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"DRIT {method} {path} -> HTTP {e.code}: {detail}") from None
        return json.loads(raw) if raw else None

    def login(self):
        self.token = self.call("POST", "/auth/login", {"username": self.username, "password": self.password})["token"]

    def ensure_app(self) -> tuple[int, bool]:
        for a in self.call("GET", "/applications"):
            if a["name"] == APP_NAME:
                return a["id"], False
        created = self.call("POST", "/applications", registration_payload())
        return created["id"], True


def push(drit: Drit, app_id: int, desired: dict, note: str = "live_collector") -> list[dict]:
    """Send only the attributes that changed. Returns the list of PATCH calls made."""
    detail = drit.call("GET", f"/applications/{app_id}")
    calls = []
    for side, attrs in desired["environments"].items():
        env = detail["environments"][side]
        patch = attribute_patch(env.get("attributes") or {}, attrs)
        if patch:
            drit.call("PATCH", f"/environments/{env['id']}", {"attributes": patch, "note": note})
            calls.append({"target": f"environment:{side}", "keys": sorted(patch)})
    by_key = {c["key"]: c for c in detail["components"]}
    for key, sides in desired["resources"].items():
        comp = by_key.get(key)
        if not comp:
            continue
        for side, attrs in sides.items():
            r = comp["resources"].get(side)
            if not r:
                continue
            patch = attribute_patch(r.get("attributes") or {}, attrs)
            if patch:
                drit.call("PATCH", f"/resources/{r['id']}", {"attributes": patch, "note": note})
                calls.append({"target": f"{key}.{side}", "keys": sorted(patch)})
    for key, fields in desired["components"].items():
        comp = by_key.get(key)
        if not comp:
            continue
        upd = {k: v for k, v in fields.items() if comp.get(k) != v}
        if upd:
            drit.call("PATCH", f"/components/{comp['id']}", upd)
            calls.append({"target": f"component:{key}", "keys": sorted(upd)})
    return calls


class Collector:
    """collect -> map -> push -> validate, remembering what the mapping needs between runs."""

    def __init__(self, drit: Drit, prober: Prober, state_file: str | None = None):
        self.drit, self.prober, self.state_file = drit, prober, state_file
        self.prev: dict = {}
        if state_file and os.path.isfile(state_file):
            try:
                with open(state_file, encoding="utf-8") as f:
                    saved = json.load(f)
                self.prev = saved.get("prev") or {}
                self.prober.restore_cache.update(saved.get("restore_cache") or {})
            except (OSError, ValueError):
                self.prev = {}

    def _save(self):
        if not self.state_file:
            return
        tmp = self.state_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"prev": self.prev, "restore_cache": dict(list(self.prober.restore_cache.items())[-20:])}, f)
        os.replace(tmp, self.state_file)

    def run_once(self, validate: bool = True, note: str = "live_collector") -> dict:
        obs = self.prober.collect()
        mapped = map_observations(obs, self.prev)
        self.prev = mapped["prev"]
        self._save()
        if self.drit.token is None:
            self.drit.login()
        app_id, created = self.drit.ensure_app()
        calls = push(self.drit, app_id, mapped, note)
        summary = None
        if validate:
            summary = run_summary(self.drit.call("POST", f"/applications/{app_id}/validate"))
        return {"app_id": app_id, "registered": created, "observations": obs, "desired": mapped, "patches": calls,
                "validation": summary}


def print_report(rec: dict, out=sys.stdout):
    v = rec.get("validation") or {}
    o = rec["observations"]
    p, r = o["pg"]["primary"], o["pg"]["replica"]
    rep = rec["desired"]["resources"]["db"]["recovery"]
    bk = rec["desired"]["resources"]["db"]["primary"].get("external_backup") or {}
    print(f"[{o['collected_at']}] DRIT app #{rec['app_id']}{' (registered now)' if rec['registered'] else ''}: "
          f"{len(rec['patches'])} attribute update(s)", file=out)
    print(f"  real: gitea primary /api/healthz={o['http']['gitea_primary'].get('status')}, entry={o['http']['entry'].get('status')} "
          f"-> {', '.join(o['entry'].get('upstreams') or ['?'])}; pg primary reachable={p.get('reachable')} "
          f"in_recovery={p.get('in_recovery')}; replica reachable={r.get('reachable')} in_recovery={r.get('in_recovery')}", file=out)
    print(f"  replication: {rep.get('replication_status')} lag_min={rep.get('replication_lag_min')} ({rep.get('replication_detail')})", file=out)
    print(f"  newest backup: {bk.get('file')} at {bk.get('created_at')} size={bk.get('size_bytes')} archive_valid="
          f"{bk.get('archive_valid')} restore_test={bk.get('restore_test')}", file=out)
    if v:
        print(f"  DRIT: readiness {v['readiness_score']} ({v['readiness_status']}), approved={v['approved']}, "
              f"decision={v['final_decision']}, strategy={v['selected_strategy']}", file=out)
        for f in v["failing"]:
            print(f"    FAIL {f['check_id']}{' (mandatory)' if f['mandatory'] else ''}: {f['message']}", file=out)
        for w in v["warnings"]:
            print(f"    WARN {w['check_id']}: {w['message']}", file=out)
    for n in rec["desired"].get("notes") or []:
        print(f"  note: {n}", file=out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--once", action="store_true", help="collect, push, validate once")
    g.add_argument("--loop", type=float, metavar="SECONDS", help="repeat every SECONDS until interrupted")
    ap.add_argument("--drit-url", default=os.environ.get("DRIT_URL", "http://host.docker.internal:8000"))
    ap.add_argument("--username", default=os.environ.get("DRIT_OPERATOR_USER", "operator"))
    ap.add_argument("--docker-socket", default=os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock"))
    ap.add_argument("--state-file", default=None, help="remember the last primary WAL position and restore-test results")
    ap.add_argument("--no-validate", action="store_true", help="push attributes but do not trigger a full validation")
    ap.add_argument("--json", default=None, help="also write the full record (observations, updates, validation) here")
    a = ap.parse_args(argv)
    drit = Drit(a.drit_url, a.username, os.environ.get("DRIT_OPERATOR_PASSWORD", "operator123"))
    prober = Prober(Docker(a.docker_socket), os.environ.get("DRIT_LIVE_PG_PASSWORD", "live-pg-local-only"),
                    os.environ.get("DRIT_LIVE_GITEA_DB_PASSWORD", "live-gitea-db-local-only"))
    col = Collector(drit, prober, a.state_file)
    while True:
        rec = col.run_once(validate=not a.no_validate)
        print_report(rec)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(rec, f, indent=2, default=str)
        if a.once:
            return 0
        time.sleep(a.loop)


if __name__ == "__main__":
    sys.exit(main())
