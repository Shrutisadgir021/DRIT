from lib import *


def cards_grid(items, cols, x0, y0, w, h, gx, gy, wrapn, colors=None):
    b = ""
    for i, it in enumerate(items):
        title, text = it[0], it[1]
        tag = it[2] if len(it) > 2 else None
        r, c = divmod(i, cols)
        color = C[colors[i]] if colors else C[CYCLE[i % len(CYCLE)]]
        num = it[3] if len(it) > 3 else i + 1
        b += card(x0 + c * (w + gx), y0 + r * (h + gy), w, h, color, num, title, wrap(text, wrapn), tag)
    return b


def staircase(rows, top=138, step=58, width=1110):
    b = ""
    for i, (t, dsc, code, cn) in enumerate(rows):
        c = C[cn]; x = 40 + i * 14; y = top + i * step; w = width - i * 28; h = 46; d = 8
        b += f'<g {ap()}>'
        b += f'<polygon points="{x},{y} {x + d},{y - d} {x + w + d},{y - d} {x + w},{y}" fill="{light(c, .25)}"/>'
        b += f'<polygon points="{x + w},{y} {x + w + d},{y - d} {x + w + d},{y + h - d} {x + w},{y + h}" fill="{dark(c, .18)}"/>'
        b += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{light(c, .87)}" stroke="{light(c, .35)}"/>'
        b += f'<rect x="{x}" y="{y}" width="5" height="{h}" fill="{c}"/>'
        b += T(x + 20, y + 20, t, 14.5, NAVY, "800") + T(x + 20, y + 37, dsc, 12, INK)
        b += T(x + w - 18, y + 29, code, 12, dark(c, .25), None, "end", mono=True) + "</g>"
    last = top + (len(rows) - 1) * step + 24
    b += mover(f"M1196 {top + 2} V{last}", 3.5, 0, GOLD, 4.5)
    b += f'<line x1="1196" y1="{top + 2}" x2="1196" y2="{last}" stroke="{GOLD}" stroke-width="1.5" stroke-dasharray="4 4"/>'
    b += T(1196, top - 10, "every failover", 11, GOLDD, None, "middle") + dot(1196, (top + last) / 2) + dot(1196, last)
    return b


def tallbox(x, y, w, h, color, title, lines, code, d=10):
    return f'<g {ap()}>' + _tallbox(x, y, w, h, color, title, lines, code, d) + "</g>"


def _tallbox(x, y, w, h, color, title, lines, code, d=10):
    s = f'<polygon points="{x},{y} {x + d},{y - d} {x + w + d},{y - d} {x + w},{y}" fill="{light(color, .35)}"/>'
    s += f'<polygon points="{x + w},{y} {x + w + d},{y - d} {x + w + d},{y + h - d} {x + w},{y + h}" fill="{dark(color, .22)}"/>'
    s += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{light(color, .88)}" stroke="{dark(color, .1)}"/>'
    s += f'<rect x="{x}" y="{y}" width="{w}" height="38" fill="{color}"/>' + T(x + 14, y + 25, title, 15, "#FFFFFF", "800")
    for i, ln in enumerate(lines):
        s += T(x + 14, y + 62 + i * 18, ln, 12, INK)
    s += T(x + 14, y + h - 14, code, 11.5, dark(color, .3), None, mono=True)
    return s


def legend(items, y, x=40):
    s = ""
    for lab, c in items:
        s += f'<rect x="{x}" y="{y}" width="14" height="14" rx="2" fill="{C[c]}" stroke="#A39C8C" stroke-width=".6"/>' + T(x + 20, y + 12, lab, 12, INK)
        x += len(lab) * 7 + 48
    return s


# ------------------------------------------------------------------ get started

def get_started():
    L = [("git clone https://github.com/Shrutisadgir021/DRIT.git && cd DRIT", "# once"),
         ("docker compose up -d --build", "# 7 services, about 30 s"),
         ("docker compose ps", "# wait until api and worker are healthy"),
         (None, "→ dashboard http://127.0.0.1:8000 · sign in admin / admin123"),
         ("python scripts/stack_check.py", "# 14 end-to-end checks of the stack"),
         ("cd backend && python -m pytest -q", "# 192 tests"),
         ("python scripts/run_experiments.py --check", "# H1–H7 + reproducibility"),
         (None, "→ results identical · experiments/results.md, CSVs, manifest.json"),
         ("docker compose logs -f worker beat", "# drift scan 60 s · validation 15 min")]
    b = '<rect x="40" y="124" width="1200" height="330" rx="10" fill="#0F1B33"/>'
    b += '<circle cx="60" cy="144" r="5.5" fill="#FF5F56"/><circle cx="78" cy="144" r="5.5" fill="#FFBD2E"/><circle cx="96" cy="144" r="5.5" fill="#27C93F"/>'
    b += T(116, 148, "dri — quick start on Windows, Linux or macOS", 11.5, "#7D8BA3", None, mono=True)
    y = 182
    for cmd, cmt in L:
        if cmd:
            b += TS(58, y, [("$ ", GOLD, "700"), (cmd, "#E8ECF4", "700"), ("   " + cmt, "#7D8BA3", None)], 13.5, mono=True)
        else:
            b += T(58, y, cmt, 13, "#7BD88F", None, mono=True)
        y += 29
    b += f'<rect x="58" y="{y - 14}" width="10" height="16" fill="{GOLD}" class="pulse"/>'
    save("sections/13-get-started.svg", frame(1280, 500, "Get started", "From clone to a verified recovery drill in minutes",
                                              "Free and local: no cloud account, API key or paid service. Docker Desktop is the only requirement.", b))


# ------------------------------------------------------------------ targeted checks (H3)

def targeted_checks():
    rows = [("Recovery service principal revoked", 6), ("Recovery role loses permissions", 6), ("Recovery capacity reduced to 2 vCPU", 6),
            ("DB schema migrated on primary only", 6), ("Auth: recovery image missing", 5), ("DB: recovery image missing", 5),
            ("Backend API: recovery image missing", 4), ("Frontend: recovery image missing", 3), ("Frontend: failover DNS removed", 3),
            ("Auth: recovery secret rotated", 2), ("DB: recovery secret rotated", 2), ("Payment API: secret rotated", 2)]
    X, L, y0, rh = 360, 600, 134, 34
    b = ""
    for i, (lab, n) in enumerate(rows):
        y = y0 + i * rh
        c = C[CYCLE[i % 6]]
        b += T(40, y + 17, lab, 13, NAVY, "700")
        b += f'<rect x="{X}" y="{y}" width="{L}" height="22" fill="#FFFFFF" stroke="#EADFC2"/>'
        w = L * n / 31
        b += f'<g class="grow" style="animation-delay:{i * 0.08:.2f}s">' + (f'<polygon points="{X},{y} {X + 6},{y - 6} {X + w + 6},{y - 6} {X + w},{y}" fill="{light(c, .35)}"/>'
              f'<polygon points="{X + w},{y} {X + w + 6},{y - 6} {X + w + 6},{y + 16} {X + w},{y + 22}" fill="{dark(c, .22)}"/>'
              f'<rect x="{X}" y="{y}" width="{w:.1f}" height="22" fill="{c}"/>') + "</g>"
        b += T(X + L + 20, y + 17, f"{n}", 15, dark(c, .2), "800") + T(X + L + 44, y + 17, "of 31 checks · same blockers ✓", 12, INK)
    b += T(40, y0 + len(rows) * rh + 22, "Targeted validation ran 50 checks instead of 372 (86.6% fewer) and found the same blockers in 12 of 12 changes (H3).", 12.5, INK, None, None, italic=True)
    save("sections/14-targeted-checks.svg", frame(1280, 600, "Learn by example", "12 changes, each checked with only the checks it can affect",
                                                  "The dependency graph picks the affected checks; a full validation always runs all 31.", b))


# ------------------------------------------------------------------ scenarios as cards

def scenario_cards():
    items = [("AWS region outage", "whole primary region down", "APPROVABLE", "green"),
             ("Primary service failure", "one service down on AWS", "APPROVABLE", "green"),
             ("Database failure", "primary database lost", "APPROVABLE", "green"),
             ("Network interruption", "clouds cannot reach each other", "BLOCKED", "pink"),
             ("High network latency", "RTO no longer reachable", "NO_FEASIBLE", "gold"),
             ("Invalid credentials", "recovery credential expired", "BLOCKED", "pink"),
             ("Missing DNS", "failover record removed", "BLOCKED", "pink"),
             ("Replication delay", "lag beyond the RPO", "NO_FEASIBLE", "gold"),
             ("Capacity shortage", "recovery cloud too small", "NO_FEASIBLE", "gold"),
             ("Auth outage", "identity dependency down", "BLOCKED", "pink"),
             ("Backup corruption", "untrusted recovery point", "APPROVABLE", "green"),
             ("Missing configuration", "recovery config absent", "BLOCKED", "pink"),
             ("Silent corruption", "backup checksum still matches", "restore test", "purple")]
    b = cards_grid([(t, s, tag) for t, s, tag, _ in items], 5, 40, 134, 222, 104, 20, 22, 30, [c for *_, c in items])
    b += legend([("RECOVERY_APPROVABLE", "green"), ("RECOVERY_BLOCKED", "pink"), ("NO_FEASIBLE_STRATEGY", "gold"), ("caught only by the restore test", "purple")], 530)
    save("sections/15-scenario-cards.svg", frame(1280, 600, "Failure scenarios", "Thirteen scenarios, each replayable from the dashboard",
                                                 "12 from the PRD plus silent backup corruption; the tag is the decision DR-Intelligence reaches (H1).", b))


# ------------------------------------------------------------------ sequence of one failover

def failover_sequence():
    lanes = [("Admin", "dashboard · API", "gray"), ("FastAPI", "auth · lock", "blue"), ("Orchestrator", "state machine", "teal"),
             ("AWS primary", "simulated", "orange"), ("Azure recovery", "simulated", "green"), ("Evidence chain", "hash-chained", "blue")]
    cx = [120 + i * 205 for i in range(6)]
    b = ""
    for i, (t, s, c) in enumerate(lanes):
        b += box3d(cx[i] - 80, 130, 160, 50, C[c], t, s, ts=14)
        b += f'<line x1="{cx[i]}" y1="182" x2="{cx[i]}" y2="690" stroke="{dark(C[c], .1) if c != "gray" else "#A39C8C"}" stroke-width="1.2" stroke-dasharray="4 4"/>'

    def msg(n, a, z, y, label, color="#2F3B52", dashed=False, move=False):
        x1, x2 = cx[a], cx[z]
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        mk = "arrp" if dashed else ("arr" if color == "#2F3B52" else None)
        s = f'<line x1="{x1}" y1="{y}" x2="{x2 + (-6 if x2 > x1 else 6)}" y2="{y}" stroke="{color}" stroke-width="1.6"{dash} marker-end="url(#{mk or "arr"})"/>'
        s += cube(x1 - 10 if x2 > x1 else x1 - 10, y - 9, 16, "#8C96A6", str(n), 9)
        s += T(min(x1, x2) + 16, y - 7, label, 12, NAVY)
        s += dot((x1 + x2) / 2, y, 3.4)
        if move:
            s += mover(f"M{x1} {y} H{x2}", 2.4, n * .2, GOLD, 3.5)
        return s

    def selfmsg(n, a, y, label):
        x = cx[a]
        s = f'<path d="M{x} {y - 6} C {x + 52} {y - 12}, {x + 52} {y + 16}, {x + 6} {y + 12}" fill="none" stroke="#2F3B52" stroke-width="1.6" marker-end="url(#arr)"/>'
        s += cube(x - 10, y - 9, 16, "#8C96A6", str(n), 9) + T(x + 62, y + 5, label, 12, NAVY)
        return s

    y, st = 222, 34
    b += msg(1, 0, 1, y, "POST /failover {confirm, reason}", move=True); y += st
    b += selfmsg(2, 1, y, "admin role · one recovery lock per app"); y += st
    b += msg(3, 1, 2, y, "start execution"); y += st
    b += selfmsg(4, 2, y, "PRE_CHECK: 31 checks → APPROVABLE"); y += st
    b += msg(5, 2, 3, y, "FENCE: writer epoch +1, writes → HTTP 409", "#D4567A"); y += st
    b += msg(6, 2, 4, y, "scale standby · promote replicas (irreversible)", move=True); y += st
    b += msg(7, 2, 4, y, "start services in dependency order · health tests"); y += st
    b += msg(8, 4, 2, y, "ledger reconciled · measured RPO", "#8E6CC4", dashed=True); y += st
    b += msg(9, 2, 4, y, "SWITCH_TRAFFIC: DNS cutover (irreversible)"); y += st
    b += msg(10, 2, 5, y, "one hash-chained record per step", move=True); y += st
    ay = y - 16
    b += f'<rect x="{cx[1] + 20}" y="{ay}" width="{cx[2] - cx[1] + 150}" height="{st * 3 + 20}" rx="10" fill="none" stroke="#B9C3D3" stroke-dasharray="6 5"/>'
    b += msg(11, 2, 1, y, "COMPLETED · actual RTO / RPO", "#5CB85C"); y += st
    b += msg(12, 2, 1, y, "MANUAL_INTERVENTION · primary stays fenced", "#D4A72C"); y += st
    b += msg(13, 2, 1, y, "ROLLED_BACK · fence released", "#D4567A"); y += st
    b += T(cx[2] + 160, ay + st * 3 + 14, "alt: exactly one outcome per execution", 11, INK, None, "end", italic=True)
    y += 8
    b += msg(14, 1, 0, y, "execution record + step timeline")
    b += legend([("operator", "gray"), ("API and evidence", "blue"), ("orchestrator", "teal"), ("primary", "orange"), ("recovery / completed", "green"),
                 ("manual", "gold"), ("fenced / rolled back", "pink")], 708)
    save("sections/16-failover-sequence.svg", frame(1280, 760, "Recovery, step by step", "How one failover is handled",
                                                    "From the admin's request to exactly one outcome; every step is recorded before the next one starts.", b))


if __name__ == "__main__":
    get_started(); targeted_checks(); scenario_cards(); failover_sequence()
