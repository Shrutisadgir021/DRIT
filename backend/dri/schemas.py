from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .engine.state import COMPONENT_TYPES, STRATEGY_TYPES

KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
SECRET_KEY_RE = re.compile(r"(SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|PRIVATE_KEY|CREDENTIAL)", re.I)
SECRET_REF_PREFIXES = ("ref://", "secret://", "vault://", "keyvault://", "secretsmanager://")
SERVER_ONLY_ATTRS = {"serving_traffic", "fenced", "fence_epoch", "writer_epoch"}


def check_no_inline_secrets(attrs: dict | None, where: str):
    """Sensitive values must be references to a secrets manager, never literal secrets."""
    cfg = (attrs or {}).get("config") or {}
    if not isinstance(cfg, dict):
        raise ValueError(f"{where}: config must be an object")
    for k, v in cfg.items():
        if SECRET_KEY_RE.search(k) and not (isinstance(v, str) and v.startswith(SECRET_REF_PREFIXES)):
            raise ValueError(f"{where}: config '{k}' looks sensitive; store a secret reference "
                             f"(e.g. secret://...) instead of the value")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Strict):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class EnvIn(Strict):
    provider: Literal["aws", "azure"]
    region: str = Field(min_length=1, max_length=64)
    account_reference: str = Field(default="simulated", max_length=128)
    attributes: dict[str, Any] = Field(default_factory=dict)


PRICING_NUMERIC = {"vcpu_hour", "storage_gb_month", "transfer_gb", "monthly_change_ratio", "backup_retention_copies",
                   "drills_per_period", "recovery_drill_hours", "period_hours", "backup_operation"}
PRICING_TEXT = {"label", "currency", "period"}


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class PolicyIn(Strict):
    max_rto_min: float = Field(gt=0, le=100000)
    max_rpo_min: float = Field(ge=0, le=100000)
    budget: float = Field(ge=0, le=1e12)
    max_risk: float = Field(default=60, ge=0, le=100)
    currency: str = Field(default="INR", min_length=1, max_length=8)
    pricing: dict[str, Any] = Field(default_factory=dict)

    @field_validator("pricing")
    @classmethod
    def _pricing(cls, v):
        for k, x in v.items():
            if k in PRICING_NUMERIC:
                if not _is_number(x) or x < 0 or x > 1e9:
                    raise ValueError(f"pricing.{k} must be a number >= 0")
            elif k in PRICING_TEXT:
                if not isinstance(x, str) or len(x) > 200:
                    raise ValueError(f"pricing.{k} must be text")
            else:
                raise ValueError(f"unknown pricing input '{k}'")
        return v


# editable strategy parameters: name -> (min, max). uses_replication is fixed by strategy type.
STRATEGY_PARAMS = {
    "standby_fraction": (0.0, 1.0), "provision_min": (0, 1440), "scale_min": (0, 1440), "promote_min": (0, 1440),
    "verify_min": (0, 1440), "cutover_min": (0, 1440), "restore_gb_per_min": (0.001, 1e6), "base_risk": (0, 100),
    "backup_interval_min": (1, 10080),
}


class StrategyUpdateIn(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("params")
    @classmethod
    def _params(cls, v):
        for k, x in v.items():
            if k not in STRATEGY_PARAMS:
                raise ValueError(f"'{k}' is not an editable strategy parameter")
            lo, hi = STRATEGY_PARAMS[k]
            if not _is_number(x) or not lo <= x <= hi:
                raise ValueError(f"{k} must be a number between {lo:g} and {hi:g}")
        return v


CONFIG_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


class ComponentUpdateIn(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    required_config: list[str] | None = None
    recovery_vcpu: int | None = Field(default=None, ge=0, le=10000)
    data_size_gb: float | None = Field(default=None, ge=0, le=1e6)
    add_config_to_recovery: bool = Field(default=True, description="Also add placeholder references for new keys to the recovery config")

    @field_validator("required_config")
    @classmethod
    def _keys(cls, v):
        if v is None:
            return v
        if len(v) != len(set(v)):
            raise ValueError("required_config keys must be unique")
        for k in v:
            if not CONFIG_KEY_RE.match(k):
                raise ValueError(f"invalid configuration key '{k}' (letters, digits and _ only)")
        return v


USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")


class UserCreateIn(Strict):
    username: str
    password: str = Field(min_length=8, max_length=256)
    role: Literal["viewer", "operator", "admin"] = "viewer"
    email: str = Field(default="", max_length=128)

    @field_validator("username")
    @classmethod
    def _u(cls, v):
        if not USERNAME_RE.match(v):
            raise ValueError("username must be 3-64 characters: letters, digits, '.', '_' or '-'")
        return v


class UserUpdateIn(Strict):
    role: Literal["viewer", "operator", "admin"] | None = None
    password: str | None = Field(default=None, min_length=8, max_length=256)
    email: str | None = Field(default=None, max_length=128)


class PasswordChangeIn(Strict):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class ComponentIn(Strict):
    key: str
    name: str = Field(min_length=1, max_length=128)
    type: str
    required_config: list[str] = Field(default_factory=list)
    recovery_vcpu: int = Field(default=0, ge=0, le=10000)
    data_size_gb: float = Field(default=0, ge=0, le=1e6)
    primary_attributes: dict[str, Any] = Field(default_factory=dict)
    recovery_attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("key")
    @classmethod
    def _key(cls, v):
        if not KEY_RE.match(v):
            raise ValueError("key must be lowercase letters, digits, '_' or '-', starting with a letter")
        return v

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v not in COMPONENT_TYPES:
            raise ValueError(f"type must be one of {COMPONENT_TYPES}")
        return v

    @model_validator(mode="after")
    def _secrets(self):
        check_no_inline_secrets(self.primary_attributes, f"{self.key}.primary_attributes")
        check_no_inline_secrets(self.recovery_attributes, f"{self.key}.recovery_attributes")
        return self


class DependencyIn(Strict):
    source: str
    target: str
    criticality: Literal["critical", "optional"] = "critical"


class StrategyIn(Strict):
    type: str
    name: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("type")
    @classmethod
    def _type(cls, v):
        if v not in STRATEGY_TYPES:
            raise ValueError(f"type must be one of {STRATEGY_TYPES}")
        return v


class ApplicationIn(Strict):
    name: str = Field(min_length=1, max_length=128)
    owner: str = Field(default="", max_length=128)
    description: str = Field(default="", max_length=2000)
    primary: EnvIn
    recovery: EnvIn
    policy: PolicyIn
    components: list[ComponentIn] = Field(min_length=1, max_length=200)
    dependencies: list[DependencyIn] = Field(default_factory=list)
    strategies: list[StrategyIn] | None = None
    create_initial_backups: bool = True
    initial_backup_age_min: float = Field(default=60, ge=0, le=525600)

    @model_validator(mode="after")
    def _refs(self):
        keys = [c.key for c in self.components]
        if len(keys) != len(set(keys)):
            raise ValueError("component keys must be unique")
        ks = set(keys)
        seen = set()
        for d in self.dependencies:
            if d.source not in ks or d.target not in ks:
                raise ValueError(f"dependency {d.source}->{d.target} references an unknown component")
            if d.source == d.target:
                raise ValueError("a component cannot depend on itself")
            if (d.source, d.target) in seen:
                raise ValueError(f"duplicate dependency {d.source}->{d.target}")
            seen.add((d.source, d.target))
        if self.strategies is not None:
            ts = [s.type for s in self.strategies]
            if len(ts) != len(set(ts)) or not ts:
                raise ValueError("strategies must be a non-empty list of unique strategy types")
        return self


class ComponentAddIn(ComponentIn):
    pass


class AttributesPatch(Strict):
    attributes: dict[str, Any] = Field(description="Attributes to set. A null value removes the attribute.")
    note: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _guard(self):
        bad = SERVER_ONLY_ATTRS & set(self.attributes)
        if bad:
            raise ValueError(f"attributes managed by the orchestrator cannot be patched: {', '.join(sorted(bad))}")
        check_no_inline_secrets(self.attributes, "attributes")
        return self


class SimulationIn(Strict):
    scenario: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class HiddenFaultIn(Strict):
    fault: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class TwinIn(Strict):
    scenarios: list[SimulationIn] = Field(default_factory=list, max_length=4)
    hidden: list[HiddenFaultIn] = Field(default_factory=list, max_length=4)
    calibrated: bool = Field(default=True, description="Use calibration learned from earlier rehearsals and failover drills")
    seed: int | None = Field(default=None, ge=0, le=2**31, description="Simulated-clock seed; random if omitted")
    samples: int = Field(default=2000, ge=100, le=20000)


class TwinMatrixIn(Strict):
    scenarios: list[str] | None = Field(default=None, max_length=13)


class ImpactIn(Strict):
    failed: list[str] = Field(min_length=1, max_length=200)
    side: Literal["primary", "recovery"] = "recovery"


class SensitivityIn(Strict):
    max_rto_min: float | None = Field(default=None, gt=0, le=100000)
    max_rpo_min: float | None = Field(default=None, ge=0, le=100000)
    budget: float | None = Field(default=None, ge=0, le=1e12)
    grid: bool = True


class ParametricIn(Strict):
    max_rto_min: float | None = Field(default=None, gt=0, le=100000)
    max_rpo_min: float | None = Field(default=None, ge=0, le=100000)
    budget: float | None = Field(default=None, ge=0, le=1e12)
    max_risk: float | None = Field(default=None, ge=0, le=100)
    step: float = Field(default=0.01, ge=0.005, le=0.25)


class RecoveryActionIn(Strict):
    confirm: bool = False
    reason: str = Field(default="", max_length=500)
    faults: dict[str, Any] = Field(default_factory=dict, description="Runtime faults to inject during a failover drill "
                                   "(see GET /api/runtime-faults); ignored by failback")


class ResolveIn(Strict):
    action: Literal["retry", "abandon"]
    confirm: bool = False
    clear_faults: bool = Field(default=True, description="On retry, assume the operator fixed the injected faults")
    reason: str = Field(default="", max_length=500)


class DisasterIn(Strict):
    scope: Literal["region", "component"] = "region"
    component: str | None = None


class BackupCreateIn(Strict):
    component: str


class ResearchIn(Strict):
    reference_time: datetime | None = Field(default=None, description="Fixed 'now' for reproducible runs (ISO 8601)")
    h4_seed_blocks: list[int] | None = Field(default=None, min_length=1, max_length=10)

    @field_validator("h4_seed_blocks")
    @classmethod
    def _seeds(cls, v):
        if v is not None and any(s < 0 or s > 2**31 for s in v):
            raise ValueError("seeds must be between 0 and 2^31")
        return v


class LedgerTrafficIn(Strict):
    count: int = Field(default=100, ge=1, le=100_000)


class LedgerWriteIn(Strict):
    side: Literal["primary", "recovery"]
    client_epoch: int | None = Field(default=None, ge=0, description="Writer epoch the client holds (None = trust the node)")
    count: int = Field(default=1, ge=1, le=10_000)


class LedgerFaultIn(Strict):
    side: Literal["primary", "recovery"]
    kind: Literal["drop", "duplicate", "alter"]
    count: int = Field(default=5, ge=1, le=10_000)


class PrimaryWritesIn(Strict):
    count: int = Field(default=1, ge=0, le=1_000_000, description="Writes the fenced primary accepted; 0 resets the counter")
