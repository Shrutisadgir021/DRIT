"""Change-triggered recovery validation: change -> affected components -> relevant checks."""
from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from .checks import CATEGORIES, CheckResult
from .graph import build_graph
from .state import AppState

# attribute key -> check categories it can invalidate
CHANGE_MATRIX: dict[str, list[str]] = {
    "credential_valid": ["security"],
    "credential_expires_at": ["security"],
    "granted_permissions": ["security"],
    "required_permissions": ["security"],
    "dns_configured": ["network"],
    "network_up": ["network"],
    "reachable": ["network"],
    "latency_ms": ["network", "data"],
    "schema_version": ["data", "backup"],  # backups must restore into the current production schema
    "replication_lag_min": ["data"],
    "replication_status": ["data"],
    "status": ["infrastructure", "network"],
    "can_start": ["infrastructure"],
    "available_vcpu": ["infrastructure"],
    "config": ["configuration"],
    "config_version": ["configuration"],
    "backup": ["backup"],
}


@dataclass
class Change:
    target_type: str          # resource | environment | backup
    side: str                 # primary | recovery
    key: str
    old: object
    new: object
    component_id: int | None = None

    def to_dict(self):
        return {"target_type": self.target_type, "side": self.side, "key": self.key,
                "old": self.old, "new": self.new, "component_id": self.component_id}


def diff_attributes(old: dict, new: dict) -> list[tuple[str, object, object]]:
    keys = sorted(set(old) | set(new))
    return [(k, old.get(k), new.get(k)) for k in keys if old.get(k) != new.get(k)]


def plan_targeted(state: AppState, changes: list[Change]) -> dict:
    """Decide which checks must re-run. Unknown attributes trigger every category (safe default)."""
    g: nx.DiGraph = build_graph(state)
    categories: set[str] = set()
    components: set[int] = set()
    include_env = False
    reasons = []
    for ch in changes:
        cats = CHANGE_MATRIX.get(ch.key, list(CATEGORIES))
        categories |= set(cats)
        if ch.target_type == "environment":
            include_env = True
            components |= set(state.components)
            reasons.append(f"{ch.side} environment '{ch.key}' changed -> {', '.join(cats)} for all components")
        else:
            cid = ch.component_id
            affected = {cid} | nx.ancestors(g, cid)
            components |= affected
            names = sorted(state.components[i].key for i in affected)
            reasons.append(f"{ch.side} {state.components[cid].key}.{ch.key} changed -> {', '.join(cats)} for {', '.join(names)}")
            if "infrastructure" in cats:
                include_env = True  # capacity may be affected
    categories.add("application")  # end-to-end test always re-runs (cheap, derived)
    return {"categories": sorted(categories), "component_ids": sorted(components), "include_env": include_env, "reasons": reasons}


def _in_scope(r: CheckResult, plan: dict) -> bool:
    if r.category not in plan["categories"]:
        return False
    if r.category == "application":
        return True
    if r.component_id is None:
        return plan["include_env"]
    return r.component_id in set(plan["component_ids"])


def merge_results(previous: list[CheckResult], fresh: list[CheckResult], plan: dict) -> list[CheckResult]:
    """Replace in-scope previous results with fresh ones; carry over the rest (marked executed=False)."""
    kept = []
    for r in previous:
        if not _in_scope(r, plan):
            kept.append(CheckResult.from_dict({**r.to_dict(), "executed": False}))
    merged = kept + [CheckResult.from_dict({**r.to_dict(), "executed": True}) for r in fresh]
    order = {c: i for i, c in enumerate(CATEGORIES)}
    return sorted(merged, key=lambda r: (order[r.category], r.check_id))
