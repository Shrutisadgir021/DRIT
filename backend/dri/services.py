"""Service layer: DB <-> engine glue, persistence of runs, evidence chain and audit log."""
from __future__ import annotations

import threading
import time

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import metrics
from .db import EVIDENCE_LOCK_ID, utcnow
from .engine.changes import Change, merge_results, plan_targeted
from .engine.checks import BackupVerifier, CheckResult, run_checks
from .engine.pipeline import evaluate_state
from .engine.state import AppState, BackupInfo, Comp, Dep, Env, Strategy
from .engine.util import jsonable, sha256_hex
from .models import (Application, AuditLog, Backup, ChangeEvent, Component, EvidenceRecord, ReadinessAssessment,
                     ValidationResult, ValidationRun)

_evidence_lock = threading.Lock()
GENESIS = "0" * 64


# ---------------------------------------------------------------------------- loading

def get_app(db: Session, app_id: int) -> Application:
    app = db.get(Application, app_id)
    if not app:
        raise HTTPException(404, f"application {app_id} not found")
    return app


def load_state(db: Session, app: Application, now=None) -> AppState:
    envs = {e.role: e for e in app.environments}
    if "primary" not in envs or "recovery" not in envs:
        raise HTTPException(409, "application must have a primary and a recovery environment")
    comps: dict[int, Comp] = {}
    for c in app.components:
        pr = next((r for r in c.resources if r.environment_id == envs["primary"].id), None)
        rr = next((r for r in c.resources if r.environment_id == envs["recovery"].id), None)
        comps[c.id] = Comp(
            id=c.id, key=c.key, name=c.name, type=c.type, required_config=list(c.required_config or []),
            recovery_vcpu=c.recovery_vcpu, data_size_gb=c.data_size_gb,
            primary_resource_id=pr.id if pr else None, recovery_resource_id=rr.id if rr else None,
            primary=jsonable(pr.attributes) if pr else {}, recovery=jsonable(rr.attributes) if rr else {},
        )
    backups = [BackupInfo(b.id, b.component_id, b.path, b.sha256, b.size_bytes, b.created_at)
               for c in app.components for b in c.backups]

    def env(e):
        return Env(e.id, e.role, e.provider, e.region, jsonable(e.attributes), e.simulation_mode)

    p = app.policy
    return AppState(
        app_id=app.id, name=app.name, active_site=app.active_site, now=now or utcnow(),
        policy={"max_rto_min": p.max_rto_min, "max_rpo_min": p.max_rpo_min, "budget": p.budget, "max_risk": p.max_risk,
                "currency": p.currency},
        pricing=dict(p.pricing or {}),
        primary_env=env(envs["primary"]), recovery_env=env(envs["recovery"]),
        components=comps,
        dependencies=[Dep(d.id, d.source_id, d.target_id, d.criticality) for d in app.dependencies],
        backups=backups,
        strategies=[Strategy(s.id, s.type, s.name, dict(s.params)) for s in sorted(app.strategies, key=lambda s: s.id)],
    )


def snapshot(state: AppState) -> dict:
    return {
        "environments": {str(state.primary_env.id): state.primary_env.attributes, str(state.recovery_env.id): state.recovery_env.attributes},
        "resources": {str(rid): attrs for c in state.components.values()
                      for rid, attrs in ((c.primary_resource_id, c.primary), (c.recovery_resource_id, c.recovery)) if rid},
        "backups": sorted(b.id for b in state.backups),
    }


# ---------------------------------------------------------------------------- evidence & audit

def add_evidence(db: Session, application_id: int | None, evidence_type: str, ref_type: str, ref_id: int | None,
                 result: str, payload: dict) -> EvidenceRecord:
    """Append to a SHA-256 hash chain so later tampering with any record is detectable."""
    payload = jsonable(payload)
    with _evidence_lock:
        if db.get_bind().dialect.name == "postgresql":
            # cross-process lock (API + Celery worker), released at commit
            db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": EVIDENCE_LOCK_ID})
        last = db.scalar(select(EvidenceRecord).order_by(EvidenceRecord.id.desc()).limit(1))
        prev = last.record_hash if last else GENESIS
        created = utcnow()
        ph = sha256_hex(payload)
        rh = sha256_hex({"prev": prev, "payload_hash": ph, "type": evidence_type, "ref": [ref_type, ref_id],
                         "result": result, "app": application_id, "created_at": created.isoformat()})
        rec = EvidenceRecord(application_id=application_id, evidence_type=evidence_type, ref_type=ref_type, ref_id=ref_id,
                             result=result, payload=payload, payload_hash=ph, prev_hash=prev, record_hash=rh, created_at=created)
        db.add(rec)
        db.commit()  # commit inside the lock so the chain cannot fork under concurrent writers
    return rec


def verify_evidence_chain(db: Session) -> dict:
    prev = GENESIS
    n = 0
    for rec in db.scalars(select(EvidenceRecord).order_by(EvidenceRecord.id)):
        n += 1
        ph = sha256_hex(rec.payload)
        rh = sha256_hex({"prev": prev, "payload_hash": ph, "type": rec.evidence_type, "ref": [rec.ref_type, rec.ref_id],
                         "result": rec.result, "app": rec.application_id, "created_at": rec.created_at.isoformat()})
        if rec.prev_hash != prev or rec.payload_hash != ph or rec.record_hash != rh:
            return {"valid": False, "records_checked": n, "first_invalid_id": rec.id}
        prev = rec.record_hash
    return {"valid": True, "records_checked": n, "head": prev}


def audit(db: Session, actor: str, action: str, target: str = "", outcome: str = "ok", details: dict | None = None):
    db.add(AuditLog(actor=actor, action=action, target=target, outcome=outcome, details=jsonable(details or {})))


# ---------------------------------------------------------------------------- validation

def persisted_verifier() -> BackupVerifier:
    """Verifier for runs whose results are stored: restore tests use the real restore engine (PostgreSQL if available)."""
    from .config import get_settings
    return BackupVerifier(restore_engine=get_settings().restore_engine_obj())


def _latest_run(db: Session, app_id: int) -> ValidationRun | None:
    return db.scalar(select(ValidationRun).where(ValidationRun.application_id == app_id, ValidationRun.status == "completed")
                     .order_by(ValidationRun.id.desc()).limit(1))


def latest_results(db: Session, app_id: int) -> list[CheckResult] | None:
    run = _latest_run(db, app_id)
    if not run:
        return None
    return [CheckResult(check_id=r.check_id, category=r.check_type, name=r.name, status=r.result, mandatory=r.mandatory,
                        message=r.message, component_id=r.component_id, component=r.component, scope=r.scope,
                        recommendation=r.recommendation, evidence=r.evidence, executed=r.executed) for r in run.results]


def _persist_run(db: Session, app: Application, state: AppState, kind: str, trigger: str, results: list[CheckResult],
                 executed: int, started: float, start_time, actor: str, plan: dict | None = None) -> ValidationRun:
    ev = evaluate_state(state, results)
    rd, opt = ev["readiness"], ev["optimization"]
    run = ValidationRun(application_id=app.id, kind=kind, trigger=trigger, start_time=start_time, status="completed",
                        checks_executed=executed, checks_total=len(results), optimization=jsonable(opt),
                        state_snapshot=jsonable(snapshot(state)), final_decision=ev["final_decision"])
    for r in results:
        run.results.append(ValidationResult(
            check_id=r.check_id, check_type=r.category, name=r.name, component_id=r.component_id, component=r.component,
            result=r.status, mandatory=r.mandatory, scope=r.scope, message=r.message, recommendation=r.recommendation,
            executed=r.executed, evidence=jsonable(r.evidence)))
    run.end_time = utcnow()
    run.duration_ms = round((time.perf_counter() - started) * 1000, 3)
    db.add(run)
    db.flush()
    details = {k: rd[k] for k in ("band", "category_scores", "weights", "scoped_blockers", "counts", "recommendations", "explanation")}
    if plan:
        details["targeted_plan"] = plan
    db.add(ReadinessAssessment(application_id=app.id, run_id=run.id, score=rd["score"], status=rd["status"],
                               approved=rd["approved"], blockers=jsonable(rd["blockers"]), details=jsonable(details)))
    # update backup integrity status from evidence
    for r in results:
        if r.category == "backup" and r.check_id.startswith("backup.integrity") and r.executed and r.evidence.get("backup_id"):
            b = db.get(Backup, r.evidence["backup_id"])
            if b:
                b.integrity_status = "valid" if r.status == "pass" else "invalid"
                b.last_verified_at = utcnow()
    recovery_points = [{"component": c.key, "backup_id": b.id, "recovery_point": b.created_at.isoformat() + "Z"}
                       for c in state.components.values() for b in state.backups_for(c.id)[:1]]
    add_evidence(db, app.id, f"validation_{kind}", "validation_run", run.id, ev["final_decision"], {
        "validation_id": run.id, "application_id": app.id, "application": app.name, "kind": kind, "trigger": trigger,
        "timestamp": run.end_time.isoformat() + "Z", "recovery_points": recovery_points,
        "readiness_score": rd["score"], "readiness_status": rd["status"],
        "passed_checks": [r.check_id for r in results if r.status == "pass"],
        "warning_checks": [r.check_id for r in results if r.status == "warn"],
        "failed_checks": [r.check_id for r in results if r.status == "fail"],
        "blockers": [b["check_id"] for b in rd["blockers"]],
        "selected_strategy": opt["selected_strategy"], "final_decision": ev["final_decision"],
        "checks_executed": executed, "checks_total": len(results), "simulated": True,
    })
    audit(db, actor, f"validation.{kind}", f"application:{app.id}", ev["final_decision"], {"run_id": run.id, "trigger": trigger})
    metrics.VALIDATIONS.labels(kind=kind).inc()
    metrics.CHECKS_EXECUTED.labels(kind=kind).inc(executed)
    metrics.READINESS.labels(application=app.name).set(rd["score"])
    return run


# set by failover/failback (or the split-brain simulator), never treated as configuration drift
ORCHESTRATOR_KEYS = {"serving_traffic", "fenced", "fence_epoch", "writer_epoch", "writes_since_fence"}


def diff_against_snapshot(state: AppState, snap: dict) -> list[tuple[Change, str, int]]:
    """Attribute differences between live (simulated) provider state and a validation snapshot."""
    from .engine.changes import diff_attributes

    out: list[tuple[Change, str, int]] = []
    for env in (state.primary_env, state.recovery_env):
        for k, o, n in diff_attributes(snap.get("environments", {}).get(str(env.id), {}), env.attributes):
            if k not in ORCHESTRATOR_KEYS:
                out.append((Change("environment", env.role, k, o, n), "environment", env.id))
    for c in state.components.values():
        for side, rid, attrs in (("primary", c.primary_resource_id, c.primary), ("recovery", c.recovery_resource_id, c.recovery)):
            if rid is None:
                continue
            prev = snap.get("resources", {}).get(str(rid))
            if prev is None:
                out.append((Change("resource", side, "resource_added", None, rid, c.id), "resource", rid))
                continue
            for k, o, n in diff_attributes(prev, attrs):
                if k not in ORCHESTRATOR_KEYS:
                    out.append((Change("resource", side, k, o, n, c.id), "resource", rid))
    return out


def _record_scanned(db: Session, app: Application, drift, occurred, run_id: int | None) -> list[ChangeEvent]:
    evs = []
    for ch, tt, tid in drift:
        e = ChangeEvent(application_id=app.id, target_type=tt, target_id=tid, component_id=ch.component_id, side=ch.side,
                        change_type=ch.key, old_value=jsonable(ch.old), new_value=jsonable(ch.new), source="scan",
                        occurred_at=occurred, validation_run_id=run_id)
        db.add(e)
        evs.append(e)
    if evs:
        metrics.CHANGES.labels(source="scan").inc(len(evs))
    db.commit()
    return evs


def run_full_validation(db: Session, app: Application, actor: str, trigger: str = "manual",
                        record_drift: bool = True) -> ValidationRun:
    """Full validation. Any out-of-band change since the previous run is recorded as a change event first,
    so a full run never silently absorbs drift into its new baseline."""
    start_time, started = utcnow(), time.perf_counter()
    state = load_state(db, app)
    last = _latest_run(db, app.id) if record_drift else None
    drift = diff_against_snapshot(state, last.state_snapshot or {}) if last else []
    results = run_checks(state, verifier=persisted_verifier())
    if drift:
        trigger = f"{trigger} (+{len(drift)} out-of-band change(s) detected)"
    run = _persist_run(db, app, state, "full", trigger, results, len(results), started, start_time, actor)
    db.commit()
    if drift:
        _record_scanned(db, app, drift, last.end_time or last.start_time, run.id)
    _alert(db, app, run)
    return run


def _alert(db: Session, app: Application, run: ValidationRun):
    """Webhook alert if readiness got worse (no-op unless DRI_ALERT_WEBHOOK_URL is set; never raises)."""
    from .alerts import notify_validation
    notify_validation(db, app, run)


def run_targeted_validation(db: Session, app: Application, changes: list[Change], actor: str, trigger: str) -> ValidationRun:
    previous = latest_results(db, app.id)
    if previous is None:
        return run_full_validation(db, app, actor, trigger=f"{trigger} (no baseline: full validation)")
    start_time, started = utcnow(), time.perf_counter()
    state = load_state(db, app)
    plan = plan_targeted(state, changes)
    fresh = run_checks(state, categories=set(plan["categories"]), component_ids=set(plan["component_ids"]),
                       include_env=plan["include_env"], verifier=persisted_verifier())
    merged = merge_results(previous, fresh, plan)
    plan["checks_full_equivalent"] = len(merged)
    run = _persist_run(db, app, state, "targeted", trigger, merged, len(fresh), started, start_time, actor, plan)
    db.commit()
    _alert(db, app, run)
    return run


def record_changes(db: Session, app: Application, changes: list[Change], source: str, target_type: str, target_id: int) -> list[ChangeEvent]:
    evs = []
    for ch in changes:
        e = ChangeEvent(application_id=app.id, target_type=target_type, target_id=target_id, component_id=ch.component_id,
                        side=ch.side, change_type=ch.key, old_value=jsonable(ch.old), new_value=jsonable(ch.new), source=source)
        db.add(e)
        evs.append(e)
    db.flush()
    return evs


def revalidate(db: Session, app_id: int, actor: str, what: str) -> ValidationRun:
    """Structural edits (policy, strategies, components, dependencies) invalidate the previous assessment:
    re-run a full validation so readiness never describes a configuration that no longer exists."""
    db.expire_all()
    return run_full_validation(db, get_app(db, app_id), actor, f"configuration change: {what}")


def _app_ids(session) -> list[int]:
    return list(session.scalars(select(Application.id).order_by(Application.id)))


def scan_all_apps(session_factory, actor: str) -> list[dict]:
    out = []
    with session_factory() as s:
        ids = _app_ids(s)
    for app_id in ids:
        with session_factory() as s:
            app = get_app(s, app_id)
            if app.active_site != "primary":
                out.append({"application_id": app_id, "skipped": "serving from recovery (failover in effect)"})
                continue
            evs, run, _ = scan_drift(s, app, actor)
            out.append({"application_id": app_id, "changes": len(evs), "validation_run_id": run.id if run else None})
    return out


def validate_all_apps(session_factory, actor: str, trigger: str) -> list[dict]:
    out = []
    with session_factory() as s:
        ids = _app_ids(s)
    for app_id in ids:
        with session_factory() as s:
            run = run_full_validation(s, get_app(s, app_id), actor, trigger)
            out.append({"application_id": app_id, "validation_run_id": run.id, "final_decision": run.final_decision})
    return out


SCAN_NOTE = "occurred_at for scanned changes is bounded by the previous validation time (upper bound on detection latency)"


def scan_drift(db: Session, app: Application, actor: str):
    """Compare live (simulated) provider state with the last validation snapshot; validate what changed.

    Returns (change_events, validation_run | None, note). Used by the API and the scheduled Celery job.
    """
    last = _latest_run(db, app.id)
    if not last:
        run = run_full_validation(db, app, actor, "change scan (no baseline)")
        return [], run, "no baseline snapshot; ran full validation"
    drift = diff_against_snapshot(load_state(db, app), last.state_snapshot or {})
    if not drift:
        return [], None, f"no drift detected since validation run #{last.id}"
    evs = _record_scanned(db, app, drift, last.end_time or last.start_time, None)
    changes = [ch for ch, _, _ in drift]
    run = run_targeted_validation(db, app, changes, actor, f"drift scan: {len(changes)} change(s)")
    for e in evs:
        e.validation_run_id = run.id
    db.commit()
    return evs, run, SCAN_NOTE


def component_for_resource(db: Session, resource) -> Component:
    return db.get(Component, resource.component_id)
