import React, { useState } from "react";
import { ArrowLeftRight, CloudOff, FileText, History, RotateCcw, ShieldAlert, Undo2 } from "lucide-react";
import { api, can, download } from "../api.js";
import { Badge, Btn, Card, Decision, Empty, Field, Spinner, fmt, useAction, useAsync, useUI, when } from "../ui.jsx";

const STATE_KIND = { COMPLETED: "ok", ROLLED_BACK: "warn", MANUAL_INTERVENTION: "bad", ABANDONED: "muted" };

function ManualPanel({ e, onDone }) {
  const act = useAction();
  if (e.status !== "needs_manual") return null;
  const go = async (action) => {
    const r = await act(() => api.post(`/executions/${e.id}/resolve`, { action, confirm: true, clear_faults: true }), (x) => `Execution #${e.id}: ${x.status}`);
    if (r) onDone(r);
  };
  return (
    <div className="blocker"><ShieldAlert size={16} /><div>
      <b>Manual intervention required.</b>
      <ul className="small">{(e.details?.manual_actions || []).map((m) => <li key={m}>{m}</li>)}</ul>
      <div className="row wrap">
        <Btn small kind="primary" icon={RotateCcw} onClick={() => go("retry")}>Fixed it: resume from checkpoint</Btn>
        <Btn small kind="danger" icon={Undo2} onClick={() => go("abandon")}>Abandon recovery</Btn>
      </div>
    </div></div>
  );
}

function ExecView({ e, onChange }) {
  const done = e.status === "completed";
  const st = e.details?.state;
  return (
    <>
      <div className="row wrap">
        <Badge kind={done ? "ok" : "bad"}>{e.kind} {e.status}</Badge>
        {st && <Badge kind={STATE_KIND[st] || "info"}>state: {st}</Badge>}
        {e.details?.faults && Object.keys(e.details.faults).length > 0 && <Badge kind="warn">faults: {Object.entries(e.details.faults).map(([k, v]) => `${k}=${v}`).join(", ")}</Badge>}
        {e.strategy && <Badge kind="info">{e.strategy.replace(/_/g, " ")}</Badge>}
        <Badge kind="muted">approved by {e.approved_by}</Badge>
        <Badge kind="muted">timing: {(e.timing_source || "–").replace(/_/g, " ")}</Badge>
        {e.reason && <span className="small muted">“{e.reason}”</span>}
      </div>
      <div className="kpis">
        <div><span>Predicted RTO</span><b>{fmt(e.predicted_rto_min)} min</b></div>
        <div><span>Actual RTO (simulated clock)</span><b>{fmt(e.actual_rto_min)} min</b></div>
        <div><span>Prediction error</span><b>{fmt(e.details?.rto_prediction_error_min)} min</b></div>
        <div><span>Predicted RPO</span><b>{fmt(e.predicted_rpo_min)} min</b></div>
        <div><span>Actual RPO</span><b>{fmt(e.actual_rpo_min)} min</b></div>
      </div>
      {e.details?.outcome_reason && <div className="blocker"><ShieldAlert size={16} /><div>{e.details.outcome_reason}</div></div>}
      <ManualPanel e={e} onDone={onChange} />
      <ol className="timeline">
        {(e.steps || []).map((s) => (
          <li key={s.step} className={s.status === "done" ? (s.phase === "COMPENSATE" ? "warn" : "ok") : "bad"}>
            <div className="tl-head"><b>{s.phase && <span className="muted small mono">{s.phase} · </span>}{s.name}</b>
              <span className="muted small">{s.actual_min !== undefined && s.actual_min !== null ? `${fmt(s.actual_min)} min (pred. ${fmt(s.predicted_min)})` : ""}
                {s.attempts?.length > 1 && ` · ${s.attempts.length} attempts`}</span></div>
            {s.attempts?.some((a) => a.outcome !== "ok") && <div className="small muted">{s.attempts.map((a) => `#${a.attempt} ${a.outcome}${a.reason ? ` (${a.reason})` : ""}${a.backoff_min ? `, retry in ${a.backoff_min} min` : ""}`).join(" → ")}</div>}
            {s.reconciliation && <div className="small muted">ledger: {s.reconciliation.status}, {s.reconciliation.counts?.missing ?? "?"} missing, {s.reconciliation.counts?.duplicates ?? "?"} duplicates, balances {s.reconciliation.balances_consistent ? "consistent" : "DIFFER"}</div>}
            {s.detail && <div className="small muted">{s.detail}{s.sandbox_wall_clock_ms !== undefined && ` · sandbox ${s.sandbox_wall_clock_ms} ms`}
              {s.restore_measured && ` · ${s.restore_measured.engine} restore test ${s.restore_measured.total_ms} ms (measured)`}</div>}
          </li>
        ))}
      </ol>
    </>
  );
}

function LedgerCard({ app, session, tick, reload }) {
  const act = useAction();
  const sum = useAsync(() => api.get(`/applications/${app.id}/ledger`), [app.id, tick]);
  const [rep, setRep] = useState(null);
  const op = can(session.role, "operator");
  const isAdmin = can(session.role, "admin");
  const refresh = async () => { sum.reload(); const r = await act(() => api.get(`/applications/${app.id}/reconcile`)); if (r) setRep(r); };
  const s = sum.data;
  return (
    <Card title="Transaction ledger & reconciliation" icon={History} subtitle="Simulated banking transactions on both clouds; compared transaction by transaction"
      actions={s?.exists ? <Btn small onClick={refresh}>Reconcile now</Btn> : op && <Btn small kind="primary" onClick={async () => { if (await act(() => api.post(`/applications/${app.id}/ledger/init`), "Ledger created")) refresh(); }}>Create ledger (10,000 transactions)</Btn>}>
      {sum.error && !s ? <p className="bad small">Could not load the ledger: {sum.error}</p> : !s ? <Spinner /> : !s.exists ? <p className="muted">No ledger yet. Create one to reconcile banking transactions across failover and failback.</p> : (
        <>
          <p className="small">Primary: <b>{s.primary.transactions}</b> transactions (last seq {s.primary.max_seq}) · Recovery: <b>{s.recovery.transactions}</b> (last seq {s.recovery.max_seq})</p>
          {op && <div className="row wrap">
            <Btn small onClick={async () => { if (await act(() => api.post(`/applications/${app.id}/ledger/traffic`, { count: 100 }), (x) => `${x.written} written on ${x.writer}`)) refresh(); }}>Write 100 transactions</Btn>
            <Btn small onClick={async () => { await act(() => api.post(`/applications/${app.id}/ledger/write`, { side: "primary", count: 1 }), "Write accepted"); refresh(); }}>Client write to primary</Btn>
            <Btn small kind="danger" onClick={async () => { if (await act(() => api.post(`/applications/${app.id}/simulator/ledger-fault`, { side: "recovery", kind: "drop", count: 3 }), "3 transactions dropped on recovery")) refresh(); }}>Drop 3 on recovery</Btn>
            <Btn small kind="danger" onClick={async () => { if (await act(() => api.post(`/applications/${app.id}/simulator/ledger-fault`, { side: "recovery", kind: "duplicate", count: 2 }), "2 transactions duplicated")) refresh(); }}>Duplicate 2</Btn>
            {isAdmin && app.active_site === "recovery" && <Btn small kind="primary" onClick={async () => { if (await act(() => api.post(`/applications/${app.id}/ledger/replay`), (x) => `Replayed ${x.replayed} (orphaned ${x.orphaned}, split-brain ${x.split_brain})`)) { refresh(); reload(); } }}>Replay primary-only transactions</Btn>}
          </div>}
          {rep && (
            <>
              <p className="mt"><Badge kind={rep.status === "consistent" ? "ok" : rep.status === "behind" ? "warn" : "bad"}>{rep.status}</Badge> <span className="small">{rep.summary}</span></p>
              <table className="kv"><tbody>
                <tr><td>Missing on recovery</td><td>{rep.counts.missing}</td></tr>
                <tr><td>Extra (never committed on primary)</td><td>{rep.counts.extra}</td></tr>
                <tr><td>Duplicates / altered</td><td>{rep.counts.duplicates} / {rep.counts.altered}</td></tr>
                <tr><td>Account balances</td><td>{rep.balances_consistent ? "consistent" : `${rep.counts.accounts_mismatched} of ${rep.counts.accounts} differ`}</td></tr>
                <tr><td>Latest committed transaction</td><td>{rep.latest_committed?.txn_id} (seq {rep.latest_committed?.seq}) {rep.latest_committed_present ? "present" : "MISSING"}</td></tr>
                <tr><td>Data-loss window</td><td>{rep.loss_window_min} min · RPO {rep.max_rpo_min} min · {rep.within_rpo ? "within" : "EXCEEDED"}</td></tr>
              </tbody></table>
              {(rep.missing || []).length > 0 && <details><summary>Missing transactions ({rep.counts.missing})</summary><div className="mono small" style={{ whiteSpace: "pre-line" }}>{rep.missing.map((m) => `${m.txn_id} seq ${m.seq} ${m.account} ${m.amount}`).join("\n")}</div></details>}
            </>
          )}
        </>
      )}
    </Card>
  );
}

export default function Recovery({ app, run, session, reload, tick }) {
  const { confirm } = useUI();
  const act = useAction();
  const ex = useAsync(() => api.get(`/applications/${app.id}/executions`), [app.id, tick]);
  const [sel, setSel] = useState(null);
  const [reason, setReason] = useState("");
  const [scope, setScope] = useState("region");
  const [comp, setComp] = useState(app.components?.[0]?.key ?? "");
  const [fault, setFault] = useState("");
  const [faultVal, setFaultVal] = useState("");
  const { data: faultCat } = useAsync(() => api.get("/runtime-faults"), []);
  const isAdmin = can(session.role, "admin");
  const op = can(session.role, "operator");
  const primaryDown = app.environments.primary.attributes.network_up === false ||
    app.components.some((c) => c.type !== "external_api" && c.resources.primary.attributes.status !== "healthy");
  const downList = app.components.filter((c) => c.resources.primary.attributes.status !== "healthy").map((c) => c.name);
  const pa = app.environments.primary.attributes || {};
  const ra = app.environments.recovery.attributes || {};

  const recover = async (kind) => {
    const to = kind === "failover" ? app.recovery : app.primary;
    const ok = await confirm({
      title: kind === "failover" ? `Fail over ${app.name} to ${to}?` : `Fail back ${app.name} to ${to}?`,
      danger: true, confirmText: kind === "failover" ? "Fail over" : "Fail back", typeToConfirm: app.name,
      body: (
        <div>
          <p>This is a production-impacting action (simulated). DR-Intelligence will:</p>
          <ul className="small">
            {kind === "failover" ? <>
              <li>run a full validation and stop if recovery is blocked or no strategy is feasible</li>
              <li>fence the primary with a new writer epoch before promoting the recovery side</li>
              <li>execute the selected strategy's steps in dependency order</li>
              <li>run an end-to-end test and redirect traffic only if it passes</li>
            </> : <>
              <li>confirm the primary cloud is stable and passes its tests</li>
              <li>stop if the fenced primary accepted writes (split-brain)</li>
              <li>synchronize data back and verify it with a restore and consistency test</li>
              <li>move traffic back and verify the service</li>
            </>}
          </ul>
          {kind === "failover" && run && <p>Current assessment: <Decision d={run.final_decision} /> {run.selected_strategy && <Badge kind="info">{run.selected_strategy}</Badge>}</p>}
        </div>
      ),
    });
    if (!ok) return;
    const body = { confirm: true, reason, ...(kind === "failover" && fault ? { faults: { [fault]: faultVal === "" ? null : (fault === "startup_timeout" ? faultVal : +faultVal) } } : {}) };
    const r = await act(() => api.post(`/applications/${app.id}/${kind}`, body), (x) => `${kind} ${x.status}`);
    if (r) { setSel(r); await reload(); ex.reload(); }
  };
  const afterResolve = async (r) => { setSel(r); await reload(); ex.reload(); };

  return (
    <>
      <div className="grid2">
        <Card title="Simulated primary cloud" icon={CloudOff} subtitle="Inject a disaster into the persisted simulated state so a failover can be exercised">
          <p>Primary ({app.primary}): <Badge kind={primaryDown ? "bad" : "ok"}>{primaryDown ? "FAILED" : "healthy"}</Badge>
            {downList.length > 0 && <span className="small muted"> down: {downList.join(", ")}</span>}</p>
          {op && (
            <>
              <div className="row wrap">
                <Field label="Disaster">
                  <select aria-label="disaster scope" value={scope} onChange={(e) => setScope(e.target.value)}>
                    <option value="region">Whole AWS region outage</option>
                    <option value="component">Single component failure</option>
                  </select>
                </Field>
                {scope === "component" && (
                  <Field label="Component">
                    <select aria-label="failed component" value={comp} onChange={(e) => setComp(e.target.value)}>{app.components.map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}</select>
                  </Field>
                )}
              </div>
              <div className="row wrap">
                <Btn kind="danger" icon={CloudOff} onClick={async () => {
                  const r = await act(() => api.post(`/applications/${app.id}/simulator/disaster`, scope === "region" ? { scope } : { scope, component: comp }),
                    (x) => `Simulated outage: ${x.affected.join(", ")} down; primary ${x.primary_impact.application_availability}`);
                  if (r) await reload();
                }}>{scope === "region" ? "Simulate AWS region outage" : "Fail component"}</Btn>
                <Btn icon={RotateCcw} onClick={async () => { if (await act(() => api.post(`/applications/${app.id}/simulator/restore-primary`), "Primary restored (simulated)")) await reload(); }}>Restore primary</Btn>
              </div>
            </>
          )}
          <h4>Fencing</h4>
          <table className="kv"><tbody>
            <tr><td>Primary</td><td>{pa.fenced ? <Badge kind="warn">fenced at epoch {pa.fence_epoch}</Badge> : <Badge kind="ok">writer{pa.writer_epoch ? ` · epoch ${pa.writer_epoch}` : ""}</Badge>}
              {pa.writes_since_fence > 0 && <Badge kind="bad">{pa.writes_since_fence} write(s) after fence: split-brain</Badge>}</td></tr>
            <tr><td>Recovery</td><td>{ra.fenced ? <Badge kind="muted">fenced replica (epoch {ra.fence_epoch})</Badge> : ra.writer_epoch ? <Badge kind="ok">writer · epoch {ra.writer_epoch}</Badge> : <Badge kind="muted">replica</Badge>}</td></tr>
          </tbody></table>
          {op && pa.fenced && (
            <div className="row wrap mt-s">
              <Btn small kind="danger" icon={ShieldAlert} onClick={async () => {
                if (await act(() => api.post(`/applications/${app.id}/simulator/primary-writes`, { count: 5 }), (x) => `Fenced primary accepted writes: ${x.writes_since_fence}`)) await reload();
              }}>Simulate split-brain writes</Btn>
              {pa.writes_since_fence > 0 && <Btn small icon={RotateCcw} onClick={async () => {
                if (await act(() => api.post(`/applications/${app.id}/simulator/primary-writes`, { count: 0 }), "Writes reconciled (simulated)")) await reload();
              }}>Mark writes reconciled</Btn>}
            </div>
          )}
          <p className="muted small">Failover fences the primary with a new writer epoch before promoting the recovery side. Failback refuses to run if the fenced primary accepted writes, and verifies the synchronized data with a real restore and consistency test.</p>
        </Card>
        <Card title="Controlled recovery" icon={ArrowLeftRight} subtitle="Admin approval and typed confirmation required">
          <p>Serving traffic from <Badge kind={app.active_site === "primary" ? "ok" : "warn"}>{app.active_site === "primary" ? `primary · ${app.primary}` : `recovery · ${app.recovery}`}</Badge></p>
          <Field label="Reason / change ticket"><input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. INC-1234 AWS ap-south-1 outage" /></Field>
          <div className="row wrap">
            <Field label="Runtime fault for this drill (optional)">
              <select aria-label="runtime fault" value={fault} onChange={(e) => { setFault(e.target.value); setFaultVal(""); }}>
                <option value="">none</option>
                {(faultCat?.faults || []).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
              </select>
            </Field>
            {fault && (fault === "startup_timeout"
              ? <Field label="Component"><select aria-label="timeout component" value={faultVal} onChange={(e) => setFaultVal(e.target.value)}>
                  <option value="">choose…</option>{app.components.map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}</select></Field>
              : <Field label={faultCat.faults.find((f) => f.id === fault)?.param}><input type="number" step="any" value={faultVal}
                  placeholder={String(faultCat.faults.find((f) => f.id === fault)?.default)} onChange={(e) => setFaultVal(e.target.value)} /></Field>)}
          </div>
          {faultCat && <p className="muted small">Retry policy: {faultCat.retry_policy.max_attempts} attempts, back-off {faultCat.retry_policy.backoff_min.join(" / ")} min, timeout {faultCat.retry_policy.timeout}. {faultCat.note}.</p>}
          <div className="row wrap">
            <Btn kind="danger-solid" icon={ArrowLeftRight} disabled={!isAdmin || app.active_site !== "primary"} onClick={() => recover("failover")}
              title={!isAdmin ? "admin role required" : ""}>Fail over to {app.recovery}</Btn>
            <Btn kind="primary" icon={Undo2} disabled={!isAdmin || app.active_site !== "recovery"} onClick={() => recover("failback")}
              title={!isAdmin ? "admin role required" : ""}>Fail back to {app.primary}</Btn>
          </div>
          {!isAdmin && <p className="muted small">Sign in as an admin to approve failover or failback.</p>}
        </Card>
      </div>
      {sel && (
        <Card title={`Execution #${sel.id}`} icon={ArrowLeftRight} actions={<Btn small icon={FileText} onClick={() => act(() => download(`/executions/${sel.id}/report?format=pdf`, `dri-${sel.kind}-${sel.id}.pdf`))}>PDF report</Btn>}>
          <ExecView e={sel} onChange={afterResolve} />
        </Card>
      )}
      <LedgerCard app={app} session={session} tick={tick} reload={reload} />
      <Card title="Recovery history" icon={History} pad={false}>
        {!ex.data ? <Spinner /> : ex.data.length === 0 ? <Empty icon={ArrowLeftRight} title="No failovers or failbacks yet" /> : (
          <table>
            <thead><tr><th>#</th><th>Type</th><th>Status</th><th>Strategy</th><th>Pred. RTO</th><th>Actual RTO</th><th>Actual RPO</th><th>By</th><th>Started</th></tr></thead>
            <tbody>{ex.data.map((e) => (
              <tr key={e.id} className={`clickable ${sel?.id === e.id ? "selected" : ""}`} onClick={() => setSel(e)}>
                <td>{e.id}</td><td>{e.kind}</td><td><Badge kind={e.status === "completed" ? "ok" : "bad"}>{e.status}</Badge></td><td>{e.strategy || "–"}</td>
                <td>{fmt(e.predicted_rto_min)}</td><td>{fmt(e.actual_rto_min)}</td><td>{fmt(e.actual_rpo_min)}</td><td>{e.approved_by}</td><td className="small nowrap">{when(e.started_at)}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Card>
    </>
  );
}
