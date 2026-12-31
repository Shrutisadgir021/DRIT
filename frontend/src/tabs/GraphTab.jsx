import React, { useMemo, useState } from "react";
import { Background, Controls, MarkerType, Position, ReactFlow } from "@xyflow/react";
import { Flame, GitBranch, Link2, ListOrdered, Plus, Route, ScanSearch, Trash2, X, Zap } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Err, Spinner, useAction, useAsync, useUI } from "../ui.jsx";

const TYPE_ICON = { compute: "⚙", database: "🛢", storage: "📦", identity: "🔑", external_api: "🌐" };

function ComponentPanel({ comp, close }) {
  const side = (s) => comp.resources[s]?.attributes || {};
  return (
    <Card title={`${TYPE_ICON[comp.type]} ${comp.name}`} subtitle={`${comp.type} · key ${comp.key}`} actions={<button className="icon-btn" onClick={close}><X size={16} /></button>}>
      <div className="grid2 tight">
        {["primary", "recovery"].map((s) => (
          <div key={s}>
            <h4>{s} resource</h4>
            <table className="kv"><tbody>
              {Object.entries(side(s)).map(([k, v]) => (
                <tr key={k}><td className="mono small">{k}</td><td className="small mono">{typeof v === "object" ? JSON.stringify(v) : String(v)}</td></tr>
              ))}
            </tbody></table>
          </div>
        ))}
      </div>
      <p className="small muted">Required config: {comp.required_config.join(", ") || "none"} · recovery vCPU {comp.recovery_vcpu} · data {comp.data_size_gb} GB.
        Change these attributes in <a href={`#/apps/${comp.app_id}/changes`}>Changes & drift</a> or <a href={`#/apps/${comp.app_id}/settings`}>Settings</a>.</p>
    </Card>
  );
}

function DependencyAnalysis({ app, tick }) {
  const act = useAction();
  const { data: a, error } = useAsync(() => api.get(`/applications/${app.id}/dependency-analysis`), [app.id, tick]);
  const [failed, setFailed] = useState([]);
  const [imp, setImp] = useState(null);
  const availKind = (x) => (x === "available" ? "ok" : x === "degraded" ? "warn" : "bad");
  if (error && !a) return <Err msg={error} />;
  if (!a) return <Spinner />;
  const d = a.discovery;
  return (
    <>
      <div className="grid2">
        <Card title="Dependency discovery from configuration" icon={ScanSearch} subtitle={d.method}>
          <div className="row wrap">
            <Badge kind="ok">{d.confirmed.length} declared and confirmed</Badge>
            <Badge kind={d.undeclared.length ? "warn" : "ok"}>{d.undeclared.length} found but not declared</Badge>
            <Badge kind={d.not_evidenced.length ? "info" : "muted"}>{d.not_evidenced.length} declared without config evidence</Badge>
          </div>
          <table className="mt">
            <thead><tr><th>Dependency</th><th>Status</th><th>Evidence</th></tr></thead>
            <tbody>
              {d.undeclared.map((x) => <tr key={`u${x.source}${x.target}`}><td><b>{x.source}</b> → <b>{x.target}</b></td><td><Badge kind="warn">undeclared</Badge></td><td className="mono small">{x.evidence.join(", ")}</td></tr>)}
              {d.confirmed.map((x) => <tr key={`c${x.source}${x.target}`}><td><b>{x.source}</b> → <b>{x.target}</b></td><td><Badge kind="ok">confirmed</Badge> <span className="muted small">{x.criticality}</span></td><td className="mono small">{x.evidence.join(", ")}</td></tr>)}
              {d.not_evidenced.map((x) => <tr key={`n${x.source}${x.target}`}><td><b>{x.source}</b> → <b>{x.target}</b></td><td><Badge kind="info">no evidence</Badge></td><td className="muted small">no configuration setting points at {x.target}</td></tr>)}
            </tbody>
          </table>
          <p className="muted small">Undeclared dependencies are missing from the recovery order, so readiness raises a warning for each one. Discovery is a heuristic: review each suggestion.</p>
        </Card>
        <Card title="Single points of failure & critical path" icon={Route}>
          <p>Single points of failure: {a.single_points_of_failure.length ? a.single_points_of_failure.map((k) => <Badge key={k} kind="bad">{k}</Badge>) : <Badge kind="ok">none</Badge>}</p>
          {a.critical_path && (
            <p>Recovery critical path ({a.critical_path_strategy?.replace("_", " ")}): <b>{a.critical_path.path.join(" → ")}</b> · {a.critical_path.minutes} min of component start-up that cannot run in parallel.</p>
          )}
          {a.issues.filter((i) => i.severity === "warn").length > 0 && (
            <><h4>Graph warnings</h4><ul className="small">{a.issues.filter((i) => i.severity === "warn").map((i) => <li key={i.issue}>{i.issue}</li>)}</ul></>
          )}
          {a.issues.filter((i) => i.severity === "info" && !i.issue.includes("single point")).length > 0 && (
            <><h4>Notes</h4><ul className="small">{a.issues.filter((i) => i.severity === "info" && !i.issue.includes("single point")).map((i) => <li key={i.issue}>{i.issue}</li>)}</ul></>
          )}
        </Card>
      </div>
      <div className="grid2">
        <Card title="Blast radius of each component" icon={Flame} subtitle="What becomes unavailable if this component fails alone" pad={false}>
          <table>
            <thead><tr><th>Component</th><th>Application</th><th>Unavailable</th><th>Degraded</th></tr></thead>
            <tbody>{a.blast_radius.map((r) => (
              <tr key={r.component}><td><b>{r.name}</b></td><td><Badge kind={availKind(r.application_availability)}>{r.application_availability}</Badge></td>
                <td className="small">{r.unavailable.join(", ") || "–"} <span className="muted">({r.impact_pct}%)</span></td><td className="small">{r.degraded.join(", ") || "–"}</td></tr>
            ))}</tbody>
          </table>
        </Card>
        <Card title="What-if: fail several components" icon={Zap}>
          <div className="row wrap">
            {app.components.map((c) => (
              <label key={c.key} className="check"><input type="checkbox" checked={failed.includes(c.key)}
                onChange={(e) => setFailed(e.target.checked ? [...failed, c.key] : failed.filter((k) => k !== c.key))} /> {c.name}</label>
            ))}
          </div>
          <div className="row mt"><Btn kind="primary" icon={Zap} disabled={!failed.length} onClick={async () => {
            const r = await act(() => api.post(`/applications/${app.id}/impact`, { failed }));
            if (r) setImp(r);
          }}>Show impact</Btn></div>
          {imp && (
            <table className="kv mt"><tbody>
              <tr><td>Application</td><td><Badge kind={availKind(imp.application_availability)}>{imp.application_availability}</Badge></td></tr>
              <tr><td>Unavailable</td><td>{imp.unavailable.join(", ") || "none"}</td></tr>
              <tr><td>Degraded</td><td>{imp.degraded.join(", ") || "none"}</td></tr>
              <tr><td>Still available</td><td>{imp.still_available.join(", ") || "none"}</td></tr>
              <tr><td>Entry points lost</td><td>{imp.entry_points_lost.join(", ") || "none"}</td></tr>
            </tbody></table>
          )}
        </Card>
      </div>
    </>
  );
}

export default function GraphTab({ app, session, reload: reloadApp, tick }) {
  const { confirm } = useUI();
  const act = useAction();
  const { data: g, error, reload } = useAsync(() => api.get(`/applications/${app.id}/graph`), [app.id, tick]);
  const [side, setSide] = useState("recovery");
  const [dep, setDep] = useState({ source: "", target: "", criticality: "critical" });
  const [selected, setSelected] = useState(null);

  const { nodes, edges } = useMemo(() => {
    if (!g) return { nodes: [], edges: [] };
    const stageOf = {};
    g.recovery_stages.forEach((s, i) => s.forEach((k) => (stageOf[k] = i)));
    const n = g.recovery_stages.length;
    const rowIdx = {};
    const nodes = g.nodes.map((nd) => {
      const st = stageOf[nd.key];
      rowIdx[st] = (rowIdx[st] ?? -1) + 1;
      const up = side === "primary" ? nd.primary_available : nd.recovery_available;
      return {
        id: String(nd.id),
        position: { x: (n - 1 - st) * 300, y: rowIdx[st] * 125 },
        sourcePosition: Position.Right,
        targetPosition: Position.Left,
        data: {
          label: (
            <div className="node-label">
              <div className="node-name">{TYPE_ICON[nd.type]} {nd.name}</div>
              <div className="node-meta">{nd.type}{nd.critical ? " · critical" : " · optional"}{nd.entry_point ? " · entry point" : ""}</div>
              <div className={`node-state ${up ? "up" : "down"}`}>{up ? "● available" : "● UNAVAILABLE"}</div>
            </div>
          ),
        },
        style: { border: `2px solid ${up ? "#16a34a" : "#dc2626"}`, background: up ? "#f0fdf4" : "#fef2f2", width: 210, borderRadius: 10, padding: 8 },
      };
    });
    const edges = g.edges.map((e) => ({
      id: String(e.id), source: String(e.source), target: String(e.target), label: e.criticality,
      type: "smoothstep", markerEnd: { type: MarkerType.ArrowClosed },
      style: e.criticality === "optional" ? { strokeDasharray: "6 4" } : { strokeWidth: 2, stroke: "#334155" },
    }));
    return { nodes, edges };
  }, [g, side]);

  if (error && !g) return <Err msg={error} />;
  if (!g) return <Spinner />;
  const impact = side === "primary" ? g.primary_impact : g.recovery_impact;
  const keys = app.components.map((c) => c.key);
  const selComp = selected && app.components.find((c) => String(c.id) === selected);
  const afterChange = async () => { await reloadApp(); reload(); };
  const availKind = (a) => (a === "available" ? "ok" : a === "degraded" ? "warn" : "bad");

  return (
    <>
      <Card title="Application dependency graph" icon={GitBranch} subtitle="Click a component to inspect its simulated resources" actions={
        <select aria-label="health side" value={side} onChange={(e) => setSide(e.target.value)}>
          <option value="recovery">Health in recovery cloud ({app.recovery})</option>
          <option value="primary">Health in primary cloud ({app.primary})</option>
        </select>
      }>
        <div className="flow">
          <ReactFlow nodes={nodes} edges={edges} fitView nodesConnectable={false} onNodeClick={(_, n) => setSelected(n.id)}>
            <Background /><Controls showInteractive={false} />
          </ReactFlow>
        </div>
        <p className="muted small">Arrow = "depends on". Solid = critical, dashed = optional. Columns are recovery stages; the rightmost column recovers first.</p>
      </Card>
      {selComp && <ComponentPanel comp={{ ...selComp, app_id: app.id }} close={() => setSelected(null)} />}
      <div className="grid2">
        <Card title="Recovery sequence" icon={ListOrdered}>
          <ol className="stages">{g.recovery_stages.map((s, i) => <li key={i}><b>Stage {i + 1}</b> {s.map((k) => <Badge key={k} kind={g.critical_components.includes(k) ? "info" : "muted"}>{k}</Badge>)}</li>)}</ol>
          <div className="small muted">Blue = critical path. Entry points: {g.entry_points.join(", ")}</div>
        </Card>
        <Card title={`Availability if failing over now (${side})`} icon={Link2}>
          <p>Application: <Badge kind={availKind(impact.application_availability)}>{impact.application_availability}</Badge></p>
          <table className="kv"><tbody>
            <tr><td>Failed</td><td>{impact.failed.join(", ") || "none"}</td></tr>
            <tr><td>Unavailable (critical path)</td><td>{impact.unavailable.join(", ") || "none"}</td></tr>
            <tr><td>Degraded (optional path)</td><td>{impact.degraded.join(", ") || "none"}</td></tr>
          </tbody></table>
        </Card>
      </div>
      <DependencyAnalysis app={app} tick={tick} />
      <Card title="Dependencies" icon={GitBranch} pad={false}>
        {can(session.role, "operator") && (
          <div className="card-body row wrap">
            <select aria-label="dependency source" value={dep.source} onChange={(e) => setDep({ ...dep, source: e.target.value })}>
              <option value="">source…</option>{keys.map((k) => <option key={k}>{k}</option>)}
            </select>
            <span className="muted">depends on</span>
            <select aria-label="dependency target" value={dep.target} onChange={(e) => setDep({ ...dep, target: e.target.value })}>
              <option value="">target…</option>{keys.map((k) => <option key={k}>{k}</option>)}
            </select>
            <select aria-label="dependency criticality" value={dep.criticality} onChange={(e) => setDep({ ...dep, criticality: e.target.value })}>
              <option>critical</option><option>optional</option>
            </select>
            <Btn kind="primary" icon={Plus} disabled={!dep.source || !dep.target} onClick={async () => {
              if (await act(() => api.post(`/applications/${app.id}/dependencies`, dep), `Added ${dep.source} → ${dep.target}; re-validated`)) {
                setDep({ source: "", target: "", criticality: "critical" });
                afterChange();
              }
            }}>Add dependency</Btn>
          </div>
        )}
        <table>
          <thead><tr><th>Source</th><th /><th>Target</th><th>Criticality</th><th /></tr></thead>
          <tbody>{app.dependencies.map((d) => (
            <tr key={d.id}><td><b>{d.source}</b></td><td className="muted">depends on</td><td><b>{d.target}</b></td>
              <td><Badge kind={d.criticality === "critical" ? "info" : "muted"}>{d.criticality}</Badge></td>
              <td className="right">{can(session.role, "operator") && <Btn small kind="danger" icon={Trash2} onClick={async () => {
                if (!(await confirm({ title: `Remove ${d.source} → ${d.target}?`, body: "The application will be re-validated without this dependency.", danger: true, confirmText: "Remove" }))) return;
                if (await act(() => api.del(`/applications/${app.id}/dependencies/${d.id}`), "Dependency removed; re-validated")) afterChange();
              }}>Remove</Btn>}</td></tr>
          ))}</tbody>
        </table>
      </Card>
    </>
  );
}
