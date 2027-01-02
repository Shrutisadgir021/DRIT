#!/usr/bin/env python3
"""Load generator for the failover experiments (R1/R2).

Commits numbered transactions, one INSERT per transaction (autocommit, synchronous_commit=on), to whatever server
the endpoint file names (the harness rewrites that file at cutover, like a VIP move or a DNS update with TTL 0).
Every transaction acknowledged to the client is appended to the ack log as
    n,t_send,t_ack,server_ip
(Unix seconds, runner-container clock). Errors and reconnects go to the event log.

A blocked statement (e.g. the server is frozen by `docker pause`) is aborted after --op-timeout seconds by shutting
the socket down from a watchdog thread; libpq has no client-side statement timeout.
"""
from __future__ import annotations

import argparse
import os
import signal
import socket
import struct
import threading
import time

import psycopg

STOP = False


def _stop(*_):
    global STOP
    STOP = True


def probe(ip: str, timeout: float) -> bool:
    """PostgreSQL liveness probe: TCP connect + SSLRequest, healthy iff the server answers 'N' or 'S'."""
    try:
        with socket.create_connection((ip, 5432), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(struct.pack("!II", 8, 80877103))
            return s.recv(1) in (b"N", b"S")
    except OSError:
        return False


class Watchdog(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.deadline = None
        self.fd = None
        self.fired = 0

    def arm(self, fd: int, timeout: float):
        with self.lock:
            self.fd, self.deadline = fd, time.monotonic() + timeout

    def disarm(self):
        with self.lock:
            self.deadline = None

    def run(self):
        while True:
            time.sleep(0.01)
            with self.lock:
                if self.deadline is None or time.monotonic() < self.deadline:
                    continue
                self.deadline = None
                try:
                    s = socket.socket(fileno=os.dup(self.fd))
                    s.shutdown(socket.SHUT_RDWR)
                    s.close()
                    self.fired += 1
                except OSError:
                    pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint-file", required=True)
    ap.add_argument("--acks", required=True)
    ap.add_argument("--events", required=True)
    ap.add_argument("--rate", type=float, default=500.0, help="target transactions per second")
    ap.add_argument("--op-timeout", type=float, default=2.0)
    ap.add_argument("--probe-timeout", type=float, default=0.3)
    ap.add_argument("--retry-sleep", type=float, default=0.02)
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    acks = open(a.acks, "w", buffering=1)
    events = open(a.events, "w", buffering=1)

    def ev(kind, ip, detail=""):
        events.write(f"{time.time():.6f},{kind},{ip},{str(detail).replace(chr(10), ' ').replace(',', ';')[:200]}\n")

    wd = Watchdog()
    wd.start()
    payload = "x" * 100
    n, conn, ip = 0, None, None
    period = 1.0 / a.rate
    next_t = time.monotonic()
    while not STOP:
        if conn is None:
            with open(a.endpoint_file) as f:
                ip = f.read().strip()
            if not probe(ip, a.probe_timeout):
                ev("probe_fail", ip)
                time.sleep(a.retry_sleep)
                continue
            try:
                conn = psycopg.connect(host=ip, port=5432, user="postgres", dbname="postgres", connect_timeout=2,
                                       autocommit=True, application_name="drit-real-loadgen",
                                       target_session_attrs="read-write")
                ev("connected", ip)
            except Exception as e:  # noqa: BLE001 - every failure is logged and retried
                ev("connect_fail", ip, repr(e))
                conn = None
                time.sleep(a.retry_sleep)
                continue
            next_t = time.monotonic()
        n += 1
        t_send = time.time()
        wd.arm(conn.pgconn.socket, a.op_timeout)
        try:
            conn.execute("INSERT INTO ledger (n, client_ts, payload) VALUES (%s, %s, %s)", (n, t_send, payload))
            wd.disarm()
            t_ack = time.time()
            acks.write(f"{n},{t_send:.6f},{t_ack:.6f},{ip}\n")
        except Exception as e:  # noqa: BLE001
            wd.disarm()
            ev("write_fail", ip, f"n={n} {e!r}")
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            conn = None
            continue
        next_t += period
        d = next_t - time.monotonic()
        if d > 0:
            time.sleep(d)
        elif d < -0.1:  # fell behind (slow server): do not burst to catch up
            next_t = time.monotonic()
    ev("stopped", ip, f"last_n={n} watchdog_fired={wd.fired}")
    acks.close()
    events.close()
    if conn is not None:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    main()
