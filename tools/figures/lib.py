"""Shared drawing helpers for the README images (algolang-like visual style)."""
import os
import textwrap

OUT = os.environ.get("OUT", "/docs/images")
SANS = "'Segoe UI','Helvetica Neue',Helvetica,Arial,sans-serif"
MONO = "'JetBrains Mono','SFMono-Regular',Consolas,'Liberation Mono',Menlo,monospace"
NAVY = "#1B2A4A"
GOLD = "#C9A227"
GOLDD = "#9A7414"
INK = "#46546F"
SLATE = "#7D8BA3"
C = dict(teal="#2A9D8F", blue="#4A90D9", pink="#D4567A", purple="#8E6CC4", orange="#E8925A",
         green="#5CB85C", gold="#D4A72C", gray="#F3F1EA", navy="#1B2A4A")
CYCLE = ["teal", "blue", "pink", "purple", "orange", "green", "gold"]


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _rgb(c):
    c = c.lstrip("#")
    return [int(c[i:i + 2], 16) for i in (0, 2, 4)]


def mix(c, t, f):
    a, b = _rgb(c), _rgb(t)
    return "#%02X%02X%02X" % tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))


def light(c, f):
    return mix(c, "#FFFFFF", f)


def dark(c, f):
    return mix(c, "#000000", f)


def wrap(s, n):
    return textwrap.wrap(s, n)


def T(x, y, s, size=13, fill=NAVY, weight=None, anchor=None, mono=False, italic=False, ls=None, op=None):
    a = [f'x="{round(x, 1)}"', f'y="{round(y, 1)}"', f'font-size="{size}"', f'fill="{fill}"',
         f'font-family="{MONO if mono else SANS}"']
    if weight:
        a.append(f'font-weight="{weight}"')
    if anchor:
        a.append(f'text-anchor="{anchor}"')
    if italic:
        a.append('font-style="italic"')
    if ls:
        a.append(f'letter-spacing="{ls}"')
    if op:
        a.append(f'fill-opacity="{op}"')
    return f'<text {" ".join(a)} xml:space="preserve">{esc(s)}</text>'


def TS(x, y, parts, size=13, mono=False, anchor=None):
    """Text with coloured runs: parts = [(text, fill, weight_or_None), ...]."""
    runs = "".join(
        f'<tspan fill="{f}"' + (f' font-weight="{w}"' if w else "") + f'>{esc(t)}</tspan>' for t, f, w in parts)
    an = f' text-anchor="{anchor}"' if anchor else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-family="{MONO if mono else SANS}"{an} '
            f'xml:space="preserve">{runs}</text>')


_SEQ = [0]
_MOV = [0]


def ap():
    """Class + style for a one-shot staggered fade-in (the element stays visible afterwards)."""
    n = _SEQ[0]
    _SEQ[0] += 1
    return f'class="ap" style="animation-delay:{min(n * 0.05, 1.0):.2f}s"'


def reset_seq():
    _SEQ[0] = 0
    _MOV[0] = 0


def box3d(x, y, w, h, color, title, sub=None, d=8, ts=15, ss=11, op=1):
    gray = color == C["gray"]
    top = "#FFFFFF" if gray else light(color, .35)
    side = "#C9C3B4" if gray else dark(color, .22)
    edge = "#A39C8C" if gray else dark(color, .12)
    tc = NAVY if gray else "#FFFFFF"
    sc = INK if gray else "#FFFFFF"
    s = f'<g opacity="{op}"><g {ap()}>'
    s += f'<polygon points="{x},{y} {x + d},{y - d} {x + w + d},{y - d} {x + w},{y}" fill="{top}" stroke="{edge}" stroke-width=".6"/>'
    s += f'<polygon points="{x + w},{y} {x + w + d},{y - d} {x + w + d},{y + h - d} {x + w},{y + h}" fill="{side}"/>'
    s += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}" stroke="{edge}" stroke-width=".8"/>'
    if sub:
        s += T(x + w / 2, y + h / 2 - 1, title, ts, tc, "700", "middle")
        s += T(x + w / 2, y + h / 2 + ss + 4, sub, ss, sc, None, "middle", op=".93")
    else:
        s += T(x + w / 2, y + h / 2 + ts * .36, title, ts, tc, "700", "middle")
    return s + "</g></g>"


def cube(x, y, s, color, label, fs=None):
    d = max(4, s // 4)
    fs = fs or (s * .58)
    return (f'<polygon points="{x},{y} {x + d},{y - d} {x + s + d},{y - d} {x + s},{y}" fill="{light(color, .35)}"/>'
            f'<polygon points="{x + s},{y} {x + s + d},{y - d} {x + s + d},{y + s - d} {x + s},{y + s}" fill="{dark(color, .25)}"/>'
            f'<rect x="{x}" y="{y}" width="{s}" height="{s}" fill="{color}"/>'
            + T(x + s / 2, y + s / 2 + fs * .36, label, round(fs, 1), "#FFFFFF", "800", "middle"))


def card(x, y, w, h, color, num, title, lines, tag=None, tsize=15):
    return f'<g {ap()}>' + _card(x, y, w, h, color, num, title, lines, tag, tsize) + "</g>"


def _card(x, y, w, h, color, num, title, lines, tag=None, tsize=15):
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#FFFFFF" stroke="{light(color, .45)}" stroke-width="1.5" filter="url(#lift)"/>'
    s += f'<rect x="{x}" y="{y - 1}" width="{w}" height="6" rx="3" fill="{color}"/>'
    s += cube(x + 14, y + 22, 22, color, str(num), 12 if len(str(num)) < 3 else 10)
    s += T(x + 48, y + 39, title, tsize, NAVY, "700")
    for i, ln in enumerate(lines):
        s += T(x + 16, y + 66 + i * 18, ln, 12.5, INK)
    if tag:
        s += T(x + w - 12, y + h - 11, tag, 11, dark(color, .25), None, "end", mono=True)
    return s


def panel(x, y, w, h, fill, label):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="#B9C3D3" stroke-width="1.3" stroke-dasharray="6 5"/>'
            + T(x + 14, y + 20, label, 12, INK, None, None, italic=True))


def dot(x, y, r=3.6):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{GOLD}" stroke="#FFFFFF" stroke-width="1.2"/>'


def curve(x1, y1, x2, y2, cls="flow", start_dot=True, pid=None, move=True):
    mx = (x1 + x2) / 2
    d = f"M{x1} {y1} C {mx} {y1}, {mx} {y2}, {x2} {y2}"
    idattr = f' id="{pid}"' if pid else ""
    s = f'<path{idattr} class="{cls}" d="{d}"/>' + (dot(x1, y1) if start_dot else "")
    if move:  # a token travels along every connector, staggered so the diagram reads left to right
        k = _MOV[0]
        _MOV[0] += 1
        dist = abs(x2 - x1) + abs(y2 - y1)
        s += mover(d, round(max(1.2, dist / 70), 2), round((k * 0.35) % 2.8, 2), GOLD, 3.4)
    return s, d


def mover(d, dur=2.4, begin=0, color=GOLD, r=4):
    return (f'<circle r="{r}" fill="{color}" stroke="#FFFFFF" stroke-width="1"><animateMotion dur="{dur}s" '
            f'begin="{begin}s" repeatCount="indefinite" path="{d}"/></circle>')


def bigarrow(cx, y):
    p = f"{cx - 14},{y} {cx + 14},{y} {cx + 14},{y + 12} {cx + 30},{y + 12} {cx},{y + 30} {cx - 30},{y + 12} {cx - 14},{y + 12}"
    return f'<polygon points="{p}" fill="#A9B1BD"/>'


def diamond(cx, cy, r, color, lines, fs=11):
    s = f'<polygon points="{cx + 5},{cy - r + 5} {cx + r + 5},{cy + 5} {cx + 5},{cy + r + 5} {cx - r + 5},{cy + 5}" fill="{dark(color, .3)}" opacity=".55"/>'
    s += f'<polygon points="{cx},{cy - r} {cx + r},{cy} {cx},{cy + r} {cx - r},{cy}" fill="{color}" stroke="{dark(color, .15)}"/>'
    y0 = cy - (len(lines) - 1) * (fs + 2) / 2 + fs * .36
    for i, ln in enumerate(lines):
        s += T(cx, y0 + i * (fs + 2), ln, fs, "#FFFFFF", "700", "middle")
    return s


def flag(x, y, text, color=GOLD, pulse=True):
    w = len(text) * 6.6 + 26
    cls = ' class="pulse"' if pulse else ""
    return (f'<g{cls}><rect x="{x}" y="{y}" width="{w}" height="20" rx="5" fill="{light(color, .55)}" stroke="{color}"/>'
            f'<path d="M{x + 9} {y + 5} V{y + 15} M{x + 9} {y + 5} H{x + 16} L{x + 14} {y + 8} L{x + 16} {y + 11} H{x + 9}" fill="{color}" stroke="{dark(color, .25)}" stroke-width="1"/>'
            + T(x + 21, y + 14, text, 11, dark(color, .4), "700") + "</g>")


STYLE = """
  .flow { fill: none; stroke: #2F3B52; stroke-width: 1.6; marker-end: url(#arr); }
  .flowg { fill: none; stroke: #C9A227; stroke-width: 2; marker-end: url(#arrg); }
  .red { fill: none; stroke: #D4567A; stroke-width: 1.7; stroke-dasharray: 5 4; marker-end: url(#arrr); animation: dash 1.1s linear infinite; }
  .gdash { fill: none; stroke: #8E6CC4; stroke-width: 1.4; stroke-dasharray: 4 4; marker-end: url(#arrp); animation: dash 1.4s linear infinite; }
  .pulse { animation: pulse 2.4s ease-in-out infinite; }
  .ap { animation: ap .5s ease-out both; }
  .grow { transform-box: fill-box; transform-origin: left; animation: grow 1.2s ease-out both; }
  .growy { transform-box: fill-box; transform-origin: bottom; animation: grow-y 1.2s ease-out both; }
  .draw { animation: draw 2.2s ease-out both; }
  @keyframes ap { from { transform: translateY(6px); } to { transform: none; } }
  @keyframes grow { from { filter: brightness(1.35); } to { filter: none; } }
  @keyframes grow-y { from { filter: brightness(1.35); } to { filter: none; } }
  @keyframes draw { from { stroke-width: 5; } to { stroke-width: 3; } }
  @keyframes dash { to { stroke-dashoffset: -18; } }
  @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: .6; } }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
"""

DEFS = """
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFEFA"/><stop offset=".55" stop-color="#FCF8EE"/><stop offset="1" stop-color="#F7EFDC"/></linearGradient>
  <linearGradient id="dune" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F3E8CC"/><stop offset="1" stop-color="#EADBB4"/></linearGradient>
  <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#C9A227" stroke-opacity="0.07"/></pattern>
  <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#2F3B52"/></marker>
  <marker id="arrr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#D4567A"/></marker>
  <marker id="arrg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#C9A227"/></marker>
  <marker id="arrp" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#8E6CC4"/></marker>
  <filter id="lift" x="-10%" y="-10%" width="120%" height="135%"><feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#8a6d1f" flood-opacity=".14"/></filter>
"""


def svg(w, h, title, desc, body, bg=True, extra_style=""):
    s = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="t d">'
         f'<title id="t">{esc(title)}</title><desc id="d">{esc(desc)}</desc>'
         f'<defs>{DEFS}</defs><style>{STYLE}{extra_style}</style>')
    if bg:
        s += f'<rect width="{w}" height="{h}" fill="url(#bg)"/><rect width="{w}" height="{h}" fill="url(#grid)"/>'
        s += (f'<path d="M0 {h - 62} C {w * .18:.0f} {h - 98}, {w * .32:.0f} {h - 30}, {w * .5:.0f} {h - 56} '
              f'S {w * .82:.0f} {h - 88}, {w} {h - 52} V{h} H0 Z" fill="url(#dune)" opacity=".55"/>')
        s += (f'<path d="M0 {h - 30} C {w * .25:.0f} {h - 56}, {w * .55:.0f} {h - 8}, {w * .75:.0f} {h - 32} '
              f'S {w * .95:.0f} {h - 42}, {w} {h - 24} V{h} H0 Z" fill="url(#dune)" opacity=".5"/>')
        s += f'<rect width="{w}" height="4" fill="{GOLD}"/>'
    return s + body + "</svg>"


def frame(w, h, eyebrow, title, subtitle, body, desc=None, footer=True):
    head = T(40, 44, eyebrow.upper(), 12.5, GOLDD, "800", ls="3")
    head += T(40, 80, title, 28, NAVY, "800")
    if subtitle:
        head += T(40, 104, subtitle, 14, INK)
    foot = T(w - 24, h - 14, "DR-Intelligence · Shruti Sadgir", 11, GOLDD, None, "end") if footer else ""
    return svg(w, h, f"{eyebrow}: {title}", desc or subtitle or title, head + body + foot)


WRITTEN = []


def save(rel, content):
    p = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    WRITTEN.append(rel.replace("\\", "/"))
    reset_seq()
    print("wrote", rel, len(content))
