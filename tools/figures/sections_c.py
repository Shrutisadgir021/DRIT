from lib import *

CURVE = [(0, 42.7), (.05, 91.3), (.1, 139.9), (.15, 188.5), (.2, 237.1), (.25, 285.7), (.3, 334.3), (.35, 382.9), (.4, 431.5),
         (.45, 480.1), (.5, 528.7), (.6, 625.9), (.7, 723.1), (.8, 820.3), (.9, 917.5), (1.0, 1014.7)]


def optimizer():
    X0, X1, Y0, Y1 = 100, 740, 440, 150
    def px(f): return X0 + (X1 - X0) * f
    def py(c): return Y0 - (Y0 - Y1) * c / 1100
    b = f'<rect x="{X0}" y="{Y1}" width="{px(.175) - X0:.1f}" height="{Y0 - Y1}" fill="#F8D7DF" fill-opacity=".55"/>'
    b += f'<rect x="{px(.175):.1f}" y="{Y1}" width="{px(.4705) - px(.175):.1f}" height="{Y0 - Y1}" fill="#D9F0DC" fill-opacity=".75"/>'
    b += f'<rect x="{px(.4705):.1f}" y="{Y1}" width="{X1 - px(.4705):.1f}" height="{Y0 - Y1}" fill="#F7EBC8" fill-opacity=".6"/>'
    b += T((X0 + px(.175)) / 2, Y1 + 16, "RTO > 15", 11.5, "#B03A5B", "800", "middle") + T((px(.175) + px(.4705)) / 2, Y1 + 16, "feasible", 11.5, "#2F6B2F", "800", "middle")
    b += T((px(.4705) + X1) / 2, Y1 + 16, "over budget", 11.5, "#8A6A10", "800", "middle")
    for v in (0, 200, 400, 600, 800, 1000):
        b += f'<line x1="{X0}" y1="{py(v):.1f}" x2="{X1}" y2="{py(v):.1f}" stroke="#E9DFC6"/>' + T(X0 - 8, py(v) + 4, v, 10.5, "#8A7A55", None, "end")
    for f in (0, .25, .5, .75, 1):
        b += T(px(f), Y0 + 18, f"{int(f * 100)}%", 10.5, "#8A7A55", None, "middle")
    b += T((X0 + X1) / 2, Y0 + 38, "standby capacity (fraction of production)", 11.5, INK, None, "middle")
    b += T(52, (Y0 + Y1) / 2, "₹ / month", 11.5, INK, None, "middle").replace("<text ", f'<text transform="rotate(-90 52 {(Y0 + Y1) / 2})" ', 1)
    b += f'<line x1="{X0}" y1="{py(500):.1f}" x2="{X1}" y2="{py(500):.1f}" stroke="{GOLD}" stroke-width="1.6" stroke-dasharray="6 5"/>' + T(X1 - 4, py(500) - 6, "budget ₹500", 11, GOLDD, "700", "end")
    pts = " ".join(f"{px(f):.1f},{py(c):.1f}" for f, c in CURVE)
    b += f'<polyline class="draw" points="{pts}" fill="none" stroke="{NAVY}" stroke-width="3"/>'
    b += mover("M" + " L".join(f"{px(f):.1f} {py(c):.1f}" for f, c in CURVE), 6, 0, GOLD, 4.5)
    b += f'<circle cx="{px(.25):.1f}" cy="{py(285.7):.1f}" r="6" fill="#FFFFFF" stroke="{C["purple"]}" stroke-width="2.5"/>' + T(px(.25) + 12, py(285.7) + 16, "fixed warm standby 25% · ₹285.7 · RTO 12", 11.5, "#6B4FA0", "700")
    ox, oy = px(.175), py(212.79)
    b += f'<circle cx="{ox:.1f}" cy="{oy:.1f}" r="11" fill="none" stroke="{GOLD}" stroke-width="2" class="pulse"/><circle cx="{ox:.1f}" cy="{oy:.1f}" r="6.5" fill="{GOLD}" stroke="#fff" stroke-width="2"/>'
    b += f'<rect x="{ox - 72:.0f}" y="{oy + 18:.0f}" width="210" height="40" rx="8" fill="#0B1F3A"/>'
    b += T(ox - 60, oy + 35, "optimum 17.5% · ₹212.79", 12.5, "#F2D372", "800") + T(ox - 60, oy + 51, "RTO 15.0 (binding) · saves ₹72.91", 11, "#E8ECF4")
    b += card(790, 140, 450, 170, C["teal"], "✓", "Decision record", [
        "✓ Partial / warm standby: RTO 12 ≤ 15, RPO 0 ≤ 5, ₹285.7 ≤ 500",
        "✗ Full standby violates Budget (₹1,014.7)",
        "✗ Backup restoration violates RTO (35 min)",
        "saving range by interpolation assumption: ₹0 – ₹72.91",
        "marginal cost: ₹24.3 per minute of RTO"])
    b += card(790, 332, 450, 160, C["gold"], "?", "What if the requirements change?", [])
    rows = [("", "current", "proposed"), ("RTO / RPO / budget", "15 / 5 / ₹500", "8 / 2 / ₹800"), ("fixed strategy", "warm standby", "none feasible"),
            ("parametric optimum", "17.5% · ₹212.79", "58.33% · ₹609.69")]
    for i, (a, c1, c2) in enumerate(rows):
        y = 398 + i * 22; wgt = "700" if i == 0 else None
        b += T(808, y, a, 12, INK, wgt) + T(960, y, c1, 12, NAVY, wgt or "600") + T(1100, y, c2, 12, "#B03A5B" if i == 2 else NAVY, wgt or "700")
    b += T(808, 482, "fixed-strategy decision: RECOVERY_APPROVABLE → NO_FEASIBLE_STRATEGY", 11, GOLDD)
    save("sections/06-optimizer.svg", frame(1280, 560, "6 · Strategy optimization", "The cheapest plan that meets every constraint",
                                            "Banking API · RTO 15 min · RPO 5 min · budget ₹500/month · illustrative pricing inputs, not provider prices.", b))


def bar3d(x, y, w, h, color, d=6):
    return '<g class="grow">' + _bar3d(x, y, w, h, color, d) + "</g>"


def _bar3d(x, y, w, h, color, d=6):
    return (f'<polygon points="{x},{y} {x + d},{y - d} {x + w + d},{y - d} {x + w},{y}" fill="{light(color, .35)}"/>'
            f'<polygon points="{x + w},{y} {x + w + d},{y - d} {x + w + d},{y + h - d} {x + w},{y + h}" fill="{dark(color, .22)}"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')


def twin():
    X, L = 330, 480
    groups = [("RTO mean absolute error", "minutes · lower is better", 2.0, [("uncalibrated", 1.908, "#9AA5B8"), ("calibrated", 1.315, C["teal"])], None),
              ("RTO bias", "minutes · lower is better", 2.0, [("uncalibrated", 1.83, "#9AA5B8"), ("calibrated", 0.034, C["teal"])], None),
              ("Brier score of P(success)", "lower is better · baseline 0.2497", 0.25, [("uncalibrated", 0.1465, "#9AA5B8"), ("calibrated", 0.136, C["teal"])], 0.2497),
              ("Actual RTO inside the 80% interval", "higher is better · target 0.80", 1.0, [("uncalibrated", 0.3684, "#9AA5B8"), ("calibrated", 0.7895, C["teal"]), ("conformal", 0.9123, C["blue"])], 0.8)]
    b = f'<rect x="{X}" y="122" width="14" height="12" fill="#9AA5B8"/>' + T(X + 20, 133, "uncalibrated", 12, INK)
    b += f'<rect x="{X + 120}" y="122" width="14" height="12" fill="{C["teal"]}"/>' + T(X + 140, 133, "calibrated (cross-validated)", 12, INK)
    b += f'<rect x="{X + 330}" y="122" width="14" height="12" fill="{C["blue"]}"/>' + T(X + 350, 133, "conformal interval", 12, INK)
    y = 168
    for title, sub, mx, bars, mark in groups:
        b += T(40, y + 12, title, 14, NAVY, "800") + T(40, y + 30, sub, 11.5, INK)
        top = y
        for lab, v, col in bars:
            w = max(4, L * v / mx)
            b += f'<rect x="{X}" y="{y}" width="{L}" height="18" fill="#FFFFFF" stroke="#EADFC2"/>' + bar3d(X, y, w, 18, col)
            b += T(X + L + 14, y + 14, f"{v:g}", 13, dark(col, .3), "800") + T(X + L + 70, y + 14, lab, 11, INK)
            y += 26
        if mark:
            mxp = X + L * mark / mx
            b += f'<line x1="{mxp:.1f}" y1="{top - 6}" x2="{mxp:.1f}" y2="{y - 4}" stroke="#B03A5B" stroke-width="1.5" stroke-dasharray="4 3"/>'
        y += 26
    b += card(990, 150, 250, 170, C["purple"], "~", "Calibration curve", ["bin 0.6–0.8 (n = 57):", "predicted 0.671", "observed 0.737", "bin 0.0–0.2 (n = 30): 0.0 / 0.0"])
    b += card(990, 340, 250, 170, C["pink"], "!", "Known limit", ["unseen fault types:", "accuracy 0.2778", "Brier 0.6794", "false positives 13 of 18 runs"])
    save("sections/07-digital-twin.svg", frame(1280, 580, "7 · Digital twin (H4)", "Calibration from rehearsals, measured out of sample",
                                               "29 cases · grouped 4-fold cross-validation · 3 seed blocks · synthetic ground truth, not real cloud recovery.", b))


def research():
    items = [("H1", "Dependency-aware validation", "6 of 12", "scenarios infra-only monitoring", "would approve but cannot recover", "results.md · H1", "blue"),
             ("H2", "Constrained strategy selection", "−72%", "₹285.7 warm standby vs", "₹1,014.7 always full standby", "illustrative pricing", "purple"),
             ("H2b", "Parametric search, 28 policies", "18 / 22", "cheaper (≥1%) under linear model;", "8 / 22 under conservative", "feasible 25 vs 22", "teal"),
             ("H3", "Change-triggered validation", "86.6%", "fewer checks (50 vs 372) with", "the same blockers in 12 of 12", "targeted vs full", "orange"),
             ("H4", "Digital-twin calibration", "1.908→1.315", "RTO error in minutes;", "conformal coverage 0.9123", "cross-validated", "pink"),
             ("H5", "Restore test vs checksum", "4 vs 2", "of 6 faulty backups caught,", "with 0 false alarms", "6 faulty dumps", "green")]
    b = ""
    for i, (h, t, big, l1, l2, tag, c) in enumerate(items):
        r, cc = divmod(i, 3); x = 40 + cc * 410; y = 134 + r * 176
        b += card(x, y, 390, 156, C[c], h, t, [], tag)
        b += T(x + 18, y + 104, big, 30 if len(big) < 8 else 24, dark(C[c], .15), "800")
        b += T(x + 200 if len(big) < 8 else x + 196, y + 88, l1, 12, INK) + T(x + 200 if len(big) < 8 else x + 196, y + 106, l2, 12, INK)
    save("sections/09-research.svg", frame(1280, 520, "9 · Research results", "Six hypotheses, measured in simulation",
                                           "Isolated copy of the application · seeded and reproducible with run_experiments.py --check.", b))


def scenarios():
    rows = [("RECOVERY_APPROVABLE", 4, "green", "AWS region outage · database failure · backup corruption"),
            ("RECOVERY_BLOCKED", 5, "pink", "invalid credentials · missing DNS · auth outage"),
            ("NO_FEASIBLE_STRATEGY", 3, "gold", "high latency · replication delay · capacity shortage"),
            ("missed by infra-only", 6, "purple", "infrastructure health says recoverable, it is not")]
    b = ""
    X, L = 260, 560
    for i, (lab, n, c, ex) in enumerate(rows):
        y = 150 + i * 62
        b += T(40, y + 24, lab, 14, NAVY, "800", mono=True)
        b += f'<rect x="{X}" y="{y}" width="{L}" height="34" fill="#FFFFFF" stroke="#EADFC2"/>' + bar3d(X, y, L * n / 6, 34, C[c], 8)
        b += T(X + L + 22, y + 24, n, 16, dark(C[c], .2), "800") + T(X + L + 50, y + 23, ex, 12, INK)
    b += T(40, 420, "13th scenario, silent backup corruption: the checksum still matches; only the restore test catches it (H5).", 12, INK, None, None, italic=True)
    save("sections/10-scenarios.svg", frame(1280, 470, "10 · Failure scenarios", "12 PRD scenarios, by the decision DR-Intelligence reaches",
                                            "Infrastructure-only monitoring would have approved recovery in 6 of the 8 scenarios that are blocked or infeasible.", b))


if __name__ == "__main__":
    optimizer(); twin(); research(); scenarios()
