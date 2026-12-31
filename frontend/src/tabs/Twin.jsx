import React, { useState } from "react";
import { Boxes, Crosshair, EyeOff, Grid3x3, History, Play, Plus, Target, Trash2 } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Decision, Empty, Field, Spinner, Stat, Toggle, ago, fmt, useAction, useAsync } from "../ui.jsx";
import { ParamInput } from "./Simulations.jsx";

const OUTCOME = {
  TP: ["ok", "correct: predicted success, recovery succeeded"],
  TN: ["ok", "correct: predicted failure, recovery failed"],
  FP: ["bad", "wrong: predicted success, recovery missed its objectives"],
  FN: ["warn", "wrong: predicted failure, recovery would have succeeded"],
};
const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 1000) / 10}%`);

function Composer({ app, scenarios, faults, value, onChange }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  const specOf = (id) => scenarios.find((s) => s.id === id);
  const faultOf = (id) => faults.find((f) => f.id === id);
  return (
    <div className="grid2">
      <div>
        <h4>Failures monitoring can see (combine up to 4)</h4>
        {value.scenarios.length === 0 && <p className="muted small">None: predict a recovery from the current state.</p>}
        {value.scenarios.map((s, i) => (
          <div key={i} className="row wrap composer-row">
            <select aria-label={`scenario ${i + 1}`} value={s.scenario} onChange={(e) => {
              const next = [...value.scenarios]; next[i] = { scenario: e.target.value, parameters: {} }; set("scenarios", next);
            }}>{scenarios.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
            {Object.entries(specOf(s.scenario)?.params || {}).map(([k, p]) => (
              <Field key={k} label={k.replace(/_/g, " ")}>
                <ParamInput label={k} spec={p} app={app} value={s.parameters[k]} onChange={(v) => {
                  const next = [...value.scenarios]; next[i] = { ...s, parameters: { ...s.parameters, [k]: v } }; set("scenarios", next);
                }} />
              </Field>
            ))}
            <button className="icon-btn" aria-label="remove scenario" onClick={() => set("scenarios", value.scenarios.filter((_, j) => j !== i))}><Trash2 size={15} /></button>
          </div>
        ))}
        {value.scenarios.length < 4 && <Btn small icon={Plus} onClick={() => set("scenarios", [...value.scenarios, { scenario: scenarios[0].id, parameters: {} }])}>Add failure</Btn>}
      </div>
      <div>
        <h4><EyeOff size={14} /> Hidden faults (only the rehearsal sees them)</h4>
        <p className="muted small">Conditions monitoring does not report. The twin cannot know about them, so they show where its predictions go wrong.</p>
        {value.hidden.map((h, i) => (
          <div key={i} className="row wrap composer-row">
            <select aria-label={`hidden fault ${i + 1}`} value={h.fault} onChange={(e) => {
              const next = [...value.hidden]; next[i] = { fault: e.target.value, parameters: {} }; set("hidden", next);
            }}>{faults.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
            {Object.entries(faultOf(h.fault)?.params || {}).map(([k, p]) => (
              <Field key={k} label={k.replace(/_/g, " ")}>
                <input aria-label={k} type="number" step="any" placeholder={String(p.default)} value={h.parameters[k] ?? ""} onChange={(e) => {
                  const next = [...value.hidden]; const params = { ...h.parameters };
                  if (e.target.value === "") delete params[k]; else params[k] = +e.target.value;
                  next[i] = { ...h, parameters: params }; set("hidden", next);
                }} />
              </Field>
            ))}
            <button className="icon-btn" aria-label="remove hidden fault" onClick={() => set("hidden", value.hidden.filter((_, j) => j !== i))}><Trash2 size={15} /></button>
          </div>
        ))}
        {value.hidden.length < 4 && <Btn small icon={Plus} onClick={() => set("hidden", [...value.hidden, { fault: faults[0].id, parameters: {} }])}>Add hidden fault</Btn>}
      </div>
    </div>
  );
}

function clean(v) {
  const strip = (o) => Object.fromEntries(Object.entries(o || {}).filter(([, x]) => x !== undefined && x !== ""));
  return { scenarios: v.scenarios.map((s) => ({ scenario: s.scenario, parameters: strip(s.parameters) })),
           hidden: v.hidden.map((h) => ({ fault: h.fault, parameters: strip(h.parameters) })), calibrated: v.calibrated };
}

function Prediction({ r, policy }) {
  const p = r.prediction;
  const sel = p.selected;
  return (
    <>
      <div className="sim-label">{r.label}</div>
      {(r.mutations.length > 0 || r.hidden_mutations.length > 0) && (
        <ul className="small">{r.mutations.map((m) => <li key={m}>{m}</li>)}{r.hidden_mutations.map((m) => <li key={m} className="muted"><i>{m}</i></li>)}</ul>
      )}
      <div className="stats">
        <Stat label="Twin decision" value={<Decision d={p.final_decision} />} sub={p.selected_strategy ? `plan: ${p.selected_strategy.replace(/_/g, " ")}` : "no plan selected"} />
        <Stat label="Probability of success" value={p.final_decision === "RECOVERY_APPROVABLE" ? pct(p.p_success) : "–"}
          sub={p.p_success_model ? `P(RTO & RPO met) ${pct(p.p_success_model.p_meets_rto_and_rpo)} × (1 − unseen failure ${pct(p.p_success_model.p_unseen_failure)})` : ""} />
        <Stat label="Predicted RTO" value={sel ? `${fmt(sel.rto_point)} min` : "–"}
          sub={sel ? (sel.rto_conformal ? `conformal 80%: ${fmt(sel.rto_conformal.low)}–${fmt(sel.rto_conformal.high)} min (n=${sel.rto_conformal.n})`
            : `Monte Carlo 80%: ${fmt(sel.rto_p10)}–${fmt(sel.rto_p90)} min`) : ""} />
        <Stat label="Predicted RPO" value={sel && sel.predicted_rpo_min !== null ? `${fmt(sel.predicted_rpo_min)} min` : "–"} sub={`limit ${policy.max_rpo_min} min`} />
      </div>
      {sel && <p className="small muted">Uncertainty per step: {Object.entries(sel.uncertainty_source).map(([k, v]) => `${k} (${v})`).join(", ")}.
        {Object.keys(r.calibration_in_use || {}).length === 0 && " No calibration yet: the twin uses a ±15% prior. Rehearse a few times to calibrate it."}
        {!sel.rto_conformal && " The conformal interval (coverage guarantee from past residuals) appears after 10 rehearsals."}</p>}
      <table>
        <thead><tr><th>Plan</th><th>Optimizer</th><th>Predicted RTO</th><th>80% interval</th><th>P(RTO ≤ limit)</th><th>RPO</th><th>Cost</th></tr></thead>
        <tbody>{p.plans.map((x) => (
          <tr key={x.type} className={x.type === p.selected_strategy ? "selected" : ""}>
            <td><b>{x.name}</b></td>
            <td>{x.type === p.selected_strategy ? <Badge kind="ok">selected</Badge> : x.feasible ? <Badge kind="info">feasible</Badge> : <Badge kind="bad" title={x.rejection_reasons.join(" | ")}>rejected</Badge>}</td>
            <td>{fmt(x.rto_point)} min</td><td>{fmt(x.rto_p10)}–{fmt(x.rto_p90)}</td><td>{pct(x.p_meets_rto)}</td>
            <td>{x.rpo_unbounded ? "unbounded" : `${fmt(x.predicted_rpo_min)} min`}</td><td>{fmt(x.cost)}</td>
          </tr>
        ))}</tbody>
      </table>
    </>
  );
}

function Rehearsal({ r }) {
  const c = r.comparison;
  const sel = r.rehearsal.find((x) => x.type === r.prediction.selected_strategy);
  const [kind, label] = OUTCOME[c.outcome];
  return (
    <>
      <div className="row wrap">
        <Badge kind={kind}>{c.outcome}</Badge><span>{label}</span>
        {c.rto_error_min !== null && <Badge kind={Math.abs(c.rto_error_min) < 1 ? "ok" : "warn"}>RTO error {c.rto_error_min > 0 ? "+" : ""}{fmt(c.rto_error_min)} min</Badge>}
        {c.rto_in_p10_p90 !== null && <Badge kind={c.rto_in_p10_p90 ? "ok" : "warn"}>{c.rto_in_p10_p90 ? "inside" : "outside"} predicted interval</Badge>}
        {c.rpo_error_min !== null && c.rpo_error_min !== 0 && <Badge kind="warn">RPO error {fmt(c.rpo_error_min)} min</Badge>}
      </div>
      {c.why_prediction_failed && <p className="bad-text small">Why the prediction was wrong: {c.why_prediction_failed}</p>}
      <h4>Every plan, executed in the sandbox</h4>
      <table>
        <thead><tr><th>Plan</th><th>Completed</th><th>Actual RTO</th><th>Actual RPO</th><th>Within RTO & RPO</th><th>Failure</th></tr></thead>
        <tbody>{r.rehearsal.map((x) => (
          <tr key={x.type} className={x.type === r.prediction.selected_strategy ? "selected" : ""}>
            <td><b>{x.name}</b></td><td>{x.completed ? <Badge kind="ok">yes</Badge> : <Badge kind="bad">no</Badge>}</td>
            <td>{x.actual_rto_min !== null ? `${fmt(x.actual_rto_min)} min` : "–"}</td>
            <td>{x.actual_rpo_min !== null ? `${fmt(x.actual_rpo_min)} min` : "–"}</td>
            <td>{x.completed ? <Badge kind={x.within_objectives ? "ok" : "bad"}>{x.within_objectives ? "yes" : "no"}</Badge> : "–"}</td>
            <td className="small">{x.failure || ""}</td>
          </tr>
        ))}</tbody>
      </table>
      {sel && (
        <>
          <h4>Selected plan: predicted vs actual per step</h4>
          <table>
            <thead><tr><th>#</th><th>Step</th><th>Predicted</th><th>Actual</th><th>Status</th><th>Detail</th></tr></thead>
            <tbody>{sel.steps.map((s, i) => (
              <tr key={i}><td>{s.step}</td><td>{s.name}</td><td>{fmt(s.predicted_min)} min</td><td>{s.actual_min !== null ? `${fmt(s.actual_min)} min` : "–"}</td>
                <td><Badge kind={s.status === "done" ? "ok" : "bad"}>{s.status}</Badge></td><td className="small">{s.detail}</td></tr>
            ))}</tbody>
          </table>
        </>
      )}
    </>
  );
}

function Accuracy({ data }) {
  if (!data) return <Spinner />;
  const rows = [["All runs", data.overall], ["Uncalibrated", data.uncalibrated], ["Calibrated", data.calibrated]];
  if (!data.overall.runs) return <Empty icon={Target} title="No rehearsals yet">Each rehearsal compares the twin's prediction with what actually happened in the sandbox.</Empty>;
  return (
    <>
      <table>
        <thead><tr><th /><th>Runs</th><th>Decision accuracy</th><th>TP / FP / TN / FN</th><th>Brier</th><th>RTO MAE</th><th>RTO bias</th><th>Inside MC 80%</th><th>Inside conformal 80%</th><th>RPO MAE</th></tr></thead>
        <tbody>{rows.map(([label, a]) => (
          <tr key={label}><td><b>{label}</b></td><td>{a.runs}</td><td>{pct(a.accuracy)}</td>
            <td className="mono small">{a.confusion.TP} / {a.confusion.FP} / {a.confusion.TN} / {a.confusion.FN}</td>
            <td>{fmt(a.brier, 3)}{a.brier_baseline !== null && a.brier_baseline !== undefined && <div className="muted small">baseline {fmt(a.brier_baseline, 3)}</div>}</td>
            <td>{a.rto_mae_min !== null ? `${fmt(a.rto_mae_min)} min` : "–"}{a.rto_mae_ci95 && <div className="muted small">95% CI {a.rto_mae_ci95[0]}–{a.rto_mae_ci95[1]}</div>}</td>
            <td>{a.rto_bias_min !== null ? `${a.rto_bias_min > 0 ? "+" : ""}${fmt(a.rto_bias_min)} min` : "–"}</td>
            <td>{pct(a.interval_coverage)}</td><td>{pct(a.conformal_coverage)}{a.conformal_samples > 0 && <div className="muted small">n={a.conformal_samples}</div>}</td>
            <td>{a.rpo_mae_min !== null ? `${fmt(a.rpo_mae_min)} min` : "–"}</td></tr>
        ))}</tbody>
      </table>
      <p className="muted small">Brier = mean squared error of the predicted success probability (lower is better; the baseline always predicts the observed success rate).
        Ground truth: {data.ground_truth}.</p>
      <h4>Calibration learned (actual ÷ predicted step duration)</h4>
      {Object.keys(data.calibration).length === 0 ? <p className="muted small">No samples yet.</p> : (
        <table className="kv"><thead><tr><th>Step kind</th><th>Samples</th><th>Mean ratio</th><th>p10</th><th>p90</th><th>Used?</th></tr></thead>
          <tbody>{Object.entries(data.calibration).map(([k, v]) => (
            <tr key={k}><td>{k}</td><td>{v.n}</td><td>{v.mean_ratio}</td><td>{v.p10}</td><td>{v.p90}</td>
              <td>{v.n >= data.min_calibration_samples ? <Badge kind="ok">yes</Badge> : <Badge kind="muted">needs {data.min_calibration_samples}</Badge>}</td></tr>
          ))}</tbody></table>
      )}
      <p className="muted small">Samples come from rehearsals and completed failover drills. A mean ratio above 1 means steps take longer than modelled.</p>
    </>
  );
}

const CELL = { RECOVERY_APPROVABLE: ["ok", "✓"], NO_FEASIBLE_STRATEGY: ["warn", "!"], RECOVERY_BLOCKED: ["bad", "✕"], NOT_APPLICABLE: ["muted", "–"] };

function Matrix({ m }) {
  const idx = Object.fromEntries(m.scenarios.map((s, i) => [s, i + 1]));
  const pair = {};
  m.pairs.forEach((p) => { pair[`${p.a}|${p.b}`] = p; pair[`${p.b}|${p.a}`] = p; });
  return (
    <>
      <div className="stats">
        <Stat label="Single failures still recoverable" value={`${m.summary.single_approvable} / ${m.scenarios.length}`} />
        <Stat label="Pairs still recoverable" value={`${m.summary.pairs_approvable} / ${m.summary.pairs}`} />
        <Stat label="Emergent failures" value={m.summary.emergent_failures} kind={m.summary.emergent_failures ? "bad" : "ok"} sub="pairs that fail although each failure alone is recoverable" />
      </div>
      <div className="matrix-wrap">
        <table className="matrix">
          <thead><tr><th /> {m.scenarios.map((s) => <th key={s} title={s}>{idx[s]}</th>)}</tr></thead>
          <tbody>{m.scenarios.map((a) => (
            <tr key={a}><th className="left small" title={a}>{idx[a]}. {a}</th>
              {m.scenarios.map((b) => {
                const d = a === b ? m.single[a] : pair[`${a}|${b}`];
                const [k, sym] = CELL[d.decision] || ["muted", "?"];
                return <td key={b} className={`cell cell-${k} ${d.emergent ? "cell-emergent" : ""} ${a === b ? "cell-diag" : ""}`}
                  title={`${a}${a === b ? "" : ` + ${b}`}: ${d.decision}${d.strategy ? ` (${d.strategy})` : ""}${d.error ? ` – ${d.error}` : ""}`}>{sym}</td>;
              })}</tr>
          ))}</tbody>
        </table>
      </div>
      <p className="muted small">✓ recoverable · ! no strategy meets the objectives · ✕ recovery blocked · – cannot be combined. Diagonal = single failure. Hover a cell for details.</p>
    </>
  );
}

export default function Twin({ app, session, tick }) {
  const act = useAction();
  const { data: scenarios } = useAsync(() => api.get("/scenarios"), []);
  const { data: faults } = useAsync(() => api.get("/twin/hidden-faults"), []);
  const acc = useAsync(() => api.get(`/applications/${app.id}/twin/accuracy`), [app.id, tick]);
  const hist = useAsync(() => api.get(`/applications/${app.id}/twin/runs?limit=30`), [app.id, tick]);
  const [input, setInput] = useState({ scenarios: [{ scenario: "aws_region_outage", parameters: {} }], hidden: [], calibrated: true });
  const [res, setRes] = useState(null);
  const [matrix, setMatrix] = useState(null);
  const op = can(session.role, "operator");
  if (!scenarios || !faults) return <Spinner />;

  return (
    <>
      <Card title="DR digital twin" icon={Boxes} subtitle="Predict a recovery from the monitored state, rehearse it in a sandbox, and measure how good the prediction was">
        <ol className="small plain-ol">
          <li><b>Predict:</b> the twin applies the failures to a copy of the application, runs readiness and strategy selection, then runs 2,000 Monte Carlo simulations of each recovery plan to get an RTO range and the probability of meeting the RTO.</li>
          <li><b>Rehearse:</b> every plan is executed step by step against the true state: capacity allocation, authorization, replica promotion, real backup restore with test transactions, service start-up in dependency order and DNS cutover.</li>
          <li><b>Compare and learn:</b> predicted vs actual success, RTO and RPO. Each rehearsal and failover drill feeds the calibration, so later predictions use measured step durations.</li>
        </ol>
        <Composer app={app} scenarios={scenarios} faults={faults} value={input} onChange={setInput} />
        <div className="row wrap mt">
          <Toggle checked={input.calibrated} onChange={(v) => setInput({ ...input, calibrated: v })} label="Use calibration from earlier runs" />
          <Btn icon={Crosshair} onClick={async () => {
            const r = await act(() => api.post(`/applications/${app.id}/twin/predict`, clean(input)), (x) => `Prediction: ${x.prediction.final_decision}`);
            if (r) setRes(r);
          }}>Predict only</Btn>
          {op && <Btn kind="primary" icon={Play} onClick={async () => {
            const r = await act(() => api.post(`/applications/${app.id}/twin/rehearse`, clean(input)), (x) => `Rehearsal #${x.id}: ${x.comparison.outcome}`);
            if (r) { setRes(r); acc.reload(); hist.reload(); }
          }}>Predict, rehearse & compare</Btn>}
        </div>
      </Card>
      {res && (
        <div className="grid2">
          <Card title={res.id ? `Prediction (run #${res.id})` : "Prediction"} icon={Crosshair}><Prediction r={res} policy={app.policy} /></Card>
          <Card title="Rehearsal vs prediction" icon={Target}>{res.rehearsal ? <Rehearsal r={res} /> : <Empty icon={Target} title="Not rehearsed">{op ? "Click Predict, rehearse & compare." : "An operator can run a rehearsal."}</Empty>}</Card>
        </div>
      )}
      <Card title="Prediction accuracy" icon={Target} subtitle="Across all rehearsals of this application">
        <Accuracy data={acc.data} />
      </Card>
      <Card title="Compound failures" icon={Grid3x3} subtitle="Every scenario alone and every pair, on isolated copies (prediction only)"
        actions={op && <Btn icon={Grid3x3} onClick={async () => { const r = await act(() => api.post(`/applications/${app.id}/twin/matrix`, {}), "Matrix computed"); if (r) setMatrix(r); }}>{matrix ? "Recompute" : "Compute matrix"}</Btn>}>
        {matrix ? <Matrix m={matrix} /> : <Empty icon={Grid3x3} title="Not computed yet">{op ? "Takes a few seconds." : "An operator can compute it."}</Empty>}
      </Card>
      <Card title="Rehearsal history" icon={History} pad={false}>
        {!hist.data ? <Spinner /> : hist.data.length === 0 ? <Empty icon={History} title="No rehearsals yet" /> : (
          <table>
            <thead><tr><th>#</th><th>Failures</th><th>Hidden</th><th>Twin decision</th><th>Outcome</th><th>RTO error</th><th>Calibrated</th><th>When</th></tr></thead>
            <tbody>{hist.data.map((t) => (
              <tr key={t.id}>
                <td><button className="link-btn" onClick={async () => { const r = await act(() => api.get(`/twin-runs/${t.id}`)); if (r) { setRes({ ...r, label: "SIMULATED: stored rehearsal", mutations: [], hidden_mutations: [], calibration_in_use: {} }); window.scrollTo({ top: 0, behavior: "smooth" }); } }}>#{t.id}</button></td>
                <td className="small">{t.scenarios.map((s) => s.scenario).join(" + ") || "none"}</td>
                <td className="small">{t.hidden.map((h) => h.fault).join(", ") || "–"}</td>
                <td><Decision d={t.final_decision} /></td>
                <td><Badge kind={OUTCOME[t.comparison.outcome][0]}>{t.comparison.outcome}</Badge></td>
                <td>{t.comparison.rto_error_min !== null ? `${fmt(t.comparison.rto_error_min)} min` : "–"}</td>
                <td>{t.calibrated ? "yes" : "no"}</td><td className="small nowrap">{ago(t.created_at)}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Card>
    </>
  );
}
