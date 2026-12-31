import React, { useState } from "react";
import { Boxes, PlusCircle, Search } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Card, Empty, Err, Spinner, ago, statusKind, useAsync, useUI } from "../ui.jsx";

export default function Applications({ session }) {
  const { tick } = useUI();
  const { data, error } = useAsync(() => api.get("/applications"), [tick]);
  const [q, setQ] = useState("");
  const rows = (data || []).filter((a) => `${a.name} ${a.owner}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <div className="page-head">
        <div><h1>Applications</h1><p className="muted">Registered workloads with a primary (AWS) and recovery (Azure) environment.</p></div>
        {can(session.role, "operator") && <a className="btn primary" href="#/register"><PlusCircle size={15} /> Register application</a>}
      </div>
      <Card title={`${rows.length} application${rows.length === 1 ? "" : "s"}`} icon={Boxes} actions={
        <div className="search"><Search size={15} /><input placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      } pad={false}>
        <Err msg={error} />
        {!data ? <Spinner /> : rows.length === 0 ? <Empty icon={Boxes} title="No matching applications" /> : (
          <table>
            <thead><tr><th>Name</th><th>Owner</th><th>Primary</th><th>Recovery</th><th>Components</th><th>Serving from</th><th>Readiness</th><th>Assessed</th></tr></thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id} className="clickable" onClick={() => (window.location.hash = `#/apps/${a.id}`)}>
                  <td><a href={`#/apps/${a.id}`}><b>{a.name}</b></a></td>
                  <td>{a.owner || <span className="muted">–</span>}</td>
                  <td>{a.primary}</td>
                  <td>{a.recovery}</td>
                  <td>{a.components}</td>
                  <td><Badge kind={a.active_site === "primary" ? "ok" : "warn"}>{a.active_site}</Badge></td>
                  <td>{a.readiness ? <Badge kind={statusKind(a.readiness.status)}>{a.readiness.score} · {a.readiness.status}</Badge> : <span className="muted">not validated</span>}</td>
                  <td className="muted small">{ago(a.readiness?.at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
