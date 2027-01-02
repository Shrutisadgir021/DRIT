"""REST API (all routes under /api)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import __version__, alerts, ledger, metrics, orchestrator, reports
from .config import get_settings
from .db import get_session, utcnow
from .engine.changes import CHANGE_MATRIX, Change, diff_attributes
from .engine.checks import BackupVerifier
from .engine.cost import DEFAULT_PRICING
from .engine.graph import graph_view
from .engine.pipeline import evaluate_state
from .engine.simulator import SCENARIOS, ScenarioError, run_simulation
from .engine.state import AppState
from .models import (Application, AuditLog, Backup, ChangeEvent, CloudEnvironment, Component, Dependency, EvidenceRecord,
                     ReadinessAssessment, RecoveryExecution, RecoveryStrategy, Resource, SimulationRun, TwinRun, User,
                     ValidationRun)
from .registry import add_component, add_dependency, create_backup, delete_component, register_application, update_component
from .engine.util import jsonable
from .schemas import (ApplicationIn, AttributesPatch, BackupCreateIn, ComponentAddIn, ComponentUpdateIn, DependencyIn,
                      DisasterIn, ImpactIn, LedgerFaultIn, LedgerTrafficIn, LedgerWriteIn, LoginIn, ParametricIn,
                      PasswordChangeIn, PolicyIn, PrimaryWritesIn, RecoveryActionIn, ResolveIn, SensitivityIn,
                      ResearchIn, SimulationIn,
                      StrategyUpdateIn, TwinIn, TwinMatrixIn, UserCreateIn, UserUpdateIn)
from .security import ROLE_LEVEL, LoginLimiter, current_user, hash_password, issue_token, require, revoke_token, verify_password
from .services import (add_evidence, audit, get_app, load_state, record_changes, revalidate, run_full_validation,
                       run_targeted_validation, scan_all_apps, scan_drift, validate_all_apps, verify_evidence_chain)

router = APIRouter(prefix="/api")
viewer, operator, admin = require("viewer"), require("operator"), require("admin")


def iso(dt):
    return dt.isoformat() + "Z" if dt else None


# ---------------------------------------------------------------------------- serializers

def ser_app_summary(db: Session, a: Application) -> dict:
    ra = db.scalar(select(ReadinessAssessment).where(ReadinessAssessment.application_id == a.id)
                   .order_by(ReadinessAssessment.id.desc()).limit(1))
    envs = {e.role: e for e in a.environments}
    return {
        "id": a.id, "name": a.name, "owner": a.owner, "active_site": a.active_site,
        "primary": f"{envs['primary'].provider}/{envs['primary'].region}" if "primary" in envs else None,
        "recovery": f"{envs['recovery'].provider}/{envs['recovery'].region}" if "recovery" in envs else None,
        "components": len(a.components),
        "readiness": {"score": ra.score, "status": ra.status, "approved": ra.approved, "at": iso(ra.created_at)} if ra else None,
    }


def ser_app(db: Session, a: Application) -> dict:
    envs = {e.role: e for e in a.environments}
    comps = []
    for c in sorted(a.components, key=lambda c: c.key):
        res = {r.environment.role: r for r in c.resources}
        comps.append({
            "id": c.id, "key": c.key, "name": c.name, "type": c.type, "required_config": c.required_config,
            "recovery_vcpu": c.recovery_vcpu, "data_size_gb": c.data_size_gb,
            "resources": {role: {"id": r.id, "environment_id": r.environment_id, "configuration_reference": r.configuration_reference,
                                 "attributes": r.attributes} for role, r in res.items()},
            "backups": [ser_backup(b) for b in sorted(c.backups, key=lambda b: b.created_at, reverse=True)],
        })
    by_id = {c.id: c.key for c in a.components}
    p = a.policy
    return {
        **ser_app_summary(db, a), "description": a.description, "created_at": iso(a.created_at),
        "environments": {role: {"id": e.id, "provider": e.provider, "region": e.region, "account_reference": e.account_reference,
                                "simulation_mode": e.simulation_mode, "attributes": e.attributes} for role, e in envs.items()},
        "policy": {"max_rto_min": p.max_rto_min, "max_rpo_min": p.max_rpo_min, "budget": p.budget, "max_risk": p.max_risk,
                   "currency": p.currency, "pricing": p.pricing, "pricing_effective": {**DEFAULT_PRICING, **(p.pricing or {})}},
        "components": comps,
        "dependencies": [{"id": d.id, "source": by_id[d.source_id], "target": by_id[d.target_id], "criticality": d.criticality}
                         for d in a.dependencies],
        "strategies": [{"id": s.id, "type": s.type, "name": s.name, "params": s.params} for s in sorted(a.strategies, key=lambda s: s.id)],
    }


def ser_backup(b: Backup) -> dict:
    return {"id": b.id, "component_id": b.component_id, "file": b.path.replace("\\", "/").rsplit("/", 1)[-1], "sha256": b.sha256,
            "size_bytes": b.size_bytes, "recovery_point": iso(b.created_at), "integrity_status": b.integrity_status,
            "last_verified_at": iso(b.last_verified_at)}


def ser_run(db: Session, run: ValidationRun, full: bool = True) -> dict:
    ra = db.scalar(select(ReadinessAssessment).where(ReadinessAssessment.run_id == run.id))
    out = {
        "id": run.id, "application_id": run.application_id, "kind": run.kind, "trigger": run.trigger, "status": run.status,
        "start_time": iso(run.start_time), "end_time": iso(run.end_time), "duration_ms": run.duration_ms,
        "checks_executed": run.checks_executed, "checks_total": run.checks_total, "final_decision": run.final_decision,
        "simulated": run.simulated, "selected_strategy": run.optimization.get("selected_strategy"),
        "readiness": {"score": ra.score, "status": ra.status, "approved": ra.approved, "blockers": ra.blockers, **ra.details} if ra else None,
    }
    if full:
        out["results"] = [{"check_id": r.check_id, "category": r.check_type, "name": r.name, "component": r.component,
                           "result": r.result, "mandatory": r.mandatory, "scope": r.scope, "message": r.message,
                           "recommendation": r.recommendation, "executed": r.executed, "evidence": r.evidence} for r in run.results]
        out["optimization"] = run.optimization
    return out


def ser_sim(s: SimulationRun, full=True) -> dict:
    o = {"id": s.id, "application_id": s.application_id, "scenario": s.scenario_type, "parameters": s.parameters,
         "reference_time": iso(s.reference_time), "outcome_hash": s.outcome_hash, "created_at": iso(s.created_at),
         "simulated": True, "summary": s.predicted_outcome.get("summary"), "final_decision": s.predicted_outcome.get("final_decision")}
    if full:
        o["predicted_outcome"] = s.predicted_outcome
    return o


def ser_exec(e: RecoveryExecution) -> dict:
    return {"id": e.id, "application_id": e.application_id, "kind": e.kind, "strategy": e.strategy_type, "status": e.status,
            "reason": e.reason, "approved_by": e.approved_by, "predicted_rto_min": e.predicted_rto_min, "actual_rto_min": e.actual_rto_min,
            "predicted_rpo_min": e.predicted_rpo_min, "actual_rpo_min": e.actual_rpo_min, "timing_source": e.timing_source,
            "steps": e.steps, "details": e.details, "started_at": iso(e.started_at), "finished_at": iso(e.finished_at), "simulated": True}


def ser_change(c: ChangeEvent) -> dict:
    return {"id": c.id, "target_type": c.target_type, "target_id": c.target_id, "component_id": c.component_id, "side": c.side,
            "change_type": c.change_type, "old_value": c.old_value, "new_value": c.new_value, "source": c.source,
            "occurred_at": iso(c.occurred_at), "detected_at": iso(c.detected_at),
            "detection_latency_ms": round((c.detected_at - c.occurred_at).total_seconds() * 1000, 3),
            "validation_run_id": c.validation_run_id}


# ---------------------------------------------------------------------------- auth & meta

@router.get("/health")
def health():
    return {"status": "ok", "mode": "simulation", "time": iso(utcnow())}


def _login_limiter(request: Request) -> LoginLimiter:
    lim = getattr(request.app.state, "login_limiter", None)
    if lim is None:  # router mounted without create_app()
        s = get_settings()
        lim = request.app.state.login_limiter = LoginLimiter(s.login_max_failures, s.login_window_s)
    return lim


def _too_many(wait: int) -> HTTPException:
    return HTTPException(429, f"too many failed sign-in attempts for this user from your address; try again in {wait} s",
                         headers={"Retry-After": str(wait)})


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_session)):
    limiter = _login_limiter(request)
    ip = request.client.host if request.client else "unknown"
    key = (body.username, ip)
    wait = limiter.retry_after(key)
    if wait:
        raise _too_many(wait)
    u = db.scalar(select(User).where(User.username == body.username))
    if not u or not verify_password(body.password, u.password_hash):
        audit(db, body.username, "auth.login", outcome="denied")
        wait = limiter.failure(key)
        if wait:
            audit(db, body.username, "auth.lockout", f"client:{ip}", "locked",
                  {"failures": limiter.max_failures, "window_s": limiter.window_s, "retry_after_s": wait})
        db.commit()
        raise HTTPException(401, "invalid username or password")
    limiter.reset(key)
    token = issue_token(db, u)
    audit(db, u.username, "auth.login")
    db.commit()
    return {"token": token, "user": {"username": u.username, "role": u.role}}


@router.post("/auth/logout")
def logout(authorization: str | None = Header(default=None), user: User = Depends(current_user), db: Session = Depends(get_session)):
    revoke_token(db, authorization[7:].strip())
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return {"username": user.username, "role": user.role}


@router.get("/scenarios")
def scenarios(_: User = Depends(viewer)):
    return [{"id": k, **v} for k, v in SCENARIOS.items()]


@router.get("/change-matrix")
def change_matrix(_: User = Depends(viewer)):
    return CHANGE_MATRIX


# ---------------------------------------------------------------------------- applications

@router.get("/applications")
def list_apps(db: Session = Depends(get_session), _: User = Depends(viewer)):
    return [ser_app_summary(db, a) for a in db.scalars(select(Application).order_by(Application.id))]


@router.post("/applications", status_code=201)
def create_app(body: ApplicationIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = register_application(db, body)
    audit(db, user.username, "application.register", f"application:{a.id}", details={"name": a.name})
    db.commit()
    return ser_app(db, a)


@router.get("/applications/{app_id}")
def get_application(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    return ser_app(db, get_app(db, app_id))


@router.delete("/applications/{app_id}")
def delete_application(app_id: int, confirm: bool = Query(False), db: Session = Depends(get_session), user: User = Depends(admin)):
    if not confirm:
        raise HTTPException(400, "deleting an application is destructive: pass confirm=true")
    a = get_app(db, app_id)
    name = a.name
    db.delete(a)
    audit(db, user.username, "application.delete", f"application:{app_id}", details={"name": name})
    db.commit()
    return {"deleted": app_id}


@router.put("/applications/{app_id}/policy")
def update_policy(app_id: int, body: PolicyIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = get_app(db, app_id)
    p = a.policy
    old = {"max_rto_min": p.max_rto_min, "max_rpo_min": p.max_rpo_min, "budget": p.budget, "max_risk": p.max_risk}
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    audit(db, user.username, "policy.update", f"application:{app_id}", details={"old": old, "new": body.model_dump()})
    db.commit()
    run = revalidate(db, app_id, user.username, "recovery policy updated")
    return {**ser_app(db, get_app(db, app_id))["policy"], "validation_run_id": run.id}


@router.post("/applications/{app_id}/components", status_code=201)
def create_component(app_id: int, body: ComponentAddIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = get_app(db, app_id)
    c = add_component(db, a, body)
    audit(db, user.username, "component.add", f"application:{app_id}", details={"key": c.key})
    db.commit()
    revalidate(db, app_id, user.username, f"component {c.key} added")
    return ser_app(db, get_app(db, app_id))


def _component(db: Session, comp_id: int) -> Component:
    c = db.get(Component, comp_id)
    if not c:
        raise HTTPException(404, "component not found")
    return c


@router.patch("/components/{comp_id}")
def patch_component(comp_id: int, body: ComponentUpdateIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    c = _component(db, comp_id)
    applied = update_component(db, c, body.model_dump(exclude={"add_config_to_recovery"}), body.add_config_to_recovery)
    if not applied:
        return {"applied": {}, "validation_run_id": None}
    audit(db, user.username, "component.update", f"component:{c.key}", details=applied)
    db.commit()
    run = revalidate(db, c.application_id, user.username, f"component {c.key} updated ({', '.join(applied)})")
    return {"applied": applied, "validation_run_id": run.id}


@router.delete("/applications/{app_id}/components/{comp_id}")
def remove_component(app_id: int, comp_id: int, confirm: bool = Query(False), db: Session = Depends(get_session),
                     user: User = Depends(operator)):
    if not confirm:
        raise HTTPException(400, "removing a component deletes its resources, dependencies and backups: pass confirm=true")
    a = get_app(db, app_id)
    c = _component(db, comp_id)
    if c.application_id != app_id:
        raise HTTPException(404, "component not found")
    key = c.key
    delete_component(db, a, c)
    audit(db, user.username, "component.delete", f"application:{app_id}", details={"key": key})
    db.commit()
    run = revalidate(db, app_id, user.username, f"component {key} removed")
    return {"deleted": comp_id, "validation_run_id": run.id}


@router.patch("/applications/{app_id}/strategies/{strategy_id}")
def patch_strategy(app_id: int, strategy_id: int, body: StrategyUpdateIn, db: Session = Depends(get_session),
                   user: User = Depends(operator)):
    s = db.get(RecoveryStrategy, strategy_id)
    if not s or s.application_id != app_id:
        raise HTTPException(404, "strategy not found")
    old = {"name": s.name, "params": dict(s.params)}
    if body.name:
        s.name = body.name
    s.params = {**s.params, **body.params}
    audit(db, user.username, "strategy.update", f"application:{app_id}", details={"strategy": s.type, "old": old,
                                                                                  "new": {"name": s.name, "params": s.params}})
    db.commit()
    run = revalidate(db, app_id, user.username, f"strategy {s.type} updated")
    return {"id": s.id, "type": s.type, "name": s.name, "params": s.params, "validation_run_id": run.id}


@router.post("/applications/{app_id}/dependencies", status_code=201)
def create_dependency(app_id: int, body: DependencyIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = get_app(db, app_id)
    d = add_dependency(db, a, body.source, body.target, body.criticality)
    audit(db, user.username, "dependency.add", f"application:{app_id}", details=body.model_dump())
    db.commit()
    dep_id = d.id
    run = revalidate(db, app_id, user.username, f"dependency {body.source}->{body.target} added")
    return {"id": dep_id, **body.model_dump(), "validation_run_id": run.id}


@router.delete("/applications/{app_id}/dependencies/{dep_id}")
def delete_dependency(app_id: int, dep_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    d = db.get(Dependency, dep_id)
    if not d or d.application_id != app_id:
        raise HTTPException(404, "dependency not found")
    db.delete(d)
    audit(db, user.username, "dependency.delete", f"application:{app_id}", details={"id": dep_id})
    db.commit()
    run = revalidate(db, app_id, user.username, f"dependency #{dep_id} removed")
    return {"deleted": dep_id, "validation_run_id": run.id}


@router.get("/applications/{app_id}/graph")
def graph(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    return graph_view(load_state(db, get_app(db, app_id)))


# ---------------------------------------------------------------------------- backups

@router.post("/applications/{app_id}/backups", status_code=201)
def backup_create(app_id: int, body: BackupCreateIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = get_app(db, app_id)
    comp = next((c for c in a.components if c.key == body.component), None)
    if not comp:
        raise HTTPException(404, f"component '{body.component}' not found")
    b = create_backup(db, comp)
    audit(db, user.username, "backup.create", f"component:{comp.key}", details={"backup_id": b.id, "sha256": b.sha256})
    db.commit()
    changes = [Change("backup", "primary", "backup", None, b.id, comp.id)]
    record_changes(db, a, changes, "managed", "backup", b.id)
    run = run_targeted_validation(db, a, changes, user.username, f"new backup #{b.id} of {comp.key}")
    return {"backup": ser_backup(b), "validation_run_id": run.id}


@router.post("/backups/{backup_id}/verify")
def backup_verify(backup_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    b = db.get(Backup, backup_id)
    if not b:
        raise HTTPException(404, "backup not found")
    from .engine.state import BackupInfo
    v = BackupVerifier().verify(BackupInfo(b.id, b.component_id, b.path, b.sha256, b.size_bytes, b.created_at))
    b.integrity_status = "valid" if v["valid"] else "invalid"
    b.last_verified_at = utcnow()
    comp = db.get(Component, b.component_id)
    add_evidence(db, comp.application_id, "backup_verification", "backup", b.id, b.integrity_status, v)
    audit(db, user.username, "backup.verify", f"backup:{b.id}", b.integrity_status)
    db.commit()
    return {**ser_backup(b), "verification": v}


# ---------------------------------------------------------------------------- validation / readiness / optimization

@router.post("/applications/{app_id}/validate")
def validate(app_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    run = run_full_validation(db, get_app(db, app_id), user.username)
    return ser_run(db, run)


@router.post("/applications/{app_id}/validate/async", status_code=202)
def validate_async(app_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    """Queue a full validation on the Celery worker (Docker stack). Poll GET /jobs/{job_id}."""
    get_app(db, app_id)
    if not get_settings().redis_url:
        raise HTTPException(503, "background jobs are disabled (DRI_REDIS_URL not set); use POST /validate")
    from .tasks import validate_app
    job = validate_app.delay(app_id, user.username, "async job")
    audit(db, user.username, "validation.queue", f"application:{app_id}", details={"job_id": job.id})
    db.commit()
    return {"job_id": job.id, "status": "queued"}


@router.get("/jobs/{job_id}")
def job_status(job_id: str, _: User = Depends(viewer)):
    if not get_settings().redis_url:
        raise HTTPException(503, "background jobs are disabled")
    from .tasks import celery_app
    r = celery_app.AsyncResult(job_id)
    out = {"job_id": job_id, "status": r.status}
    if r.successful():
        out["result"] = r.result
    elif r.failed():
        out["error"] = str(r.result)
    return out


@router.get("/system")
def system(db: Session = Depends(get_session), user: User = Depends(viewer)):
    from .db import dialect
    from .tasks import jobs_status
    s = get_settings()
    try:
        eng = s.restore_engine_obj()
        restore = {"mode": s.restore_engine, "engine": eng.name, "label": eng.label,
                   "fallback_reason": getattr(eng, "fallback_reason", None)}
    except ValueError as e:
        restore = {"mode": s.restore_engine, "engine": None, "error": str(e)}
    out = {"database": dialect(), "jobs": jobs_status(), "mode": "simulation", "version": __version__,
           "restore_engine": restore, "alerts": alerts.status(),
           "links": {"api_docs": "/docs", "metrics": "/metrics", "grafana": s.grafana_url, "prometheus": s.prometheus_url}}
    if ROLE_LEVEL.get(user.role, 0) >= ROLE_LEVEL["admin"]:
        from .seed import default_passwords_in_use
        out["default_passwords_in_use"] = default_passwords_in_use(db)  # admins only
    return out


@router.post("/alerts/test")
def alerts_test(db: Session = Depends(get_session), user: User = Depends(admin)):
    """Send a test message to the configured webhook (DRI_ALERT_WEBHOOK_URL) and return the delivery result."""
    if not alerts.status()["enabled"]:
        raise HTTPException(503, "alerts are disabled (DRI_ALERT_WEBHOOK_URL not set)")
    return alerts.send_test(db, user.username)


@router.get("/applications/{app_id}/readiness")
def readiness(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    run = db.scalar(select(ValidationRun).where(ValidationRun.application_id == app_id).order_by(ValidationRun.id.desc()).limit(1))
    return ser_run(db, run) if run else None  # null = no validation has been run yet


@router.get("/applications/{app_id}/validation-runs")
def list_runs(app_id: int, limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    runs = db.scalars(select(ValidationRun).where(ValidationRun.application_id == app_id).order_by(ValidationRun.id.desc()).limit(limit))
    return [ser_run(db, r, full=False) for r in runs]


@router.get("/validation-runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    run = db.get(ValidationRun, run_id)
    if not run:
        raise HTTPException(404, "validation run not found")
    return ser_run(db, run)


@router.post("/applications/{app_id}/optimize")
def optimize(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    """Dry-run evaluation on current state (not persisted)."""
    st = load_state(db, get_app(db, app_id))
    ev = evaluate_state(st)
    return {"optimization": ev["optimization"], "readiness": {k: ev["readiness"][k] for k in ("score", "status", "approved", "blockers")},
            "final_decision": ev["final_decision"], "persisted": False}


# ---------------------------------------------------------------------------- simulations

@router.post("/applications/{app_id}/simulations", status_code=201)
def simulate(app_id: int, body: SimulationIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = get_app(db, app_id)
    state = load_state(db, a)
    try:
        r = run_simulation(state, body.scenario, body.parameters, get_settings().sandbox_dir)
    except ScenarioError as e:
        raise HTTPException(422, str(e)) from None
    s = SimulationRun(application_id=a.id, scenario_type=body.scenario, parameters=r["parameters"], reference_time=state.now,
                      state_snapshot=state.to_dict(), predicted_outcome=r["outcome"], outcome_hash=r["outcome_hash"])
    db.add(s)
    db.flush()
    add_evidence(db, a.id, "simulation", "simulation_run", s.id, r["outcome"]["final_decision"],
                 {"simulation_id": s.id, "scenario": body.scenario, "parameters": r["parameters"], "outcome_hash": r["outcome_hash"],
                  "summary": r["outcome"]["summary"], "simulated": True})
    audit(db, user.username, "simulation.run", f"application:{a.id}", r["outcome"]["final_decision"], {"scenario": body.scenario})
    metrics.SIMULATIONS.labels(scenario=body.scenario).inc()
    db.commit()
    return ser_sim(s)


@router.post("/simulations/{sim_id}/replay")
def replay(sim_id: int, db: Session = Depends(get_session), _: User = Depends(operator)):
    s = db.get(SimulationRun, sim_id)
    if not s:
        raise HTTPException(404, "simulation not found")
    state = AppState.from_dict(s.state_snapshot)
    r = run_simulation(state, s.scenario_type, s.parameters, get_settings().sandbox_dir)
    return {"simulation_id": s.id, "original_hash": s.outcome_hash, "replay_hash": r["outcome_hash"],
            "reproducible": r["outcome_hash"] == s.outcome_hash}


@router.get("/applications/{app_id}/simulations")
def list_sims(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    return [ser_sim(s, full=False) for s in db.scalars(select(SimulationRun).where(SimulationRun.application_id == app_id)
                                                        .order_by(SimulationRun.id.desc()).limit(100))]


@router.get("/simulations/{sim_id}")
def get_sim(sim_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    s = db.get(SimulationRun, sim_id)
    if not s:
        raise HTTPException(404, "simulation not found")
    return ser_sim(s)


# ---------------------------------------------------------------------------- changes (managed, out-of-band, scan)

def _apply_patch(old: dict, patch: dict) -> dict:
    new = dict(old)
    for k, v in patch.items():
        if v is None:
            new.pop(k, None)
        else:
            new[k] = v
    return new


def _patch_target(db: Session, kind: str, target_id: int):
    if kind == "resource":
        r = db.get(Resource, target_id)
        if not r:
            raise HTTPException(404, "resource not found")
        comp = db.get(Component, r.component_id)
        return r, db.get(Application, comp.application_id), r.environment.role, comp.id
    e = db.get(CloudEnvironment, target_id)
    if not e:
        raise HTTPException(404, "environment not found")
    return e, db.get(Application, e.application_id), e.role, None


def _managed_change(db: Session, kind: str, target_id: int, body: AttributesPatch, user: User):
    obj, app, side, comp_id = _patch_target(db, kind, target_id)
    old = dict(obj.attributes or {})
    new = _apply_patch(old, body.attributes)
    diffs = diff_attributes(old, new)
    if not diffs:
        return {"changes": [], "validation_run": None, "note": "no effective change"}
    obj.attributes = new
    changes = [Change(kind if kind == "environment" else "resource", side, k, o, n, comp_id) for k, o, n in diffs]
    evs = record_changes(db, app, changes, "managed", kind, target_id)
    audit(db, user.username, f"{kind}.update", f"{kind}:{target_id}", details={"changes": [c.to_dict() for c in changes], "note": body.note})
    metrics.CHANGES.labels(source="managed").inc(len(evs))
    db.commit()
    keys = ", ".join(k for k, _, _ in diffs)
    run = run_targeted_validation(db, app, changes, user.username, f"change: {side} {kind} {target_id} [{keys}]")
    for e in evs:
        e.validation_run_id = run.id
    db.commit()
    return {"changes": [ser_change(e) for e in evs], "validation_run": ser_run(db, run)}


@router.patch("/resources/{resource_id}")
def patch_resource(resource_id: int, body: AttributesPatch, db: Session = Depends(get_session), user: User = Depends(operator)):
    return _managed_change(db, "resource", resource_id, body, user)


@router.patch("/environments/{env_id}")
def patch_env(env_id: int, body: AttributesPatch, db: Session = Depends(get_session), user: User = Depends(operator)):
    return _managed_change(db, "environment", env_id, body, user)


@router.patch("/simulator/{kind}/{target_id}")
def simulator_out_of_band(kind: str, target_id: int, body: AttributesPatch, db: Session = Depends(get_session),
                          user: User = Depends(operator)):
    """Mimic a change made directly in the cloud console (DR-Intelligence is NOT notified). Use /changes/scan to detect it."""
    if kind not in ("resource", "environment"):
        raise HTTPException(404, "kind must be 'resource' or 'environment'")
    obj, app, _, _ = _patch_target(db, kind, target_id)
    obj.attributes = _apply_patch(dict(obj.attributes or {}), body.attributes)
    audit(db, user.username, "simulator.out_of_band_change", f"{kind}:{target_id}", details=body.attributes)
    db.commit()
    return {"applied": True, "tracked": False, "hint": f"POST /api/applications/{app.id}/changes/scan to detect this change"}


@router.post("/applications/{app_id}/changes/scan")
def scan_changes(app_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    evs, run, note = scan_drift(db, get_app(db, app_id), user.username)
    return {"changes": [ser_change(e) for e in evs], "validation_run": ser_run(db, run) if run else None, "note": note}

@router.get("/applications/{app_id}/changes")
def list_changes(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    return [ser_change(c) for c in db.scalars(select(ChangeEvent).where(ChangeEvent.application_id == app_id)
                                              .order_by(ChangeEvent.id.desc()).limit(200))]


def _run_brief(db: Session, run: ValidationRun | None) -> dict | None:
    if not run:
        return None
    ra = db.scalar(select(ReadinessAssessment).where(ReadinessAssessment.run_id == run.id))
    return {"id": run.id, "kind": run.kind, "trigger": run.trigger, "end_time": iso(run.end_time or run.start_time),
            "final_decision": run.final_decision, "readiness": {"score": ra.score, "status": ra.status} if ra else None}


@router.get("/applications/{app_id}/drift-since-approval")
def drift_since_approval(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    """What changed between the latest validation run that was RECOVERY_APPROVABLE and the latest run: checks whose
    result changed, readiness and decision before/after, and the change events recorded in between."""
    from sqlalchemy import and_, or_
    get_app(db, app_id)
    done = (ValidationRun.application_id == app_id, ValidationRun.status == "completed")
    latest = db.scalar(select(ValidationRun).where(*done).order_by(ValidationRun.id.desc()).limit(1))
    approved = db.scalar(select(ValidationRun).where(*done, ValidationRun.final_decision == "RECOVERY_APPROVABLE")
                         .order_by(ValidationRun.id.desc()).limit(1))
    la, ap = _run_brief(db, latest), _run_brief(db, approved)

    def score(b):
        return b["readiness"]["score"] if b and b["readiness"] else None

    out = {"application_id": app_id, "approved_run": ap, "latest_run": la, "never_approved": approved is None,
           "same_run": bool(approved and latest and approved.id == latest.id),
           "decision": {"before": ap["final_decision"] if ap else None, "after": la["final_decision"] if la else None,
                        "changed": None},
           "readiness": {"before": score(ap), "after": score(la),
                         "delta": round(score(la) - score(ap), 2) if score(ap) is not None and score(la) is not None else None},
           "checks_changed": [], "changes": [], "simulated": True}
    if approved is None:
        out["message"] = ("never approved: no validation run of this application has reached RECOVERY_APPROVABLE yet"
                          if latest else "never approved: the application has not been validated yet")
        return out
    out["decision"]["changed"] = out["decision"]["before"] != out["decision"]["after"]
    if out["same_run"]:
        out["message"] = f"the latest validation (run #{latest.id}) is the last approval: nothing has drifted"
        return out
    before = {r.check_id: r for r in approved.results}
    after = {r.check_id: r for r in latest.results}
    for cid in sorted(set(before) | set(after)):
        b, a = before.get(cid), after.get(cid)
        if (b.result if b else None) != (a.result if a else None):
            ref = a or b
            out["checks_changed"].append({"check_id": cid, "name": ref.name, "component": ref.component,
                                          "before": b.result if b else None, "after": a.result if a else None})
    # change events between the two runs: validated by a run after the approval up to the latest run (drift found by
    # a full run is stored just after that run ends, so run ids are more reliable than timestamps), plus not yet
    # validated events detected between the two run end times
    t0, t1 = approved.end_time or approved.start_time, latest.end_time or latest.start_time
    vrid = ChangeEvent.validation_run_id
    evs = db.scalars(select(ChangeEvent).where(
        ChangeEvent.application_id == app_id,
        or_(and_(vrid > approved.id, vrid <= latest.id),
            and_(vrid.is_(None), ChangeEvent.detected_at > t0, ChangeEvent.detected_at <= t1)))
        .order_by(ChangeEvent.id))
    out["changes"] = [ser_change(c) for c in evs]
    out["message"] = (f"{len(out['checks_changed'])} check result(s) and {len(out['changes'])} recorded change(s) "
                      f"since the last approval (run #{approved.id})")
    return out


# ---------------------------------------------------------------------------- simulated disaster + orchestration

@router.post("/applications/{app_id}/simulator/disaster")
def disaster(app_id: int, body: DisasterIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    """Mark the PRIMARY (simulated AWS) side as failed so a failover can be exercised."""
    a = get_app(db, app_id)
    envs = {e.role: e for e in a.environments}
    affected = []
    if body.scope == "region":
        envs["primary"].attributes = {**envs["primary"].attributes, "network_up": False}
        targets = [c for c in a.components if c.type != "external_api"]
    else:
        targets = [c for c in a.components if c.key == body.component]
        if not targets:
            raise HTTPException(404, f"component '{body.component}' not found")
    for c in targets:
        r = next(r for r in c.resources if r.environment_id == envs["primary"].id)
        r.attributes = {**r.attributes, "status": "down"}
        affected.append(c.key)
    audit(db, user.username, "simulator.disaster", f"application:{app_id}", details={"scope": body.scope, "affected": affected})
    db.commit()
    st = load_state(db, a)
    return {"simulated": True, "affected": affected, "primary_impact": graph_view(st)["primary_impact"]}


@router.post("/applications/{app_id}/simulator/restore-primary")
def restore_primary(app_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = get_app(db, app_id)
    envs = {e.role: e for e in a.environments}
    envs["primary"].attributes = {**envs["primary"].attributes, "network_up": True}
    for c in a.components:
        r = next(r for r in c.resources if r.environment_id == envs["primary"].id)
        r.attributes = {**r.attributes, "status": "healthy"}
    audit(db, user.username, "simulator.restore_primary", f"application:{app_id}")
    db.commit()
    return {"simulated": True, "primary": "healthy"}


@router.post("/applications/{app_id}/simulator/primary-writes")
def primary_writes(app_id: int, body: PrimaryWritesIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    """Simulate split-brain: the fenced primary came back and accepted writes anyway (count=0 resets after reconciliation)."""
    a = get_app(db, app_id)
    env = next(e for e in a.environments if e.role == "primary")
    attrs = dict(env.attributes or {})
    if not attrs.get("fenced"):
        raise HTTPException(409, "the primary is not fenced; split-brain writes can only happen after a failover")
    attrs["writes_since_fence"] = 0 if body.count == 0 else int(attrs.get("writes_since_fence", 0) or 0) + body.count
    env.attributes = attrs
    if body.count > 0 and ledger.exists(db, a.id):
        ledger.split_brain_writes(db, a, body.count)
    audit(db, user.username, "simulator.primary_writes", f"application:{app_id}", details={"writes_since_fence": attrs["writes_since_fence"]})
    db.commit()
    return {"simulated": True, "writes_since_fence": attrs["writes_since_fence"], "fence_epoch": attrs.get("fence_epoch")}


@router.post("/applications/{app_id}/failover")
def do_failover(app_id: int, body: RecoveryActionIn, db: Session = Depends(get_session), user: User = Depends(admin)):
    ex = orchestrator.failover(db, get_app(db, app_id), user.username, body.confirm, body.reason, body.faults)
    return ser_exec(ex)


@router.get("/runtime-faults")
def runtime_faults(_: User = Depends(viewer)):
    from .engine.faults import FAULT_TYPES, MAX_ATTEMPTS, TIMEOUT_FACTOR
    return {"faults": [{"id": k, **v} for k, v in FAULT_TYPES.items()], "retry_policy": {
        "max_attempts": MAX_ATTEMPTS, "backoff_min": [0.5, 1.0, 2.0], "timeout": f"{TIMEOUT_FACTOR:g} x predicted step time"},
        "note": "modelled effects applied by the orchestrator and the digital twin, not OS-level network/disk injection"}


@router.post("/executions/{exec_id}/resolve")
def resolve_exec(exec_id: int, body: ResolveIn, db: Session = Depends(get_session), user: User = Depends(admin)):
    """Manual-intervention decision for a recovery that stopped after an irreversible step: retry from the failed
    checkpoint, or abandon (primary stays fenced, recovery databases need re-seeding)."""
    ex = db.get(RecoveryExecution, exec_id)
    if not ex:
        raise HTTPException(404, "execution not found")
    return ser_exec(orchestrator.resolve(db, ex, user.username, body.action, body.confirm, body.clear_faults, body.reason))


@router.post("/applications/{app_id}/failback")
def do_failback(app_id: int, body: RecoveryActionIn, db: Session = Depends(get_session), user: User = Depends(admin)):
    ex = orchestrator.failback(db, get_app(db, app_id), user.username, body.confirm, body.reason)
    return ser_exec(ex)


@router.get("/applications/{app_id}/executions")
def list_execs(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    return [ser_exec(e) for e in db.scalars(select(RecoveryExecution).where(RecoveryExecution.application_id == app_id)
                                            .order_by(RecoveryExecution.id.desc()))]


@router.get("/executions/{exec_id}")
def get_exec(exec_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    e = db.get(RecoveryExecution, exec_id)
    if not e:
        raise HTTPException(404, "execution not found")
    return ser_exec(e)


# ---------------------------------------------------------------------------- evidence, reports, audit

@router.get("/applications/{app_id}/evidence")
def list_evidence(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    return [{"id": e.id, "evidence_type": e.evidence_type, "ref_type": e.ref_type, "ref_id": e.ref_id, "result": e.result,
             "created_at": iso(e.created_at), "record_hash": e.record_hash, "prev_hash": e.prev_hash}
            for e in db.scalars(select(EvidenceRecord).where(EvidenceRecord.application_id == app_id)
                                .order_by(EvidenceRecord.id.desc()).limit(500))]


@router.get("/evidence/{evidence_id}")
def get_evidence(evidence_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    e = db.get(EvidenceRecord, evidence_id)
    if not e:
        raise HTTPException(404, "evidence not found")
    return {"id": e.id, "application_id": e.application_id, "evidence_type": e.evidence_type, "ref_type": e.ref_type,
            "ref_id": e.ref_id, "result": e.result, "payload": e.payload, "payload_hash": e.payload_hash, "prev_hash": e.prev_hash,
            "record_hash": e.record_hash, "created_at": iso(e.created_at)}


@router.get("/evidence-chain/verify")
def evidence_verify(db: Session = Depends(get_session), _: User = Depends(viewer)):
    return verify_evidence_chain(db)


@router.get("/validation-runs/{run_id}/report")
def run_report(run_id: int, format: str = Query("json", pattern="^(json|pdf)$"), db: Session = Depends(get_session),
               _: User = Depends(viewer)):
    rep = reports.validation_report(db, run_id)
    if format == "pdf":
        return Response(reports.validation_pdf(rep), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="dri-validation-{run_id}.pdf"'})
    return rep


@router.get("/executions/{exec_id}/report")
def exec_report(exec_id: int, format: str = Query("json", pattern="^(json|pdf)$"), db: Session = Depends(get_session),
                _: User = Depends(viewer)):
    rep = reports.execution_report(db, exec_id)
    if format == "pdf":
        return Response(reports.execution_pdf(rep), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="dri-{rep["kind"]}-{exec_id}.pdf"'})
    return rep


@router.get("/audit")
def audit_log(limit: int = Query(200, ge=1, le=2000), db: Session = Depends(get_session), _: User = Depends(admin)):
    return [{"id": l.id, "actor": l.actor, "action": l.action, "target": l.target, "outcome": l.outcome, "details": l.details,
             "timestamp": iso(l.timestamp)} for l in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))]


@router.get("/stats")
def stats(db: Session = Depends(get_session), _: User = Depends(viewer)):
    def n(m):
        return db.scalar(select(func.count()).select_from(m))
    return {"applications": n(Application), "validation_runs": n(ValidationRun), "simulations": n(SimulationRun),
            "executions": n(RecoveryExecution), "evidence_records": n(EvidenceRecord), "change_events": n(ChangeEvent)}


# ---------------------------------------------------------------------------- account & users

def ser_user(u: User) -> dict:
    return {"id": u.id, "username": u.username, "email": u.email, "role": u.role}


def _revoke_all(db: Session, user_id: int, keep_token: str | None = None):
    from .models import ApiToken
    from .security import _token_hash
    keep = _token_hash(keep_token) if keep_token else None
    for t in db.scalars(select(ApiToken).where(ApiToken.user_id == user_id)):
        if t.token_hash != keep:
            db.delete(t)


def _admins(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.role == "admin")) or 0


@router.post("/auth/password")
def change_password(body: PasswordChangeIn, authorization: str | None = Header(default=None),
                    user: User = Depends(current_user), db: Session = Depends(get_session)):
    u = db.get(User, user.id)
    if not verify_password(body.current_password, u.password_hash):
        audit(db, u.username, "auth.password_change", outcome="denied")
        db.commit()
        raise HTTPException(400, "current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(422, "new password must differ from the current one")
    u.password_hash = hash_password(body.new_password)
    _revoke_all(db, u.id, keep_token=authorization[7:].strip() if authorization else None)
    audit(db, u.username, "auth.password_change")
    db.commit()
    return {"ok": True, "note": "other sessions were signed out"}


@router.get("/users")
def list_users(db: Session = Depends(get_session), _: User = Depends(admin)):
    return [ser_user(u) for u in db.scalars(select(User).order_by(User.id))]


@router.post("/users", status_code=201)
def create_user(body: UserCreateIn, db: Session = Depends(get_session), user: User = Depends(admin)):
    if db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(409, f"user '{body.username}' already exists")
    u = User(username=body.username, email=body.email, role=body.role, password_hash=hash_password(body.password))
    db.add(u)
    audit(db, user.username, "user.create", f"user:{body.username}", details={"role": body.role})
    db.commit()
    return ser_user(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserUpdateIn, db: Session = Depends(get_session), user: User = Depends(admin)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "user not found")
    changes = {}
    if body.role and body.role != u.role:
        if u.role == "admin" and _admins(db) <= 1:
            raise HTTPException(409, "cannot demote the last admin")
        changes["role"] = {"old": u.role, "new": body.role}
        u.role = body.role
    if body.email is not None and body.email != u.email:
        changes["email"] = True
        u.email = body.email
    if body.password:
        u.password_hash = hash_password(body.password)
        _revoke_all(db, u.id)
        changes["password"] = "reset"
    audit(db, user.username, "user.update", f"user:{u.username}", details=changes)
    db.commit()
    return ser_user(u)


@router.delete("/users/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_session), user: User = Depends(admin)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "user not found")
    if u.id == user.id:
        raise HTTPException(409, "you cannot delete your own account")
    if u.role == "admin" and _admins(db) <= 1:
        raise HTTPException(409, "cannot delete the last admin")
    _revoke_all(db, u.id)
    name = u.username
    db.delete(u)
    audit(db, user.username, "user.delete", f"user:{name}")
    db.commit()
    return {"deleted": user_id}


# ---------------------------------------------------------------------------- overview, jobs, research

@router.get("/overview")
def overview(db: Session = Depends(get_session), _: User = Depends(viewer)):
    apps = []
    for a in db.scalars(select(Application).order_by(Application.id)):
        s = ser_app_summary(db, a)
        run = db.scalar(select(ValidationRun).where(ValidationRun.application_id == a.id).order_by(ValidationRun.id.desc()).limit(1))
        ra = db.scalar(select(ReadinessAssessment).where(ReadinessAssessment.run_id == run.id)) if run else None
        s.update({
            "final_decision": run.final_decision if run else None,
            "selected_strategy": run.optimization.get("selected_strategy") if run else None,
            "last_validation": {"id": run.id, "kind": run.kind, "trigger": run.trigger, "at": iso(run.end_time)} if run else None,
            "blockers": [b["message"] for b in ra.blockers] if ra else [],
            "policy": {"max_rto_min": a.policy.max_rto_min, "max_rpo_min": a.policy.max_rpo_min, "budget": a.policy.budget,
                       "currency": a.policy.currency},
        })
        apps.append(s)
    names = {a["id"]: a["name"] for a in apps}
    activity = [{"id": e.id, "type": e.evidence_type, "result": e.result, "application_id": e.application_id,
                 "application": names.get(e.application_id), "ref_type": e.ref_type, "ref_id": e.ref_id,
                 "created_at": iso(e.created_at)}
                for e in db.scalars(select(EvidenceRecord).order_by(EvidenceRecord.id.desc()).limit(25))]
    return {"applications": apps, "activity": activity}


JOB_NAMES = {"drift-scan": "drift scan of all applications", "full-validation": "full validation of all applications"}


@router.post("/jobs/run/{name}", status_code=202)
def run_job(name: str, db: Session = Depends(get_session), user: User = Depends(admin)):
    if name not in JOB_NAMES:
        raise HTTPException(404, f"unknown job '{name}' (choose {', '.join(JOB_NAMES)})")
    audit(db, user.username, "job.run", name)
    db.commit()
    if get_settings().redis_url:
        from .tasks import drift_scan_all, full_validation_all
        task = drift_scan_all if name == "drift-scan" else full_validation_all
        job = task.delay(user.username) if name == "drift-scan" else task.delay(user.username, "manual run of scheduled job")
        return {"mode": "queued", "job_id": job.id, "job": JOB_NAMES[name]}
    from .db import SessionLocal
    result = (scan_all_apps(SessionLocal, user.username) if name == "drift-scan"
              else validate_all_apps(SessionLocal, user.username, "manual run of scheduled job"))
    return {"mode": "inline", "job": JOB_NAMES[name], "result": result}


@router.post("/applications/{app_id}/research")
def research(app_id: int, body: ResearchIn | None = None, db: Session = Depends(get_session), _: User = Depends(operator)):
    """Run the H1-H5 evaluation on isolated copies (nothing is persisted). An optional fixed reference time and seed
    blocks make the run reproducible; the response carries a manifest with code, environment, seeds and result hashes."""
    from .engine.research import run_research
    st = load_state(db, get_app(db, app_id))
    if body and body.reference_time:
        rt = body.reference_time
        st.now = (rt - rt.utcoffset()).replace(tzinfo=None) if rt.tzinfo else rt
    s = get_settings()
    return run_research(st, s.sandbox_dir, tuple(body.h4_seed_blocks) if body and body.h4_seed_blocks else None,
                        s.restore_engine_obj(), database_info(db))


def database_info(db: Session) -> dict:
    """Database engine and version, for the reproducibility manifest."""
    from .db import dialect
    d = {"dialect": dialect()}
    try:
        if dialect() == "postgresql":
            d["version"] = db.execute(text("SHOW server_version")).scalar()
        elif dialect() == "sqlite":
            d["version"] = db.execute(text("select sqlite_version()")).scalar()
    except Exception as e:  # noqa: BLE001
        d["version_error"] = str(e)[:200]
    try:
        eng = get_settings().restore_engine_obj()
        d["restore_engine"] = eng.label
    except ValueError:
        pass
    return d


# ---------------------------------------------------------------------------- digital twin

def _twin_history(db: Session, app_id: int) -> dict:
    """What the twin has learned: earlier rehearsals and completed failover drills of this application."""
    from .engine.twin import history_from
    comps = [r.comparison or {} for r in db.scalars(select(TwinRun).where(TwinRun.application_id == app_id)
                                                     .order_by(TwinRun.id.desc()).limit(300))]
    drills = []
    for e in db.scalars(select(RecoveryExecution).where(RecoveryExecution.application_id == app_id,
                                                        RecoveryExecution.kind == "failover",
                                                        RecoveryExecution.status == "completed")
                        .order_by(RecoveryExecution.id.desc()).limit(100)):
        drills.append({"step_ratios": [{"kind": s["kind"], "predicted": s["predicted_min"], "actual": s["actual_min"]}
                                       for s in (e.steps or []) if s.get("kind") and s.get("predicted_min") and s.get("actual_min") is not None],
                       "rto_ratio": (e.actual_rto_min / e.predicted_rto_min) if e.actual_rto_min and e.predicted_rto_min else None})
    return history_from(comps, drills)


def _twin_calibration(db: Session, app_id: int) -> dict:
    """Empirical actual/predicted step ratios from earlier rehearsals and completed failover drills."""
    return _twin_history(db, app_id)["steps"]


def _twin_inputs(body: TwinIn):
    return ([{"scenario": s.scenario, "parameters": s.parameters} for s in body.scenarios],
            [{"fault": h.fault, "parameters": h.parameters} for h in body.hidden])


def ser_twin(t: TwinRun, full: bool = True) -> dict:
    o = {"id": t.id, "application_id": t.application_id, "scenarios": t.scenarios, "hidden": t.hidden, "seed": t.seed,
         "calibrated": t.calibrated, "created_at": iso(t.created_at), "simulated": True,
         "final_decision": t.prediction.get("final_decision"), "selected_strategy": t.prediction.get("selected_strategy"),
         "comparison": t.comparison}
    if full:
        o["prediction"], o["rehearsal"] = t.prediction, t.rehearsal
    return o


@router.get("/twin/hidden-faults")
def twin_hidden_faults(_: User = Depends(viewer)):
    from .engine.twin import HIDDEN_FAULTS
    return [{"id": k, **v} for k, v in HIDDEN_FAULTS.items()]


@router.post("/applications/{app_id}/twin/predict")
def twin_predict(app_id: int, body: TwinIn, db: Session = Depends(get_session), _: User = Depends(viewer)):
    """Prediction only, on an isolated copy. Nothing is persisted."""
    from .engine.twin import TwinError, run_twin
    a = get_app(db, app_id)
    sc, hd = _twin_inputs(body)
    cal = _twin_history(db, a.id) if body.calibrated else None
    try:
        return run_twin(load_state(db, a), sc, hd, get_settings().sandbox_dir, cal, seed=body.seed or 0,
                        samples=body.samples, rehearse_too=False)
    except TwinError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/applications/{app_id}/twin/rehearse", status_code=201)
def twin_rehearse(app_id: int, body: TwinIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    """Predict, then rehearse every plan in a sandbox, then compare. The run is stored and feeds calibration."""
    import secrets

    from .engine.twin import TwinError, run_twin
    a = get_app(db, app_id)
    sc, hd = _twin_inputs(body)
    cal = _twin_history(db, a.id) if body.calibrated else None
    seed = body.seed if body.seed is not None else secrets.randbelow(2**31)
    try:
        out = run_twin(load_state(db, a), sc, hd, get_settings().sandbox_dir, cal, seed=seed, samples=body.samples,
                       restore_engine=get_settings().restore_engine_obj())
    except TwinError as e:
        raise HTTPException(422, str(e)) from None
    hs = out["prediction"].get("history_size", {})
    t = TwinRun(application_id=a.id, scenarios=out["scenarios"], hidden=out["hidden"], seed=str(seed),
                calibrated=bool(out["calibration_in_use"] or hs.get("rto_ratios", 0) >= 10 or hs.get("rpo_residuals", 0) >= 5),
                prediction=jsonable(out["prediction"]),
                rehearsal=jsonable(out["rehearsal"]), comparison=jsonable(out["comparison"]))
    db.add(t)
    db.flush()
    cmp = out["comparison"]
    add_evidence(db, a.id, "twin_rehearsal", "twin_run", t.id, cmp["outcome"],
                 {"twin_run_id": t.id, "scenarios": out["scenarios"], "hidden": out["hidden"], "seed": seed,
                  "predicted_success": cmp["predicted_success"], "actual_success": cmp["actual_success"],
                  "rto_error_min": cmp["rto_error_min"], "simulated": True})
    audit(db, user.username, "twin.rehearse", f"application:{a.id}", cmp["outcome"], {"twin_run_id": t.id})
    db.commit()
    return {**out, "id": t.id}


@router.get("/applications/{app_id}/twin/runs")
def twin_runs(app_id: int, limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    return [ser_twin(t, full=False) for t in db.scalars(select(TwinRun).where(TwinRun.application_id == app_id)
                                                         .order_by(TwinRun.id.desc()).limit(limit))]


@router.get("/twin-runs/{run_id}")
def twin_run(run_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    t = db.get(TwinRun, run_id)
    if not t:
        raise HTTPException(404, "twin run not found")
    return ser_twin(t)


@router.get("/applications/{app_id}/twin/accuracy")
def twin_accuracy(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    from .engine.twin import MIN_CALIBRATION_SAMPLES, MIN_CONFORMAL, accuracy
    get_app(db, app_id)
    runs = list(db.scalars(select(TwinRun).where(TwinRun.application_id == app_id).order_by(TwinRun.id)))
    h = _twin_history(db, app_id)
    return {"overall": accuracy([r.comparison for r in runs]),
            "uncalibrated": accuracy([r.comparison for r in runs if not r.calibrated]),
            "calibrated": accuracy([r.comparison for r in runs if r.calibrated]),
            "calibration": {k: {kk: v[kk] for kk in ("n", "mean_ratio", "p10", "p90")} for k, v in h["steps"].items()},
            "history": {"rto_ratios": len(h["rto_ratios"]), "rpo_residuals": len(h["rpo_residuals"]), "unseen": h["unseen"]},
            "min_calibration_samples": MIN_CALIBRATION_SAMPLES, "min_conformal_samples": MIN_CONFORMAL, "simulated": True,
            "ground_truth": ("synthetic: simulated clock + chosen hidden faults; restore steps include the measured restore "
                             "time; not real cloud recovery measurements")}


@router.post("/applications/{app_id}/twin/matrix")
def twin_matrix(app_id: int, body: TwinMatrixIn, db: Session = Depends(get_session), _: User = Depends(operator)):
    from .engine.twin import TwinError, compound_matrix
    try:
        return compound_matrix(load_state(db, get_app(db, app_id)), get_settings().sandbox_dir, body.scenarios)
    except TwinError as e:
        raise HTTPException(422, str(e)) from None


# ---------------------------------------------------------------------------- dependency analysis

@router.get("/applications/{app_id}/dependency-analysis")
def dependency_analysis(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    from .engine.depanalysis import analysis
    st = load_state(db, get_app(db, app_id))
    sel = evaluate_state(st)["optimization"]["selected_strategy"]
    s = next((x for x in st.strategies if x.type == sel), None) or (st.strategies[0] if st.strategies else None)
    out = analysis(st, s.params if s else None)
    out["critical_path_strategy"] = s.type if s else None
    return out


@router.post("/applications/{app_id}/impact")
def impact(app_id: int, body: ImpactIn, db: Session = Depends(get_session), _: User = Depends(viewer)):
    from .engine.depanalysis import impact_of
    try:
        return impact_of(load_state(db, get_app(db, app_id)), body.failed, body.side)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


# ---------------------------------------------------------------------------- parametric optimization

@router.post("/applications/{app_id}/optimize/sensitivity")
def optimize_sensitivity(app_id: int, body: SensitivityIn, db: Session = Depends(get_session), _: User = Depends(viewer)):
    """How the selected strategy and its cost change when RTO, RPO or budget change (dry run, nothing saved)."""
    from .engine.sensitivity import analyse
    st = load_state(db, get_app(db, app_id))
    wi = {k: v for k, v in body.model_dump(exclude={"grid"}).items() if v is not None}
    return {**analyse(st, wi or None, grid=body.grid), "persisted": False}


@router.post("/applications/{app_id}/optimize/parametric")
def optimize_parametric(app_id: int, body: ParametricIn, db: Session = Depends(get_session), _: User = Depends(viewer)):
    """Search standby size and backup interval for the cheapest configuration meeting the policy (dry run)."""
    from .engine.paramopt import search
    st = load_state(db, get_app(db, app_id))
    overrides = {k: v for k, v in body.model_dump(exclude={"step"}).items() if v is not None}
    return {**search(st, overrides, step=body.step), "persisted": False, "what_if": bool(overrides)}


# ---------------------------------------------------------------------------- recovery trust

@router.post("/backups/{backup_id}/restore-test")
def backup_restore_test(backup_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    """Restore the backup into an isolated database, verify it against the source manifest and run test transactions."""
    from .engine.trust import measured, restore_test, summarize
    b = db.get(Backup, backup_id)
    if not b:
        raise HTTPException(404, "backup not found")
    comp = db.get(Component, b.component_id)
    prim = next((r for r in comp.resources if r.environment.role == "primary"), None)
    schema = (prim.attributes or {}).get("schema_version") if prim and comp.type == "database" else None
    from .engine.state import BackupInfo
    v = BackupVerifier().verify(BackupInfo(b.id, b.component_id, b.path, b.sha256, b.size_bytes, b.created_at))
    rep = restore_test(b.path, schema, utcnow(), get_settings().restore_engine_obj()) if v["valid"] else None
    result = "valid" if rep and rep["valid"] and not rep["legacy"] else "legacy" if rep and rep["valid"] else "invalid"
    payload = {"backup_id": b.id, "checksum": v, "restore_test": summarize(rep) if rep else None,
               "measured": measured(rep) if rep else None, "simulated": True}
    add_evidence(db, comp.application_id, "backup_restore_test", "backup", b.id, result, payload)
    audit(db, user.username, "backup.restore_test", f"backup:{b.id}", result)
    db.commit()
    return {"backup": ser_backup(b), "result": result, "checksum": v, "restore_test": rep}


# ---------------------------------------------------------------------------- transaction ledger & reconciliation

@router.get("/applications/{app_id}/ledger")
def ledger_summary(app_id: int, db: Session = Depends(get_session), _: User = Depends(viewer)):
    get_app(db, app_id)
    return {**ledger.summary(db, app_id), "simulated": True}


@router.post("/applications/{app_id}/ledger/init", status_code=201)
def ledger_init(app_id: int, db: Session = Depends(get_session), user: User = Depends(operator)):
    a = get_app(db, app_id)
    created = ledger.ensure(db, a)
    audit(db, user.username, "ledger.init", f"application:{app_id}", "created" if created else "exists")
    db.commit()
    return {"created": created, **ledger.summary(db, app_id)}


@router.post("/applications/{app_id}/ledger/traffic")
def ledger_traffic(app_id: int, body: LedgerTrafficIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    """Simulated application traffic: committed on the active writer, replicated after the replica lag."""
    a = get_app(db, app_id)
    out = ledger.write_traffic(db, a, body.count)
    db.commit()
    return out


@router.post("/applications/{app_id}/ledger/write")
def ledger_write(app_id: int, body: LedgerWriteIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    """A client write that goes through the storage node's fencing check (writer epoch enforcement)."""
    a = get_app(db, app_id)
    try:
        out = ledger.client_write(db, a, body.side, body.client_epoch, body.count)
    except ledger.FencedWriteRejected as e:
        audit(db, user.username, "ledger.write_rejected", f"application:{app_id}", "rejected",
              {"side": body.side, "client_epoch": body.client_epoch, "reason": e.detail})
        db.commit()
        raise
    db.commit()
    return {"accepted": True, **out}


@router.post("/applications/{app_id}/simulator/ledger-fault")
def ledger_fault(app_id: int, body: LedgerFaultIn, db: Session = Depends(get_session), user: User = Depends(operator)):
    """Damage one copy of the ledger (drop, duplicate or alter transactions) to exercise reconciliation."""
    a = get_app(db, app_id)
    out = ledger.inject_fault(db, a, body.side, body.kind, body.count)
    audit(db, user.username, "simulator.ledger_fault", f"application:{app_id}", details=out)
    db.commit()
    return {"simulated": True, **out}


@router.get("/applications/{app_id}/reconcile")
def ledger_reconcile(app_id: int, source: str = Query("primary"), target: str = Query("recovery"),
                     db: Session = Depends(get_session), user: User = Depends(viewer)):
    """Transaction-level comparison of the two ledger copies (missing, extra, duplicates, altered, balances, RPO)."""
    from .engine.reconcile import describe as rdescribe
    a = get_app(db, app_id)
    if not ledger.exists(db, app_id):
        raise HTTPException(409, "no ledger yet: POST /ledger/init first")
    rep = ledger.reconcile_sides(db, a, source, target)
    rep["summary"] = rdescribe(rep)
    return rep


@router.post("/applications/{app_id}/ledger/replay")
def ledger_replay(app_id: int, db: Session = Depends(get_session), user: User = Depends(admin)):
    """Reconcile before failback: replay primary-only transactions (orphaned + split-brain) onto the recovery writer."""
    a = get_app(db, app_id)
    out = ledger.replay_to_recovery(db, a)
    add_evidence(db, app_id, "ledger_replay", "application", app_id, "replayed", {**out, "simulated": True})
    audit(db, user.username, "ledger.replay", f"application:{app_id}", "ok", out)
    db.commit()
    return out
