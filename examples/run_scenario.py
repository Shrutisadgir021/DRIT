"""Run one failure-scenario simulation through the DR-Intelligence API (Python standard library only).

    python examples/run_scenario.py --list                          # list scenarios (read-only)
    python examples/run_scenario.py aws_region_outage               # simulate on application 1
    python examples/run_scenario.py replication_delay --app 1 --param lag_min=45

Running a simulation needs the operator or admin role and stores a simulation run and an evidence record
(the scenario itself only changes an isolated copy of the application state). --list works with any role.

Environment: DRI_URL (default http://127.0.0.1:8000), DRI_USER / DRI_PASSWORD (default operator / operator123).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("DRI_URL", "http://127.0.0.1:8000").rstrip("/")
USER = os.environ.get("DRI_USER", "operator")
PASSWORD = os.environ.get("DRI_PASSWORD", "operator123")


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
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        hint = " (running a simulation needs the operator or admin role)" if e.code == 403 else ""
        sys.exit(f"{method} {path} failed: HTTP {e.code} {detail}{hint}")
    except urllib.error.URLError as e:
        sys.exit(f"cannot reach {BASE}: {e.reason} (is the stack running? see RUN_GUIDE.md)")


def parse_params(pairs: list[str]) -> dict:
    params = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            sys.exit(f"--param expects key=value, got '{pair}'")
        params[key] = value  # the server converts numeric parameters itself
    return params


def print_scenarios(scenarios: list[dict]) -> None:
    for s in scenarios:
        params = ", ".join(f"{k} (default {v['default']})" for k, v in s["params"].items()) or "no parameters"
        print(f"{s['id']:<26} {s['name']}  [{params}]")


def main() -> None:
    ap = argparse.ArgumentParser(description="Run one DR-Intelligence scenario simulation.")
    ap.add_argument("scenario", nargs="?", help="scenario id (see --list)")
    ap.add_argument("--list", action="store_true", help="list the available scenarios and exit")
    ap.add_argument("--app", type=int, default=1, help="application id (default 1)")
    ap.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="scenario parameter (repeatable)")
    args = ap.parse_args()
    if not args.list and not args.scenario:
        ap.error("give a scenario id, or --list to see them")

    login = call("POST", "/auth/login", body={"username": USER, "password": PASSWORD})
    token = login["token"]
    try:
        scenarios = call("GET", "/scenarios", token)
        if args.list:
            print_scenarios(scenarios)
            return
        if args.scenario not in {s["id"] for s in scenarios}:
            print(f"unknown scenario '{args.scenario}'. Available scenarios:", file=sys.stderr)
            print_scenarios(scenarios)
            sys.exit(2)

        sim = call("POST", f"/applications/{args.app}/simulations", token,
                   {"scenario": args.scenario, "parameters": parse_params(args.param)})
        out = sim["predicted_outcome"]
        rd = out["readiness"]
        print(f"Simulation #{sim['id']}: {out['scenario_name']} on application {args.app}  (SIMULATED)")
        print(f"  parameters      : {json.dumps(sim['parameters'])}")
        print(f"  decision        : {sim['final_decision']}")
        print(f"  readiness       : {rd['score']}  ({rd['status']}, approved={rd['approved']})")
        print(f"  selected        : {out['optimization']['selected_strategy']}")
        print(f"  summary         : {sim['summary']}")
        failed = out["failed_checks"]  # every check whose status is not "pass"
        print(f"  checks not passed ({len(failed)}):")
        for c in failed:
            where = f" [{c['component']}]" if c.get("component") else ""
            mandatory = " mandatory" if c["mandatory"] else ""
            print(f"    {c['status'].upper():<4}{mandatory} {c['check_id']}{where}: {c['message']}")
        print(f"  outcome hash    : {sim['outcome_hash']}  (replay: POST /api/simulations/{sim['id']}/replay)")
    finally:
        call("POST", "/auth/logout", token)  # revoke the token


if __name__ == "__main__":
    main()
