"""Figure for the real (measured, not simulated) experiments in experiments/real/.

Numbers are copied from experiments/real/results.md (R1: 10 crash trials, R2: 5 trials per fault,
R3: 3 restores per size). Update them here if that experiment is re-run.
"""
from lib import C, GOLDD, INK, NAVY, T, ap, dark, frame, light, reset_seq, save

R1 = [("failure detection", 3.466, C["pink"]), ("promotion", 0.163, C["teal"]), ("reconnect + first commit", 0.307, C["blue"])]
R1_TOTAL = 3.940
R2 = [("crash (no network fault)", 3.940, "0"), ("delay 100 ms, replica egress", 4.266, "0"),
      ("delay 100 ms, both directions", 4.263, "30"), ("loss 5 %, replica egress", 3.874, "0"),
      ("loss 5 %, both directions", 3.974, "0"), ("pause (hang) of primary", 3.902, "0")]
MODEL = [("replica promotion", "60 s", "0.163 s", "model 369x slower"),
         ("restore throughput", "34.1 MiB/s", "90.5 MiB/s", "same order of magnitude"),
         ("100 ms latency on lag", "+30 s", "+0.1 s", "model 300x larger"),
         ("failure detection", "not modelled", "3.47 s", "88 % of measured RTO")]


def real_failover():
    reset_seq()
    b = ""
    x0, y0, scale = 40, 150, 150.0  # px per second
    b += T(x0, y0 - 14, "R1 · crash of the primary → first commit on the promoted replica (median of 10 trials)", 13, NAVY, "700")
    x = x0
    for label, v, col in R1:
        w = v * scale
        b += f'<g {ap()}><rect class="grow" x="{x:.1f}" y="{y0}" width="{w:.1f}" height="34" fill="{col}"/></g>'
        if w > 90:
            b += T(x + w / 2, y0 + 22, f"{label} {v:.3f} s", 12, "#FFFFFF", "700", "middle")
        x += w
    b += T(x + 10, y0 + 22, f"RTO_db {R1_TOTAL:.2f} s", 14, NAVY, "800")
    b += T(x0 + R1[0][1] * scale + 4, y0 + 52, "promotion 0.163 s · reconnect 0.307 s", 11.5, INK, None)
    b += T(x0, y0 + 72, "RPO: 0 acknowledged commits lost (median), at most 1", 12, INK)

    y = y0 + 110
    b += T(x0, y, "R2 · the same failover under injected faults (median of 5 trials; tc netem, docker pause)", 13, NAVY, "700")
    for i, (label, v, rpo) in enumerate(R2):
        yy = y + 18 + i * 28
        w = v * 100.0  # smaller scale than R1 so the labels end before the right-hand cards
        col = C["orange"] if rpo != "0" else light(C["blue"], .15)
        b += T(x0, yy + 15, label, 12, INK)
        b += f'<g {ap()}><rect class="grow" x="{x0 + 200}" y="{yy}" width="{w:.1f}" height="20" rx="3" fill="{col}"/></g>'
        b += T(x0 + 208 + w, yy + 15, f"{v:.2f} s · RPO {rpo} tx", 12, NAVY, "700")

    mx, my = 860, 136
    b += T(mx, my, "Model vs measured", 14, NAVY, "800")
    for i, (what, model, meas, note) in enumerate(MODEL):
        yy = my + 16 + i * 66
        b += (f'<g {ap()}><rect x="{mx}" y="{yy}" width="380" height="56" rx="6" fill="#FFFFFF" '
              f'stroke="{light(C["purple"], .45)}" stroke-width="1.4" filter="url(#lift)"/>'
              + T(mx + 14, yy + 21, what, 13, NAVY, "700")
              + T(mx + 14, yy + 42, f"model {model}  →  measured {meas}", 12, INK, None, mono=True)
              + T(mx + 366, yy + 21, note, 11, dark(C["purple"], .2), None, "end") + "</g>")

    b += T(40, 520, "MEASURED on one Windows 11 PC, Docker Desktop, PostgreSQL 16 primary + streaming replica in local containers. "
                    "Not a cloud: cross-region numbers will be larger.", 11.5, GOLDD, "700")
    save("sections/27-real-failover.svg",
         frame(1280, 560, "Real measurements", "A real PostgreSQL failover, measured",
               "experiments/real/: 10 crash trials, 25 trials under 5 injected faults, restores of 112 MiB and 995 MiB",
               b, desc="Measured failover time split into detection, promotion and reconnect; failover time under faults; model versus measured values"))
