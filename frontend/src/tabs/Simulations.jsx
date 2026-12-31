import React, { useEffect, useState } from "react";
import { AlertTriangle, History, Play, Radar, RotateCcw } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Decision, Empty, Field, Spinner, ago, resultKind, statusKind, useAction, useAsync } from "../ui.jsx";
import { StrategyTable } from "./Strategies.jsx";

export function ParamInput({ spec, value, onChange, app, label }) {
  if (spec.type === "choice")
    return <select aria-label={label} value={value ?? spec.default} onChange={(e) => onChange(e.target.value)}>{spec.choices.map((c) => <option key={c}>{c}</option>)}</select>;
  if (spec.type === "component" || spec.type === "component_or_env")
    return (
      <select aria-label={label} value={value ?? ""} onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">default ({spec.default})</option>
        {spec.type === "component_or_env" && <option value="recovery_env">recovery environment</option>}
        {app.components.map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}
      </select>
    );
  return <input aria-label={label} type={spec.type === "number" ? "number" : "text"} placeholder={String(spec.default)} value={value ?? ""}
    onChange={(e) => onChange(e.target.value === "" ? undefined : spec.type === "number" ? +e.target.value : e.target.value)} />;
}

export function Outcome({ o }) {
  const availKind = (a) => (a === "available" ? "ok" : a === "degraded" ? "warn" : "bad");
  return (
    <>
      <div className="sim-label">{o.label}</div>
      <p className="summary">{o.summary}</p>
      <div className="row wrap">
        <Decision d={o.final_decision} />
        <Badge kind={statusKind(o.readiness.status)}>readiness {o.readiness.score} · {o.readiness.status}</Badge>
        <Badge kind={availKind(o.primary_impact.application_availability)}>primary: {o.primary_impact.application_availability}</Badge>
        <Badge kind={availKind(o.recovery_impact.application_availability)}>recovery side: {o.recovery_impact.application_availability}</Badge>
      </div>
      <div className="grid2 mt">
        <div>
          <h4>Injected failure</h4><ul>{o.mutations.map((m) => <li key={m}>{m}</li>)}</ul>
          <h4>Impact on primary</h4>
          <div className="small">Failed: {o.primary_impact.failed.join(", ") || "none"} · Unavailable: {o.primary_impact.unavailable.join(", ") || "none"} · Degraded: {o.primary_impact.degraded.join(", ") || "none"}</div>
          {o.readiness.blockers.length > 0 && <><h4>Blockers</h4>{o.readiness.blockers.map((b) => <div key={b.check_id} className="blocker"><AlertTriangle size={16} /><div>{b.message}</div></div>)}</>}
          {o.readiness.recommendations.length > 0 && <><h4>What to do</h4><ol className="recs">{o.readiness.recommendations.map((r) => <li key={r}>{r}</li>)}</ol></>}
        </div>
        <div>
          <h4>Strategies under this failure</h4>
          <StrategyTable opt={o.optimization} />
        </div>
      </div>
      {o.failed_checks.length > 0 && (
        <details className="mt"><summary>Failed checks & warnings ({o.failed_checks.length})</summary>
          <table><tbody>{o.failed_checks.map((r) => (
            <tr key={r.check_id}><td><Badge kind={resultKind(r.status)}>{r.status}</Badge></td><td className="mono small">{r.check_id}</td><td>{r.message}</td></tr>
          ))}</tbody></table>
        </details>
      )}
    </>
  );
}

export default function Simulations({ app, session, tick }) {
  const act = useAction();
  const { data: scenarios } = useAsync(() => api.get("/scenarios"), []);
  const hist = useAsync(() => api.get(`/applications/${app.id}/simulations`), [app.id, tick]);
  const [sc, setSc] = useState("aws_region_outage");
  const [params, setParams] = useState({});
  const [res, setRes] = useState(null);
  const [replay, setReplay] = useState({});
  useEffect(() => setParams({}), [sc]);
  const spec = scenarios?.find((s) => s.id === sc);
  const op = can(session.role, "operator");

  return (
    <>
      {op && (
        <Card title="Run a failure scenario" icon={Radar} subtitle="Runs on an isolated digital-twin copy; real (simulated) state is not changed">
          <div className="scenario-grid">
            {(scenarios || []).map((s) => (
              <button key={s.id} className={`scenario ${sc === s.id ? "sel" : ""}`} onClick={() => setSc(s.id)}>
                <b>{s.name}</b><span>{s.expected}</span>
              </button>
            ))}
          </div>
          {spec && (
            <div className="row wrap mt">
              {Object.entries(spec.params).map(([k, p]) => (
                <Field key={k} label={k.replace("_", " ")}><ParamInput label={k} spec={p} app={app} value={params[k]} onChange={(v) => setParams({ ...params, [k]: v })} /></Field>
              ))}
              <Btn kind="primary" icon={Play} onClick={async () => {
                const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== undefined));
                const r = await act(() => api.post(`/applications/${app.id}/simulations`, { scenario: sc, parameters: clean }), (x) => `Simulation #${x.id}: ${x.final_decision}`);
                if (r) { setRes(r); hist.reload(); }
              }}>Run simulation</Btn>
            </div>
          )}
        </Card>
      )}
      {res && <Card title={`Simulation #${res.id}: ${res.predicted_outcome.scenario_name}`} icon={Radar}><Outcome o={res.predicted_outcome} /><p className="muted small mono">outcome hash {res.outcome_hash}</p></Card>}
      <Card title="Simulation history" icon={History} pad={false}>
        {!hist.data ? <Spinner /> : hist.data.length === 0 ? <Empty icon={Radar} title="No simulations yet" /> : (
          <table>
            <thead><tr><th>#</th><th>Scenario</th><th>Parameters</th><th>Decision</th><th>Summary</th><th>When</th><th>Reproducible?</th></tr></thead>
            <tbody>{hist.data.map((s) => (
              <tr key={s.id}>
                <td><button className="link-btn" onClick={async () => { const r = await act(() => api.get(`/simulations/${s.id}`)); if (r) { setRes(r); window.scrollTo({ top: 0, behavior: "smooth" }); } }}>#{s.id}</button></td>
                <td>{s.scenario}</td><td className="mono small">{JSON.stringify(s.parameters)}</td>
                <td><Decision d={s.final_decision} /></td>
                <td className="small">{s.summary}</td><td className="small nowrap">{ago(s.created_at)}</td>
                <td>{replay[s.id] !== undefined ? <Badge kind={replay[s.id] ? "ok" : "bad"}>{replay[s.id] ? "identical" : "differs"}</Badge>
                  : op && <Btn small icon={RotateCcw} onClick={async () => { const r = await act(() => api.post(`/simulations/${s.id}/replay`)); if (r) setReplay({ ...replay, [s.id]: r.reproducible }); }}>Replay</Btn>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Card>
    </>
  );
}
