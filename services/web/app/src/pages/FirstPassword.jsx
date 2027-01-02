import React, { useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import Icon, { BrandMark } from "../ui/icons.jsx";

// First sign-in (or after the admin reset the password): the user sets their own password before anything else.
export default function FirstPassword() {
  const { user, refresh, logout } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [next2, setNext2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async (e) => {
    e.preventDefault();
    setError("");
    if (next !== next2) { setError("The passwords do not match."); return; }
    setBusy(true);
    try {
      const r = await api("/auth/password", { method: "POST", json: { current_password: current, new_password: next } });
      refresh(r.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="center-page">
      <form className="card narrow" onSubmit={save}>
        <div className="brand inline"><BrandMark size={34} /><div><b>Al Bahar</b><span>Accounts Payable</span></div></div>
        <h2>Set your password</h2>
        <p className="muted">Welcome, {user.full_name}. Please replace the temporary password you received with a password of your own.</p>
        <label>Temporary password<input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required autoFocus /></label>
        <label>New password<input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required /></label>
        <label>Confirm password<input type="password" autoComplete="new-password" value={next2} onChange={(e) => setNext2(e.target.value)} required /></label>
        <p className="muted small">At least 12 characters.</p>
        {error && <p className="alert bad" role="alert"><Icon name="alert" />{error}</p>}
        <button type="submit" className="wide" disabled={busy}>{busy ? "Saving…" : "Save and continue"}</button>
        <button type="button" className="link-btn" onClick={() => logout()}>Sign out</button>
      </form>
    </div>
  );
}
