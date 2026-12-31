from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, utcnow


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str] = mapped_column(String(128), default="")
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16))  # viewer | operator | admin


class ApiToken(Base):
    __tablename__ = "api_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    user: Mapped[User] = relationship()


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    owner: Mapped[str] = mapped_column(String(128), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    active_site: Mapped[str] = mapped_column(String(16), default="primary")  # primary | recovery
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    environments: Mapped[list["CloudEnvironment"]] = relationship(back_populates="application", cascade="all, delete-orphan")
    components: Mapped[list["Component"]] = relationship(back_populates="application", cascade="all, delete-orphan")
    dependencies: Mapped[list["Dependency"]] = relationship(cascade="all, delete-orphan")
    strategies: Mapped[list["RecoveryStrategy"]] = relationship(cascade="all, delete-orphan")
    policy: Mapped["RecoveryPolicy"] = relationship(uselist=False, cascade="all, delete-orphan")


class CloudEnvironment(Base):
    __tablename__ = "cloud_environments"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))  # primary | recovery
    provider: Mapped[str] = mapped_column(String(16))  # aws | azure
    region: Mapped[str] = mapped_column(String(64))
    account_reference: Mapped[str] = mapped_column(String(128), default="simulated")
    simulation_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    application: Mapped[Application] = relationship(back_populates="environments")
    __table_args__ = (UniqueConstraint("application_id", "role"),)


class Component(Base):
    __tablename__ = "components"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    type: Mapped[str] = mapped_column(String(32))  # compute | database | storage | identity | external_api
    required_config: Mapped[list] = mapped_column(JSON, default=list)
    recovery_vcpu: Mapped[int] = mapped_column(Integer, default=0)
    data_size_gb: Mapped[float] = mapped_column(Float, default=0.0)
    application: Mapped[Application] = relationship(back_populates="components")
    resources: Mapped[list["Resource"]] = relationship(back_populates="component", cascade="all, delete-orphan")
    backups: Mapped[list["Backup"]] = relationship(cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("application_id", "key"),)


class Resource(Base):
    """A component's instance in one cloud environment (the simulated provider state)."""

    __tablename__ = "resources"
    id: Mapped[int] = mapped_column(primary_key=True)
    component_id: Mapped[int] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"))
    environment_id: Mapped[int] = mapped_column(ForeignKey("cloud_environments.id", ondelete="CASCADE"))
    configuration_reference: Mapped[str] = mapped_column(String(256), default="")
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    component: Mapped[Component] = relationship(back_populates="resources")
    environment: Mapped[CloudEnvironment] = relationship()


class Dependency(Base):
    __tablename__ = "dependencies"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    source_id: Mapped[int] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"))
    target_id: Mapped[int] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"))
    criticality: Mapped[str] = mapped_column(String(16), default="critical")  # critical | optional
    __table_args__ = (UniqueConstraint("source_id", "target_id"),)


class RecoveryPolicy(Base):
    __tablename__ = "recovery_policies"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), unique=True)
    max_rto_min: Mapped[float] = mapped_column(Float)
    max_rpo_min: Mapped[float] = mapped_column(Float)
    budget: Mapped[float] = mapped_column(Float)
    max_risk: Mapped[float] = mapped_column(Float, default=60.0)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    pricing: Mapped[dict] = mapped_column(JSON, default=dict)


class Backup(Base):
    __tablename__ = "backups"
    id: Mapped[int] = mapped_column(primary_key=True)
    component_id: Mapped[int] = mapped_column(ForeignKey("components.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)  # recovery point timestamp
    integrity_status: Mapped[str] = mapped_column(String(16), default="unverified")  # unverified | valid | invalid
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class RecoveryStrategy(Base):
    __tablename__ = "recovery_strategies"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(32))  # full_standby | warm_standby | backup_restore
    name: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict] = mapped_column(JSON, default=dict)


class ValidationRun(Base):
    __tablename__ = "validation_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # full | targeted
    trigger: Mapped[str] = mapped_column(String(256), default="manual")
    start_time: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    end_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(16), default="running")  # completed | error
    checks_executed: Mapped[int] = mapped_column(Integer, default=0)
    checks_total: Mapped[int] = mapped_column(Integer, default=0)
    optimization: Mapped[dict] = mapped_column(JSON, default=dict)
    state_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    final_decision: Mapped[str] = mapped_column(String(32), default="")
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    results: Mapped[list["ValidationResult"]] = relationship(cascade="all, delete-orphan", order_by="ValidationResult.id")


class ValidationResult(Base):
    __tablename__ = "validation_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("validation_runs.id", ondelete="CASCADE"))
    check_id: Mapped[str] = mapped_column(String(160))
    check_type: Mapped[str] = mapped_column(String(32))  # category
    name: Mapped[str] = mapped_column(String(128))
    component_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    component: Mapped[str | None] = mapped_column(String(128), nullable=True)
    result: Mapped[str] = mapped_column(String(8))  # pass | warn | fail
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    scope: Mapped[list | str] = mapped_column(JSON, default="all")
    message: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    executed: Mapped[bool] = mapped_column(Boolean, default=True)  # False = carried over from previous run
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)


class ReadinessAssessment(Base):
    __tablename__ = "readiness_assessments"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    run_id: Mapped[int] = mapped_column(ForeignKey("validation_runs.id", ondelete="CASCADE"))
    score: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32))
    approved: Mapped[bool] = mapped_column(Boolean)
    blockers: Mapped[list] = mapped_column(JSON, default=list)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    scenario_type: Mapped[str] = mapped_column(String(64))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    reference_time: Mapped[datetime] = mapped_column(DateTime)
    state_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    predicted_outcome: Mapped[dict] = mapped_column(JSON, default=dict)
    outcome_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class TwinRun(Base):
    """A digital-twin prediction plus sandbox rehearsal, and how far apart they were."""

    __tablename__ = "twin_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    scenarios: Mapped[list] = mapped_column(JSON, default=list)
    hidden: Mapped[list] = mapped_column(JSON, default=list)
    seed: Mapped[str] = mapped_column(String(64), default="")
    calibrated: Mapped[bool] = mapped_column(Boolean, default=False)
    prediction: Mapped[dict] = mapped_column(JSON, default=dict)
    rehearsal: Mapped[list] = mapped_column(JSON, default=list)
    comparison: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class LedgerTxn(Base):
    """One committed banking transaction as stored in one copy (primary or recovery) of the simulated database.
    The same txn_id appears once per copy; replication, replay and split-brain writes are recorded in `source`."""

    __tablename__ = "ledger_txns"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    side: Mapped[str] = mapped_column(String(16), index=True)  # primary | recovery
    txn_id: Mapped[str] = mapped_column(String(32), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    account: Mapped[str] = mapped_column(String(16))
    amount: Mapped[float] = mapped_column(Float)
    committed_at: Mapped[datetime] = mapped_column(DateTime)
    writer_epoch: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(16), default="app")  # app | replication | replay | split_brain | fault


class RecoveryExecution(Base):
    __tablename__ = "recovery_executions"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # failover | failback
    strategy_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16))  # completed | aborted | rejected
    reason: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str] = mapped_column(String(64), default="")
    predicted_rto_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_rto_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_rpo_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_rpo_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    timing_source: Mapped[str] = mapped_column(String(32), default="simulated_clock")
    steps: Mapped[list] = mapped_column(JSON, default=list)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class EvidenceRecord(Base):
    __tablename__ = "evidence_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_type: Mapped[str] = mapped_column(String(32))
    ref_type: Mapped[str] = mapped_column(String(32))
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result: Mapped[str] = mapped_column(String(32), default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    payload_hash: Mapped[str] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64))
    record_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ChangeEvent(Base):
    __tablename__ = "change_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    target_type: Mapped[str] = mapped_column(String(16))  # resource | environment
    target_id: Mapped[int] = mapped_column(Integer)
    component_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    side: Mapped[str] = mapped_column(String(16))  # primary | recovery
    change_type: Mapped[str] = mapped_column(String(64))
    old_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(16))  # managed | scan
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    validation_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(128), default="")
    outcome: Mapped[str] = mapped_column(String(32), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
