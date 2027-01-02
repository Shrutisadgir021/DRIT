"""Webhook alerts when an application's recovery readiness gets worse.

Opt-in: nothing is sent unless DRI_ALERT_WEBHOOK_URL is set. After every completed validation run the new run is
compared with the previous completed run of the same application; an alert is sent when

* the final decision got worse (RECOVERY_APPROVABLE < NO_FEASIBLE_STRATEGY < RECOVERY_BLOCKED),
* the readiness score dropped by at least DRI_ALERT_MIN_DROP points, or
* a check that passed in the previous run fails now.

Delivery never breaks a validation: the HTTP call has a 3 s timeout, every exception is caught and logged, and the
outcome (sent / failed) is written to the audit log. The webhook URL is treated as a secret: it is never logged,
audited or returned by the API.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import utcnow
from .models import Application, ReadinessAssessment, ValidationRun

log = logging.getLogger("dri.alerts")

TIMEOUT_S = 3.0
ACTOR = "alerts"
# higher = worse; unknown decisions rank as the worst
DECISION_RANK = {"RECOVERY_APPROVABLE": 0, "NO_FEASIBLE_STRATEGY": 1, "RECOVERY_BLOCKED": 2}


def status() -> dict:
    """What GET /api/system shows. Deliberately without the URL (webhook URLs embed credentials)."""
    s = get_settings()
    return {"enabled": bool(s.alert_webhook_url), "format": s.alert_format, "min_drop": s.alert_min_drop}


def app_link(app_id: int) -> str:
    """Dashboard path of the application (hash route of the React app)."""
    return f"/#/apps/{app_id}"


# ---------------------------------------------------------------------------- pure decision logic

def _rank(decision: str | None) -> int:
    return DECISION_RANK.get(decision or "", max(DECISION_RANK.values()))


def evaluate(prev: dict | None, new: dict, min_drop: float) -> dict | None:
    """Compare two run summaries {"decision", "score", "checks": {check_id: status}}.

    Returns None when nothing got worse, otherwise the reasons and the newly failing checks.
    """
    if prev is None:
        return None
    reasons = []
    if _rank(new["decision"]) > _rank(prev["decision"]):
        reasons.append("decision_worse")
    drop = None
    if prev.get("score") is not None and new.get("score") is not None:
        drop = round(prev["score"] - new["score"], 2)
        if drop >= min_drop and drop > 0:
            reasons.append("readiness_drop")
    newly_failing = sorted(c for c, st in new["checks"].items() if st == "fail" and prev["checks"].get(c) == "pass")
    if newly_failing:
        reasons.append("check_now_failing")
    if not reasons:
        return None
    return {"reasons": reasons, "score_drop": drop, "newly_failing": newly_failing}


def build_text(app_name: str, app_id: int, prev: dict, new: dict, result: dict) -> str:
    lines = [f"DR-Intelligence: recovery readiness of {app_name} got worse (simulated environment)",
             f"Decision: {prev['decision']} -> {new['decision']}",
             f"Readiness: {prev.get('score')} -> {new.get('score')}"]
    if result["newly_failing"]:
        shown = result["newly_failing"][:10]
        more = len(result["newly_failing"]) - len(shown)
        lines.append("Newly failing checks: " + ", ".join(shown) + (f" (+{more} more)" if more > 0 else ""))
    lines.append(f"Validation run #{new['run_id']} (previous #{prev['run_id']}). Open: {app_link(app_id)}")
    return "\n".join(lines)


def build_payload(fmt: str, text: str, fields: dict | None = None) -> dict:
    """Payload shape per webhook flavour: Slack {"text"}, Discord {"content"}, generic JSON with all fields."""
    if fmt == "slack":
        return {"text": text}
    if fmt == "discord":
        return {"content": text[:2000]}  # Discord rejects longer messages
    return {**(fields or {}), "text": text}


# ---------------------------------------------------------------------------- delivery

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Webhooks do not need redirects; refusing them keeps the request on the configured http(s) URL."""

    def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _post(url: str, payload: dict, timeout: float) -> int:
    """POST JSON, return the HTTP status. Raises on network errors and non-2xx responses."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "DR-Intelligence-alerts"})
    with _opener.open(req, timeout=timeout) as resp:
        return resp.status


def _safe_error(e: Exception, url: str) -> str:
    if isinstance(e, urllib.error.HTTPError):
        msg = f"HTTP {e.code}"
    elif isinstance(e, urllib.error.URLError):
        msg = f"{type(e).__name__}: {e.reason}"
    else:
        msg = f"{type(e).__name__}: {e}"
    return msg.replace(url, "<webhook>")[:300]


def deliver(payload: dict) -> dict:
    """Send one payload to the configured webhook. Never raises."""
    s = get_settings()
    url = s.alert_webhook_url
    if not url:
        return {"sent": False, "error": "alerts disabled (DRI_ALERT_WEBHOOK_URL not set)"}
    try:
        code = _post(url, payload, TIMEOUT_S)
        if not 200 <= code < 300:
            raise RuntimeError(f"HTTP {code}")
        return {"sent": True, "http_status": code}
    except Exception as e:  # noqa: BLE001  (alerting must never break the caller)
        err = _safe_error(e, url)
        log.warning("alert delivery failed: %s", err)
        return {"sent": False, "error": err}


# ---------------------------------------------------------------------------- hook called after validation runs

def _summary(db: Session, run: ValidationRun) -> dict:
    ra = db.scalar(select(ReadinessAssessment).where(ReadinessAssessment.run_id == run.id))
    return {"run_id": run.id, "decision": run.final_decision, "score": ra.score if ra else None,
            "checks": {r.check_id: r.result for r in run.results}}


def notify_validation(db: Session, app: Application, run: ValidationRun) -> dict | None:
    """Compare `run` with the previous completed run of the application and send an alert if it got worse.

    Called after the run is committed. Returns the delivery result, or None when disabled / nothing to report.
    Never raises.
    """
    s = get_settings()
    if not s.alert_webhook_url:
        return None
    try:
        prev_run = db.scalar(select(ValidationRun).where(ValidationRun.application_id == app.id,
                                                         ValidationRun.status == "completed", ValidationRun.id < run.id)
                             .order_by(ValidationRun.id.desc()).limit(1))
        if prev_run is None:
            return None
        prev, new = _summary(db, prev_run), _summary(db, run)
        result = evaluate(prev, new, s.alert_min_drop)
        if result is None:
            return None
        text = build_text(app.name, app.id, prev, new, result)
        fields = {"event": "dri.readiness_degraded", "application": {"id": app.id, "name": app.name},
                  "run_id": run.id, "previous_run_id": prev_run.id, "run_kind": run.kind, "trigger": run.trigger,
                  "decision": {"before": prev["decision"], "after": new["decision"]},
                  "readiness": {"before": prev["score"], "after": new["score"]},
                  "reasons": result["reasons"], "newly_failing_checks": result["newly_failing"],
                  "link": app_link(app.id), "timestamp": utcnow().isoformat() + "Z", "simulated": True}
        out = deliver(build_payload(s.alert_format, text, fields))
        _audit(db, f"application:{app.id}", out, {"run_id": run.id, "previous_run_id": prev_run.id,
                                                   "reasons": result["reasons"], "format": s.alert_format})
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("alert evaluation failed for application %s: %s", app.id, type(e).__name__)
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


def send_test(db: Session, actor: str) -> dict:
    """POST /api/alerts/test: send a test message to the configured webhook."""
    s = get_settings()
    text = "DR-Intelligence test alert: the webhook is configured correctly (simulated environment)."
    fields = {"event": "dri.test", "timestamp": utcnow().isoformat() + "Z", "simulated": True}
    out = deliver(build_payload(s.alert_format, text, fields))
    _audit(db, "webhook", out, {"test": True, "format": s.alert_format}, actor=actor)
    return {**out, "format": s.alert_format}


def _audit(db: Session, target: str, out: dict, details: dict, actor: str = ACTOR):
    from .services import audit
    audit(db, actor, "alert.send", target, "sent" if out.get("sent") else "failed",
          {**details, **({"error": out["error"]} if out.get("error") else {"http_status": out.get("http_status")})})
    db.commit()
