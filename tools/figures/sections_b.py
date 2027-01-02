from lib import *


def state_machine():
    names = [("PRE_CHECK", "readiness · lock", "blue"), ("FENCE_PRIMARY", "new writer epoch", "teal"), ("PREPARE_CAPACITY", "scale standby", "teal"),
             ("RESTORE_DATA", "promote replicas", "pink"), ("START_SERVICES", "dependency order", "teal"), ("RUN_HEALTH_TESTS", "app checks · ledger", "teal"),
             ("SWITCH_TRAFFIC", "DNS cutover", "pink"), ("COMPLETED", "actual RTO / RPO", "green")]
    b = ""
    for i, (t, s, c) in enumerate(names):
        x = 40 + i * 150
        b += box3d(x, 168, 132, 58, C[c], t, s, ts=12, ss=10.5)
        if i:
            p, dd = curve(x - 18, 197, x - 2, 197, start_dot=False); b += p
        if t in ("RESTORE_DATA", "SWITCH_TRAFFIC"):
            b += flag(x + 20, 130, "irreversible")
    b += mover("M60 240 H1180", 9, 0, GOLD, 5)
    b += '<path class="flow" d="M640 246 V 286"/>' + T(652, 272, "a step fails after 3 attempts (timeout 3× predicted)", 12, INK, None, None, italic=True)
    b += diamond(640, 336, 46, C["purple"], ["after an", "irreversible", "step?"], 11)
    b += box3d(250, 310, 240, 58, C["pink"], "ROLLED_BACK", "compensate newest first · lift fence", ts=15)
    b += box3d(800, 310, 250, 58, C["gold"], "MANUAL_INTERVENTION", "primary stays fenced · a person decides", ts=14)
    b += '<path class="red" d="M594 336 C 560 336, 530 339, 494 339"/>' + T(548, 328, "no", 12, "#B03A5B", "700")
    b += curve(686, 336, 796, 339)[0] + T(740, 328, "yes", 12, "#8A6A10", "700")
    b += box3d(790, 418, 200, 48, C["green"], "retry", "resume from checkpoint", ts=14)
    b += box3d(1020, 418, 210, 48, C["gray"], "abandon", "reseed_required", ts=14)
    b += curve(900, 368, 890, 414, start_dot=False)[0] + curve(1000, 368, 1120, 414, start_dot=False)[0]
    b += '<rect x="40" y="404" width="700" height="96" rx="10" fill="#0F1B33"/>'
    b += T(58, 428, "LIVE RUN · v3.2.0 verification · fault startup_timeout=api", 11.5, "#9FB0C8", "700", ls="1")
    b += TS(58, 452, [("Start Backend API  ", "#E8ECF4", None), ("#1 timeout  #2 timeout  #3 timeout", "#FFB86B", None), ("  → MANUAL_INTERVENTION", "#F9A8C4", "700")], 12.5, mono=True)
    b += TS(58, 478, [("POST /executions/21/resolve {retry}", "#E8ECF4", None), ("  → COMPLETED · RPO 0.0 min", "#7BD88F", "700")], 12.5, mono=True)
    save("sections/04-state-machine.svg", frame(1280, 560, "4 · Safe failover", "A checkpointed state machine that never blindly undoes",
                                                "Each step has a timeout, a retry policy and a compensation; promotion and DNS cutover are irreversible.", b))


def table(x, y, w, title, sub, rows, tag=None, tagc=GOLD):
    s, h = _table(x, y, w, title, sub, rows, tag, tagc)
    return f'<g {ap()}>' + s + "</g>", h


def _table(x, y, w, title, sub, rows, tag=None, tagc=GOLD):
    h = 46 + len(rows) * 24 + 12
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="#FFFFFF" stroke="#D5DCE6" filter="url(#lift)"/>'
    s += f'<path d="M{x} {y + 8} Q{x} {y} {x + 8} {y} H{x + w - 8} Q{x + w} {y} {x + w} {y + 8} V{y + 46} H{x} Z" fill="#0B1F3A"/>'
    s += T(x + 14, y + 22, title, 15, "#FFFFFF", "700") + T(x + 14, y + 38, sub, 11, GOLD, None, mono=True)
    if tag:
        s += T(x + w - 12, y + 22, tag, 11, tagc, "700", "end")
    for i, (mark, name, val, strong) in enumerate(rows):
        yy = y + 70 + i * 24
        mc = {"✓": "#2E8B57", "○": "#94A3B8", "✗": "#C0392B", "!": "#B7791F"}[mark]
        s += T(x + 16, yy, mark, 13, mc, "700") + T(x + 34, yy, name, 13, NAVY, "700" if strong else None)
        s += T(x + w - 14, yy, val, 11.5, GOLDD, None, "end", mono=True)
    return s, h


def reconciliation():
    b = ""
    s, h1 = table(40, 134, 330, "Primary ledger", "ledger_txns · AWS (simulated)", [
        ("✓", "txn_id", "unique id", True), ("✓", "seq", "sequence number", False), ("✓", "account", "200 accounts", False),
        ("✓", "amount", "NUMERIC", False), ("✓", "committed_at", "timestamp", False), ("✓", "transactions", "10,053", True)], "✓ source")
    b += s
    s, h2 = table(40, 384, 330, "Recovery ledger", "ledger_txns · Azure (simulated)", [
        ("✓", "seq 1 … 10,050", "replicated", True), ("○", "seq 10,051", "missing", False), ("○", "seq 10,052", "missing", False),
        ("○", "seq 10,053", "missing", False), ("✓", "transactions", "10,050", True)], "3 behind", "#F2A7A7")
    b += s
    s, h3 = table(500, 222, 340, "Reconciliation report", "GET /api/applications/1/reconcile", [
        ("✗", "missing on recovery", "3", True), ("✓", "extra", "0", False), ("✓", "duplicates", "0", False), ("✓", "altered", "0", False),
        ("✗", "account balances", "3 of 200 differ", False), ("✗", "latest commit", "MISSING", False),
        ("✗", "data-loss window", "7.908 > RPO 5 min", True), ("!", "failback", "refused", True)], "BEHIND", "#F9A8C4")
    b += s
    s, h4 = table(960, 270, 280, "After replay", "POST /ledger/replay · 3 replayed", [
        ("✓", "primary", "10,103", True), ("✓", "recovery", "10,103", True), ("✓", "each txn present", "once", False),
        ("✓", "balances", "all match", False), ("✓", "failback", "completed", True)], "✓ consistent", "#86EFAC")
    b += s
    b += '<path class="flowg" d="M370 240 C 430 240, 430 300, 496 300"/>' + T(380, 262, "txn_id + seq →", 11, INK)
    b += '<path class="flowg" d="M370 470 C 430 470, 430 380, 496 380"/>' + T(380, 458, "txn_id + seq →", 11, INK)
    b += '<path class="flowg" d="M840 330 C 900 330, 900 340, 956 340"/>' + T(864, 322, "replay 3", 11, INK)
    b += mover("M370 240 C 430 240, 430 300, 496 300", 1.8, 0) + mover("M370 470 C 430 470, 430 380, 496 380", 1.8, .9) + mover("M840 330 C 900 330, 900 340, 956 340", 1.6, .4)
    b += T(500, 548, "Counts are from the live v3.2.0 run; the rows on the recovery side are illustrative.", 12, INK, None, None, italic=True)
    save("sections/05-reconciliation.svg", frame(1280, 600, "5 · Data reconciliation", "Every transaction compared, not just row counts",
                                                 "10,000-transaction ledger over 200 accounts on both clouds; failback waits until both sides match.", b))


def restore_test():
    st = [("CREATE", "scratch DB + role", "50.5 ms", "blue"), ("RESTORE", "parse dump, load rows", "16.0 ms", "purple"),
          ("VERIFY", "rows · SHA-256 · total", "3.5 ms", "teal"), ("TRANSACT", "5 test transactions", "10.3 ms", "green"), ("DROP", "database and role", "26.5 ms", "orange")]
    b = ""
    for i, (t, s, ms, c) in enumerate(st):
        x = 40 + i * 240
        b += box3d(x, 176, 196, 70, C[c], f"{i + 1} · {t}", s, ts=16, ss=11.5)
        b += f'<rect x="{x + 112}" y="146" width="84" height="22" rx="11" fill="#FFFFFF" stroke="{GOLD}"/>' + T(x + 154, 161, ms, 12, GOLDD, "800", "middle", mono=True)
        if i:
            p, dd = curve(x - 36, 211, x - 4, 211); b += p
    b += mover("M60 262 H1150", 6, 0, GOLD, 5)
    b += T(1240, 136, "mean of 20 measured runs · total 127.0 ms", 12.5, NAVY, "800", "end")
    x = 40
    for tx in ["read balances", "balanced transfer", "write", "overdraft must be rejected", "account report"]:
        w = len(tx) * 7.3 + 46
        b += f'<rect x="{x}" y="290" width="{w:.0f}" height="30" rx="15" fill="#FFFFFF" stroke="#9AD4A5"/>' + T(x + 16, 310, "✓", 13, "#2E8B57", "800") + T(x + 32, 310, tx, 12.5, NAVY, "600")
        x += w + 12
    b += T(40, 344, "each transaction is rolled back · H5: checksums caught 2 of 6 faulty backups, the restore test caught 4, with 0 false alarms", 12, INK)
    b += card(40, 364, 1200, 70, C["navy"], "!", "Safety rules", [], None)
    b += TS(200, 391, [("name must match ", INK, None), ("^dri_rt_[0-9]{10}_[0-9a-f]{16}$", GOLDD, "700"), ("   ·   protected: dri, postgres, template0, template1, dri_test", INK, None)], 12.5)
    b += T(200, 414, "role NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION · CONNECTION LIMIT 3 · drop in finally · sweeper after 30 min", 12, INK)
    save("sections/08-restore-test.svg", frame(1280, 480, "8 · Recovery trust", "A backup counts only if it restores",
                                               "Isolated PostgreSQL scratch database per test; the main dri database is never touched. 500-row demo dump on this machine.", b))


if __name__ == "__main__":
    state_machine(); reconciliation(); restore_test()
