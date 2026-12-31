import React, { useState } from "react";
import { KeyRound, Trash2, UserPlus, Users } from "lucide-react";
import { api, can } from "../api.js";
import { Badge, Btn, Card, Empty, Field, Spinner, useAction, useAsync, useUI } from "../ui.jsx";

const ROLES = ["viewer", "operator", "admin"];
const ROLE_HELP = {
  viewer: "read everything, download reports",
  operator: "viewer + validate, simulate, change configuration, register apps",
  admin: "operator + approve failover/failback, delete apps, manage users, audit log",
};

export default function UsersPage({ session }) {
  const { confirm, ask } = useUI();
  const act = useAction();
  const users = useAsync(() => api.get("/users"), []);
  const [f, setF] = useState({ username: "", email: "", password: "", role: "viewer" });
  if (!can(session.role, "admin")) return <Empty title="Admins only" />;

  const resetPw = async (u) => {
    const pw = await ask({ title: `Reset password for ${u.username}`, confirmText: "Reset password",
      body: "Their existing sessions will be signed out.",
      input: { label: "New password", type: "password", minLength: 8, hint: "At least 8 characters" } });
    if (!pw) return;
    await act(() => api.patch(`/users/${u.id}`, { password: pw }), `Password reset for ${u.username}; their sessions were signed out`);
  };

  return (
    <>
      <div className="page-head"><div><h1>Users & roles</h1><p className="muted">Least-privilege access to recovery operations.</p></div></div>
      <div className="grid2">
        <Card title="Accounts" icon={Users} pad={false}>
          {!users.data ? <Spinner /> : (
            <table>
              <thead><tr><th>User</th><th>Email</th><th>Role</th><th /></tr></thead>
              <tbody>{users.data.map((u) => (
                <tr key={u.id}>
                  <td><b>{u.username}</b>{u.username === session.username && <Badge kind="info">you</Badge>}</td>
                  <td className="small">{u.email || "–"}</td>
                  <td>
                    <select aria-label={`role of ${u.username}`} value={u.role} onChange={async (e) => {
                      await act(() => api.patch(`/users/${u.id}`, { role: e.target.value }), `${u.username} is now ${e.target.value}`);
                      users.reload();
                    }}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
                  </td>
                  <td className="nowrap">
                    <Btn small icon={KeyRound} onClick={() => resetPw(u)}>Reset password</Btn>
                    <Btn small kind="danger" icon={Trash2} disabled={u.username === session.username} onClick={async () => {
                      if (!(await confirm({ title: `Delete user ${u.username}?`, body: "Their sessions are revoked immediately. This cannot be undone.", danger: true, confirmText: "Delete user" }))) return;
                      await act(() => api.del(`/users/${u.id}`), `Deleted ${u.username}`);
                      users.reload();
                    }}>Delete</Btn>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </Card>
        <Card title="Add user" icon={UserPlus}>
          <form onSubmit={async (e) => {
            e.preventDefault();
            const r = await act(() => api.post("/users", f), `Created ${f.username}`);
            if (r) { setF({ username: "", email: "", password: "", role: "viewer" }); users.reload(); }
          }}>
            <Field label="Username"><input aria-label="new username" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} /></Field>
            <Field label="Email"><input value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
            <Field label="Initial password" hint="At least 8 characters"><input aria-label="new user password" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
            <Field label="Role" hint={ROLE_HELP[f.role]}>
              <select aria-label="new user role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
            </Field>
            <Btn type="submit" kind="primary" icon={UserPlus} disabled={!f.username || f.password.length < 8}>Create user</Btn>
          </form>
        </Card>
      </div>
    </>
  );
}
