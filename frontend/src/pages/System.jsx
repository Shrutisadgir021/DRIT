import React, { useState } from "react";
import { Activity, CheckCircle2, Cpu, Database, ExternalLink, FileCheck2, History, PlayCircle, Radar, Server } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Empty, Err, Spinner, Stat, Toggle, useAction, useAsync, useUI, when } from "../ui.jsx";

export default function SystemPage({ session }) {
  const { tick, refresh } = useUI();
  const act = useAction();
  const sys = useAsync(() => api.get("/system"), [tick]);
  const stats = useAsync(() => api.get("/stats"), [tick]);
  const isAdmin = can(session.role, "admin");
  const auditLog = useAsync(() => (isAdmin ? api.get("/audit?limit=150") : Promise.resolve(null)), [tick, isAdmin]);
  const [chain, setChain] = useState(null);
  const [lastJob, setLastJob] = useState(null);
  const [mine, setMine] = useState(false);

  if (sys.error && !sys.data) return <Err msg={sys.error} />;
  if (!sys.data) return <Spinner />;
  const s = sys.data;
  const j = s.jobs;

  const runJob = async (name) => {
    const r = await act(() => api.post(`/jobs/run/${name}`), (x) => (x.mode === "queued" ? `Queued on worker: ${x.job}` : `Done: ${x.job}`));
    if (!r) return;
    setLastJob(r);
    if (r.mode === "queued") {
      for (let i = 0; i < 20; i++) {
        await new Promise((res) => setTimeout(res, 1000));
        const st = await api.get(`/jobs/${r.job_id}`);
        if (st.status === "SUCCESS" || st.status === "FAILURE") { setLastJob({ ...r, ...st }); break; }
      }
    }
    refresh();
  };

  const logRows = (auditLog.data || []).filter((l) => !mine || l.actor === session.username);
  return (
    <>
      <div className="page-head">
        <div><h1>System & background jobs</h1><p className="muted">Platform health, continuous validation, evidence integrity and the audit trail.</p></div>
      </div>
      <div className="stats">
        <Stat label="Database" value={s.database === "postgresql" ? "PostgreSQL" : "SQLite"} icon={Database} kind="ok" sub={s.database === "postgresql" ? "Docker stack" : "local mode"} />
        <Stat label="Background jobs" value={j.enabled ? (j.broker_ok ? "Celery + Redis" : "broker offline") : "in-process"} icon={Cpu}
          kind={j.enabled ? (j.broker_ok && j.workers?.length ? "ok" : "bad") : undefined} sub={j.enabled ? `${j.workers?.length || 0} worker(s) online` : "no scheduler in local mode"} />
        <Stat label="Validation runs" value={stats.data?.validation_runs ?? "–"} icon={CheckCircle2} />
        <Stat label="Simulations" value={stats.data?.simulations ?? "–"} icon={Radar} />
        <Stat label="Evidence records" value={stats.data?.evidence_records ?? "–"} icon={FileCheck2} />
      </div>

      <div className="grid2">
        <Card title="Continuous validation" icon={History} subtitle={j.enabled ? "Celery beat schedule" : "Scheduler runs only in the Docker stack"}>
          {j.enabled ? (
            <ul className="plain">
              <li>Drift scan of every application every <b>{j.schedule?.drift_scan_seconds} s</b>: detects out-of-band changes and runs targeted validation.</li>
              <li>Full validation of every application every <b>{j.schedule?.full_validation_minutes} min</b>.</li>
              <li>Workers: {(j.workers || []).map((w) => <Badge key={w} kind="ok">{w}</Badge>)}{!j.workers?.length && <Badge kind="bad">none online</Badge>}</li>
            </ul>
          ) : <p className="muted">{j.reason}. You can still run the same jobs on demand below.</p>}
          {isAdmin ? (
            <div className="row wrap mt">
              <Btn kind="primary" icon={PlayCircle} onClick={() => runJob("drift-scan")}>Run drift scan now</Btn>
              <Btn icon={PlayCircle} onClick={() => runJob("full-validation")}>Run full validation now</Btn>
            </div>
          ) : <p className="muted small mt">An admin can run these jobs on demand.</p>}
          {lastJob && (
            <div className="job-result mt">
              <div className="row wrap"><Badge kind="info">{lastJob.mode}</Badge>{lastJob.status && <Badge kind={lastJob.status === "SUCCESS" ? "ok" : "warn"}>{lastJob.status}</Badge>}<span className="small">{lastJob.job}</span></div>
              {(lastJob.result || []).map((r) => (
                <div key={r.application_id} className="small mono">app #{r.application_id}: {r.skipped ? `skipped (${r.skipped})` : r.final_decision || `${r.changes} change(s)`}{r.validation_run_id ? ` → run #${r.validation_run_id}` : ""}</div>
              ))}
            </div>
          )}
        </Card>
        <Card title="Evidence integrity & tools" icon={FileCheck2}>
          <p className="small">Every validation, simulation, backup check and recovery is appended to a SHA-256 hash chain. Changing any stored record breaks the chain.</p>
          <div className="row wrap">
            <Btn kind="primary" icon={FileCheck2} onClick={async () => setChain(await act(() => api.get("/evidence-chain/verify")))}>Verify evidence chain</Btn>
            {chain && <Badge kind={chain.valid ? "ok" : "bad"}>{chain.valid ? `intact · ${chain.records_checked} records` : `TAMPERED at record #${chain.first_invalid_id}`}</Badge>}
          </div>
          <div className="tool-links mt">
            <a className="btn" href={s.links.api_docs} target="_blank" rel="noreferrer"><Server size={15} /> API docs <ExternalLink size={12} /></a>
            <a className="btn" href={s.links.metrics} target="_blank" rel="noreferrer"><Activity size={15} /> Raw metrics <ExternalLink size={12} /></a>
            {s.links.grafana && <a className="btn" href={s.links.grafana} target="_blank" rel="noreferrer"><Activity size={15} /> Grafana dashboard <ExternalLink size={12} /></a>}
            {s.links.prometheus && <a className="btn" href={s.links.prometheus} target="_blank" rel="noreferrer"><Activity size={15} /> Prometheus <ExternalLink size={12} /></a>}
          </div>
          <p className="muted small mt">Version {s.version} · mode: {s.mode}</p>
        </Card>
      </div>

      {isAdmin && (
        <Card title="Audit log" icon={History} subtitle="Privileged and state-changing actions" actions={<Toggle checked={mine} onChange={setMine} label="Only mine" />} pad={false}>
          {!auditLog.data ? <Spinner /> : logRows.length === 0 ? <Empty title="No entries" /> : (
            <div className="scroll-y">
              <table>
                <thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Target</th><th>Outcome</th></tr></thead>
                <tbody>{logRows.map((l) => (
                  <tr key={l.id}><td className="small nowrap">{when(l.timestamp)}</td><td>{l.actor === "scheduler" ? <Badge kind="info">scheduler</Badge> : l.actor}</td>
                    <td className="mono small">{l.action}</td><td className="small">{l.target}</td>
                    <td><Badge kind={l.outcome === "denied" ? "bad" : "muted"}>{l.outcome}</Badge></td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </>
  );
}
