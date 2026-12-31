import React, { useState } from "react";
import { Download, FlaskConical, Play } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Decision, Empty, Stat, downloadJson, fmt, useAction } from "../ui.jsx";

const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 1000) / 10}%`);

function H2b({ r, cur }) {
  const s = r.summary;
  return (
    <Card title="H2b: parametric search vs three fixed strategies, over 28 policies" icon={FlaskConical}
      subtitle={`Same cost, RPO and risk model for all candidates. Linear interpolation: cheaper in ${s.h2b_cheaper_count} policies (avg ${fmt(s.h2b_avg_saving_when_both_feasible)} ${cur}/month), only feasible option in ${s.h2b_only_parametric_feasible}. Conservative interpolation: cheaper in ${s.h2b_cheaper_count_conservative ?? "–"} (avg ${fmt(s.h2b_avg_saving_conservative)}), only feasible in ${s.h2b_only_parametric_feasible_conservative ?? "–"}.`} pad={false}>
      <table>
        <thead><tr><th>Max RTO</th><th>Budget</th><th>Parametric (linear)</th><th>Cost</th><th>Conservative</th><th>Cost</th><th>Best fixed</th><th>Cost</th><th>Saving</th></tr></thead>
        <tbody>{r.policies.map((x) => (
          <tr key={`${x.max_rto_min}-${x.budget}`} className={x.only_parametric_feasible ? "selected" : ""}>
            <td>{x.max_rto_min} min</td><td>{x.budget}</td><td className="small">{x.parametric || <span className="muted">infeasible</span>}</td><td>{fmt(x.parametric_cost)}</td>
            <td className="small">{x.conservative || <span className="muted">infeasible</span>}</td><td>{fmt(x.conservative_cost)}</td>
            <td className="small">{x.fixed || <span className="muted">infeasible</span>}</td><td>{fmt(x.fixed_cost)}</td>
            <td>{x.only_parametric_feasible ? <Badge kind="ok">only parametric</Badge> : <>{fmt(x.saving)}{x.saving_conservative !== null && x.saving_conservative !== undefined && <div className="muted small">cons. {fmt(x.saving_conservative)}</div>}</>}</td>
          </tr>
        ))}</tbody>
      </table>
    </Card>
  );
}

function H4({ r }) {
  const a = r.uncalibrated, b = r.calibrated;
  const imp = r.paired_improvement;
  const rows = [["Decision accuracy", pct(a.accuracy), pct(b.accuracy)],
    ["Brier score of P(success) (lower is better)", fmt(a.brier, 3), fmt(b.brier, 3)],
    ["Actual RTO inside conformal 80% interval", "–", pct(b.conformal_coverage)],
    ["False positives (predicted success, failed)", a.confusion.FP, b.confusion.FP],
    ["False negatives", a.confusion.FN, b.confusion.FN], ["RTO mean absolute error", `${fmt(a.rto_mae_min)} min`, `${fmt(b.rto_mae_min)} min`],
    ["RTO bias (actual − predicted)", `${fmt(a.rto_bias_min)} min`, `${fmt(b.rto_bias_min)} min`],
    ["Actual RTO inside predicted 80% interval", pct(a.interval_coverage), pct(b.interval_coverage)], ["RPO mean absolute error", `${fmt(a.rpo_mae_min)} min`, `${fmt(b.rpo_mae_min)} min`]];
  const wrong = r.runs_calibrated.filter((x) => x.outcome === "FP" || x.outcome === "FN");
  return (
    <div className="grid2">
      <Card title={`H4: digital-twin prediction vs sandbox rehearsal (${r.cases} cases)`} icon={FlaskConical}
        subtitle={`Grouped ${r.folds}-fold cross-validation over ${r.seed_blocks?.length ?? 1} seed blocks: every calibrated prediction uses history from the other folds only and new simulated-clock seeds.`}>
        <table>
          <thead><tr><th>Metric (pooled)</th><th>Uncalibrated</th><th>Calibrated (CV)</th></tr></thead>
          <tbody>{rows.map(([k, x, y]) => <tr key={k}><td>{k}</td><td>{x}</td><td><b>{y}</b></td></tr>)}</tbody>
        </table>
        {imp && <p className="small">Paired RTO error reduction: <b>{fmt(imp.mean_abs_error_reduction_min, 3)} min</b>
          {imp.ci95 && <> (95% CI {imp.ci95[0]}–{imp.ci95[1]})</>}, better in {pct(imp.share_improved)} of {imp.n} case×seed pairs.</p>}
        {r.per_block?.rto_mae_min?.calibrated && <p className="muted small">Calibrated RTO MAE across seed blocks: {r.per_block.rto_mae_min.calibrated.min}–{r.per_block.rto_mae_min.calibrated.max} min
          (uncalibrated {r.per_block.rto_mae_min.uncalibrated?.min}–{r.per_block.rto_mae_min.uncalibrated?.max}).</p>}
        {r.ground_truth && <p className="muted small">Ground truth: {r.ground_truth}</p>}
      </Card>
      <Card title="H4: where the twin was wrong" icon={FlaskConical} subtitle="Wrong predictions after calibration" pad={false}>
        {wrong.length === 0 ? <div className="card-body muted">None.</div> : (
          <table>
            <thead><tr><th>Case</th><th>Outcome</th><th>Why</th></tr></thead>
            <tbody>{wrong.map((x, i) => <tr key={i}><td className="small">{x.case}</td><td><Badge kind="bad">{x.outcome}</Badge></td><td className="small">{x.why_prediction_failed}</td></tr>)}</tbody>
          </table>
        )}
        {wrong.length > 0 && wrong.every((x) => x.case.includes("hidden")) && (
          <div className="card-body muted small">Every wrong prediction involves a hidden fault that monitoring does not report. The twin is only as good as what it can observe.</div>
        )}
      </Card>
    </div>
  );
}

function H5({ r }) {
  const s = r.summary;
  return (
    <Card title="H5: backup faults caught by checksum vs by restore test" icon={FlaskConical}
      subtitle={`${s.h5_faults} faulty backups: checksum caught ${s.h5_detected_by_checksum}, restore test caught ${s.h5_detected_by_restore_test}; ${s.h5_false_alarms} false alarm(s).`} pad={false}>
      <table>
        <thead><tr><th>Dump</th><th>Fault</th><th>Checksum says</th><th>Restore test says</th><th>Failed data checks</th></tr></thead>
        <tbody>{r.rows.map((x, i) => (
          <tr key={i} className={x.faulty && x.checksum_says_valid && !x.restore_test_says_valid ? "selected" : ""}>
            <td className="small">{x.dump}</td><td className="small">{x.fault}</td>
            <td><Badge kind={x.checksum_says_valid ? (x.faulty ? "warn" : "ok") : "bad"}>{x.checksum_says_valid ? "valid" : "invalid"}</Badge></td>
            <td><Badge kind={x.restore_test_says_valid ? (x.faulty ? "warn" : "ok") : "bad"}>{x.restore_test_says_valid ? "valid" : "invalid"}</Badge></td>
            <td className="mono small">{x.failed_checks.join(", ") || "–"}</td>
          </tr>
        ))}</tbody>
      </table>
      <div className="card-body muted small">Orange = a faulty backup was accepted. Legacy dumps without a source manifest can still be restored and transaction-tested, but silent damage to their content cannot be detected.</div>
    </Card>
  );
}

export default function Research({ app, session }) {
  const act = useAction();
  const [res, setRes] = useState(null);
  const s = res?.summary;
  const runIt = async () => {
    const r = await act(() => api.post(`/applications/${app.id}/research`), "Evaluation complete");
    if (r) setRes(r);
  };
  return (
    <>
      <Card title="Research evaluation (hypotheses H1–H5)" icon={FlaskConical} subtitle="Runs every failure scenario and change type on an isolated copy of this application. Nothing is saved or changed."
        actions={<>
          {res && <Btn icon={Download} onClick={() => downloadJson(res, `dri-research-${app.id}.json`)}>Download JSON</Btn>}
          {can(session.role, "operator") && <Btn kind="primary" icon={Play} onClick={runIt}>{res ? "Run again" : "Run evaluation"}</Btn>}
        </>}>
        <ul className="plain small">
          <li><b>H1:</b> dependency-aware validation finds recovery failures that infrastructure-health monitoring misses.</li>
          <li><b>H2:</b> constraint-based selection lowers cost while meeting RTO and RPO.</li>
          <li><b>H2b:</b> searching the strategy parameters finds cheaper or otherwise-infeasible plans compared with three fixed strategies.</li>
          <li><b>H3:</b> change-triggered validation needs fewer checks than full validation and finds the same blockers.</li>
          <li><b>H4:</b> the digital twin predicts recovery outcomes, and calibration from rehearsals makes its RTO predictions more accurate (out-of-sample).</li>
          <li><b>H5:</b> a restore test with test transactions detects backup faults that checksum verification misses.</li>
        </ul>
        {!res && <Empty icon={FlaskConical} title="No results yet">{can(session.role, "operator") ? "Click Run evaluation (takes a few seconds)." : "An operator can run the evaluation."}</Empty>}
        {res && <div className="sim-label">{res.notice}</div>}
      </Card>
      {res && (
        <>
          <div className="stats">
            <Stat label="H1 · missed by infra-only monitoring" value={`${s.h1_missed_by_infra_only} / ${s.h1_scenarios}`} kind={s.h1_missed_by_infra_only ? "ok" : undefined} sub="scenarios DR-Intelligence blocks that a health check would approve" />
            <Stat label="H2 · avg saving vs always-full-standby" value={s.h2_avg_saving_vs_full_standby ?? "–"} sub={`${s.h2_approvable_scenarios} approvable scenario(s), ${app.policy.currency}/month`} />
            <Stat label="H3 · fewer checks (targeted vs full)" value={s.h3_check_reduction_pct !== null ? `${s.h3_check_reduction_pct}%` : "–"} kind="ok" sub={`${s.h3_targeted_checks} vs ${s.h3_full_checks} checks`} />
            <Stat label="H3 · same blockers found" value={`${s.h3_same_blockers} / ${s.h3_changes}`} kind={s.h3_same_blockers === s.h3_changes ? "ok" : "bad"} sub="coverage of targeted validation" />
          </div>
          <Card title="H1: failure scenarios vs an infrastructure-health-only baseline" icon={FlaskConical} pad={false}>
            <table>
              <thead><tr><th>Scenario</th><th>DR-Intelligence</th><th>Infra-only says</th><th>Missed by infra-only?</th><th>Blockers found</th></tr></thead>
              <tbody>{res.H1.map((x) => (
                <tr key={x.scenario} className={x.missed_by_infra_only ? "selected" : ""}>
                  <td>{x.name}</td><td><Decision d={x.dri_decision} /></td>
                  <td><Badge kind={x.infra_only_says_recoverable ? "ok" : "bad"}>{x.infra_only_says_recoverable ? "recoverable" : "not recoverable"}</Badge></td>
                  <td>{x.missed_by_infra_only ? <Badge kind="warn">yes, missed</Badge> : "no"}</td>
                  <td className="mono small">{x.blockers.join(", ") || "–"}</td>
                </tr>
              ))}</tbody>
            </table>
          </Card>
          <div className="grid2">
            <Card title="H2: cost of the selected strategy" icon={FlaskConical} subtitle="Illustrative pricing inputs" pad={false}>
              <table>
                <thead><tr><th>Scenario</th><th>Selected</th><th>Cost</th><th>Full standby</th><th>Saving</th></tr></thead>
                <tbody>{res.H2.map((x) => (
                  <tr key={x.scenario}><td className="small">{x.scenario}</td><td>{x.selected || <span className="muted">none</span>}</td>
                    <td>{fmt(x.selected_cost)}</td><td>{fmt(x.full_standby_cost)}{x.full_standby_feasible === false && <span className="muted small"> (infeasible)</span>}</td><td>{fmt(x.saving)}</td></tr>
                ))}</tbody>
              </table>
            </Card>
            <Card title="H3: targeted vs full validation per change" icon={FlaskConical} pad={false}>
              <table>
                <thead><tr><th>Change</th><th>Checks (targeted / full)</th><th>Same blockers</th><th>Decision</th></tr></thead>
                <tbody>{res.H3.map((x) => (
                  <tr key={x.change}><td className="small">{x.change}<div className="muted small">{x.categories.join(", ")}</div></td>
                    <td><b>{x.targeted_checks}</b> / {x.full_checks}</td>
                    <td><Badge kind={x.same_blockers && x.same_decision ? "ok" : "bad"}>{x.same_blockers && x.same_decision ? "yes" : "no"}</Badge></td>
                    <td><Decision d={x.decision} /></td></tr>
                ))}</tbody>
              </table>
            </Card>
          </div>
          {res.H2b && <H2b r={res.H2b} cur={app.policy.currency} />}
          {res.H4 && <H4 r={res.H4} />}
          {res.H5 && <H5 r={res.H5} />}
          {res.H4?.unseen_fault_types && (
            <div className="grid2">
              <Card title="H4: unseen fault types" icon={FlaskConical} subtitle={res.H4.unseen_fault_types.design}>
                <p>Decision accuracy <b>{pct(res.H4.unseen_fault_types.accuracy.accuracy)}</b> · Brier {fmt(res.H4.unseen_fault_types.accuracy.brier, 3)} ·
                  false positives {res.H4.unseen_fault_types.accuracy.confusion.FP} of {res.H4.unseen_fault_types.accuracy.runs}</p>
                <p className="muted small">Hidden faults cannot be seen by monitoring, so the twin can only express them as uncertainty (probability of an unseen failure), not predict them. {res.H4.scope}</p>
              </Card>
              <Card title="H4: calibration curve of P(success)" icon={FlaskConical} pad={false}>
                <table>
                  <thead><tr><th>Predicted bin</th><th>Runs</th><th>Mean predicted</th><th>Observed success rate</th></tr></thead>
                  <tbody>{(res.H4.calibration_curve || []).map((b) => <tr key={b.bin}><td>{b.bin}</td><td>{b.n}</td><td>{pct(b.mean_predicted)}</td><td>{pct(b.observed_rate)}</td></tr>)}</tbody>
                </table>
                <div className="card-body muted small">A well-calibrated twin has observed rates close to the mean predicted values.</div>
              </Card>
            </div>
          )}
          {res.measured?.available && (
            <Card title="Measured on this machine (not simulated)" icon={FlaskConical} subtitle={`${res.measured.runs} restore tests on ${res.measured.engine}, ${res.measured.rows} rows`} pad={false}>
              <table>
                <thead><tr><th>Phase</th><th>Mean ms</th><th>Median ms</th><th>p90 ms</th><th>95% CI of mean</th></tr></thead>
                <tbody>{["create_ms", "restore_ms", "verify_ms", "transactions_ms", "drop_ms", "total_ms"].filter((k) => res.measured[k]).map((k) => (
                  <tr key={k}><td>{k.replace("_ms", "")}</td><td>{res.measured[k].mean}</td><td>{res.measured[k].median}</td><td>{res.measured[k].p90}</td><td>{res.measured[k].ci95_mean?.join(" – ")}</td></tr>
                ))}</tbody>
              </table>
              <div className="card-body muted small">{res.measured.note}</div>
            </Card>
          )}
          {res.manifest && (
            <Card title="Reproducibility manifest" icon={FlaskConical} subtitle={res.manifest.note}>
              <table className="kv"><tbody>
                <tr><td>Results hash</td><td className="mono small">{res.manifest.results_sha256}</td></tr>
                <tr><td>Input hash</td><td className="mono small">{res.manifest.input_sha256}</td></tr>
                <tr><td>Code hash</td><td className="mono small">{res.manifest.code.sha256} ({res.manifest.code.files} files)</td></tr>
                <tr><td>Reference time</td><td>{res.manifest.reference_time}</td></tr>
                <tr><td>Seeds</td><td className="mono small">{JSON.stringify(res.manifest.seeds)}</td></tr>
                <tr><td>Environment</td><td className="small">Python {res.manifest.environment.python} · {Object.entries(res.manifest.environment.packages).map(([k, v]) => `${k} ${v}`).join(", ")}</td></tr>
              </tbody></table>
              <p className="muted small">Wall-clock timings are excluded from the results hash. For bit-for-bit runs with a fixed reference time use <span className="mono">python scripts/run_experiments.py --check</span>.</p>
            </Card>
          )}
        </>
      )}
    </>
  );
}
