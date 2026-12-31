"""Celery background jobs (enabled when DRI_REDIS_URL is set; used by the Docker stack).

worker:  celery -A dri.tasks worker --loglevel=info
beat:    celery -A dri.tasks beat --loglevel=info

Scheduled jobs give the "continuous validation" the PRD asks for:
  * drift scan of every application every DRI_DRIFT_SCAN_SECONDS (detects out-of-band changes)
  * full validation of every application every DRI_FULL_VALIDATION_MINUTES
Manual/change-triggered validation still runs synchronously in the API, so results are immediate.
"""
from __future__ import annotations

from celery import Celery
from celery.signals import worker_process_init

from . import db
from .config import get_settings

SCHEDULER_ACTOR = "scheduler"

_s = get_settings()
celery_app = Celery("dri", broker=_s.redis_url or "memory://", backend=_s.redis_url or "cache+memory://")
celery_app.conf.update(
    task_serializer="json", result_serializer="json", accept_content=["json"], timezone="UTC",
    task_acks_late=True, worker_prefetch_multiplier=1, result_expires=3600,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "drift-scan-all": {"task": "dri.drift_scan_all", "schedule": float(_s.drift_scan_seconds)},
        "full-validation-all": {"task": "dri.full_validation_all", "schedule": float(_s.full_validation_minutes * 60)},
    },
)

_configured = False


def _ensure_db():
    global _configured
    if not _configured:
        s = get_settings()
        s.ensure_dirs()
        db.configure(s.database_url)
        _configured = True


@worker_process_init.connect
def _init_worker(**_):
    _ensure_db()


@celery_app.task(name="dri.validate_app")
def validate_app(app_id: int, actor: str, trigger: str = "async job") -> dict:
    _ensure_db()
    from .services import get_app, run_full_validation
    with db.SessionLocal() as session:
        run = run_full_validation(session, get_app(session, app_id), actor, trigger)
        return {"validation_run_id": run.id, "final_decision": run.final_decision}


@celery_app.task(name="dri.drift_scan_all")
def drift_scan_all(actor: str = SCHEDULER_ACTOR) -> list[dict]:
    _ensure_db()
    from .services import scan_all_apps
    return [r for r in scan_all_apps(db.SessionLocal, actor) if "skipped" not in r]


@celery_app.task(name="dri.full_validation_all")
def full_validation_all(actor: str = SCHEDULER_ACTOR, trigger: str = "scheduled full validation") -> list[dict]:
    _ensure_db()
    from .services import validate_all_apps
    return validate_all_apps(db.SessionLocal, actor, trigger)

def jobs_status() -> dict:
    s = get_settings()
    if not s.redis_url:
        return {"enabled": False, "reason": "DRI_REDIS_URL not set (local mode: validations run in-process)"}
    try:
        workers = celery_app.control.inspect(timeout=1.0).ping() or {}
    except Exception as e:  # broker unreachable
        return {"enabled": True, "broker_ok": False, "error": str(e), "workers": []}
    return {"enabled": True, "broker_ok": True, "workers": sorted(workers),
            "schedule": {"drift_scan_seconds": s.drift_scan_seconds, "full_validation_minutes": s.full_validation_minutes}}
