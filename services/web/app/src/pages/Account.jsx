import React, { useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { ROLE_NAMES } from "../labels.js";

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
    if (next !== next2) { setError("The two new passwords differ."); return; }
    try {
      await api("/auth/password", { method: "POST", json: { current_password: current, new_password: next } });
      setMsg("Password changed.");
      setCurrent(""); setNext(""); setNext2("");
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <section>
      <h2>My account</h2>
      <p>{user.full_name} · {user.email} · {ROLE_NAMES[user.role]}{user.outlet_id ? ` · ${user.outlet_id}` : ""}</p>
      <form className="card narrow" onSubmit={save}>
        <h3>Change password</h3>
        <label>Current password<input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required /></label>
        <label>New password (12+ characters)<input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required /></label>
        <label>New password again<input type="password" autoComplete="new-password" value={next2} onChange={(e) => setNext2(e.target.value)} required /></label>
        {error && <p className="error">{error}</p>}
        {msg && <p className="notice">{msg}</p>}
        <button type="submit">Change password</button>
      </form>
    </section>
  );
}
