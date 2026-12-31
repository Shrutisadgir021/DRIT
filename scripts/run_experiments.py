"""Simulation experiments for the research hypotheses (H1-H5).

Uses the same research engine as the dashboard's Research tab (POST /api/applications/{id}/research)
on a throw-away database seeded with the reference Banking API workload.

Reproducibility: the reference time is fixed to "seeded backup + 60 min", so every run sees the same input; the
response carries a manifest (code hash, environment, seeds, parameters, input hash, results hash).

Output (experiments/): results.json, results.md, manifest.json and one CSV per hypothesis.

Usage:
  python scripts/run_experiments.py                      # default seed blocks
  python scripts/run_experiments.py --seeds 1 100001     # other H4 seed blocks
  python scripts/run_experiments.py --check              # run twice on two fresh databases; fail if results differ
"""
import argparse
import csv
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from dri.config import Settings  # noqa: E402
from dri.main import create_app  # noqa: E402


def to_markdown(res: dict) -> str:
    s = res["summary"]
    md = ["# DR-Intelligence simulation experiments", "", f"_{res['notice']}_", "",
          "## H1: blockers missed by infrastructure-health-only monitoring", "",
          "| Scenario | DR-Intelligence | Infra-only says recoverable | Missed by infra-only |", "|---|---|---|---|"]
    md += [f"| {x['name']} | {x['dri_decision']} | {x['infra_only_says_recoverable']} | {'**yes**' if x['missed_by_infra_only'] else 'no'} |"
           for x in res["H1"]]
    md += ["", f"Infra-only monitoring would approve recovery in **{s['h1_missed_by_infra_only']} of {s['h1_scenarios']}** "
               "scenarios that DR-Intelligence blocks or rejects.", "",
           "## H2: selected strategy cost vs always-full-standby (illustrative pricing)", "",
           "| Scenario | Selected | Selected cost | Full standby cost | Full standby feasible |", "|---|---|---|---|---|"]
    md += [f"| {x['scenario']} | {x['selected'] or 'none'} | {x['selected_cost'] if x['selected_cost'] is not None else '-'} | "
           f"{x['full_standby_cost']} | {x['full_standby_feasible']} |" for x in res["H2"]]
    md += ["", "## H3: change-triggered targeted validation vs full validation", "",
           "| Change | Targeted checks | Full checks | Targeted ms | Full ms | Same blockers | Same decision |", "|---|---|---|---|---|---|---|"]
    md += [f"| {x['change']} | {x['targeted_checks']} | {x['full_checks']} | {x['targeted_ms']} | {x['full_ms']} | "
           f"{x['same_blockers']} | {x['same_decision']} |" for x in res["H3"]]
    md += ["", f"Targeted validation executed **{s['h3_targeted_checks']}** checks vs **{s['h3_full_checks']}** for full validation "
               f"({s['h3_check_reduction_pct']}% fewer) and found the same blockers in **{s['h3_same_blockers']} of {s['h3_changes']}** changes.",
           "", "Timings are in-process milliseconds on a small simulated workload. Check *counts* are the meaningful metric; "
               "time savings matter when checks are expensive (real restores, cloud API calls)."]
    if "H2b" in res:
        md += ["", "## H2b: parametric strategy search vs three fixed strategies", "",
               f"Over {s['h2b_policies']} policies (max RTO x budget): the parametric search found a feasible plan for "
               f"**{s['h2b_parametric_feasible']}**, the fixed strategies for **{s['h2b_fixed_feasible']}** "
               f"(**{s['h2b_only_parametric_feasible']}** feasible only with the search). Where both were feasible the search was cheaper "
               f"in **{s['h2b_cheaper_count']} of {s.get('h2b_both_feasible', '?')}** policies, by **{s['h2b_avg_saving_when_both_feasible']}** per month on average "
               "(linear interpolation between anchors).", "", f"Definition: {s.get('h2b_definition', '')}", "",
               f"Under the **conservative** model (no improvement until the next anchor) the search is cheaper in "
               f"**{s['h2b_cheaper_count_conservative']} of {s.get('h2b_both_feasible_conservative', '?')}** policies (average saving **{s['h2b_avg_saving_conservative']}**) and is the only "
               f"feasible option in **{s['h2b_only_parametric_feasible_conservative']}**. The saving attributable to the interpolation "
               "assumption is the difference between the two. Both columns use one cost, RPO and risk model "
               f"({res['H2b']['comparison_basis']}).", "",
               "| Max RTO | Budget | Parametric (linear) | Cost | Parametric (conservative) | Cost | Best fixed | Cost |",
               "|---|---|---|---|---|---|---|---|"]
        md += [f"| {x['max_rto_min']} | {x['budget']} | {x['parametric'] or 'infeasible'} | {x['parametric_cost'] if x['parametric_cost'] is not None else '-'} | "
               f"{x['conservative'] or 'infeasible'} | {x['conservative_cost'] if x['conservative_cost'] is not None else '-'} | "
               f"{x['fixed'] or 'infeasible'} | {x['fixed_cost'] if x['fixed_cost'] is not None else '-'} |" for x in res["H2b"]["policies"]]
    if "H4" in res:
        a, b = res["H4"]["uncalibrated"], res["H4"]["calibrated"]
        h4 = res["H4"]
        pb, imp = h4["per_block"], h4["paired_improvement"]
        md += ["", "## H4: digital-twin prediction accuracy (prediction vs sandbox rehearsal)", "",
               f"{h4['cases']} cases (no failure x8, every scenario, every hidden fault, 4 compound cases), grouped "
               f"{h4['folds']}-fold cross-validation, repeated over {len(h4['seed_blocks'])} seed blocks {h4['seed_blocks']}. "
               "Each calibrated prediction uses history learned only from the other folds and is rehearsed with new seeds. "
               f"Ground truth: {h4['ground_truth']}", "",
               "| Metric (pooled over seed blocks) | Uncalibrated | Calibrated (cross-validated) |", "|---|---|---|",
               f"| Decision accuracy | {a['accuracy']} | {b['accuracy']} |",
               f"| Brier score of P(success) (lower is better; baseline {b['brier_baseline']}) | {a['brier']} | {b['brier']} |",
               f"| Actual RTO inside conformal 80% interval | - | {b['conformal_coverage']} (n={b['conformal_samples']}) |",
               f"| Confusion TP/FP/TN/FN | {a['confusion']['TP']}/{a['confusion']['FP']}/{a['confusion']['TN']}/{a['confusion']['FN']} | "
               f"{b['confusion']['TP']}/{b['confusion']['FP']}/{b['confusion']['TN']}/{b['confusion']['FN']} |",
               f"| RTO MAE (min) | {a['rto_mae_min']} (95% CI {a['rto_mae_ci95']}) | {b['rto_mae_min']} (95% CI {b['rto_mae_ci95']}) |",
               f"| RTO bias (min) | {a['rto_bias_min']} | {b['rto_bias_min']} |",
               f"| Actual RTO inside predicted 80% interval | {a['interval_coverage']} | {b['interval_coverage']} |",
               f"| RPO MAE (min) | {a['rpo_mae_min']} | {b['rpo_mae_min']} |", "",
               f"Paired RTO error reduction per case (uncalibrated − calibrated |error|): mean **{imp['mean_abs_error_reduction_min']}** min, "
               f"95% bootstrap CI {imp['ci95']}, improved in {imp['share_improved']} of {imp['n']} pairs.", "",
               "Spread across seed blocks (min / mean / max):", ""]
        for k, v in pb.items():
            if v["calibrated"]:
                u, c = v["uncalibrated"], v["calibrated"]
                md.append(f"- {k}: uncalibrated {u['min'] if u else '-'} / {u['mean'] if u else '-'} / {u['max'] if u else '-'}; "
                          f"calibrated {c['min']} / {c['mean']} / {c['max']}")
        u = h4.get("unseen_fault_types")
        if u:
            ua = u["accuracy"]
            md += ["", f"**Unseen fault types** ({u['design']}): decision accuracy {ua['accuracy']}, Brier {ua['brier']}, "
                       f"false positives {ua['confusion']['FP']} of {ua['runs']} runs. Hidden faults are by definition invisible to "
                       "monitoring, so the twin can only express them as uncertainty (P(unseen failure)), not predict them."]
        if h4.get("calibration_curve"):
            md += ["", "Calibration curve of P(success) (cross-validated runs):", "", "| Bin | n | Mean predicted | Observed rate |",
                   "|---|---|---|---|"]
            md += [f"| {b['bin']} | {b['n']} | {b['mean_predicted']} | {b['observed_rate']} |" for b in h4["calibration_curve"]]
        md += ["", f"Scope: {h4.get('scope', '')}", ""]
        md += ["", "Wrong predictions after calibration (first seed block):", ""]
        md += [f"- {x['case']}: {x['outcome']} ({x['why_prediction_failed']})" for x in res["H4"]["runs_calibrated"] if x["outcome"] in ("FP", "FN")] or ["- none"]
    if "H5" in res:
        md += ["", "## H5: backup faults detected by checksum vs restore test", "",
               f"{s['h5_faults']} faulty backups: checksum verification detected **{s['h5_detected_by_checksum']}**, the restore test "
               f"detected **{s['h5_detected_by_restore_test']}**; false alarms: {s['h5_false_alarms']}.", "",
               "| Dump | Fault | Checksum valid | Restore test valid | Failed data checks |", "|---|---|---|---|---|"]
        md += [f"| {x['dump']} | {x['fault']} | {x['checksum_says_valid']} | {x['restore_test_says_valid']} | {', '.join(x['failed_checks']) or '-'} |"
               for x in res["H5"]["rows"]]
    me = res.get("measured") or {}
    if me.get("available"):
        md += ["", "## Measured on this machine (not simulated)", "",
               f"Restore test of the demo backup, {me['runs']} repetitions on {me['engine']} ({me['valid_runs']} valid, "
               f"{me['rows']} rows). {me['note']}", "", "| Phase | Mean ms | Median ms | p90 ms | 95% CI of mean |", "|---|---|---|---|---|"]
        for k in ("create_ms", "restore_ms", "verify_ms", "transactions_ms", "drop_ms", "total_ms"):
            if me.get(k):
                v = me[k]
                md.append(f"| {k[:-3]} | {v['mean']} | {v['median']} | {v['p90']} | {v['ci95_mean']} |")
        md += ["", "These numbers vary between runs and machines and are excluded from results_sha256."]
    if "manifest" in res:
        m = res["manifest"]
        md += ["", "## Reproducibility manifest", "",
               f"- code sha256 `{m['code']['sha256']}` ({m['code']['files']} files, {m['code']['scope']})",
               f"- python {m['environment']['python']}; packages {m['environment']['packages']}",
               f"- database {m['environment'].get('database')}; dependencies pinned in backend/requirements.lock",
               f"- status: {m.get('status', '')}",
               f"- reference time {m['reference_time']}; input sha256 `{m['input_sha256']}`",
               f"- seeds {m['seeds']}", f"- parameters {m['parameters']}",
               f"- results sha256 `{m['results_sha256']}` (excluding {', '.join(m['volatile_fields_excluded'])})"]
    md += ["", "All results come from a simulated environment with a synthetic ground truth (simulated clock, hidden faults). "
               "They show how the methods behave, not real AWS/Azure performance."]
    return "\n".join(md) + "\n"


def run_once(seeds: list[int] | None, restore_engine: str = "auto") -> dict:
    """Fresh throw-away database, demo seed, fixed reference time. The restore engine only affects the separately
    reported 'measured' block (PostgreSQL scratch databases if DRI_RESTORE_PG_URL is set, otherwise SQLite)."""
    tmp = Path(tempfile.mkdtemp(prefix="dri-exp-"))
    c = TestClient(create_app(Settings(data_dir=tmp, frontend_dist=tmp / "none", seed_demo=True, database_url=None,
                                       restore_engine=restore_engine)))
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    app = c.get("/api/applications/1", headers=h).json()
    rp = next(x for x in app["components"] if x["key"] == "database")["backups"][0]["recovery_point"]
    ref = datetime.fromisoformat(rp.replace("Z", "")) + timedelta(minutes=60)
    body = {"reference_time": ref.isoformat()}
    if seeds:
        body["h4_seed_blocks"] = seeds
    r = c.post("/api/applications/1/research", json=body, headers=h)
    r.raise_for_status()
    return r.json()


def diff_paths(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                yield f"{path}/{k} (missing in one run)"
            else:
                yield from diff_paths(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield f"{path} (length {len(a)} vs {len(b)})"
        for i, (x, y) in enumerate(zip(a, b)):
            yield from diff_paths(x, y, f"{path}[{i}]")
    elif a != b:
        yield f"{path}: {str(a)[:80]!r} vs {str(b)[:80]!r}"


def write_csv(path: Path, rows: list[dict]):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in r.items()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", help="H4 seed blocks")
    ap.add_argument("--check", action="store_true", help="run twice on fresh databases and compare result hashes")
    ap.add_argument("--restore-engine", default="auto", choices=["auto", "postgres", "sqlite"],
                    help="engine for the measured restore timings (auto: PostgreSQL if DRI_RESTORE_PG_URL is set)")
    a = ap.parse_args()
    res = run_once(a.seeds, a.restore_engine)
    out = ROOT / "experiments"
    out.mkdir(exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=2))
    (out / "manifest.json").write_text(json.dumps(res["manifest"], indent=2))
    write_csv(out / "h1.csv", res["H1"])
    write_csv(out / "h2.csv", res["H2"])
    write_csv(out / "h2b.csv", res["H2b"]["policies"])
    write_csv(out / "h3.csv", res["H3"])
    write_csv(out / "h4_runs.csv", [{"phase": "uncalibrated", **x} for x in res["H4"]["runs_uncalibrated"]]
              + [{"phase": "calibrated (cross-validated)", **x} for x in res["H4"]["runs_calibrated"]])
    write_csv(out / "h5.csv", res["H5"]["rows"])
    write_csv(out / "h4_calibration_curve.csv", res["H4"].get("calibration_curve") or [])
    write_csv(out / "h4_unseen_faults.csv", (res["H4"].get("unseen_fault_types") or {}).get("runs") or [])
    me = res.get("measured") or {}
    write_csv(out / "measured_restore.csv", [{"phase": k, **me[k]} for k in ("create_ms", "restore_ms", "verify_ms",
                                                                            "transactions_ms", "drop_ms", "total_ms") if me.get(k)])
    md = to_markdown(res)
    (out / "results.md").write_text(md, encoding="utf-8")
    print(md)
    m = res["manifest"]
    print(f"results_sha256 {m['results_sha256']}  input_sha256 {m['input_sha256']}  code {m['code']['sha256'][:16]}")
    if a.check:
        from dri.engine.research import hashable_results
        res2 = run_once(a.seeds, a.restore_engine)
        same = res2["manifest"]["results_sha256"] == m["results_sha256"]
        same_in = res2["manifest"]["input_sha256"] == m["input_sha256"]
        diffs = list(diff_paths(hashable_results(res), hashable_results(res2)))
        for p in diffs[:20]:
            print("  differs:", p)
        print(f"REPRODUCIBILITY CHECK: second run on a fresh database -> input {'identical' if same_in else 'DIFFERENT'}, "
              f"results {'identical' if same else 'DIFFERENT'} ({res2['manifest']['results_sha256']})")
        (out / "reproducibility_check.json").write_text(json.dumps(
            {"run1": m["results_sha256"], "run2": res2["manifest"]["results_sha256"], "identical": same,
             "input_identical": same_in, "differing_paths": diffs[:50],
             "method": "two runs, each on a freshly seeded throw-away database, same code, seeds and relative reference time"},
            indent=2))
        if not same:
            sys.exit(1)


if __name__ == "__main__":
    main()
