"""One animated flow figure per failure scenario, drawn from real simulation results.

Input: scenarios.json (the responses of POST /api/applications/1/simulations for each of the 13 scenarios)
and graph.json (GET /api/applications/1/graph). Both are captured from the running stack, so every
number in the figures comes from the application, not from this script.
"""
import json
import os

from lib import *

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DEC = {"RECOVERY_APPROVABLE": ("green", "RECOVERY_APPROVABLE"), "RECOVERY_BLOCKED": ("pink", "RECOVERY_BLOCKED"),
       "NO_FEASIBLE_STRATEGY": ("gold", "NO_FEASIBLE_STRATEGY")}
POS = {"frontend": (0, 58), "api": (104, 58), "database": (212, 6), "auth": (212, 58), "payment": (212, 110)}
SHORT = {"frontend": "Frontend", "api": "Backend API", "database": "Accounts DB", "auth": "Auth", "payment": "Payment"}


def load():
    with open(os.path.join(HERE, "scenarios.json"), encoding="utf-8-sig") as f:
        sims = json.load(f)
    with open(os.path.join(HERE, "graph.json"), encoding="utf-8-sig") as f:
        graph = json.load(f)
    return sims, graph


def mini_graph(ox, oy, title, down, graph):
    ids = {n["id"]: n["key"] for n in graph["nodes"]}
    s = f'<rect x="{ox - 12}" y="{oy - 30}" width="326" height="176" rx="10" fill="#FFFFFF" fill-opacity=".75" stroke="#B9C3D3" stroke-dasharray="5 4"/>'
    s += T(ox, oy - 12, title, 12, INK, "700", None, italic=True)
    for e in graph["edges"]:
        a, b = ids[e["source"]], ids[e["target"]]
        (x1, y1), (x2, y2) = POS[a], POS[b]
        x1 += ox + 80; y1 += oy + 13; x2 += ox; y2 += oy + 13
        dash = ' stroke-dasharray="4 3"' if e["criticality"] != "critical" else ""
        mx = (x1 + x2) / 2
        d = f"M{x1} {y1} C {mx} {y1}, {mx} {y2}, {x2} {y2}"
        s += f'<path d="{d}" fill="none" stroke="#2F3B52" stroke-width="1.4"{dash} marker-end="url(#arr)"/>'
        if a not in down and b not in down:
            s += mover(d, 1.6, (x1 % 7) / 5, GOLD, 3)
    for k, (x, y) in POS.items():
        bad = k in down
        col = C["pink"] if bad else (C["teal"] if k != "payment" else C["blue"])
        s += f'<rect x="{ox + x}" y="{oy + y}" width="80" height="26" rx="5" fill="{col}" stroke="{dark(col, .15)}"/>'
        s += T(ox + x + 40, oy + y + 17, SHORT[k], 11, "#FFFFFF", "700", "middle")
        if bad:
            s += f'<g class="pulse"><circle cx="{ox + x + 78}" cy="{oy + y + 2}" r="7" fill="#FFFFFF" stroke="{C["pink"]}" stroke-width="2"/>'
            s += T(ox + x + 78, oy + y + 6, "✕", 10, C["pink"], "800", "middle") + "</g>"
    return s


def figure(sim, graph, idx):
    p = sim["predicted_outcome"]
    dec = sim["final_decision"]
    col, lab = DEC.get(dec, ("gray", dec))
    cnt = p["readiness"]["counts"]
    score = p["readiness"]["score"]
    blockers = [b["check_id"] if isinstance(b, dict) else str(b) for b in p["readiness"].get("blockers", [])]
    failed = [f["check_id"] if isinstance(f, dict) else str(f) for f in p.get("failed_checks", [])]
    p_down = set(p["primary_impact"].get("unavailable", [])) | set(p["primary_impact"].get("degraded", []))
    r_down = set(p["recovery_impact"].get("unavailable", [])) | set(p["recovery_impact"].get("degraded", []))

    b = ""
    # 1 scenario
    b += f'<g {ap()}><rect x="40" y="134" width="250" height="188" rx="10" fill="#F3E8CC" fill-opacity=".8"/>'
    b += T(56, 158, "1 · SCENARIO INJECTED", 11.5, GOLDD, "800", ls="1.5")
    b += T(56, 182, p["scenario_name"], 14, NAVY, "800") if len(p["scenario_name"]) < 30 else (
        T(56, 182, wrap(p["scenario_name"], 30)[0], 14, NAVY, "800") + T(56, 200, " ".join(wrap(p["scenario_name"], 30)[1:]), 14, NAVY, "800"))
    mut = " ".join(p.get("mutations", []))
    for i, ln in enumerate(wrap(mut, 36)[:6]):
        b += T(56, 226 + i * 16, ln, 11.5, INK)
    b += T(56, 314, f"id: {sim['scenario']}", 10.5, GOLDD, None, mono=True) + "</g>"
    # 2 impact on both clouds
    b += f'<g {ap()}>' + mini_graph(332, 164, "2 · impact · primary (AWS)", p_down, graph) + "</g>"
    b += f'<g {ap()}>' + mini_graph(332, 380, "recovery (Azure)", r_down, graph) + "</g>"
    b += curve(292, 228, 318, 228)[0]
    # 3 checks
    b += f'<g {ap()}><rect x="690" y="134" width="196" height="188" rx="10" fill="#EEF3FB" stroke="#B9C3D3"/>'
    b += T(706, 158, "3 · VALIDATION", 11.5, "#2E5C9A", "800", ls="1.5")
    b += T(706, 196, f"{score:g}", 30, NAVY, "800") + T(770, 196, "readiness", 11.5, INK)
    tot = max(1, cnt["total"])
    x = 706
    for k, c in (("passed", C["green"]), ("warnings", C["gold"]), ("failed", C["pink"])):
        w = 164 * cnt[k] / tot
        if w > 0:
            b += f'<rect class="grow" x="{x:.1f}" y="210" width="{w:.1f}" height="12" fill="{c}"/>'
        x += w
    b += T(706, 242, f"{cnt['passed']} passed · {cnt['warnings']} warn · {cnt['failed']} failed", 11.5, INK)
    b += T(706, 258, f"of {cnt['total']} checks", 11.5, INK)
    shown = (failed or blockers)[:3]
    for i, f in enumerate(shown):
        b += T(706, 280 + i * 14, ("✗ " + f)[:30], 10.5, "#B03A5B", None, mono=True)
    b += "</g>"
    b += curve(658, 228, 686, 228)[0]
    # 4 decision
    gate = "blocker?" if dec != "NO_FEASIBLE_STRATEGY" else "plan fits?"
    b += f'<g {ap()}>' + diamond(950, 228, 40, C["purple"], [gate], 11.5) + "</g>"
    b += curve(888, 228, 908, 228)[0]
    b += box3d(1016, 196, 224, 64, C[col], lab.replace("_", " ") if len(lab) > 19 else lab, "final decision", ts=13.5)
    b += curve(992, 228, 1012, 228)[0]
    # 5 why
    b += f'<g {ap()}><rect x="690" y="344" width="550" height="190" rx="10" fill="#FFFFFF" stroke="{light(C[col], .4)}" stroke-width="1.5"/>'
    b += f'<rect x="690" y="343" width="550" height="5" rx="2.5" fill="{C[col]}"/>'
    b += T(708, 372, "4 · WHY", 11.5, dark(C[col], .3), "800", ls="1.5")
    for i, ln in enumerate(wrap(sim.get("summary", ""), 78)[:4]):
        b += T(708, 396 + i * 18, ln, 12.5, NAVY)
    if blockers:
        bl = ", ".join(blockers)
        bl = bl if len(bl) <= 72 else bl[:69] + "…"
        b += T(708, 476, "blockers: " + bl, 11.5, "#B03A5B", None, mono=True)
    else:
        b += T(708, 476, "no mandatory blocker", 11.5, "#2F6B2F", None, mono=True)
    b += T(708, 500, "expected: " + p.get("expected_behavior", "")[:86], 11.5, INK, None, None, italic=True)
    b += T(708, 520, "replayable: POST /api/simulations/{id}/replay gives the same outcome hash", 10.5, GOLDD, None, mono=True)
    b += "</g>"
    b += f'<path class="red" d="M1128 262 C 1128 300, 1100 310, 1100 340" style="stroke:{C[col]}"/>'
    b += T(40, 586, "SIMULATED: predicted outcome from the DR digital twin on an isolated copy of the application, not a measured cloud recovery.", 11.5, INK, None, None, italic=True)
    title = f"Scenario {idx}: {p['scenario_name']}"
    save(f"scenarios/{idx:02d}-{sim['scenario']}.svg",
         frame(1280, 620, f"Failure scenario {idx} of 13", p["scenario_name"], f"Decision: {dec} · readiness {score:g} · {cnt['failed']} failed check(s)", b,
               desc=f"{title}. {sim.get('summary', '')}"))


def dependency_graph(graph):
    """ERD-style view of the reference application's dependency graph."""
    ids = {n["id"]: n for n in graph["nodes"]}
    stage = {}
    for i, st in enumerate(graph["recovery_stages"]):
        for k in (st["value"] if isinstance(st, dict) and "value" in st else st):
            stage[k] = i + 1
    pos = {"frontend": (40, 210), "api": (400, 210), "database": (790, 120), "auth": (790, 300), "payment": (790, 470)}
    b = ""
    for e in graph["edges"]:
        a, z = ids[e["source"]]["key"], ids[e["target"]]["key"]
        (x1, y1), (x2, y2) = pos[a], pos[z]
        x1 += 300; y1 += 60; y2 += 60
        cls = "flowg" if e["criticality"] == "critical" else "flow"
        p, d = curve(x1, y1, x2 - 4, y2, cls=cls)
        b += p + T((x1 + x2) / 2, (y1 + y2) / 2 - 8, e["criticality"], 11, GOLDD if cls == "flowg" else INK, None, "middle", mono=True)
    for n in graph["nodes"]:
        x, y = pos[n["key"]]
        rows = [("✓" if n["critical"] else "○", "critical", "yes" if n["critical"] else "optional"),
                ("✓", "type", n["type"]), ("✓", "recovery stage", str(stage.get(n["key"], "-"))),
                ("✓" if n["entry_point"] else "○", "entry point", "yes" if n["entry_point"] else "no")]
        h = 46 + len(rows) * 24 + 12
        b += f'<g {ap()}><rect x="{x}" y="{y}" width="300" height="{h}" rx="8" fill="#FFFFFF" stroke="#D5DCE6" filter="url(#lift)"/>'
        b += f'<path d="M{x} {y + 8} Q{x} {y} {x + 8} {y} H{x + 292} Q{x + 300} {y} {x + 300} {y + 8} V{y + 46} H{x} Z" fill="#0B1F3A"/>'
        b += T(x + 14, y + 22, n["name"], 15, "#FFFFFF", "700") + T(x + 14, y + 38, n["key"], 11, GOLD, None, mono=True)
        if n["critical"]:
            b += T(x + 286, y + 22, "✓ critical", 11, GOLD, "700", "end")
        for i, (m, k, v) in enumerate(rows):
            yy = y + 70 + i * 24
            b += T(x + 16, yy, m, 13, "#2E8B57" if m == "✓" else "#94A3B8", "700") + T(x + 34, yy, k, 13, NAVY)
            b += T(x + 286, yy, v, 11.5, GOLDD, None, "end", mono=True)
        b += "</g>"
    order = " → ".join(", ".join(st["value"] if isinstance(st, dict) else st) for st in graph["recovery_stages"])
    b += T(40, 640, f"Recovery order (stages): {order}", 12.5, NAVY, "700")
    b += T(40, 662, "Gold arrows are critical dependencies; a failed critical dependency blocks recovery of everything that depends on it.", 12, INK, None, None, italic=True)
    save("dependency-graph.svg", frame(1280, 700, "Dependency graph", "Banking API · 5 components · 4 dependencies",
                                       "From GET /api/applications/1/graph: critical path, recovery stages and entry point.", b))


def main():
    sims, graph = load()
    for i, s in enumerate(sims, 1):
        figure(s, graph, i)
    dependency_graph(graph)


if __name__ == "__main__":
    main()
