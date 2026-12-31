import React, { useState } from "react";
import { KeyRound, UserCircle } from "lucide-react";
import { api } from "../api.js";
import { Badge, Btn, Card, Field, useAction } from "../ui.jsx";

export default function Account({ session }) {
  const act = useAction();
  const [f, setF] = useState({ current_password: "", new_password: "", repeat: "" });
  const mismatch = f.repeat && f.new_password !== f.repeat;
  return (
    <>
      <div className="page-head"><div><h1>My account</h1></div></div>
      <div className="grid2">
        <Card title="Profile" icon={UserCircle}>
          <p><b>{session.username}</b> <Badge kind="info">{session.role}</Badge></p>
          <p className="muted small">The default demo passwords are public. Change yours before showing this to anyone.</p>
        </Card>
        <Card title="Change password" icon={KeyRound}>
          <form onSubmit={async (e) => {
            e.preventDefault();
            const r = await act(() => api.post("/auth/password", { current_password: f.current_password, new_password: f.new_password }),
              "Password changed. Other sessions were signed out.");
            if (r) setF({ current_password: "", new_password: "", repeat: "" });
          }}>
            <Field label="Current password"><input type="password" autoComplete="current-password" value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} /></Field>
            <Field label="New password" hint="At least 8 characters"><input type="password" autoComplete="new-password" value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
            <Field label="Repeat new password" hint={mismatch ? "Passwords do not match" : null}><input type="password" autoComplete="new-password" value={f.repeat} onChange={(e) => setF({ ...f, repeat: e.target.value })} /></Field>
            <Btn type="submit" kind="primary" disabled={!f.current_password || f.new_password.length < 8 || f.new_password !== f.repeat}>Change password</Btn>
          </form>
        </Card>
      </div>
    </>
  );
}
