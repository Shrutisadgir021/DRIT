import React, { useState } from "react";
import { Cloud, Coins, Pencil, PlusCircle, Save, Target, Trash2, TriangleAlert, Wrench, X } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Field, Toggle, useAction, useUI } from "../ui.jsx";

const TYPES = ["compute", "database", "storage", "identity", "external_api"];
const PRICING_FIELDS = [
  ["vcpu_hour", "vCPU-hour price"], ["storage_gb_month", "Storage price per GB-month"], ["transfer_gb", "Data transfer price per GB"],
  ["monthly_change_ratio", "Monthly data change ratio (0–1)"], ["backup_retention_copies", "Backup copies retained"],
  ["drills_per_period", "Recovery drills per month"], ["recovery_drill_hours", "Hours per drill"], ["period_hours", "Hours per month"],
  ["backup_operation", "Price per backup run (parametric optimizer)"],
];

function PolicyCard({ app, op, reload }) {
  const act = useAction();
  const [p, setP] = useState(app.policy);
  const num = (k, label, hint) => (
    <Field label={label} hint={hint}>
      <input type="number" step="any" value={p[k]} disabled={!op} onChange={(e) => setP({ ...p, [k]: e.target.value === "" ? "" : +e.target.value })} />
    </Field>
  );
  return (
    <Card title="Recovery objectives" icon={Target} subtitle="Saving re-validates the application">
      <div className="form-grid">
        {num("max_rto_min", "Max RTO (minutes)", "How long recovery may take")}
        {num("max_rpo_min", "Max RPO (minutes)", "How much recent data may be lost")}
        {num("budget", `Budget (${app.policy.currency}/month)`, "Upper limit on estimated DR cost")}
        {num("max_risk", "Max operational risk (0–100)", "Strategies above this are rejected")}
      </div>
      {op && <Btn kind="primary" icon={Save} onClick={async () => {
        const r = await act(() => api.put(`/applications/${app.id}/policy`, { max_rto_min: p.max_rto_min, max_rpo_min: p.max_rpo_min, budget: p.budget,
          max_risk: p.max_risk, currency: app.policy.currency, pricing: app.policy.pricing }), "Objectives saved; re-validated");
        if (r) reload();
      }}>Save objectives</Btn>}
    </Card>
  );
}

function PricingCard({ app, op, reload }) {
  const act = useAction();
  const eff = app.policy.pricing_effective || {};
  const [p, setP] = useState(Object.fromEntries(PRICING_FIELDS.map(([k]) => [k, eff[k]])));
  return (
    <Card title="Cost model inputs" icon={Coins} subtitle={`${app.policy.currency} · illustrative values, not provider prices. Use your own pricing for real estimates.`}>
      <div className="form-grid">
        {PRICING_FIELDS.map(([k, label]) => (
          <Field key={k} label={label}><input type="number" step="any" value={p[k] ?? ""} disabled={!op} onChange={(e) => setP({ ...p, [k]: e.target.value === "" ? "" : +e.target.value })} /></Field>
        ))}
      </div>
      {op && <Btn kind="primary" icon={Save} onClick={async () => {
        const pricing = Object.fromEntries(Object.entries(p).filter(([, v]) => v !== "" && v !== undefined));
        const pol = app.policy;
        const r = await act(() => api.put(`/applications/${app.id}/policy`, { max_rto_min: pol.max_rto_min, max_rpo_min: pol.max_rpo_min, budget: pol.budget,
          max_risk: pol.max_risk, currency: pol.currency, pricing }), "Pricing saved; strategy costs recalculated");
        if (r) reload();
      }}>Save pricing</Btn>}
    </Card>
  );
}

function ComponentRow({ app, c, op, reload }) {
  const { confirm } = useUI();
  const act = useAction();
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ name: c.name, required_config: c.required_config.join(", "), recovery_vcpu: c.recovery_vcpu, data_size_gb: c.data_size_gb });
  const [toRecovery, setToRecovery] = useState(true);
  if (!edit) {
    return (
      <tr>
        <td><b>{c.name}</b><div className="mono small muted">{c.key}</div></td>
        <td><Badge kind="muted">{c.type}</Badge></td>
        <td className="small mono">{c.required_config.join(", ") || "–"}</td>
        <td>{c.recovery_vcpu}</td><td>{c.data_size_gb}</td>
        <td className="right nowrap">{op && <>
          <Btn small icon={Pencil} onClick={() => setEdit(true)}>Edit</Btn>
          <Btn small kind="danger" icon={Trash2} onClick={async () => {
            if (!(await confirm({ title: `Remove ${c.name}?`, danger: true, confirmText: "Remove component", typeToConfirm: c.key,
              body: "Its simulated resources, dependencies and backup files are deleted, and the application is re-validated." }))) return;
            if (await act(() => api.del(`/applications/${app.id}/components/${c.id}?confirm=true`), `${c.name} removed; re-validated`)) reload();
          }}>Remove</Btn>
        </>}</td>
      </tr>
    );
  }
  const newKeys = f.required_config.split(",").map((s) => s.trim()).filter(Boolean);
  const adding = newKeys.some((k) => !c.required_config.includes(k));
  return (
    <tr className="editing">
      <td><input aria-label="component name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /><div className="mono small muted">{c.key}</div></td>
      <td><Badge kind="muted">{c.type}</Badge></td>
      <td>
        <input aria-label="required config" value={f.required_config} onChange={(e) => setF({ ...f, required_config: e.target.value })} />
        {adding && <Toggle checked={toRecovery} onChange={setToRecovery} label="also add new keys to the recovery environment" />}
      </td>
      <td><input type="number" aria-label="recovery vcpu" value={f.recovery_vcpu} onChange={(e) => setF({ ...f, recovery_vcpu: +e.target.value })} /></td>
      <td><input type="number" aria-label="data gb" value={f.data_size_gb} onChange={(e) => setF({ ...f, data_size_gb: +e.target.value })} /></td>
      <td className="right nowrap">
        <Btn small kind="primary" icon={Save} onClick={async () => {
          const r = await act(() => api.patch(`/components/${c.id}`, { name: f.name, required_config: newKeys, recovery_vcpu: f.recovery_vcpu,
            data_size_gb: f.data_size_gb, add_config_to_recovery: toRecovery }), (x) => (x.validation_run_id ? `${f.name} updated; re-validated` : "No changes"));
          if (r) { setEdit(false); reload(); }
        }}>Save</Btn>
        <Btn small icon={X} onClick={() => setEdit(false)}>Cancel</Btn>
      </td>
    </tr>
  );
}

function AddComponent({ app, reload }) {
  const act = useAction();
  const blank = { key: "", name: "", type: "compute", required_config: "", recovery_vcpu: 1, data_size_gb: 0 };
  const [f, setF] = useState(blank);
  return (
    <div className="card-body add-row">
      <input aria-label="new component key" placeholder="key (e.g. cache)" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value.toLowerCase() })} />
      <input aria-label="new component name" placeholder="name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      <select aria-label="new component type" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select>
      <input aria-label="new component config" placeholder="required config keys" value={f.required_config} onChange={(e) => setF({ ...f, required_config: e.target.value })} />
      <input aria-label="new component vcpu" type="number" title="recovery vCPU" value={f.recovery_vcpu} onChange={(e) => setF({ ...f, recovery_vcpu: +e.target.value })} />
      <input aria-label="new component data" type="number" title="data GB" value={f.data_size_gb} onChange={(e) => setF({ ...f, data_size_gb: +e.target.value })} />
      <Btn kind="primary" icon={PlusCircle} disabled={!f.key || !f.name} onClick={async () => {
        const r = await act(() => api.post(`/applications/${app.id}/components`, { ...f, required_config: f.required_config.split(",").map((s) => s.trim()).filter(Boolean) }),
          `${f.name} added; add its dependencies on the Dependencies tab`);
        if (r) { setF(blank); reload(); }
      }}>Add component</Btn>
    </div>
  );
}

export default function SettingsTab({ app, session, reload }) {
  const { confirm } = useUI();
  const act = useAction();
  const op = can(session.role, "operator");
  return (
    <>
      <div className="grid2">
        <PolicyCard key={JSON.stringify(app.policy)} app={app} op={op} reload={reload} />
        <PricingCard key={`p${JSON.stringify(app.policy.pricing_effective)}`} app={app} op={op} reload={reload} />
      </div>
      <Card title="Components" icon={Wrench} subtitle="Structural changes re-validate the application" pad={false}>
        <table>
          <thead><tr><th>Component</th><th>Type</th><th>Required config</th><th>Recovery vCPU</th><th>Data GB</th><th /></tr></thead>
          <tbody>{app.components.map((c) => <ComponentRow key={`${c.id}${c.name}${c.required_config.join()}${c.recovery_vcpu}${c.data_size_gb}`} app={app} c={c} op={op} reload={reload} />)}</tbody>
        </table>
        {op && <AddComponent app={app} reload={reload} />}
      </Card>
      <Card title="Cloud environments" icon={Cloud} subtitle="Simulated provider accounts. Change their state on the Changes & drift tab." pad={false}>
        <table>
          <thead><tr><th>Role</th><th>Provider</th><th>Region</th><th>Account reference</th><th>Mode</th><th>Serving traffic</th></tr></thead>
          <tbody>{Object.entries(app.environments).map(([role, e]) => (
            <tr key={role}><td><b>{role}</b></td><td>{e.provider.toUpperCase()}</td><td>{e.region}</td><td className="mono small">{e.account_reference}</td>
              <td><Badge kind="warn">{e.simulation_mode ? "simulated" : "real"}</Badge></td>
              <td><Badge kind={e.attributes.serving_traffic ? "ok" : "muted"}>{e.attributes.serving_traffic ? "yes" : "no"}</Badge></td></tr>
          ))}</tbody>
        </table>
      </Card>
      {can(session.role, "admin") && (
        <Card title="Danger zone" icon={TriangleAlert} className="danger-card">
          <div className="row wrap">
            <div className="grow"><b>Delete this application</b><div className="muted small">Removes its configuration, validation history, simulations and executions. Evidence records stay in the chain.</div></div>
            <Btn kind="danger-solid" icon={Trash2} onClick={async () => {
              if (!(await confirm({ title: `Delete ${app.name}?`, danger: true, confirmText: "Delete application", typeToConfirm: app.name,
                body: "This cannot be undone." }))) return;
              if (await act(() => api.del(`/applications/${app.id}?confirm=true`), `${app.name} deleted`)) window.location.hash = "#/apps";
            }}>Delete application</Btn>
          </div>
        </Card>
      )}
    </>
  );
}
