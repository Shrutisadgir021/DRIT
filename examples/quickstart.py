"""Read-only DR-Intelligence API quickstart (Python standard library only).

Logs in, lists the registered applications and prints each one's readiness score and latest decision.

    python examples/quickstart.py

Environment: DRI_URL (default http://127.0.0.1:8000), DRI_USER / DRI_PASSWORD (default viewer / viewer123).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("DRI_URL", "http://127.0.0.1:8000").rstrip("/")
USER = os.environ.get("DRI_USER", "viewer")
PASSWORD = os.environ.get("DRI_PASSWORD", "viewer123")


def call(method: str, path: str, token: str | None = None, body: dict | None = None):
    """Send one request to /api<path> and return the decoded JSON response."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + "/api" + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        sys.exit(f"{method} {path} failed: HTTP {e.code} {detail}")
    except urllib.error.URLError as e:
        sys.exit(f"cannot reach {BASE}: {e.reason} (is the stack running? see RUN_GUIDE.md)")


def main() -> None:
    login = call("POST", "/auth/login", body={"username": USER, "password": PASSWORD})
    token = login["token"]
    print(f"Logged in to {BASE} as {login['user']['username']} ({login['user']['role']})")
    try:
        apps = call("GET", "/applications", token)
        if not apps:
            print("No applications registered.")
        for app in apps:
            # latest validation run (null if the application has never been validated)
            run = call("GET", f"/applications/{app['id']}/readiness", token)
            print(f"\n[{app['id']}] {app['name']}  {app['primary']} -> {app['recovery']}  (active: {app['active_site']})")
            if run is None:
                print("  no validation run yet")
                continue
            rd = run["readiness"] or {}
            print(f"  readiness score : {rd.get('score')}  ({rd.get('status')}, approved={rd.get('approved')})")
            print(f"  latest decision : {run['final_decision']}")
            print(f"  validation run  : #{run['id']} {run['kind']} at {run['end_time'] or run['start_time']}")
    finally:
        call("POST", "/auth/logout", token)  # revoke the token


if __name__ == "__main__":
    main()
