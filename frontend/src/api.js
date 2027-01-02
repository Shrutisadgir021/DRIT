const KEY = "dri_session";

// Recorded demo (npm run build:demo): the real dashboard, read-only, fed by GET
// responses recorded from a local run (tools/record_demo.py). No server involved.
export const DEMO = import.meta.env.VITE_DEMO === "1";
const DEMO_SESSION = { token: "demo", username: "demo", role: "viewer" };
const READ_ONLY = "This is a read-only recorded demo. Run DR-Intelligence locally (see RUN_GUIDE.md) to do this.";
let demoData = null;
export function loadDemo() {
  if (!demoData) {
    demoData = fetch(`${import.meta.env.BASE_URL}data.json`).then((r) => {
      if (!r.ok) throw new Error(`demo data missing (${r.status})`);
      return r.json();
    });
  }
  return demoData;
}
async function demoRequest(method, path) {
  if (method !== "GET") throw new Error(READ_ONLY);
  const { responses } = await loadDemo();
  const hit = responses[path] ?? responses[path.split("?")[0]];
  if (hit === undefined) throw new Error("Not included in the recorded demo. Run DR-Intelligence locally to see this.");
  return structuredClone(hit);
}

export function getSession() {
  if (DEMO) return DEMO_SESSION;
  try {
    return JSON.parse(sessionStorage.getItem(KEY));
  } catch {
    return null;
  }
}
export function setSession(s) {
  if (DEMO) return;
  if (s) sessionStorage.setItem(KEY, JSON.stringify(s));
  else sessionStorage.removeItem(KEY);
}

async function request(method, path, body) {
  if (DEMO) return demoRequest(method, path);
  const s = getSession();
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (s?.token) headers.Authorization = `Bearer ${s.token}`;
  let res;
  try {
    res = await fetch(`/api${path}`, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch {
    throw new Error("Cannot reach the DR-Intelligence server. Is it running?");
  }
  if (res.status === 401 && path !== "/auth/login" && path !== "/auth/password") {
    setSession(null);
    window.dispatchEvent(new Event("dri-logout"));
  }
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    let msg = data?.detail ?? res.statusText;
    if (Array.isArray(msg)) msg = msg.map((d) => `${(d.loc || []).slice(1).join(".") || "input"}: ${d.msg.replace(/^Value error, /, "")}`).join("; ");
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

export const api = {
  get: (p) => request("GET", p),
  post: (p, b = {}) => request("POST", p, b),
  put: (p, b) => request("PUT", p, b),
  patch: (p, b) => request("PATCH", p, b),
  del: (p) => request("DELETE", p),
};

export async function download(path, filename) {
  if (DEMO) throw new Error(READ_ONLY);
  const s = getSession();
  const res = await fetch(`/api${path}`, { headers: { Authorization: `Bearer ${s?.token}` } });
  if (!res.ok) throw new Error(`download failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const ROLE_LEVEL = { viewer: 1, operator: 2, admin: 3 };
export const can = (role, need) => (ROLE_LEVEL[role] || 0) >= ROLE_LEVEL[need];
