"""Webhook alerts after validation runs (DRI_ALERT_WEBHOOK_URL), against a local stub HTTP server."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from dri import alerts
from dri.config import Settings, get_settings

from .conftest import resource_id


class _Hook(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.received.append({"path": self.path, "content_type": self.headers.get("Content-Type"),
                                     "json": json.loads(body)})
        if self.server.delay:
            time.sleep(self.server.delay)
        try:
            self.send_response(self.server.status)
            self.end_headers()
        except OSError:  # client gave up (timeout test)
            pass

    def log_message(self, *args):
        pass


@pytest.fixture()
def hook():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Hook)
    srv.daemon_threads = True
    srv.received, srv.status, srv.delay = [], 204, 0
    srv.url = f"http://127.0.0.1:{srv.server_address[1]}/hook/secret-token-123"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _enable(url, fmt="generic", min_drop=5.0):
    s = get_settings()
    s.alert_webhook_url, s.alert_format, s.alert_min_drop = url, fmt, min_drop


def _break_auth_credential(client, operator, app_detail):
    rid = resource_id(app_detail, "auth", "recovery")
    r = client.patch(f"/api/resources/{rid}", json={"attributes": {"credential_valid": False}}, headers=operator)
    assert r.status_code == 200, r.text
    return r.json()["validation_run"]


def _alert_audits(client, admin):
    return [entry for entry in client.get("/api/audit", headers=admin).json() if entry["action"] == "alert.send"]


def test_alerts_disabled_by_default(client, admin, operator, app_detail, monkeypatch):
    calls = []
    monkeypatch.setattr(alerts, "_post", lambda *a, **k: calls.append(a) or 200)
    assert client.post("/api/applications/1/validate", headers=operator).json()["final_decision"] == "RECOVERY_APPROVABLE"
    assert _break_auth_credential(client, operator, app_detail)["final_decision"] == "RECOVERY_BLOCKED"
    assert calls == [] and _alert_audits(client, admin) == []
    s = client.get("/api/system", headers=admin).json()
    assert s["alerts"] == {"enabled": False, "format": "generic", "min_drop": 5.0}
    r = client.post("/api/alerts/test", headers=admin)
    assert r.status_code == 503 and "disabled" in r.json()["detail"]


def test_decision_worsening_sends_alert(client, admin, operator, app_detail, hook):
    client.post("/api/applications/1/validate", headers=operator)
    _enable(hook.url)
    run = _break_auth_credential(client, operator, app_detail)
    assert run["final_decision"] == "RECOVERY_BLOCKED"
    assert len(hook.received) == 1
    got = hook.received[0]
    assert got["path"] == "/hook/secret-token-123" and got["content_type"] == "application/json"
    p = got["json"]
    assert p["event"] == "dri.readiness_degraded" and p["simulated"] is True
    assert p["application"] == {"id": 1, "name": "Banking API"} and p["run_id"] == run["id"]
    assert p["decision"] == {"before": "RECOVERY_APPROVABLE", "after": "RECOVERY_BLOCKED"}
    assert "decision_worse" in p["reasons"] and "check_now_failing" in p["reasons"]
    assert "security.secret:auth" in p["newly_failing_checks"]
    assert p["link"] == "/#/apps/1"
    assert "Banking API" in p["text"] and "RECOVERY_APPROVABLE -> RECOVERY_BLOCKED" in p["text"]
    assert "security.secret:auth" in p["text"] and "/#/apps/1" in p["text"]
    (a,) = _alert_audits(client, admin)
    assert a["outcome"] == "sent" and a["target"] == "application:1" and a["details"]["run_id"] == run["id"]
    # the webhook URL is a secret: not in the audit log, not in /system
    assert "secret-token-123" not in json.dumps(client.get("/api/audit", headers=admin).json())
    s = client.get("/api/system", headers=admin)
    assert s.json()["alerts"]["enabled"] is True and "secret-token-123" not in s.text


def test_no_alert_when_nothing_got_worse(client, admin, operator, app_detail, hook):
    _enable(hook.url)
    for _ in range(3):
        client.post("/api/applications/1/validate", headers=operator)
    run = _break_auth_credential(client, operator, app_detail)
    assert len(hook.received) == 1  # only the worsening run
    # still blocked, same failing checks: no second alert
    client.post("/api/applications/1/validate", headers=operator)
    # recovery (credential restored) is an improvement: no alert
    rid = resource_id(app_detail, "auth", "recovery")
    client.patch(f"/api/resources/{rid}", json={"attributes": {"credential_valid": True}}, headers=operator)
    assert len(hook.received) == 1 and hook.received[0]["json"]["run_id"] == run["id"]


def test_delivery_failure_is_swallowed_and_audited(client, admin, operator, app_detail, hook):
    client.post("/api/applications/1/validate", headers=operator)
    hook.status = 500
    _enable(hook.url)
    assert _break_auth_credential(client, operator, app_detail)["final_decision"] == "RECOVERY_BLOCKED"
    (a,) = _alert_audits(client, admin)
    assert a["outcome"] == "failed" and a["details"]["error"] == "HTTP 500"
    assert "secret-token-123" not in json.dumps(a)


def test_slow_webhook_times_out_without_breaking_validation(client, admin, operator, app_detail, hook, monkeypatch):
    client.post("/api/applications/1/validate", headers=operator)
    monkeypatch.setattr(alerts, "TIMEOUT_S", 0.3)
    hook.delay = 2.0
    _enable(hook.url)
    t0 = time.perf_counter()
    assert _break_auth_credential(client, operator, app_detail)["final_decision"] == "RECOVERY_BLOCKED"
    assert time.perf_counter() - t0 < 1.9
    (a,) = _alert_audits(client, admin)
    assert a["outcome"] == "failed" and "timed out" in a["details"]["error"].lower()


def test_sender_exception_is_swallowed(client, admin, operator, app_detail, monkeypatch):
    def boom(*a, **k):
        raise ConnectionRefusedError("refused")
    monkeypatch.setattr(alerts, "_post", boom)
    client.post("/api/applications/1/validate", headers=operator)
    _enable("https://hooks.example.invalid/x")
    assert _break_auth_credential(client, operator, app_detail)["final_decision"] == "RECOVERY_BLOCKED"
    (a,) = _alert_audits(client, admin)
    assert a["outcome"] == "failed" and "ConnectionRefusedError" in a["details"]["error"]


@pytest.mark.parametrize("fmt,key", [("slack", "text"), ("discord", "content")])
def test_chat_payload_shapes_and_test_endpoint(client, admin, operator, hook, fmt, key):
    _enable(hook.url, fmt)
    assert client.post("/api/alerts/test", headers=operator).status_code == 403
    r = client.post("/api/alerts/test", headers=admin)
    assert r.status_code == 200
    assert r.json() == {"sent": True, "http_status": 204, "format": fmt}
    (got,) = hook.received
    assert list(got["json"]) == [key] and "test alert" in got["json"][key]
    (a,) = _alert_audits(client, admin)
    assert a["actor"] == "admin" and a["outcome"] == "sent" and a["details"]["test"] is True


def test_test_endpoint_reports_failure(client, admin, hook):
    hook.status = 404
    _enable(hook.url)
    r = client.post("/api/alerts/test", headers=admin)
    assert r.status_code == 200 and r.json()["sent"] is False and r.json()["error"] == "HTTP 404"


def test_payload_builders():
    fields = {"event": "dri.readiness_degraded", "run_id": 7}
    assert alerts.build_payload("slack", "hello", fields) == {"text": "hello"}
    assert alerts.build_payload("discord", "hello", fields) == {"content": "hello"}
    assert len(alerts.build_payload("discord", "x" * 5000)["content"]) == 2000
    assert alerts.build_payload("generic", "hello", fields) == {"event": "dri.readiness_degraded", "run_id": 7, "text": "hello"}


def test_evaluate_rules():
    prev = {"decision": "RECOVERY_APPROVABLE", "score": 97.0, "checks": {"a": "pass", "b": "warn", "c": "pass"}}
    same = {**prev, "checks": dict(prev["checks"])}
    assert alerts.evaluate(None, same, 5) is None
    assert alerts.evaluate(prev, same, 5) is None
    assert alerts.evaluate(prev, {**same, "score": 92.5}, 5) is None  # 4.5 < 5 points
    assert alerts.evaluate(prev, {**same, "score": 92.0}, 5)["reasons"] == ["readiness_drop"]
    assert alerts.evaluate(prev, {**same, "checks": {"a": "warn", "b": "fail", "c": "pass"}}, 5) is None  # no pass -> fail
    r = alerts.evaluate(prev, {**same, "checks": {"a": "fail", "b": "warn", "c": "fail"}}, 5)
    assert r["reasons"] == ["check_now_failing"] and r["newly_failing"] == ["a", "c"]
    assert alerts.evaluate(prev, {**same, "decision": "NO_FEASIBLE_STRATEGY"}, 5)["reasons"] == ["decision_worse"]
    blocked = {**prev, "decision": "RECOVERY_BLOCKED"}
    assert alerts.evaluate(blocked, {**blocked, "decision": "NO_FEASIBLE_STRATEGY"}, 5) is None  # an improvement
    assert alerts.evaluate({**prev, "decision": "NO_FEASIBLE_STRATEGY"}, blocked, 5)["reasons"] == ["decision_worse"]


@pytest.mark.parametrize("url", ["ftp://example.com/hook", "file:///etc/passwd", "javascript:alert(1)", "http://",
                                 "example.com/hook", "gopher://example.com/"])
def test_invalid_webhook_url_rejected(tmp_path, url):
    with pytest.raises(ValueError, match="DRI_ALERT_WEBHOOK_URL"):
        Settings(data_dir=tmp_path, alert_webhook_url=url)


def test_webhook_settings_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DRI_ALERT_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/x")
    monkeypatch.setenv("DRI_ALERT_FORMAT", "Slack")
    monkeypatch.setenv("DRI_ALERT_MIN_DROP", "2.5")
    s = Settings(data_dir=tmp_path)
    assert (s.alert_webhook_url, s.alert_format, s.alert_min_drop) == ("https://hooks.slack.com/services/T/B/x", "slack", 2.5)
    monkeypatch.setenv("DRI_ALERT_FORMAT", "teams")
    with pytest.raises(ValueError, match="DRI_ALERT_FORMAT"):
        Settings(data_dir=tmp_path)
    monkeypatch.setenv("DRI_ALERT_FORMAT", "generic")
    monkeypatch.setenv("DRI_ALERT_WEBHOOK_URL", "ftp://example.com/")
    with pytest.raises(ValueError):
        Settings(data_dir=tmp_path)
    monkeypatch.delenv("DRI_ALERT_WEBHOOK_URL")
    assert Settings(data_dir=tmp_path).alert_webhook_url is None
