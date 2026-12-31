import React from "react";
import { Activity, AlertTriangle, ArrowLeftRight, Boxes, CheckCircle2, Clock, PlayCircle, ShieldAlert } from "lucide-react";
import { api, can } from "../api.js";
import {
  Badge, Btn, Card, Decision, Empty, Err, ScoreRing, Spinner, Stat, ago, statusKind, useAction, useAsync, useUI,
} from "../ui.jsx";

const ACTIVITY_LABEL = {
  validation_full: "Full validation", validation_targeted: "Targeted validation", simulation: "Failure simulation",
  failover: "Failover", failback: "Failback", backup_verification: "Backup verification",
};

export default function Overview({ session }) {
  const { tick, refresh } = useUI();
  const act = useAction();
  const { data, error } = useAsync(() => api.get("/overview"), [tick]);
  if (error && !data) return <Err msg={error} />;
  if (!data) return <Spinner />;
  const apps = data.applications;
  const approved = apps.filter((a) => a.final_decision === "RECOVERY_APPROVABLE").length;
  const blocked = apps.filter((a) => a.final_decision && a.final_decision !== "RECOVERY_APPROVABLE").length;
  const inRecovery = apps.filter((a) => a.active_site === "recovery").length;
  const never = apps.filter((a) => !a.last_validation).length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Recovery overview</h1>
          <p className="muted">Can each application recover right now, and with which strategy?</p>
        </div>
        {can(session.role, "admin") && (
          <Btn kind="primary" icon={PlayCircle} onClick={async () => {
            await act(() => api.post("/jobs/run/full-validation"), (r) => (r.mode === "queued" ? "Validation of all applications queued on the worker" : "All applications re-validated"));
            refresh();
            setTimeout(refresh, 2000); // queued jobs finish on the worker a moment later
          }}>Validate all now</Btn>
        )}
      </div>
      <div className="stats">
        <Stat label="Applications" value={apps.length} icon={Boxes} />
        <Stat label="Recovery approvable" value={approved} kind={approved ? "ok" : undefined} icon={CheckCircle2} />
        <Stat label="Blocked / infeasible" value={blocked} kind={blocked ? "bad" : undefined} icon={ShieldAlert} />
        <Stat label="Serving from recovery cloud" value={inRecovery} kind={inRecovery ? "warn" : undefined} icon={ArrowLeftRight} />
        <Stat label="Never validated" value={never} kind={never ? "warn" : undefined} icon={Clock} />
      </div>

      <div className="overview-grid">
        <div className="app-cards">
          {apps.length === 0 && (
            <Card><Empty icon={Boxes} title="No applications yet">
              {can(session.role, "operator") ? <a href="#/register">Register your first application</a> : "Ask an operator to register one."}
            </Empty></Card>
          )}
          {apps.map((a) => (
            <a key={a.id} href={`#/apps/${a.id}`} className="card app-card">
              <div className="app-card-main">
                <ScoreRing score={a.readiness?.score} status={a.readiness?.status} size={96} />
                <div className="grow">
                  <div className="app-card-title">
                    <h3>{a.name}</h3>
                    {a.active_site === "recovery" && <Badge kind="warn">serving from recovery</Badge>}
                  </div>
                  <div className="muted small">{a.primary} → {a.recovery}</div>
                  <div className="row wrap mt-s">
                    <Decision d={a.final_decision} />
                    {a.readiness && <Badge kind={statusKind(a.readiness.status)}>{a.readiness.status}</Badge>}
                    {a.selected_strategy && <Badge kind="info">{a.selected_strategy.replace("_", " ")}</Badge>}
                  </div>
                  <div className="muted small mt-s">
                    RTO ≤ {a.policy.max_rto_min} min · RPO ≤ {a.policy.max_rpo_min} min · budget {a.policy.budget} {a.policy.currency}
                  </div>
                </div>
              </div>
              {a.blockers.length > 0 && (
                <div className="app-card-blockers">
                  {a.blockers.slice(0, 2).map((b) => <div key={b}><AlertTriangle size={14} /> {b}</div>)}
                  {a.blockers.length > 2 && <div className="muted">+{a.blockers.length - 2} more</div>}
                </div>
              )}
              <div className="app-card-foot muted small">
                <Clock size={13} /> {a.last_validation ? `validated ${ago(a.last_validation.at)} · ${a.last_validation.trigger}` : "never validated"}
              </div>
            </a>
          ))}
        </div>
        <Card title="Recent activity" icon={Activity} subtitle="From the tamper-evident evidence log">
          {data.activity.length === 0 ? <Empty title="No activity yet" /> : (
            <ul className="feed">
              {data.activity.map((e) => (
                <li key={e.id}>
                  <span className={`dot ${e.result === "RECOVERY_APPROVABLE" || e.result === "completed" || e.result === "valid" ? "dot-ok" : e.result === "NO_FEASIBLE_STRATEGY" ? "dot-warn" : "dot-bad"}`} />
                  <div>
                    <div><b>{ACTIVITY_LABEL[e.type] || e.type}</b> · {e.application || "–"}</div>
                    <div className="muted small">{e.result} · {ago(e.created_at)}</div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
