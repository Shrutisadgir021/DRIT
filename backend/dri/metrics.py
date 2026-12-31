from prometheus_client import CollectorRegistry, Counter, Gauge

REGISTRY = CollectorRegistry()
# per-process event counters (API process)
VALIDATIONS = Counter("dri_validations_total", "Validation runs (this process)", ["kind"], registry=REGISTRY)
CHECKS_EXECUTED = Counter("dri_checks_executed_total", "Validation checks executed (this process)", ["kind"], registry=REGISTRY)
SIMULATIONS = Counter("dri_simulations_total", "Failure simulations", ["scenario"], registry=REGISTRY)
EXECUTIONS = Counter("dri_recovery_executions_total", "Recovery executions (this process)", ["kind", "status"], registry=REGISTRY)
CHANGES = Counter("dri_change_events_total", "Detected configuration changes (this process)", ["source"], registry=REGISTRY)
READINESS = Gauge("dri_readiness_score", "Latest readiness score", ["application"], registry=REGISTRY)

# database-derived gauges, refreshed on every scrape (include work done by the Celery worker)
APPROVED = Gauge("dri_recovery_approved", "1 if the latest assessment approves recovery", ["application"], registry=REGISTRY)
DECISION = Gauge("dri_final_decision", "Latest final decision (1 for the current one)", ["application", "decision"], registry=REGISTRY)
ACTIVE_SITE = Gauge("dri_active_site_recovery", "1 if the application is serving from the recovery cloud", ["application"], registry=REGISTRY)
BLOCKERS = Gauge("dri_blockers", "Mandatory blockers in the latest assessment", ["application"], registry=REGISTRY)
RUNS_DB = Gauge("dri_validation_runs_stored", "Validation runs stored", ["kind"], registry=REGISTRY)
CHECKS_DB = Gauge("dri_checks_executed_stored", "Checks executed across stored validation runs", ["kind"], registry=REGISTRY)
CHANGES_DB = Gauge("dri_change_events_stored", "Change events stored", ["source"], registry=REGISTRY)
EXECUTIONS_DB = Gauge("dri_recovery_executions_stored", "Recovery executions stored", ["kind", "status"], registry=REGISTRY)
EVIDENCE_DB = Gauge("dri_evidence_records", "Evidence records stored", registry=REGISTRY)
LAST_VALIDATION_AGE = Gauge("dri_last_validation_age_seconds", "Seconds since the latest validation", ["application"],
                            registry=REGISTRY)

DECISIONS = ("RECOVERY_APPROVABLE", "RECOVERY_BLOCKED", "NO_FEASIBLE_STRATEGY")


def refresh_from_db(session):
    from sqlalchemy import func, select

    from .db import utcnow
    from .models import Application, ChangeEvent, EvidenceRecord, ReadinessAssessment, RecoveryExecution, ValidationRun

    now = utcnow()
    for app in session.scalars(select(Application)):
        ACTIVE_SITE.labels(app.name).set(1 if app.active_site == "recovery" else 0)
        ra = session.scalar(select(ReadinessAssessment).where(ReadinessAssessment.application_id == app.id)
                            .order_by(ReadinessAssessment.id.desc()).limit(1))
        run = session.scalar(select(ValidationRun).where(ValidationRun.application_id == app.id)
                             .order_by(ValidationRun.id.desc()).limit(1))
        if ra:
            READINESS.labels(app.name).set(ra.score)
            APPROVED.labels(app.name).set(1 if ra.approved else 0)
            BLOCKERS.labels(app.name).set(len(ra.blockers or []))
        if run:
            for d in DECISIONS:
                DECISION.labels(app.name, d).set(1 if run.final_decision == d else 0)
            LAST_VALIDATION_AGE.labels(app.name).set(((now - (run.end_time or run.start_time)).total_seconds()))
    for kind in ("full", "targeted"):
        RUNS_DB.labels(kind).set(session.scalar(select(func.count()).select_from(ValidationRun).where(ValidationRun.kind == kind)) or 0)
        CHECKS_DB.labels(kind).set(session.scalar(select(func.coalesce(func.sum(ValidationRun.checks_executed), 0))
                                                  .where(ValidationRun.kind == kind)) or 0)
    for source in ("managed", "scan"):
        CHANGES_DB.labels(source).set(session.scalar(select(func.count()).select_from(ChangeEvent).where(ChangeEvent.source == source)) or 0)
    for kind, status, n in session.execute(select(RecoveryExecution.kind, RecoveryExecution.status, func.count())
                                           .group_by(RecoveryExecution.kind, RecoveryExecution.status)):
        EXECUTIONS_DB.labels(kind, status).set(n)
    EVIDENCE_DB.set(session.scalar(select(func.count()).select_from(EvidenceRecord)) or 0)
