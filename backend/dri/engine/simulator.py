"""Failure Simulation Engine (DR digital twin).

Each scenario mutates an isolated deep copy of the application state; persisted state is
never modified. Backup corruption is executed for real on a sandbox copy of the backup file.
All outcomes are PREDICTIONS and labelled as simulated.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

from .graph import entry_points, failure_impact, side_failures
from .pipeline import evaluate_state
from .state import AppState
from .util import sha256_hex

SIM_LABEL = "SIMULATED: predicted outcome from the DR digital twin, not a measured cloud recovery."


def _first(state: AppState, types: tuple[str, ...]) -> str | None:
    c = sorted((c for c in state.components.values() if c.type in types), key=lambda c: c.key)
    return c[0].key if c else None


SCENARIOS = {
    "aws_region_outage": {
        "name": "AWS region / service outage", "expected": "Azure recovery possible if readiness checks pass.",
        "params": {}},
    "primary_service_failure": {
        "name": "Primary application service failure", "expected": "Identify unavailable service and affected dependents.",
        "params": {"component": {"type": "component", "default": "first compute"}}},
    "database_failure": {
        "name": "Database failure", "expected": "Identify blocked application dependencies.",
        "params": {"component": {"type": "component", "default": "first database"},
                   "side": {"type": "choice", "choices": ["primary", "recovery", "both"], "default": "primary"}}},
    "network_interruption": {
        "name": "Network interruption", "expected": "Detect connectivity failure.",
        "params": {"side": {"type": "choice", "choices": ["primary", "recovery"], "default": "recovery"}}},
    "high_latency": {
        "name": "High network latency", "expected": "Estimate impact on recovery time and replication lag.",
        "params": {"latency_ms": {"type": "number", "default": 300}}},
    "invalid_credentials": {
        "name": "Invalid or expired credentials", "expected": "Block affected recovery operation.",
        "params": {"target": {"type": "component_or_env", "default": "recovery_env"}}},
    "missing_dns": {
        "name": "Missing DNS configuration", "expected": "Identify network dependency failure.",
        "params": {"component": {"type": "component", "default": "first entry point"}}},
    "replication_delay": {
        "name": "Replication delay", "expected": "Estimate RPO violation.",
        "params": {"lag_min": {"type": "number", "default": 20}}},
    "capacity_shortage": {
        "name": "Recovery-cloud capacity shortage", "expected": "Reject infeasible strategies.",
        "params": {"available_vcpu": {"type": "number", "default": 4}}},
    "auth_outage": {
        "name": "Authentication dependency outage", "expected": "Identify critical service failure.",
        "params": {"component": {"type": "component", "default": "first identity"},
                   "side": {"type": "choice", "choices": ["primary", "recovery", "both"], "default": "both"}}},
    "backup_corruption": {
        "name": "Backup corruption / untrusted recovery point", "expected": "Reject untrusted recovery point.",
        "params": {"component": {"type": "component", "default": "first database"}}},
    "missing_configuration": {
        "name": "Missing recovery configuration", "expected": "Fail configuration and end-to-end checks.",
        "params": {"component": {"type": "component", "default": "first compute"},
                   "key": {"type": "string", "default": "first required key"}}},
    "silent_backup_corruption": {
        "name": "Silent backup corruption (checksum still matches)",
        "expected": "Checksum verification passes; the restore test detects incomplete or altered data and rejects the recovery point.",
        "params": {"component": {"type": "component", "default": "first database"},
                   "mode": {"type": "choice", "choices": ["truncated", "altered_row"], "default": "truncated"}}},
}
# the 12 scenarios defined in the PRD; the research H1/H2 tables are computed over exactly these
PRD_SCENARIOS = tuple(list(SCENARIOS)[:12])


class ScenarioError(ValueError):
    pass


def _comp(state: AppState, key: str | None, fallback_types: tuple[str, ...]):
    key = key or _first(state, fallback_types)
    c = state.comp_by_key(key) if key else None
    if c is None:
        raise ScenarioError(f"component '{key}' not found in application")
    return c


def resolve_params(state: AppState, scenario: str, params: dict | None) -> dict:
    if scenario not in SCENARIOS:
        raise ScenarioError(f"unknown scenario '{scenario}'")
    params = dict(params or {})
    spec = SCENARIOS[scenario]["params"]
    unknown = set(params) - set(spec)
    if unknown:
        raise ScenarioError(f"unknown parameter(s) for {scenario}: {', '.join(sorted(unknown))}")
    out = {}
    for name, sp in spec.items():
        v = params.get(name)
        if sp["type"] == "number":
            try:
                v = float(sp["default"] if v is None else v)
            except (TypeError, ValueError):
                raise ScenarioError(f"{name} must be a number") from None
            if v < 0:
                raise ScenarioError(f"{name} must be >= 0")
        elif sp["type"] == "choice":
            v = v or sp["default"]
            if v not in sp["choices"]:
                raise ScenarioError(f"{name} must be one of {sp['choices']}")
        out[name] = v
    return out


def apply_scenario(state: AppState, scenario: str, params: dict, sandbox: Path) -> list[str]:
    """Mutate `state` (an isolated copy). Returns human-readable mutation log."""
    log: list[str] = []
    rec, pri = state.recovery_env.attributes, state.primary_env.attributes

    def sides(side):
        return ["primary", "recovery"] if side == "both" else [side]

    if scenario == "aws_region_outage":
        pri["network_up"] = False
        for c in state.components.values():
            if c.is_hosted:
                c.primary["status"] = "down"
        log.append(f"Primary {state.primary_env.provider.upper()} {state.primary_env.region}: all hosted components down, network down.")
    elif scenario == "primary_service_failure":
        c = _comp(state, params.get("component"), ("compute",))
        c.primary["status"] = "down"
        params["component"] = c.key
        log.append(f"Primary {c.name} down.")
    elif scenario == "database_failure":
        c = _comp(state, params.get("component"), ("database",))
        params["component"] = c.key
        for sd in sides(params["side"]):
            c.side(sd)["status"] = "down"
            log.append(f"{sd.capitalize()} {c.name} down.")
    elif scenario == "network_interruption":
        state.env(params["side"]).attributes["network_up"] = False
        log.append(f"{params['side'].capitalize()} cloud network unreachable.")
    elif scenario == "high_latency":
        lat = params["latency_ms"]
        rec["latency_ms"] = lat
        extra = max(0.0, (lat - 50) / 100.0)
        for c in state.components.values():
            if c.type == "database":
                c.recovery["replication_lag_min"] = round(float(c.recovery.get("replication_lag_min", 0)) + extra, 2)
        log.append(f"Cross-cloud latency set to {lat:g} ms; replica lag +{extra:g} min.")
    elif scenario == "invalid_credentials":
        t = params.get("target") or "recovery_env"
        if t == "recovery_env":
            rec["credential_valid"] = False
            log.append("Recovery-cloud service principal credential invalidated.")
        else:
            c = _comp(state, t, ())
            c.recovery["credential_valid"] = False
            log.append(f"{c.name} recovery credential invalidated.")
        params["target"] = t
    elif scenario == "missing_dns":
        key = params.get("component")
        if not key:
            ent = entry_points(state)
            key = state.components[ent[0]].key if ent else None
        c = _comp(state, key, ())
        c.recovery["dns_configured"] = False
        params["component"] = c.key
        log.append(f"Failover DNS record for {c.name} removed.")
    elif scenario == "replication_delay":
        for c in state.components.values():
            if c.type == "database":
                c.recovery["replication_lag_min"] = params["lag_min"]
        log.append(f"Replica lag set to {params['lag_min']:g} min.")
    elif scenario == "capacity_shortage":
        rec["available_vcpu"] = params["available_vcpu"]
        log.append(f"Recovery-cloud available capacity reduced to {params['available_vcpu']:g} vCPU.")
    elif scenario == "auth_outage":
        c = _comp(state, params.get("component"), ("identity",))
        params["component"] = c.key
        for sd in sides(params["side"]):
            c.side(sd)["status"] = "down"
        log.append(f"{c.name} unavailable on {params['side']} side(s).")
    elif scenario == "backup_corruption":
        c = _comp(state, params.get("component"), ("database", "storage"))
        params["component"] = c.key
        bks = state.backups_for(c.id)
        if not bks:
            raise ScenarioError(f"{c.name} has no backups to corrupt")
        b = bks[0]
        sandbox.mkdir(parents=True, exist_ok=True)
        dst = sandbox / f"backup_{b.id}_corrupted.bin"
        if os.path.isfile(b.path):
            shutil.copyfile(b.path, dst)
            with open(dst, "r+b") as f:
                first = f.read(1)
                f.seek(0)
                f.write(bytes([(first[0] if first else 0) ^ 0xFF]))
        else:
            dst.write_bytes(b"")
        b.path = str(dst)
        log.append(f"Sandbox copy of backup #{b.id} for {c.name} corrupted (1 byte flipped); original file untouched.")
    elif scenario == "missing_configuration":
        c = _comp(state, params.get("component"), ("compute",))
        params["component"] = c.key
        key = params.get("key") or (c.required_config[0] if c.required_config else None)
        if not key:
            raise ScenarioError(f"{c.name} has no required configuration keys")
        cfg = dict(c.recovery.get("config", {}) or {})
        cfg.pop(key, None)
        c.recovery["config"] = cfg
        params["key"] = key
        log.append(f"Configuration key {key} removed from {c.name} recovery environment.")
    elif scenario == "silent_backup_corruption":
        c = _comp(state, params.get("component"), ("database", "storage"))
        params["component"] = c.key
        bks = state.backups_for(c.id)
        if not bks:
            raise ScenarioError(f"{c.name} has no backups to corrupt")
        b = bks[0]
        try:
            doc = json.loads(Path(b.path).read_bytes().decode("utf-8"))
            rows = doc["rows"]
        except (OSError, ValueError, KeyError, UnicodeDecodeError):
            raise ScenarioError(f"backup #{b.id} of {c.name} is not a readable dump") from None
        if params["mode"] == "truncated":
            keep = max(1, int(len(rows) * 0.9))
            doc["rows"] = rows[:keep]
            what = f"backup job stopped early: {len(rows) - keep} of {len(rows)} rows missing"
        else:
            if rows:
                rows[len(rows) // 2]["balance"] = round(float(rows[len(rows) // 2]["balance"]) + 1000.0, 2)
            what = "one account balance altered while the dump was written"
        content = json.dumps(doc, sort_keys=True).encode()
        sandbox.mkdir(parents=True, exist_ok=True)
        dst = sandbox / f"backup_{b.id}_silently_corrupted.json"
        dst.write_bytes(content)
        # the checksum is computed over the already-damaged dump, exactly like a faulty backup job would do
        b.path, b.sha256, b.size_bytes = str(dst), hashlib.sha256(content).hexdigest(), len(content)
        log.append(f"Sandbox copy of backup #{b.id} for {c.name}: {what}; its SHA-256 was recorded after the damage, "
                   "so checksum verification still passes. Original file untouched.")
    return log


def _summary(scenario: str, primary_impact: dict, ev: dict) -> str:
    rd, opt = ev["readiness"], ev["optimization"]
    head = f"Primary availability: {primary_impact['application_availability']}."
    if ev["final_decision"] == "RECOVERY_APPROVABLE":
        tail = f" Recovery to the recovery cloud is predicted feasible via {opt['selected_strategy']} (readiness {rd['score']:g})."
    elif ev["final_decision"] == "RECOVERY_BLOCKED":
        tail = f" Recovery is predicted BLOCKED: {rd['blockers'][0]['message']}"
    else:
        tail = " No recovery strategy satisfies RTO/RPO/budget/risk constraints."
    return head + tail


def run_simulation(base: AppState, scenario: str, params: dict | None, sandbox_root: Path) -> dict:
    """Run a scenario on an isolated copy. Deterministic for the same base state, scenario and params."""
    state = base.clone()
    resolved = resolve_params(state, scenario, params)
    sandbox = Path(sandbox_root) / f"sim_{uuid.uuid4().hex}"
    try:
        mutations = apply_scenario(state, scenario, resolved, sandbox)
        primary_impact = failure_impact(state, side_failures(state, "primary"))
        recovery_impact = failure_impact(state, side_failures(state, "recovery"))
        ev = evaluate_state(state)
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    rd, opt = ev["readiness"], ev["optimization"]
    outcome = {
        "label": SIM_LABEL,
        "simulated": True,
        "scenario": scenario,
        "scenario_name": SCENARIOS[scenario]["name"],
        "expected_behavior": SCENARIOS[scenario]["expected"],
        "parameters": resolved,
        "reference_time": base.now.isoformat() + "Z",
        "mutations": mutations,
        "primary_impact": primary_impact,
        "recovery_impact": recovery_impact,
        "recovery_feasible": ev["final_decision"] == "RECOVERY_APPROVABLE",
        "final_decision": ev["final_decision"],
        "readiness": {k: rd[k] for k in ("score", "status", "approved", "category_scores", "blockers", "scoped_blockers",
                                         "counts", "recommendations", "explanation")},
        "failed_checks": [r.to_dict() for r in ev["results"] if r.status != "pass"],
        "optimization": {
            "selected_strategy": opt["selected_strategy"], "decision": opt["decision"], "explanation": opt["explanation"],
            "strategies": [{k: s[k] for k in ("type", "name", "predicted_rto_min", "predicted_rpo_min", "rpo_unbounded",
                                              "risk", "feasible", "rejection_reasons")} | {"cost": s["cost"]["total"]}
                           for s in opt["strategies"]],
        },
    }
    outcome["summary"] = _summary(scenario, primary_impact, ev)
    outcome_hash = sha256_hex(outcome)
    return {"outcome": outcome, "outcome_hash": outcome_hash, "parameters": resolved}
