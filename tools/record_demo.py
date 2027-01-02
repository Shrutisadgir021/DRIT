"""Record a read-only snapshot of the running API for the online demo.

Logs in as the viewer account, calls only GET endpoints (nothing is written to
the database apart from the login session), and stores every response in
frontend/demo-public/data.json. `npm run build:demo` then bundles the real
dashboard with that snapshot into docs/demo/ for GitHub Pages.

    python tools/record_demo.py                      # DRI_URL defaults to http://127.0.0.1:8000
    DRI_URL=http://api:8000 python tools/record_demo.py

Stdlib only.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "demo-public" / "data.json"
BASE = os.environ.get("DRI_URL", "http://127.0.0.1:8000").rstrip("/")
USER = os.environ.get("DRI_USER", "viewer")
PASSWORD = os.environ.get("DRI_PASSWORD", "viewer123")

# How many detail records to keep per list (newest first). Keeps the snapshot small.
DETAIL_LIMIT = {"simulations": 40, "evidence": 40, "twin-runs": 30, "executions": 30}

GLOBAL = ["/system", "/overview", "/applications", "/scenarios", "/runtime-faults", "/twin/hidden-faults",
          "/stats", "/evidence-chain/verify", "/change-matrix"]
PER_APP = ["", "/readiness", "/graph", "/dependency-analysis", "/changes", "/validation-runs?limit=100",
           "/evidence", "/simulations", "/executions", "/ledger", "/reconcile", "/twin/accuracy",
           "/twin/runs?limit=30", "/drift-since-approval"]

# Nothing secret should be reachable by the viewer role; this is a second line of defence.
FORBIDDEN = [re.compile(p) for p in (r"postgres(?:ql)?://[^\s\"']*:[^\s\"'@]+@", r"redis://[^\s\"']*:[^\s\"'@]+@",
                                     r"dri-local-only", r"\"token\"\s*:", r"BEGIN [A-Z ]*PRIVATE KEY")]


def call(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + "/api" + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


def main() -> int:
    login = call("POST", "/auth/login", body={"username": USER, "password": PASSWORD})
    token = login["token"]
    role = login["user"]["role"]
    if role != "viewer":
        print(f"refusing to record as role {role!r}: use the read-only viewer account", file=sys.stderr)
        return 2
    snap: dict[str, object] = {}
    missing: list[str] = []

    def get(path: str):
        try:
            snap[path] = call("GET", path, token)
            return snap[path]
        except urllib.error.HTTPError as e:
            missing.append(f"{path} -> HTTP {e.code}")
            return None

    try:
        for p in GLOBAL:
            get(p)
        apps = snap.get("/applications") or []
        for a in apps:
            base = f"/applications/{a['id']}"
            for p in PER_APP:
                get(base + p)
            for s in (snap.get(base + "/simulations") or [])[:DETAIL_LIMIT["simulations"]]:
                get(f"/simulations/{s['id']}")
            for e in (snap.get(base + "/evidence") or [])[:DETAIL_LIMIT["evidence"]]:
                get(f"/evidence/{e['id']}")
            for t in (snap.get(base + "/twin/runs?limit=30") or [])[:DETAIL_LIMIT["twin-runs"]]:
                get(f"/twin-runs/{t['id']}")
            for x in (snap.get(base + "/executions") or [])[:DETAIL_LIMIT["executions"]]:
                get(f"/executions/{x['id']}")
    finally:
        try:
            call("POST", "/auth/logout", token)
        except urllib.error.URLError:
            pass

    # Grafana / Prometheus / API docs only exist on a local install.
    if isinstance(snap.get("/system"), dict):
        snap["/system"]["links"] = {}

    doc = {"recorded_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
           "source": "GET responses from a local DR-Intelligence run (viewer account); AWS and Azure are simulated",
           "responses": snap}
    text = json.dumps(doc, separators=(",", ":"), sort_keys=True)
    for pat in FORBIDDEN:
        m = pat.search(text)
        if m:
            print(f"refusing to write snapshot: it contains a secret-looking value ({pat.pattern})", file=sys.stderr)
            return 3
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"recorded {len(snap)} responses ({len(text) / 1024:.0f} KiB) to {OUT.relative_to(ROOT)}")
    for m in missing:
        print("  not recorded:", m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
