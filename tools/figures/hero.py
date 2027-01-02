from lib import *


def hero():
    W, H = 1280, 470
    b = T(40, 52, "SHRUTI SADGIR · MULTI-CLOUD DISASTER RECOVERY", 12.5, GOLDD, "800", ls="3")
    b += TS(36, 124, [("DR-", NAVY, "800"), ("Intelligence", GOLD, "800")], 60)
    b += T(40, 160, "Recovery you can prove,", 22, NAVY, "600")
    b += T(40, 188, "before the disaster happens", 22, GOLDD, "800")
    # code box
    b += '<rect x="40" y="208" width="520" height="122" rx="10" fill="#0F1B33"/>'
    b += '<circle cx="58" cy="224" r="5" fill="#FF5F56"/><circle cx="74" cy="224" r="5" fill="#FFBD2E"/><circle cx="90" cy="224" r="5" fill="#27C93F"/>'
    b += T(108, 228, "validate.http", 11, "#7D8BA3", None, mono=True)
    b += TS(56, 254, [("POST ", GOLD, "700"), ("/api/applications/1/validate", "#E8ECF4", None)], 13, mono=True)
    b += TS(56, 276, [("→ ", "#7D8BA3", None), ("RECOVERY_APPROVABLE", "#7BD88F", "700"), ("  readiness 100", "#9FB0C8", None)], 13, mono=True)
    b += TS(56, 298, [("selected ", "#7D8BA3", None), ("warm_standby", "#5EEAD4", None), ("  RTO 12 ≤ 15 · ₹285.7 ≤ 500", "#E8ECF4", None)], 13, mono=True)
    b += TS(56, 320, [("rejected ", "#7D8BA3", None), ("full_standby", "#F9A8C4", None), (" (Budget) · ", "#E8ECF4", None), ("backup_restore", "#F9A8C4", None), (" (RTO)", "#E8ECF4", None)], 13, mono=True)
    x = 40
    for chip in ["validate first", "cheapest plan", "fenced failover", "txn reconciliation"]:
        w = len(chip) * 7.0 + 24
        b += f'<rect x="{x}" y="348" width="{w:.0f}" height="28" rx="14" fill="#FBF3DA" stroke="{GOLD}"/>' + T(x + w / 2, 367, chip, 12.5, GOLDD, "700", "middle")
        x += w + 10
    b += TS(40, 414, [("Designed by ", INK, None), ("Shruti Sadgir", NAVY, "700"), (" · github.com/Shrutisadgir021 · Apache 2.0", INK, None)], 12.5)

    # right: a failover, live
    b += '<rect x="596" y="22" width="648" height="262" rx="14" fill="#F2F5FB" fill-opacity=".85" stroke="#B9C3D3" stroke-width="1.3" stroke-dasharray="6 5"/>'
    b += T(612, 42, "a failover, live", 12, INK, None, italic=True)
    b += box3d(620, 122, 112, 58, C["gray"], "Disaster", "region outage", ts=15)
    b += box3d(782, 66, 136, 52, C["teal"], "Fence primary", "writer epoch 11")
    b += box3d(782, 182, 136, 52, C["teal"], "Pre-check", "31 checks · 5/5 restore")
    b += T(850, 154, "before promotion", 12, dark(C["teal"], .2), "700", "middle")
    b += diamond(992, 152, 34, C["pink"], ["safe?"], 12)
    b += box3d(1076, 66, 146, 54, C["blue"], "Promote Azure", "start · cut over")
    b += flag(1150, 34, "approved")
    b += f'<rect x="1084" y="136" width="130" height="7" rx="3.5" fill="#E6EAF1"/><rect x="1084" y="136" width="130" height="7" rx="3.5" fill="{C["green"]}"/>'
    b += T(1149, 158, "ledger reconciled ✓", 11, INK, None, "middle")
    b += box3d(1076, 190, 146, 54, C["pink"], "ROLLED_BACK", "compensated, fence lifted", ts=14)
    p, d1 = curve(733, 150, 780, 92); b += p
    p, d2 = curve(733, 150, 780, 208); b += p
    p, d3 = curve(919, 92, 958, 152); b += p
    p, d4 = curve(919, 208, 958, 152); b += p
    p, d5 = curve(1026, 152, 1074, 93); b += p
    b += '<path class="red" d="M1018 170 C 1040 190, 1050 217, 1074 217"/>'
    b += mover(d1, 2.2, 0) + mover(d2, 2.2, .6) + mover(d3, 2.2, 1.1) + mover(d4, 2.2, 1.5) + mover(d5, 1.8, 1.9)

    # evidence row
    b += T(600, 314, "EVERY STEP → HASH-CHAINED EVIDENCE LOG", 12.5, GOLDD, "800", ls="2.5")
    blocks = [("validate", "score 100"), ("decide", "₹212.79 plan"), ("fence", "epoch 11"), ("promote", "replicas"), ("reconcile", "10,106 ✓")]
    for i, (t, s) in enumerate(blocks):
        b += box3d(600 + i * 126, 332, 104, 44, C["blue"], t, s, d=7, ts=12.5, ss=10, op=1 if i < 4 else .55)
    b += TS(600, 410, [("31 checks", NAVY, "800"), (" per validation · 5 restore transactions", INK, None)], 13)
    b += TS(600, 432, [("₹ · RTO · RPO · risk", GOLDD, "800"), (" checked before every plan", INK, None)], 13)
    b += TS(940, 410, [("159 tests", NAVY, "800"), (" · ", INK, None), ("0", NAVY, "800"), (" scratch DBs left behind", INK, None)], 13)
    b += T(940, 432, "PostgreSQL · Celery · Prometheus · Grafana", 13, GOLDD, "800")
    b += T(600, 456, "Dashboard · REST API · Celery beat · scripts", 11.5, INK)
    save("dri-hero.svg", svg(W, H, "DR-Intelligence: recovery you can prove, before the disaster happens",
                             "Left: name, tagline, a validation call and its decision. Right: a live failover from disaster through fencing and pre-check to promotion or rollback, and the hash-chained evidence log.", b))


def architecture():
    W, H = 1280, 960
    b = ""
    b += panel(24, 124, 1232, 116, "#EEF3FB", "① Four ways in, one engine")
    for i, (t, s) in enumerate([("Dashboard", "React · every feature"), ("REST API", "OpenAPI · token auth"), ("Celery beat", "drift 60 s · validate 15 min"),
                                ("Scripts", "experiments · stack check"), ("Prometheus", "scrapes /metrics")]):
        b += box3d(60 + i * 240, 162, 196, 58, C["blue"], t, s)
    b += bigarrow(640, 250)
    b += panel(24, 290, 1232, 130, "#FBF4E6", "② Decision engine · backend/dri/engine: pure functions, no database access")
    items = [("app state", "components · envs · backups", "gray"), ("dependency graph", "order · hidden edges", "teal"),
             ("31 checks", "incl. restore test, 5 txns", "teal"), ("readiness gate", "blocker → BLOCKED", "pink"), ("strategy + record", "cheapest feasible plan", "green")]
    for i, (t, s, c) in enumerate(items):
        x = 56 + i * 240
        b += box3d(x, 330, 196, 60, C[c], t, s)
        if i:
            b += curve(x - 36, 360, x - 4, 360)[0]
    b += bigarrow(640, 430)
    b += panel(24, 470, 1232, 250, "#EEF6EC", "③ Orchestrator · orchestrator.py: every step checkpointed")
    b += box3d(60, 566, 196, 64, C["gray"], "policy · approval", "RTO · RPO · ₹ · admin")
    b += box3d(320, 566, 196, 64, C["teal"], "run step", "timeout 3× · 3 retries")
    b += diamond(610, 598, 44, C["pink"], ["step ok?"], 12)
    b += box3d(740, 512, 216, 56, C["green"], "COMPLETED", "traffic on the recovery cloud")
    b += box3d(740, 590, 216, 56, C["pink"], "ROLLED_BACK", "failed before irreversible step")
    b += box3d(740, 666, 216, 46, C["gold"], "MANUAL_INTERVENTION", "a person decides", ts=13.5, ss=10.5)
    b += box3d(1020, 576, 206, 64, C["blue"], "evidence chain", "hash-chained · verified")
    b += curve(258, 598, 316, 598)[0] + curve(518, 598, 564, 598)[0]
    b += curve(654, 598, 736, 540)[0] + T(686, 556, "yes", 12, "#2F6B2F", "700")
    b += '<path class="red" d="M650 608 C 690 612, 700 618, 736 618"/>' + T(700, 606, "no", 12, "#B03A5B", "700")
    b += '<path class="red" d="M638 634 C 660 685, 700 689, 736 689"/>' + T(630, 704, "after irreversible step", 10.5, "#8A6A10", "700", "end")
    b += '<path class="gdash" d="M420 560 C 470 446, 1080 446, 1120 568"/>' + '<rect x="700" y="457" width="140" height="18" rx="9" fill="#FFFDF6" stroke="#8E6CC4" stroke-width=".8"/>' + T(770, 470, "every step is recorded", 11.5, "#6B4FA0", None, "middle", italic=True)
    b += f'<path d="M640 730 V 762" stroke="#2F3B52" stroke-width="2" marker-end="url(#arr)" marker-start="url(#arr)"/>'
    b += panel(24, 772, 1232, 118, "#F1EEFA", "④ Data and monitoring")
    for i, (t, s, c) in enumerate([("PostgreSQL 16", "main database dri", "purple"), ("scratch dri_rt_*", "one per restore test · dropped", "orange"),
                                   ("transaction ledger", "10,000 txns · 200 accounts", "orange"), ("Redis", "Celery broker", "purple"), ("Prometheus · Grafana", "metrics · dashboard", "purple")]):
        b += box3d(60 + i * 240, 812, 196, 58, C[c], t, s)
    lx = 40
    for lab, c in [("source", "gray"), ("doors", "blue"), ("engine and run", "teal"), ("check / gate", "pink"), ("output", "green"),
                   ("human decision", "gold"), ("storage and monitoring", "purple"), ("data under test", "orange")]:
        b += f'<rect x="{lx}" y="912" width="14" height="14" rx="2" fill="{C[c]}" stroke="#A39C8C" stroke-width=".6"/>' + T(lx + 20, 924, lab, 12, INK)
        lx += len(lab) * 7 + 48
    save("dri-architecture.svg", frame(W, H, "DR-Intelligence at a glance", "Four ways in, one decision engine, one safe orchestrator",
                                       "Every validation runs the same checks and every recovery the same state machine, whichever door it came through.", b))


if __name__ == "__main__":
    hero(); architecture()
