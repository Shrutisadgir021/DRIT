"""Application registration, default simulated provider attributes, and backup creation."""
from __future__ import annotations

import hashlib
import json
import random
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import utcnow
from .engine.graph import creates_cycle
from .engine.optimizer import DEFAULT_STRATEGIES
from .engine.trust import DUMP_FORMAT_V2, build_manifest
from .models import (Application, Backup, CloudEnvironment, Component, Dependency, RecoveryPolicy, RecoveryStrategy,
                     Resource)
from .schemas import ApplicationIn, ComponentIn

REQUIRED_RECOVERY_PERMISSIONS = ["compute.start", "network.configure", "storage.read", "database.promote", "dns.write"]


def default_env_attributes(role: str) -> dict:
    if role == "primary":
        return {"network_up": True, "latency_ms": 0, "serving_traffic": True}
    return {"network_up": True, "latency_ms": 40, "available_vcpu": 16, "credential_valid": True,
            "credential_expires_at": (utcnow() + timedelta(days=90)).isoformat() + "Z",
            "required_permissions": list(REQUIRED_RECOVERY_PERMISSIONS),
            "granted_permissions": list(REQUIRED_RECOVERY_PERMISSIONS), "serving_traffic": False}


def default_resource_attributes(c: ComponentIn | Component, side: str, entry: bool) -> dict:
    a = {"status": "healthy", "reachable": True}
    if c.type != "external_api":
        a["can_start"] = True
    if c.required_config:
        a["config"] = {k: f"ref://{c.key}/{k.lower()}" for k in c.required_config}
        a["config_version"] = "1"
    if c.type == "database":
        a.update({"schema_version": "v1", "row_checksum": hashlib.sha256(f"{c.key}:rows:v1".encode()).hexdigest()[:16],
                  "credential_valid": True})
        if side == "recovery":
            a.update({"replication_status": "healthy", "replication_lag_min": 1.0})
    if c.type in ("identity", "external_api"):
        a["credential_valid"] = True
    if entry and side == "recovery":
        a["dns_configured"] = True
    return a


def create_backup(db: Session, comp: Component, age_min: float = 0.0) -> Backup:
    """Write a deterministic simulated database/storage dump and record its SHA-256."""
    if comp.type not in ("database", "storage"):
        raise HTTPException(422, f"{comp.key} is a {comp.type} component; only database/storage components have backups")
    s = get_settings()
    s.ensure_dirs()
    created = utcnow() - timedelta(minutes=age_min)
    primary = next((r for r in comp.resources if r.environment.role == "primary"), None)
    pa = primary.attributes if primary else {}
    rng = random.Random(f"{comp.application_id}:{comp.key}:{created.isoformat()}")
    rows = [{"id": i, "account": f"ACC{rng.randint(100000, 999999)}", "balance": round(rng.uniform(0, 1e5), 2)} for i in range(500)]
    taken_at = created.isoformat() + "Z"
    # the manifest is what the source database reports at backup time; the trust engine checks restored data against it
    content = json.dumps({"format": DUMP_FORMAT_V2, "component": comp.key, "taken_at": taken_at,
                          "schema_version": pa.get("schema_version"), "row_checksum": pa.get("row_checksum"),
                          "manifest": build_manifest(rows, taken_at), "rows": rows},
                         sort_keys=True).encode()
    path = Path(s.backups_dir) / f"app{comp.application_id}_{comp.key}_{created.strftime('%Y%m%dT%H%M%S%f')}.json"
    path.write_bytes(content)
    b = Backup(component_id=comp.id, path=str(path), sha256=hashlib.sha256(content).hexdigest(), size_bytes=len(content),
               created_at=created, integrity_status="unverified")
    db.add(b)
    db.flush()
    return b


def _entry_keys(payload: ApplicationIn) -> set[str]:
    targets = {d.target for d in payload.dependencies}
    return {c.key for c in payload.components if c.key not in targets}


def register_application(db: Session, payload: ApplicationIn) -> Application:
    if db.scalar(select(Application).where(Application.name == payload.name)):
        raise HTTPException(409, f"application '{payload.name}' already exists")
    edges: list[tuple[str, str]] = []
    for d in payload.dependencies:
        if creates_cycle(edges, d.source, d.target):
            raise HTTPException(422, f"dependency {d.source}->{d.target} would create a cycle")
        edges.append((d.source, d.target))

    app = Application(name=payload.name, owner=payload.owner, description=payload.description)
    db.add(app)
    db.flush()
    envs = {}
    for role, e in (("primary", payload.primary), ("recovery", payload.recovery)):
        env = CloudEnvironment(application_id=app.id, role=role, provider=e.provider, region=e.region,
                               account_reference=e.account_reference, simulation_mode=True,
                               attributes={**default_env_attributes(role), **e.attributes})
        db.add(env)
        envs[role] = env
    db.flush()
    p = payload.policy
    db.add(RecoveryPolicy(application_id=app.id, max_rto_min=p.max_rto_min, max_rpo_min=p.max_rpo_min, budget=p.budget,
                          max_risk=p.max_risk, currency=p.currency, pricing=p.pricing))
    entries = _entry_keys(payload)
    comps: dict[str, Component] = {}
    for c in payload.components:
        comp = Component(application_id=app.id, key=c.key, name=c.name, type=c.type, required_config=c.required_config,
                         recovery_vcpu=c.recovery_vcpu, data_size_gb=c.data_size_gb)
        db.add(comp)
        db.flush()
        for side, extra in (("primary", c.primary_attributes), ("recovery", c.recovery_attributes)):
            attrs = {**default_resource_attributes(c, side, c.key in entries), **extra}
            db.add(Resource(component_id=comp.id, environment_id=envs[side].id,
                            configuration_reference=f"sim://{envs[side].provider}/{envs[side].region}/{c.key}", attributes=attrs))
        comps[c.key] = comp
    for d in payload.dependencies:
        db.add(Dependency(application_id=app.id, source_id=comps[d.source].id, target_id=comps[d.target].id, criticality=d.criticality))
    strategies = [s.model_dump() for s in payload.strategies] if payload.strategies else DEFAULT_STRATEGIES
    for s in strategies:
        defaults = next((d["params"] for d in DEFAULT_STRATEGIES if d["type"] == s["type"]), {})
        db.add(RecoveryStrategy(application_id=app.id, type=s["type"], name=s["name"], params={**defaults, **s.get("params", {})}))
    db.flush()
    db.refresh(app)
    if payload.create_initial_backups:
        for comp in comps.values():
            if comp.type in ("database", "storage"):
                db.refresh(comp)
                create_backup(db, comp, payload.initial_backup_age_min)
    db.commit()
    db.refresh(app)
    return app


def add_component(db: Session, app: Application, c: ComponentIn) -> Component:
    if any(x.key == c.key for x in app.components):
        raise HTTPException(409, f"component '{c.key}' already exists")
    comp = Component(application_id=app.id, key=c.key, name=c.name, type=c.type, required_config=c.required_config,
                     recovery_vcpu=c.recovery_vcpu, data_size_gb=c.data_size_gb)
    db.add(comp)
    db.flush()
    envs = {e.role: e for e in app.environments}
    for side, extra in (("primary", c.primary_attributes), ("recovery", c.recovery_attributes)):
        db.add(Resource(component_id=comp.id, environment_id=envs[side].id,
                        configuration_reference=f"sim://{envs[side].provider}/{envs[side].region}/{c.key}",
                        attributes={**default_resource_attributes(c, side, True), **extra}))
    db.flush()
    return comp


def update_component(db: Session, comp: Component, changes: dict, add_config_to_recovery: bool) -> dict:
    """Apply structural component edits. New required keys get a ref:// placeholder on the primary side
    (primary is the source of truth) and, if requested, on the recovery side; omitting the recovery side
    reproduces the classic 'config added in prod but not in DR' drift."""
    applied = {}
    for k in ("name", "recovery_vcpu", "data_size_gb"):
        if changes.get(k) is not None and getattr(comp, k) != changes[k]:
            applied[k] = {"old": getattr(comp, k), "new": changes[k]}
            setattr(comp, k, changes[k])
    new_keys = changes.get("required_config")
    if new_keys is not None and list(new_keys) != list(comp.required_config or []):
        added = [k for k in new_keys if k not in (comp.required_config or [])]
        applied["required_config"] = {"old": list(comp.required_config or []), "new": list(new_keys), "added": added}
        comp.required_config = list(new_keys)
        for r in comp.resources:
            if r.environment.role == "recovery" and not add_config_to_recovery:
                continue
            cfg = dict((r.attributes or {}).get("config") or {})
            for k in added:
                cfg.setdefault(k, f"ref://{comp.key}/{k.lower()}")
            attrs = dict(r.attributes or {})
            attrs["config"] = cfg
            attrs.setdefault("config_version", "1")
            r.attributes = attrs
    db.flush()
    return applied


def delete_component(db: Session, app: Application, comp: Component):
    if len(app.components) <= 1:
        raise HTTPException(409, "an application must keep at least one component")
    for d in list(app.dependencies):
        if comp.id in (d.source_id, d.target_id):
            db.delete(d)
    for b in comp.backups:
        try:
            Path(b.path).unlink(missing_ok=True)
        except OSError:
            pass
    db.delete(comp)
    db.flush()


def add_dependency(db: Session, app: Application, source: str, target: str, criticality: str) -> Dependency:
    by_key = {c.key: c for c in app.components}
    if source not in by_key or target not in by_key:
        raise HTTPException(422, "unknown source or target component")
    s, t = by_key[source], by_key[target]
    if any(d.source_id == s.id and d.target_id == t.id for d in app.dependencies):
        raise HTTPException(409, "dependency already exists")
    if creates_cycle([(d.source_id, d.target_id) for d in app.dependencies], s.id, t.id):
        raise HTTPException(422, f"dependency {source}->{target} would create a cycle")
    d = Dependency(application_id=app.id, source_id=s.id, target_id=t.id, criticality=criticality)
    db.add(d)
    db.flush()
    return d
