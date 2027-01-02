import React, { useEffect, useState } from "react";
import {
  Activity, AlertTriangle, Boxes, ExternalLink, FlaskConical, LayoutDashboard, LogOut, PlusCircle, RefreshCw, Server,
  ShieldCheck, UserCircle, Users, X,
} from "lucide-react";
import { api, can, DEMO, getSession, loadDemo, setSession } from "./api.js";
import { Badge, Err, Toggle, UIProvider, useAsync, useUI } from "./ui.jsx";
import AppDetail from "./AppDetail.jsx";
import Overview from "./pages/Overview.jsx";
import Applications from "./pages/Applications.jsx";
import RegisterApp from "./pages/RegisterApp.jsx";
import SystemPage from "./pages/System.jsx";
import UsersPage from "./pages/Users.jsx";
import Account from "./pages/Account.jsx";

function useHashRoute() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash.replace(/^#/, "") || "/";
}

function Login({ onLogin }) {
  const [u, setU] = useState("admin");
  const [p, setP] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setErr(null);
    setBusy(true);
    try {
      const r = await api.post("/auth/login", { username: u, password: p });
      setSession({ token: r.token, ...r.user });
      onLogin();
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="login-wrap">
      <div className="login-hero">
        <ShieldCheck size={44} />
        <h1>DR-Intelligence</h1>
        <p>Dependency-aware, self-validating and cost-optimized multi-cloud disaster recovery.</p>
        <ul>
          <li>Prove an application can actually recover, not just that backups exist</li>
          <li>See which dependency or configuration change breaks recovery</li>
          <li>Pick the cheapest strategy that meets RTO, RPO, budget and risk</li>
        </ul>
      </div>
      <form className="card login" onSubmit={submit}>
        <h2>Sign in</h2>
        <label className="field"><span>Username</span><input value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" /></label>
        <label className="field"><span>Password</span><input type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" /></label>
        <Err msg={err} />
        <button className="btn primary block-btn" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        <p className="muted small">Local demo accounts: admin / operator / viewer (passwords in README).</p>
      </form>
    </div>
  );
}

function NavLink({ href, icon: Icon, label, active }) {
  return (
    <a href={href} className={`nav-link ${active ? "active" : ""}`}>
      <Icon size={18} /> <span>{label}</span>
    </a>
  );
}

function SystemPill({ tick }) {
  const { data } = useAsync(() => api.get("/system"), [tick]);
  if (!data) return null;
  const j = data.jobs;
  const jobsOk = j.enabled ? j.broker_ok && j.workers?.length > 0 : true;
  return (
    <a href="#/system" className="sys-pill" title="System status">
      <span className={`dot ${jobsOk ? "dot-ok" : "dot-bad"}`} />
      {data.database === "postgresql" ? "PostgreSQL" : "SQLite"}
      {" · "}
      {j.enabled ? (jobsOk ? `${j.workers.length} worker${j.workers.length === 1 ? "" : "s"}` : "worker offline") : "in-process jobs"}
    </a>
  );
}

function DemoNote() {
  const { data } = useAsync(() => loadDemo(), []);
  const when = data?.recorded_at ? new Date(data.recorded_at).toISOString().slice(0, 10) : "…";
  return (
    <div className="sim-note">
      <Badge kind="warn">RECORDED DEMO</Badge> Read-only replay of a local run recorded {when}. AWS and Azure are simulated.{" "}
      <a href="https://github.com/Shrutisadgir021/DRIT/blob/main/RUN_GUIDE.md" target="_blank" rel="noreferrer">Run it yourself</a>
    </div>
  );
}

const PW_DISMISS_KEY = "dri_default_pw_dismissed";

/** Admins only: seeded accounts still on the documented demo passwords. A warning, never a forced change. */
function DefaultPasswordBanner({ tick }) {
  const { data } = useAsync(() => api.get("/system"), [tick]);
  const [dismissed, setDismissed] = useState(() => sessionStorage.getItem(PW_DISMISS_KEY) || "");
  const users = data?.default_passwords_in_use || [];
  const key = users.join(",");
  if (DEMO || !users.length || dismissed === key) return null;
  const dismiss = () => {
    sessionStorage.setItem(PW_DISMISS_KEY, key);
    setDismissed(key);
  };
  return (
    <div className="blocker scoped" role="alert">
      <AlertTriangle size={16} />
      <div className="spacer">
        Demo password still in use for <b>{users.join(", ")}</b>. Fine on your own machine; change it under{" "}
        <a href="#/users">Users</a> or <a href="#/account">My account</a> before anyone else can reach this installation.
      </div>
      <button className="icon-btn" title="Dismiss for this session" aria-label="dismiss password warning" onClick={dismiss}><X size={14} /></button>
    </div>
  );
}

function Shell({ session, onLogout }) {
  const route = useHashRoute();
  const { auto, setAuto, tick, refresh } = useUI();
  const links = useAsync(() => api.get("/system").then((s) => s.links), []);

  const m = route.match(/^\/apps\/(\d+)(?:\/(\w+))?/);
  let page;
  if (m) page = <AppDetail id={+m[1]} tab={m[2] || "readiness"} session={session} />;
  else if (route === "/apps") page = <Applications session={session} />;
  else if (route === "/register") page = <RegisterApp />;
  else if (route === "/system") page = <SystemPage session={session} />;
  else if (route === "/users") page = <UsersPage session={session} />;
  else if (route === "/account") page = <Account session={session} />;
  else page = <Overview session={session} />;

  const at = (p) => route === p || (p === "/apps" && route.startsWith("/apps"));
  return (
    <div className="shell">
      <aside className="sidebar">
        <a href="#/" className="brand"><ShieldCheck size={22} /> DR-Intelligence</a>
        <div className="brand-sub">AWS → Azure · simulation mode</div>
        <nav>
          <NavLink href="#/" icon={LayoutDashboard} label="Overview" active={route === "/"} />
          <NavLink href="#/apps" icon={Boxes} label="Applications" active={at("/apps")} />
          {can(session.role, "operator") && <NavLink href="#/register" icon={PlusCircle} label="Register application" active={at("/register")} />}
          <NavLink href="#/system" icon={Server} label="System & jobs" active={at("/system")} />
          {can(session.role, "admin") && <NavLink href="#/users" icon={Users} label="Users" active={at("/users")} />}
          <NavLink href="#/account" icon={UserCircle} label="My account" active={at("/account")} />
        </nav>
        <div className="nav-section">Tools</div>
        <nav>
          {DEMO
            ? <a className="nav-link" href="https://github.com/Shrutisadgir021/DRIT" target="_blank" rel="noreferrer"><FlaskConical size={18} /> <span>Source on GitHub</span> <ExternalLink size={12} /></a>
            : <a className="nav-link" href="/docs" target="_blank" rel="noreferrer"><FlaskConical size={18} /> <span>API docs</span> <ExternalLink size={12} /></a>}
          {links.data?.grafana && <a className="nav-link" href={links.data.grafana} target="_blank" rel="noreferrer"><Activity size={18} /> <span>Grafana</span> <ExternalLink size={12} /></a>}
          {links.data?.prometheus && <a className="nav-link" href={links.data.prometheus} target="_blank" rel="noreferrer"><Activity size={18} /> <span>Prometheus</span> <ExternalLink size={12} /></a>}
        </nav>
        <div className="sidebar-foot">
          <div className="me"><UserCircle size={30} /><div><b>{session.username}</b><div className="small">{session.role}</div></div></div>
          {DEMO
            ? <a className="nav-link" href="../"><LogOut size={18} /> <span>Back to website</span></a>
            : <button className="nav-link as-btn" onClick={onLogout}><LogOut size={18} /> <span>Sign out</span></button>}
        </div>
      </aside>
      <div className="main-col">
        <header className="topbar">
          {DEMO
            ? <DemoNote />
            : <div className="sim-note"><Badge kind="warn">SIMULATION</Badge> AWS and Azure are simulated locally. Results are predictions, not real cloud measurements.</div>}
          <span className="spacer" />
          <SystemPill tick={tick} />
          <Toggle checked={auto} onChange={setAuto} label="Auto-refresh" />
          <button className="icon-btn" title="Refresh now" onClick={refresh}><RefreshCw size={16} /></button>
        </header>
        <main>
          {can(session.role, "admin") && <DefaultPasswordBanner tick={tick} />}
          {page}
        </main>
      </div>
    </div>
  );
}

function Root() {
  const [session, setS] = useState(getSession());
  useEffect(() => {
    const out = () => setS(null);
    window.addEventListener("dri-logout", out);
    return () => window.removeEventListener("dri-logout", out);
  }, []);
  if (!session) return <Login onLogin={() => setS(getSession())} />;
  const logout = async () => {
    try { await api.post("/auth/logout"); } catch { /* already signed out */ }
    setSession(null);
    setS(null);
    window.location.hash = "#/";
  };
  return <Shell session={session} onLogout={logout} />;
}

export default function App() {
  return <UIProvider><Root /></UIProvider>;
}
