import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { ROLE_NAMES, formatTime, initials } from "../labels.js";
import { PageHead } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";
import { useToast } from "../ui/toast.jsx";

// Admin: user accounts. New accounts are outlet staff only; every password set here is temporary and must be
// changed by the user at the next sign-in.
function PasswordFields({ pw, setPw, pw2, setPw2, label = "Temporary password" }) {
  return (
    <>
      <label>{label}<input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
      <label>Confirm password<input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required /></label>
      <p className="muted small">At least 12 characters. The user will be asked to choose a new password at the next sign-in.</p>
    </>
  );
}

function PasswordForm({ target, onDone }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    if (pw !== pw2) { setError("The passwords do not match."); return; }
    setBusy(true);
    setError("");
    try {
      await api(`/admin/users/${target.user_id}/password`, { method: "POST", json: { password: pw } });
      onDone(`Password set for ${target.full_name}. The account is active.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="card narrow" onSubmit={save}>
      <h3>Set password for {target.full_name}</h3>
      <PasswordFields pw={pw} setPw={setPw} pw2={pw2} setPw2={setPw2} />
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button type="submit" disabled={busy}>Save and activate</button>
        <button type="button" className="secondary" onClick={() => onDone("")}>Cancel</button>
      </div>
    </form>
  );
}

function NewUserForm({ onDone }) {
  const [outlets, setOutlets] = useState([]);
  const [f, setF] = useState({ full_name: "", email: "", outlet_id: "" });
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("/outlets").then(setOutlets).catch(() => {}); }, []);
  const save = async (e) => {
    e.preventDefault();
    if (pw !== pw2) { setError("The passwords do not match."); return; }
    setBusy(true);
    setError("");
    try {
      const u = await api("/admin/users", { method: "POST", json: { ...f, password: pw } });
      onDone(`${u.full_name} has been added.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="card narrow" onSubmit={save}>
      <h3>New outlet user</h3>
      <label>Full name<input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required autoFocus /></label>
      <label>Email<input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></label>
      <label>Outlet
        <select value={f.outlet_id} onChange={(e) => setF({ ...f, outlet_id: e.target.value })} required>
          <option value="">Select…</option>
          {outlets.map((o) => <option key={o.outlet_id} value={o.outlet_id}>{o.name_en}</option>)}
        </select>
      </label>
      <PasswordFields pw={pw} setPw={setPw} pw2={pw2} setPw2={setPw2} />
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button type="submit" disabled={busy}>Add user</button>
        <button type="button" className="secondary" onClick={() => onDone("")}>Cancel</button>
      </div>
    </form>
  );
}

function EditForm({ target, onDone }) {
  const [name, setName] = useState(target.full_name);
  const [email, setEmail] = useState(target.email);
  const [error, setError] = useState("");
  const save = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await api(`/admin/users/${target.user_id}`, { method: "PUT", json: { full_name: name, email } });
      onDone("The user has been updated.");
    } catch (err) {
      setError(err.message);
    }
  };
  return (
    <form className="card narrow" onSubmit={save}>
      <h3>Edit user</h3>
      <label>Full name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
      <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
      {error && <p className="error">{error}</p>}
      <div className="row"><button type="submit">Save</button><button type="button" className="secondary" onClick={() => onDone("")}>Cancel</button></div>
    </form>
  );
}

export default function Users() {
  const { user: me } = useAuth();
  const toast = useToast();
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState(null); // {kind: "new" | "password" | "edit", target}
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("all");

  const load = useCallback(() => api("/admin/users").then(setUsers).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const done = (msg) => { setForm(null); if (msg) toast(msg, "good"); load(); };
  const act = async (path, body, message) => {
    setError("");
    try {
      await api(path, { method: "POST", json: body });
      toast(message, "good");
      load();
    } catch (e) {
      setError(e.message);
    }
  };
  const remove = (u) => {
    if (window.confirm(`Remove ${u.full_name}? The account is deactivated and kept in the audit history.`)) {
      act(`/admin/users/${u.user_id}/active`, { active: false }, `${u.full_name} has been removed.`);
    }
  };

  const locked = (u) => u.locked_until && new Date(`${u.locked_until}Z`) > new Date();
  const shown = users.filter((u) => filter === "all" || (filter === "active" ? u.is_active : !u.is_active));

  return (
    <section>
      <PageHead title="Users" sub="Add outlet users, set temporary passwords and manage access.">
        <button onClick={() => setForm({ kind: "new" })}><Icon name="plus" size={16} />New user</button>
      </PageHead>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {form?.kind === "new" && <NewUserForm onDone={done} />}
      {form?.kind === "password" && <PasswordForm target={form.target} onDone={done} />}
      {form?.kind === "edit" && <EditForm target={form.target} onDone={done} />}
      <div className="chips">
        {[["all", "All"], ["active", "Active"], ["inactive", "Inactive"]].map(([k, t]) => (
          <button key={k} className={`chip ${filter === k ? "on" : ""}`} onClick={() => setFilter(k)}>{t}
            <b>{k === "all" ? users.length : users.filter((u) => (k === "active" ? u.is_active : !u.is_active)).length}</b></button>
        ))}
      </div>
      <div className="panel">
        <table>
          <thead><tr><th>User</th><th>Role</th><th>Status</th><th className="hide-sm">Last sign-in</th><th /></tr></thead>
          <tbody>
            {shown.map((u) => (
              <tr key={u.user_id}>
                <td><div className="user-cell"><span className="avatar small">{initials(u.full_name)}</span>
                  <div><b>{u.full_name}</b><div className="muted small">{u.email}</div></div></div></td>
                <td>{ROLE_NAMES[u.role]}{u.outlet_name ? <div className="muted small">{u.outlet_name}</div> : null}</td>
                <td>
                  {locked(u) ? <span className="badge bad">Locked</span>
                    : u.is_active ? <span className="badge good">Active</span>
                    : <span className="badge muted">{u.has_password ? "Inactive" : "No password"}</span>}
                  {u.is_active && u.must_change_password && <div className="muted small">Must set own password</div>}
                </td>
                <td className="small hide-sm">{formatTime(u.last_login_at) || "Never"}</td>
                <td className="actions">
                  <button className="ghost" onClick={() => setForm({ kind: "edit", target: u })}><Icon name="edit" size={15} />Edit</button>
                  <button className="ghost" onClick={() => setForm({ kind: "password", target: u })}><Icon name="lock" size={15} />Set password</button>
                  {locked(u) && <button className="ghost" onClick={() => act(`/admin/users/${u.user_id}/unlock`, undefined, `${u.full_name} has been unlocked.`)}>Unlock</button>}
                  {u.is_active && u.user_id !== me.user_id && u.role === "staff" &&
                    <button className="ghost danger-text" onClick={() => remove(u)}><Icon name="trash" size={15} />Remove</button>}
                  {u.is_active && u.user_id !== me.user_id && u.role !== "staff" &&
                    <button className="ghost" onClick={() => act(`/admin/users/${u.user_id}/active`, { active: false }, `${u.full_name} has been deactivated.`)}>Deactivate</button>}
                  {!u.is_active && u.has_password &&
                    <button className="ghost" onClick={() => act(`/admin/users/${u.user_id}/active`, { active: true }, `${u.full_name} has been activated.`)}>Activate</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
