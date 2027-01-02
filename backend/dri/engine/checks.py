"""Recovery validation checks (the Evidence Validation Engine).

Every check evaluates the RECOVERY side unless stated otherwise and returns a CheckResult:
  status     pass | warn | fail
  mandatory  a failed mandatory check is a recovery BLOCKER
  scope      "all" or the list of strategy types the blocker applies to
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

import networkx as nx

from .depanalysis import compare_with_declared
from .graph import build_graph, critical_subgraph, entry_points
from .state import REPLICATION_STRATEGIES, STRATEGY_TYPES, AppState, BackupInfo, Comp
from .trust import describe, measured, restore_test, summarize

CATEGORIES = ("backup", "data", "infrastructure", "network", "security", "configuration", "application")
ENV_LEVEL_CATEGORIES = ("infrastructure", "network", "security")
LATENCY_WARN_MS = 200
CREDENTIAL_EXPIRY_WARN_DAYS = 7
ALL = "all"


@dataclass
class CheckResult:
    check_id: str
    category: str
    name: str
    status: str
    mandatory: bool
    message: str
    component_id: int | None = None
    component: str | None = None
    scope: list | str = ALL
    recommendation: str | None = None
    evidence: dict = field(default_factory=dict)
    executed: bool = True

    @property
    def is_blocker(self) -> bool:
        return self.status == "fail" and self.mandatory

    @property
    def is_global_blocker(self) -> bool:
        return self.is_blocker and self.scope == ALL

    def applies_to(self, strategy_type: str) -> bool:
        return self.scope == ALL or strategy_type in self.scope

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "CheckResult":
        return cls(**d)


# ---------------------------------------------------------------------------
# helpers


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = (dt - dt.utcoffset()).replace(tzinfo=None)
    return dt


def credential_state(attrs: dict, now: datetime) -> tuple[str, str]:
    """Return (status, detail) for a credential described by credential_valid / credential_expires_at."""
    if attrs.get("credential_valid", True) is False:
        return "fail", "credential is invalid or revoked"
    exp = _parse_dt(attrs.get("credential_expires_at"))
    if exp is not None:
        if exp <= now:
            return "fail", f"credential expired at {exp.isoformat()}Z"
        if exp - now <= timedelta(days=CREDENTIAL_EXPIRY_WARN_DAYS):
            return "warn", f"credential expires soon ({exp.isoformat()}Z)"
    return "pass", "credential valid"


def missing_config(comp: Comp, side: str = "recovery") -> list[str]:
    cfg = comp.side(side).get("config", {}) or {}
    return [k for k in comp.required_config if k not in cfg or cfg[k] in (None, "")]


class BackupVerifier:
    """Reads backup files and verifies SHA-256 checksums (cached per evaluation)."""

    def __init__(self, restore_engine=None):
        self._cache: dict[int, dict] = {}
        self._restores: dict[tuple, dict] = {}
        self.restore_engine = restore_engine  # None = in-memory SQLite (pure, fast); persisted runs pass PostgreSQL

    def verify(self, b: BackupInfo) -> dict:
        if b.id in self._cache:
            return self._cache[b.id]
        r = {"backup_id": b.id, "file": os.path.basename(b.path), "exists": False, "readable": False,
             "expected_sha256": b.sha256, "actual_sha256": None, "size_matches": False, "valid": False}
        if os.path.isfile(b.path):
            r["exists"] = True
            try:
                h = hashlib.sha256()
                size = 0
                with open(b.path, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 16), b""):
                        h.update(chunk)
                        size += len(chunk)
                r["readable"] = True
                r["actual_sha256"] = h.hexdigest()
                r["size_matches"] = size == b.size_bytes
                r["valid"] = r["actual_sha256"] == b.sha256 and r["size_matches"]
            except OSError as e:
                r["error"] = str(e)
        self._cache[b.id] = r
        return r

    def latest_valid(self, state: AppState, comp_id: int) -> BackupInfo | None:
        return next((b for b in state.backups_for(comp_id) if self.verify(b)["valid"]), None)

    def restore(self, b: BackupInfo, expected_schema: str | None, now: datetime) -> dict:
        """Real restore test of a backup into an isolated database (cached per evaluation)."""
        key = (b.id, b.path, expected_schema)
        if key not in self._restores:
            self._restores[key] = restore_test(b.path, expected_schema, now, self.restore_engine)
        return self._restores[key]


EXTERNAL_BACKUP_ATTR = "external_backup"


def external_backup(c: Comp) -> dict | None:
    """Backup of `c` taken and verified OUTSIDE DRIT, reported as the primary-side resource attribute `external_backup`
    (for example a real pg_dump that tools/live_collector.py checked with pg_restore --list and a real restore test).
    DRIT cannot read or restore such a file itself, so the reporter states the result. None (the default) means the
    component uses DRIT's own backups."""
    v = c.primary.get(EXTERNAL_BACKUP_ATTR)
    return v if isinstance(v, dict) else None


def external_backup_state(ext: dict) -> dict:
    try:
        created = _parse_dt(ext.get("created_at"))
    except (TypeError, ValueError):
        created = None
    try:
        size = int(ext.get("size_bytes") or 0)
    except (TypeError, ValueError):
        size = 0
    exists = bool(ext.get("file")) and created is not None
    problems = []
    if exists:
        if size <= 0:
            problems.append("backup file is empty")
        if ext.get("archive_valid") is not True:
            problems.append("file is not a readable backup archive" + (f" ({ext['archive_detail']})" if ext.get("archive_detail") else ""))
        if ext.get("checksum_matches") is False:
            problems.append("SHA-256 does not match the checksum recorded when the backup was written")
    restore = str(ext.get("restore_test") or "not_run")
    integrity = exists and not problems
    return {"exists": exists, "created_at": created, "size_bytes": size, "integrity_ok": integrity, "problems": problems,
            "restore_test": restore, "usable": integrity and restore == "pass"}


def external_recovery_point(ext: dict) -> datetime | None:
    """Recovery point of an external backup that passed integrity and its restore test, else None."""
    st = external_backup_state(ext)
    return st["created_at"] if st["usable"] else None


def has_usable_recovery_point(state: AppState, c: Comp, bv: "BackupVerifier") -> bool:
    ext = external_backup(c)
    if ext is not None:
        return external_recovery_point(ext) is not None
    return bv.latest_valid(state, c.id) is not None


def strategy_types(state: AppState) -> list[str]:
    return [s.type for s in state.strategies] or list(STRATEGY_TYPES)


def capacity_requirements(state: AppState) -> dict[str, float]:
    """vCPU that must be newly allocated in the recovery cloud at failover time, per strategy."""
    total = sum(c.recovery_vcpu for c in state.components.values() if c.is_hosted)
    out = {}
    for s in state.strategies:
        frac = float(s.params.get("standby_fraction", 0.0))
        out[s.type] = round(total * (1.0 - frac), 2)
    return out


# ---------------------------------------------------------------------------
# category checks


def _backup_checks(state: AppState, comps: list[Comp], bv: BackupVerifier):
    rpo = float(state.policy["max_rpo_min"])
    for c in comps:
        if not c.is_data:
            continue
        ext = external_backup(c)
        if ext is not None:
            yield from _external_backup_checks(state, c, ext, rpo)
            continue
        backups = state.backups_for(c.id)
        cid = f"backup.integrity:{c.key}"
        if not backups:
            yield CheckResult(cid, "backup", "Backup integrity", "fail", True,
                              f"No recovery point exists for {c.name}.", c.id, c.name, ["backup_restore"],
                              f"Create and verify a backup of {c.name}.", {"backups": 0})
            continue
        latest = backups[0]
        v = bv.verify(latest)
        ev = {**v, "recovery_point": latest.created_at.isoformat() + "Z"}
        if v["valid"]:
            yield CheckResult(cid, "backup", "Backup integrity", "pass", True,
                              f"Latest backup #{latest.id} is readable and its SHA-256 checksum matches.",
                              c.id, c.name, ["backup_restore"], None, ev)
        else:
            if not v["exists"]:
                why = "backup file is missing"
            elif not v["readable"]:
                why = "backup file is not readable"
            else:
                why = "SHA-256 checksum or size does not match the recorded value"
            prev = bv.latest_valid(state, c.id)
            rec = f"Re-run the backup of {c.name} and verify it."
            if prev:
                rec += f" Older valid recovery point #{prev.id} ({prev.created_at.isoformat()}Z) exists but is not used automatically."
            yield CheckResult(cid, "backup", "Backup integrity", "fail", True,
                              f"Latest backup #{latest.id} of {c.name} is untrusted: {why}.",
                              c.id, c.name, ["backup_restore"], rec, ev)
            continue
        rep = bv.restore(latest, c.primary.get("schema_version") if c.type == "database" else None, state.now)
        rid = f"backup.restore_test:{c.key}"
        rev = summarize(rep)
        if rep.get("engine") == "postgresql":
            rev["measured"] = measured(rep)  # real timings; only persisted runs use PostgreSQL, so replay hashes stay stable
        if not rep["valid"]:
            yield CheckResult(rid, "backup", "Backup restore test", "fail", True,
                              f"Backup #{latest.id} of {c.name} has a valid checksum but failed the restore test: {describe(rep)}.",
                              c.id, c.name, ["backup_restore"],
                              f"The checksum only proves the file was not changed after it was written. Take a new backup of "
                              f"{c.name} and investigate the backup job.", rev)
        elif rep["legacy"]:
            yield CheckResult(rid, "backup", "Backup restore test", "warn", True,
                              f"Backup #{latest.id} of {c.name} restored and passed test transactions, but it has no source "
                              f"manifest, so its content cannot be verified.", c.id, c.name, ["backup_restore"],
                              f"Take a new backup of {c.name}; new backups carry a verifiable manifest.", rev)
        else:
            yield CheckResult(rid, "backup", "Backup restore test", "pass", True,
                              f"Backup #{latest.id} of {c.name}: {describe(rep)}.", c.id, c.name, ["backup_restore"], None, rev)
        age = (state.now - latest.created_at).total_seconds() / 60.0
        fid = f"backup.freshness:{c.key}"
        ev = {"backup_id": latest.id, "age_min": round(age, 2), "max_rpo_min": rpo}
        if age <= rpo:
            yield CheckResult(fid, "backup", "Backup freshness", "pass", False,
                              f"Latest backup is {age:.1f} min old (RPO {rpo:g} min).", c.id, c.name,
                              ["backup_restore"], None, ev)
        else:
            yield CheckResult(fid, "backup", "Backup freshness", "warn", False,
                              f"Latest backup is {age:.1f} min old; restoring it would exceed the {rpo:g} min RPO.",
                              c.id, c.name, ["backup_restore"],
                              "Increase backup frequency or rely on a replication-based strategy.", ev)


def _external_backup_checks(state: AppState, c: Comp, ext: dict, rpo: float):
    """Same three checks (integrity, restore test, freshness) for a backup verified outside DRIT."""
    st = external_backup_state(ext)
    scope = ["backup_restore"]
    ev = {"source": "external", **{k: ext.get(k) for k in ("file", "created_at", "size_bytes", "sha256", "archive_valid",
                                                           "archive_detail", "checksum_matches", "restore_test",
                                                           "restore_detail", "reported_by")}}
    cid = f"backup.integrity:{c.key}"
    if not st["exists"]:
        yield CheckResult(cid, "backup", "Backup integrity", "fail", True,
                          f"No recovery point exists for {c.name} (the external backup report names no backup file).",
                          c.id, c.name, scope, f"Check the backup job of {c.name}.", ev)
        return
    name = ext.get("file")
    if not st["integrity_ok"]:
        yield CheckResult(cid, "backup", "Backup integrity", "fail", True,
                          f"Latest external backup {name} of {c.name} is untrusted: {'; '.join(st['problems'])}.",
                          c.id, c.name, scope, f"Re-run the backup of {c.name} and verify it.", ev)
        return
    yield CheckResult(cid, "backup", "Backup integrity", "pass", True,
                      f"Latest external backup {name} is a readable archive and its SHA-256 matches the recorded value.",
                      c.id, c.name, scope, None, ev)
    rid = f"backup.restore_test:{c.key}"
    detail = ext.get("restore_detail") or "no detail reported"
    if st["restore_test"] == "pass":
        yield CheckResult(rid, "backup", "Backup restore test", "pass", True,
                          f"External backup {name} of {c.name} passed a restore test: {detail}.", c.id, c.name, scope, None, ev)
    elif st["restore_test"] == "fail":
        yield CheckResult(rid, "backup", "Backup restore test", "fail", True,
                          f"External backup {name} of {c.name} is a valid archive but failed the restore test: {detail}.",
                          c.id, c.name, scope, f"The archive is readable but does not restore usable data. Check what the "
                          f"backup job of {c.name} dumps and take a new backup.", ev)
    else:
        yield CheckResult(rid, "backup", "Backup restore test", "warn", True,
                          f"External backup {name} of {c.name} has not been restore-tested.", c.id, c.name, scope,
                          f"Run a restore test of the latest backup of {c.name}.", ev)
    age = (state.now - st["created_at"]).total_seconds() / 60.0
    fid = f"backup.freshness:{c.key}"
    fev = {"source": "external", "file": name, "age_min": round(age, 2), "max_rpo_min": rpo}
    if age <= rpo:
        yield CheckResult(fid, "backup", "Backup freshness", "pass", False,
                          f"Latest backup is {age:.1f} min old (RPO {rpo:g} min).", c.id, c.name, scope, None, fev)
    else:
        yield CheckResult(fid, "backup", "Backup freshness", "warn", False,
                          f"Latest backup is {age:.1f} min old; restoring it would exceed the {rpo:g} min RPO.",
                          c.id, c.name, scope, "Increase backup frequency or rely on a replication-based strategy.", fev)


def _data_checks(state: AppState, comps: list[Comp]):
    rpo = float(state.policy["max_rpo_min"])
    for c in comps:
        if c.type != "database":
            continue
        p, r = c.primary, c.recovery
        sid = f"data.schema:{c.key}"
        ev = {"primary_schema": p.get("schema_version"), "recovery_schema": r.get("schema_version")}
        if p.get("schema_version") == r.get("schema_version"):
            yield CheckResult(sid, "data", "Replica schema consistency", "pass", True,
                              f"Replica schema version {r.get('schema_version')} matches primary.",
                              c.id, c.name, list(REPLICATION_STRATEGIES), None, ev)
        else:
            yield CheckResult(sid, "data", "Replica schema consistency", "fail", True,
                              f"Replica schema {r.get('schema_version')} differs from primary {p.get('schema_version')}.",
                              c.id, c.name, list(REPLICATION_STRATEGIES),
                              f"Apply schema migration {p.get('schema_version')} to the recovery replica of {c.name}.", ev)
        rid = f"data.replication:{c.key}"
        lag = float(r.get("replication_lag_min", 0.0))
        ev = {"replication_status": r.get("replication_status", "healthy"), "replication_lag_min": lag, "max_rpo_min": rpo}
        if r.get("replication_status", "healthy") != "healthy":
            yield CheckResult(rid, "data", "Replication health", "fail", True,
                              f"Replication to the recovery replica of {c.name} is {r.get('replication_status')}.",
                              c.id, c.name, list(REPLICATION_STRATEGIES),
                              "Repair replication and re-seed the replica.", ev)
        elif lag > rpo:
            yield CheckResult(rid, "data", "Replication health", "warn", False,
                              f"Replica is {lag:g} min behind; exceeds {rpo:g} min RPO.", c.id, c.name,
                              list(REPLICATION_STRATEGIES), "Investigate replication throughput and network latency.", ev)
        else:
            yield CheckResult(rid, "data", "Replication health", "pass", False,
                              f"Replica lag {lag:g} min is within the {rpo:g} min RPO.", c.id, c.name,
                              list(REPLICATION_STRATEGIES), None, ev)


def _infra_checks(state: AppState, comps: list[Comp], include_env: bool):
    if include_env:
        avail = float(state.recovery_env.attributes.get("available_vcpu", 0))
        need = capacity_requirements(state)
        short = [t for t, v in need.items() if v > avail]
        ev = {"available_vcpu": avail, "required_vcpu_by_strategy": need}
        if not short:
            yield CheckResult("infrastructure.capacity", "infrastructure", "Recovery capacity", "pass", True,
                              f"{avail:g} vCPU available covers every strategy's failover allocation.", evidence=ev)
        else:
            scope = ALL if set(short) >= set(strategy_types(state)) else short
            detail = ", ".join(f"{t} needs {need[t]:g}" for t in short)
            yield CheckResult("infrastructure.capacity", "infrastructure", "Recovery capacity", "fail", True,
                              f"Insufficient recovery capacity: {avail:g} vCPU available; {detail}.",
                              scope=scope, recommendation="Request a quota increase in the recovery region or pre-reserve capacity.",
                              evidence=ev)
    for c in comps:
        if not c.is_hosted:
            continue
        cid = f"infrastructure.startable:{c.key}"
        if c.recovery.get("can_start", True):
            yield CheckResult(cid, "infrastructure", "Recovery resource can start", "pass", True,
                              f"Recovery image/template for {c.name} is present and startable.", c.id, c.name)
        else:
            yield CheckResult(cid, "infrastructure", "Recovery resource can start", "fail", True,
                              f"Recovery resource for {c.name} cannot start (image or template missing).", c.id, c.name,
                              recommendation=f"Rebuild the recovery image/template for {c.name}.",
                              evidence={"can_start": False})


def _network_checks(state: AppState, comps: list[Comp], include_env: bool, g: nx.DiGraph):
    env = state.recovery_env.attributes
    if include_env:
        if env.get("network_up", True):
            yield CheckResult("network.environment", "network", "Recovery network", "pass", True,
                              "Recovery virtual network and routing are reachable.")
        else:
            yield CheckResult("network.environment", "network", "Recovery network", "fail", True,
                              "Recovery cloud network is unreachable.", recommendation="Restore VNet routing/VPN connectivity.",
                              evidence={"network_up": False})
        lat = float(env.get("latency_ms", 0))
        status = "warn" if lat > LATENCY_WARN_MS else "pass"
        yield CheckResult("network.latency", "network", "Cross-cloud latency", status, False,
                          f"Cross-cloud latency {lat:g} ms" + (f" exceeds {LATENCY_WARN_MS} ms; RTO and replication lag will grow."
                                                                if status == "warn" else " is acceptable."),
                          recommendation="Check the inter-cloud link." if status == "warn" else None,
                          evidence={"latency_ms": lat, "warn_threshold_ms": LATENCY_WARN_MS})
    ids = {c.id for c in comps}
    entries = set(entry_points(state, g))
    for c in comps:
        if c.id in entries:
            cid = f"network.dns:{c.key}"
            if c.recovery.get("dns_configured", True):
                yield CheckResult(cid, "network", "DNS failover record", "pass", True,
                                  f"Failover DNS record for {c.name} is configured.", c.id, c.name)
            else:
                yield CheckResult(cid, "network", "DNS failover record", "fail", True,
                                  f"No failover DNS record for entry point {c.name}; traffic cannot be redirected.", c.id, c.name,
                                  recommendation=f"Create the failover DNS record for {c.name}.", evidence={"dns_configured": False})
    for d in state.dependencies:
        if d.source not in ids and d.target not in ids:
            continue
        s, t = state.components[d.source], state.components[d.target]
        cid = f"network.dependency:{s.key}->{t.key}"
        reasons = []
        if t.recovery.get("status", "healthy") != "healthy":
            reasons.append(f"{t.name} is {t.recovery.get('status')}")
        if not t.recovery.get("reachable", True):
            reasons.append(f"{t.name} is not reachable from the recovery network (firewall/route)")
        if not env.get("network_up", True):
            reasons.append("recovery network is down")
        ev = {"source": s.key, "target": t.key, "criticality": d.criticality}
        if not reasons:
            yield CheckResult(cid, "network", "Dependency availability", "pass", d.criticality == "critical",
                              f"{s.name} -> {t.name} available in the recovery environment.", s.id, s.name, evidence=ev)
        elif d.criticality == "critical":
            yield CheckResult(cid, "network", "Dependency availability", "fail", True,
                              f"Critical dependency {s.name} -> {t.name} unavailable: {'; '.join(reasons)}.", s.id, s.name,
                              recommendation=f"Restore {t.name} in the recovery environment before failover.", evidence=ev)
        else:
            yield CheckResult(cid, "network", "Dependency availability", "warn", False,
                              f"Optional dependency {s.name} -> {t.name} unavailable: {'; '.join(reasons)}. Service will be degraded.",
                              s.id, s.name, recommendation=f"Retest {t.name} connectivity from the recovery cloud.", evidence=ev)


def _security_checks(state: AppState, comps: list[Comp], include_env: bool):
    env = state.recovery_env.attributes
    if include_env:
        st, detail = credential_state(env, state.now)
        msg = f"Recovery-cloud service principal: {detail}."
        yield CheckResult("security.service_principal", "security", "Recovery-cloud credentials", st, True, msg,
                          recommendation="Rotate/renew the recovery service principal and retest." if st != "pass" else None,
                          evidence={"credential_expires_at": env.get("credential_expires_at"), "credential_valid": env.get("credential_valid", True)})
        required = set(env.get("required_permissions", []))
        granted = set(env.get("granted_permissions", []))
        missing = sorted(required - granted)
        if missing:
            yield CheckResult("security.permissions", "security", "Recovery permissions", "fail", True,
                              f"Recovery role is missing permissions: {', '.join(missing)}.",
                              recommendation="Grant the missing least-privilege permissions to the recovery role.",
                              evidence={"missing": missing})
        else:
            yield CheckResult("security.permissions", "security", "Recovery permissions", "pass", True,
                              f"Recovery role holds all {len(required)} required permissions.", evidence={"required": sorted(required)})
    for c in comps:
        if "credential_valid" not in c.recovery and "credential_expires_at" not in c.recovery:
            continue
        st, detail = credential_state(c.recovery, state.now)
        yield CheckResult(f"security.secret:{c.key}", "security", "Component credential", st, True,
                          f"{c.name} recovery credential: {detail}.", c.id, c.name,
                          recommendation=f"Update the {c.name} secret reference in the recovery environment." if st != "pass" else None,
                          evidence={"credential_expires_at": c.recovery.get("credential_expires_at")})


def _config_checks(state: AppState, comps: list[Comp]):
    undeclared: dict[str, list[dict]] = {}
    for u in compare_with_declared(state)["undeclared"]:
        undeclared.setdefault(u["source"], []).append(u)
    for c in comps:
        if not c.required_config and "config_version" not in c.primary:
            continue
        miss = missing_config(c)
        cid = f"configuration.required:{c.key}"
        if miss:
            yield CheckResult(cid, "configuration", "Required configuration", "fail", False,
                              f"{c.name} recovery configuration is missing: {', '.join(miss)}.", c.id, c.name,
                              recommendation=f"Add {', '.join(miss)} to the {c.name} recovery configuration.", evidence={"missing": miss})
        else:
            yield CheckResult(cid, "configuration", "Required configuration", "pass", False,
                              f"All {len(c.required_config)} required settings present for {c.name}.", c.id, c.name)
        for u in undeclared.get(c.key, []):
            yield CheckResult(f"configuration.dependency:{c.key}->{u['target']}", "configuration", "Undeclared dependency", "warn",
                              False, f"{c.name} configuration ({', '.join(u['evidence'])}) points at {u['target']}, but no "
                              f"dependency {c.key} -> {u['target']} is declared, so it is not in the recovery order.",
                              c.id, c.name, recommendation=f"Declare {c.key} -> {u['target']} as a critical or optional dependency, "
                              "or remove the stale configuration.", evidence=u)
        pv, rv = c.primary.get("config_version"), c.recovery.get("config_version")
        if pv is not None:
            cid = f"configuration.drift:{c.key}"
            if pv == rv:
                yield CheckResult(cid, "configuration", "Configuration drift", "pass", False,
                                  f"{c.name} recovery config version {rv} matches primary.", c.id, c.name)
            else:
                yield CheckResult(cid, "configuration", "Configuration drift", "warn", False,
                                  f"{c.name} recovery config version {rv} differs from primary {pv}.", c.id, c.name,
                                  recommendation=f"Sync {c.name} deployment configuration to the recovery environment.",
                                  evidence={"primary": pv, "recovery": rv})


def path_test(state: AppState, side: str, g: nx.DiGraph | None = None) -> dict:
    """Synthetic end-to-end test transaction over every critical path from each entry point."""
    g = g or build_graph(state)
    cg = critical_subgraph(g)
    env = state.env(side).attributes
    failures, degraded, paths = [], [], []
    for e in entry_points(state, g):
        closure = {e} | (nx.descendants(cg, e) if e in cg else set())
        paths.append([state.components[n].key for n in sorted(closure, key=lambda n: state.components[n].key)])
        for n in sorted(closure, key=lambda n: state.components[n].key):
            c = state.components[n]
            a = c.side(side)
            if not env.get("network_up", True):
                failures.append(f"{c.name}: network down")
                continue
            if a.get("status", "healthy") != "healthy":
                failures.append(f"{c.name}: {a.get('status')}")
            elif not a.get("reachable", True):
                failures.append(f"{c.name}: unreachable")
            elif c.is_hosted and side == "recovery" and not a.get("can_start", True):
                failures.append(f"{c.name}: cannot start")
            elif credential_state(a, state.now)[0] == "fail":
                failures.append(f"{c.name}: credential rejected")
            elif side == "recovery" and missing_config(c, side):
                failures.append(f"{c.name}: missing config {', '.join(missing_config(c, side))}")
            for _, t, attrs in g.out_edges(n, data=True):
                if attrs["criticality"] == "optional":
                    tc = state.components[t]
                    ta = tc.side(side)
                    if ta.get("status", "healthy") != "healthy" or not ta.get("reachable", True):
                        degraded.append(f"{c.name} -> {tc.name}")
    if side == "recovery":
        st, _ = credential_state(env, state.now)
        if st == "fail":
            failures.append("recovery service principal rejected")
    failures = list(dict.fromkeys(failures))
    degraded = list(dict.fromkeys(degraded))
    return {"passed": not failures, "failures": failures, "degraded": degraded, "paths": paths}


def _application_checks(state: AppState, g: nx.DiGraph):
    r = path_test(state, "recovery", g)
    ev = {"paths": r["paths"], "failures": r["failures"], "degraded": r["degraded"], "mode": "simulated"}
    if r["failures"]:
        yield CheckResult("application.e2e", "application", "End-to-end test transaction", "fail", True,
                          f"Synthetic test transaction in the recovery environment failed: {'; '.join(r['failures'])}.",
                          recommendation="Resolve the failed components listed above, then re-run validation.", evidence=ev)
    elif r["degraded"]:
        yield CheckResult("application.e2e", "application", "End-to-end test transaction", "warn", True,
                          f"Test transaction succeeded but optional dependencies are degraded: {'; '.join(r['degraded'])}.",
                          recommendation="Retest optional dependencies.", evidence=ev)
    else:
        yield CheckResult("application.e2e", "application", "End-to-end test transaction", "pass", True,
                          "Synthetic test transaction succeeded across all critical paths (simulated).", evidence=ev)


# ---------------------------------------------------------------------------


def run_checks(state: AppState, categories: set[str] | None = None, component_ids: set[int] | None = None,
               include_env: bool = True, verifier: BackupVerifier | None = None) -> list[CheckResult]:
    """Run the selected checks. Default: everything (a full validation)."""
    cats = set(categories) if categories is not None else set(CATEGORIES)
    comps = sorted((c for c in state.components.values() if component_ids is None or c.id in component_ids), key=lambda c: c.key)
    bv = verifier or BackupVerifier()
    g = build_graph(state)
    out: list[CheckResult] = []
    if "backup" in cats:
        out += _backup_checks(state, comps, bv)
    if "data" in cats:
        out += _data_checks(state, comps)
    if "infrastructure" in cats:
        out += _infra_checks(state, comps, include_env)
    if "network" in cats:
        out += _network_checks(state, comps, include_env, g)
    if "security" in cats:
        out += _security_checks(state, comps, include_env)
    if "configuration" in cats:
        out += _config_checks(state, comps)
    if "application" in cats:
        out += _application_checks(state, g)
    return out


def count_full_checks(state: AppState) -> int:
    return len(run_checks(state))
