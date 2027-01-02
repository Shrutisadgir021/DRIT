"""Regenerate every SVG figure used by the README.

    python tools/make_figures.py            # write docs/images/
    python tools/make_figures.py --check    # regenerate into a temp folder and fail if docs/images/ differs

The figures are drawn by the modules in tools/figures/. Numbers come from the project itself:
experiments/results.md, the v3.2.0 verification run, and tools/figures/data/*.json, which are
captured from the running stack (GET /api/applications/1/graph and one POST .../simulations per
scenario). Re-capture those two files after changing the scenarios or the reference application.

Standard library only; the output is deterministic.
"""
from __future__ import annotations

import argparse
import filecmp
import os
import sys
import tempfile
import xml.dom.minidom
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIG = Path(__file__).resolve().parent / "figures"
DOCS = ROOT / "docs" / "images"


def build(out: Path) -> list[str]:
    os.environ["OUT"] = str(out)
    sys.path.insert(0, str(FIG))
    import lib  # noqa: E402  (OUT must be set before import)
    lib.OUT = str(out)
    import header, hero, measured, scenarios, sections_a, sections_b, sections_c, sections_d, sections_e  # noqa: E401,E402
    header.wordmark(); header.works_with(); header.cards(); header.terminal(); header.growth()
    hero.hero(); hero.architecture()
    sections_a.objective(); sections_a.principles(); sections_a.how_it_works(); sections_a.whats_new(); sections_a.dashboard()
    sections_b.state_machine(); sections_b.reconciliation(); sections_b.restore_test()
    sections_c.optimizer(); sections_c.twin(); sections_c.research(); sections_c.scenarios()
    sections_d.get_started(); sections_d.targeted_checks(); sections_d.scenario_cards(); sections_d.failover_sequence()
    for fn in ("twin_pipeline", "change_path", "validation_pipeline", "safety_layers", "failover_life",
               "rest_api", "developers", "roadmap", "layout", "author"):
        getattr(sections_e, fn)()
    scenarios.main()
    measured.real_failover()
    for rel in lib.WRITTEN:
        xml.dom.minidom.parse(str(out / rel))  # every figure must be well-formed XML
    return list(lib.WRITTEN)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="fail if docs/images/ is out of date")
    args = ap.parse_args()
    if not args.check:
        written = build(DOCS)
        print(f"wrote {len(written)} figures to {DOCS.relative_to(ROOT)}")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        written = build(Path(tmp))
        stale = [r for r in written if not (DOCS / r).is_file() or not filecmp.cmp(Path(tmp) / r, DOCS / r, shallow=False)]
    if stale:
        print("figures out of date (run: python tools/make_figures.py):")
        for r in stale:
            print("  docs/images/" + r)
        return 1
    print(f"all {len(written)} figures match docs/images/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
