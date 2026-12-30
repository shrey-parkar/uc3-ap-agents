import React, { useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { ROLE_NAMES } from "../labels.js";
import { PageHead } from "../ui/charts.jsx";

export default function Account() {
  const { user } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [next2, setNext2] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const save = async (e) => {
    e.preventDefault();
    setMsg("");
    setError("");
    if (next !== next2) { setError("The passwords do not match."); return; }
    try {
      await api("/auth/password", { method: "POST", json: { current_password: current, new_password: next } });
      setMsg("Your password has been changed.");
      setCurrent(""); setNext(""); setNext2("");
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <section>
      <PageHead title="My Account" icon="account" sub={`${user.full_name} · ${user.email} · ${user.role === "staff" ? (user.outlet_name || user.outlet_id) : ROLE_NAMES[user.role]}`} />
      <form className="card narrow" onSubmit={save}>
        <h3>Change password</h3>
        <label>Current password<input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required /></label>
        <label>New password<input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required /></label>
        <label>Confirm password<input type="password" autoComplete="new-password" value={next2} onChange={(e) => setNext2(e.target.value)} required /></label>
        <p className="muted small">At least 12 characters.</p>
        {error && <p className="error">{error}</p>}
        {msg && <p className="notice">{msg}</p>}
        <button type="submit">Change password</button>
      </form>
    </section>
  );
}
