"""Provider-neutral in-memory model of one application's DR state.

The engines (graph, checks, readiness, optimizer, simulator) are pure functions over
AppState. That keeps them deterministic, testable, and lets the simulator run on an
isolated deep copy without touching persisted state.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from datetime import datetime

COMPONENT_TYPES = ("compute", "database", "storage", "identity", "external_api")
DATA_TYPES = ("database", "storage")
STRATEGY_TYPES = ("full_standby", "warm_standby", "backup_restore")
REPLICATION_STRATEGIES = ("full_standby", "warm_standby")


@dataclass
class Env:
    id: int
    role: str
    provider: str
    region: str
    attributes: dict = field(default_factory=dict)
    simulation_mode: bool = True


@dataclass
class Comp:
    id: int
    key: str
    name: str
    type: str
    required_config: list = field(default_factory=list)
    recovery_vcpu: int = 0
    data_size_gb: float = 0.0
    primary_resource_id: int | None = None
    recovery_resource_id: int | None = None
    primary: dict = field(default_factory=dict)
    recovery: dict = field(default_factory=dict)

    @property
    def is_data(self) -> bool:
        return self.type in DATA_TYPES

    @property
    def is_hosted(self) -> bool:
        """External SaaS APIs are not started by us in the recovery cloud."""
        return self.type != "external_api"

    def side(self, side: str) -> dict:
        return self.primary if side == "primary" else self.recovery


@dataclass
class Dep:
    id: int
    source: int
    target: int
    criticality: str = "critical"


@dataclass
class BackupInfo:
    id: int
    component_id: int
    path: str
    sha256: str
    size_bytes: int
    created_at: datetime


@dataclass
class Strategy:
    id: int
    type: str
    name: str
    params: dict = field(default_factory=dict)


@dataclass
class AppState:
    app_id: int
    name: str
    active_site: str
    now: datetime
    policy: dict
    pricing: dict
    primary_env: Env
    recovery_env: Env
    components: dict[int, Comp]
    dependencies: list[Dep]
    backups: list[BackupInfo]
    strategies: list[Strategy]

    def env(self, side: str) -> Env:
        return self.primary_env if side == "primary" else self.recovery_env

    def comp_by_key(self, key: str) -> Comp | None:
        return next((c for c in self.components.values() if c.key == key), None)

    def backups_for(self, comp_id: int) -> list[BackupInfo]:
        return sorted((b for b in self.backups if b.component_id == comp_id), key=lambda b: (b.created_at, b.id), reverse=True)

    def clone(self) -> "AppState":
        return copy.deepcopy(self)

    # --- serialization (for simulation snapshots and replay) ---
    def to_dict(self) -> dict:
        d = asdict(self)
        d["now"] = self.now.isoformat()
        d["components"] = [asdict(c) for c in self.components.values()]
        d["backups"] = [{**asdict(b), "created_at": b.created_at.isoformat()} for b in self.backups]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AppState":
        return cls(
            app_id=d["app_id"],
            name=d["name"],
            active_site=d["active_site"],
            now=datetime.fromisoformat(d["now"]),
            policy=dict(d["policy"]),
            pricing=dict(d["pricing"]),
            primary_env=Env(**d["primary_env"]),
            recovery_env=Env(**d["recovery_env"]),
            components={c["id"]: Comp(**c) for c in d["components"]},
            dependencies=[Dep(**x) for x in d["dependencies"]],
            backups=[BackupInfo(**{**b, "created_at": datetime.fromisoformat(b["created_at"])}) for b in d["backups"]],
            strategies=[Strategy(**s) for s in d["strategies"]],
        )
