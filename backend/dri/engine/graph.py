"""Dependency intelligence: graph construction, recovery order and failure impact.

Edge direction: source -> target means "source depends on target".
"""
from __future__ import annotations

import networkx as nx

from .state import AppState, Comp


def build_graph(state: AppState) -> nx.DiGraph:
    g = nx.DiGraph()
    for c in state.components.values():
        g.add_node(c.id, key=c.key, name=c.name, type=c.type)
    for d in state.dependencies:
        g.add_edge(d.source, d.target, criticality=d.criticality, id=d.id)
    return g


def creates_cycle(edges: list[tuple[int, int]], source: int, target: int) -> bool:
    if source == target:
        return True
    g = nx.DiGraph(edges)
    g.add_edge(source, target)
    return not nx.is_directed_acyclic_graph(g)


def critical_subgraph(g: nx.DiGraph) -> nx.DiGraph:
    return g.edge_subgraph([(u, v) for u, v, a in g.edges(data=True) if a["criticality"] == "critical"]).copy()


def entry_points(state: AppState, g: nx.DiGraph | None = None) -> list[int]:
    """Components nothing else depends on: where users/traffic enter the application."""
    g = g or build_graph(state)
    return sorted((n for n in g.nodes if g.in_degree(n) == 0), key=lambda n: state.components[n].key)


def recovery_order(state: AppState, g: nx.DiGraph | None = None) -> list[int]:
    """Dependencies first. Deterministic tie-break on component key."""
    g = g or build_graph(state)
    return list(nx.lexicographical_topological_sort(g.reverse(copy=True), key=lambda n: state.components[n].key))


def recovery_stages(state: AppState, g: nx.DiGraph | None = None) -> list[list[int]]:
    """Group components into stages that can be recovered in parallel."""
    g = g or build_graph(state)
    level: dict[int, int] = {}
    for n in recovery_order(state, g):
        deps = list(g.successors(n))
        level[n] = 0 if not deps else 1 + max(level[d] for d in deps)
    stages: dict[int, list[int]] = {}
    for n, lv in level.items():
        stages.setdefault(lv, []).append(n)
    return [sorted(stages[k], key=lambda n: state.components[n].key) for k in sorted(stages)]


def critical_components(state: AppState, g: nx.DiGraph | None = None) -> list[int]:
    """Components on a critical path from any entry point (including the entry points)."""
    g = g or build_graph(state)
    cg = critical_subgraph(g)
    out: set[int] = set()
    for e in entry_points(state, g):
        out.add(e)
        if e in cg:
            out |= nx.descendants(cg, e)
    return sorted(out, key=lambda n: state.components[n].key)


def component_available(state: AppState, comp: Comp, side: str) -> bool:
    attrs = comp.side(side)
    env = state.env(side).attributes
    return attrs.get("status", "healthy") == "healthy" and env.get("network_up", True) and attrs.get("reachable", True)


def failure_impact(state: AppState, failed: list[int], g: nx.DiGraph | None = None) -> dict:
    """Which components and entry points lose service if `failed` components are down."""
    g = g or build_graph(state)
    cg = critical_subgraph(g)
    failed_set = set(failed)
    unavailable: set[int] = set(failed_set)
    degraded: set[int] = set()
    for f in failed_set:
        crit_anc = nx.ancestors(cg, f) if f in cg else set()
        unavailable |= crit_anc
        degraded |= nx.ancestors(g, f) - crit_anc
    degraded -= unavailable
    entries = entry_points(state, g)
    if any(e in unavailable for e in entries):
        availability = "unavailable"
    elif any(e in degraded for e in entries) or degraded:
        availability = "degraded"
    elif failed_set:
        availability = "degraded"
    else:
        availability = "available"
    k = lambda ids: sorted((state.components[i].key for i in ids))  # noqa: E731
    return {
        "failed": k(failed_set),
        "unavailable": k(unavailable),
        "degraded": k(degraded),
        "entry_points": k(entries),
        "application_availability": availability,
    }


def side_failures(state: AppState, side: str) -> list[int]:
    return [c.id for c in state.components.values() if not component_available(state, c, side)]


def graph_view(state: AppState) -> dict:
    g = build_graph(state)
    crit = set(critical_components(state, g))
    entries = set(entry_points(state, g))
    nodes = []
    for c in state.components.values():
        nodes.append({
            "id": c.id, "key": c.key, "name": c.name, "type": c.type,
            "critical": c.id in crit, "entry_point": c.id in entries,
            "primary_available": component_available(state, c, "primary"),
            "recovery_available": component_available(state, c, "recovery"),
        })
    edges = [{"id": d.id, "source": d.source, "target": d.target, "criticality": d.criticality} for d in state.dependencies]
    key = lambda n: state.components[n].key  # noqa: E731
    return {
        "nodes": sorted(nodes, key=lambda n: n["key"]),
        "edges": edges,
        "recovery_order": [key(n) for n in recovery_order(state, g)],
        "recovery_stages": [[key(n) for n in s] for s in recovery_stages(state, g)],
        "critical_components": [key(n) for n in crit],
        "entry_points": [key(n) for n in entries],
        "primary_impact": failure_impact(state, side_failures(state, "primary"), g),
        "recovery_impact": failure_impact(state, side_failures(state, "recovery"), g),
    }
