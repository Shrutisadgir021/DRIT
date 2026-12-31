"""Dependency analysis: discovery, validation, failure impact (blast radius) and recovery critical path.

Discovery is evidence-based but heuristic: a component's configuration keys and values are matched against the
other components' keys and types (for example DB_URL -> the database, AUTH_ISSUER -> the identity service).
Each discovered edge lists the configuration evidence it came from, so a reviewer can accept or reject it.
"""
from __future__ import annotations

import re

import networkx as nx

from .graph import build_graph, critical_subgraph, entry_points, failure_impact, recovery_stages

__all__ = ["analysis", "blast_radius", "compare_with_declared", "critical_path", "discover_dependencies", "impact_of",
           "single_points_of_failure", "validate_graph"]

# configuration tokens that point at a component of a given type
TYPE_ALIASES = {
    "database": {"db", "database", "sql", "postgres", "postgresql", "mysql", "mongo", "mongodb", "redis", "dsn", "jdbc"},
    "storage": {"s3", "bucket", "blob", "storage", "object", "files"},
    "identity": {"auth", "issuer", "jwt", "oauth", "oidc", "idp", "sso", "identity", "jwks"},
}
TOKEN_RE = re.compile(r"[a-z0-9]+")
NON_TARGET_TOKENS = {"url", "uri", "host", "port", "ref", "secret", "key", "engine", "name", "id", "endpoint", "addr"}


def _tokens(text: str) -> set[str]:
    return set(TOKEN_RE.findall(str(text).lower())) - NON_TARGET_TOKENS


def discover_dependencies(state) -> list[dict]:
    """Edges suggested by configuration evidence: [{source, target, evidence: [config keys/values]}]."""
    by_key = {c.key: c for c in state.components.values()}
    found: dict[tuple[str, str], list[str]] = {}
    for c in state.components.values():
        cfg = dict(c.primary.get("config") or {})
        items = [(k, cfg.get(k, "")) for k in c.required_config] + [(k, v) for k, v in cfg.items() if k not in c.required_config]
        for k, v in items:
            # values like ref://api/db_url name the OWNER of the setting first, so only the key and the value's
            # path after the owner are considered
            val = str(v or "")
            if val.startswith(("ref://", "secret://", "vault://", "keyvault://", "secretsmanager://")):
                val = val.split("://", 1)[1].split("/", 1)[-1] if "/" in val.split("://", 1)[1] else ""
            toks = _tokens(k) | _tokens(val)
            for t in by_key.values():
                if t.id == c.id:
                    continue
                key_toks = set(TOKEN_RE.findall(t.key.lower()))
                if (key_toks and key_toks <= toks) or (TYPE_ALIASES.get(t.type, set()) & toks):
                    found.setdefault((c.key, t.key), []).append(k)
    return [{"source": s, "target": t, "evidence": sorted(set(ev))} for (s, t), ev in sorted(found.items())]


def compare_with_declared(state, discovered: list[dict] | None = None) -> dict:
    discovered = discover_dependencies(state) if discovered is None else discovered
    declared = {(state.components[d.source].key, state.components[d.target].key): d.criticality for d in state.dependencies}
    disc = {(x["source"], x["target"]): x for x in discovered}
    confirmed = [{**disc[e], "criticality": declared[e]} for e in sorted(declared) if e in disc]
    undeclared = [disc[e] for e in sorted(disc) if e not in declared]
    not_evidenced = [{"source": s, "target": t, "criticality": declared[(s, t)]} for (s, t) in sorted(declared) if (s, t) not in disc]
    return {"discovered": discovered, "confirmed": confirmed, "undeclared": undeclared, "not_evidenced": not_evidenced,
            "method": "configuration evidence: keys and secret-reference paths matched to component keys and type aliases"}


def single_points_of_failure(state, g: nx.DiGraph | None = None) -> list[str]:
    """Components whose failure alone makes the whole application unavailable."""
    g = g or build_graph(state)
    out = []
    for n in sorted(g.nodes, key=lambda n: state.components[n].key):
        imp = failure_impact(state, [n], g)
        if imp["application_availability"] == "unavailable":
            out.append(state.components[n].key)
    return out


def blast_radius(state, g: nx.DiGraph | None = None) -> list[dict]:
    """Failure impact of each component failing alone, most damaging first."""
    g = g or build_graph(state)
    n_total = max(1, g.number_of_nodes())
    rows = []
    for n in g.nodes:
        imp = failure_impact(state, [n], g)
        c = state.components[n]
        rows.append({"component": c.key, "name": c.name, "type": c.type,
                     "unavailable": imp["unavailable"], "degraded": imp["degraded"],
                     "application_availability": imp["application_availability"],
                     "impact_pct": round(100 * len(imp["unavailable"]) / n_total, 1)})
    order = {"unavailable": 0, "degraded": 1, "available": 2}
    rows.sort(key=lambda r: (order[r["application_availability"]], -len(r["unavailable"]), -len(r["degraded"]), r["component"]))
    return rows


def impact_of(state, failed_keys: list[str], side: str = "recovery") -> dict:
    """What-if: impact of an arbitrary set of failed components."""
    ids = []
    for k in failed_keys:
        c = state.comp_by_key(k)
        if c is None:
            raise ValueError(f"unknown component '{k}'")
        ids.append(c.id)
    g = build_graph(state)
    imp = failure_impact(state, ids, g)
    healthy = sorted(state.components[n].key for n in g.nodes
                     if state.components[n].key not in set(imp["unavailable"]) | set(imp["degraded"]))
    lost_entries = [e for e in imp["entry_points"] if e in imp["unavailable"]]
    return {**imp, "side": side, "still_available": healthy, "entry_points_lost": lost_entries}


def component_recovery_minutes(state, comp, strategy_params: dict) -> float:
    """Per-component recovery time model used for the critical path (same parameters as the optimizer)."""
    p = strategy_params
    if comp.is_data:
        if p.get("uses_replication"):
            return float(p.get("promote_min", 1.0))
        rate = float(p.get("restore_gb_per_min", 1.0)) or 1.0
        return comp.data_size_gb / rate
    if not comp.is_hosted:
        return 0.0  # third-party API: nothing to start
    return float(p.get("verify_min", 1.0)) / 2  # start + health check of one service


def critical_path(state, strategy_params: dict, g: nx.DiGraph | None = None) -> dict:
    """Longest time-weighted dependency chain: recovery cannot finish before this chain is up, whatever the parallelism."""
    g = g or build_graph(state)
    cg = nx.DiGraph()
    cg.add_nodes_from(g.nodes)
    cg.add_edges_from(critical_subgraph(g).edges)
    w = {n: component_recovery_minutes(state, state.components[n], strategy_params) for n in g.nodes}
    best: dict[int, tuple[float, list[int]]] = {}
    # a node is ready once all its critical dependencies (successors in source->target edges) are ready
    for n in reversed(list(nx.topological_sort(cg))):
        deps = list(cg.successors(n))
        if deps:
            d = max(deps, key=lambda x: best[x][0])
            best[n] = (best[d][0] + w[n], best[d][1] + [n])
        else:
            best[n] = (w[n], [n])
    if not best:
        return {"minutes": 0.0, "path": []}
    end = max(entry_points(state, g) or list(best), key=lambda n: best[n][0])
    minutes, path = best[end]
    return {"minutes": round(minutes, 2), "path": [state.components[n].key for n in path],
            "component_minutes": {state.components[n].key: round(w[n], 2) for n in g.nodes}}


def validate_graph(state, g: nx.DiGraph | None = None) -> list[dict]:
    """Structural issues in the declared graph. Severity: warn (likely mistake) or info."""
    g = g or build_graph(state)
    issues = []
    entries = set(entry_points(state, g))
    comps = sorted(state.components.values(), key=lambda c: c.key)
    if len(comps) > 1:
        for c in comps:
            if g.degree(c.id) == 0:
                issues.append({"severity": "warn", "component": c.key,
                               "issue": f"{c.name} has no dependencies and nothing depends on it; it is never on a recovery path."})
    for c in comps:
        if c.id in entries and c.type in ("database", "storage", "identity") and len(comps) > 1 and g.degree(c.id) > 0:
            issues.append({"severity": "warn", "component": c.key,
                           "issue": f"{c.name} ({c.type}) is an entry point: nothing depends on it, which is unusual for a {c.type}."})
    for d in state.dependencies:
        t = state.components[d.target]
        if d.criticality == "critical" and t.type == "external_api":
            issues.append({"severity": "info", "component": state.components[d.source].key,
                           "issue": f"Critical dependency on third-party {t.name}: its recovery is outside your control."})
    for k in single_points_of_failure(state, g):
        issues.append({"severity": "info", "component": k,
                       "issue": f"{state.comp_by_key(k).name} is a single point of failure: if it fails alone, the application is unavailable."})
    return issues


def analysis(state, strategy_params: dict | None = None) -> dict:
    g = build_graph(state)
    stages = recovery_stages(state, g)
    out = {
        "discovery": compare_with_declared(state),
        "issues": validate_graph(state, g),
        "single_points_of_failure": single_points_of_failure(state, g),
        "blast_radius": blast_radius(state, g),
        "recovery_stages": [[state.components[i].key for i in s] for s in stages],
    }
    if strategy_params is not None:
        out["critical_path"] = critical_path(state, strategy_params, g)
    return out
