import React, { useState } from "react";
import { Download, FileCheck2, FileText, History, X } from "lucide-react";
import { api, download } from "../api.js";
import { Badge, Btn, Card, Decision, Empty, Json, Spinner, ago, statusKind, useAction, useAsync } from "../ui.jsx";

export default function Evidence({ app, tick }) {
  const act = useAction();
  const runs = useAsync(() => api.get(`/applications/${app.id}/validation-runs?limit=100`), [app.id, tick]);
  const ev = useAsync(() => api.get(`/applications/${app.id}/evidence`), [app.id, tick]);
  const [chain, setChain] = useState(null);
  const [detail, setDetail] = useState(null);
  const [kind, setKind] = useState("all");
  const runRows = (runs.data || []).filter((r) => kind === "all" || r.kind === kind);

  return (
    <>
      <Card title="Validation history & reports" icon={History} pad={false} actions={
        <select aria-label="run kind" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="all">All runs</option><option value="full">Full only</option><option value="targeted">Targeted only</option>
        </select>
      }>
        {!runs.data ? <Spinner /> : runRows.length === 0 ? <Empty title="No validation runs" /> : (
          <div className="scroll-y">
            <table>
              <thead><tr><th>#</th><th>Kind</th><th>Trigger</th><th>Checks run</th><th>Readiness</th><th>Decision</th><th>Strategy</th><th>When</th><th>Report</th></tr></thead>
              <tbody>{runRows.map((r) => (
                <tr key={r.id}>
                  <td>{r.id}</td><td><Badge kind={r.kind === "full" ? "muted" : "info"}>{r.kind}</Badge></td><td className="small">{r.trigger}</td>
                  <td>{r.checks_executed}/{r.checks_total}</td>
                  <td>{r.readiness && <Badge kind={statusKind(r.readiness.status)}>{r.readiness.score}</Badge>}</td>
                  <td><Decision d={r.final_decision} /></td><td className="small">{r.selected_strategy || "–"}</td>
                  <td className="small nowrap">{ago(r.end_time)}</td>
                  <td className="nowrap">
                    <Btn small icon={FileText} onClick={() => act(() => download(`/validation-runs/${r.id}/report?format=pdf`, `dri-validation-${r.id}.pdf`))}>PDF</Btn>
                    <Btn small icon={Download} onClick={() => act(() => download(`/validation-runs/${r.id}/report?format=json`, `dri-validation-${r.id}.json`))}>JSON</Btn>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      <Card title="Evidence records" icon={FileCheck2} subtitle="Append-only SHA-256 hash chain; click a record to inspect its payload" pad={false} actions={
        <>
          {chain && <Badge kind={chain.valid ? "ok" : "bad"}>{chain.valid ? `chain intact · ${chain.records_checked} records` : `TAMPERED at #${chain.first_invalid_id}`}</Badge>}
          <Btn small kind="primary" icon={FileCheck2} onClick={async () => setChain(await act(() => api.get("/evidence-chain/verify")))}>Verify chain integrity</Btn>
        </>
      }>
        {!ev.data ? <Spinner /> : ev.data.length === 0 ? <Empty title="No evidence yet" /> : (
          <div className="scroll-y">
            <table>
              <thead><tr><th>#</th><th>Type</th><th>Reference</th><th>Result</th><th>Record hash</th><th>Previous hash</th><th>When</th></tr></thead>
              <tbody>{ev.data.map((e) => (
                <tr key={e.id} className={`clickable ${detail?.id === e.id ? "selected" : ""}`} onClick={async () => setDetail(await act(() => api.get(`/evidence/${e.id}`)))}>
                  <td>{e.id}</td><td>{e.evidence_type}</td><td className="small">{e.ref_type} #{e.ref_id}</td><td className="small">{e.result}</td>
                  <td className="mono small">{e.record_hash.slice(0, 12)}…</td><td className="mono small muted">{e.prev_hash.slice(0, 12)}…</td>
                  <td className="small nowrap">{ago(e.created_at)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
      {detail && <Card title={`Evidence #${detail.id} · ${detail.evidence_type}`} icon={FileCheck2} actions={<button className="icon-btn" onClick={() => setDetail(null)}><X size={16} /></button>}><Json value={detail} /></Card>}
    </>
  );
}
