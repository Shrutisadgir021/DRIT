import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, Download, FileText, Lightbulb, ListChecks } from "lucide-react";
import { download } from "../api.js";
import { Badge, Btn, Card, Empty, resultKind, useAction, when } from "../ui.jsx";

const CAT_LABEL = { backup: "Backup", data: "Data consistency", infrastructure: "Infrastructure", network: "Network & dependencies",
  security: "Security & credentials", configuration: "Configuration", application: "Application (end-to-end)" };

export default function Readiness({ run }) {
  const act = useAction();
  const [filter, setFilter] = useState("problems");
  const [cat, setCat] = useState("all");
  if (!run) return <Card><Empty icon={ListChecks} title="Not validated yet">Run a full validation to assess recovery readiness.</Empty></Card>;
  const rd = run.readiness;
  const results = run.results.filter((r) => (filter === "all" || r.result !== "pass") && (cat === "all" || r.category === cat));
  const barColor = (v) => (v === null ? "#cbd5e1" : v >= 90 ? "#16a34a" : v >= 50 ? "#d97706" : "#dc2626");

  return (
    <>
      <div className="grid2">
        <Card title="Score breakdown" icon={ListChecks} subtitle={`Run #${run.id} · ${run.kind} · ${run.checks_executed}/${run.checks_total} checks executed · ${when(run.end_time)}`}
          actions={<>
            <Btn small icon={FileText} onClick={() => act(() => download(`/validation-runs/${run.id}/report?format=pdf`, `dri-validation-${run.id}.pdf`))}>PDF</Btn>
            <Btn small icon={Download} onClick={() => act(() => download(`/validation-runs/${run.id}/report?format=json`, `dri-validation-${run.id}.json`))}>JSON</Btn>
          </>}>
          <div className="bars">
            {Object.keys(CAT_LABEL).map((k) => {
              const v = rd.category_scores[k];
              return (
                <button key={k} className={`bar-row ${cat === k ? "sel" : ""}`} onClick={() => setCat(cat === k ? "all" : k)} title="Filter checks by this category">
                  <span>{CAT_LABEL[k]}</span>
                  <div className="bar"><div style={{ width: `${v ?? 0}%`, background: barColor(v) }} /></div>
                  <span className="num">{v ?? "n/a"}</span>
                </button>
              );
            })}
          </div>
          <div className="muted small mt">Trigger: {run.trigger}</div>
          <details className="mt"><summary>How the score is calculated</summary>
            <ul className="small">{rd.explanation.map((e) => <li key={e}>{e}</li>)}</ul>
            <p className="small muted">Check points: pass 100, warning 50, fail 0. A mandatory failure blocks recovery regardless of the score.</p>
          </details>
        </Card>
        <Card title="Blockers & recommended actions" icon={Lightbulb}>
          {rd.blockers.length === 0 && rd.scoped_blockers.length === 0 && (
            <div className="okmsg"><CheckCircle2 size={16} /> No mandatory blockers: recovery can be approved.</div>
          )}
          {rd.blockers.map((b) => <div key={b.check_id} className="blocker"><AlertTriangle size={16} /><div><b>Blocks recovery.</b> {b.message}</div></div>)}
          {rd.scoped_blockers.map((b) => (
            <div key={b.check_id} className="blocker scoped"><AlertTriangle size={16} /><div><b>Rules out {b.scope.join(", ")}.</b> {b.message}</div></div>
          ))}
          {rd.recommendations.length > 0 && (
            <>
              <h4>What to do</h4>
              <ol className="recs">{rd.recommendations.map((r) => <li key={r}>{r}</li>)}</ol>
            </>
          )}
        </Card>
      </div>
      <Card title="Validation checks" icon={ListChecks} pad={false} actions={
        <>
          {cat !== "all" && <Badge kind="info">{CAT_LABEL[cat]} <button className="link-btn" onClick={() => setCat("all")}>×</button></Badge>}
          <select aria-label="check filter" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="problems">Failed & warnings</option>
            <option value="all">All checks</option>
          </select>
        </>
      }>
        {results.length === 0 ? <Empty icon={CheckCircle2} title="Nothing to show">All checks in this view passed.</Empty> : (
          <table>
            <thead><tr><th>Result</th><th>Check</th><th>Component</th><th>Finding</th><th>Applies to</th><th>Ran</th></tr></thead>
            <tbody>
              {results.map((r) => (
                <tr key={r.check_id}>
                  <td><Badge kind={resultKind(r.result)}>{r.result}{r.mandatory && r.result === "fail" ? " · mandatory" : ""}</Badge></td>
                  <td><div>{r.name}</div><div className="mono small muted">{r.check_id}</div></td>
                  <td>{r.component || <span className="muted">environment</span>}</td>
                  <td>{r.message}{r.recommendation && r.result !== "pass" && <div className="rec-line">→ {r.recommendation}</div>}</td>
                  <td className="small">{Array.isArray(r.scope) ? r.scope.join(", ") : "all strategies"}</td>
                  <td>{r.executed ? <Badge kind="muted">this run</Badge> : <span className="muted small" title="Not affected by the change, carried over from the previous run">carried over</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
