from lib import *
from sections_d import cards_grid, staircase, tallbox, legend


def twin_pipeline():
    b = panel(24, 124, 1232, 330, "#FBFCFE", "")
    b += T(40, 148, "(a) Predict and rehearse: the twin can be wrong on purpose, and the error is measured", 14.5, NAVY, "800")
    b += '<rect x="44" y="172" width="170" height="250" rx="10" fill="#F3E8CC" fill-opacity=".7"/>'
    for i, t in enumerate(["failures", "hidden faults", "runtime faults"]):
        b += box3d(62, 194 + i * 66, 126, 44, C["gray"], t, d=7, ts=13)
    b += T(129, 412, "scenario", 12, INK, None, "middle")
    b += '<rect x="236" y="168" width="1004" height="268" rx="12" fill="#EEF3FB" fill-opacity=".8"/>'
    b += T(740, 188, "same pipeline as production, on a copy of the monitored state", 11.5, INK, None, "middle", italic=True)
    b += box3d(262, 268, 140, 62, C["teal"], "digital twin", "state copy")
    b += box3d(440, 268, 150, 62, C["pink"], "pipeline", "readiness + optimizer")
    for k in (2, 1, 0):
        b += box3d(630 + k * 8, 268 - k * 8, 150, 62, C["purple"], "Monte Carlo" if k == 0 else "", "2,000 runs per plan" if k == 0 else None, op=1 if k == 0 else .85)
    b += box3d(872, 206, 200, 46, C["blue"], "predict", "P(success) · RTO range", ts=14)
    b += box3d(872, 276, 200, 46, C["blue"], "rehearse", "sandbox · simulated clock", ts=14)
    b += box3d(872, 346, 200, 46, C["gray"], "true state", "hidden faults change it", ts=14)
    b += box3d(1110, 268, 110, 62, C["green"], "compare", "TP FP TN FN", ts=14)
    b += curve(214, 300, 258, 300)[0] + curve(404, 300, 436, 300)[0] + curve(592, 300, 626, 300)[0]
    for yy in (229, 299):
        b += curve(782, 300, 868, yy, start_dot=(yy == 229))[0]
        b += curve(1074, yy, 1106, 300, start_dot=False)[0]
    b += '<path class="red" d="M214 370 C 500 430, 760 400, 868 370"/>' + T(540, 422, "hidden faults reach only the truth, never the prediction", 11, "#B03A5B", None, "middle", italic=True)
    b += mover("M214 300 H 626", 2.2, 0) + mover("M782 300 C 825 300, 825 229, 868 229", 1.6, .8)
    b += bigarrow(640, 462) + T(680, 482, "every rehearsal and drill becomes a calibration record", 12, INK)
    b += panel(24, 500, 1232, 200, "#F4FAF3", "")
    b += T(40, 524, "(b) Calibrate and evaluate, out of sample", 14.5, NAVY, "800")
    steps = [("records", "rehearsals + drills", "gray"), ("step ratio", "actual ÷ predicted", "teal"), ("calibration", "≥ 5 samples per step kind", "purple"),
             ("conformal", "≥ 10 residuals · α 0.2", "blue"), ("evaluate", "Brier · coverage · 4-fold CV", "green")]
    for i, (t, s, c) in enumerate(steps):
        x = 60 + i * 238
        b += box3d(x, 566, 190, 62, C[c], t, s)
        if i:
            b += curve(x - 44, 597, x - 4, 597)[0]
    b += T(60, 664, "H4 result: RTO mean absolute error 1.908 → 1.315 min · conformal 80% coverage 0.9123 · Brier 0.1465 → 0.136", 12.5, INK)
    b += T(60, 684, "Known limit: on fault types never seen in calibration, accuracy is 0.2778. Ground truth is synthetic.", 12, "#B03A5B", None, None, italic=True)
    b += legend([("scenario, records", "gray"), ("twin", "teal"), ("gate", "pink"), ("simulation", "purple"), ("prediction", "blue"), ("evaluation", "green")], 716)
    save("sections/17-twin-pipeline.svg", frame(1280, 760, "Digital twin", "Predictions are rehearsed, compared and calibrated",
                                                "The twin answers one question: will this plan meet the RTO and RPO? Then it is checked.", b))


def change_path():
    b = '<rect x="24" y="124" width="1232" height="250" rx="12" fill="#EEF3FB" stroke="#B9C3D3" stroke-dasharray="6 5"/>'
    b += T(38, 144, "every configuration change follows the same path", 12, INK, None, None, italic=True)
    b += box3d(50, 220, 150, 64, C["gray"], "Change", "managed or drift")
    b += box3d(250, 220, 170, 64, C["purple"], "Impact analysis", "graph: affected parts")
    b += box3d(470, 220, 170, 64, C["blue"], "Targeted checks", "2–6 of 31")
    b += diamond(760, 252, 58, C["pink"], ["new blocker", "or failed", "check?"], 11.5)
    b += box3d(900, 168, 170, 60, C["pink"], "RECOVERY_BLOCKED", "what to do, per check", ts=13.5)
    b += box3d(1100, 168, 130, 60, C["gold"], "operator", "fixes or reverts")
    b += box3d(900, 290, 200, 60, C["green"], "readiness updated", "decision unchanged or better")
    b += box3d(480, 318, 150, 46, C["gray"], "audit log", "change history", ts=13)
    b += curve(202, 252, 246, 252)[0] + curve(422, 252, 466, 252)[0] + curve(642, 252, 700, 252)[0]
    b += curve(812, 236, 896, 198)[0] + T(838, 206, "yes", 12, "#B03A5B", "800")
    b += curve(1072, 198, 1096, 198, start_dot=False)[0]
    b += curve(812, 270, 896, 320)[0] + T(836, 314, "no", 12, "#2F6B2F", "800")
    b += curve(555, 286, 555, 314)[0]
    b += mover("M202 252 H 700", 2.4, 0) + mover("M812 236 C 854 236, 854 198, 896 198", 1.6, .9)
    b += T(1180, 360, "Celery beat scans for drift every 60 s", 11.5, INK, None, "end", italic=True)
    b += legend([("change, record", "gray"), ("analysis", "purple"), ("checks", "blue"), ("gate", "pink"), ("result", "green"), ("person", "gold")], 390)
    save("sections/18-change-path.svg", frame(1280, 440, "Continuous validation", "Every change is re-checked, not just the annual DR test",
                                              "A change only re-runs the checks it can affect, so a blocker shows up within a minute, not at the next disaster.", b))


def validation_pipeline():
    st = [("1 · Collect", ["components, environments,", "backups, credentials and", "attributes of both clouds"], "engine/state.py", "teal"),
          ("2 · Graph", ["dependency graph, recovery", "stages, critical path and", "blast radius"], "engine/graph.py", "blue"),
          ("3 · Check", ["31 checks incl. a real", "restore test and dependencies", "discovered from config"], "engine/checks.py", "pink"),
          ("4 · Score", ["weighted readiness score;", "any blocker means", "RECOVERY_BLOCKED"], "engine/readiness.py", "purple"),
          ("5 · Decide", ["cheapest feasible strategy", "and a decision record", "that says why"], "engine/optimizer.py", "orange")]
    b = ""
    for i, (t, lines, code, c) in enumerate(st):
        x = 40 + i * 246
        b += tallbox(x, 140, 206, 170, C[c], t, lines, code)
        if i:
            b += curve(x - 34, 225, x - 4, 225)[0]
    b += mover("M60 330 H 1210", 7, 0, GOLD, 4.5)
    save("sections/19-validation-pipeline.svg", frame(1280, 380, "The validation pipeline", "From monitored state to a recovery decision",
                                                      "Pure functions with no database access: the same input always gives the same decision.", b))


def safety_layers():
    rows = [("Roles and confirmation", "only an admin can fail over, with a typed confirmation and a reason", "role: admin", "teal"),
            ("One recovery at a time", "process lock, PostgreSQL advisory lock and a running-execution check", "advisory lock", "blue"),
            ("Readiness gate", "31 checks run first; any blocker stops the recovery before a step runs", "RECOVERY_BLOCKED", "pink"),
            ("Fencing", "the old primary gets a new writer epoch; its writes are rejected", "HTTP 409 fenced", "purple"),
            ("Timeouts, retries, compensation", "3× predicted time, 3 attempts; undo only what is reversible", "MANUAL_INTERVENTION", "orange"),
            ("Reconciliation and evidence", "every transaction compared; every step hash-chained", "ledger + chain", "green")]
    save("sections/20-safety-layers.svg", frame(1280, 520, "Safety", "Defence in depth for every failover",
                                                "Each layer can stop a recovery; every outcome, completed or stopped, is written to the evidence chain.", staircase(rows)))


def failover_life():
    b = '<rect x="24" y="124" width="1232" height="436" rx="12" fill="#F4FAF3" stroke="#B9C3D3" stroke-dasharray="6 5"/>'
    b += T(38, 144, "every failover request, in order; any check can stop it", 12, INK, None, None, italic=True)
    b += box3d(46, 300, 130, 56, C["teal"], "request", "POST /failover")
    b += diamond(262, 328, 44, C["pink"], ["admin and", "confirmed?"], 11)
    b += diamond(402, 328, 44, C["pink"], ["recovery", "lock free?"], 11)
    b += diamond(542, 328, 44, C["pink"], ["readiness", "approvable?"], 11)
    b += box3d(620, 300, 130, 56, C["purple"], "fence primary", "writer epoch +1")
    b += box3d(790, 300, 150, 56, C["blue"], "run steps", "timeout · 3 retries")
    b += diamond(1020, 328, 44, C["gold"], ["all steps", "ok?"], 11)
    b += box3d(1090, 190, 150, 56, C["green"], "COMPLETED", "traffic on Azure")
    b += diamond(1020, 470, 42, C["gold"], ["after an", "irreversible", "step?"], 10)
    b += box3d(1090, 404, 150, 48, C["pink"], "ROLLED_BACK", "fence released", ts=14)
    b += box3d(1090, 478, 150, 48, C["gold"], "MANUAL", "a person decides", ts=14)
    b += box3d(250, 452, 250, 56, C["pink"], "refused", "403 · 409 · RECOVERY_BLOCKED")
    b += box3d(590, 462, 220, 56, C["gray"], "evidence chain", "prev → hash")
    b += curve(178, 328, 216, 328)[0]
    b += curve(306, 328, 356, 328)[0] + T(318, 320, "yes", 11.5, "#2F6B2F", "800")
    b += curve(446, 328, 496, 328)[0] + T(458, 320, "yes", 11.5, "#2F6B2F", "800")
    b += curve(586, 328, 616, 328)[0]
    b += curve(752, 328, 786, 328)[0] + curve(942, 328, 974, 328)[0]
    b += curve(1050, 296, 1086, 218)[0] + T(1062, 270, "yes", 11.5, "#2F6B2F", "800")
    b += f'<path class="flow" d="M1020 372 V 424"/>' + T(1030, 400, "no", 11.5, "#B03A5B", "800")
    b += curve(1060, 460, 1086, 428)[0] + T(1058, 446, "no", 11, "#B03A5B", "800")
    b += curve(1060, 482, 1086, 502)[0] + T(1056, 504, "yes", 11, "#8A6A10", "800")
    for x in (262, 402, 542):
        b += curve(x, 372, 300 + (x - 262) / 2.2, 448)[0] + T(x + 6, 392, "no", 11.5, "#B03A5B", "800")
    b += curve(502, 480, 586, 490, start_dot=False)[0]
    b += '<path class="gdash" d="M1088 520 C 960 560, 880 540, 814 500"/>' + T(950, 552, "every outcome is recorded", 11, "#6B4FA0", None, "middle", italic=True)
    b += mover("M178 328 H 616", 2.4, 0) + mover("M752 328 H 974", 1.4, .6)
    b += legend([("request", "teal"), ("policy check", "pink"), ("fencing", "purple"), ("steps", "blue"), ("decision point", "gold"), ("result", "green"), ("record", "gray")], 574)
    save("sections/21-failover-life.svg", frame(1280, 620, "Safety", "The life of one failover request",
                                                "Refused, completed, rolled back or stopped for a person: every outcome is written to the hash-chained evidence log.", b))


def rest_api():
    st = [("1 · Sign in", ["token for admin,", "operator or viewer"], "POST /api/auth/login", "teal"),
          ("2 · Validate", ["31 checks, score,", "decision and record"], "POST …/validate", "blue"),
          ("3 · Optimize", ["parametric search,", "what-if sensitivity"], "POST …/optimize/parametric", "pink"),
          ("4 · Rehearse", ["digital twin: predict,", "rehearse, compare"], "POST …/twin/rehearse", "purple"),
          ("5 · Recover", ["failover, then resolve", "retry or abandon"], "POST …/failover", "orange")]
    b = ""
    for i, (t, lines, code, c) in enumerate(st):
        x = 40 + i * 246
        b += tallbox(x, 140, 206, 150, C[c], t, lines, code)
        if i:
            b += curve(x - 34, 215, x - 4, 215)[0]
    b += T(40, 330, "OpenAPI docs at http://127.0.0.1:8000/docs · the dashboard uses exactly these endpoints", 12.5, INK, None, None, italic=True)
    save("sections/22-rest-api.svg", frame(1280, 380, "REST API", "The same engine from any HTTP client",
                                           "Every page of the dashboard is built on this API; scripts and CI can call it directly.", b))


def developers():
    items = [("Contributors", "Engine in backend/dri/engine, tests in backend/tests, guide in CONTRIBUTING.md.", "pytest -q"),
             ("Researchers", "H1–H7 on an isolated copy with seeds, CSVs and a reproducibility manifest.", "run_experiments.py --check"),
             ("Operators", "Docker Compose stack, Grafana dashboard, scheduled drift scans and validation.", "docker compose up -d")]
    save("sections/23-developers.svg", frame(1280, 300, "For developers", "Three tracks, one test suite",
                                             "196 tests run on PostgreSQL 16 and SQLite; scratch databases are cleaned up after every run.",
                                             cards_grid(items, 3, 40, 134, 386, 116, 21, 0, 52)))


def roadmap():
    pts = [("v3.0", "MVP: validation, strategy,\nfailover, evidence chain", "released"), ("v3.1", "restore test, twin,\nparametric search", "released"),
           ("v3.2 P1–5", "PG restore, fencing,\nreproducibility", "released"), ("v3.2.0", "reconciliation, state\nmachine, sensitivity", "current"),
           ("next", "external anchoring of\nthe evidence chain", "next"), ("planned", "real AWS / Azure\nadapters", "planned"),
           ("planned", "OS-level fault injection\nin isolated sandboxes", "planned")]
    col = {"released": C["teal"], "current": C["gold"], "next": C["blue"], "planned": "#9AA3B0"}
    b = '<line x1="70" y1="200" x2="1220" y2="200" stroke="#E6D3A0" stroke-width="5" stroke-linecap="round"/>'
    for i, (v, txt, k) in enumerate(pts):
        x = 90 + i * 180
        up = i % 2 == 0
        b += T(x, 160, v, 15, NAVY if k != "current" else GOLDD, "800", "middle")
        if k == "current":
            b += f'<circle cx="{x}" cy="200" r="20" fill="none" stroke="{GOLD}" stroke-width="2" class="pulse"/>'
        b += cube(x - 9, 191, 18, col[k], "", 1)
        ly = 236 if up else 270
        b += f'<line x1="{x}" y1="212" x2="{x}" y2="{ly - 14}" stroke="#CFC6AE"/>'
        for j, ln in enumerate(txt.split("\n")):
            b += T(x, ly + j * 17, ln, 12, GOLDD if k == "current" else INK, "700" if k == "current" else None, "middle")
    b += T(40, 330, "Next and planned items come from the documented limitations; they are proposals, not commitments.", 12, INK, None, None, italic=True)
    b += legend([("released", "teal"), ("current", "gold"), ("next", "blue")], 352) + f'<rect x="366" y="352" width="14" height="14" rx="2" fill="#9AA3B0"/>' + T(386, 364, "planned", 12, INK)
    save("sections/24-roadmap.svg", frame(1280, 410, "Roadmap", "Where DR-Intelligence has been, and where it is going",
                                          "Each release shipped with tests, documentation and a verification run.", b))


def layout():
    items = [("API and orchestrator", "backend/dri: api.py, orchestrator.py, ledger.py, services.py, models.py", "backend/dri"),
             ("Decision engine", "graph, checks, readiness, optimizer, paramopt, twin, reconcile, faults", "engine"),
             ("Tests", "196 tests: acceptance, recovery flow, restore engines, twin, reconciliation", "backend/tests"),
             ("Dashboard", "React + Vite pages and tabs; a built copy is served from frontend/dist", "frontend"),
             ("Research", "run_experiments.py, stack_check.py, ui_smoke.py; results in experiments/", "scripts"),
             ("Deployment", "Dockerfile, docker-compose.yml, Prometheus and Grafana provisioning", "deploy")]
    save("sections/25-layout.svg", frame(1280, 440, "Repository layout", "What lives where",
                                         "Decision logic, API, tests, dashboard, research and deployment, each in its own folder.",
                                         cards_grid(items, 3, 40, 134, 386, 112, 21, 26, 52)))


def author():
    items = [("Shruti Sadgir", "Design and implementation of DR-Intelligence.", "author", "✦"),
             ("GitHub", "github.com/Shrutisadgir021/DRIT · issues and pull requests welcome", "repository", "✦"),
             ("Apache License 2.0", "Open source. Contributions welcome: see CONTRIBUTING.md.", "LICENSE", "✦")]
    save("sections/26-author.svg", frame(1280, 300, "Author and licence", "Built by Shruti Sadgir, open for contributions",
                                         "Cite it with CITATION.cff; everything here is free to use under Apache 2.0.",
                                         cards_grid(items, 3, 40, 134, 386, 104, 21, 0, 52)))


if __name__ == "__main__":
    twin_pipeline(); change_path(); validation_pipeline(); safety_layers(); failover_life(); rest_api(); developers(); roadmap(); layout(); author()
