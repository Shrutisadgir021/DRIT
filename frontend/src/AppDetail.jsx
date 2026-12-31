import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowLeftRight, Boxes, Cloud, FlaskConical, GitBranch, Gauge, HardDrive, History, PlayCircle, Radar, Scale, Settings, Shuffle,
} from "lucide-react";
import { api, can } from "./api.js";
import { Badge, Btn, Decision, Err, ScoreRing, Spinner, ago, statusKind, useAction, useUI } from "./ui.jsx";
import Readiness from "./tabs/Readiness.jsx";
import GraphTab from "./tabs/GraphTab.jsx";
import Strategies from "./tabs/Strategies.jsx";
import Simulations from "./tabs/Simulations.jsx";
import Changes from "./tabs/Changes.jsx";
import Backups from "./tabs/Backups.jsx";
import Recovery from "./tabs/Recovery.jsx";
import Evidence from "./tabs/Evidence.jsx";
import Research from "./tabs/Research.jsx";
import SettingsTab from "./tabs/Settings.jsx";
import Twin from "./tabs/Twin.jsx";

const TABS = [
  ["readiness", "Readiness", Gauge, Readiness],
  ["graph", "Dependencies", GitBranch, GraphTab],
  ["strategies", "Strategies", Scale, Strategies],
  ["simulations", "Failure simulation", Radar, Simulations],
  ["twin", "Digital twin", Boxes, Twin],
  ["changes", "Changes & drift", Shuffle, Changes],
  ["backups", "Backups", HardDrive, Backups],
  ["recovery", "Failover / failback", ArrowLeftRight, Recovery],
  ["evidence", "Evidence & reports", History, Evidence],
  ["research", "Research", FlaskConical, Research],
  ["settings", "Settings", Settings, SettingsTab],
];

export default function AppDetail({ id, tab, session }) {
  const { tick } = useUI();
  const act = useAction();
  const [app, setApp] = useState(null);
  const [run, setRun] = useState(null);
  const [err, setErr] = useState(null);

  const reload = useCallback(async () => {
    try {
      const [a, r] = await Promise.all([api.get(`/applications/${id}`), api.get(`/applications/${id}/readiness`)]);
      setApp(a);
      setRun(r);
      setErr(null);
    } catch (e) {
      setErr(e.message);
    }
  }, [id]);

  useEffect(() => { reload(); }, [reload, tick]);

  if (err && !app) return <Err msg={err} />;
  if (!app) return <Spinner />;
  const current = TABS.find((t) => t[0] === tab) || TABS[0];
  const Tab = current[3];
  const rd = run?.readiness;

  return (
    <>
      <div className="app-hero card">
        <ScoreRing score={rd?.score} status={rd?.status} size={88} />
        <div className="grow">
          <a href="#/apps" className="muted small">← Applications</a>
          <h1 className="app-title">{app.name}</h1>
          <div className="row wrap">
            <Decision d={run?.final_decision} />
            {rd && <Badge kind={statusKind(rd.status)}>{rd.status}</Badge>}
            {run?.selected_strategy && <Badge kind="info">strategy: {run.selected_strategy.replace("_", " ")}</Badge>}
            <span className="chip"><Cloud size={13} /> primary {app.primary}</span>
            <span className="chip"><Cloud size={13} /> recovery {app.recovery}</span>
            <Badge kind={app.active_site === "primary" ? "ok" : "warn"}>serving from {app.active_site}</Badge>
          </div>
          <div className="muted small mt-s">
            {app.owner && <>{app.owner} · </>}RTO ≤ {app.policy.max_rto_min} min · RPO ≤ {app.policy.max_rpo_min} min · budget {app.policy.budget} {app.policy.currency}/month
            {run && <> · last validated {ago(run.end_time)} ({run.kind})</>}
          </div>
        </div>
        {can(session.role, "operator") && (
          <Btn kind="primary" icon={PlayCircle} onClick={async () => {
            const r = await act(() => api.post(`/applications/${app.id}/validate`), (x) => `Validation #${x.id}: ${x.final_decision}`);
            if (r) setRun(r);
          }}>Run full validation</Btn>
        )}
      </div>
      <nav className="tabs">
        {TABS.map(([k, label, Icon]) => (
          <a key={k} href={`#/apps/${id}/${k}`} className={`tab ${current[0] === k ? "active" : ""}`}><Icon size={15} /> {label}</a>
        ))}
      </nav>
      <Tab app={app} run={run} setRun={setRun} reload={reload} session={session} tick={tick} />
    </>
  );
}
