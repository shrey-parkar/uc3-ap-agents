import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { ROLE_NAMES, formatTime } from "../labels.js";

function PasswordForm({ target, onDone }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    if (pw !== pw2) { setError("The two passwords differ."); return; }
    setBusy(true);
    setError("");
    try {
      await api(`/admin/users/${target.user_id}/password`, { method: "POST", json: { password: pw } });
      onDone(`Password set for ${target.email}; the account is active.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="card" onSubmit={save}>
      <h3>Set password: {target.email}</h3>
      <p className="muted small">At least 12 characters. Tell the person in person or by phone, never by email or chat.</p>
      <label>New password<input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
      <label>Again<input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required /></label>
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button type="submit" disabled={busy}>Save and activate</button>
        <button type="button" className="secondary" onClick={() => onDone("")}>Cancel</button>
      </div>
    </form>
  );
}

export default function Users() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState([]);
  const [editing, setEditing] = useState(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => api("/admin/users").then(setUsers).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const act = async (path, body, message) => {
    setError("");
    setNotice("");
    try {
      await api(path, { method: "POST", json: body });
      setNotice(message);
      load();
    } catch (e) {
      setError(e.message);
    }
  };

  const locked = (u) => u.locked_until && new Date(`${u.locked_until}Z`) > new Date();

  return (
    <section>
      <h2>Users</h2>
      <p className="muted">Accounts start inactive. Setting a password activates them.</p>
      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {editing && <PasswordForm target={editing} onDone={(msg) => { setEditing(null); if (msg) setNotice(msg); load(); }} />}
      <table>
        <thead><tr><th>User</th><th>Role</th><th>Status</th><th>Last sign-in</th><th></th></tr></thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.user_id}>
              <td><div>{u.full_name}</div><div className="muted small">{u.email}</div></td>
              <td>{ROLE_NAMES[u.role]}{u.outlet_id ? ` · ${u.outlet_id}` : ""}</td>
              <td>
                {locked(u) ? <span className="badge bad">Locked</span>
                  : u.is_active ? <span className="badge good">Active</span>
                  : <span className="badge muted">{u.has_password ? "Inactive" : "No password yet"}</span>}
              </td>
              <td className="small">{formatTime(u.last_login_at) || "never"}</td>
              <td className="row">
                <button className="secondary" onClick={() => setEditing(u)}>Set password</button>
                {locked(u) && <button className="secondary" onClick={() => act(`/admin/users/${u.user_id}/unlock`, undefined, `${u.email} unlocked.`)}>Unlock</button>}
                {u.is_active && u.user_id !== me.user_id &&
                  <button className="secondary" onClick={() => act(`/admin/users/${u.user_id}/active`, { active: false }, `${u.email} deactivated.`)}>Deactivate</button>}
                {!u.is_active && u.has_password &&
                  <button className="secondary" onClick={() => act(`/admin/users/${u.user_id}/active`, { active: true }, `${u.email} activated.`)}>Activate</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
