import React, { useState } from "react";
import { ListChecks, Pencil, RefreshCw, Save, Scale, Search, SlidersHorizontal, TrendingUp, X } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Empty, Field, Stat, fmt, useAction } from "../ui.jsx";

const PARAM_LABEL = {
  standby_fraction: ["Standby size (fraction of production)", 0.05], provision_min: ["Provision infrastructure (min)", 1],
  scale_min: ["Scale standby up (min)", 1], promote_min: ["Promote replicas (min)", 0.5], verify_min: ["Start & health-check (min)", 0.5],
  cutover_min: ["DNS cutover (min)", 0.5], restore_gb_per_min: ["Restore throughput (GB/min)", 0.5], base_risk: ["Base operational risk (0–100)", 1],
  backup_interval_min: ["Backup every (min)", 5],
};

export function StrategyTable({ opt }) {
  return (
    <table>
      <thead><tr><th>Strategy</th><th>Predicted RTO</th><th>Predicted RPO</th><th>Est. cost / month</th><th>Risk</th><th>Result</th></tr></thead>
      <tbody>
        {opt.strategies.map((s) => {
          const cost = typeof s.cost === "number" ? s.cost : s.cost.total;
          const rtoBad = opt.policy && s.predicted_rto_min > opt.policy.max_rto_min;
          const rpoBad = opt.policy && (s.rpo_unbounded || s.predicted_rpo_min > opt.policy.max_rpo_min);
          const costBad = opt.policy && cost > opt.policy.budget;
          return (
            <tr key={s.type} className={s.type === opt.selected_strategy ? "selected" : ""}>
              <td><b>{s.name}</b></td>
              <td className={rtoBad ? "bad-text" : ""}>{fmt(s.predicted_rto_min)} min</td>
              <td className={rpoBad ? "bad-text" : ""}>{s.rpo_unbounded ? "unbounded" : `${fmt(s.predicted_rpo_min)} min`}</td>
              <td className={costBad ? "bad-text" : ""}>{fmt(cost)}</td>
              <td>{fmt(s.risk, 0)}</td>
              <td>
                {s.type === opt.selected_strategy ? <Badge kind="ok">SELECTED</Badge> : s.feasible ? <Badge kind="info">feasible</Badge> : <Badge kind="bad">rejected</Badge>}
                {s.rejection_reasons?.length > 0 && <ul className="small reasons">{s.rejection_reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function StrategyEditor({ app, strategy, onSaved, close }) {
  const act = useAction();
  const editable = Object.keys(strategy.params).filter((k) => k in PARAM_LABEL);
  const [name, setName] = useState(strategy.name);
  const [p, setP] = useState(Object.fromEntries(editable.map((k) => [k, strategy.params[k]])));
  return (
    <div className="editor">
      <Field label="Display name"><input value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <div className="form-grid">
        {editable.map((k) => (
          <Field key={k} label={PARAM_LABEL[k][0]}>
            <input type="number" step={PARAM_LABEL[k][1]} value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value === "" ? "" : +e.target.value })} />
          </Field>
        ))}
      </div>
      <div className="row">
        <Btn kind="primary" icon={Save} onClick={async () => {
          const r = await act(() => api.patch(`/applications/${app.id}/strategies/${strategy.id}`, { name, params: p }), `${name} updated; re-validated`);
          if (r) onSaved();
        }}>Save & re-validate</Btn>
        <Btn icon={X} onClick={close}>Cancel</Btn>
      </div>
    </div>
  );
}

function DecisionRecord({ rec }) {
  if (!rec) return null;
  const s = rec.selected;
  return (
    <Card title="Decision record" icon={ListChecks} subtitle="What was considered, which constraints held or failed, why this strategy, and what would change the choice">
      <p><b>{s.summary}</b></p>
      {s.slack && <p className="small">Margin to each limit: {Object.entries(s.slack).map(([k, v]) => `${k} ${v === null ? "n/a" : v}`).join(" · ")} (tightest: <b>{s.binding}</b>).
        Stays selected while {s.remains_selected_while.join(", ")}.</p>}
      <p className="muted small">Considered: policy RTO ≤ {rec.considered.policy.max_rto_min} min, RPO ≤ {rec.considered.policy.max_rpo_min} min, budget {rec.considered.policy.budget}, risk ≤ {rec.considered.policy.max_risk};
        {" "}{rec.considered.checks.total} checks ({rec.considered.checks.passed} passed, {rec.considered.checks.warnings} warnings, {rec.considered.checks.failed} failed); {rec.considered.inputs.join(", ")}. Ranking: {rec.considered.ranking}.</p>
      <table>
        <thead><tr><th>Strategy</th><th>Status</th><th>Satisfied</th><th>Violated</th><th>What would have to change</th></tr></thead>
        <tbody>{rec.strategies.map((x) => (
          <tr key={x.type} className={x.status === "selected" ? "selected" : ""}>
            <td><b>{x.name}</b><div className="muted small">RTO {fmt(x.estimates.rto_min)} · RPO {x.estimates.rpo_min ?? "∞"} · cost {fmt(x.estimates.cost)} · risk {fmt(x.estimates.risk)}</div></td>
            <td><Badge kind={x.status === "selected" ? "ok" : x.status === "feasible" ? "info" : "bad"}>{x.status}</Badge></td>
            <td className="small">{x.satisfied.map((v) => v.split(":")[0]).join(", ") || "–"}</td>
            <td className="small">{x.violated.join("; ") || "–"}</td>
            <td className="small">{x.to_select_this.length ? <ul className="plain">{x.to_select_this.map((c) => <li key={c.change}>{c.change}{c.or ? ` (or ${c.or})` : ""}</li>)}</ul> : "–"}</td>
          </tr>
        ))}</tbody>
      </table>
    </Card>
  );
}

function SensitivityPanel({ app }) {
  const act = useAction();
  const pol = app.policy;
  const [w, setW] = useState({ max_rto_min: 8, max_rpo_min: 2, budget: 800 });
  const [res, setRes] = useState(null);
  const row = (x) => (
    <tr key={`${x.max_rto_min}-${x.max_rpo_min}-${x.budget}`}>
      <td>{x.max_rto_min}</td><td>{x.max_rpo_min}</td><td>{x.budget}</td>
      <td>{x.selected || <span className="muted">none</span>}</td><td>{fmt(x.selected_cost)}</td>
      <td className="small">{x.parametric || <span className="muted">infeasible</span>}</td><td>{fmt(x.parametric_cost)}</td>
    </tr>
  );
  return (
    <Card title="Sensitivity: what if the requirements change?" icon={TrendingUp} subtitle="Every policy is re-evaluated with the full pipeline (checks, fixed strategies, parametric search)"
      actions={<Btn kind="primary" icon={Search} onClick={async () => { const r = await act(() => api.post(`/applications/${app.id}/optimize/sensitivity`, { ...w, grid: false })); if (r) setRes(r); }}>Analyse</Btn>}>
      <div className="row wrap">
        <Field label={`New max RTO (now ${pol.max_rto_min})`}><input type="number" value={w.max_rto_min} onChange={(e) => setW({ ...w, max_rto_min: +e.target.value })} /></Field>
        <Field label={`New max RPO (now ${pol.max_rpo_min})`}><input type="number" value={w.max_rpo_min} onChange={(e) => setW({ ...w, max_rpo_min: +e.target.value })} /></Field>
        <Field label={`New budget (now ${pol.budget})`}><input type="number" value={w.budget} onChange={(e) => setW({ ...w, budget: +e.target.value })} /></Field>
      </div>
      {res && (
        <>
          <table className="mt">
            <thead><tr><th /><th>RTO</th><th>RPO</th><th>Budget</th><th>Fixed strategy</th><th>Cost</th><th>Parametric optimum</th><th>Cost</th></tr></thead>
            <tbody>
              {[["Current", res.current], ["Proposed", res.what_if]].map(([l, x]) => (
                <tr key={l}><td><b>{l}</b></td><td>{x.max_rto_min}</td><td>{x.max_rpo_min}</td><td>{x.budget}</td><td>{x.selected || <span className="muted">none</span>}</td>
                  <td>{fmt(x.selected_cost)}</td><td className="small">{x.parametric || <span className="muted">infeasible</span>}</td><td>{fmt(x.parametric_cost)}</td></tr>
              ))}
            </tbody>
          </table>
          <p><Badge kind={res.what_if.still_suitable ? "ok" : "warn"}>{res.what_if.still_suitable ? "current strategy stays suitable" : "current strategy is no longer suitable"}</Badge></p>
          <ul className="explain">{res.what_if.changes.map((c) => <li key={c}>{c}</li>)}</ul>
          <p className="small"><b>Proposed:</b> {res.what_if.decision_record.selected.summary}</p>
          <div className="grid3">
            {[["max_rto_min", "RTO limit"], ["max_rpo_min", "RPO limit"], ["budget", "Budget"]].map(([k, label]) => (
              <div key={k}>
                <h4>{label} alone</h4>
                <table><thead><tr><th>RTO</th><th>RPO</th><th>Budget</th><th>Fixed</th><th>Cost</th><th>Parametric</th><th>Cost</th></tr></thead>
                  <tbody>{res.one_at_a_time[k].rows.map(row)}</tbody></table>
                <p className="muted small">Selection changes {res.one_at_a_time[k].breakpoints.length} time(s): {res.one_at_a_time[k].breakpoints.map((b) => `${b.between[0]}→${b.between[1]}`).join(", ") || "never"}.</p>
              </div>
            ))}
          </div>
          <p className="muted small">{res.method}</p>
        </>
      )}
    </Card>
  );
}

function ParametricPanel({ app, session, reload }) {
  const act = useAction();
  const pol = app.policy;
  const [what, setWhat] = useState({ max_rto_min: "", budget: "" });
  const [res, setRes] = useState(null);
  const op = can(session.role, "operator");
  const runIt = async () => {
    const body = Object.fromEntries(Object.entries(what).filter(([, v]) => v !== "").map(([k, v]) => [k, +v]));
    const r = await act(() => api.post(`/applications/${app.id}/optimize/parametric`, body));
    if (r) setRes(r);
  };
  const o = res?.optimum;
  const target = o?.apply_to && app.strategies.find((s) => s.type === o.apply_to.strategy_type);
  return (
    <Card title="Parametric optimization" icon={SlidersHorizontal}
      subtitle="Searches the standby size (0–100% of production) and the backup interval instead of choosing between three fixed strategies"
      actions={<Btn kind="primary" icon={Search} onClick={runIt}>{res ? "Search again" : "Search"}</Btn>}>
      <div className="row wrap">
        <Field label="What-if: max RTO (min)"><input type="number" placeholder={String(pol.max_rto_min)} value={what.max_rto_min} onChange={(e) => setWhat({ ...what, max_rto_min: e.target.value })} /></Field>
        <Field label={`What-if: budget (${pol.currency}/month)`}><input type="number" placeholder={String(pol.budget)} value={what.budget} onChange={(e) => setWhat({ ...what, budget: e.target.value })} /></Field>
        <span className="muted small">Leave empty to use the application's policy. What-if values are not saved.</span>
      </div>
      {!res && <Empty icon={SlidersHorizontal} title="Not searched yet">Click Search. It evaluates about 110 configurations against the same checks and cost model.</Empty>}
      {res && (
        <>
          <div className="muted small mt-s">{res.method}. {res.candidates_evaluated} configurations evaluated, {res.feasible_count} feasible.</div>
          {o ? (
            <>
              <div className="stats mt">
                <Stat label="Optimum" value={o.label} sub={`${fmt(o.cost)} ${pol.currency}/month`} kind="ok" />
                <Stat label="RTO / RPO" value={`${fmt(o.rto)} / ${o.rpo ?? "–"} min`} sub={`limits ${res.policy.max_rto_min} / ${res.policy.max_rpo_min} min`} />
                <Stat label="Saving vs best fixed strategy" value={o.saving_vs_fixed !== null ? `${fmt(o.saving_vs_fixed)} ${pol.currency}` : "–"}
                  sub={res.fixed_strategy_optimum ? `${res.fixed_strategy_optimum.name}: ${fmt(res.fixed_strategy_optimum.cost)}` : "no fixed strategy is feasible"} kind={o.saving_vs_fixed > 0 ? "ok" : undefined} />
                <Stat label="Binding constraint" value={o.binding_constraints.join(", ") || "none"} sub={o.marginal_cost_per_rto_min !== null ? `1 min less RTO costs ≈ ${fmt(o.marginal_cost_per_rto_min)} ${pol.currency}/month` : ""} />
              </div>
              <ul className="explain">{o.explanation.map((e) => <li key={e}>{e}</li>)}</ul>
              {res.saving_range && res.saving_range[0] !== res.saving_range[1] && (
                <p className="small">Saving range by interpolation assumption: <b>{fmt(res.saving_range[0])}</b> (conservative: no gain until the next
                  measured anchor) to <b>{fmt(res.saving_range[1])}</b> (linear) {pol.currency}/month.
                  {res.conservative && <> Conservative optimum: {res.conservative.label} at {fmt(res.conservative.cost)}.</>}</p>
              )}
              {op && o.apply_to && target && !res.what_if && (
                <Btn icon={Save} disabled={!o.apply_to.feasible} onClick={async () => {
                  const r = await act(() => api.patch(`/applications/${app.id}/strategies/${target.id}`, { params: o.apply_to.params }),
                    `${target.name} updated (${fmt(o.apply_to.cost)} ${pol.currency}/month); re-validated`);
                  if (r) { await reload(); setRes(null); }
                }}>Apply to “{target.name}”</Btn>
              )}
            </>
          ) : (
            <p className="bad-text">No configuration meets this policy. Violations across all candidates: {Object.entries(res.infeasible_reasons || {}).map(([k, v]) => `${k} (${v})`).join(", ")}.</p>
          )}
          <div className="grid2 mt">
            <div>
              <h4>Cost vs RTO along the search space</h4>
              <table>
                <thead><tr><th>Configuration</th><th>RTO</th><th>RPO</th><th>Cost</th><th /></tr></thead>
                <tbody>{res.curve.map((c) => (
                  <tr key={c.label} className={o && c.label === o.label ? "selected" : ""}>
                    <td className="small">{c.label}</td><td>{fmt(c.rto)}</td><td>{c.rpo_unbounded ? "∞" : fmt(c.rpo)}</td><td>{fmt(c.cost)}</td>
                    <td>{c.feasible ? <Badge kind="ok">feasible</Badge> : <span className="muted small">{c.violations.join(", ")}</span>}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            <div>
              <h4>Sensitivity: cheapest plan for each RTO limit</h4>
              <table>
                <thead><tr><th>Max RTO</th><th>Parametric optimum</th><th>Best fixed strategy</th></tr></thead>
                <tbody>{(res.rto_sweep || []).map((s) => (
                  <tr key={s.max_rto_min} className={s.max_rto_min === res.policy.max_rto_min ? "selected" : ""}>
                    <td>{s.max_rto_min} min</td>
                    <td className="small">{s.parametric ? <>{s.parametric.label}<div className="muted">{fmt(s.parametric.cost)} · RTO {fmt(s.parametric.rto)}</div></> : <span className="muted">infeasible</span>}</td>
                    <td className="small">{s.fixed ? <>{s.fixed.name}<div className="muted">{fmt(s.fixed.cost)} · RTO {fmt(s.fixed.rto)}</div></> : <span className="muted">infeasible</span>}</td>
                  </tr>
                ))}</tbody>
              </table>
              <p className="muted small">Pareto front (no configuration is better on cost, RTO, RPO and risk at once): {res.pareto_front.length} configurations.</p>
            </div>
          </div>
          <details><summary>Model assumptions</summary><p className="small">{res.model}</p></details>
        </>
      )}
    </Card>
  );
}

export default function Strategies({ app, run, reload, session }) {
  const act = useAction();
  const [dry, setDry] = useState(null);
  const [editing, setEditing] = useState(null);
  const opt = dry?.optimization || run?.optimization;
  const op = can(session.role, "operator");
  if (!opt) return <Card><Empty icon={Scale} title="Run a validation first" /></Card>;
  const byType = Object.fromEntries(app.strategies.map((s) => [s.type, s]));
  return (
    <>
      <Card title="Recovery strategy optimization" icon={Scale} actions={
        <Btn icon={RefreshCw} onClick={async () => { const r = await act(() => api.post(`/applications/${app.id}/optimize`)); if (r) setDry(r); }}>Re-evaluate (dry run)</Btn>
      }>
        <div className="objective">
          <div><b>Minimize</b> C<sub>standby</sub> + C<sub>transfer</sub> + C<sub>recovery</sub></div>
          <div className="row wrap">
            <span className="chip">RTO ≤ {opt.policy.max_rto_min} min</span>
            <span className="chip">RPO ≤ {opt.policy.max_rpo_min} min</span>
            <span className="chip">cost ≤ {opt.policy.budget} {opt.policy.currency}</span>
            <span className="chip">risk ≤ {opt.policy.max_risk}</span>
            <span className="chip">no mandatory blockers</span>
            {opt.latency_factor != null && opt.latency_factor !== 1 && <span className="chip warn">latency ×{opt.latency_factor}</span>}
          </div>
          <div className="muted small">{dry ? "Dry-run evaluation of the current state (not saved)." : `From validation run #${run.id}.`} Ranking: lowest cost, then risk, then RTO.</div>
        </div>
        <StrategyTable opt={opt} />
        <h4>Why</h4>
        <ul className="explain">{opt.explanation.map((e) => <li key={e}>{e}</li>)}</ul>
      </Card>
      <DecisionRecord rec={opt.decision_record} />
      <SensitivityPanel app={app} />
      <ParametricPanel app={app} session={session} reload={async () => { setDry(null); await reload(); }} />
      <div className="grid3">
        {opt.strategies.map((s) => (
          <Card key={s.type} title={s.name} subtitle={s.type === opt.selected_strategy ? "selected" : s.feasible ? "feasible" : "rejected"}
            actions={op && byType[s.type] && editing !== s.type && <Btn small icon={Pencil} onClick={() => setEditing(s.type)}>Edit</Btn>}>
            {editing === s.type ? (
              <StrategyEditor app={app} strategy={byType[s.type]} close={() => setEditing(null)} onSaved={async () => { setEditing(null); setDry(null); await reload(); }} />
            ) : (
              <>
                <h4>Cost ({s.cost.currency}/{s.cost.period})</h4>
                <table className="kv"><tbody>
                  {Object.entries(s.cost.breakdown).map(([k, v]) => <tr key={k}><td>{k}</td><td className="num">{fmt(v)}</td></tr>)}
                  <tr><td><b>total</b></td><td className="num"><b>{fmt(s.cost.total)}</b></td></tr>
                </tbody></table>
                <details><summary>Pricing assumptions</summary><ul className="small">{s.cost.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></details>
                <h4>Predicted recovery steps</h4>
                <ol className="small steps">{s.steps.map((st, i) => <li key={i}><span>{st.name}</span><b>{fmt(st.predicted_min)} min</b></li>)}</ol>
                <div className="small muted">Risk = base {s.risk_inputs.base} + 5 × {s.risk_inputs.warnings} warnings + 10 × {s.risk_inputs.soft_failures} non-mandatory failures = {s.risk}</div>
              </>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
