"""Recovery Orchestration Engine: controlled, approval-gated SIMULATED failover and failback.

No real cloud resources are touched. Step timings come from a simulated clock
(predicted duration x deterministic per-step variance) and are labelled as such. Backup
restore steps really copy and checksum-verify the backup file inside a sandbox directory.
"""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import threading
import time
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import metrics
from .config import get_settings
from .db import utcnow
from .engine.checks import BackupVerifier, path_test
from .engine.graph import recovery_order
from .engine.state import AppState, BackupInfo
from .engine.trust import describe, measured, restore_test, summarize
from .engine.util import jsonable
from .models import Application, Backup, CloudEnvironment, RecoveryExecution, Resource
from . import ledger
from .services import add_evidence, audit, load_state, run_full_validation

FAILBACK_SYNC_RATIO = 0.1  # fraction of data assumed changed while running in the recovery cloud
TIMING_SOURCE = "simulated_clock"
RECOVERY_LOCK_BASE = 7_203_100  # pg advisory lock id = base + application id
STALE_RUNNING_MIN = 30
FENCE_KEYS = ("fenced", "fence_epoch", "writer_epoch", "writes_since_fence")
_proc_locks: dict[int, threading.Lock] = {}
_proc_guard = threading.Lock()


# ---------------------------------------------------------------------------- one recovery at a time

@contextmanager
def recovery_lock(db: Session, app_id: int, ignore_exec: int | None = None):
    """At most one failover/failback per application: process lock + PostgreSQL advisory lock + running-row check.
    Any second attempt gets HTTP 409 instead of running concurrently."""
    with _proc_guard:
        lock = _proc_locks.setdefault(app_id, threading.Lock())
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "another failover/failback of this application is in progress")
    pg_conn = None
    try:
        bind = db.get_bind()
        if bind.dialect.name == "postgresql":
            pg_conn = bind.connect()  # dedicated connection: the session releases its connection on every commit
            got = pg_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": RECOVERY_LOCK_BASE + app_id}).scalar()
            if not got:
                pg_conn.close()
                pg_conn = None
                raise HTTPException(409, "another failover/failback of this application is in progress (other process)")
        cutoff = utcnow() - timedelta(minutes=STALE_RUNNING_MIN)
        waiting = db.scalar(select(RecoveryExecution).where(RecoveryExecution.application_id == app_id,
                                                            RecoveryExecution.status == "needs_manual",
                                                            RecoveryExecution.id != (ignore_exec or -1)).limit(1))
        if waiting is not None:
            raise HTTPException(409, f"recovery execution #{waiting.id} is waiting for manual intervention; "
                                     "resolve it (retry or abandon) first")
        for ex in db.scalars(select(RecoveryExecution).where(RecoveryExecution.application_id == app_id,
                                                             RecoveryExecution.status == "running")):
            if ex.started_at and ex.started_at >= cutoff:
                raise HTTPException(409, f"recovery execution #{ex.id} is still running")
            ex.status = "aborted"  # left over from a crashed process
            ex.details = jsonable({**(ex.details or {}), "outcome_reason": "stale: process ended while running"})
        db.commit()
        yield
    finally:
        if pg_conn is not None:
            try:
                pg_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": RECOVERY_LOCK_BASE + app_id})
                pg_conn.commit()
            finally:
                pg_conn.close()
        lock.release()


# ---------------------------------------------------------------------------- fencing

def _epoch(envs: dict) -> int:
    return max(int((envs[r].attributes or {}).get("writer_epoch", 0) or 0) for r in ("primary", "recovery"))


def _fence(db: Session, envs: dict, old: str, new: str) -> int:
    """Fence the old writer before the new one is promoted. Works even if the old side is unreachable: storage and
    clients must present the current writer epoch, so writes from the fenced side are rejected (simulated)."""
    epoch = _epoch(envs) + 1
    _set_attrs(db, CloudEnvironment, envs[old].id, fenced=True, fence_epoch=epoch, writes_since_fence=0)
    _set_attrs(db, CloudEnvironment, envs[new].id, fenced=False, writer_epoch=epoch)
    db.flush()
    return epoch


def _unfence_after_abort(db: Session, envs: dict, old: str, new: str, previous: dict):
    """Recovery aborted before cutover: the old writer keeps serving, so its fence is lifted again."""
    _set_attrs(db, CloudEnvironment, envs[old].id, **previous[old])
    _set_attrs(db, CloudEnvironment, envs[new].id, **previous[new])
    db.flush()


def _variance(exec_id: int, i: int) -> float:
    u = int(hashlib.sha256(f"{exec_id}:{i}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return round(0.9 + 0.35 * u, 4)


def _require_confirm(confirm: bool, action: str):
    if not confirm:
        raise HTTPException(400, f"{action} is production-impacting: explicit confirmation (confirm=true) is required")


def _finish(db: Session, app: Application, ex: RecoveryExecution, steps: list, status: str, reason: str, actor: str):
    ex.status = status
    ex.steps = jsonable(steps)
    ex.finished_at = utcnow()
    if status == "completed":
        ex.actual_rto_min = round(sum(s.get("actual_min") or 0 for s in steps), 2)
    if reason:
        ex.details = jsonable({**(ex.details or {}), "outcome_reason": reason})
    db.flush()
    payload = {
        "execution_id": ex.id, "application_id": app.id, "kind": ex.kind, "status": status, "strategy": ex.strategy_type,
        "approved_by": ex.approved_by, "reason": ex.reason, "predicted_rto_min": ex.predicted_rto_min,
        "actual_rto_min": ex.actual_rto_min, "predicted_rpo_min": ex.predicted_rpo_min, "actual_rpo_min": ex.actual_rpo_min,
        "timing_source": TIMING_SOURCE, "steps": steps, "outcome_reason": reason, "active_site": app.active_site,
        "simulated": True,
    }
    add_evidence(db, app.id, ex.kind, "recovery_execution", ex.id, status, payload)
    audit(db, actor, f"recovery.{ex.kind}", f"application:{app.id}", status, {"execution_id": ex.id, "reason": reason})
    metrics.EXECUTIONS.labels(kind=ex.kind, status=status).inc()
    db.commit()
    return ex


def _set_attrs(db: Session, model, resource_id: int, **changes):
    obj = db.get(model, resource_id)
    obj.attributes = {**(obj.attributes or {}), **changes}


def failover(db: Session, app: Application, actor: str, confirm: bool, reason: str,
             faults: dict | None = None) -> RecoveryExecution:
    from .engine.faults import FaultError, validate
    _require_confirm(confirm, "Failover")
    try:
        faults = validate(faults, {c.key for c in app.components})
    except FaultError as e:
        raise HTTPException(422, str(e)) from None
    with recovery_lock(db, app.id):
        db.refresh(app)
        return _failover(db, app, actor, reason, faults)


def failback(db: Session, app: Application, actor: str, confirm: bool, reason: str) -> RecoveryExecution:
    _require_confirm(confirm, "Failback")
    with recovery_lock(db, app.id):
        db.refresh(app)
        return _failback(db, app, actor, reason)


def _failover(db: Session, app: Application, actor: str, reason: str, faults: dict | None = None) -> RecoveryExecution:
    if app.active_site != "primary":
        raise HTTPException(409, "application is already running in the recovery environment; run failback first")
    ex = RecoveryExecution(application_id=app.id, kind="failover", status="running", reason=reason, approved_by=actor,
                           timing_source=TIMING_SOURCE)
    db.add(ex)
    db.flush()
    steps: list[dict] = []
    wall0 = time.perf_counter()

    def log(name, status, detail="", **kw):
        steps.append({"step": len(steps) + 1, "name": name, "status": status, "detail": detail, **kw})

    log("Disaster event received / recovery initiated", "done", reason or "manual drill")
    # 1-5: readiness, dependencies, recovery point, optimizer (persisted as a validation run with evidence)
    run = run_full_validation(db, app, actor, trigger=f"failover pre-check (execution {ex.id})")
    opt = run.optimization
    ex.details = jsonable({"validation_run_id": run.id})
    log("Recovery readiness, dependency, recovery-point and strategy evaluation", "done",
        f"validation run #{run.id}: {run.final_decision}", validation_run_id=run.id)
    if run.final_decision != "RECOVERY_APPROVABLE":
        blockers = [r.message for r in run.results if r.result == "fail" and r.mandatory]
        detail = "; ".join(blockers) if blockers else " ".join(opt.get("explanation", []))
        log("Safety gate", "rejected", detail)
        return _finish(db, app, ex, steps, "rejected", f"{run.final_decision}: {detail}", actor)

    sel = next(s for s in opt["strategies"] if s["type"] == opt["selected_strategy"])
    ex.strategy_type = sel["type"]
    ex.predicted_rto_min = sel["predicted_rto_min"]
    ex.predicted_rpo_min = sel["predicted_rpo_min"]
    log("Authorization and safety conditions", "done", f"approved by {actor}; strategy {sel['name']}")

    envs = {e.role: e for e in app.environments}
    previous = {r: {k: (envs[r].attributes or {}).get(k) for k in FENCE_KEYS} for r in ("primary", "recovery")}
    state = load_state(db, app)
    plan = build_plan(state, sel)
    ex.details = jsonable({**ex.details, "plan": plan, "next_index": 0, "completed": [], "faults": faults or {},
                           "previous_fence": previous, "state": "PRE_CHECK", "selected": {k: sel[k] for k in (
                               "type", "name", "predicted_rto_min", "predicted_rpo_min")}, "wall0": time.time()})
    db.flush()
    return _execute(db, app, ex, steps, actor)


# ---------------------------------------------------------------------------- recovery state machine

PHASES = ("PRE_CHECK", "FENCE_PRIMARY", "PREPARE_CAPACITY", "RESTORE_DATA", "START_SERVICES", "RUN_HEALTH_TESTS",
          "SWITCH_TRAFFIC", "COMPLETED")
TERMINAL = ("COMPLETED", "ROLLED_BACK", "MANUAL_INTERVENTION", "ABANDONED")


def build_plan(state: AppState, sel: dict) -> list[dict]:
    """The selected strategy's steps as a state-machine plan. Each step declares its phase, whether it can be undone
    and the compensating action. Service start-up is expanded per component in dependency order."""
    order = [state.components[i] for i in recovery_order(state)]
    hosted = [c for c in order if c.is_hosted]
    plan = [{"name": "Fence old primary before promotion", "kind": "fence", "phase": "FENCE_PRIMARY", "predicted_min": 0.0,
             "reversible": True, "compensation": "lift the fence: the primary keeps its previous writer epoch"}]
    for st in sel["steps"]:
        k = st["kind"]
        base = {"name": st["name"], "kind": k, "predicted_min": st["predicted_min"], "component": st.get("component"),
                **({"backup_id": st["backup_id"]} if st.get("backup_id") else {}),
                **({"components": st["components"]} if st.get("components") else {})}
        if k in ("provision", "scale"):
            plan.append({**base, "phase": "PREPARE_CAPACITY", "reversible": True,
                         "compensation": "release the recovery capacity allocated by this step"})
        elif k == "promote":
            plan.append({**base, "phase": "RESTORE_DATA", "reversible": False,
                         "compensation": None,
                         "irreversible_reason": ("promoted replicas stop following the primary; turning them back into "
                                                 "replicas needs a re-seed from the primary, which is down")})
        elif k == "restore":
            plan.append({**base, "phase": "RESTORE_DATA", "reversible": True,
                         "compensation": "discard the restored recovery database (the backup itself is untouched)"})
        elif k == "verify":
            per = round(st["predicted_min"] / max(1, len(hosted)), 6)
            for c in hosted:
                plan.append({"name": f"Start {c.name}", "kind": "start", "phase": "START_SERVICES", "predicted_min": per,
                             "component": c.key, "component_type": c.type, "reversible": True,
                             "compensation": f"stop {c.name} in the recovery cloud"})
            plan.append({"name": "Application-level verification", "kind": "health", "phase": "RUN_HEALTH_TESTS",
                         "predicted_min": 0.0, "reversible": True, "compensation": None})
        elif k == "cutover":
            plan.append({**base, "phase": "SWITCH_TRAFFIC", "reversible": False, "compensation": None,
                         "irreversible_reason": "clients now write to the recovery side"})
    if not any(p["kind"] == "health" for p in plan):
        i = next((n for n, p in enumerate(plan) if p["kind"] == "cutover"), len(plan))
        plan.insert(i, {"name": "Application-level verification", "kind": "health", "phase": "RUN_HEALTH_TESTS",
                        "predicted_min": 0.0, "reversible": True, "compensation": None})
    for n, p in enumerate(plan):
        p["index"] = n
    return plan


def _phase(ex: RecoveryExecution, phase: str):
    ex.details = jsonable({**(ex.details or {}), "state": phase,
                           "state_history": (ex.details or {}).get("state_history", []) + [
                               {"state": phase, "at": utcnow().isoformat() + "Z"}]})


def _run_step(db: Session, app: Application, ex: RecoveryExecution, p: dict, faults: dict, envs: dict, state: AppState,
              sandbox: Path) -> dict:
    """Execute one plan step with the timeout/retry policy. Returns {ok, minutes, attempts, detail, extra, reason}."""
    from .engine.faults import run_attempts
    k, i = p["kind"], p["index"]
    seed = f"{ex.id}:{(ex.details or {}).get('resume_count', 0)}"
    if k == "fence":
        epoch = _fence(db, envs, "primary", "recovery")
        ex.details = jsonable({**ex.details, "writer_epoch": epoch})
        return {"ok": True, "minutes": 0.0, "attempts": [], "extra": {"writer_epoch": epoch},
                "detail": f"writer epoch {epoch} issued to the recovery side; primary fenced (writes with epoch < {epoch} are rejected)"}
    if k == "health":
        pt = path_test(state, "recovery")
        if not pt["passed"]:
            return {"ok": False, "minutes": 0.0, "attempts": [], "reason": "; ".join(pt["failures"]),
                    "detail": "; ".join(pt["failures"])}
        extra, detail = {}, ("synthetic test transaction passed on all critical paths"
                             + (f" (degraded: {', '.join(pt['degraded'])})" if pt["degraded"] else ""))
        if ledger.exists(db, app.id):
            rep = ledger.reconcile_sides(db, app, "primary", "recovery")
            extra["reconciliation"] = {kk: rep[kk] for kk in ("status", "counts", "loss_window_min", "within_rpo",
                                                              "latest_committed_present", "balances_consistent")}
            ex.details = jsonable({**ex.details, "ledger_rpo_min": rep["loss_window_min"]})
            detail += (f"; ledger: {rep['counts']['missing']} transaction(s) committed on the primary are not on the "
                       f"recovery side (data-loss window {rep['loss_window_min']} min, "
                       f"{'within' if rep['within_rpo'] else 'EXCEEDS'} RPO)")
            if rep["counts"]["duplicates"] or rep["counts"]["altered"] or rep["counts"]["extra"]:
                return {"ok": False, "minutes": 0.0, "attempts": [], "extra": extra,
                        "reason": "recovery ledger is corrupt: " + ledger_describe(rep),
                        "detail": "recovery ledger is corrupt: " + ledger_describe(rep)}
        return {"ok": True, "minutes": 0.0, "attempts": [], "detail": detail, "extra": extra}
    r = run_attempts(p["predicted_min"], _variance(ex.id, i), faults, k, seed, i, p.get("component"), p.get("component_type"))
    extra = {"attempts": r["attempts"]}
    if not r["ok"]:
        return {"ok": False, "minutes": r["minutes"], "attempts": r["attempts"], "extra": extra, "reason": r["reason"],
                "detail": f"failed after {len(r['attempts'])} attempt(s): {r['reason']}"}
    if k == "restore":
        b = db.get(Backup, p.get("backup_id")) if p.get("backup_id") else None
        if not b:
            return {"ok": False, "minutes": r["minutes"], "attempts": r["attempts"], "extra": extra,
                    "reason": "no valid backup available", "detail": "no valid backup available"}
        sandbox.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        dst = sandbox / Path(b.path).name
        shutil.copyfile(b.path, dst)
        v = BackupVerifier().verify(BackupInfo(-b.id, b.component_id, str(dst), b.sha256, b.size_bytes, b.created_at))
        extra["restored_backup_id"] = b.id
        if not v["valid"]:
            extra["sandbox_wall_clock_ms"] = round((time.perf_counter() - t0) * 1000, 3)
            return {"ok": False, "minutes": r["minutes"], "attempts": r["attempts"], "extra": extra,
                    "reason": "restored data failed integrity verification", "detail": "restored copy failed SHA-256 verification"}
        comp = state.components.get(b.component_id)
        schema = comp.primary.get("schema_version") if comp and comp.type == "database" else None
        rep = restore_test(str(dst), schema, utcnow(), get_settings().restore_engine_obj())
        extra.update(restore_measured=measured(rep), restore_test=summarize(rep),
                     sandbox_wall_clock_ms=round((time.perf_counter() - t0) * 1000, 3))
        if not rep["valid"]:
            return {"ok": False, "minutes": r["minutes"], "attempts": r["attempts"], "extra": extra,
                    "reason": "restored data failed the restore test; traffic NOT redirected",
                    "detail": f"restored copy passed SHA-256 but failed the restore test: {describe(rep)}"}
        if rep["measured_rpo_min"] is not None:
            extra["measured_rpo_min"] = rep["measured_rpo_min"]
        return {"ok": True, "minutes": r["minutes"], "attempts": r["attempts"], "extra": extra,
                "detail": f"backup #{b.id} restored to sandbox and SHA-256 verified; {describe(rep)}"}
    if k == "cutover":
        app.active_site = "recovery"
        _set_attrs(db, CloudEnvironment, envs["recovery"].id, serving_traffic=True)
        _set_attrs(db, CloudEnvironment, envs["primary"].id, serving_traffic=False)
        return {"ok": True, "minutes": r["minutes"], "attempts": r["attempts"], "extra": extra,
                "detail": f"traffic redirected to {state.recovery_env.provider.upper()} {state.recovery_env.region} (simulated)"}
    detail = {"provision": "recovery compute, network and storage provisioned (simulated)",
              "scale": "standby scaled to production capacity (simulated)",
              "promote": "replicas promoted: " + ", ".join(p.get("components", [])),
              "start": f"{p.get('component')} started and reported healthy"}.get(k, "")
    if faults.get("replication_lag") is not None and k == "promote":
        extra["true_replica_lag_min"] = faults["replication_lag"]
        ex.details = jsonable({**ex.details, "fault_rpo_min": faults["replication_lag"]})
    return {"ok": True, "minutes": r["minutes"], "attempts": r["attempts"], "extra": extra, "detail": detail}


def ledger_describe(rep: dict) -> str:
    from .engine.reconcile import describe as rd
    return rd(rep)


def _compensate(db: Session, ex: RecoveryExecution, plan: list[dict], completed: list[int], envs: dict, steps: list,
                failed: dict) -> tuple[str, list[str]]:
    """Undo what can safely be undone, newest first. Returns (terminal state, manual actions required).
    Nothing before the most recent irreversible step is reversed: blindly undoing it could create two writers."""
    done = [plan[i] for i in completed]
    last_irrev = max((n for n, p in enumerate(done) if not p["reversible"]), default=-1)
    to_undo = [p for p in done[last_irrev + 1:] if p.get("compensation")]
    for p in reversed(to_undo):
        if p["kind"] == "fence":
            prev = (ex.details or {}).get("previous_fence") or {}
            _unfence_after_abort(db, envs, "primary", "recovery", prev)
            steps.append({"step": len(steps) + 1, "name": "Release fence (recovery aborted before cutover)", "status": "done",
                          "detail": "primary keeps serving with its previous writer epoch", "predicted_min": 0.0,
                          "actual_min": 0.0, "kind": "unfence", "phase": "COMPENSATE"})
        else:
            steps.append({"step": len(steps) + 1, "name": f"Compensate: {p['name']}", "status": "done",
                          "detail": p["compensation"] + " (simulated)", "predicted_min": 0.0, "actual_min": 0.0,
                          "kind": "compensate", "phase": "COMPENSATE", "compensates": p["index"]})
    if last_irrev < 0:
        return "ROLLED_BACK", []
    irrev = done[last_irrev]
    manual = [f"'{irrev['name']}' cannot be undone automatically: {irrev.get('irreversible_reason', '')}.",
              f"Recovery stopped at '{failed['name']}'. Fix the cause, then resume from this checkpoint "
              f"(POST /api/executions/{ex.id}/resolve with action=retry), or abandon the recovery (action=abandon), "
              "which keeps the primary fenced until the recovery database has been re-seeded.",
              "The primary stays fenced: two writers must never be active at the same time."]
    return "MANUAL_INTERVENTION", manual


def _execute(db: Session, app: Application, ex: RecoveryExecution, steps: list, actor: str) -> RecoveryExecution:
    d = ex.details
    plan, faults = d["plan"], d.get("faults") or {}
    completed = list(d.get("completed", []))
    envs = {e.role: e for e in app.environments}
    sandbox = Path(get_settings().sandbox_dir) / f"exec_{ex.id}"
    try:
        for i in range(d.get("next_index", 0), len(plan)):
            p = plan[i]
            if (ex.details or {}).get("state") != p["phase"]:
                _phase(ex, p["phase"])
            state = load_state(db, app)
            res = _run_step(db, app, ex, p, faults, envs, state, sandbox)
            entry = {"step": len(steps) + 1, "name": p["name"], "status": "done" if res["ok"] else "failed",
                     "detail": res["detail"], "predicted_min": p["predicted_min"],
                     "actual_min": round(res["minutes"], 3) if res["ok"] else (round(res["minutes"], 3) or None),
                     "kind": p["kind"], "phase": p["phase"], "checkpoint": i, **(res.get("extra") or {})}
            steps.append(entry)
            if res["ok"]:
                completed.append(i)
                ex.details = jsonable({**ex.details, "completed": completed, "next_index": i + 1})
                ex.steps = jsonable(steps)
                db.flush()
                continue
            # failure: compensate and stop in a safe state
            ex.details = jsonable({**ex.details, "completed": completed, "next_index": i, "failed_index": i})
            terminal, manual = _compensate(db, ex, plan, completed, envs, steps, p)
            _phase(ex, terminal)
            if terminal == "ROLLED_BACK":
                return _finish(db, app, ex, steps, "aborted", res["reason"], actor)
            ex.details = jsonable({**ex.details, "manual_actions": manual})
            return _finish(db, app, ex, steps, "needs_manual", f"{res['reason']} (needs manual intervention)", actor)
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    _phase(ex, "COMPLETED")
    sel = ex.details["selected"]
    rpo_meas = [s.get("measured_rpo_min") for s in steps if s.get("measured_rpo_min") is not None]
    if rpo_meas:
        ex.actual_rpo_min, rpo_source = round(max(rpo_meas), 2), "restored data (last committed transaction in the restored recovery point)"
    elif ex.details.get("ledger_rpo_min") is not None:
        ex.actual_rpo_min = ex.details["ledger_rpo_min"]
        rpo_source = "transaction ledger: last transaction on both copies vs the primary's last commit"
    elif ex.details.get("fault_rpo_min") is not None:
        ex.actual_rpo_min, rpo_source = ex.details["fault_rpo_min"], "injected true replica lag"
    else:
        ex.actual_rpo_min, rpo_source = sel["predicted_rpo_min"], "replica lag reported at execution time"
    ex.details = jsonable({**ex.details, "rpo_source": rpo_source,
                           "orchestration_wall_clock_ms": round((time.time() - ex.details.get("wall0", time.time())) * 1000, 3)})
    ex_result = _finish(db, app, ex, steps, "completed", "", actor)
    ex_result.details = jsonable({**ex_result.details,
                                  "rto_prediction_error_min": round(ex_result.actual_rto_min - ex_result.predicted_rto_min, 3)})
    db.commit()
    return ex_result


def resolve(db: Session, ex: RecoveryExecution, actor: str, action: str, confirm: bool, clear_faults: bool,
            reason: str) -> RecoveryExecution:
    """Operator decision for an execution in MANUAL_INTERVENTION: retry from the failed checkpoint, or abandon."""
    _require_confirm(confirm, f"Recovery {action}")
    if ex.status != "needs_manual":
        raise HTTPException(409, f"execution #{ex.id} is {ex.status}, not waiting for manual intervention")
    app = db.get(Application, ex.application_id)
    with recovery_lock(db, app.id, ignore_exec=ex.id):
        db.refresh(app)
        db.refresh(ex)
        steps = list(ex.steps or [])
        hist = (ex.details or {}).get("resolutions", []) + [{"action": action, "by": actor, "reason": reason,
                                                            "at": utcnow().isoformat() + "Z"}]
        if action == "abandon":
            envs = {e.role: e for e in app.environments}
            for c in app.components:
                if c.type == "database":
                    r = next((r for r in c.resources if r.environment_id == envs["recovery"].id), None)
                    if r:
                        r.attributes = {**(r.attributes or {}), "replication_status": "reseed_required"}
            steps.append({"step": len(steps) + 1, "name": "Recovery abandoned by operator", "status": "done",
                          "detail": "primary stays fenced; recovery databases marked reseed_required (replication strategies "
                                    "are blocked until they are re-seeded)", "kind": "abandon", "phase": "ABANDONED",
                          "predicted_min": 0.0, "actual_min": 0.0})
            ex.details = jsonable({**ex.details, "resolutions": hist})
            _phase(ex, "ABANDONED")
            return _finish(db, app, ex, steps, "abandoned", reason or "abandoned by operator", actor)
        ex.status = "running"
        ex.details = jsonable({**ex.details, "resolutions": hist, "resume_count": ex.details.get("resume_count", 0) + 1,
                               **({"faults": {}} if clear_faults else {})})
        steps.append({"step": len(steps) + 1, "name": f"Resume from checkpoint {ex.details['next_index']}", "status": "done",
                      "detail": f"approved by {actor}" + (f": {reason}" if reason else ""), "kind": "resume",
                      "phase": "RESUME", "predicted_min": 0.0, "actual_min": 0.0})
        db.flush()
        return _execute(db, app, ex, steps, actor)


def _primary_problems(state: AppState) -> list[str]:
    probs = []
    if not state.primary_env.attributes.get("network_up", True):
        probs.append("primary network is down")
    for c in sorted(state.components.values(), key=lambda c: c.key):
        if c.is_hosted and c.primary.get("status", "healthy") != "healthy":
            probs.append(f"primary {c.name} is {c.primary.get('status')}")
    return probs


SYNC_ROWS = 500


def _recovery_snapshot(app_id: int, comp_key: str, epoch: int, taken_at: str, schema: str | None, fault: str | None) -> bytes:
    """Data snapshot of the recovery-side database written for synchronization back to the primary.
    The manifest is computed by the SOURCE before transfer; a transfer fault (simulator attribute sync_fault on the
    recovery database resource) damages the payload afterwards, exactly what the consistency check must catch."""
    from .engine.trust import DUMP_FORMAT_V2, build_manifest
    rng = random.Random(f"failback:{app_id}:{comp_key}:{epoch}")
    rows = [{"id": i, "account": f"ACC{rng.randint(100000, 999999)}", "balance": round(rng.uniform(0, 1e5), 2)}
            for i in range(SYNC_ROWS)]
    manifest = build_manifest(rows, taken_at)
    if fault == "drop_row":
        rows = rows[:-1]
    elif fault == "alter_row":
        rows[len(rows) // 2] = {**rows[len(rows) // 2], "balance": round(rows[len(rows) // 2]["balance"] + 1.0, 2)}
    return json.dumps({"format": DUMP_FORMAT_V2, "component": comp_key, "taken_at": taken_at, "schema_version": schema,
                       "manifest": manifest, "rows": rows, "purpose": "failback synchronization"}, sort_keys=True).encode()


def _failback(db: Session, app: Application, actor: str, reason: str) -> RecoveryExecution:
    if app.active_site != "recovery":
        raise HTTPException(409, "application is not running in the recovery environment")
    ex = RecoveryExecution(application_id=app.id, kind="failback", status="running", reason=reason, approved_by=actor,
                           timing_source=TIMING_SOURCE)
    db.add(ex)
    db.flush()
    state = load_state(db, app)
    envs = {e.role: e for e in app.environments}
    steps: list[dict] = []
    data = sorted((c for c in state.components.values() if c.type == "database"), key=lambda c: c.key)
    sync_min = round(sum(c.data_size_gb * FAILBACK_SYNC_RATIO for c in data) / 2.0, 3)
    plan = [("Confirm primary cloud is stable", 1.0), ("Check the fenced primary for writes (split-brain)", 0.0),
            ("Validate primary infrastructure", 1.0), ("Synchronize data recovery -> primary", sync_min),
            ("Check data consistency", 0.5), ("Approval gate", 0.0), ("Transfer writer epoch back to primary", 0.0),
            ("Move traffic back to primary (DNS cutover)", 1.0), ("Verify primary service", 1.0)]
    ex.predicted_rto_min = round(sum(m for _, m in plan), 2)
    ex.predicted_rpo_min = 0.0

    def log(i, status, detail="", **kw):
        name, m = plan[i]
        actual = round(m * _variance(ex.id, i), 3)
        steps.append({"step": i + 1, "name": name, "status": status, "detail": detail, "predicted_min": m,
                      "actual_min": actual if status == "done" else None, **kw})

    probs = _primary_problems(state)
    if probs:
        log(0, "failed", "; ".join(probs))
        return _finish(db, app, ex, steps, "aborted", "primary not stable: " + "; ".join(probs), actor)
    log(0, "done", "primary network and all hosted components healthy")

    pa, ra = state.primary_env.attributes, state.recovery_env.attributes
    writes = int(pa.get("writes_since_fence", 0) or 0)
    if pa.get("fenced"):
        if writes > 0:
            msg = (f"split-brain: the fenced primary accepted {writes} write(s) after it was fenced at epoch "
                   f"{pa.get('fence_epoch')}. Those writes are not in the recovery database; export them from the primary, "
                   "replay them on the recovery side, then reset writes_since_fence and retry. Failback NOT performed.")
            log(1, "failed", msg, writes_since_fence=writes)
            return _finish(db, app, ex, steps, "aborted", msg, actor)
        if pa.get("fence_epoch") != ra.get("writer_epoch"):
            msg = (f"writer epoch mismatch: primary was fenced at epoch {pa.get('fence_epoch')} but the recovery side holds "
                   f"epoch {ra.get('writer_epoch')}; another failover may have happened. Failback NOT performed.")
            log(1, "failed", msg)
            return _finish(db, app, ex, steps, "aborted", msg, actor)
        log(1, "done", f"no writes on the fenced primary since epoch {pa.get('fence_epoch')}")
    else:
        log(1, "done", "no fence recorded for this failover (it predates fencing); split-brain cannot be ruled out",
            warning=True)
    if ledger.exists(db, app.id):
        c = ledger.classify_primary_only(db, app)
        if c["split_brain"] or c["orphaned"]:
            msg = (f"transaction reconciliation required: {len(c['orphaned'])} transaction(s) committed on the primary "
                   f"before the fence were never replicated (lost by the failover) and {len(c['split_brain'])} were written "
                   "on the fenced primary after it (split-brain). Rebuilding the primary from the recovery side would "
                   "delete them. Review and replay them (POST /api/applications/{id}/ledger/replay), then retry. "
                   "Failback NOT performed.").replace("{id}", str(app.id))
            log(1, "failed", msg, orphaned=[r["txn_id"] for r in c["orphaned"]][:50],
                split_brain=[r["txn_id"] for r in c["split_brain"]][:50])
            return _finish(db, app, ex, steps, "aborted", msg, actor)
    pt = path_test(state, "primary")
    if not pt["passed"]:
        log(2, "failed", "; ".join(pt["failures"]))
        return _finish(db, app, ex, steps, "aborted", "primary validation failed: " + "; ".join(pt["failures"]), actor)
    log(2, "done", "primary critical paths pass synthetic test")

    # 3-4: synchronize a snapshot of the recovery data into the primary, verified by a real restore + consistency test
    epoch = int(ra.get("writer_epoch", 0) or 0)
    sandbox = Path(get_settings().sandbox_dir) / f"exec_{ex.id}"
    engine = get_settings().restore_engine_obj()
    synced, reports = {}, []
    try:
        sandbox.mkdir(parents=True, exist_ok=True)
        taken = utcnow().isoformat() + "Z"
        for c in data:
            schema = c.recovery.get("schema_version")
            payload = _recovery_snapshot(app.id, c.key, epoch, taken, schema, c.recovery.get("sync_fault"))
            p = sandbox / f"failback_{c.key}.json"
            p.write_bytes(payload)
            rep = restore_test(str(p), schema, utcnow(), engine)
            reports.append((c, rep, json.loads(payload)["manifest"]))
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    log(3, "done", f"{', '.join(c.name for c in data) or 'no databases'}: recovery snapshot transferred and loaded into "
        f"{reports[0][1]['engine_label'] if reports else 'n/a'}", sync={c.key: summarize(r) for c, r, _ in reports},
        sync_measured={c.key: measured(r) for c, r, _ in reports})
    bad = [(c, r) for c, r, _ in reports if not r["valid"]]
    if bad:
        detail = "; ".join(f"{c.name}: {describe(r)}" for c, r in bad)
        log(4, "failed", detail)
        return _finish(db, app, ex, steps, "aborted",
                       "data consistency check failed: the primary copy does not match the recovery data; failback NOT performed",
                       actor)
    ledger_rep = None
    if ledger.exists(db, app.id):
        n = ledger.rebuild_primary_from_recovery(db, app)
        ledger_rep = ledger.reconcile_sides(db, app, "recovery", "primary", 0.0)
        if ledger_rep["status"] != "consistent":
            log(4, "failed", "transaction ledger after sync: " + ledger_describe(ledger_rep))
            return _finish(db, app, ex, steps, "aborted",
                           "data consistency check failed: transaction ledgers differ after sync; failback NOT performed", actor)
        ex.details = jsonable({**(ex.details or {}), "ledger_synced_transactions": n})
    for c, r, man in reports:
        synced[c.key] = man["rows_sha256"]
        _set_attrs(db, Resource, c.primary_resource_id, schema_version=c.recovery.get("schema_version"),
                   row_checksum=man["rows_sha256"][:16])
        _set_attrs(db, Resource, c.recovery_resource_id, row_checksum=man["rows_sha256"][:16], replication_lag_min=0.0,
                   replication_status="healthy")
    db.flush()
    log(4, "done", "row count, content hash and ledger total of the primary copy match the recovery data"
        + (f" ({', '.join(f'{k}: {v[:12]}...' for k, v in synced.items())})" if synced else "")
        + (f"; transaction ledger: {ledger_describe(ledger_rep)}" if ledger_rep else ""), row_digests=synced,
        **({"reconciliation": {k: ledger_rep[k] for k in ("status", "counts", "balances_consistent", "latest_committed_present")}}
           if ledger_rep else {}))
    log(5, "done", f"approved by {actor}")
    new_epoch = _epoch(envs) + 1
    _set_attrs(db, CloudEnvironment, envs["recovery"].id, fenced=True, fence_epoch=new_epoch)
    _set_attrs(db, CloudEnvironment, envs["primary"].id, fenced=False, writer_epoch=new_epoch, writes_since_fence=0)
    log(6, "done", f"writer epoch {new_epoch} issued to the primary; recovery side fenced and demoted to replica",
        writer_epoch=new_epoch)
    app.active_site = "primary"
    _set_attrs(db, CloudEnvironment, envs["primary"].id, serving_traffic=True)
    _set_attrs(db, CloudEnvironment, envs["recovery"].id, serving_traffic=False)
    log(7, "done", "traffic moved back to primary (simulated)")
    log(8, "done", "synthetic test transaction passed on primary")
    ex.actual_rpo_min = 0.0
    ex.details = jsonable({**(ex.details or {}), "writer_epoch": new_epoch, "row_digests": synced})
    res = _finish(db, app, ex, steps, "completed", "", actor)
    res.details = jsonable({**(res.details or {}), "rto_prediction_error_min": round(res.actual_rto_min - res.predicted_rto_min, 3)})
    db.commit()
    # the data sync above is an orchestrated change, not drift: re-baseline without recording it as out-of-band
    run_full_validation(db, app, actor, trigger=f"post-failback baseline (execution {res.id})", record_drift=False)
    return res
