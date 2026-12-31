import React, { useState } from "react";
import { DatabaseBackup, HardDrive, PlusCircle, ShieldCheck } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Empty, ago, resultKind, useAction, when } from "../ui.jsx";

const kb = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${(b / 1024).toFixed(1)} KB`);

function RestoreReport({ r, close }) {
  const t = r.restore_test;
  const kind = r.result === "valid" ? "ok" : r.result === "legacy" ? "warn" : "bad";
  return (
    <Card title={`Restore test of backup #${r.backup.id}`} icon={DatabaseBackup} actions={<Btn small onClick={close}>Close</Btn>}>
      <div className="row wrap">
        <Badge kind={kind}>{r.result === "valid" ? "trusted" : r.result === "legacy" ? "restorable, content not verifiable" : "NOT trusted"}</Badge>
        <Badge kind={r.checksum.valid ? "ok" : "bad"}>SHA-256 {r.checksum.valid ? "matches" : "mismatch"}</Badge>
        {t && <span className="small muted">{t.restored_rows} rows restored in {t.restore_ms} ms · recovery point {when(t.recovery_point)} · data loss if restored now ≈ {t.measured_rpo_min} min</span>}
      </div>
      {t && (
        <p className="small">
          Restore database: <Badge kind={t.engine === "postgresql" ? "ok" : "warn"}>{t.engine_label}</Badge>
          {t.timings && <span className="muted"> · measured: create {t.timings.create_ms} ms, restore {t.timings.restore_ms} ms,
            verify {t.timings.verify_ms} ms, transactions {t.timings.transactions_ms} ms, drop {t.timings.drop_ms} ms
            {t.timings.cleanup && (t.timings.cleanup.database_dropped && t.timings.cleanup.role_dropped ? " · scratch database and role dropped" : " · CLEANUP INCOMPLETE (sweeper will retry)")}</span>}
        </p>
      )}
      {!t && <p className="bad-text">The checksum does not match, so the restore was not attempted.</p>}
      {t && (
        <div className="grid2 mt">
          <div>
            <h4>Data checks on the restored database</h4>
            <table><tbody>{t.checks.map((c) => (
              <tr key={c.id}><td><Badge kind={resultKind(c.status)}>{c.status}</Badge></td><td>{c.name}<div className="muted small">{c.detail}</div></td></tr>
            ))}</tbody></table>
          </div>
          <div>
            <h4>Application test transactions (rolled back)</h4>
            {t.transactions.length === 0 ? <p className="muted small">Not run: the restore failed.</p> : (
              <table><tbody>{t.transactions.map((x) => (
                <tr key={x.name}><td><Badge kind={resultKind(x.status)}>{x.status}</Badge></td><td>{x.name}<div className="muted small">{x.detail} · {x.ms} ms</div></td></tr>
              ))}</tbody></table>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}

export default function Backups({ app, run, setRun, reload, session }) {
  const act = useAction();
  const [verified, setVerified] = useState({});
  const [report, setReport] = useState(null);
  const data = app.components.filter((c) => c.type === "database" || c.type === "storage");
  const op = can(session.role, "operator");
  const rpo = app.policy.max_rpo_min;
  if (!data.length) return <Card><Empty icon={HardDrive} title="No data components">Only database and storage components have backups.</Empty></Card>;

  return (
    <>
      <p className="muted">Each backup is a real file on disk with a recorded SHA-256 checksum. <b>Verify</b> re-reads the file and compares
        the checksum, so a file changed or lost after the backup is detected. A checksum cannot tell whether the data inside was complete when it
        was written. <b>Restore test</b> does: it restores the dump into an isolated database, compares row count, content hash and ledger
        total with the manifest the source wrote at backup time, and runs test transactions. Validation runs the restore test on every latest backup.</p>
      {report && <RestoreReport r={report} close={() => setReport(null)} />}
      {data.map((c) => {
        const latest = c.backups[0];
        const ageMin = latest ? (Date.now() - new Date(latest.recovery_point).getTime()) / 60000 : null;
        const check = run?.results.find((r) => r.check_id === `backup.integrity:${c.key}`);
        const rcheck = run?.results.find((r) => r.check_id === `backup.restore_test:${c.key}`);
        return (
          <Card key={c.id} title={c.name} icon={HardDrive}
            subtitle={`${c.type} · ${c.data_size_gb} GB · ${c.backups.length} recovery point(s)`}
            actions={op && <Btn kind="primary" icon={PlusCircle} onClick={async () => {
              const r = await act(() => api.post(`/applications/${app.id}/backups`, { component: c.key }), (x) => `Backup #${x.backup.id} created and validated`);
              if (r) await reload();
            }}>Take backup now</Btn>} pad={false}>
            <div className="card-body row wrap">
              {latest ? <>
                <Badge kind={ageMin <= rpo ? "ok" : "warn"}>latest {ago(latest.recovery_point)}</Badge>
                {ageMin > rpo && <span className="small muted">older than the {rpo} min RPO: backup restoration would lose more data than allowed</span>}
              </> : <Badge kind="bad">no backups</Badge>}
              {check && <Badge kind={check.result === "pass" ? "ok" : "bad"}>integrity check: {check.result}</Badge>}
              {rcheck && <Badge kind={resultKind(rcheck.result)} title={rcheck.message}>restore test: {rcheck.result}</Badge>}
            </div>
            <table>
              <thead><tr><th>#</th><th>Recovery point</th><th>File</th><th>Size</th><th>SHA-256</th><th>Integrity</th><th>Last verified</th><th /></tr></thead>
              <tbody>{c.backups.map((b) => {
                const v = verified[b.id];
                const status = v?.integrity_status || b.integrity_status;
                return (
                  <tr key={b.id}>
                    <td>{b.id}</td><td className="small nowrap">{when(b.recovery_point)}</td>
                    <td className="mono small">{b.file}</td><td className="small">{kb(b.size_bytes)}</td>
                    <td className="mono small" title={b.sha256}>{b.sha256.slice(0, 16)}…</td>
                    <td><Badge kind={status === "valid" ? "ok" : status === "invalid" ? "bad" : "muted"}>{status}</Badge></td>
                    <td className="small">{ago(v?.last_verified_at || b.last_verified_at)}</td>
                    <td className="nowrap">{op && <>
                      <Btn small icon={ShieldCheck} onClick={async () => {
                        const r = await act(() => api.post(`/backups/${b.id}/verify`), (x) => `Backup #${b.id}: ${x.integrity_status} (SHA-256 ${x.verification.actual_sha256 === b.sha256 ? "matches" : "MISMATCH"})`);
                        if (r) setVerified({ ...verified, [b.id]: r });
                      }}>Verify</Btn>{" "}
                      <Btn small icon={DatabaseBackup} onClick={async () => {
                        const r = await act(() => api.post(`/backups/${b.id}/restore-test`), (x) => `Backup #${b.id} restore test: ${x.result}`);
                        if (r) { setReport(r); window.scrollTo({ top: 0, behavior: "smooth" }); }
                      }}>Restore test</Btn>
                    </>}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          </Card>
        );
      })}
    </>
  );
}
