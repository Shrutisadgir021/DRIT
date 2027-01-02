"""DRIT live harness (experiments/live): a REAL Gitea deployment, REAL injected failures, DRIT's reaction.

Runs inside the drit-live-runner container (runner.compose.yaml) and drives the host Docker engine through the mounted
socket. It manages only the compose project `drit-live` (containers, volumes and network named drit-live-*) and
sidecars named drit-live-netem-*. It talks to the running DRIT stack only through its REST API (operator account) and
only about the application "Live: Gitea on this PC (real state)".

  setup  fresh deployment (compose up), Gitea seeded through its CLI and REST API, backup taken, repositories copied
  S0-S5  one real situation at a time: inject, wait for the real effect, collect (tools/live_collector.py) and validate,
         compare with the expectation written down below before the run, restore health, collect again
  R4     real application failover under continuous issue creation, N trials, each from a fresh deployment
  end    fresh healthy deployment left running, collected once; results.json + results.md

Usage (from the repository root):
  docker compose -f experiments/live/runner.compose.yaml run --rm --build runner
  docker compose -f experiments/live/runner.compose.yaml run --rm runner python run_live.py --r4-trials 5 --only S2
  docker compose -f experiments/live/runner.compose.yaml run --rm runner python run_live.py --report-only
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, "/tools")
sys.path.insert(0, "/backend")
import live_collector as lc  # noqa: E402
import register_case_studies as rcs  # noqa: E402

HERE = Path(__file__).resolve().parent
COMPOSE = ["docker", "compose", "-p", "drit-live", "-f", str(HERE / "compose.yaml")]
RUNNER_IMAGE = "drit-live-runner:latest"
FORBIDDEN = ("drit-postgres-1", "drit-api-1", "drit-worker-1", "drit-beat-1", "drit-redis-1", "drit-grafana-1",
             "drit-prometheus-1", "drit_")
NETEM = "drit-live-netem-replica"
DEAD_TARGET = "172.29.37.99:3000"  # no container has this address
ENTRY = f"http://{lc.IP[lc.C_PROXY]}"
GITEA_P = f"http://{lc.IP[lc.C_GITEA]}:3000"
GITEA_R = f"http://{lc.IP[lc.C_GITEA_RECOVERY]}:3000"
ADMIN_USER = "drit-admin"
ADMIN_PASSWORD = os.environ.get("DRIT_LIVE_GITEA_ADMIN_PASSWORD", "live-gitea-admin-local-only")
WRITE_REPO = (ADMIN_USER, "drit-live-issues")
RPO_MIN = lc.POLICY["max_rpo_min"]
PROBE_INTERVAL_S, PROBE_TIMEOUT_S, PROBE_THRESHOLD = 0.5, 1.0, 3  # same detector as experiments/real


def log(msg: str):
    print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ docker / compose


def _guard(args):
    for a in args:
        if any(f in str(a) for f in FORBIDDEN):
            raise RuntimeError(f"refusing a docker command that names the DRIT stack: {args}")


def docker(*args, check=True, timeout=900, env=None) -> str:
    _guard(args)
    r = subprocess.run(["docker", *map(str, args)], capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, **(env or {})})
    if check and r.returncode != 0:
        raise RuntimeError(f"docker {' '.join(map(str, args))} failed (rc={r.returncode}): {r.stderr.strip()[:800]}")
    return r.stdout.strip()


def compose(*args, check=True, timeout=900, env=None) -> str:
    _guard(args)
    r = subprocess.run([*COMPOSE, *map(str, args)], capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, **(env or {})})
    if check and r.returncode != 0:
        raise RuntimeError(f"compose {' '.join(map(str, args))} failed (rc={r.returncode}): {r.stderr.strip()[-800:]}")
    return r.stdout.strip()


def own(name: str) -> str:
    if not name.startswith("drit-live-"):
        raise RuntimeError(f"refusing to act on a container that is not drit-live-*: {name}")
    return name


ME = socket.gethostname()


def join_net():
    nets = docker("inspect", "-f", "{{json .NetworkSettings.Networks}}", ME, check=False)
    if lc.NETWORK not in nets:
        docker("network", "connect", lc.NETWORK, ME)


def leave_net():
    if lc.NETWORK in docker("network", "ls", "--format", "{{.Name}}", check=False).split():
        docker("network", "disconnect", "-f", lc.NETWORK, ME, check=False)


def remove_sidecars():
    for n in docker("ps", "-a", "--format", "{{.Names}}", check=False).split():
        if n.startswith("drit-live-netem-"):
            docker("rm", "-f", n, check=False)


def deploy_fresh(label: str):
    """Remove the whole drit-live project with its volumes and start it again from nothing."""
    log(f"[{label}] fresh deployment: compose down -v, up -d --wait, create gitea-recovery")
    remove_sidecars()
    leave_net()
    compose("--profile", "failover", "down", "-v", "--remove-orphans", timeout=300)
    compose("up", "-d", "--wait", timeout=600)
    compose("--profile", "failover", "create", "gitea-recovery", timeout=300)
    join_net()


# ------------------------------------------------------------------ HTTP / Gitea


def http(url, method="GET", body=None, token=None, sudo=None, timeout=5.0, host=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"token {token}"
    if sudo:
        h["Sudo"] = sudo
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed local addresses)
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        return None, str(e)[:200]


def wait_http(url, deadline_s=180, want=200, interval=0.5) -> float:
    t0 = time.time()
    while time.time() - t0 < deadline_s:
        if http(url, timeout=3)[0] == want:
            return time.time() - t0
        time.sleep(interval)
    raise RuntimeError(f"{url} did not return {want} within {deadline_s}s")


class Gitea:
    def __init__(self, base: str, token: str):
        self.base, self.token = base.rstrip("/"), token

    def api(self, method, path, body=None, sudo=None, timeout=10.0):
        st, js = http(f"{self.base}/api/v1{path}", method, body, self.token, sudo, timeout)
        if st is None or st >= 300:
            raise RuntimeError(f"Gitea {method} {path} -> {st}: {js}")
        return js


def seed() -> tuple[str, dict]:
    """Create real data through Gitea itself: CLI for the admin and its token, REST API for everything else."""
    wait_http(f"{GITEA_P}/api/healthz")
    docker("exec", "-u", "git", own(lc.C_GITEA), "gitea", "admin", "user", "create", "--username", ADMIN_USER,
           "--password", ADMIN_PASSWORD, "--email", "drit-admin@example.invalid", "--admin", "--must-change-password=false")
    token = None
    for scopes in ("all", "write:admin,write:repository,write:issue,write:user,write:organization"):
        r = subprocess.run(["docker", "exec", "-u", "git", lc.C_GITEA, "gitea", "admin", "user", "generate-access-token",
                            "--username", ADMIN_USER, "--token-name", f"harness-{int(time.time())}", "--scopes", scopes,
                            "--raw"], capture_output=True, text=True, timeout=120)
        if r.returncode == 0 and r.stdout.strip():
            token = r.stdout.strip().splitlines()[-1].strip()
            break
    if not token:
        raise RuntimeError(f"could not create a Gitea access token: {r.stderr[-300:]}")
    g = Gitea(GITEA_P, token)
    users = ["alice", "bob", "carol"]
    for u in users:
        g.api("POST", "/admin/users", {"username": u, "email": f"{u}@example.invalid", "password": ADMIN_PASSWORD + "-" + u,
                                       "must_change_password": False, "send_notify": False})
    repos = [("alice", "handbook"), ("bob", "service-api"), ("carol", "infra"), WRITE_REPO]
    for owner, name in repos:
        path = "/user/repos" if owner == ADMIN_USER else f"/admin/users/{owner}/repos"
        g.api("POST", path, {"name": name, "auto_init": True, "description": f"seeded by experiments/live ({owner})",
                             "private": False, "default_branch": "main"})
    n_issues = n_comments = 0
    for owner, name in repos[:3]:
        for i in range(1, 5):
            author = users[(i - 1) % len(users)]
            iss = g.api("POST", f"/repos/{owner}/{name}/issues",
                        {"title": f"{name}: seeded issue {i}", "body": f"Real issue created through the Gitea API by {author}."},
                        sudo=author)
            n_issues += 1
            for k in range(2):
                g.api("POST", f"/repos/{owner}/{name}/issues/{iss['number']}/comments",
                      {"body": f"comment {k + 1} on issue {i}"}, sudo=users[(i + k) % len(users)])
                n_comments += 1
    # a commit through the contents API so repositories hold more than the initial commit
    for owner, name in repos[:3]:
        g.api("POST", f"/repos/{owner}/{name}/contents/NOTES.md",
              {"content": "U2VlZGVkIGJ5IGV4cGVyaW1lbnRzL2xpdmUuCg==", "message": "add NOTES.md", "branch": "main"},
              sudo=owner)
    return token, {"admin": ADMIN_USER, "users": users, "repositories": [f"{o}/{n}" for o, n in repos],
                   "issues": n_issues, "comments": n_comments, "commits_added": 3}


def newest_dump() -> str | None:
    out = docker("exec", own(lc.C_RESTORE), "sh", "-c", "ls -1t /backups/gitea-*.dump 2>/dev/null | head -1", check=False)
    return out.strip() or None


def take_backup_now(deadline_s=120) -> str:
    """Restart the backup job: it dumps immediately at start. Returns the new file name."""
    before = newest_dump()
    docker("restart", own(lc.C_BACKUP))
    t0 = time.time()
    while time.time() - t0 < deadline_s:
        n = newest_dump()
        if n and n != before:
            return n
        time.sleep(0.5)
    raise RuntimeError("backup job wrote no new dump")


def wait_repo_copy(deadline_s=150) -> dict:
    t0 = time.time()
    while time.time() - t0 < deadline_s:
        out = docker("exec", own(lc.C_REPO_SYNC), "sh", "-c",
                     "cat /dst/.drit-live-repo-sync 2>/dev/null; "
                     "find /src/git/repositories -mindepth 2 -maxdepth 2 -type d -name '*.git' | wc -l", check=False).split()
        if len(out) == 4 and int(out[2]) > 0 and int(out[2]) >= int(out[3]) and float(out[0]) > t0 - 1:
            return {"copied_at_epoch": float(out[0]), "repositories": int(out[2]), "waited_s": round(time.time() - t0, 1)}
        time.sleep(2)
    raise RuntimeError("repository copy did not complete")


# ------------------------------------------------------------------ DRIT evaluation (running stack + working tree)


def engine_eval(detail: dict) -> dict:
    """Evaluate the same application state with the DRIT engine of THIS working tree (backend/dri/engine)."""
    from dri.engine.pipeline import evaluate_state  # noqa: PLC0415
    from dri.engine.state import AppState, Comp, Dep, Env, Strategy  # noqa: PLC0415
    comps, key_id = {}, {}
    for c in detail["components"]:
        pr, rr = c["resources"]["primary"], c["resources"]["recovery"]
        comps[c["id"]] = Comp(id=c["id"], key=c["key"], name=c["name"], type=c["type"],
                              required_config=list(c["required_config"] or []), recovery_vcpu=c["recovery_vcpu"],
                              data_size_gb=c["data_size_gb"], primary_resource_id=pr["id"], recovery_resource_id=rr["id"],
                              primary=dict(pr["attributes"]), recovery=dict(rr["attributes"]))
        key_id[c["key"]] = c["id"]
    e = detail["environments"]
    p = detail["policy"]
    st = AppState(
        app_id=detail["id"], name=detail["name"], active_site=detail["active_site"],
        now=dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
        policy={k: p[k] for k in ("max_rto_min", "max_rpo_min", "budget", "max_risk", "currency")},
        pricing=dict(p.get("pricing") or {}),
        primary_env=Env(e["primary"]["id"], "primary", e["primary"]["provider"], e["primary"]["region"],
                        dict(e["primary"]["attributes"]), e["primary"]["simulation_mode"]),
        recovery_env=Env(e["recovery"]["id"], "recovery", e["recovery"]["provider"], e["recovery"]["region"],
                         dict(e["recovery"]["attributes"]), e["recovery"]["simulation_mode"]),
        components=comps,
        dependencies=[Dep(d["id"], key_id[d["source"]], key_id[d["target"]], d["criticality"]) for d in detail["dependencies"]],
        backups=[], strategies=[Strategy(s["id"], s["type"], s["name"], dict(s["params"])) for s in detail["strategies"]])
    ev = evaluate_state(st)
    rd, opt = ev["readiness"], ev["optimization"]
    return {"readiness_score": rd["score"], "readiness_status": rd["status"], "approved": rd["approved"],
            "final_decision": ev["final_decision"], "selected_strategy": opt["selected_strategy"],
            "failing": [{"check_id": r.check_id, "mandatory": r.mandatory, "scope": r.scope, "message": r.message}
                        for r in ev["results"] if r.status == "fail"],
            "warnings": [{"check_id": r.check_id, "message": r.message} for r in ev["results"] if r.status == "warn"],
            "passed": [r.check_id for r in ev["results"] if r.status == "pass"],
            "checks_total": len(ev["results"]),
            "strategies": [{"type": s["type"], "feasible": s["feasible"], "predicted_rto_min": s["predicted_rto_min"],
                            "predicted_rpo_min": s["predicted_rpo_min"], "rejection_reasons": s["rejection_reasons"]}
                           for s in opt["strategies"]]}


def passed_checks(drit: lc.Drit, run_id: int) -> list[str]:
    r = drit.call("GET", f"/validation-runs/{run_id}")
    return [x["check_id"] for x in r["results"] if x["result"] == "pass"]


class Evaluator:
    def __init__(self):
        self.drit = lc.Drit(os.environ.get("DRIT_URL", "http://host.docker.internal:8000"),
                            os.environ.get("DRIT_OPERATOR_USER", "operator"), os.environ.get("DRIT_OPERATOR_PASSWORD", "operator123"))
        self.prober = lc.Prober(lc.Docker(), os.environ.get("DRIT_LIVE_PG_PASSWORD", "live-pg-local-only"),
                                os.environ.get("DRIT_LIVE_GITEA_DB_PASSWORD", "live-gitea-db-local-only"))
        self.col = lc.Collector(self.drit, self.prober)

    def reset_memory(self):
        self.col.prev = {}
        self.prober.restore_cache.clear()

    def collect_validate(self, note: str) -> dict:
        t0 = time.time()
        rec = self.col.run_once(validate=True, note=note)
        running = rec["validation"]
        running["passed"] = passed_checks(self.drit, running["run_id"])
        detail = self.drit.call("GET", f"/applications/{rec['app_id']}")
        try:
            engine = engine_eval(detail)
        except Exception as e:  # noqa: BLE001
            engine = {"error": f"{type(e).__name__}: {e}"}
        return {"at": now_iso(), "seconds": round(time.time() - t0, 2), "app_id": rec["app_id"], "registered": rec["registered"],
                "observations": rec["observations"], "attributes": rec["desired"], "patches": rec["patches"],
                "running_stack": running, "working_tree": engine, "real": real_summary(rec["observations"], rec["desired"])}


def real_summary(o: dict, d: dict) -> dict:
    """The real observed values that matter, in one flat dict (these go into the results table)."""
    P, R = o["pg"]["primary"], o["pg"]["replica"]
    rec = d["resources"]["db"]["recovery"]
    bk = d["resources"]["db"]["primary"].get("external_backup") or {}
    rp = d["resources"]["repos"]["primary"].get("external_backup") or {}
    age = None
    if bk.get("created_at"):
        age = round((dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(bk["created_at"].replace("Z", "+00:00"))).total_seconds() / 60, 2)
    rage = None
    if rp.get("created_at"):
        rage = round((dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(rp["created_at"].replace("Z", "+00:00"))).total_seconds() / 60, 2)
    gr = o["containers"].get(lc.C_GITEA_RECOVERY) or {}
    missing = [k for k in lc.GITEA_REQUIRED_CONFIG if not (gr.get("env") or {}).get(k)] if gr.get("exists") else ["(no container)"]
    return {"gitea_primary_healthz": o["http"]["gitea_primary"].get("status"),
            "entry_healthz": o["http"]["entry"].get("status"), "entry_upstream": (o["entry"].get("upstreams") or [None])[0],
            "pg_primary_reachable": P.get("reachable"), "pg_primary_in_recovery": P.get("in_recovery"),
            "pg_primary_container": (o["containers"].get(lc.C_PG_PRIMARY) or {}).get("status"),
            "gitea_primary_container": (o["containers"].get(lc.C_GITEA) or {}).get("status"),
            "replica_reachable": R.get("reachable"), "replica_in_recovery": R.get("in_recovery"),
            "replica_wal_receiver": R.get("wal_receiver_status"),
            "primary_wal_senders": [w.get("state") for w in P.get("walsenders") or []],
            "replication_status": rec.get("replication_status"), "replication_lag_min": rec.get("replication_lag_min"),
            "replication_detail": rec.get("replication_detail"),
            "backup_file": bk.get("file"), "backup_age_min": age, "backup_size_bytes": bk.get("size_bytes"),
            "backup_archive_valid": bk.get("archive_valid"), "backup_checksum_matches": bk.get("checksum_matches"),
            "backup_restore_test": bk.get("restore_test"), "backup_restore_detail": bk.get("restore_detail"),
            "backup_job": (o["containers"].get(lc.C_BACKUP) or {}).get("status"),
            "repo_copy_age_min": rage, "repo_copy_fsck": rp.get("restore_test"),
            "recovery_gitea_container": gr.get("status"), "recovery_gitea_missing_config": missing,
            "latency_ms": o.get("latency_ms")}


# ------------------------------------------------------------------ expectations (written before running)

EXPECTED = {
    "S0": {"title": "Healthy", "decision": "RECOVERY_APPROVABLE", "strategy": "warm_standby", "no_failures": True,
           "must_fail": [], "must_warn": [], "must_pass": ["data.replication:db", "backup.integrity:db",
                                                           "backup.restore_test:db", "backup.freshness:db"],
           "why": "everything is healthy, the replica streams, the newest dump is fresh and restores"},
    "S1a": {"title": "Backup job stopped until the newest dump is older than the 10 min RPO",
            "decision": "RECOVERY_APPROVABLE", "strategy": "warm_standby", "must_fail": [], "must_warn": ["backup.freshness:db"],
            "must_pass": ["data.replication:db"],
            "why": "the backup path exceeds the RPO (warning, backup_restore infeasible) but the replica still streams"},
    "S1b": {"title": "Backup job dumps the wrong database (valid archive, no Gitea data)",
            "decision": "RECOVERY_APPROVABLE", "strategy": "warm_standby", "must_fail": ["backup.restore_test:db"],
            "must_warn": [], "must_pass": ["backup.integrity:db", "data.replication:db"],
            "why": "checksum and pg_restore --list pass; only the real restore test sees that no Gitea tables come back; "
                   "backup_restore is blocked, the replica is still usable"},
    "S2": {"title": "Replication blocked (replica->primary packets dropped by tc netem) under real writes",
           "decision": "NO_FEASIBLE_STRATEGY", "strategy": None, "must_fail": ["data.replication:db"], "must_warn": [],
           "must_pass": [],
           "why": "warm standby is blocked by broken replication; backup restore is predicted at 15.0 min by DRIT's default "
                  "parameters, above the 14 min RTO, so no strategy is feasible"},
    "S3": {"title": "Primary PostgreSQL crashed (docker kill -s KILL)", "decision": "RECOVERY_APPROVABLE",
           "strategy": "warm_standby", "no_failures": True, "must_fail": [], "must_warn": [], "must_pass": ["data.replication:db"],
           "why": "DRIT validates the RECOVERY side: the replica is intact and promotable, so failover stays approvable; "
                  "the primary outage is recorded as primary-side status only"},
    "S4": {"title": "Gitea primary down (docker kill)", "decision": "RECOVERY_APPROVABLE", "strategy": "warm_standby",
           "no_failures": True, "must_fail": [], "must_warn": [], "must_pass": ["infrastructure.startable:gitea"],
           "why": "recovery Gitea is startable and configured; the primary outage is not a recovery blocker"},
    "S5a": {"title": "Entry point switched to a dead target (172.29.37.99:3000)", "decision": "RECOVERY_APPROVABLE",
            "strategy": "warm_standby", "no_failures": True, "must_fail": [], "must_warn": [], "must_pass": ["network.dns:entry"],
            "why": "users get HTTP 502, but the switch itself works and can be pointed at the recovery Gitea; DRIT has no "
                   "check that the ACTIVE target is healthy, so no check is expected to fail"},
    "S5b": {"title": "Recovery Gitea created with an empty GITEA__database__PASSWD", "decision": "RECOVERY_BLOCKED",
            "strategy": None, "must_fail": ["configuration.required:gitea", "application.e2e"], "must_warn": [],
            "must_pass": [],
            "why": "the recovery Gitea could not log in to its database; the required-config check and the end-to-end "
                   "test must fail and block recovery"},
}


def judge(exp: dict, res: dict, ignore_backup: bool = False) -> dict:
    """ignore_backup: leave out the backup.* checks (the running image cannot evaluate external backups)."""
    if not res or res.get("error"):
        return {"correct": False, "reasons": [f"no result: {res.get('error') if res else None}"]}
    keep = (lambda c: not c.startswith("backup.")) if ignore_backup else (lambda c: True)
    fails = {f["check_id"] for f in res["failing"] if keep(f["check_id"])}
    warns = {w["check_id"] for w in res["warnings"] if keep(w["check_id"])}
    passed = set(res.get("passed") or [])
    exp = {**exp, "must_fail": [c for c in exp["must_fail"] if keep(c)], "must_warn": [c for c in exp["must_warn"] if keep(c)],
           "must_pass": [c for c in exp["must_pass"] if keep(c)]}
    reasons = []
    if res["final_decision"] != exp["decision"]:
        reasons.append(f"decision {res['final_decision']} != expected {exp['decision']}")
    if res["selected_strategy"] != exp["strategy"]:
        reasons.append(f"strategy {res['selected_strategy']} != expected {exp['strategy']}")
    for c in exp["must_fail"]:
        if c not in fails:
            reasons.append(f"{c} did not fail")
    for c in exp["must_warn"]:
        if c not in warns:
            reasons.append(f"{c} did not warn")
    for c in exp["must_pass"]:
        if c not in passed:
            reasons.append(f"{c} did not pass")
    if exp.get("no_failures") and fails:
        reasons.append("unexpected failing checks: " + ", ".join(sorted(fails)))
    return {"correct": not reasons, "reasons": reasons}


# ------------------------------------------------------------------ real workload: issue creation through the entry point


class IssueWriter(threading.Thread):
    def __init__(self, token: str, prefix: str, base: str = ENTRY):
        super().__init__(daemon=True)
        self.token, self.prefix, self.base = token, prefix, base
        self.stop_flag = threading.Event()
        self.rows: list[tuple] = []  # (seq, t_send, t_done, http_status, issue_number)

    def run(self):
        seq = 0
        url = f"{self.base}/api/v1/repos/{WRITE_REPO[0]}/{WRITE_REPO[1]}/issues"
        while not self.stop_flag.is_set():
            seq += 1
            t0 = time.time()
            st, js = http(url, "POST", {"title": f"{self.prefix}-{seq:06d}", "body": "written by experiments/live"},
                          self.token, timeout=5.0)
            t1 = time.time()
            self.rows.append((seq, t0, t1, st, js.get("number") if isinstance(js, dict) else None))
            if st != 201:
                time.sleep(0.05)

    def stop(self):
        self.stop_flag.set()
        self.join(timeout=10)

    def acked(self):
        return [r for r in self.rows if r[3] == 201]


def pg_probe(ip: str, timeout: float) -> bool:
    try:
        with socket.create_connection((ip, 5432), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(struct.pack("!II", 8, 80877103))
            return s.recv(1) in (b"N", b"S")
    except OSError:
        return False


def pg(ip: str, db="gitea"):
    import psycopg  # noqa: PLC0415
    return psycopg.connect(host=ip, port=5432, user="postgres", password=os.environ.get("DRIT_LIVE_PG_PASSWORD", "live-pg-local-only"),
                           dbname=db, connect_timeout=3, autocommit=True, application_name="drit-live-harness")


def issue_titles(ip: str, prefix: str) -> set[str]:
    with pg(ip) as c:
        rows = c.execute("SELECT i.name FROM issue i JOIN repository r ON r.id = i.repo_id "
                         "WHERE r.lower_name = %s AND i.name LIKE %s", (WRITE_REPO[1], prefix + "-%")).fetchall()
    return {r[0] for r in rows}


def wait_replication_streaming(deadline_s=240) -> float:
    t0 = time.time()
    while time.time() - t0 < deadline_s:
        try:
            with pg(lc.IP[lc.C_PG_PRIMARY], "postgres") as c:
                rows = c.execute("SELECT state FROM pg_stat_replication WHERE host(client_addr) = %s",
                                 (lc.IP[lc.C_PG_REPLICA],)).fetchall()
            if any(r[0] == "streaming" for r in rows):
                return round(time.time() - t0, 1)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1)
    raise RuntimeError("replication did not return to streaming")


def switch_entry(target: str):
    st, body = http(f"{lc.PROXY_ADMIN}/id/{lc.PROXY_ID}/upstreams", "PATCH", [{"dial": target}], timeout=5)
    if st != 200:
        raise RuntimeError(f"Caddy admin API PATCH failed: {st} {body}")


def netem_sidecar(cmd: str) -> str:
    return docker("run", "--rm", "--name", NETEM, "--network", f"container:{lc.C_PG_REPLICA}", "--cap-add", "NET_ADMIN",
                  RUNNER_IMAGE, "sh", "-c", cmd, timeout=120)


# ------------------------------------------------------------------ situations


class Situations:
    def __init__(self, ev: Evaluator, token: str):
        self.ev, self.token = ev, token
        self.rows: list[dict] = []
        self.app_id = None

    def _run(self, sid: str, inject, heal, settle=None):
        exp = EXPECTED[sid]
        log(f"--- {sid}: {exp['title']}")
        rec = {"id": sid, "title": exp["title"], "expected": {k: v for k, v in exp.items() if k != "title"},
               "started_at": now_iso()}
        try:
            rec["injection"] = inject() or {}
            if settle:
                rec["effect"] = settle() or {}
            res = self.ev.collect_validate(f"live harness {sid}")
            rec["during"] = res
            rec["verdict_running_stack"] = judge(exp, res["running_stack"])
            rec["verdict_running_stack_without_backup_checks"] = judge(exp, res["running_stack"], ignore_backup=True)
            rec["verdict_working_tree"] = judge(exp, res["working_tree"])
            self.app_id = res["app_id"]
            log(f"{sid}: running stack {res['running_stack']['final_decision']} / {res['running_stack']['selected_strategy']} "
                f"correct={rec['verdict_running_stack']['correct']}; working tree {res['working_tree'].get('final_decision')} / "
                f"{res['working_tree'].get('selected_strategy')} correct={rec['verdict_working_tree']['correct']}")
        except Exception as e:  # noqa: BLE001
            rec["error"] = f"{type(e).__name__}: {e}"
            log(f"{sid} ERROR {rec['error']}")
        finally:
            try:
                rec["heal"] = heal() or {}
                after = self.ev.collect_validate(f"live harness {sid} healed")
                rec["after_heal"] = {"real": after["real"], "running_stack": _brief(after["running_stack"]),
                                     "working_tree": _brief(after["working_tree"])}
                log(f"{sid} healed: working tree {after['working_tree'].get('final_decision')}, "
                    f"failing {[f['check_id'] for f in after['working_tree'].get('failing', [])]}")
            except Exception as e:  # noqa: BLE001
                rec["heal_error"] = f"{type(e).__name__}: {e}"
                log(f"{sid} HEAL ERROR {rec['heal_error']}")
        rec["finished_at"] = now_iso()
        self.rows.append(rec)
        return rec

    # S0
    def s0(self):
        return self._run("S0", lambda: {"action": "none"}, lambda: {"action": "none"})

    # S1b: wrong database in the backup job, then S1a: backup job stopped past the RPO
    def s1b(self):
        def inject():
            compose("up", "-d", "--no-deps", "--force-recreate", "backup", env={"DRIT_LIVE_BACKUP_DATABASE": "postgres"})
            f = self._wait_new_dump()
            return {"action": "backup job recreated with BACKUP_DATABASE=postgres (misconfiguration)", "new_dump": f}

        def heal():
            compose("up", "-d", "--no-deps", "--force-recreate", "backup")
            return {"action": "backup job recreated with BACKUP_DATABASE=gitea", "new_dump": self._wait_new_dump()}
        return self._run("S1b", inject, heal)

    def _wait_new_dump(self, deadline_s=120):
        before = newest_dump()
        t0 = time.time()
        while time.time() - t0 < deadline_s:
            n = newest_dump()
            if n and n != before:
                return n
            time.sleep(0.5)
        return newest_dump()

    def s1a(self):
        state = {}

        def inject():
            take_backup_now()
            docker("stop", own(lc.C_BACKUP))
            state["stopped_at"] = time.time()
            return {"action": f"docker stop {lc.C_BACKUP} right after a good dump", "newest_dump": newest_dump()}

        def settle():
            wait_s = RPO_MIN * 60 + 30
            log(f"S1a: waiting {wait_s}s until the newest dump is older than the {RPO_MIN} min RPO")
            time.sleep(max(0.0, wait_s - (time.time() - state["stopped_at"])))
            return {"waited_s": round(time.time() - state["stopped_at"], 1)}

        def heal():
            docker("start", own(lc.C_BACKUP))
            return {"action": f"docker start {lc.C_BACKUP}", "new_dump": self._wait_new_dump()}
        return self._run("S1a", inject, heal, settle)

    # S2
    def s2(self):
        state = {}

        def inject():
            w = IssueWriter(self.token, f"s2-{int(time.time())}")
            w.start()
            state["writer"] = w
            time.sleep(3)
            out = netem_sidecar("tc qdisc add dev eth0 root handle 1: prio && "
                                "tc qdisc add dev eth0 parent 1:3 handle 30: netem loss 100% && "
                                f"tc filter add dev eth0 protocol ip parent 1:0 prio 1 u32 match ip dst {lc.IP[lc.C_PG_PRIMARY]}/32 flowid 1:3 && "
                                "tc qdisc show dev eth0 && tc filter show dev eth0")
            state["t_block"] = time.time()
            return {"action": f"tc netem loss 100% on {lc.C_PG_REPLICA} eth0 for packets to the primary "
                              f"{lc.IP[lc.C_PG_PRIMARY]}, with continuous issue creation through the entry point",
                    "tc": out}

        def settle():
            samples = []
            for _ in range(9):
                time.sleep(5)
                p, r = self.ev.prober.pg_primary(), self.ev.prober.pg_replica()
                cur, rep = lc.lsn_int(p.get("current_lsn")), lc.lsn_int(r.get("replay_lsn"))
                samples.append({"t_s": round(time.time() - state["t_block"], 1),
                                "bytes_behind": (cur - rep) if (cur is not None and rep is not None) else None,
                                "replica_last_replay_age_s": r.get("replay_delay_s"),
                                "primary_wal_senders": [w.get("state") for w in p.get("walsenders") or []],
                                "replica_wal_receiver": r.get("wal_receiver_status"),
                                "issues_acked_so_far": len(state["writer"].acked())})
            return {"lag_samples": samples}

        def heal():
            w = state.get("writer")
            if w:
                w.stop()
            try:
                netem_sidecar("tc qdisc del dev eth0 root || true")
            finally:
                remove_sidecars()
            secs = wait_replication_streaming()
            return {"action": "tc qdisc del dev eth0 root; writer stopped", "streaming_again_after_s": secs,
                    "issues_acked_during_s2": len(w.acked()) if w else 0}
        return self._run("S2", inject, heal, settle)

    # S3
    def s3(self):
        def inject():
            docker("kill", "-s", "KILL", own(lc.C_PG_PRIMARY))
            return {"action": f"docker kill -s KILL {lc.C_PG_PRIMARY}"}

        def settle():
            time.sleep(3)
            return {"waited_s": 3}

        def heal():
            docker("start", own(lc.C_PG_PRIMARY))
            t = wait_http(f"{GITEA_P}/api/healthz", 180)
            secs = wait_replication_streaming()
            return {"action": f"docker start {lc.C_PG_PRIMARY}", "gitea_healthy_after_s": round(t, 1),
                    "streaming_again_after_s": secs}
        return self._run("S3", inject, heal, settle)

    # S4
    def s4(self):
        def inject():
            docker("kill", own(lc.C_GITEA))
            return {"action": f"docker kill {lc.C_GITEA}"}

        def heal():
            docker("start", own(lc.C_GITEA))
            return {"action": f"docker start {lc.C_GITEA}", "healthy_after_s": round(wait_http(f"{GITEA_P}/api/healthz"), 1)}
        return self._run("S4", inject, heal)

    # S5a / S5b
    def s5a(self):
        def inject():
            switch_entry(DEAD_TARGET)
            return {"action": f"Caddy admin API: upstream -> {DEAD_TARGET}"}

        def heal():
            switch_entry(lc.GITEA_PRIMARY_UPSTREAM)
            return {"action": f"upstream -> {lc.GITEA_PRIMARY_UPSTREAM}", "serving_after_s": round(wait_http(f"{ENTRY}/api/healthz"), 1)}
        return self._run("S5a", inject, heal)

    def s5b(self):
        def inject():
            compose("--profile", "failover", "create", "--force-recreate", "gitea-recovery",
                    env={"DRIT_LIVE_RECOVERY_GITEA_DB_PASSWORD": ""})
            return {"action": "gitea-recovery recreated (not started) with GITEA__database__PASSWD set to an empty value"}

        def heal():
            compose("--profile", "failover", "create", "--force-recreate", "gitea-recovery")
            return {"action": "gitea-recovery recreated with the database password"}
        return self._run("S5b", inject, heal)


def _brief(r: dict) -> dict:
    if not r or r.get("error"):
        return r
    return {k: r.get(k) for k in ("readiness_score", "readiness_status", "approved", "final_decision", "selected_strategy")} | {
        "failing": [f["check_id"] for f in r["failing"]], "warnings": [w["check_id"] for w in r["warnings"]]}


# ------------------------------------------------------------------ R4: real application failover


def r4_trial(ev: Evaluator, idx: int) -> dict:
    tid = f"r4-t{idx:02d}"
    rec = {"trial": idx, "ok": False, "started_at": now_iso()}
    deploy_fresh(tid)
    ev.reset_memory()
    token, seed_info = seed()
    rec["seed"] = seed_info
    rec["backup"] = take_backup_now()
    rec["repo_copy"] = wait_repo_copy()
    time.sleep(15)  # let the fresh deployment settle (Gitea start-up work, first checkpoint)
    rec["vm_at_start"] = vm_state()
    w = IssueWriter(token, tid)
    w.start()
    time.sleep(10)
    pred = ev.collect_validate(f"live harness {tid} pre-failover")
    rec["prediction"] = {"real": pred["real"], "running_stack": pred["running_stack"], "working_tree": pred["working_tree"]}
    time.sleep(5)
    # detector on the primary (TCP + SSLRequest), same parameters as experiments/real
    detect = {"t": None}

    def detector():
        consec = 0
        while detect["t"] is None and not w.stop_flag.is_set():
            t0 = time.time()
            ok = pg_probe(lc.IP[lc.C_PG_PRIMARY], PROBE_TIMEOUT_S)
            t1 = time.time()
            if ok:
                consec = 0
            elif t1 >= rec["t_fault"]:
                consec += 1
                if consec >= PROBE_THRESHOLD:
                    detect["t"] = t1
            time.sleep(max(0.0, PROBE_INTERVAL_S - (t1 - t0)))

    # independent read probe through the entry point (a DB-touching API read)
    reads: list[tuple] = []
    rstop = threading.Event()

    def reader():
        url = f"{ENTRY}/api/v1/repos/{WRITE_REPO[0]}/{WRITE_REPO[1]}/issues?limit=1&state=all"
        while not rstop.is_set():
            t0 = time.time()
            st, _ = http(url, token=token, timeout=3.0)
            reads.append((t0, time.time(), st))
            time.sleep(0.1)

    rt = threading.Thread(target=reader, daemon=True)
    rt.start()
    rec["t_fault"] = time.time() + 0.5
    dth = threading.Thread(target=detector, daemon=True)
    dth.start()
    time.sleep(max(0.0, rec["t_fault"] - time.time()))
    t_fault = time.time()
    rec["t_fault"] = t_fault
    docker("kill", "-s", "KILL", own(lc.C_PG_PRIMARY))
    t_killed = time.time()
    dth.join(timeout=30)
    t_detect = detect["t"]
    if t_detect is None:
        raise RuntimeError("primary failure not detected within 30 s")
    docker("kill", own(lc.C_GITEA))  # fence the old application node
    t_fenced = time.time()
    with pg(lc.IP[lc.C_PG_REPLICA], "postgres") as c:
        c.execute("SELECT pg_promote(true, 60)")
        assert c.execute("SELECT pg_is_in_recovery()").fetchone()[0] is False
    t_promoted = time.time()
    docker("start", own(lc.C_GITEA_RECOVERY))
    t_started = time.time()
    wait_http(f"{GITEA_R}/api/healthz", 180, interval=0.1)
    t_app = time.time()
    switch_entry(lc.GITEA_RECOVERY_UPSTREAM)
    t_switched = time.time()
    time.sleep(10)
    w.stop()
    rstop.set()
    rt.join(timeout=5)
    present = issue_titles(lc.IP[lc.C_PG_REPLICA], tid)
    acked = w.acked()
    acked_titles = {f"{tid}-{r[0]:06d}": r for r in acked}
    lost = sorted((r for t, r in acked_titles.items() if t not in present), key=lambda r: r[2])
    unacked_present = [t for t in present if t not in acked_titles]
    # Only requests SENT after `docker kill` returned can count as "served again": until the SIGKILL is delivered the
    # old primary can still commit (seen in a first run: an issue acknowledged 0.12 s after the kill command started).
    after = [r for r in acked if r[1] >= t_killed]
    first_ack_after = min((r[2] for r in after), default=None)
    first_read_after = min((t1 for t0, t1, st in reads if t0 >= t_killed and st == 200), default=None)
    last_ack_before = max((r[2] for r in acked if r[2] <= t_fault), default=None)
    rpo_s = 0.0
    if lost:
        last_lost = lost[-1][2]
        survivors_before = [r[2] for t, r in acked_titles.items() if t in present and r[2] <= lost[0][2]]
        rpo_s = last_lost - (max(survivors_before) if survivors_before else lost[0][1])
    rec.update({
        "ok": True, "writes_attempted": len(w.rows), "writes_acknowledged": len(acked),
        "acknowledged_lost": len(lost), "lost_titles": [f"{tid}-{r[0]:06d}" for r in lost],
        "present_but_not_acknowledged": len(unacked_present),
        "rpo_s": round(rpo_s, 3), "rpo_issues": len(lost),
        "write_rate_per_s_before_fault": round(len([r for r in acked if t_fault - 10 <= r[2] <= t_fault]) / 10.0, 1),
        "write_latency_s_before_fault": round(statistics.fmean([r[2] - r[1] for r in acked if t_fault - 10 <= r[2] <= t_fault])
                                              if any(t_fault - 10 <= r[2] <= t_fault for r in acked) else 0.0, 3),
        "vm_at_end": vm_state(),
        "detect_s": round(t_detect - t_fault, 3), "kill_cmd_s": round(t_killed - t_fault, 3),
        "fence_done_s": round(t_fenced - t_fault, 3), "promote_done_s": round(t_promoted - t_fault, 3),
        "promote_s": round(t_promoted - t_fenced, 3), "recovery_gitea_start_s": round(t_app - t_promoted, 3),
        "switch_done_s": round(t_switched - t_fault, 3),
        "rto_entry_write_s": round(first_ack_after - t_fault, 3) if first_ack_after else None,
        "rto_entry_read_s": round(first_read_after - t_fault, 3) if first_read_after else None,
        "last_ack_before_fault_s": round(t_fault - last_ack_before, 3) if last_ack_before else None,
        "fault_at_utc": dt.datetime.fromtimestamp(t_fault, dt.timezone.utc).isoformat(timespec="milliseconds"),
        # raw log, times relative to the fault (s): [seq, sent, answered, HTTP status, present after failover]
        "writes": [[r[0], round(r[1] - t_fault, 3), round(r[2] - t_fault, 3), r[3], f"{tid}-{r[0]:06d}" in present]
                   for r in w.rows],
        # reads through the entry point, relative to the fault (s): [sent, answered, HTTP status]
        "reads": [[round(a - t_fault, 3), round(b - t_fault, 3), s] for a, b, s in reads if a >= t_fault - 2],
        "finished_at": now_iso()})
    log(f"{tid}: RTO(write via entry) {rec['rto_entry_write_s']} s, lost {len(lost)} of {len(acked)} acknowledged issues, "
        f"RPO {rec['rpo_s']} s; detect {rec['detect_s']} s, promote done {rec['promote_done_s']} s, "
        f"recovery Gitea healthy after {rec['recovery_gitea_start_s']} s")
    return rec


def vm_state() -> dict:
    """Load and memory of the Docker VM (the runner container sees the VM's /proc)."""
    out = {}
    try:
        out["loadavg_1m"] = float(Path("/proc/loadavg").read_text().split()[0])
        mi = {ln.split(":")[0]: int(ln.split()[1]) for ln in Path("/proc/meminfo").read_text().splitlines() if ln.split()[1:2]}
        out["mem_available_mib"] = round(mi.get("MemAvailable", 0) / 1024)
        out["swap_used_mib"] = round((mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)) / 1024)
    except (OSError, ValueError, IndexError):
        pass
    return out


def quantile(vals, q):
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    pos = q * (len(v) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def summarize(vals) -> dict:
    v = [x for x in vals if x is not None]
    if not v:
        return {"n": 0, "median": None, "p95": None, "min": None, "max": None}
    return {"n": len(v), "median": round(quantile(v, 0.5), 3), "p95": round(quantile(v, 0.95), 3),
            "min": round(min(v), 3), "max": round(max(v), 3)}


R4_METRICS = [("rto_entry_write_s", "RTO: fault -> first acknowledged issue creation via the entry point, sent after the kill (s)"),
              ("rto_entry_read_s", "fault -> first successful API read via the entry point, sent after the kill (s)"),
              ("detect_s", "detection (3 failed probes, 0.5 s interval) (s)"),
              ("promote_s", "pg_promote() on the replica (s)"),
              ("recovery_gitea_start_s", "recovery Gitea start -> /api/healthz 200 (s)"),
              ("switch_done_s", "fault -> entry point switched (s)"),
              ("rpo_issues", "RPO: acknowledged issue creations missing afterwards"),
              ("rpo_s", "RPO: time span of the lost acknowledged writes (s)"),
              ("present_but_not_acknowledged", "issues committed although the client got an error (in flight at the crash)"),
              ("writes_acknowledged", "issue creations acknowledged in the trial"),
              ("write_latency_s_before_fault", "mean issue-creation latency in the 10 s before the fault (s)")]


# ------------------------------------------------------------------ environment / snapshots / report


def environment(ev: Evaluator) -> dict:
    env = {}
    try:
        info = json.loads(docker("info", "--format", "{{json .}}"))
        env.update({"docker_server_version": info.get("ServerVersion"), "docker_os": info.get("OperatingSystem"),
                    "docker_kernel": info.get("KernelVersion"), "docker_ncpu": info.get("NCPU"),
                    "docker_mem_total_gib": round(info.get("MemTotal", 0) / 2**30, 2)})
    except Exception as e:  # noqa: BLE001
        env["docker_info_error"] = str(e)
    env["images"] = {i: docker("image", "inspect", "-f", "{{.Id}}", i, check=False)
                     for i in ("gitea/gitea:1.27.3", "postgres:16", "caddy:2-alpine")}
    env["host_os"] = os.environ.get("DRIT_LIVE_HOST_OS") or None
    env["host_cpu"] = os.environ.get("DRIT_LIVE_HOST_CPU") or None
    env["host_ram_gib"] = os.environ.get("DRIT_LIVE_HOST_RAM_GB") or None
    env["host_docker_engine"] = os.environ.get("DRIT_LIVE_DOCKER_ENGINE") or None
    env["drit_url"] = ev.drit.base
    try:
        env["drit_system"] = {k: v for k, v in ev.drit.call("GET", "/system").items() if k in ("version", "database", "mode")}
    except Exception as e:  # noqa: BLE001
        env["drit_system"] = {"error": str(e)}
    env["date_utc"] = now_iso()
    return env


def apps_snapshot() -> dict:
    api = rcs.Api(os.environ.get("DRIT_URL", "http://host.docker.internal:8000"))
    api.token = api.call("POST", "/auth/login", {"username": "viewer", "password": os.environ.get("DRIT_VIEWER_PASSWORD", "viewer123")})["token"]
    return {"app1": rcs.snapshot(api, 1),
            "apps": [{"id": a["id"], "name": a["name"], **rcs.readiness_of(api, a["id"])} for a in api.call("GET", "/applications")]}


def fmt(x, nd=2):
    if x is None:
        return "n/a"
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


def real_cell(sid: str, r: dict) -> str:
    rl = r["during"]["real"]
    base = (f"entry {fmt(rl['entry_healthz'])} -> {rl['entry_upstream']}; Gitea primary healthz {fmt(rl['gitea_primary_healthz'])}; "
            f"PG primary {rl['pg_primary_container']}, reachable {rl['pg_primary_reachable']}; replica receiver "
            f"{rl['replica_wal_receiver']}, replication {rl['replication_status']}, lag {fmt(rl['replication_lag_min'])} min; "
            f"dump {fmt(rl['backup_age_min'], 1)} min old, {fmt(rl['backup_size_bytes'])} B, list ok {rl['backup_archive_valid']}, "
            f"restore test {rl['backup_restore_test']}")
    if sid == "S1b":
        base += f" ({rl['backup_restore_detail']})"
    if sid == "S2":
        s = (r.get("effect") or {}).get("lag_samples") or []
        if s:
            base += (f"; last replay {fmt(s[-1]['replica_last_replay_age_s'], 1)} s ago and {fmt(s[-1]['bytes_behind'])} bytes "
                     f"behind after {fmt(s[-1]['t_s'], 0)} s, {s[-1]['issues_acked_so_far']} issues written")
    if sid == "S5b":
        base += f"; recovery Gitea missing: {', '.join(rl['recovery_gitea_missing_config']) or 'nothing'}"
    return base


def drit_cell(res: dict) -> str:
    if not res or res.get("error"):
        return f"error: {res.get('error') if res else 'none'}"
    f = ", ".join(x["check_id"] for x in res["failing"]) or "none"
    w = ", ".join(x["check_id"] for x in res["warnings"]) or "none"
    return (f"{res['readiness_score']} {res['readiness_status']}; {res['final_decision']} / {res['selected_strategy']}; "
            f"fail: {f}; warn: {w}")


def render_md(R: dict) -> str:
    env = R.get("environment") or {}
    L = ["# experiments/live: real Gitea, real failures, DRIT's reaction", "",
         "Measured on one PC with Docker Desktop, local containers, not a cloud. Every number below comes from the run "
         f"recorded in `results.json` ({R.get('started_at')} to {R.get('finished_at')}).", "",
         "## Environment", "",
         "| item | value |", "|---|---|"]
    for k in ("host_os", "host_cpu", "host_ram_gib", "host_docker_engine", "docker_server_version", "docker_os", "docker_kernel",
              "docker_ncpu", "docker_mem_total_gib", "date_utc"):
        L.append(f"| {k} | {fmt(env.get(k))} |")
    L.append(f"| images | {', '.join(f'{k} ({str(v)[7:19]})' for k, v in (env.get('images') or {}).items())} |")
    L.append(f"| DRIT | {env.get('drit_url')} {env.get('drit_system')} |")
    L += ["", f"DRIT application id **{R.get('app_id')}**, \"{lc.APP_NAME}\". Policy: max RTO {lc.POLICY['max_rto_min']} min, "
          f"max RPO {lc.POLICY['max_rpo_min']} min (short on purpose, so the backup situation is reachable in a run), "
          f"budget {lc.POLICY['budget']} {lc.POLICY['currency']}. Strategies: warm standby (replica promotion) and backup "
          "restore, both with DRIT's default step durations.", "",
          "Two DRIT evaluations per situation, of the same pushed attributes:", "",
          "- **running stack**: `POST /api/applications/{id}/validate` on the DRIT stack as it runs (image `dri:latest`, "
          "built before this change). It does not know the `external_backup` attribute, so its backup checks always say "
          "\"no recovery point\" for this application.",
          "- **working tree**: the DRIT engine of this repository (`backend/dri/engine`, with `external_backup` support), run "
          "by the harness on the application state read back from the same API. This is what the stack does after a rebuild.",
          "", "## Situations S0-S5", "",
          "Expected outcomes were fixed in `run_live.py` (`EXPECTED`) before the run.", "",
          "| situation | real observed values | expected | DRIT running stack | correct? | DRIT working tree | correct? |",
          "|---|---|---|---|---|---|---|"]
    for r in R.get("situations", []):
        if r.get("error") or not r.get("during"):
            L.append(f"| {r['id']} {r['title']} | error: {r.get('error')} | | | | | |")
            continue
        e = r["expected"]
        exp = (f"{e['decision']} / {e['strategy']}" + (f"; fail {', '.join(e['must_fail'])}" if e["must_fail"] else "")
               + (f"; warn {', '.join(e['must_warn'])}" if e["must_warn"] else "")
               + ("; no failing check" if e.get("no_failures") else ""))
        vr, vw = r["verdict_running_stack"], r["verdict_working_tree"]
        vx = r.get("verdict_running_stack_without_backup_checks") or {}
        run_cell = "yes" if vr["correct"] else ("no: " + "; ".join(vr["reasons"]) + (
            " (correct apart from the backup checks it cannot evaluate)" if vx.get("correct") else ""))
        L.append(f"| **{r['id']}** {r['title']} | {real_cell(r['id'], r)} | {exp} | {drit_cell(r['during']['running_stack'])} | "
                 f"{run_cell} | {drit_cell(r['during']['working_tree'])} | "
                 f"{'yes' if vw['correct'] else 'no: ' + '; '.join(vw['reasons'])} |")
    L += ["", "Why each expectation:", ""]
    for r in R.get("situations", []):
        L.append(f"- **{r['id']}**: {r['expected']['why']}. Injection: {(r.get('injection') or {}).get('action')}. "
                 f"Healed by: {(r.get('heal') or {}).get('action')}; after healing the working-tree decision was "
                 f"{((r.get('after_heal') or {}).get('working_tree') or {}).get('final_decision')}.")
    s2 = next((r for r in R.get("situations", []) if r["id"] == "S2"), None)
    if s2 and (s2.get("effect") or {}).get("lag_samples"):
        L += ["", "S2 replication lag building up under real writes (samples every 5 s after the block):", "",
              "| t after block (s) | bytes behind | replica's last replayed commit (s ago) | primary WAL senders | replica WAL receiver | issues acknowledged |",
              "|---|---|---|---|---|---|"]
        for s in s2["effect"]["lag_samples"]:
            L.append(f"| {fmt(s['t_s'], 1)} | {fmt(s['bytes_behind'])} | {fmt(s['replica_last_replay_age_s'], 1)} | "
                     f"{', '.join(s['primary_wal_senders']) or 'none'} | {s['replica_wal_receiver'] or 'none'} | {s['issues_acked_so_far']} |")
    r4 = R.get("r4") or {}
    if r4.get("trials"):
        L += ["", "## R4: real application failover", "",
              "Each trial starts from a fresh deployment (compose down -v / up, seeded through Gitea, one dump, one "
              "repository copy). One writer creates issues through the entry point as fast as Gitea answers (one request at a "
              "time). Then: `docker kill -s KILL` of the primary PostgreSQL, detection by TCP+SSLRequest probes (0.5 s, "
              "3 failures), fence (`docker kill` of the primary Gitea), `pg_promote()` on the replica, `docker start` of the "
              "recovery Gitea, wait for its /api/healthz, switch the Caddy upstream. Lost = acknowledged (HTTP 201) issue "
              "creations absent from the promoted database afterwards. RTO is measured from the moment the kill command "
              "was issued to the first successful request that was SENT after the kill command returned (the old primary "
              "can still commit until then). RPO span = ack time of the last lost write minus ack time of the last "
              "surviving write before the first lost one (0 when nothing is lost).", "",
              "| trial | RTO write (s) | RTO read (s) | detect (s) | promote (s) | recovery Gitea start (s) | switched at (s) | acknowledged | lost | acked-but-500 present | RPO span (s) | write latency before fault (s) | VM load 1m / swap used (MiB) | predicted RTO / RPO (min), running stack | predicted RTO / RPO (min), working tree |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for t in r4["trials"]:
            if not t.get("ok"):
                L.append(f"| {t['trial']} | error: {t.get('error')} | | | | | | | | | | | | | |")
                continue
            ps, pw = t["predicted"]["running_stack"], t["predicted"]["working_tree"]
            vm = t.get("vm_at_start") or {}
            L.append(f"| {t['trial']} | {fmt(t['rto_entry_write_s'])} | {fmt(t['rto_entry_read_s'])} | {fmt(t['detect_s'])} | "
                     f"{fmt(t['promote_s'])} | {fmt(t['recovery_gitea_start_s'])} | {fmt(t['switch_done_s'])} | "
                     f"{t['writes_acknowledged']} | {t['acknowledged_lost']} | {t.get('present_but_not_acknowledged')} | "
                     f"{fmt(t['rpo_s'])} | {fmt(t.get('write_latency_s_before_fault'), 3)} | "
                     f"{fmt(vm.get('loadavg_1m'))} / {fmt(vm.get('swap_used_mib'))} | "
                     f"{fmt(ps.get('rto_min'))} / {fmt(ps.get('rpo_min'))} ({ps.get('selected')}) | "
                     f"{fmt(pw.get('rto_min'))} / {fmt(pw.get('rpo_min'))} ({pw.get('selected')}) |")
        L += ["", "| metric (measured) | n | median | p95 | min | max |", "|---|---|---|---|---|---|"]
        for k, label in R4_METRICS:
            s = (r4.get("summary") or {}).get(k) or {}
            L.append(f"| {label} | {s.get('n')} | {fmt(s.get('median'))} | {fmt(s.get('p95'))} | {fmt(s.get('min'))} | {fmt(s.get('max'))} |")
        cmp_ = r4.get("comparison") or {}
        L += ["", "Predicted vs measured (warm standby, the strategy DRIT selected before each trial):", "",
              "| quantity | predicted by DRIT | measured (median of trials) | measured range |", "|---|---|---|---|",
              f"| RTO | {cmp_.get('predicted_rto')} | {cmp_.get('measured_rto')} | {cmp_.get('measured_rto_range')} |",
              f"| RPO | {cmp_.get('predicted_rpo')} | {cmp_.get('measured_rpo')} | {cmp_.get('measured_rpo_range')} |", "",
              cmp_.get("note", "")]
    sup = R.get("r4_superseded")
    if sup:
        L += ["", f"An earlier R4 run is kept in `results.json` (`r4_superseded`) but not used: {sup['reason']}"]
    fin = R.get("final") or {}
    if fin:
        L += ["", "## Final state", "", f"Fresh healthy deployment left running, collected once at {fin.get('at')}: "
              f"running stack {drit_cell(fin.get('running_stack') or {})}; working tree {drit_cell(fin.get('working_tree') or {})}."]
    b = R.get("banking_api") or {}
    if b:
        L += ["", "## Other applications (not modified)", "",
              f"Banking API (app 1) before: {b['before']['readiness_status']} {b['before']['readiness_score']}, "
              f"{b['before']['final_decision']}, definition {b['before']['definition_sha256'][:16]}; after: "
              f"{b['after']['readiness_status']} {b['after']['readiness_score']}, {b['after']['final_decision']}, definition "
              f"{b['after']['definition_sha256'][:16]}. Definition unchanged: {b['definition_unchanged']}.", "",
              "| id | name | readiness | decision | strategy | last run trigger |", "|---|---|---|---|---|---|"]
        for a in R.get("apps_after") or []:
            L.append(f"| {a['id']} | {a['name']} | {a.get('readiness_score')} {a.get('readiness_status')} | "
                     f"{a.get('final_decision')} | {a.get('selected_strategy')} | {a.get('trigger')} |")
    L += ["", "## Limitations", ""] + [f"- {x}" for x in LIMITATIONS]
    return "\n".join(L) + "\n"


LIMITATIONS = [
    "One PC, one Docker engine: the two \"sites\" are containers on one bridge network and one disk. Network separation "
    "exists only where tc netem creates it (S2). Shared fate of the host is not tested.",
    "The running DRIT stack predates the `external_backup` attribute, so its backup checks report \"no recovery point\" "
    "for this application in every situation. The working-tree column shows the engine after the change; rebuild the "
    "stack (`docker compose up -d --build`) to get it in the dashboard.",
    "DRIT's provider field only accepts aws/azure; the application uses `aws` as a placeholder with regions named "
    "local-docker-site-primary / -recovery.",
    "DRIT validates the recovery side. Primary outages (S3, S4) and a misrouted entry point (S5a) are recorded as "
    "primary-side attributes, but no DRIT check fails on them; DRIT is not an availability monitor.",
    "When the primary database is unreachable, the collector keeps replication 'healthy' only if the replica has replayed "
    "at least the last primary WAL position it saw, and reports the lag measured then. Without an earlier observation "
    "it reports 'unknown', which DRIT treats as broken.",
    "The recovery Gitea is a cold standby; 'healthy' for a stopped container means 'created, image present, not failed'. "
    "Repository files are copied every 60 s by cp -a (deletions not propagated); R4 counts issues (database rows) only.",
    "Predicted RTO/RPO come from DRIT's default strategy parameters, not from calibration on this machine. The write load "
    "is one sequential client, far below a production load.",
    "Backups and the restore sandbox live on the same Docker host as the primary (shared fate).",
]


PRIOR: dict | None = None  # --merge: results.json of an earlier run, parts not re-run are kept
ONLY: set = set()


def write_reports(R: dict):
    out = dict(R)
    if PRIOR:
        new = {s["id"]: s for s in R.get("situations") or []}
        old = [s for s in PRIOR.get("situations") or []]
        merged = [new.pop(s["id"], s) for s in old] + list(new.values())
        order = ["S0", "S1a", "S1b", "S2", "S3", "S4", "S5a", "S5b"]
        out["situations"] = sorted(merged, key=lambda s: order.index(s["id"]) if s["id"] in order else 99)
        if "R4" not in ONLY and PRIOR.get("r4"):
            out["r4"] = PRIOR["r4"]
        elif PRIOR.get("r4") and not PRIOR.get("r4_superseded"):
            keep = ("trial", "ok", "fault_at_utc", "kill_cmd_s", "rto_entry_write_s", "rto_entry_read_s", "detect_s",
                    "promote_s", "recovery_gitea_start_s", "switch_done_s", "writes_acknowledged", "acknowledged_lost",
                    "rpo_s", "write_rate_per_s_before_fault")
            out["r4_superseded"] = {
                "reason": "first R4 run; its RTO counted requests sent after the kill command STARTED, so a write the old "
                          "primary still committed during the ~0.1-0.9 s the kill took could end the outage (trials 1 and 3 "
                          "show 0.12 s and 0.30 s). Rerun with the boundary at the kill command's return. Kept for the record.",
                "trials": [{k: t.get(k) for k in keep} for t in PRIOR["r4"].get("trials", [])]}
        elif PRIOR.get("r4_superseded"):
            out["r4_superseded"] = PRIOR["r4_superseded"]
        out["merged_from_earlier_run"] = {"earlier_started_at": PRIOR.get("started_at"), "re_run": sorted(ONLY)}
    (HERE / "results.json").write_text(json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8")
    (HERE / "results.md").write_text(render_md(out), encoding="utf-8")
    log("wrote results.json and results.md")


def predicted_of(res: dict) -> dict:
    if not res or res.get("error"):
        return {}
    ws = next((s for s in res["strategies"] if s["type"] == "warm_standby"), {})
    return {"selected": res["selected_strategy"], "rto_min": ws.get("predicted_rto_min"), "rpo_min": ws.get("predicted_rpo_min"),
            "feasible": ws.get("feasible"), "decision": res["final_decision"]}


def r4_comparison(trials: list[dict]) -> dict:
    ok = [t for t in trials if t.get("ok")]
    if not ok:
        return {}
    pr = [t["predicted"]["running_stack"].get("rto_min") for t in ok]
    pp = [t["predicted"]["running_stack"].get("rpo_min") for t in ok]
    rto = summarize([t["rto_entry_write_s"] for t in ok])
    rpo_s = summarize([t["rpo_s"] for t in ok])
    rpo_n = summarize([t["rpo_issues"] for t in ok])
    return {"predicted_rto": f"{fmt(min(pr))}-{fmt(max(pr))} min" if min(pr) != max(pr) else f"{fmt(pr[0])} min",
            "predicted_rpo": (f"{fmt(min(pp))}-{fmt(max(pp))} min" if min(pp) != max(pp) else f"{fmt(pp[0])} min")
            + " (the replica lag the collector measured just before the crash)",
            "measured_rto": f"{fmt(rto['median'])} s ({fmt(rto['median'] / 60 if rto['median'] else None)} min)",
            "measured_rto_range": f"{fmt(rto['min'])}-{fmt(rto['max'])} s",
            "measured_rpo": f"{fmt(rpo_n['median'], 0)} lost issues, {fmt(rpo_s['median'])} s",
            "measured_rpo_range": f"{fmt(rpo_n['min'], 0)}-{fmt(rpo_n['max'], 0)} issues, {fmt(rpo_s['min'])}-{fmt(rpo_s['max'])} s",
            "note": "Predicted values are DRIT's model (default warm-standby step durations: scale 8 + promote 1 + verify 1.5 + "
                    "cutover 1.5 min, times the latency factor); measured values are wall-clock times of the real failover "
                    "on this PC, including a failover manager that acts immediately (no human approval)."}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--r4-trials", type=int, default=5)
    ap.add_argument("--only", default=None, help="comma list of S0,S1a,S1b,S2,S3,S4,S5a,S5b,R4")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--merge", action="store_true", help="keep the situations / R4 of results.json that are not re-run")
    a = ap.parse_args()
    if a.report_only:
        R = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        (HERE / "results.md").write_text(render_md(R), encoding="utf-8")
        return 0
    only = set((a.only or "S0,S1b,S1a,S2,S3,S4,S5a,S5b,R4").split(","))
    global PRIOR, ONLY
    ONLY = only
    if a.merge and (HERE / "results.json").exists():
        PRIOR = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    R: dict = {"started_at": now_iso(), "safety": "manages only compose project drit-live and drit-live-netem-* sidecars"}
    ev = Evaluator()
    ev.drit.login()
    R["banking_before"] = apps_snapshot()
    R["environment"] = environment(ev)
    try:
        deploy_fresh("setup")
        token, R["seed"] = seed()
        R["setup_backup"] = take_backup_now()
        R["setup_repo_copy"] = wait_repo_copy()
        sit = Situations(ev, token)
        order = [("S0", sit.s0), ("S1b", sit.s1b), ("S1a", sit.s1a), ("S2", sit.s2), ("S3", sit.s3), ("S4", sit.s4),
                 ("S5a", sit.s5a), ("S5b", sit.s5b)]
        for sid, fn in order:
            if sid in only:
                fn()
                R["situations"], R["app_id"] = sit.rows, sit.app_id
                write_reports(R)
        R["situations"] = sit.rows
        R["app_id"] = sit.app_id
        if "R4" in only:
            trials = []
            for i in range(1, a.r4_trials + 1):
                try:
                    t = r4_trial(ev, i)
                except Exception as e:  # noqa: BLE001
                    t = {"trial": i, "ok": False, "error": f"{type(e).__name__}: {e}"}
                    log(f"R4 trial {i} ERROR {t['error']}")
                if t.get("prediction"):
                    t["predicted"] = {"running_stack": predicted_of(t["prediction"]["running_stack"]),
                                      "working_tree": predicted_of(t["prediction"]["working_tree"])}
                trials.append(t)
                R["r4"] = {"trials": trials}
                write_reports(R)
            ok = [t for t in trials if t.get("ok")]
            R["r4"] = {"trials": trials, "summary": {k: summarize([t.get(k) for t in ok]) for k, _ in R4_METRICS},
                       "comparison": r4_comparison(trials)}
    finally:
        try:
            deploy_fresh("final")
            ev.reset_memory()
            token, R["final_seed"] = seed()
            R["final_backup"] = take_backup_now()
            R["final_repo_copy"] = wait_repo_copy()
            fin = ev.collect_validate("live harness final (healthy)")
            R["final"] = {"at": fin["at"], "real": fin["real"], "running_stack": fin["running_stack"],
                          "working_tree": fin["working_tree"], "app_id": fin["app_id"]}
            R["app_id"] = fin["app_id"]
        except Exception as e:  # noqa: BLE001
            R["final_error"] = f"{type(e).__name__}: {e}"
            log(f"FINAL ERROR {R['final_error']}")
        remove_sidecars()
        leave_net()
        R["live_app_containers_at_end"] = docker("ps", "-a", "--filter", "label=com.docker.compose.project=drit-live",
                                                 "--format", "{{.Names}} {{.Status}}", check=False).splitlines()
        after = apps_snapshot()
        b0, b1 = R["banking_before"]["app1"], after["app1"]
        R["banking_api"] = {"before": b0, "after": b1, "definition_unchanged": b0["definition_sha256"] == b1["definition_sha256"],
                            "name_unchanged": b0["name"] == b1["name"]}
        R["apps_after"] = after["apps"]
        R["leftover_sidecars"] = [n for n in docker("ps", "-a", "--format", "{{.Names}}", check=False).split()
                                  if n.startswith("drit-live-netem-")]
        R["finished_at"] = now_iso()
        write_reports(R)
    return 0


if __name__ == "__main__":
    sys.exit(main())
