#!/usr/bin/env python3
"""Register the three case-study applications in a RUNNING DR-Intelligence stack (idempotent, stdlib only).

For each definition in experiments/case_studies/{gitlab_2017,facebook_2021,atlassian_2022}.json it sends the
"application" object unchanged to POST /api/applications (the same payload format the Register page sends) and then
POST /api/applications/{id}/validate (what the Register page does right after registering). An application whose
name already exists is skipped. Nothing else is called: no failover, no simulation, no attribute patch, and no other
application is touched.

The reference application (id 1, Banking API) is snapshotted before and after: name, definition fingerprint (environments,
policy, components, resources, dependencies, strategies and backups, without validation bookkeeping), latest readiness
and decision. The script exits with status 1 if its name or definition changed.

Usage (from the host; inside the Docker network use --base-url http://api:8000):
  python tools/register_case_studies.py [--base-url http://127.0.0.1:8000] [--username admin] [--out report.json]
  python tools/register_case_studies.py --snapshot-only      # only read the reference application, register nothing
The password is read from DRI_ADMIN_PASSWORD (default: the documented demo password admin123).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASE_DIR = ROOT / "experiments" / "case_studies"
CASE_IDS = ("gitlab_2017", "facebook_2021", "atlassian_2022")
REFERENCE_APP_ID = 1


class Api:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/") + "/api"
        self.token: str | None = None

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:  # noqa: S310 (URL given by the operator)
                raw = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:500]
            raise SystemExit(f"{method} {path} -> HTTP {e.code}: {detail}") from None
        return json.loads(raw) if raw else None


def definition_fingerprint(detail: dict) -> str:
    """SHA-256 of what defines an application (not its validation history)."""
    d = {k: detail.get(k) for k in ("id", "name", "owner", "description", "active_site", "environments", "policy",
                                    "dependencies", "strategies")}
    d["components"] = [{**{k: v for k, v in c.items() if k != "backups"},
                        "backups": [{k: b.get(k) for k in ("id", "file", "sha256", "size_bytes", "recovery_point")}
                                    for b in c.get("backups", [])]} for c in detail.get("components", [])]
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode("utf-8")).hexdigest()


def readiness_of(api: Api, app_id: int) -> dict:
    r = api.call("GET", f"/applications/{app_id}/readiness")
    if not r:
        return {"validated": False}
    rd = r.get("readiness") or {}
    return {"validated": True, "validation_run_id": r["id"], "validated_at": r.get("start_time"), "trigger": r.get("trigger"),
            "readiness_score": rd.get("score"), "readiness_status": rd.get("status"), "approved": rd.get("approved"),
            "final_decision": r.get("final_decision"), "selected_strategy": r.get("selected_strategy")}


def snapshot(api: Api, app_id: int) -> dict:
    d = api.call("GET", f"/applications/{app_id}")
    return {"id": d["id"], "name": d["name"], "definition_sha256": definition_fingerprint(d), **readiness_of(api, app_id)}


def load_payloads() -> list[tuple[str, dict]]:
    out = []
    for cid in CASE_IDS:
        d = json.loads((CASE_DIR / f"{cid}.json").read_text(encoding="utf-8"))
        out.append((cid, d["application"]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url", default=os.environ.get("DRI_BASE_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--username", default="admin")
    ap.add_argument("--snapshot-only", action="store_true", help="read the reference application only; register nothing")
    ap.add_argument("--out", type=Path, help="also write the report (JSON) to this file")
    a = ap.parse_args()

    api = Api(a.base_url)
    login = api.call("POST", "/auth/login", {"username": a.username,
                                             "password": os.environ.get("DRI_ADMIN_PASSWORD", "admin123")})
    api.token = login["token"]

    report: dict = {"base_url": a.base_url, "reference_before": snapshot(api, REFERENCE_APP_ID), "case_studies": []}
    if not a.snapshot_only:
        existing = {x["name"]: x["id"] for x in api.call("GET", "/applications")}
        for cid, payload in load_payloads():
            name = payload["name"]
            if name in existing:
                report["case_studies"].append({"case": cid, "name": name, "id": existing[name], "action": "skipped (exists)"})
                continue
            created = api.call("POST", "/applications", payload)
            api.call("POST", f"/applications/{created['id']}/validate")
            report["case_studies"].append({"case": cid, "name": name, "id": created["id"], "action": "registered and validated"})
        for row in report["case_studies"]:
            row.update(readiness_of(api, row["id"]))
        report["applications"] = [{"id": x["id"], "name": x["name"]} for x in api.call("GET", "/applications")]
    after = snapshot(api, REFERENCE_APP_ID)
    before = report["reference_before"]
    report["reference_after"] = after
    report["reference_unchanged"] = {
        "name": before["name"] == after["name"],
        "definition": before["definition_sha256"] == after["definition_sha256"],
        "readiness_status": before.get("readiness_status") == after.get("readiness_status"),
        "readiness_score": before.get("readiness_score") == after.get("readiness_score"),
        "final_decision": before.get("final_decision") == after.get("final_decision"),
        "same_validation_run": before.get("validation_run_id") == after.get("validation_run_id"),
    }
    text = json.dumps(report, indent=2)
    print(text)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    ok = report["reference_unchanged"]["name"] and report["reference_unchanged"]["definition"]
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
