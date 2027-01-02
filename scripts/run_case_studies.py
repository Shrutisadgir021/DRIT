"""Case studies: what DRIT would have reported before and during three public outages.

Models (experiments/case_studies/{gitlab_2017,facebook_2021,atlassian_2022}.json) are built only from the companies'
public postmortems; every value carries provenance (source + quote, or an explicit assumption). Each application is
registered in a private in-memory database with the normal registration code path (as H7 does, see
dri/experiment_apps.py), never in the running stack's database. Each time point is a set of DRIT state changes
(existing simulator scenarios, attribute changes, recovery points, strategy parameters) followed by a full validation.

Output (experiments/case_studies/): results.md, results.json, case_studies_time_points.csv.
The results hash covers everything except the manifest; there are no wall-clock fields.

Usage:
  python scripts/run_case_studies.py            # run and write the outputs
  python scripts/run_case_studies.py --check    # also rerun on a fresh database and fail if the results hash differs

Exit status 1 if a comparison row's expected value no longer matches what DRIT computes, or if --check differs.
"""
import argparse
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from dri.case_studies import CASE_DIR, hashable, run_all, strategy_verdict  # noqa: E402
from dri.engine.util import sha256_hex  # noqa: E402

CSV_NAME = "case_studies_time_points.csv"


def run_once() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="dri-cases-"))
    try:
        res = run_all(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    res["manifest"] = {"results_sha256": sha256_hex(hashable(res)), "input_sha256": res["input_sha256"],
                       "definitions": {c["file"]: c["definition_sha256"] for c in res["cases"]},
                       "method": "private in-memory SQLite database per application (registry.register_application + "
                                 "services.load_state), full validation per time point; hash excludes this manifest"}
    return res


# ---------------------------------------------------------------------------- markdown


def cell(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", "<br>")


def fmt_min(x) -> str:
    return "unbounded" if x is None else f"{x:g} min"


def readiness_txt(o: dict) -> str:
    r = o["readiness"]
    return f"{r['score']:g} {r['status']} ({'approved' if r['approved'] else 'not approved'})"


def decision_txt(o: dict) -> str:
    if o["selected_strategy"]:
        return f"**{o['decision']}** via {o['selected_strategy']}"
    return f"**{o['decision']}**"


def checks_txt(o: dict) -> str:
    rows = []
    for c in o["checks"]:
        if c["status"] == "pass":
            continue
        scope = "all strategies" if c["scope"] == "all" else ", ".join(c["scope"])
        kind = "mandatory" if c["mandatory"] else "advisory"
        rows.append(f"`{c['check_id']}` {c['status'].upper()} ({kind}; {scope}): {c['message']}")
    return "<br>".join(cell(r) for r in rows) or "none (all checks pass)"


def strategies_txt(o: dict) -> str:
    rows = [f"{s['name']}: RTO {fmt_min(s['predicted_rto_min'])}, RPO {fmt_min(s['predicted_rpo_min'])}, {strategy_verdict(s)}"
            for s in o["strategies"]]
    return "<br>".join(cell(r) for r in rows)


def case_markdown(c: dict) -> list[str]:
    md = [f"## {c['title']}", "", f"Source: <{c['sources'][0]}>  ",
          f"Definition: `experiments/case_studies/{c['file']}` (sha256 `{c['definition_sha256'][:16]}`); registered as "
          f"\"{c['application_name']}\".", "", "Model notes:", ""]
    md += [f"- {n}" for n in c["notes"]]
    md += ["", "### Time points: what DRIT reports after a full validation", "",
           "| Time point | State changes from the previous point | Readiness | Decision | Failing / warning checks | "
           "Strategies: predicted RTO / RPO |", "|---|---|---|---|---|---|"]
    for p in c["time_points"]:
        o = p["outcome"]
        base = f" (from {p['based_on']})" if p["based_on"] else ""
        head = f"**{p['id']}** [{p['role']}]<br>{cell(p['at'])}<br>{cell(p['label'])}"
        empty = "no change to DRIT's inputs" if p["based_on"] else "none: the registered T0 state"
        muts = "<br>".join(cell(m) for m in p["mutations"]) or empty
        md.append(f"| {head} | {cell(base.strip())} {muts} | {cell(readiness_txt(o))} | {decision_txt(o)} | {checks_txt(o)} | "
                  f"{strategies_txt(o)} |")
    prim = [f"{p['id']}: primary {p['outcome']['primary_impact']['application_availability']}, recovery site "
            f"{p['outcome']['recovery_impact']['application_availability']}" for p in c["time_points"]]
    md += ["", "Service availability per site from DRIT's dependency graph (component status, reachability and network only; "
           "replication and backups are judged by the checks above): " + "; ".join(prim) + ".", ""]
    md += ["### Postmortem vs DRIT", "",
           "| Question | What the postmortem reports | What DRIT would have reported | Verdict | Depends on an assumption? |",
           "|---|---|---|---|---|"]
    for r in c["comparison"]:
        md.append(f"| {cell(r['question'])} | {cell(r['postmortem'])} | {'<br>'.join(cell(x) for x in r['drit'])} | "
                  f"{cell(r['verdict'])} | {cell(r['assumption_note'])} |")
    md += ["", "### Gaps: documented failure factors without a (full) DRIT check", "",
           "| Documented factor | Covered today? | What DRIT has / lacks | Check that would be needed |", "|---|---|---|---|"]
    for g in c["gaps"]:
        md.append(f"| {cell(g['factor'])} | {g['coverage']} | {cell(g['coverage_detail'])} | {cell(g['needed_check'])} |")
    md += ["", "### Assumptions in this model", ""]
    md += [f"- `{a['what']}`: {a['assumption']}" for a in c["assumptions"]]
    return md + [""]


def to_markdown(res: dict) -> str:
    m = res["manifest"]
    md = ["# Case studies: DRIT on three public outages", "",
          f"> {res['notice']}", "",
          "Method: see [README.md](README.md). Each application is registered in a private in-memory database with the "
          "normal registration code path; each time point applies DRIT state changes (existing simulator scenarios, "
          "attribute changes, recovery points, strategy parameters) to the previous point and runs a full validation "
          "(checks, readiness, strategy optimizer, decision). Variant rows (-B) change only what is registered in DRIT; "
          "sensitivity rows change one modelling input. Every DRIT statement in the comparison tables is generated from "
          "the results and checked against the expected value written in the definition.", ""]
    if res["expectation_mismatches"]:
        md += ["**Expectation mismatches (the narrative no longer matches DRIT's output):**", ""]
        md += [f"- {x}" for x in res["expectation_mismatches"]] + [""]
    for c in res["cases"]:
        md += case_markdown(c)
    md += ["## Consolidated gaps (roadmap candidates; no check was added in this work)", "",
           "| Theme | Cases | Covered today? | Checks that would be needed |", "|---|---|---|---|"]
    for g in res["consolidated_gaps"]:
        md.append(f"| {g['theme']} | {', '.join(g['cases'])} | {g['coverage']} | "
                  f"{'<br>'.join(cell(x) for x in g['needed_checks'])} |")
    md += ["", "## DRIT defaults in effect", "",
           "Values a definition does not set take DRIT's registration defaults. They are assumptions of the tool, not facts "
           "from the postmortems:", "", "```json", json.dumps(res["drit_defaults"], indent=2), "```", "",
           "## Reproducibility", "",
           f"- results sha256 `{m['results_sha256']}` (everything in results.json except the manifest)",
           f"- input sha256 `{m['input_sha256']}` (the three definition files)",
           "- " + "; ".join(f"`{k}` `{v[:16]}`" for k, v in m["definitions"].items()),
           "- rerun: `python scripts/run_case_studies.py --check` (second run on a fresh database must give the same hash)", ""]
    return "\n".join(md)


def csv_rows(res: dict) -> list[dict]:
    out = []
    for c in res["cases"]:
        for p in c["time_points"]:
            o = p["outcome"]
            out.append({
                "case": c["id"], "time_point": p["id"], "role": p["role"], "based_on": p["based_on"] or "", "at": p["at"],
                "label": p["label"], "readiness_score": o["readiness"]["score"], "readiness_status": o["readiness"]["status"],
                "approved": o["readiness"]["approved"], "decision": o["decision"], "selected_strategy": o["selected_strategy"] or "",
                "failed_checks": ";".join(x["check_id"] for x in o["checks"] if x["status"] == "fail"),
                "warning_checks": ";".join(x["check_id"] for x in o["checks"] if x["status"] == "warn"),
                **{f"{s['type']}_rto_min": s["predicted_rto_min"] for s in o["strategies"]},
                **{f"{s['type']}_rpo_min": ("unbounded" if s["rpo_unbounded"] else s["predicted_rpo_min"]) for s in o["strategies"]},
                **{f"{s['type']}_feasible": s["feasible"] for s in o["strategies"]},
                "primary_availability": o["primary_impact"]["application_availability"],
                "recovery_availability": o["recovery_impact"]["application_availability"],
                "outcome_sha256": p["outcome_sha256"]})
    return out


def write_csv(path: Path, rows: list[dict]):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="rerun on a fresh database and compare the results hash")
    ap.add_argument("--out", type=Path, default=CASE_DIR, help="output directory (default experiments/case_studies)")
    a = ap.parse_args()
    res = run_once()
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "results.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    (a.out / "results.md").write_text(to_markdown(res), encoding="utf-8")
    write_csv(a.out / CSV_NAME, csv_rows(res))
    m = res["manifest"]
    for c in res["cases"]:
        for p in c["time_points"]:
            o = p["outcome"]
            print(f"{c['id']:15} {p['id']:18} readiness {o['readiness']['score']:5g} {o['readiness']['status']:20} "
                  f"{o['decision']:21} {o['selected_strategy'] or '-'}")
    for x in res["expectation_mismatches"]:
        print("EXPECTATION MISMATCH:", x)
    print(f"results_sha256 {m['results_sha256']}  input_sha256 {m['input_sha256']}")
    ok = not res["expectation_mismatches"]
    if a.check:
        res2 = run_once()
        same = res2["manifest"]["results_sha256"] == m["results_sha256"]
        print(f"REPRODUCIBILITY CHECK: second run on a fresh database -> results "
              f"{'identical' if same else 'DIFFERENT'} ({res2['manifest']['results_sha256']})")
        ok = ok and same
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
