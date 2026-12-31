import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from "lucide-react";

/* ------------------------------------------------------------------ app-wide context */

const UICtx = createContext(null);
export const useUI = () => useContext(UICtx);

const REFRESH_MS = 10000;

export function UIProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [dialog, setDialog] = useState(null);
  const [auto, setAutoState] = useState(() => localStorage.getItem("dri_auto_refresh") !== "0");
  const [tick, setTick] = useState(0);
  const idRef = useRef(0);

  const toast = useCallback((message, kind = "ok") => {
    const id = ++idRef.current;
    setToasts((t) => [...t, { id, message, kind }].slice(-3)); // keep the newest three
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "bad" ? 8000 : 4500);
  }, []);

  const confirm = useCallback((opts) => new Promise((resolve) => setDialog({ ...opts, resolve })), []);
  /** Ask for a value; resolves to the string or null if cancelled. */
  const ask = useCallback((opts) => new Promise((resolve) => setDialog({ ...opts, input: opts.input || { label: "Value" }, resolve })), []);

  const setAuto = (v) => {
    localStorage.setItem("dri_auto_refresh", v ? "1" : "0");
    setAutoState(v);
  };
  const refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (!auto) return undefined;
    const h = setInterval(() => {
      if (document.visibilityState === "visible") setTick((t) => t + 1);
    }, REFRESH_MS);
    return () => clearInterval(h);
  }, [auto]);

  return (
    <UICtx.Provider value={{ toast, confirm, ask, auto, setAuto, tick, refresh }}>
      {children}
      <div className="toasts">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            {t.kind === "ok" ? <CheckCircle2 size={18} /> : t.kind === "bad" ? <XCircle size={18} /> : <Info size={18} />}
            <span>{t.message}</span>
            <button className="icon-btn" onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))}><X size={14} /></button>
          </div>
        ))}
      </div>
      {dialog && <ConfirmDialog d={dialog} close={(v) => { dialog.resolve(dialog.input ? (v === false ? null : v) : v); setDialog(null); }} />}
    </UICtx.Provider>
  );
}

function ConfirmDialog({ d, close }) {
  const [typed, setTyped] = useState("");
  const [value, setValue] = useState(d.input?.initial || "");
  const minLen = d.input?.minLength || 1;
  const ok = (!d.typeToConfirm || typed === d.typeToConfirm) && (!d.input || value.length >= minLen);
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && close(false);
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [close]);
  return (
    <div className="modal-backdrop" onClick={() => close(false)}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={d.title} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          {d.danger ? <AlertTriangle className="danger-icon" size={22} /> : <Info size={22} />}
          <h3>{d.title}</h3>
        </div>
        <div className="modal-body">
          {typeof d.body === "string" ? <p>{d.body}</p> : d.body}
          {d.input && (
            <label className="field">
              <span>{d.input.label}</span>
              <input autoFocus type={d.input.type || "text"} value={value} onChange={(e) => setValue(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && ok && close(value)} aria-label={d.input.label} />
              {d.input.hint && <small className="muted">{d.input.hint}</small>}
            </label>
          )}
          {d.typeToConfirm && (
            <label className="field">
              <span>Type <b className="mono">{d.typeToConfirm}</b> to confirm</span>
              <input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="confirmation text" />
            </label>
          )}
        </div>
        <div className="modal-foot">
          <button className="btn" onClick={() => close(false)}>Cancel</button>
          <button className={`btn ${d.danger ? "danger-solid" : "primary"}`} disabled={!ok} onClick={() => close(d.input ? value : true)}>
            {d.confirmText || "Confirm"}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ data hooks */

export function useAsync(fn, deps) {
  const [state, setState] = useState({ loading: true, data: null, error: null });
  const run = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await fn();
      setState({ loading: false, data, error: null });
    } catch (e) {
      setState((s) => ({ loading: false, data: s.data, error: e.message }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    run();
  }, [run]);
  return { ...state, reload: run };
}

/** Run an async action with a success toast, or an error toast on failure. Returns the result or undefined. */
export function useAction() {
  const { toast } = useUI();
  return useCallback(async (fn, success) => {
    try {
      const r = await fn();
      if (success) toast(typeof success === "function" ? success(r) : success, "ok");
      return r;
    } catch (e) {
      toast(e.message, "bad");
      return undefined;
    }
  }, [toast]);
}

/* ------------------------------------------------------------------ small components */

export function Badge({ kind = "muted", children, title }) {
  return <span className={`badge badge-${kind}`} title={title}>{children}</span>;
}

export const resultKind = (r) => ({ pass: "ok", warn: "warn", fail: "bad" })[r] || "muted";

export function statusKind(status) {
  if (!status) return "muted";
  if (status === "Blocked" || status === "Critical") return "bad";
  if (status === "At risk" || status === "Moderate readiness") return "warn";
  return "ok";
}

export function decisionKind(d) {
  return d === "RECOVERY_APPROVABLE" ? "ok" : d === "NO_FEASIBLE_STRATEGY" ? "warn" : d ? "bad" : "muted";
}

export const DECISION_LABEL = {
  RECOVERY_APPROVABLE: "Recovery approvable",
  RECOVERY_BLOCKED: "Recovery blocked",
  NO_FEASIBLE_STRATEGY: "No feasible strategy",
};

export function Decision({ d }) {
  return <Badge kind={decisionKind(d)} title={d}>{DECISION_LABEL[d] || d || "not validated"}</Badge>;
}

export function Err({ msg }) {
  return msg ? <div className="error"><XCircle size={16} /> {msg}</div> : null;
}

export function Card({ title, subtitle, icon: Icon, actions, children, className = "", pad = true }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-head">
          <div className="card-title">
            {Icon && <Icon size={18} className="card-icon" />}
            <div>
              <h3>{title}</h3>
              {subtitle && <div className="muted small">{subtitle}</div>}
            </div>
          </div>
          <div className="actions">{actions}</div>
        </header>
      )}
      <div className={pad ? "card-body" : ""}>{children}</div>
    </section>
  );
}

export function Btn({ onClick, children, kind = "", disabled, title, icon: Icon, type = "button", small }) {
  const [busy, setBusy] = useState(false);
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);
  return (
    <button
      type={type}
      className={`btn ${kind} ${small ? "btn-sm" : ""}`}
      title={title}
      disabled={disabled || busy}
      onClick={async (e) => {
        if (!onClick) return;
        setBusy(true);
        try {
          await onClick(e);
        } finally {
          if (mounted.current) setBusy(false);
        }
      }}
    >
      {busy ? <Loader2 size={15} className="spin" /> : Icon ? <Icon size={15} /> : null}
      {children}
    </button>
  );
}

export function Stat({ label, value, sub, kind, icon: Icon }) {
  return (
    <div className={`stat ${kind ? `stat-${kind}` : ""}`}>
      <div className="stat-top">
        <span>{label}</span>
        {Icon && <Icon size={16} />}
      </div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

export function Empty({ icon: Icon = Info, title, children }) {
  return (
    <div className="empty">
      <Icon size={28} />
      <div className="empty-title">{title}</div>
      {children && <div className="muted small">{children}</div>}
    </div>
  );
}

export function Spinner({ label = "Loading…" }) {
  return <div className="loading"><Loader2 className="spin" size={18} /> {label}</div>;
}

export function ScoreRing({ score, status, size = 132 }) {
  const pct = Math.max(0, Math.min(100, score ?? 0));
  const color = { ok: "#16a34a", warn: "#d97706", bad: "#dc2626", muted: "#9ca3af" }[statusKind(status)];
  const inner = size - 28;
  return (
    <div className="ring" style={{ width: size, height: size, background: `conic-gradient(${color} ${pct * 3.6}deg, #e5e9f0 0)` }}>
      <div className="ring-inner" style={{ width: inner, height: inner }}>
        <div className="ring-score" style={{ fontSize: size / 4.6 }}>{score ?? "–"}</div>
        <div className="ring-label">/ 100</div>
      </div>
    </div>
  );
}

export function Field({ label, hint, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small className="muted">{hint}</small>}
    </label>
  );
}

export function Toggle({ checked, onChange, label }) {
  return (
    <label className="toggle">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="toggle-track"><span className="toggle-thumb" /></span>
      {label}
    </label>
  );
}

export const fmt = (v, d = 2) => (v === null || v === undefined ? "–" : typeof v === "number" ? +v.toFixed(d) : String(v));
export const when = (iso) => (iso ? new Date(iso).toLocaleString() : "–");
export function ago(iso) {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export function Json({ value }) {
  return <pre className="json">{JSON.stringify(value, null, 2)}</pre>;
}

export function downloadJson(obj, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
