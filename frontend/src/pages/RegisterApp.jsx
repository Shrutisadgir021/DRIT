import React, { useState } from "react";
import { GitBranch, Layers, PlusCircle, Trash2, Wand2 } from "lucide-react";
import { api } from "../api.js";
import { Btn, Card, Field, useAction } from "../ui.jsx";

const TYPES = ["compute", "database", "storage", "identity", "external_api"];
const blankComp = { key: "", name: "", type: "compute", required_config: "", recovery_vcpu: 1, data_size_gb: 0 };

const TEMPLATES = {
  "Three-tier web app": {
    comps: [
      { key: "web", name: "Web frontend", type: "compute", required_config: "API_URL", recovery_vcpu: 2, data_size_gb: 0 },
      { key: "api", name: "API", type: "compute", required_config: "DB_URL", recovery_vcpu: 2, data_size_gb: 0 },
      { key: "db", name: "Database", type: "database", required_config: "", recovery_vcpu: 2, data_size_gb: 10 },
    ],
    deps: [{ source: "web", target: "api", criticality: "critical" }, { source: "api", target: "db", criticality: "critical" }],
  },
  "E-commerce (auth, payments, media)": {
    comps: [
      { key: "storefront", name: "Storefront", type: "compute", required_config: "API_URL", recovery_vcpu: 2, data_size_gb: 0 },
      { key: "orders", name: "Orders API", type: "compute", required_config: "DB_URL, AUTH_ISSUER, PAYMENT_URL", recovery_vcpu: 4, data_size_gb: 0 },
      { key: "ordersdb", name: "Orders DB", type: "database", required_config: "DB_ENGINE", recovery_vcpu: 2, data_size_gb: 25 },
      { key: "media", name: "Product images", type: "storage", required_config: "", recovery_vcpu: 0, data_size_gb: 50 },
      { key: "auth", name: "Identity provider", type: "identity", required_config: "ISSUER", recovery_vcpu: 1, data_size_gb: 0 },
      { key: "payments", name: "Payment gateway", type: "external_api", required_config: "", recovery_vcpu: 0, data_size_gb: 0 },
    ],
    deps: [
      { source: "storefront", target: "orders", criticality: "critical" },
      { source: "storefront", target: "media", criticality: "optional" },
      { source: "orders", target: "ordersdb", criticality: "critical" },
      { source: "orders", target: "auth", criticality: "critical" },
      { source: "orders", target: "payments", criticality: "critical" },
    ],
  },
};

export default function RegisterApp() {
  const act = useAction();
  const [f, setF] = useState({
    name: "", owner: "", description: "",
    pProvider: "aws", pRegion: "ap-south-1", rProvider: "azure", rRegion: "centralindia",
    max_rto_min: 15, max_rpo_min: 5, budget: 500, max_risk: 60, currency: "INR",
  });
  const [comps, setComps] = useState(TEMPLATES["Three-tier web app"].comps);
  const [deps, setDeps] = useState(TEMPLATES["Three-tier web app"].deps);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "number" ? +e.target.value : e.target.value });
  const setC = (i, k, v) => setComps(comps.map((c, j) => (j === i ? { ...c, [k]: v } : c)));
  const setD = (i, k, v) => setDeps(deps.map((d, j) => (j === i ? { ...d, [k]: v } : d)));
  const keys = comps.map((c) => c.key).filter(Boolean);

  const submit = async () => {
    const a = await act(() => api.post("/applications", {
      name: f.name, owner: f.owner, description: f.description,
      primary: { provider: f.pProvider, region: f.pRegion }, recovery: { provider: f.rProvider, region: f.rRegion },
      policy: { max_rto_min: f.max_rto_min, max_rpo_min: f.max_rpo_min, budget: f.budget, max_risk: f.max_risk, currency: f.currency },
      components: comps.map((c) => ({
        key: c.key, name: c.name, type: c.type, recovery_vcpu: +c.recovery_vcpu, data_size_gb: +c.data_size_gb,
        required_config: c.required_config.split(",").map((s) => s.trim()).filter(Boolean),
      })),
      dependencies: deps.filter((d) => d.source && d.target),
    }), (r) => `Registered ${r.name}`);
    if (!a) return;
    await act(() => api.post(`/applications/${a.id}/validate`));
    window.location.hash = `#/apps/${a.id}`;
  };

  return (
    <>
      <div className="page-head">
        <div><h1>Register application</h1><p className="muted">Describe the workload once; DR-Intelligence validates it continuously.</p></div>
        <div className="row">
          <Wand2 size={16} className="muted" />
          <select aria-label="template" defaultValue="" onChange={(e) => { const t = TEMPLATES[e.target.value]; if (t) { setComps(t.comps); setDeps(t.deps); } }}>
            <option value="" disabled>Start from a template…</option>
            {Object.keys(TEMPLATES).map((k) => <option key={k}>{k}</option>)}
          </select>
        </div>
      </div>
      <div className="grid2">
        <Card title="Application" icon={Layers}>
          <Field label="Name"><input aria-label="Name" value={f.name} onChange={set("name")} placeholder="e.g. Orders Service" /></Field>
          <Field label="Owner"><input value={f.owner} onChange={set("owner")} placeholder="team or person" /></Field>
          <Field label="Description"><input value={f.description} onChange={set("description")} /></Field>
        </Card>
        <Card title="Clouds & recovery objectives" icon={Layers}>
          <div className="form-grid">
            <Field label="Primary provider"><select value={f.pProvider} onChange={set("pProvider")}><option>aws</option><option>azure</option></select></Field>
            <Field label="Primary region"><input value={f.pRegion} onChange={set("pRegion")} /></Field>
            <Field label="Recovery provider"><select value={f.rProvider} onChange={set("rProvider")}><option>azure</option><option>aws</option></select></Field>
            <Field label="Recovery region"><input value={f.rRegion} onChange={set("rRegion")} /></Field>
            <Field label="Max RTO (min)" hint="Max time to restore service"><input type="number" value={f.max_rto_min} onChange={set("max_rto_min")} /></Field>
            <Field label="Max RPO (min)" hint="Max acceptable data loss"><input type="number" value={f.max_rpo_min} onChange={set("max_rpo_min")} /></Field>
            <Field label={`Budget (${f.currency}/month)`}><input type="number" value={f.budget} onChange={set("budget")} /></Field>
            <Field label="Max risk (0–100)"><input type="number" value={f.max_risk} onChange={set("max_risk")} /></Field>
          </div>
        </Card>
      </div>
      <Card title="Components" icon={Layers} subtitle="Each component gets a simulated resource in both clouds" pad={false}>
        <table>
          <thead><tr><th>Key</th><th>Name</th><th>Type</th><th>Required config (comma-separated)</th><th>Recovery vCPU</th><th>Data GB</th><th /></tr></thead>
          <tbody>{comps.map((c, i) => (
            <tr key={i}>
              <td><input aria-label="component key" value={c.key} onChange={(e) => setC(i, "key", e.target.value.toLowerCase())} /></td>
              <td><input value={c.name} onChange={(e) => setC(i, "name", e.target.value)} /></td>
              <td><select value={c.type} onChange={(e) => setC(i, "type", e.target.value)}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select></td>
              <td><input value={c.required_config} onChange={(e) => setC(i, "required_config", e.target.value)} /></td>
              <td><input type="number" value={c.recovery_vcpu} onChange={(e) => setC(i, "recovery_vcpu", e.target.value)} /></td>
              <td><input type="number" value={c.data_size_gb} onChange={(e) => setC(i, "data_size_gb", e.target.value)} /></td>
              <td><button className="icon-btn danger" title="Remove" onClick={() => setComps(comps.filter((_, j) => j !== i))}><Trash2 size={15} /></button></td>
            </tr>
          ))}</tbody>
        </table>
        <div className="card-body"><button className="btn" onClick={() => setComps([...comps, { ...blankComp }])}><PlusCircle size={15} /> Add component</button></div>
      </Card>
      <Card title="Dependencies" icon={GitBranch} subtitle="Source depends on target" pad={false}>
        <table>
          <thead><tr><th>Source</th><th>Target</th><th>Criticality</th><th /></tr></thead>
          <tbody>{deps.map((d, i) => (
            <tr key={i}>
              <td><select value={d.source} onChange={(e) => setD(i, "source", e.target.value)}><option value="">–</option>{keys.map((k) => <option key={k}>{k}</option>)}</select></td>
              <td><select value={d.target} onChange={(e) => setD(i, "target", e.target.value)}><option value="">–</option>{keys.map((k) => <option key={k}>{k}</option>)}</select></td>
              <td><select value={d.criticality} onChange={(e) => setD(i, "criticality", e.target.value)}><option>critical</option><option>optional</option></select></td>
              <td><button className="icon-btn danger" title="Remove" onClick={() => setDeps(deps.filter((_, j) => j !== i))}><Trash2 size={15} /></button></td>
            </tr>
          ))}</tbody>
        </table>
        <div className="card-body"><button className="btn" onClick={() => setDeps([...deps, { source: "", target: "", criticality: "critical" }])}><PlusCircle size={15} /> Add dependency</button></div>
      </Card>
      <div className="row">
        <Btn kind="primary" icon={PlusCircle} disabled={!f.name} onClick={submit}>Register and validate</Btn>
        <a className="btn" href="#/apps">Cancel</a>
        <span className="muted small">Three default strategies and an initial verified backup per database/storage component are created automatically.</span>
      </div>
    </>
  );
}
