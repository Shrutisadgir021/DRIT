"""End-to-end check of the running Docker stack.

Usage: python scripts/stack_check.py [base_url]
Verifies: PostgreSQL in use, Celery worker reachable, async validation job, scheduled drift scan
detecting an out-of-band change, failover/failback, evidence chain, Prometheus scrape and Grafana.
Exit code 1 on the first failed check.
"""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PROM = "http://127.0.0.1:9090"
GRAFANA = "http://127.0.0.1:3000"
results = []


def call(method, url, body=None, token=None, raw=False):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
        return data if raw else json.loads(data or b"null")


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not cond:
        sys.exit(1)


def wait(pred, timeout, step=2):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


tok = call("POST", f"{BASE}/api/auth/login", {"username": "admin", "password": "admin123"})["token"]
api = lambda m, p, b=None: call(m, f"{BASE}/api{p}", b, tok)  # noqa: E731

sysinfo = api("GET", "/system")
check("database is PostgreSQL", sysinfo["database"] == "postgresql", sysinfo["database"])
check("Celery worker reachable", sysinfo["jobs"].get("broker_ok") and sysinfo["jobs"]["workers"], str(sysinfo["jobs"].get("workers")))

app = api("GET", "/applications")[0]
app_id = app["id"]
detail = api("GET", f"/applications/{app_id}")
if detail["active_site"] != "primary":  # leftover from a previous run
    api("POST", f"/applications/{app_id}/simulator/restore-primary")
    api("POST", f"/applications/{app_id}/failback", {"confirm": True, "reason": "stack_check reset"})

job = api("POST", f"/applications/{app_id}/validate/async")
done = wait(lambda: (lambda j: j if j["status"] in ("SUCCESS", "FAILURE") else None)(api("GET", f"/jobs/{job['job_id']}")), 60)
check("async validation job ran on worker", done and done["status"] == "SUCCESS", json.dumps(done.get("result") if done else None))
check("async validation approvable", done["result"]["final_decision"] == "RECOVERY_APPROVABLE")

# out-of-band change -> scheduled drift scan (Celery beat) must detect it without any API call
comp = next(c for c in detail["components"] if c["key"] == "auth")
rid = comp["resources"]["recovery"]["id"]
before = {c["id"] for c in api("GET", f"/applications/{app_id}/changes")}
api("PATCH", f"/simulator/resource/{rid}", {"attributes": {"credential_valid": False}})
try:
    interval = sysinfo["jobs"]["schedule"]["drift_scan_seconds"]
    found = wait(lambda: [c for c in api("GET", f"/applications/{app_id}/changes")
                          if c["id"] not in before and c["source"] == "scan" and c["change_type"] == "credential_valid"
                          and c["validation_run_id"]], interval * 2 + 30, step=3)
    check("scheduled job detected out-of-band change", found, f"within {interval}s schedule")
    run = api("GET", f"/validation-runs/{found[0]['validation_run_id']}")
    check("detected drift blocks recovery", run["final_decision"] == "RECOVERY_BLOCKED",
          f"{run['kind']} run, {run['checks_executed']}/{run['checks_total']} checks, trigger: {run['trigger']}")
finally:
    api("PATCH", f"/resources/{rid}", {"attributes": {"credential_valid": True}})  # always restore

api("POST", f"/applications/{app_id}/simulator/disaster", {"scope": "region"})
ex = api("POST", f"/applications/{app_id}/failover", {"confirm": True, "reason": "stack_check"})
check("failover completed", ex["status"] == "completed", f"{ex['strategy']} RTO pred {ex['predicted_rto_min']} / sim {ex['actual_rto_min']}")
api("POST", f"/applications/{app_id}/simulator/restore-primary")
fb = api("POST", f"/applications/{app_id}/failback", {"confirm": True, "reason": "stack_check"})
check("failback completed", fb["status"] == "completed")

pdf = call("GET", f"{BASE}/api/executions/{ex['id']}/report?format=pdf", token=tok, raw=True)
check("PDF report generated", pdf[:5] == b"%PDF-", f"{len(pdf)} bytes")
chain = api("GET", "/evidence-chain/verify")
check("evidence hash chain intact", chain["valid"], f"{chain['records_checked']} records")

html = call("GET", f"{BASE}/", raw=True)
check("dashboard served", b'<div id="root">' in html)

prom = wait(lambda: (lambda r: r if r["data"]["result"] else None)(
    call("GET", f"{PROM}/api/v1/query?query=dri_readiness_score")), 60, step=5)
check("Prometheus scraping readiness metric", prom, prom["data"]["result"][0]["value"][1] if prom else "")
health = call("GET", f"{GRAFANA}/api/health")
check("Grafana healthy", health.get("database") == "ok", health.get("version", ""))
req = urllib.request.Request(f"{GRAFANA}/api/dashboards/uid/dri-overview")
import base64  # noqa: E402
import os  # noqa: E402
req.add_header("Authorization", "Basic " + base64.b64encode(f"admin:{os.environ.get('GRAFANA_ADMIN_PASSWORD', 'admin')}".encode()).decode())
with urllib.request.urlopen(req, timeout=10) as r:
    dash = json.loads(r.read())
check("Grafana dashboard provisioned", dash["dashboard"]["title"] == "DR-Intelligence overview")

print(f"\nStack check passed: {len(results)} checks.")
