from lib import *


def grid_cards(items, cols, x0, y0, w, h, gx, gy, wrapn, tag_key=False):
    b = ""
    for i, it in enumerate(items):
        title, text = it[0], it[1]
        tag = it[2] if len(it) > 2 else None
        r, c = divmod(i, cols)
        color = C[CYCLE[i % len(CYCLE)]]
        b += card(x0 + c * (w + gx), y0 + r * (h + gy), w, h, color, i + 1, title, wrap(text, wrapn), tag)
    return b


def objective():
    items = [("Dependency-aware", "Recovery order and blast radius come from the dependency graph."),
             ("Self-validating", "31 checks on every change, every 15 minutes and before failover."),
             ("Trusted backups", "Restored into a scratch database and tested with 5 transactions."),
             ("Cost-optimal", "The cheapest plan that meets RTO, RPO, budget and risk."),
             ("Safe failover", "Epoch fencing on the write path: never two writers."),
             ("Correct data", "Every transaction reconciled before failback is allowed."),
             ("Explainable", "Why this plan, which limits held, what would change it."),
             ("Honest uncertainty", "Conformal intervals; simulated and measured labelled."),
             ("Reproducible", "Pinned packages, fixed seeds and a results hash."),
             ("Free and local", "Open source only; runs on one PC with Docker.")]
    b = grid_cards(items, 5, 40, 134, 222, 128, 20, 22, 28)
    save("sections/01-objective.svg", frame(1280, 444, "1 · Objective", "Ten objectives, one aim: recovery you can prove",
                                            "Each objective is enforced by a check, a test or the orchestrator, not left to good intentions.", b))


def principles():
    rows = [("Evidence before approval", "A backup counts only if it restores and passes its test transactions.", "restore_test 5/5", "teal"),
            ("The stricter constraint wins", "Every plan must meet RTO, RPO, budget, risk and capacity at once.", "violations: []", "blue"),
            ("Never two writers", "The old primary is fenced; stale writer epochs are rejected.", "HTTP 409 fenced", "pink"),
            ("Never blindly undo", "After promotion or cutover a failure stops for a person.", "MANUAL_INTERVENTION", "purple"),
            ("Measure, do not assume", "RPO comes from the ledger; intervals from conformal calibration.", "rpo_source: ledger", "orange"),
            ("Same input, same result", "Seeded experiments, hashed results, checked on a fresh database.", "--check identical", "green")]
    b = ""
    for i, (t, dsc, code, cn) in enumerate(rows):
        c = C[cn]; x = 40 + i * 14; y = 138 + i * 58; w = 1110 - i * 28; h = 46; d = 8
        b += f'<g {ap()}>'
        b += f'<polygon points="{x},{y} {x + d},{y - d} {x + w + d},{y - d} {x + w},{y}" fill="{light(c, .25)}"/>'
        b += f'<polygon points="{x + w},{y} {x + w + d},{y - d} {x + w + d},{y + h - d} {x + w},{y + h}" fill="{dark(c, .18)}"/>'
        b += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{light(c, .87)}" stroke="{light(c, .35)}"/>'
        b += f'<rect x="{x}" y="{y}" width="5" height="{h}" fill="{c}"/>'
        b += T(x + 20, y + 20, t, 14.5, NAVY, "800") + T(x + 20, y + 37, dsc, 12, INK)
        b += T(x + w - 18, y + 29, code, 12, dark(c, .25), None, "end", mono=True) + "</g>"
    b += mover("M1196 140 V462", 3.5, 0, GOLD, 4.5)
    b += f'<line x1="1196" y1="140" x2="1196" y2="462" stroke="{GOLD}" stroke-width="1.5" stroke-dasharray="4 4"/>'
    b += T(1196, 128, "every recovery", 11, GOLDD, None, "middle") + dot(1196, 300) + dot(1196, 462)
    save("sections/02-principles.svg", frame(1280, 520, "2 · Design principles", "Six principles behind every recovery decision",
                                             "From the outside in: what counts as evidence, what is allowed, who decides and how it is proved.", b))


def how_it_works():
    stages = [("Trigger", "change · schedule · disaster", "gray", ["a configuration change,", "the 15-minute schedule", "or a disaster event"]),
              ("Validate", "31 checks · score", "blue", ["dependency graph, drift,", "secrets, capacity and a", "real restore test"]),
              ("Decide", "cheapest feasible", "teal", ["3 fixed strategies plus a", "parametric search; a", "decision record says why"]),
              ("Execute", "state machine", "orange", ["fence, prepare, promote,", "start, test, cut over;", "retry or compensate"]),
              ("Verify", "ledger · RPO", "green", ["every transaction compared;", "measured data loss is", "the actual RPO"]),
              ("Prove", "evidence chain", "purple", ["hash-chained records,", "PDF/JSON reports and", "reproducible experiments"])]
    b = ""
    for i, (t, s, c, lines) in enumerate(stages):
        x = 40 + i * 205
        b += box3d(x, 206, 162, 64, C[c], t, s, ts=16)
        for j, ln in enumerate(lines):
            b += T(x + 81, 300 + j * 18, ln, 12, INK, None, "middle")
        if i:
            p, dd = curve(x - 34, 238, x - 4, 238)
            b += p + mover(dd, 1.4, i * .3)
    b += '<path class="red" d="M941 196 C 941 140, 326 140, 326 196" style="stroke:#8E6CC4;marker-end:url(#arrp)"/>'
    b += '<rect x="468" y="128" width="340" height="24" rx="12" fill="#FFFFFF" stroke="#8E6CC4"/>'
    b += T(638, 145, "Learn: rehearsals and drills calibrate the digital twin", 12, "#6B4FA0", "700", "middle")
    save("sections/03-how-it-works.svg", frame(1280, 400, "3 · How it works", "One loop from trigger to proof",
                                               "The same pipeline runs whether a person clicks, the scheduler fires or a region goes down.", b))


def whats_new():
    items = [("Reconciliation", "Transaction-level comparison of both ledgers: missing, duplicate, altered, balances, RPO.", "GET /reconcile"),
             ("State machine", "Checkpoints, timeouts, retries, compensation and manual intervention.", "POST /executions/{id}/resolve"),
             ("Sensitivity", "What if RTO 15 → 8, RPO 5 → 2, budget ₹500 → 800? Sweeps and breakpoints.", "POST /optimize/sensitivity"),
             ("Fault injection", "Latency, packet loss, partial DB, slow disk, auth, lag, start-up timeout.", "GET /runtime-faults"),
             ("Decision record", "What was considered, which limits held or failed, why, and what would change it.", "decision_record")]
    b = grid_cards(items, 5, 40, 134, 226, 160, 15, 0, 28)
    save("sections/12-whats-new.svg", frame(1280, 360, "What's new in v3.2", "Five additions that make recovery verifiable",
                                            "Every addition is covered by tests on PostgreSQL and SQLite and checked in a live run.", b))


def dashboard():
    items = [("Overview", "Readiness of every app; validate all now"), ("Applications", "List, filter, register from a template"),
             ("Readiness", "Score, blockers, all checks, PDF/JSON"), ("Dependencies", "Live graph, discovery, blast radius"),
             ("Strategies", "Constraints, parametric search, what-if"), ("Failure simulation", "13 scenarios with replay"),
             ("Digital twin", "Predict, rehearse, calibrate"), ("Changes & drift", "Managed and out-of-band changes"),
             ("Backups", "SHA-256 verify and restore test"), ("Failover / failback", "Fencing, ledger, manual panel"),
             ("Evidence & reports", "History and chain verification"), ("Research", "H1–H5 on an isolated copy"),
             ("Settings", "Objectives, pricing, components"), ("System & jobs", "Workers, schedule, audit log"),
             ("Users", "Roles and passwords (admin)")]
    b = grid_cards(items, 5, 40, 134, 222, 100, 20, 22, 28)
    save("sections/11-dashboard.svg", frame(1280, 540, "Dashboard", "Fifteen pages: everything runs from the UI",
                                            "Admin, operator and viewer roles; pages refresh every 10 seconds so scheduler findings appear on their own.", b))


if __name__ == "__main__":
    objective(); principles(); how_it_works(); whats_new(); dashboard()
