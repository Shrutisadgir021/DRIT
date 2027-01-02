from lib import *


def wordmark():
    b = ('<path d="M64 12 L106 27 V62 C106 91 87 109 64 118 C41 109 22 91 22 62 V27 Z" fill="none" stroke="#C9A227" stroke-width="6" stroke-linejoin="round"/>'
         '<path d="M47 60 C 56 48, 72 48, 81 60" fill="none" stroke="#C9A227" stroke-width="3" stroke-dasharray="4 4"/>'
         '<circle cx="45" cy="66" r="10" fill="#7D8BA3"/><circle cx="83" cy="66" r="10" fill="#C9A227"/>'
         '<path d="M55 90 L62 97 L76 83" fill="none" stroke="#C9A227" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
         + mover("M47 60 C 56 48, 72 48, 81 60", 1.8, 0, "#FFFFFF", 3))
    b += TS(130, 86, [("DR-", "#7D8BA3", "700"), ("Intelligence", GOLD, "700")], 54, mono=True)
    save("header/wordmark.svg", svg(680, 130, "DR-Intelligence", "DR-Intelligence wordmark", b, bg=False))


def works_with():
    b = T(0, 24, "WORKS WITH", 10, SLATE, "800", mono=True, ls="2") + T(0, 40, "// v3.2 · 2026", 10, GOLDD, None, mono=True)
    x = 150
    for name in ["FastAPI", "PostgreSQL 16", "React 18", "Celery · Redis", "Docker Compose", "Prometheus · Grafana"]:
        b += f'<rect x="{x}" y="23" width="8" height="8" fill="{GOLD}" transform="rotate(45 {x + 4} 27)"/>'
        b += T(x + 16, 32, name, 13, SLATE, "700")
        x += len(name) * 7.6 + 44
    save("header/works-with.svg", svg(int(x), 50, "Works with FastAPI, PostgreSQL 16, React 18, Celery and Redis, Docker Compose, Prometheus and Grafana", "technology strip", b, bg=False))


def cards():
    star = "M42 26 L46.7 36.5 L58 37.6 L49.4 45 L52 56 L42 50.2 L32 56 L34.6 45 L26 37.6 L37.3 36.5 Z"
    b = ('<rect x="1" y="1" width="298" height="82" rx="10" fill="#FFFEF8" stroke="#C9A227" stroke-width="1.6"/>'
         '<circle cx="42" cy="42" r="25" fill="#FBF3DA" stroke="#C9A227" stroke-width="1.6"/>'
         f'<path d="{star}" fill="#C9A227" class="pulse"/>'
         + T(82, 34, "LATEST RELEASE", 10.5, "#8A7A55", "700", ls="2") + T(82, 58, "DR-Intelligence 3.2.0", 18, NAVY, "800"))
    save("header/card-release.svg", svg(300, 84, "Latest release: DR-Intelligence 3.2.0", "release card", b, bg=False))
    b = ('<rect x="1" y="1" width="298" height="82" rx="10" fill="#F8FFFA" stroke="#2E8B57" stroke-width="1.6"/>'
         '<circle cx="42" cy="42" r="25" fill="#E3F4EA" stroke="#2E8B57" stroke-width="1.6"/>'
         '<path d="M30 43 L39 52 L55 34" fill="none" stroke="#2E8B57" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
         + T(82, 34, "VERIFIED ON POSTGRESQL 16", 10.5, "#3C6E52", "700", ls="1.6") + T(82, 58, "196 / 196 tests pass", 18, NAVY, "800"))
    save("header/card-verified.svg", svg(300, 84, "Verified: 196 of 196 tests pass on PostgreSQL 16", "verified card", b, bg=False))


def terminal():
    L = [("$ ", "docker compose up -d", None),
         (None, "✓ 7 services up: postgres redis api worker beat prometheus grafana", "#7BD88F"),
         ("$ ", "pytest -q                 # against PostgreSQL 16", None),
         (None, "✓ 196 passed · 0 failed · 0 scratch databases left behind", "#7BD88F"),
         ("$ ", "dri restore-test backup #10", None),
         (None, "✓ 500 rows → dri_rt_1798609026_… · hash + control total match", "#7BD88F"),
         (None, "    5/5 test transactions passed · scratch DB and role dropped", "#9FB0C8"),
         ("$ ", "dri failover --fault startup_timeout=api", None),
         (None, "    FENCE ✓  PREPARE ✓  PROMOTE ✓ (irreversible)  START auth ✓", "#9FB0C8"),
         (None, "  ⚠ Start Backend API: timeout ×3 → MANUAL_INTERVENTION, primary fenced", "#FFB86B"),
         ("$ ", "dri resolve 21 --action retry", None),
         (None, "✓ COMPLETED · actual RPO 0.0 min · 10,106 = 10,106 transactions", "#7BD88F"),
         ("$ ", "python scripts/run_experiments.py --check", None),
         (None, "■ second run on a fresh DB: results identical (sha256 d78abc54…)", "#F2D372")]
    b = ('<rect width="640" height="375" rx="10" fill="#0A1426"/><rect width="640" height="30" rx="10" fill="#16305A"/>'
         '<rect y="20" width="640" height="10" fill="#16305A"/><circle cx="18" cy="15" r="5.5" fill="#FF5F56"/>'
         '<circle cx="36" cy="15" r="5.5" fill="#FFBD2E"/><circle cx="54" cy="15" r="5.5" fill="#27C93F"/>'
         + T(320, 20, "banking-api recovery drill — dri", 12, "#9FB0C8", None, "middle"))
    y = 54
    for p, txt, col in L:
        if p:
            b += TS(16, y, [(p, GOLD, None), (txt, "#E8ECF4", None)], 12.3, mono=True)
        else:
            b += T(16, y, txt, 11.8, col, None, mono=True)
        y += 22 if p is None else 21
    b += f'<rect x="16" y="{y - 12}" width="8" height="14" fill="{GOLD}" class="pulse"/>'
    save("header/terminal.svg", svg(640, 375, "DR-Intelligence in a terminal", "stack start, tests, restore test, failover with manual intervention, reproducibility check", b, bg=False))


def growth():
    b = '<rect width="640" height="375" rx="10" fill="#FFFDF6" stroke="#EADFC2"/>'
    b += '<circle cx="26" cy="26" r="6" fill="#C9A227"/>' + "".join(
        f'<line x1="{26 + 9 * __import__("math").cos(a)}" y1="{26 + 9 * __import__("math").sin(a)}" x2="{26 + 12 * __import__("math").cos(a)}" y2="{26 + 12 * __import__("math").sin(a)}" stroke="#C9A227" stroke-width="2"/>'
        for a in [i * 0.785 for i in range(8)])
    b += T(44, 30, "DR-Intelligence growth by release", 12.5, NAVY, "700", mono=True) + T(616, 30, "from the project history", 10, GOLDD, None, "end")
    x0, x1, y0, y1 = 64, 580, 320, 64
    def ty(v): return y0 - v * (y0 - y1) / 180
    def fy(v): return y0 - v * (y0 - y1) / 15
    for v in (0, 50, 100, 150):
        b += f'<line x1="{x0}" y1="{ty(v):.1f}" x2="{x1}" y2="{ty(v):.1f}" stroke="#EFE6CF"/>' + T(x0 - 8, ty(v) + 4, v, 10, "#94A3B8", None, "end")
    for v in (0, 5, 10, 15):
        b += T(x1 + 8, fy(v) + 4, v, 10, "#94A3B8")
    xs = [150, 330, 510]
    tests = [61, 135, 159]
    feats = [4, 9, 14]
    pts = " ".join(f"{x},{ty(v):.1f}" for x, v in zip(xs, tests))
    b += f'<polygon points="{xs[0]},{y0} {pts} {xs[-1]},{y0}" fill="#F7E7B4" fill-opacity=".55"/>'
    b += f'<polyline points="{pts}" fill="none" stroke="#D9534F" stroke-width="2.6"/>'
    b += f'<polyline points="{" ".join(f"{x},{fy(v):.1f}" for x, v in zip(xs, feats))}" fill="none" stroke="{NAVY}" stroke-width="1.8" stroke-dasharray="5 4"/>'
    for i, (x, v, f) in enumerate(zip(xs, tests, feats)):
        ly = ty(v) + 22 if i == len(xs) - 1 else ty(v) - 10
        b += f'<circle cx="{x}" cy="{ty(v):.1f}" r="4.5" fill="#D9534F" stroke="#fff" stroke-width="1.5"/>' + T(x - (14 if i == len(xs) - 1 else 0), ly, f"{v} tests" if i == len(xs) - 1 else v, 11, "#B03A36", "700", "middle")
        b += f'<circle cx="{x}" cy="{fy(f):.1f}" r="3.5" fill="{NAVY}"/>' + T(x + 8, fy(f) + 14, f"{f} features", 10, NAVY)
    for x, lab in zip(xs, ["v3.1", "v3.2 priorities", "v3.2.0"]):
        b += T(x, y0 + 18, lab, 10.5, INK, "700", "middle", mono=True)
    b += T(x0, y1 - 8, "tests", 10, "#B03A36", "700") + T(x1 + 4, y1 - 8, "features", 10, NAVY, "700")
    b += T(320, 362, "— automated tests (left)   - - research features (right) · by release", 10, "#8A7A55", None, "middle")
    save("header/growth.svg", svg(640, 375, "Growth by release: tests 61, 135, 159; research features 4, 9, 14", "growth chart", b, bg=False))


if __name__ == "__main__":
    wordmark(); works_with(); cards(); terminal(); growth()
