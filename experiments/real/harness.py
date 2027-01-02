#!/usr/bin/env python3
"""DRIT real-measurement harness (experiments/real).

Runs inside the drit-real-runner container (see compose.yaml) and drives the host Docker engine through the mounted
socket. It creates only containers, volumes and one network named drit-real-*, and removes them at the end.

  R1  PostgreSQL 16 primary + asynchronous streaming replica; crash the primary (docker kill -s KILL), promote the
      replica, reconnect the load generator. Measures RTO_db (with phases) and RPO (acknowledged-but-lost commits).
  R2  R1 under real faults: tc netem delay 100 ms, tc netem loss 5 % (replica interface; and the same on the
      primary->replica direction), and docker pause of the primary (hang instead of crash).
  R3  pg_dump -Fc / pg_restore at ~100 MB and ~1 GB (pgbench -i), 3 timed restores per size.

Usage (from the repository root):
  docker compose -f experiments/real/compose.yaml run --rm --build runner                 # full run
  docker compose -f experiments/real/compose.yaml run --rm --build runner python harness.py --quick
  docker compose -f experiments/real/compose.yaml run --rm runner python harness.py --report-only
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import os
import re
import shutil
import signal
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
MODEL = Path("/model")
RAW = HERE / "raw"
SCRATCH = Path("/tmp/drit-real")
PG_IMAGE = "postgres:16"
RUNNER_IMAGE = "drit-real-runner:latest"
NET = "drit-real-net"
PRIMARY, REPLICA = "drit-real-pg-primary", "drit-real-pg-replica"
VOL_P, VOL_R = "drit-real-vol-primary", "drit-real-vol-replica"
R3_PG, VOL_R3, VOL_R3DUMP = "drit-real-r3-pg", "drit-real-vol-r3", "drit-real-vol-r3dump"
OWN_CONTAINER_PREFIXES = ("drit-real-pg-", "drit-real-netem-", "drit-real-r3-")
OWN_VOLUME_PREFIX = "drit-real-vol-"
# the running DRIT stack; the harness refuses to touch anything with these names
FORBIDDEN = ("drit-postgres-1", "drit-api-1", "drit-worker-1", "drit-beat-1", "drit-redis-1")

# failure detector used by the harness's "failover manager" (same for every condition)
PROBE_INTERVAL_S, PROBE_TIMEOUT_S, PROBE_THRESHOLD = 0.5, 1.0, 3
WARMUP_S, LAG_SAMPLE_S, LAG_SAMPLE_EVERY_S, POST_FAILOVER_S = 10.0, 5.0, 0.25, 2.0
LOAD_RATE_TPS = 500.0

CONDITIONS = {
    "crash": {"experiment": "R1", "fault": "kill", "netem": None, "bidir": False,
              "description": "docker kill -s KILL of the primary (no network fault)"},
    "delay100_replica_egress": {"experiment": "R2a", "fault": "kill", "netem": "delay 100ms", "bidir": False,
                                "description": "tc netem delay 100ms on the replica's eth0 (egress: replica -> primary/clients), then crash"},
    "delay100_both_directions": {"experiment": "R2a", "fault": "kill", "netem": "delay 100ms", "bidir": True,
                                 "description": "delay 100ms on the replica's eth0 egress AND on primary eth0 egress to the replica IP "
                                                "(ingress shaping via ifb is not available in this kernel), then crash"},
    "loss5_replica_egress": {"experiment": "R2b", "fault": "kill", "netem": "loss 5%", "bidir": False,
                             "description": "tc netem loss 5% on the replica's eth0 (egress), then crash"},
    "loss5_both_directions": {"experiment": "R2b", "fault": "kill", "netem": "loss 5%", "bidir": True,
                              "description": "loss 5% on the replica's eth0 egress AND on primary eth0 egress to the replica IP, then crash"},
    "pause": {"experiment": "R2c", "fault": "pause", "netem": None, "bidir": False,
              "description": "docker pause of the primary (hang: all its processes frozen, container still up); "
                             "detected by the probe timeout, fenced with docker kill, then the replica is promoted"},
}


def log(msg: str):
    print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ------------------------------------------------------------------ docker helpers


def docker(*args, check=True, timeout=900) -> str:
    for a in args:
        if any(f in str(a) for f in FORBIDDEN):
            raise RuntimeError(f"refusing to run a docker command that names the DRIT stack: {args}")
    r = subprocess.run(["docker", *map(str, args)], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"docker {' '.join(map(str, args))} failed (rc={r.returncode}): {r.stderr.strip()[:800]}")
    return r.stdout.strip()


def self_container() -> str:
    cid = socket.gethostname()
    docker("inspect", cid)  # raises if the harness is not running in a container
    return cid


def ip_of(name: str) -> str:
    return docker("inspect", "-f", '{{(index .NetworkSettings.Networks "%s").IPAddress}}' % NET, name)


def remove_trial_containers():
    names = docker("ps", "-a", "--format", "{{.Names}}", check=False).split()
    for n in names:
        if n.startswith(OWN_CONTAINER_PREFIXES):
            docker("rm", "-f", "-v", n, check=False)


def remove_volumes(*names):
    for v in names:
        docker("volume", "rm", "-f", v, check=False)


def cleanup_all(me: str | None):
    remove_trial_containers()
    vols = docker("volume", "ls", "--format", "{{.Name}}", check=False).split()
    remove_volumes(*[v for v in vols if v.startswith(OWN_VOLUME_PREFIX)])
    if NET in docker("network", "ls", "--format", "{{.Name}}", check=False).split():
        if me:
            docker("network", "disconnect", "-f", NET, me, check=False)
        docker("network", "rm", NET, check=False)


def leftovers() -> dict:
    c = [n for n in docker("ps", "-a", "--format", "{{.Names}}", check=False).split() if n.startswith(OWN_CONTAINER_PREFIXES)]
    v = [n for n in docker("volume", "ls", "--format", "{{.Name}}", check=False).split() if n.startswith(OWN_VOLUME_PREFIX)]
    n = [x for x in docker("network", "ls", "--format", "{{.Name}}", check=False).split() if x.startswith("drit-real")]
    return {"containers": c, "volumes": v, "networks": n}


# ------------------------------------------------------------------ postgres helpers


def probe(ip: str, timeout: float) -> bool:
    """TCP connect + SSLRequest; healthy iff the postmaster answers. Same probe as the load generator."""
    try:
        with socket.create_connection((ip, 5432), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(struct.pack("!II", 8, 80877103))
            return s.recv(1) in (b"N", b"S")
    except OSError:
        return False


def connect(ip: str, db="postgres", timeout=5):
    return psycopg.connect(host=ip, port=5432, user="postgres", dbname=db, connect_timeout=timeout, autocommit=True,
                           application_name="drit-real-harness")


def wait_sql(ip: str, deadline_s=90, db="postgres"):
    t_end = time.time() + deadline_s
    last = None
    while time.time() < t_end:
        try:
            with connect(ip, db, 2) as c:
                c.execute("SELECT 1")
                return
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.2)
    raise RuntimeError(f"postgres at {ip} not ready after {deadline_s}s: {last!r}")


def lsn(s: str | None) -> int | None:
    if not s:
        return None
    hi, lo = s.split("/")
    return (int(hi, 16) << 32) + int(lo, 16)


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
        return {"n": 0, "median": None, "p95": None, "min": None, "max": None, "mean": None}
    return {"n": len(v), "median": quantile(v, 0.5), "p95": quantile(v, 0.95), "min": min(v), "max": max(v),
            "mean": statistics.fmean(v)}


# ------------------------------------------------------------------ failure detector


class Detector(threading.Thread):
    """Health probe of the primary: every PROBE_INTERVAL_S, timeout PROBE_TIMEOUT_S; primary declared failed after
    PROBE_THRESHOLD consecutive failed probes."""

    def __init__(self, ip: str):
        super().__init__(daemon=True)
        self.ip, self.stop_flag, self.detected_at, self.log, self.false_alarms = ip, False, None, [], 0
        self.armed_at = None  # set at fault time; failures before that are counted as false alarms

    def run(self):
        consec = 0
        while not self.stop_flag:
            t0 = time.time()
            ok = probe(self.ip, PROBE_TIMEOUT_S)
            t1 = time.time()
            self.log.append((round(t0, 6), round(t1, 6), ok))
            if ok:
                consec = 0
            else:
                consec += 1
                if self.armed_at is None or t1 < self.armed_at:
                    self.false_alarms += 1
                elif consec >= PROBE_THRESHOLD and self.detected_at is None:
                    self.detected_at = t1
            time.sleep(max(0.0, PROBE_INTERVAL_S - (t1 - t0)))


# ------------------------------------------------------------------ R1 / R2 failover trial


def start_pair(rec: dict):
    remove_trial_containers()
    remove_volumes(VOL_P, VOL_R)
    docker("volume", "create", VOL_P)
    docker("volume", "create", VOL_R)
    docker("run", "-d", "--name", PRIMARY, "--network", NET, "-v", f"{VOL_P}:/var/lib/postgresql/data",
           "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "--shm-size", "256m", PG_IMAGE,
           "postgres", "-c", "wal_level=replica", "-c", "max_wal_senders=10", "-c", "wal_keep_size=256MB")
    pip_ = ip_of(PRIMARY)
    wait_sql(pip_)
    docker("exec", PRIMARY, "sh", "-c", 'echo "host replication all all trust" >> "$PGDATA/pg_hba.conf"')
    with connect(pip_) as c:
        c.execute("SELECT pg_reload_conf()")
        c.execute("CREATE TABLE ledger (id bigserial PRIMARY KEY, n bigint NOT NULL UNIQUE, client_ts double precision NOT NULL,"
                  " server_ts timestamptz NOT NULL DEFAULT clock_timestamp(), payload text NOT NULL)")
        rec["postgres_version"] = c.execute("SELECT version()").fetchone()[0]
        rec["primary_settings"] = dict(c.execute(
            "SELECT name, setting FROM pg_settings WHERE name IN ('synchronous_commit','synchronous_standby_names',"
            "'wal_level','fsync','full_page_writes','wal_sync_method','shared_buffers','max_wal_size')").fetchall())
    script = ('set -e; until pg_isready -q -h "$PRIMARY_IP"; do sleep 0.2; done; '
              'pg_basebackup -h "$PRIMARY_IP" -U postgres -D "$PGDATA" -X stream -R -c fast; exec postgres -D "$PGDATA"')
    docker("run", "-d", "--name", REPLICA, "--network", NET, "-v", f"{VOL_R}:/var/lib/postgresql/data",
           "-e", "PGDATA=/var/lib/postgresql/data/pgdata", "-e", f"PRIMARY_IP={pip_}", "--user", "postgres",
           "--shm-size", "256m", "--entrypoint", "sh", PG_IMAGE, "-c", script)
    rip = ip_of(REPLICA)
    wait_sql(rip)
    t_end = time.time() + 60
    while time.time() < t_end:
        with connect(pip_) as c:
            row = c.execute("SELECT state, sync_state FROM pg_stat_replication").fetchone()
        if row and row[0] == "streaming":
            rec["replication"] = {"state": row[0], "sync_state": row[1]}
            break
        time.sleep(0.2)
    else:
        raise RuntimeError("replica never reached streaming state")
    with connect(rip) as c:
        assert c.execute("SELECT pg_is_in_recovery()").fetchone()[0] is True
    return pip_, rip


def sidecar(target: str, cmd: str, name: str) -> str:
    return docker("run", "--rm", "--name", name, "--network", f"container:{target}", "--cap-add", "NET_ADMIN",
                  RUNNER_IMAGE, "sh", "-c", cmd)


RTT_CODE = ("import socket,sys,time,statistics as s\n"
            "ip=sys.argv[1];r=[]\n"
            "for i in range(7):\n"
            "  t=time.perf_counter();c=socket.create_connection((ip,5432),timeout=5);r.append((time.perf_counter()-t)*1000);c.close();time.sleep(0.05)\n"
            "print(round(s.median(r),2))\n")


def rtt_ms(from_container: str | None, ip: str) -> float | None:
    """Median TCP connect time (SYN -> SYN/ACK) to ip:5432, from a container's network namespace or from the runner."""
    try:
        if from_container is None:
            out = subprocess.run([sys.executable, "-c", RTT_CODE, ip], capture_output=True, text=True, timeout=60).stdout
        else:
            out = docker("run", "--rm", "--name", "drit-real-netem-rtt", "--network", f"container:{from_container}",
                         RUNNER_IMAGE, "python", "-c", RTT_CODE, ip, timeout=120)
        return float(out.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return None


def apply_netem(cond: dict, pip_: str, rip: str) -> dict:
    out = {"replica_eth0": sidecar(REPLICA, f"tc qdisc add dev eth0 root netem {cond['netem']} && tc qdisc show dev eth0",
                                   "drit-real-netem-replica")}
    if cond["bidir"]:
        out["primary_eth0"] = sidecar(
            PRIMARY, "tc qdisc add dev eth0 root handle 1: prio && "
                     f"tc qdisc add dev eth0 parent 1:3 handle 30: netem {cond['netem']} && "
                     f"tc filter add dev eth0 protocol ip parent 1:0 prio 1 u32 match ip dst {rip}/32 flowid 1:3 && "
                     "tc qdisc show dev eth0 && tc filter show dev eth0", "drit-real-netem-primary")
    return out


def netem_stats(cond: dict) -> dict:
    out = {"replica_eth0": sidecar(REPLICA, "tc -s qdisc show dev eth0", "drit-real-netem-stats-r")}
    if cond["bidir"]:
        out["primary_eth0"] = sidecar(PRIMARY, "tc -s qdisc show dev eth0", "drit-real-netem-stats-p")
    return out


def sample_lag(pc, rc, pip_rec: list):
    t = time.time()
    prow = pc.execute(
        "SELECT pg_current_wal_lsn()::text, sent_lsn::text, flush_lsn::text, replay_lsn::text, "
        "EXTRACT(epoch FROM write_lag), EXTRACT(epoch FROM flush_lag), EXTRACT(epoch FROM replay_lag), state "
        "FROM pg_stat_replication LIMIT 1").fetchone()
    rrow = rc.execute(
        "SELECT EXTRACT(epoch FROM clock_timestamp() - pg_last_xact_replay_timestamp()), "
        "pg_last_wal_receive_lsn()::text, pg_last_wal_replay_lsn()::text").fetchone()
    cur = lsn(prow[0]) if prow else None
    s = {"t": round(t, 6)}
    if prow:
        s.update({"primary_lsn": prow[0], "bytes_not_sent": cur - lsn(prow[1]) if prow[1] else None,
                  "bytes_not_flushed_on_replica": cur - lsn(prow[2]) if prow[2] else None,
                  "bytes_not_replayed_pg_stat_replication": cur - lsn(prow[3]) if prow[3] else None,
                  "write_lag_s": float(prow[4]) if prow[4] is not None else None,
                  "flush_lag_s": float(prow[5]) if prow[5] is not None else None,
                  "replay_lag_s": float(prow[6]) if prow[6] is not None else None, "state": prow[7]})
    if rrow:
        s.update({"replica_replay_delay_s": float(rrow[0]) if rrow[0] is not None else None,
                  "replica_receive_lsn": rrow[1], "replica_replay_lsn": rrow[2],
                  "bytes_primary_minus_replica_replay": (cur - lsn(rrow[2])) if (cur and rrow[2]) else None})
    pip_rec.append(s)


def read_acks(path: Path):
    out = []
    if path.exists():
        for line in path.read_text().splitlines():
            p = line.split(",")
            if len(p) == 4:
                out.append((int(p[0]), float(p[1]), float(p[2]), p[3]))
    return out


def read_events(path: Path):
    out = []
    if path.exists():
        for line in path.read_text().splitlines():
            p = line.split(",", 3)
            if len(p) >= 3:
                out.append({"t": float(p[0]), "kind": p[1], "ip": p[2], "detail": p[3] if len(p) > 3 else ""})
    return out


def failover_trial(cname: str, idx: int) -> dict:
    cond = CONDITIONS[cname]
    tid = f"{cname}_t{idx:02d}"
    rec = {"trial_id": tid, "condition": cname, "experiment": cond["experiment"], "ok": False, "error": None,
           "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    SCRATCH.mkdir(parents=True, exist_ok=True)
    acks_p, ev_p, ep_p = SCRATCH / f"{tid}_acks.csv", SCRATCH / f"{tid}_events.csv", SCRATCH / f"{tid}_endpoint"
    lg = det = None
    try:
        pip_, rip = start_pair(rec)
        rec["ips"] = {"primary": pip_, "replica": rip}
        rec["rtt_ms_before_netem"] = {"runner_to_replica": rtt_ms(None, rip), "primary_to_replica": rtt_ms(PRIMARY, rip)}
        if cond["netem"]:
            rec["netem_applied"] = apply_netem(cond, pip_, rip)
            rec["rtt_ms_after_netem"] = {"runner_to_replica": rtt_ms(None, rip), "primary_to_replica": rtt_ms(PRIMARY, rip)}
        ep_p.write_text(pip_)
        lg = subprocess.Popen([sys.executable, "-u", str(HERE / "loadgen.py"), "--endpoint-file", str(ep_p),
                               "--acks", str(acks_p), "--events", str(ev_p), "--rate", str(LOAD_RATE_TPS)])
        det = Detector(pip_)
        det.start()
        t_load = time.time()
        time.sleep(WARMUP_S - LAG_SAMPLE_S)
        lag = []
        with connect(pip_) as pc, connect(rip) as rc:
            while time.time() < t_load + WARMUP_S:
                sample_lag(pc, rc, lag)
                time.sleep(LAG_SAMPLE_EVERY_S)
        rec["lag_samples"] = lag
        if cond["netem"]:
            rec["netem_stats_before_fault"] = netem_stats(cond)
        # ---- fault
        det.armed_at = time.time()
        t_fault = time.time()
        docker("kill", "-s", "KILL", PRIMARY) if cond["fault"] == "kill" else docker("pause", PRIMARY)
        t_fault_ret = time.time()
        while det.detected_at is None and time.time() < t_fault + 60:
            time.sleep(0.005)
        if det.detected_at is None:
            raise RuntimeError("failure not detected within 60 s")
        t_detect = det.detected_at
        # ---- fence (STONITH): the old primary must not come back as a second writer
        if cond["fault"] == "pause":
            docker("kill", "-s", "KILL", PRIMARY)
        t_fenced = time.time()
        # ---- promote: run on the replica host itself (unix socket), timestamps from the replica's clock_timestamp()
        # (same VM clock as the runner), so a netem-delayed replica link does not distort the promotion time
        t_promote_call = time.time()
        out = docker("exec", REPLICA, "psql", "-U", "postgres", "-Atq",
                     "-c", "SELECT extract(epoch FROM clock_timestamp())",
                     "-c", "SELECT pg_promote(wait => false)",
                     "-c", "DO $$ BEGIN WHILE pg_is_in_recovery() LOOP PERFORM pg_sleep(0.002); END LOOP; END $$",
                     "-c", "SELECT extract(epoch FROM clock_timestamp())", timeout=180)
        vals = [x for x in out.splitlines() if x.strip()]
        t_prom_start, t_promoted = float(vals[0]), float(vals[-1])
        t_promote_ret = time.time()
        # ---- cutover: clients are pointed at the new primary (a file write here; DNS/VIP in a real system)
        tmp = ep_p.with_suffix(".tmp")
        tmp.write_text(rip)
        os.replace(tmp, ep_p)
        t_cutover = time.time()
        t_first = None
        while time.time() < t_cutover + 60:
            for a in read_acks(acks_p)[-50:]:
                if a[3] == rip:
                    t_first = a[2]
                    break
            if t_first:
                break
            time.sleep(0.02)
        if t_first is None:
            raise RuntimeError("no write succeeded on the promoted replica within 60 s of cutover")
        # exact first write: scan the whole file
        t_first = min(a[2] for a in read_acks(acks_p) if a[3] == rip)
        time.sleep(POST_FAILOVER_S)
        lg.send_signal(signal.SIGTERM)
        lg.wait(timeout=30)
        det.stop_flag = True
        # ---- RPO
        acks = read_acks(acks_p)
        with connect(rip) as c:
            on_replica = {r[0] for r in c.execute("SELECT n FROM ledger").fetchall()}
        prim = [a for a in acks if a[3] == pip_]
        newp = [a for a in acks if a[3] == rip]
        lost = [a for a in prim if a[0] not in on_replica]
        surv = [a for a in prim if a[0] in on_replica]
        acked_n = {a[0] for a in acks}
        max_prim_n = max((a[0] for a in prim), default=0)
        min_new_n = min((a[0] for a in newp), default=None)
        unacked_durable = sorted(n for n in on_replica if n not in acked_n and (min_new_n is None or n < min_new_n))
        last_prim_ack = max(a[2] for a in prim)
        last_surv_ack = max((a[2] for a in surv), default=None)
        warm = [a for a in prim if t_load + 2 <= a[2] <= t_fault]
        events = read_events(ev_p)
        post_cut = [e for e in events if e["t"] >= t_cutover and e["kind"] != "stopped"]
        rec.update({
            "ok": True,
            "t": {"load_start": t_load, "fault": t_fault, "fault_cmd_returned": t_fault_ret, "detected": t_detect,
                  "fenced": t_fenced, "promote_call": t_promote_call, "promote_started_in_db": t_prom_start,
                  "promoted": t_promoted, "promote_cmd_returned": t_promote_ret, "cutover": t_cutover,
                  "first_write_new_primary": t_first, "last_ack_old_primary": last_prim_ack},
            "rto_db_s": t_first - t_fault,
            # the four phases add up to rto_db_s
            "phases_s": {"detection": t_detect - t_fault, "fence": t_fenced - t_detect,
                         "promotion": t_promoted - t_fenced, "cutover_and_reconnect": t_first - t_promoted},
            "promotion_in_db_s": t_promoted - t_prom_start,
            "fault_cmd_latency_s": t_fault_ret - t_fault,
            "client_outage_s": t_first - last_prim_ack,
            "achieved_rate_tps_before_fault": (len(warm) / (warm[-1][2] - warm[0][2])) if len(warm) > 1 else None,
            "acked_on_old_primary": len(prim), "acked_on_new_primary": len(newp),
            "rpo_tx": len(lost),
            "rpo_lost_n": [a[0] for a in lost][:5000],
            "rpo_lost_is_suffix": all(a[0] > max((s[0] for s in surv), default=0) for a in lost),
            "rpo_window_s": (last_prim_ack - last_surv_ack) if lost and last_surv_ack else 0.0,
            "rpo_lost_span_s": (lost[-1][2] - lost[0][2]) if lost else 0.0,
            "rpo_first_lost_ack_rel_fault_s": (lost[0][2] - t_fault) if lost else None,
            "last_ack_old_primary_rel_fault_s": last_prim_ack - t_fault,
            "unacked_but_durable_tx": len(unacked_durable),
            "max_n_attempted_on_old_primary": max_prim_n,
            "client_events_after_cutover": len(post_cut),
            "client_event_kinds": {k: sum(1 for e in events if e["kind"] == k) for k in sorted({e["kind"] for e in events})},
            "detector": {"probe_log_tail": det.log[-12:], "false_alarms_before_fault": det.false_alarms},
        })
        rec["lag_summary"] = {k: summarize([s.get(k) for s in lag]) for k in (
            "replica_replay_delay_s", "replay_lag_s", "flush_lag_s", "write_lag_s",
            "bytes_primary_minus_replica_replay", "bytes_not_replayed_pg_stat_replication", "bytes_not_sent")}
        rec["lag_last_before_fault"] = lag[-1] if lag else None
    except Exception as e:  # noqa: BLE001 - a failed trial is recorded, never dropped
        rec["error"] = f"{type(e).__name__}: {e}"
        log(f"  trial {tid} FAILED: {rec['error']}")
    finally:
        if lg and lg.poll() is None:
            lg.kill()
        if det:
            det.stop_flag = True
        RAW.mkdir(parents=True, exist_ok=True)
        for src, suffix in ((acks_p, "acks.csv"), (ev_p, "events.csv")):
            if src.exists():
                with open(src, "rb") as f, gzip.open(RAW / f"{tid}_{suffix}.gz", "wb") as g:
                    shutil.copyfileobj(f, g)
                src.unlink()
        remove_trial_containers()
        remove_volumes(VOL_P, VOL_R)
    if rec["ok"]:
        log(f"  {tid}: RTO_db={rec['rto_db_s']:.3f}s (detect {rec['phases_s']['detection']:.3f}, promote "
            f"{rec['phases_s']['promotion']:.3f}, reconnect {rec['phases_s']['cutover_and_reconnect']:.3f}) "
            f"RPO={rec['rpo_tx']} tx / {rec['rpo_window_s'] * 1000:.1f} ms, replay delay median "
            f"{(rec['lag_summary']['replica_replay_delay_s']['median'] or 0) * 1000:.1f} ms")
    return rec


FAILOVER_METRICS = [
    ("rto_db_s", "RTO_db: kill/pause -> first commit on promoted replica (s)", lambda r: r["rto_db_s"]),
    ("detection_s", "  detection (3 failed probes, 0.5 s interval, 1 s timeout) (s)", lambda r: r["phases_s"]["detection"]),
    ("fence_s", "  fence old primary (docker kill; pause only) (s)", lambda r: r["phases_s"]["fence"]),
    ("promotion_s", "  promotion: docker exec psql pg_promote() -> pg_is_in_recovery()=false (s)", lambda r: r["phases_s"]["promotion"]),
    ("reconnect_s", "  cutover + client reconnect + first commit (s)", lambda r: r["phases_s"]["cutover_and_reconnect"]),
    ("promotion_in_db_s", "promotion inside PostgreSQL only (clock_timestamp before pg_promote -> out of recovery) (s)",
     lambda r: r["promotion_in_db_s"]),
    ("client_outage_s", "client-observed write outage: last ack on old primary -> first ack on new (s)", lambda r: r["client_outage_s"]),
    ("rpo_tx", "RPO: acknowledged commits missing on promoted replica (tx)", lambda r: r["rpo_tx"]),
    ("rpo_window_ms", "RPO window: last acked on old primary - last surviving acked (ms)", lambda r: r["rpo_window_s"] * 1000),
    ("unacked_durable_tx", "in-flight commits present on replica but never acknowledged (tx)", lambda r: r["unacked_but_durable_tx"]),
    ("replay_delay_ms", "pre-fault replay delay on replica, median of samples: now() - pg_last_xact_replay_timestamp() (ms)",
     lambda r: _ms(r["lag_summary"]["replica_replay_delay_s"]["median"])),
    ("replay_delay_max_ms", "pre-fault replay delay on replica, max of samples (ms)",
     lambda r: _ms(r["lag_summary"]["replica_replay_delay_s"]["max"])),
    ("replay_lag_psr_ms", "pre-fault pg_stat_replication.replay_lag, median of samples (ms)",
     lambda r: _ms(r["lag_summary"]["replay_lag_s"]["median"])),
    ("byte_lag", "pre-fault byte lag: primary current LSN - replica replay LSN, median of samples (bytes)",
     lambda r: r["lag_summary"]["bytes_primary_minus_replica_replay"]["median"]),
    ("byte_lag_last", "byte lag, last sample before the fault (bytes)",
     lambda r: (r.get("lag_last_before_fault") or {}).get("bytes_primary_minus_replica_replay")),
    ("rate_tps", "achieved load before the fault (commits/s)", lambda r: r["achieved_rate_tps_before_fault"]),
]


def _ms(x):
    return None if x is None else x * 1000


def summarize_condition(trials: list[dict]) -> dict:
    ok = [t for t in trials if t["ok"]]
    s = {"trials_total": len(trials), "trials_ok": len(ok), "failed": [{"trial_id": t["trial_id"], "error": t["error"]}
                                                                      for t in trials if not t["ok"]]}
    for key, _, fn in FAILOVER_METRICS:
        s[key] = summarize([fn(t) for t in ok])
    s["rpo_lost_is_suffix_all"] = all(t["rpo_lost_is_suffix"] for t in ok) if ok else None
    s["client_events_after_cutover"] = summarize([t["client_events_after_cutover"] for t in ok])
    rtts = [(t.get("rtt_ms_after_netem") or t.get("rtt_ms_before_netem") or {}) for t in ok]
    s["rtt_runner_to_replica_ms"] = summarize([r.get("runner_to_replica") for r in rtts])
    s["rtt_primary_to_replica_ms"] = summarize([r.get("primary_to_replica") for r in rtts])
    return s


# ------------------------------------------------------------------ R3 restore


def r3_exec(sh: str, timeout=7200) -> str:
    return docker("exec", R3_PG, "sh", "-c", sh, timeout=timeout)


def timed(sh: str, timeout=7200) -> tuple[float, str]:
    out = r3_exec(f't0=$(date +%s%N); {sh}; rc=$?; t1=$(date +%s%N); echo "TIMING $rc $t0 $t1"', timeout)
    m = re.search(r"TIMING (\d+) (\d+) (\d+)", out)
    if not m or m.group(1) != "0":
        raise RuntimeError(f"command failed: {sh}\n{out[-800:]}")
    return (int(m.group(3)) - int(m.group(2))) / 1e9, out


def psql(sql: str, db="postgres") -> str:
    return r3_exec(f"psql -U postgres -d {db} -Atqc \"{sql}\"")


def run_r3(scales: list[int], trials: int) -> dict:
    out = {"sizes": [], "config": {"scales": scales, "trials": trials, "pg_restore_jobs": 1, "dump_format": "custom (-Fc), default compression"}}
    remove_volumes(VOL_R3, VOL_R3DUMP)
    docker("volume", "create", VOL_R3)
    docker("volume", "create", VOL_R3DUMP)
    try:
        docker("run", "-d", "--name", R3_PG, "--network", NET, "-v", f"{VOL_R3}:/var/lib/postgresql/data",
               "-v", f"{VOL_R3DUMP}:/dump", "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "--shm-size", "512m", PG_IMAGE)
        wait_sql(ip_of(R3_PG))
        out["postgres_settings"] = dict(line.split("|", 1) for line in psql(
            "SELECT name, setting FROM pg_settings WHERE name IN ('shared_buffers','maintenance_work_mem','max_wal_size',"
            "'fsync','synchronous_commit','wal_level','checkpoint_timeout')").splitlines())
        for scale in scales:
            free = int(r3_exec("df -B1 --output=avail /var/lib/postgresql/data | tail -1").strip())
            need = int(scale * 16e6 * 4 + 2e9)  # source + restored copy + dump + WAL headroom
            size = {"pgbench_scale": scale, "free_bytes_before": free, "trials": []}
            out["sizes"].append(size)
            if free < need:
                size["skipped"] = f"not enough free disk: {free} bytes free, about {need} needed"
                log(f"  R3 scale {scale}: SKIPPED ({size['skipped']})")
                continue
            db = f"src_s{scale}"
            r3_exec(f"dropdb -U postgres --if-exists {db}; createdb -U postgres {db}")
            size["build_s"], _ = timed(f"pgbench -U postgres -i -q -s {scale} {db} >/dev/null 2>&1")
            size["source_db_bytes"] = int(psql(f"SELECT pg_database_size('{db}')"))
            size["source_rows_accounts"] = int(psql("SELECT count(*) FROM pgbench_accounts", db))
            dump = f"/dump/{db}.dump"
            psql("CHECKPOINT")
            size["dump_s"], _ = timed(f"pg_dump -U postgres -Fc -f {dump} {db}")
            size["dump_bytes"] = int(r3_exec(f"stat -c %s {dump}").strip())
            log(f"  R3 scale {scale}: db {size['source_db_bytes'] / 2**20:.1f} MiB, dump {size['dump_bytes'] / 2**20:.1f} MiB,"
                f" build {size['build_s']:.1f}s, dump {size['dump_s']:.1f}s")
            for i in range(1, trials + 1):
                tr = {"trial": i}
                try:
                    r3_exec("dropdb -U postgres --if-exists restore_t; createdb -U postgres restore_t")
                    psql("CHECKPOINT")
                    tr["restore_s"], _ = timed(f"pg_restore -U postgres -d restore_t {dump}")
                    tr["restored_db_bytes"] = int(psql("SELECT pg_database_size('restore_t')"))
                    tr["restored_rows_accounts"] = int(psql("SELECT count(*) FROM pgbench_accounts", "restore_t"))
                    tr["rows_match"] = tr["restored_rows_accounts"] == size["source_rows_accounts"]
                    tr["restored_mib_per_s"] = tr["restored_db_bytes"] / 2**20 / tr["restore_s"]
                    tr["dump_mib_per_s"] = size["dump_bytes"] / 2**20 / tr["restore_s"]
                    tr["s_per_gib"] = tr["restore_s"] / (tr["restored_db_bytes"] / 2**30)
                    tr["ok"] = tr["rows_match"]
                    log(f"    restore {i}: {tr['restore_s']:.2f}s, {tr['restored_mib_per_s']:.1f} MiB/s (of restored DB size)")
                except Exception as e:  # noqa: BLE001
                    tr.update({"ok": False, "error": f"{type(e).__name__}: {e}"})
                    log(f"    restore {i} FAILED: {tr['error']}")
                size["trials"].append(tr)
            ok = [t for t in size["trials"] if t.get("ok")]
            size["summary"] = {k: summarize([t[k] for t in ok]) for k in ("restore_s", "restored_mib_per_s", "dump_mib_per_s", "s_per_gib")}
            size["summary"]["trials_ok"] = len(ok)
            r3_exec(f"rm -f {dump}; dropdb -U postgres --if-exists {db}; dropdb -U postgres --if-exists restore_t")
    finally:
        docker("rm", "-f", "-v", R3_PG, check=False)
        remove_volumes(VOL_R3, VOL_R3DUMP)
    return out


# ------------------------------------------------------------------ environment


def environment(me: str) -> dict:
    env = {}
    try:
        cpuinfo = Path("/proc/cpuinfo").read_text()
        m = re.search(r"model name\s*:\s*(.+)", cpuinfo)
        env["cpu_model"] = m.group(1).strip() if m else None
    except OSError:
        env["cpu_model"] = None
    env["logical_cores_visible_to_docker"] = os.cpu_count()
    try:
        m = re.search(r"MemTotal:\s+(\d+) kB", Path("/proc/meminfo").read_text())
        env["docker_vm_memory_gib"] = round(int(m.group(1)) / 2**20, 2)
    except (OSError, AttributeError):
        env["docker_vm_memory_gib"] = None
    try:
        info = json.loads(docker("info", "--format", "{{json .}}"))
        env.update({"docker_server_version": info.get("ServerVersion"), "docker_os": info.get("OperatingSystem"),
                    "docker_kernel": info.get("KernelVersion"), "docker_ncpu": info.get("NCPU"),
                    "docker_mem_total_gib": round(info.get("MemTotal", 0) / 2**30, 2), "docker_storage_driver": info.get("Driver")})
    except Exception as e:  # noqa: BLE001
        env["docker_info_error"] = str(e)
    env["docker_client_version"] = docker("version", "--format", "{{.Client.Version}}", check=False)
    env["host_os"] = os.environ.get("DRIT_REAL_HOST_OS") or None
    env["host_cpu"] = os.environ.get("DRIT_REAL_HOST_CPU") or None
    env["host_ram_gib"] = os.environ.get("DRIT_REAL_HOST_RAM_GB") or None
    env["host_docker_engine"] = os.environ.get("DRIT_REAL_DOCKER_ENGINE") or None
    env["runner"] = {"python": sys.version.split()[0], "psycopg": psycopg.__version__, "container": me}
    env["postgres_image"] = PG_IMAGE
    env["postgres_image_id"] = docker("image", "inspect", "-f", "{{.Id}}", PG_IMAGE, check=False)
    env["date_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return env


def docker_vm(env: dict) -> str:
    """Describe the Linux VM Docker runs in, from what the engine reports (plus the optional host-side engine name)."""
    kernel = env.get("docker_kernel") or ""
    engine = env.get("host_docker_engine")
    if "WSL2" in kernel or "microsoft-standard" in kernel:
        return "WSL2"
    if engine:
        return f"{engine} engine, {kernel} kernel, not WSL2"
    return f"{kernel} kernel"


def label_for(env: dict) -> str:
    host = env.get("host_os") or ""
    docker_os = env.get("docker_os") or "Docker"
    pc = "Windows 11 PC" if "Windows 11" in host else (f"{host} machine" if host else "machine")
    return f"measured on one {pc} with {docker_os} ({docker_vm(env)}), local containers, not a cloud"


# ------------------------------------------------------------------ model comparison


MODEL_REFS = {
    "promote_full": ("engine/optimizer.py", '"standby_fraction": 1.0, "uses_replication": True, "promote_min": 1.0'),
    "promote_warm": ("engine/optimizer.py", '"scale_min": 8.0, "promote_min": 1.0'),
    "restore_rate": ("engine/optimizer.py", '"restore_gb_per_min": 2.0'),
    "plan_steps": ("engine/optimizer.py", "def plan_steps("),
    "latency_factor": ("engine/optimizer.py", "return round(1.0 + max(0.0, lat - LATENCY_BASELINE_MS) / LATENCY_SCALE_MS, 4)"),
    "fault_latency": ("engine/faults.py", 'f *= 1.0 + float(faults.get("network_latency", 0)) / 500.0'),
    "fault_loss": ("engine/faults.py", 'f *= 1.0 + 3.0 * float(faults.get("packet_loss", 0)) / 100.0'),
    "fault_loss_transient": ("engine/faults.py", 'p = min(0.9, 2.0 * float(faults["packet_loss"]) / 100.0)'),
    "sim_latency_lag": ("engine/simulator.py", "extra = max(0.0, (lat - 50) / 100.0)"),
    "rpo_is_lag": ("engine/optimizer.py", 'worst = max(worst, float(c.recovery.get("replication_lag_min", 0.0)))'),
    "twin_rpo_is_lag": ("engine/twin.py", 'measured_rpo.append(float(truth["replication_lag"].get(c.key, c.recovery.get("replication_lag_min", 0.0))))'),
    "fault_lag_default": ("engine/faults.py", '"replication_lag": {"name": "Replication lag (true value)", "param": "lag_min", "default": 20'),
    "step_variance": ("orchestrator.py", "return round(0.9 + 0.35 * u, 4)"),
    "twin_clock": ("engine/twin.py", "return round(0.9 + 0.35 * u, 4)"),
    "slow_disk": ("engine/faults.py", '"slow_disk": {"name": "Slow disk I/O", "param": "factor", "default": 3.0'),
    "seed_db_size": ("seed.py", '"recovery_vcpu": 2, "data_size_gb": 40'),
    "twin_restore": ("engine/twin.py", "actual = (c.data_size_gb / rate) * f_lat * clock_factor(seed, i)"),
}


def resolve_model_refs() -> dict:
    out = {}
    for k, (rel, needle) in MODEL_REFS.items():
        p = MODEL / rel
        ref = {"file": f"backend/dri/{rel}", "line": None, "text": None}
        if p.exists():
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if needle in line:
                    ref.update(line=i, text=line.strip())
                    break
        out[k] = ref
    return out


def model_comparison(results: dict) -> list[dict]:
    refs = results["model_refs"]
    conds = results["failover"]["conditions"]

    def where(*keys):
        return ", ".join(f"{refs[k]['file'].replace('backend/dri/', '')}:{refs[k]['line']}" if refs[k]["line"]
                         else f"{refs[k]['file']} (NOT FOUND)" for k in keys)

    def med(c, m):
        return ((conds.get(c) or {}).get("summary") or {}).get(m, {}).get("median")

    def ratio(a, b):
        return None if a is None or b in (None, 0) else a / b

    rows = []
    base_prom, base_rto = med("crash", "promotion_s"), med("crash", "rto_db_s")
    rows.append({"quantity": "Replica promotion step (full and warm standby)",
                 "model": "promote_min = 1.0 min = 60 s", "where": where("promote_full", "promote_warm"),
                 "measured": f"promotion phase {fmt(base_prom, 3)} s median (R1; {fmt(med('crash', 'promotion_in_db_s'), 3)} s of it "
                             f"inside PostgreSQL, the rest is docker exec + psql start); whole RTO_db {fmt(base_rto, 3)} s median",
                 "ratio": f"model / measured promotion = {fmt(ratio(60.0, base_prom), 0)}x",
                 "note": "Local promotion of a tiny database. Cloud managed failovers add detection, DNS and instance work; "
                         "the model's 1 min covers that, the measurement does not."})
    rows.append({"quantity": "Failure detection",
                 "model": "no detection step: plan starts at promote/restore (detection time not in RTO)",
                 "where": where("plan_steps"),
                 "measured": f"crash {fmt(med('crash', 'detection_s'), 3)} s, pause {fmt(med('pause', 'detection_s'), 3)} s median "
                             f"(probe every {PROBE_INTERVAL_S} s, timeout {PROBE_TIMEOUT_S} s, {PROBE_THRESHOLD} failures)",
                 "ratio": f"detection / RTO_db (crash) = {fmt(ratio(med('crash', 'detection_s'), base_rto), 2)}",
                 "note": ("Detection was the largest part of the measured RTO_db. " if (ratio(med('crash', 'detection_s'), base_rto) or 0) > 0.5
                          else "") + "Its value is set by the detector parameters, not by PostgreSQL."})
    var = [t["phases_s"]["promotion"] for t in conds.get("crash", {}).get("trials", []) if t["ok"]]
    spread = (f"min/median {fmt(min(var) / base_prom, 2)}, max/median {fmt(max(var) / base_prom, 2)}" if var and base_prom else "n/a")
    rows.append({"quantity": "Step-duration variability",
                 "model": "actual = modelled x U(0.90, 1.25)", "where": where("step_variance", "twin_clock"),
                 "measured": f"promotion time over R1 trials: {spread}",
                 "ratio": "compare spreads", "note": "Measured spread of one step on one machine; n is small."})
    r3 = [s for s in results.get("r3", {}).get("sizes", []) if s.get("summary", {}).get("trials_ok")]
    big = max(r3, key=lambda s: s["source_db_bytes"]) if r3 else None
    model_mib_s = 2.0 * 1024 / 60.0
    if big:
        m_rate = big["summary"]["restored_mib_per_s"]["median"]
        seed_ext = 40 * 1024 / m_rate / 60 if m_rate else None
        rows.append({"quantity": "Restore throughput",
                     "model": f"restore_gb_per_min = 2.0 GB/min = {model_mib_s:.1f} MiB/s (GB read as GiB); 40 GB seed DB -> 20 min",
                     "where": where("restore_rate", "twin_restore", "seed_db_size"),
                     "measured": f"{fmt(m_rate, 1)} MiB/s median (pg_restore -j1, {big['source_db_bytes'] / 2**20:.0f} MiB DB, "
                                 f"dump {big['dump_bytes'] / 2**20:.0f} MiB); 40 GiB at that rate = {fmt(seed_ext, 1)} min (linear extrapolation)",
                     "ratio": f"measured / model = {fmt(ratio(m_rate, model_mib_s), 2)}",
                     "note": "Local laptop disk inside Docker's VM, no network transfer of the dump, pgbench data compresses "
                             "very well, single job." + (" Same order of magnitude as the model."
                                                          if m_rate and 0.1 <= m_rate / model_mib_s <= 10 else "")})
    for c, model_txt, refk, model_factor in (
            ("delay100_both_directions", "x(1 + (100-50)/500) = x1.10 on every step (optimizer); x(1 + 100/500) = x1.20 on "
                                         "promote/restore/cutover (faults)", ("latency_factor", "fault_latency"), (1.10, 1.20)),
            ("delay100_replica_egress", "same as above", ("latency_factor", "fault_latency"), (1.10, 1.20)),
            ("loss5_both_directions", "x(1 + 3*5/100) = x1.15 on network steps; each attempt fails with p = 2*5 % = 10 %",
             ("fault_loss", "fault_loss_transient"), (1.15,)),
            ("loss5_replica_egress", "same as above", ("fault_loss", "fault_loss_transient"), (1.15,)),
            ("pause", "no hang fault (only startup_timeout for services); detection not modelled", ("plan_steps",), None)):
        if c not in conds:
            continue
        r_rto = ratio(med(c, "rto_db_s"), base_rto)
        r_prom = ratio(med(c, "promotion_s"), base_prom)
        r_rec = ratio(med(c, "reconnect_s"), med("crash", "reconnect_s"))
        rows.append({"quantity": f"Effect of {c} on failover time",
                     "model": model_txt, "where": where(*refk),
                     "measured": f"RTO_db x{fmt(r_rto, 2)}, promotion x{fmt(r_prom, 2)}, reconnect x{fmt(r_rec, 2)} vs R1 crash (medians)",
                     "ratio": "direction: " + direction(r_rto) + (f"; model predicts x{model_factor[0]:.2f}" if model_factor else ""),
                     "note": ("The extra time is in client reconnect (round trips to the impaired replica); promotion inside "
                              "PostgreSQL is not network-bound here (docker exec on the replica). Medians hide single slow "
                              "reconnects (max in the R2 table)."
                              if (r_rec or 0) > 1.5 and direction(r_rto) == "slower" else
                              "No systematic change of the median; see min/max in the R2 table for single slow trials.")})
    for c in ("delay100_both_directions", "delay100_replica_egress", "loss5_both_directions", "loss5_replica_egress", "pause"):
        if c not in conds:
            continue
        d_lag = None if med(c, "replay_delay_ms") is None or med("crash", "replay_delay_ms") is None \
            else med(c, "replay_delay_ms") - med("crash", "replay_delay_ms")
        model_lag = "+30 s (+0.5 min) replica lag at 100 ms" if c.startswith("delay") else \
            ("no lag effect modelled for packet loss" if c.startswith("loss") else "n/a")
        mx = lambda m: ((conds.get(c) or {}).get("summary") or {}).get(m, {}).get("max")  # noqa: E731
        rows.append({"quantity": f"Replication lag under {c}",
                     "model": model_lag,
                     "where": where("sim_latency_lag") if c.startswith("delay") else (where("fault_loss") if c.startswith("loss") else "-"),
                     "measured": f"replay delay median {fmt(med(c, 'replay_delay_ms'), 1)} ms vs {fmt(med('crash', 'replay_delay_ms'), 1)} ms "
                                 f"without fault (delta {fmt(d_lag, 1)} ms), largest single sample {fmt(mx('replay_delay_max_ms'), 1)} ms; "
                                 f"byte lag median {fmt(med(c, 'byte_lag'), 0)} B; RPO median {fmt(med(c, 'rpo_tx'), 0)} tx / "
                                 f"{fmt(med(c, 'rpo_window_ms'), 1)} ms, max {fmt(mx('rpo_tx'), 0)} tx / {fmt(mx('rpo_window_ms'), 1)} ms",
                     "ratio": (f"model / measured delta = {fmt(ratio(30000.0, d_lag), 0)}x" if c.startswith("delay") and d_lag and d_lag > 0 else ""),
                     "note": ""})
    pairs, max_pairs = [], []
    for c, v in conds.items():
        for t in v["trials"]:
            if t["ok"] and t["lag_summary"]["replica_replay_delay_s"]["median"] is not None:
                pairs.append((t["lag_summary"]["replica_replay_delay_s"]["median"] * 1000, t["rpo_window_s"] * 1000))
                max_pairs.append((t["lag_summary"]["replica_replay_delay_s"]["max"] * 1000, t["rpo_window_s"] * 1000))
    corr = pearson(pairs)
    below = sum(1 for lag_ms, win_ms in pairs if win_ms <= lag_ms)
    below_max = sum(1 for lag_ms, win_ms in max_pairs if win_ms <= lag_ms)
    per_cond = "; ".join(f"{c}: window {fmt(med(c, 'rpo_window_ms'), 1)} ms vs delay {fmt(med(c, 'replay_delay_ms'), 1)} ms"
                         for c in conds)
    rows.append({"quantity": "RPO equals replica lag",
                 "model": "predicted RPO = observed replica lag; rehearsal RPO = true lag", "where": where("rpo_is_lag", "twin_rpo_is_lag"),
                 "measured": f"RPO window <= the trial's median pre-fault replay delay in {below} of {len(pairs)} trials, and <= the "
                             f"trial's largest replay-delay sample in {below_max} of {len(max_pairs)}; Pearson r(median delay, "
                             f"window) = {fmt(corr, 2)} over all {len(pairs)} trials. Medians per condition: {per_cond}",
                 "ratio": ("the median replay delay was an upper bound of the loss window in every trial" if pairs and below == len(pairs)
                           else f"the loss window exceeded the median replay delay in {len(pairs) - below} trial(s) and the "
                                f"largest sampled delay in {len(max_pairs) - below_max}"),
                 "note": "Checks the structural assumption, not a value. A possible reason for a window below the lag: WAL "
                         "already sent (or queued in netem) when the primary died still reached the replica."})
    rows.append({"quantity": "Default replication-lag fault",
                 "model": "lag_min = 20 min", "where": where("fault_lag_default"),
                 "measured": f"largest per-trial median replay delay in any condition: "
                             f"{fmt(max((p[0] for p in pairs), default=None), 1)} ms; largest single sample "
                             f"{fmt(max((p[0] for p in max_pairs), default=None), 1)} ms; largest RPO window "
                             f"{fmt(max((p[1] for p in pairs), default=None), 1)} ms",
                 "ratio": (f"model default / largest sampled delay = {fmt(ratio(20 * 60000.0, max((p[0] for p in max_pairs), default=None)), 0)}x"
                           if pairs else ""),
                 "note": "Lag of minutes needs a long stall of the replication link or replay; the injected faults "
                         "(100 ms delay, 5 % loss) do not produce it."})
    rows.append({"quantity": "Slow disk", "model": "factor 3.0 on promote/restore", "where": where("slow_disk"),
                 "measured": "not measured", "ratio": "", "note": "No disk throttling was injected (see limitations)."})
    return rows


def pearson(pairs):
    if len(pairs) < 3:
        return None
    xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return None if sx == 0 or sy == 0 else sum((x - mx) * (y - my) for x, y in pairs) / (sx * sy)


def direction(r):
    if r is None:
        return "n/a"
    return "slower" if r > 1.05 else ("faster" if r < 0.95 else "about the same (within 5 %)")


def fmt(x, nd=2):
    if x is None:
        return "n/a"
    if isinstance(x, (int,)) or nd == 0:
        return f"{x:,.0f}"
    return f"{x:,.{nd}f}"


# ------------------------------------------------------------------ report


def write_reports(results: dict):
    (HERE / "results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    (HERE / "results.md").write_text(render_md(results), encoding="utf-8")


def render_md(R: dict) -> str:
    env, L = R["environment"], []
    add = L.append
    add("# DRIT real measurements (experiments/real)\n")
    add(f"**{R['label']}.** Generated by `experiments/real/harness.py` on {env.get('date_utc', '')[:19]} UTC; "
        f"full run took {fmt((R.get('run_duration_s') or 0) / 60, 1)} min. Raw per-trial data: `results.json` and `raw/*.csv.gz`. "
        "Every number below comes from that run; nothing was edited by hand.\n")
    mg = R.get("merged_from_previous_run")
    if mg and mg.get("parts"):
        add(f"Note: the parts {', '.join(mg['parts'])} were carried over unchanged from the run of "
            f"{(mg.get('previous_date_utc') or '')[:19]} UTC (which took {fmt((mg.get('previous_run_duration_s') or 0) / 60, 1)} min); "
            "the rest was measured in this run.\n")
    add("These are the first real measurements in DRIT. The rest of the project (twin, orchestrator, `experiments/results.md`) "
        "is simulated. These numbers describe PostgreSQL 16 in local Docker containers on one PC and are not a prediction "
        "of AWS/Azure recovery times.\n")
    add("## Environment\n")
    add("| item | value |\n|---|---|")
    for k, lab in (("host_os", "Host OS"), ("cpu_model", "CPU model (from /proc/cpuinfo in the Docker VM)"),
                   ("host_cpu", "Host CPU (reported by Windows)"),
                   ("logical_cores_visible_to_docker", "Logical cores visible to Docker"), ("host_ram_gib", "Host RAM (GiB)"),
                   ("docker_vm_memory_gib", "Docker VM memory (GiB)"), ("docker_server_version", "Docker Engine"),
                   ("docker_os", "Docker OS"), ("host_docker_engine", "Docker Desktop engine (host setting)"),
                   ("docker_kernel", "Kernel"), ("docker_storage_driver", "Storage driver")):
        add(f"| {lab} | {env.get(k)} |")
    add(f"| PostgreSQL | {R.get('postgres_version')} |")
    add(f"| Runner | Python {env['runner']['python']}, psycopg {env['runner']['psycopg']} |\n")

    add("## Method\n")
    add("**R1/R2 failover trial.** Each trial starts from scratch: new Docker volumes, a new `postgres:16` primary "
        "(`wal_level=replica`, defaults otherwise, so `synchronous_commit=on` locally and `synchronous_standby_names` empty, i.e. "
        "asynchronous replication) and a new replica made with `pg_basebackup -X stream -R` (streaming replication, hot standby). "
        f"A load generator (`loadgen.py`, one connection, autocommit) commits numbered single-row INSERTs into `ledger` at a "
        f"target of {LOAD_RATE_TPS:.0f} commits/s and logs every acknowledged commit (number, send and ack time, server). "
        f"After {WARMUP_S:.0f} s of load (replication lag sampled every {LAG_SAMPLE_EVERY_S} s during the last {LAG_SAMPLE_S:.0f} s) "
        "the fault is injected. The harness then runs the same runbook as DRIT's orchestrator: detect -> fence the old primary -> "
        "promote the replica -> cut clients over.\n")
    add(f"- **Detection**: a health probe of the primary (TCP connect + PostgreSQL SSLRequest, answered by the postmaster) every "
        f"{PROBE_INTERVAL_S} s with a {PROBE_TIMEOUT_S} s timeout; the primary is declared failed after {PROBE_THRESHOLD} consecutive "
        "failed probes. A crashed primary's IP no longer answers and a paused primary's postmaster cannot answer, so in both "
        "cases the probes fail by timeout and detection takes about threshold x timeout.")
    add("- **Promotion**: `pg_promote(wait => false)` is issued through `docker exec <replica> psql` (unix socket), and a "
        "PL/pgSQL loop polls `pg_is_in_recovery()` every 2 ms; start and end are taken from the replica's `clock_timestamp()`. "
        "Running it on the replica keeps the netem delay on the replica's interface out of the promotion time. The promotion "
        "phase counts from the fence to the end of recovery, so it includes docker exec + psql start-up "
        f"({fmt(_overhead(R), 3)} s median over all trials).")
    add("- **Fence**: for `pause` the frozen primary is killed (`docker kill -s KILL`) before promotion (STONITH), as DRIT's "
        "orchestrator fences before promoting. For `crash` there is nothing left to fence.")
    add("- **Cutover + reconnect**: the clients' endpoint file is switched to the replica's IP (stands in for a VIP move or "
        "a DNS update; it costs ~0 s here, a real DNS cutover does not). The load generator, which has been retrying since its "
        "connection broke, connects (`target_session_attrs=read-write`) and commits. Its retry loop probes the address it "
        "has with a 0.3 s timeout before re-reading the endpoint, so a probe of the dead old address that is in flight at "
        "cutover can add up to 0.3 s to the reconnect phase. Containers are addressed by IP because "
        "Docker's embedded DNS took 3-7 s to fail for a dead container name during development.")
    add("- **RTO_db** = time from issuing the kill/pause until the first acknowledged commit on the promoted replica. "
        "The phases add up to RTO_db. The `docker kill`/`docker pause` command itself took "
        f"{fmt(R['failover']['fault_cmd_latency_median_s'] * 1000 if R['failover'].get('fault_cmd_latency_median_s') else None, 0)} ms "
        "(median) to return; RTO_db counts from the moment it was issued.")
    add("- **RPO** = commits acknowledged to the client by the old primary that are missing from the promoted replica "
        "(compared by commit number after the trial). RPO window = ack time of the last acknowledged commit on the old primary "
        "minus ack time of the last acknowledged commit that survived.")
    add("- **Lag** = on the replica `clock_timestamp() - pg_last_xact_replay_timestamp()` (replay delay; both containers share "
        "the Docker VM clock), on the primary `pg_stat_replication.replay_lag`, and bytes = primary `pg_current_wal_lsn()` minus "
        "replica `pg_last_wal_replay_lsn()` queried right after it.")
    add("- **Faults (R2)**: tc netem from a sidecar container sharing the target's network namespace (`--network container:<name> "
        "--cap-add NET_ADMIN`), applied after the replica is streaming and left in place through the failover. netem shapes "
        "egress only and this kernel has no `ifb` device, so `*_replica_egress` delays/drops what the replica sends "
        "(WAL acknowledgements, query results) and `*_both_directions` additionally delays/drops what the primary sends to the "
        "replica IP (WAL), via a prio qdisc + u32 filter on the primary. TCP connect RTTs were measured to check that the "
        "shaping was active (table below).\n")
    r3set = (R.get("r3") or {}).get("postgres_settings") or {}
    add("**R3 restore.** One `postgres:16` container with default settings (`pg_settings`: "
        + ", ".join(f"{k}={v}" for k, v in sorted(r3set.items())) + "; shared_buffers is in 8 kB pages, max_wal_size in MB). "
        "`pgbench -i -s N` "
        "builds the source database; `pg_dump -Fc` dumps it into a second Docker volume; each trial drops/recreates an empty "
        "database, runs `CHECKPOINT`, and times `pg_restore` (single job) inside the container with `date +%s%N`. The "
        "restored row count of `pgbench_accounts` is checked. Throughput = restored `pg_database_size` / restore time.\n")

    conds = R["failover"]["conditions"]
    add("## Findings (computed from the tables below)\n")
    for f in findings(R):
        add(f"- {f}")
    add("")
    add("## R1: database failover after a crash (asynchronous streaming replica)\n")
    if "crash" in conds:
        add(_cond_table(conds["crash"]["summary"]))
    add("\np95 uses linear interpolation between order statistics; with 10 trials it lies between the 9th and 10th value.\n")

    add("## R2: failover under injected faults\n")
    add("The `crash` row is the R1 baseline (same procedure, no network fault).\n")
    add("| condition | what was injected | trials ok | RTO_db median (s) | RTO_db p95 | min | max | detection median | "
        "promotion median | reconnect median | RPO tx median | RPO tx min-max | RPO window ms median |")
    add("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for c, v in conds.items():
        s = v["summary"]
        add(f"| {c} | {CONDITIONS[c]['description']} | {s['trials_ok']}/{s['trials_total']} | {fmt(s['rto_db_s']['median'], 3)} | "
            f"{fmt(s['rto_db_s']['p95'], 3)} | {fmt(s['rto_db_s']['min'], 3)} | {fmt(s['rto_db_s']['max'], 3)} | "
            f"{fmt(s['detection_s']['median'], 3)} | {fmt(s['promotion_s']['median'], 3)} | {fmt(s['reconnect_s']['median'], 3)} | "
            f"{fmt(s['rpo_tx']['median'], 0)} | {fmt(s['rpo_tx']['min'], 0)}-{fmt(s['rpo_tx']['max'], 0)} | "
            f"{fmt(s['rpo_window_ms']['median'], 1)} |")
    add("\n### Replication lag measured before the crash, per condition\n")
    add("Each cell is the median over trials of the per-trial median of the samples (range over trials in brackets).\n")
    add("| condition | replay delay on replica (ms) | max replay delay in a trial (ms) | pg_stat_replication replay_lag (ms) | "
        "byte lag primary-replica replay (B) | byte lag, last sample before fault (B) | load (commits/s) | "
        "TCP connect RTT runner->replica (ms) | TCP connect RTT primary->replica (ms) |")
    add("|---|---|---|---|---|---|---|---|---|")
    for c, v in conds.items():
        s = v["summary"]
        add(f"| {c} | {_mr(s['replay_delay_ms'], 2)} | {_mr(s['replay_delay_max_ms'], 2)} | {_mr(s['replay_lag_psr_ms'], 2)} | "
            f"{_mr(s['byte_lag'], 0)} | "
            f"{_mr(s['byte_lag_last'], 0)} | {_mr(s['rate_tps'], 0)} | {_mr(s['rtt_runner_to_replica_ms'], 2)} | "
            f"{_mr(s['rtt_primary_to_replica_ms'], 2)} |")
    add("\n### Full statistics per R2 condition\n")
    for c, v in conds.items():
        if c == "crash":
            continue
        add(f"**{c}**: {CONDITIONS[c]['description']}\n")
        add(_cond_table(v["summary"]))
        add("")
    failed = [(c, f) for c, v in conds.items() for f in v["summary"]["failed"]]
    add("### Failed trials\n")
    add("None: every trial completed." if not failed else
        "\n".join(f"- {c} {f['trial_id']}: {f['error']}" for c, f in failed))
    add("")

    add("## R3: pg_dump / pg_restore at realistic sizes\n")
    r3 = R.get("r3") or {}
    add("| pgbench scale | source DB size (MiB) | dump size (MiB) | build (pgbench -i) s | pg_dump s | restores ok | restore s median | "
        "p95 | min | max | MiB/s of restored DB median (min-max) | MiB/s of dump file median | s per GiB median |")
    add("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s in r3.get("sizes", []):
        if s.get("skipped"):
            add(f"| {s['pgbench_scale']} | skipped: {s['skipped']} |||||||||||| ")
            continue
        m = s["summary"]
        add(f"| {s['pgbench_scale']} | {s['source_db_bytes'] / 2**20:.1f} | {s['dump_bytes'] / 2**20:.1f} | {s['build_s']:.2f} | "
            f"{s['dump_s']:.2f} | {m['trials_ok']}/{len(s['trials'])} | {fmt(m['restore_s']['median'], 2)} | {fmt(m['restore_s']['p95'], 2)} | "
            f"{fmt(m['restore_s']['min'], 2)} | {fmt(m['restore_s']['max'], 2)} | {fmt(m['restored_mib_per_s']['median'], 1)} "
            f"({fmt(m['restored_mib_per_s']['min'], 1)}-{fmt(m['restored_mib_per_s']['max'], 1)}) | "
            f"{fmt(m['dump_mib_per_s']['median'], 1)} | {fmt(m['s_per_gib']['median'], 1)} |")
    add("")

    add("## Model vs measured\n")
    add("The model values are read from the DRIT source at run time (file:line below, checked by the harness). The model was "
        "not changed. Local containers on one PC are far faster than a cross-cloud failover, so this table only checks orders "
        "of magnitude and the direction of each fault's effect.\n")
    add("| quantity | modelled value | where (backend/dri/) | measured | comparison | note |")
    add("|---|---|---|---|---|---|")
    for r in R.get("model_comparison", []):
        add(f"| {r['quantity']} | {r['model']} | {r['where']} | {r['measured']} | {r['ratio']} | {r['note']} |")
    add("")
    add("## Limitations and threats to validity\n")
    for t in LIMITATIONS:
        add(f"- {t}")
    add("")
    add("## Reproduce\n")
    add("```\ndocker compose -f experiments/real/compose.yaml run --rm --build runner\n```\n")
    add(f"Configuration of this run: `{json.dumps(R.get('config'))}`\n")
    return "\n".join(L) + "\n"


LIMITATIONS = [
    "One PC, one run, local Docker containers on one bridge network inside Docker's Linux VM (see Environment for the VM "
    "kind, its memory and the kernel). No cloud, no cross-region network, no managed database service. Absolute times are "
    "not transferable to AWS/Azure.",
    "Small trial counts (10 for R1, 5 per R2 condition, 3 restores per size). p95 from 5-10 values is close to the maximum "
    "and unstable. Other load on the PC during the run was not controlled.",
    "The detector (0.5 s interval, 1 s timeout, 3 failures) is a choice made here and is aggressive; failover managers are "
    "usually configured more conservatively (for example Patroni's defaults are loop_wait 10 s and ttl 30 s). Detection "
    "time is a configuration, not a property of PostgreSQL.",
    "Docker's Linux VM had the memory shown in the Environment table (about 2 GiB here), shared by all containers; in R3 "
    "the source and the restored 1 GB databases together are larger than that, so not everything stays in the page cache. "
    "Results on a VM with more memory or on bare Linux can differ.",
    "Cutover is a file write that the load generator reads on reconnect; a real DNS or VIP cutover adds its own delay. "
    "The reconnect phase therefore measures only client retry + connect + first commit.",
    "RPO depends on the commit rate (one client, target 500 commits/s, small rows) and on the WAL sender/receiver timing at "
    "the moment of the crash; a write-heavy workload or a slower replica disk could lose more (not measured). RPO in "
    "transactions scales with the commit rate; the RPO window in ms is the more portable number.",
    "netem shapes egress only and ifb was not available, so primary->replica impairment is applied on the primary's egress "
    "filtered to the replica IP. The replica's eth0 impairment also slows client traffic to the promoted replica, which is "
    "why reconnect and first commit take longer under those conditions. Packet loss is random per packet; TCP "
    "retransmission timing makes those trials noisier.",
    "docker pause freezes all processes of the primary (cgroup freezer). A real hang (storage stall, swap storm) can look "
    "different, e.g. the WAL sender might keep running.",
    "R3 uses pgbench data, which compresses very well (dump size vs DB size in the table) and has a simple schema (4 tables, "
    "3 primary keys). Schemas with many indexes and foreign keys, or less compressible data, can restore at a different "
    "rate per GiB (not measured here). The dump was read from the same local disk; no network transfer or object-storage "
    "download is included. pg_restore used one job; `-j N` was not tried.",
    "Time measurements use the runner container's wall clock (time.time()) for R1/R2 and `date +%s%N` inside the database "
    "container for R3; all containers share the Docker VM kernel clock, so cross-container timestamps are comparable.",
    "Slow disk, partial availability, intermittent auth and startup timeouts from DRIT's fault list were not injected.",
]


def findings(R: dict) -> list[str]:
    conds = R["failover"]["conditions"]
    out = []

    def s(c, m, k="median"):
        return ((conds.get(c) or {}).get("summary") or {}).get(m, {}).get(k)

    def trials(c):
        return [t for t in (conds.get(c) or {}).get("trials", []) if t["ok"]]

    if "crash" in conds:
        share = (s("crash", "detection_s") or 0) / (s("crash", "rto_db_s") or 1)
        out.append(f"Crash failover (R1): RTO_db median {fmt(s('crash', 'rto_db_s'), 2)} s (p95 {fmt(s('crash', 'rto_db_s', 'p95'), 2)} s). "
                   f"Detection is {share:.0%} of it; promotion inside PostgreSQL takes {fmt(s('crash', 'promotion_in_db_s'), 3)} s "
                   f"and client reconnect + first commit {fmt(s('crash', 'reconnect_s'), 3)} s (medians).")
        lossy = [t for t in trials("crash") if t["rpo_tx"] > 0]
        out.append(f"Asynchronous replication lost acknowledged commits in {len(lossy)} of {len(trials('crash'))} crash trials "
                   f"(max {max((t['rpo_tx'] for t in trials('crash')), default=0)} commit(s), max window "
                   f"{fmt(max((t['rpo_window_s'] * 1000 for t in trials('crash')), default=0), 1)} ms) at "
                   f"{fmt(s('crash', 'rate_tps'), 0)} commits/s with a pre-fault replay delay of {fmt(s('crash', 'replay_delay_ms'), 2)} ms.")
    if "delay100_replica_egress" in conds and (s("delay100_replica_egress", "replay_lag_psr_ms") or 0) > \
            10 * (s("delay100_replica_egress", "replay_delay_ms") or 1e9):
        out.append(f"Delay on the replica's egress only: the replica's replay delay stayed at {fmt(s('delay100_replica_egress', 'replay_delay_ms'), 2)} ms "
                   f"while pg_stat_replication.replay_lag on the primary reported {fmt(s('delay100_replica_egress', 'replay_lag_psr_ms'), 1)} ms, "
                   "because that column is measured through the replica's delayed feedback messages. It measures the feedback "
                   "path, not how much data the replica is missing.")
    if "delay100_both_directions" in conds:
        out.append(f"Delay in both directions: replay delay {fmt(s('delay100_both_directions', 'replay_delay_ms'), 1)} ms, byte lag "
                   f"{fmt(s('delay100_both_directions', 'byte_lag'), 0)} B, RPO median {fmt(s('delay100_both_directions', 'rpo_tx'), 0)} commits "
                   f"({fmt(s('delay100_both_directions', 'rpo_window_ms'), 1)} ms window; range {fmt(s('delay100_both_directions', 'rpo_tx', 'min'), 0)}-"
                   f"{fmt(s('delay100_both_directions', 'rpo_tx', 'max'), 0)})"
                   + (f", above the largest crash-only loss ({fmt(s('crash', 'rpo_tx', 'max'), 0)} commits)."
                      if (s('delay100_both_directions', 'rpo_tx') or 0) > (s('crash', 'rpo_tx', 'max') or 0) else "."))
    for c in ("loss5_replica_egress", "loss5_both_directions"):
        if c in conds:
            lossy = [t for t in trials(c) if t["rpo_tx"] > 0]
            out.append(f"{c}: replay delay median {fmt(s(c, 'replay_delay_ms'), 2)} ms but single samples up to "
                       f"{fmt(s(c, 'replay_delay_max_ms', 'max'), 1)} ms (TCP retransmissions); commits lost in {len(lossy)} of "
                       f"{len(trials(c))} trials (max {fmt(s(c, 'rpo_tx', 'max'), 0)} commits / {fmt(s(c, 'rpo_window_ms', 'max'), 1)} ms). "
                       f"RTO_db median {fmt(s(c, 'rto_db_s'), 2)} s vs {fmt(s('crash', 'rto_db_s'), 2)} s without fault; reconnect median "
                       f"{fmt(s(c, 'reconnect_s'), 3)} s, max {fmt(s(c, 'reconnect_s', 'max'), 3)} s.")
    lt = [t for c in ("loss5_replica_egress", "loss5_both_directions") for t in trials(c) if t["rpo_tx"] > 0]
    if lt:
        w = max(lt, key=lambda t: t["rpo_tx"])
        last = (w.get("lag_last_before_fault") or {})
        out.append(f"Under packet loss the typical lag did not predict the loss: trial {w['trial_id']} had a median replay delay of "
                   f"{fmt(w['lag_summary']['replica_replay_delay_s']['median'] * 1000, 2)} ms but lost {w['rpo_tx']} commits "
                   f"({fmt(w['rpo_window_s'] * 1000, 1)} ms); its last lag sample before the crash showed "
                   f"{fmt(last.get('bytes_primary_minus_replica_replay'), 0)} bytes not yet replayed. A point estimate of lag, as "
                   "the model uses for RPO, misses this tail.")
    if "pause" in conds:
        out.append(f"Pause (hang): RTO_db median {fmt(s('pause', 'rto_db_s'), 2)} s vs {fmt(s('crash', 'rto_db_s'), 2)} s for a crash; "
                   f"the extra fence step took {fmt(s('pause', 'fence_s'), 3)} s; RPO median {fmt(s('pause', 'rpo_tx'), 0)} commits "
                   f"(max {fmt(s('pause', 'rpo_tx', 'max'), 0)}).")
    big = [x for x in (R.get("r3") or {}).get("sizes", []) if x.get("summary", {}).get("trials_ok")]
    if big:
        b = max(big, key=lambda x: x["source_db_bytes"])
        out.append(f"Restore (R3): {b['source_db_bytes'] / 2**20:.0f} MiB database (dump {b['dump_bytes'] / 2**20:.0f} MiB) restored in "
                   f"{fmt(b['summary']['restore_s']['median'], 1)} s median = {fmt(b['summary']['restored_mib_per_s']['median'], 1)} MiB/s "
                   f"({fmt(b['summary']['s_per_gib']['median'], 1)} s per GiB).")
    return out


def _overhead(R: dict):
    v = [t["phases_s"]["promotion"] - t["promotion_in_db_s"] for c in R["failover"]["conditions"].values()
         for t in c["trials"] if t["ok"]]
    return statistics.median(v) if v else None


def _cond_table(s: dict) -> str:
    rows = ["| metric | n | median | p95 | min | max |", "|---|---|---|---|---|---|"]
    for key, lab, _ in FAILOVER_METRICS:
        m = s[key]
        nd = 0 if key in ("rpo_tx", "unacked_durable_tx", "byte_lag", "byte_lag_last", "rate_tps") else 3
        rows.append(f"| {lab} | {m['n']} | {fmt(m['median'], nd)} | {fmt(m['p95'], nd)} | {fmt(m['min'], nd)} | {fmt(m['max'], nd)} |")
    rows.append(f"\nTrials ok: {s['trials_ok']}/{s['trials_total']}. Lost commits were always the newest ones (a suffix): "
                f"{s['rpo_lost_is_suffix_all']}.")
    return "\n".join(rows)


def _mr(m: dict, nd: int) -> str:
    if not m or m.get("median") is None:
        return "n/a"
    return f"{fmt(m['median'], nd)} [{fmt(m['min'], nd)}-{fmt(m['max'], nd)}]"


def lag_cond_summary(trials):
    return summarize_condition(trials)


# ------------------------------------------------------------------ main


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="smoke test: 1 trial per condition, R3 at scale 2 only, 1 restore")
    ap.add_argument("--r1-trials", type=int, default=10)
    ap.add_argument("--r2-trials", type=int, default=5)
    ap.add_argument("--r3-scales", default="7,66", help="pgbench scale factors (7 ~ 100 MB, 66 ~ 1 GB)")
    ap.add_argument("--r3-trials", type=int, default=3)
    ap.add_argument("--only", default="r1,r2,r3")
    ap.add_argument("--conditions", default=",".join(c for c in CONDITIONS if c != "crash"))
    ap.add_argument("--report-only", action="store_true", help="re-render results.md from results.json")
    ap.add_argument("--merge", action="store_true",
                    help="keep the experiments not selected by --only from the existing results.json (marked as merged)")
    a = ap.parse_args()

    if a.report_only:
        R = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        for v in R["failover"]["conditions"].values():  # summaries are always recomputed from the raw trials
            v["summary"] = summarize_condition(v["trials"])
        R["label"] = label_for(R["environment"])
        R["model_refs"] = resolve_model_refs()
        R["model_comparison"] = model_comparison(R)
        write_reports(R)
        log("results.md re-rendered")
        return
    if a.quick:
        a.r1_trials, a.r2_trials, a.r3_scales, a.r3_trials = 1, 1, "2", 1
    only = set(a.only.split(","))
    t_run = time.time()
    me = self_container()
    stop_requested = {"v": False}

    def on_term(*_):
        stop_requested["v"] = True
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_term)
    log("cleaning up leftovers from earlier runs (drit-real-* only)")
    cleanup_all(me)
    docker("network", "create", "--label", "drit-real=1", NET)
    docker("network", "connect", NET, me)
    R = {"label": None, "config": {"r1_trials": a.r1_trials, "r2_trials": a.r2_trials, "r3_scales": a.r3_scales,
                                   "r3_trials": a.r3_trials, "only": sorted(only), "quick": a.quick,
                                   "load_rate_tps": LOAD_RATE_TPS, "warmup_s": WARMUP_S,
                                   "probe": {"interval_s": PROBE_INTERVAL_S, "timeout_s": PROBE_TIMEOUT_S, "threshold": PROBE_THRESHOLD}},
         "failover": {"conditions": {}}, "r3": {}, "postgres_version": None}
    try:
        R["environment"] = environment(me)
        R["label"] = label_for(R["environment"])
        R["model_refs"] = resolve_model_refs()
        plan = []
        if "r1" in only:
            plan += [("crash", i) for i in range(1, a.r1_trials + 1)]
        if "r2" in only:
            plan += [(c, i) for c in a.conditions.split(",") if c for i in range(1, a.r2_trials + 1)]
        for k, (c, i) in enumerate(plan, 1):
            log(f"failover trial {k}/{len(plan)}: {c} #{i}")
            rec = failover_trial(c, i)
            R["postgres_version"] = R["postgres_version"] or rec.get("postgres_version")
            R["failover"]["conditions"].setdefault(c, {"description": CONDITIONS[c]["description"], "trials": []})["trials"].append(rec)
            (HERE / "results.partial.json").write_text(json.dumps(R, indent=1, default=str), encoding="utf-8")
        if "r3" in only:
            log("R3 restore experiment")
            R["r3"] = run_r3([int(x) for x in a.r3_scales.split(",")], a.r3_trials)
    finally:
        if a.merge and (HERE / "results.json").exists():
            prev = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
            merged = []
            for c, v in prev.get("failover", {}).get("conditions", {}).items():
                exp = "r1" if c == "crash" else "r2"
                if exp not in only and c not in R["failover"]["conditions"]:
                    R["failover"]["conditions"][c] = v
                    merged.append(c)
            if "r3" not in only and prev.get("r3"):
                R["r3"] = prev["r3"]
                merged.append("r3")
            R["postgres_version"] = R["postgres_version"] or prev.get("postgres_version")
            R["merged_from_previous_run"] = {"parts": merged, "previous_date_utc": prev.get("environment", {}).get("date_utc"),
                                             "previous_run_duration_s": prev.get("run_duration_s")}
        for c, v in R["failover"]["conditions"].items():
            v["summary"] = summarize_condition(v["trials"])
        lat = [t["fault_cmd_latency_s"] for v in R["failover"]["conditions"].values() for t in v["trials"] if t["ok"]]
        R["failover"]["fault_cmd_latency_median_s"] = statistics.median(lat) if lat else None
        log("cleanup")
        cleanup_all(me)
        R["cleanup_leftovers"] = leftovers()
        R["run_duration_s"] = time.time() - t_run
        if R.get("environment"):
            try:
                R["model_comparison"] = model_comparison(R)
            except Exception as e:  # noqa: BLE001
                R["model_comparison"] = []
                R["model_comparison_error"] = repr(e)
            write_reports(R)
            p = HERE / "results.partial.json"
            if p.exists():
                p.unlink()
        log(f"done in {R['run_duration_s'] / 60:.1f} min; leftovers: {R['cleanup_leftovers']}")


if __name__ == "__main__":
    main()
