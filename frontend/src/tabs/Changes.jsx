import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle, History, Radar, Save, Shuffle, Zap } from "lucide-react";
import { api, can, DEMO } from "../api.js";
import { Badge, Btn, Card, Decision, Empty, Err, Field, Spinner, ago, fmt, resultKind, statusKind, useAction, useAsync, useUI } from "../ui.jsx";

const QUICK = [
  ["Invalidate credential", "credential_valid", false, ["resource", "environment"]],
  ["Restore credential", "credential_valid", true, ["resource", "environment"]],
  ["Mark unavailable", "status", "down", ["resource"]],
  ["Mark healthy", "status", "healthy", ["resource"]],
  ["Block from recovery network", "reachable", false, ["resource"]],
  ["Recovery image missing", "can_start", false, ["resource"]],
  ["Bump schema version", "schema_version", "v2", ["resource"]],
  ["Remove failover DNS", "dns_configured", false, ["resource"]],
  ["Network down", "network_up", false, ["environment"]],
  ["Network up", "network_up", true, ["environment"]],
  ["Capacity 4 vCPU", "available_vcpu", 4, ["environment"]],
  ["Capacity 16 vCPU", "available_vcpu", 16, ["environment"]],
];

function DriftSinceApproval({ d, error }) {
  const subtitle = "Compared with the latest validation run that was approvable (simulated environment)";
  if (!d && error && DEMO) return null; // older recorded demos do not include this endpoint
  if (!d) return <Card title="Drift since last approval" icon={History} subtitle={subtitle}>{error ? <Err msg={error} /> : <Spinner />}</Card>;
  const ap = d.approved_run;
  const la = d.latest_run;
  return (
    <Card title="Drift since last approval" icon={History} subtitle={subtitle}>
      {!ap ? (
        <Empty icon={History} title="Never approved">
          {la ? <>No validation run has reached <b>Recovery approvable</b> yet. Latest run #{la.id}: <Decision d={la.final_decision} /></> : "Run a validation to create the first baseline."}
        </Empty>
      ) : (
        <>
          <div className="row wrap">
            <Badge kind="ok">approved run #{ap.id} · {ago(ap.end_time)}</Badge>
            {!d.same_run && <Badge kind="info">latest run #{la.id}</Badge>}
            <Decision d={d.decision.before} />→<Decision d={d.decision.after} />
            <Badge kind={d.readiness.delta < 0 ? "warn" : "muted"}>readiness {fmt(d.readiness.before, 1)} → {fmt(d.readiness.after, 1)}{d.readiness.delta ? ` (${d.readiness.delta > 0 ? "+" : ""}${fmt(d.readiness.delta, 1)})` : ""}</Badge>
          </div>
          <p className="muted small mt-s">{d.message}</p>
          {d.checks_changed.length > 0 && (
            <table className="mt-s">
              <thead><tr><th>Check</th><th>Component</th><th>At approval</th><th>Now</th></tr></thead>
              <tbody>{d.checks_changed.map((c) => (
                <tr key={c.check_id}>
                  <td><span className="mono small">{c.check_id}</span><div className="small muted">{c.name}</div></td>
                  <td className="small">{c.component || "–"}</td>
                  <td><Badge kind={resultKind(c.before)}>{c.before || "not run"}</Badge></td>
                  <td><Badge kind={resultKind(c.after)}>{c.after || "not run"}</Badge></td>
                </tr>
              ))}</tbody>
            </table>
          )}
          {d.changes.length > 0 && (
            <ul className="small mt-s">{d.changes.map((c) => (
              <li key={c.id}><Badge kind={c.source === "managed" ? "info" : "warn"}>{c.source}</Badge> {c.side} {c.target_type} #{c.target_id} <span className="mono">{c.change_type}</span>: <span className="mono">{JSON.stringify(c.old_value)} → {JSON.stringify(c.new_value)}</span></li>
            ))}</ul>
          )}
        </>
      )}
    </Card>
  );
}

export default function Changes({ app, session, reload, setRun, tick }) {
  const { refresh } = useUI();
  const act = useAction();
  const changes = useAsync(() => api.get(`/applications/${app.id}/changes`), [app.id, tick]);
  const drift = useAsync(() => api.get(`/applications/${app.id}/drift-since-approval`), [app.id, tick]);
  const [target, setTarget] = useState(`res:${app.components[0].key}:recovery`);
  const [mode, setMode] = useState("managed");
  const [text, setText] = useState("{}");
  const [out, setOut] = useState(null);

  const current = useMemo(() => {
    const [t, a, b] = target.split(":");
    if (t === "env") return { kind: "environment", id: app.environments[a].id, attrs: app.environments[a].attributes, label: `${a} environment` };
    const c = app.components.find((x) => x.key === a) || app.components[0];
    const r = c.resources[b];
    return { kind: "resource", id: r.id, attrs: r.attributes, label: `${c.name} (${b})` };
  }, [target, app]);
  const attrsJson = JSON.stringify(current.attrs, null, 2);
  useEffect(() => setText(attrsJson), [attrsJson]); // only reset the editor when the stored attributes really change

  const apply = async (patch, label) => {
    const path = mode === "managed" ? `/${current.kind === "resource" ? "resources" : "environments"}/${current.id}` : `/simulator/${current.kind}/${current.id}`;
    const r = await act(() => api.patch(path, { attributes: patch, note: label || "dashboard" }),
      (x) => (x.validation_run ? `Change detected → ${x.validation_run.kind} validation #${x.validation_run.id}`
        : x.tracked === false ? "Applied out-of-band (not tracked yet). Use Scan for drift, or wait for the scheduled scan." : x.note || "Applied"));
    if (!r) return;
    setOut(r);
    if (r.validation_run) setRun(r.validation_run);
    await reload();
    changes.reload();
    drift.reload();
  };
  const applyEditor = () => {
    let next;
    try { next = JSON.parse(text); } catch { return act(async () => { throw new Error("Attributes must be valid JSON"); }); }
    const patch = { ...next };
    Object.keys(current.attrs).forEach((k) => { if (!(k in next)) patch[k] = null; });
    delete patch.serving_traffic;
    return apply(patch, "attribute editor");
  };
  const scan = async () => {
    const r = await act(() => api.post(`/applications/${app.id}/changes/scan`), (x) => (x.changes.length ? `Drift scan found ${x.changes.length} change(s)` : "No drift detected"));
    if (!r) return;
    setOut(r);
    if (r.validation_run) setRun(r.validation_run);
    await reload();
    changes.reload();
    refresh();
  };
  const editable = can(session.role, "operator");
  const vr = out?.validation_run;

  return (
    <>
      {editable && (
        <div className="grid2">
          <Card title="Change the simulated infrastructure" icon={Shuffle} actions={<Btn icon={Radar} onClick={scan}>Scan for drift now</Btn>}>
            <div className="form-grid">
              <Field label="Target">
                <select aria-label="change target" value={target} onChange={(e) => setTarget(e.target.value)}>
                  <optgroup label="Environments">
                    <option value="env:primary">Primary environment ({app.primary})</option>
                    <option value="env:recovery">Recovery environment ({app.recovery})</option>
                  </optgroup>
                  <optgroup label="Component resources">
                    {app.components.flatMap((c) => ["primary", "recovery"].map((s) => <option key={`${c.key}${s}`} value={`res:${c.key}:${s}`}>{c.name} · {s}</option>))}
                  </optgroup>
                </select>
              </Field>
              <Field label="How the change happens" hint={mode === "managed" ? "DR-Intelligence is notified and runs targeted validation immediately." : "Like an edit in the cloud console: not tracked until a drift scan (scheduled every 60 s in the Docker stack)."}>
                <select aria-label="change mode" value={mode} onChange={(e) => setMode(e.target.value)}>
                  <option value="managed">Managed change</option>
                  <option value="oob">Out-of-band change</option>
                </select>
              </Field>
            </div>
            <h4>Quick changes</h4>
            <div className="row wrap">
              {QUICK.filter((q) => q[3].includes(current.kind)).map(([label, k, v]) => (
                <Btn key={label} small icon={Zap} onClick={() => apply({ [k]: v }, label)}>{label}</Btn>
              ))}
            </div>
          </Card>
          <Card title={`Attributes of ${current.label}`} icon={Shuffle} subtitle="Edit the simulated provider state directly">
            <textarea aria-label="attributes editor" rows={13} className="mono" value={text} onChange={(e) => setText(e.target.value)} />
            <div className="row mt">
              <Btn kind="primary" icon={Save} onClick={applyEditor} disabled={text === attrsJson}>Apply attributes</Btn>
              <span className="muted small">Secrets must be references such as <code>secret://…</code>; literal values are rejected.</span>
            </div>
          </Card>
        </div>
      )}
      {out && (out.validation_run || out.tracked === false || out.note) && (
        <Card title="Result" icon={Zap}>
          {out.tracked === false && <p className="muted">Applied out-of-band: DR-Intelligence was not told about it. Click <b>Scan for drift now</b> or wait for the scheduled scan.</p>}
          {out.note && !vr && <p className="muted">{out.note}</p>}
          {vr && (
            <>
              <div className="row wrap">
                <Badge kind="info">{vr.kind} validation #{vr.id}</Badge>
                <Badge kind="muted">{vr.checks_executed} of {vr.readiness?.targeted_plan?.checks_full_equivalent ?? vr.checks_total} checks executed</Badge>
                <Badge kind={statusKind(vr.readiness.status)}>{vr.readiness.score} · {vr.readiness.status}</Badge>
                <Decision d={vr.final_decision} />
              </div>
              {vr.readiness?.targeted_plan && <ul className="small mt-s">{vr.readiness.targeted_plan.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
              {vr.readiness.blockers.map((b) => <div key={b.check_id} className="blocker"><AlertTriangle size={16} /><div>{b.message}</div></div>)}
            </>
          )}
        </Card>
      )}
      <DriftSinceApproval d={drift.data} error={drift.error} />
      <Card title="Change events" icon={Shuffle} subtitle="managed = reported through DR-Intelligence · scan = found by drift detection" pad={false}>
        {!changes.data ? <Spinner /> : changes.data.length === 0 ? <Empty icon={Shuffle} title="No changes recorded yet" /> : (
          <table>
            <thead><tr><th>#</th><th>Source</th><th>Target</th><th>Side</th><th>Attribute</th><th>Old → new</th><th>Detected</th><th>Detection latency</th><th>Validation</th></tr></thead>
            <tbody>{changes.data.map((c) => (
              <tr key={c.id}>
                <td>{c.id}</td><td><Badge kind={c.source === "managed" ? "info" : "warn"}>{c.source}</Badge></td>
                <td className="small">{c.target_type} #{c.target_id}</td><td>{c.side}</td><td className="mono">{c.change_type}</td>
                <td className="mono small">{JSON.stringify(c.old_value)} → {JSON.stringify(c.new_value)}</td>
                <td className="small nowrap">{ago(c.detected_at)}</td>
                <td className="small">{c.detection_latency_ms < 1000 ? `${c.detection_latency_ms} ms` : `${(c.detection_latency_ms / 1000).toFixed(1)} s`}</td>
                <td>{c.validation_run_id ? `#${c.validation_run_id}` : "–"}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Card>
    </>
  );
}
