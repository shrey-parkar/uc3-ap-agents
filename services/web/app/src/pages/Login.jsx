import React, { useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import Icon, { BrandMark } from "../ui/icons.jsx";

export default function Login() {
  const { login } = useAuth();
  const [mode, setMode] = useState("signin");   // signin | forgot | code | done
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [next, setNext] = useState("");
  const [next2, setNext2] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [deactivated, setDeactivated] = useState(false);
  const [busy, setBusy] = useState(false);

  const run = async (fn) => {
    setBusy(true); setError(""); setInfo("");
    try { await fn(); } catch (err) {
      setError(err.message);
      setDeactivated(err.status === 403);
    } finally { setBusy(false); }
  };

  const signIn = (e) => { e.preventDefault(); run(async () => { try { await login(email, password); } finally { setPassword(""); } }); };
  const sendCode = (e) => {
    e.preventDefault();
    run(async () => {
      const r = await api("/auth/forgot", { method: "POST", json: { email } });
      setInfo(r.message); setMode("code");
    });
  };
  const reset = (e) => {
    e.preventDefault();
    if (next !== next2) { setError("The passwords do not match."); return; }
    run(async () => {
      await api("/auth/reset", { method: "POST", json: { email, code, new_password: next } });
      setMode("done"); setCode(""); setNext(""); setNext2("");
    });
  };
  const back = () => { setMode("signin"); setError(""); setInfo(""); setDeactivated(false); };

  return (
    <div className="login">
      <div className="login-art">
        <div className="brand"><BrandMark size={42} /><div><b>Al Bahar</b><span>Accounts Payable · Al Bahar Restaurants Group</span></div></div>
        <div className="illus">
          <DeskArt />
          <span className="float-chip" style={{ left: "4%", top: "8%" }}><i style={{ background: "#10b981" }} />Invoice <b>Verified</b></span>
          <span className="float-chip" style={{ right: "6%", top: "0%", animationDelay: "1.2s" }}><i style={{ background: "#0e6e8c" }} />VAT <b>5%</b></span>
          <span className="float-chip" style={{ right: "2%", bottom: "14%", animationDelay: "2.4s" }}><i style={{ background: "#f59e0b" }} />Payment run <b>Approved</b></span>
        </div>
        <div>
          <h1>Accounts payable, <em>simplified.</em></h1>
          <div className="step-pills">
            <span style={{ color: "#0b3a6e" }}>1. Upload</span><span style={{ color: "#0e6e8c" }}>2. Review</span>
            <span style={{ color: "#0f766e" }}>3. Approve</span><span style={{ color: "#b45309" }}>4. Pay</span>
          </div>
        </div>
      </div>
      <div className="login-form">
        {mode === "signin" && (
          <form onSubmit={signIn}>
            <h2>Sign in</h2>
            <label>Email
              <input type="email" autoComplete="username" value={email} onChange={(e) => { setEmail(e.target.value); setDeactivated(false); }} required autoFocus placeholder="name@company.ae" />
            </label>
            <label>Password
              <div className="pw">
                <input type={show ? "text" : "password"} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
                <button type="button" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}><Icon name="eye" size={18} /></button>
              </div>
            </label>
            {error && <p className="alert bad" role="alert"><Icon name="alert" />{error}</p>}
            <button type="submit" className="wide" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
            {!deactivated && <button type="button" className="link-btn" onClick={() => { setMode("forgot"); setError(""); }}>Forgot password?</button>}
          </form>
        )}
        {mode === "forgot" && (
          <form onSubmit={sendCode}>
            <h2>Reset your password</h2>
            <p className="muted small">Enter the email address of your account. We will send you a 6-digit code.</p>
            <label>Email<input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus /></label>
            {error && <p className="alert bad" role="alert"><Icon name="alert" />{error}</p>}
            <button type="submit" className="wide" disabled={busy}>{busy ? "Sending…" : "Send code"}</button>
            <button type="button" className="link-btn" onClick={back}>Back to sign in</button>
          </form>
        )}
        {mode === "code" && (
          <form onSubmit={reset}>
            <h2>Enter the code</h2>
            {info && <p className="notice small">{info}</p>}
            <label>6-digit code<input inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus /></label>
            <label>New password<input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required /></label>
            <label>Confirm password<input type="password" autoComplete="new-password" value={next2} onChange={(e) => setNext2(e.target.value)} required /></label>
            <p className="muted small">At least 12 characters.</p>
            {error && <p className="alert bad" role="alert"><Icon name="alert" />{error}</p>}
            <button type="submit" className="wide" disabled={busy}>{busy ? "Saving…" : "Set new password"}</button>
            <button type="button" className="link-btn" onClick={() => setMode("forgot")}>Send a new code</button>
          </form>
        )}
        {mode === "done" && (
          <form onSubmit={(e) => { e.preventDefault(); back(); }}>
            <h2>Password updated</h2>
            <p className="notice">Your password has been changed. You can now sign in with your new password.</p>
            <button type="submit" className="wide">Back to sign in</button>
          </form>
        )}
      </div>
    </div>
  );
}

// A friendly desk scene drawn in SVG (no image files): laptop with a chart, invoices, calculator, plant, coffee.
function DeskArt() {
  return (
    <svg viewBox="0 0 560 400" aria-hidden="true">
      <defs>
        <linearGradient id="desk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ffe3c2" /><stop offset="1" stopColor="#f8cfa0" /></linearGradient>
        <linearGradient id="scr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#2a2470" /><stop offset="1" stopColor="#3b2f8f" /></linearGradient>
        <linearGradient id="b1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#c4b5fd" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient>
        <linearGradient id="b2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5eead4" /><stop offset="1" stopColor="#14b8a6" /></linearGradient>
        <linearGradient id="b3" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#fde68a" /><stop offset="1" stopColor="#f59e0b" /></linearGradient>
        <filter id="sh" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="10" stdDeviation="12" floodColor="#5b4bb5" floodOpacity=".18" /></filter>
      </defs>
      {/* desk */}
      <path d="M60 250 Q280 228 500 250 L500 372 L60 372 Z" fill="url(#desk)" filter="url(#sh)" />
      <path d="M60 250 Q280 228 500 250" stroke="#e9b77f" strokeWidth="3" fill="none" />
      {/* plant */}
      <path d="M112 150 C88 110 86 80 96 60 C110 92 120 120 118 150Z" fill="#34d399" />
      <path d="M124 150 C132 104 150 82 170 70 C160 104 146 130 132 152Z" fill="#10b981" />
      <path d="M118 150 C112 118 118 96 126 80 C132 106 130 130 124 152Z" fill="#6ee7b7" />
      <path d="M100 150 h44 l-6 40 h-32z" fill="#f59e0b" /><rect x="96" y="146" width="52" height="8" rx="3" fill="#fbbf24" />
      {/* invoices */}
      <g transform="rotate(-8 170 250)" filter="url(#sh)">
        <rect x="112" y="180" width="118" height="150" rx="10" fill="#f5f3ff" />
        <rect x="128" y="196" width="46" height="9" rx="4" fill="#8b5cf6" />
        {[220, 236, 252, 268].map((y) => <rect key={y} x="128" y={y} width={y === 268 ? 60 : 86} height="6" rx="3" fill="#ddd6fe" />)}
      </g>
      <g transform="rotate(4 180 300)" filter="url(#sh)">
        <rect x="96" y="250" width="126" height="92" rx="10" fill="#fff" />
        <rect x="112" y="266" width="50" height="7" rx="3.5" fill="#c4b5fd" />
        <rect x="112" y="284" width="92" height="6" rx="3" fill="#e5e7eb" /><rect x="112" y="298" width="76" height="6" rx="3" fill="#e5e7eb" />
        <circle cx="196" cy="320" r="11" fill="none" stroke="#fb7185" strokeWidth="2.5" /><path d="M191 320l4 4 7-8" stroke="#fb7185" strokeWidth="2.5" fill="none" strokeLinecap="round" />
      </g>
      {/* laptop */}
      <g filter="url(#sh)">
        <rect x="200" y="56" width="216" height="150" rx="12" fill="#334155" />
        <rect x="210" y="66" width="196" height="130" rx="6" fill="url(#scr)" />
        <rect x="222" y="78" width="70" height="7" rx="3.5" fill="#a78bfa" /><rect x="222" y="91" width="40" height="5" rx="2.5" fill="#7c6cf0" />
        <rect x="226" y="146" width="14" height="38" rx="3" fill="url(#b1)" />
        <rect x="248" y="126" width="14" height="58" rx="3" fill="url(#b2)" />
        <rect x="270" y="138" width="14" height="46" rx="3" fill="url(#b3)" />
        <rect x="292" y="112" width="14" height="72" rx="3" fill="url(#b1)" />
        <path d="M226 136 L252 116 L276 124 L306 98" stroke="#fde68a" strokeWidth="2" fill="none" strokeLinecap="round" />
        <circle cx="362" cy="140" r="24" fill="none" stroke="#5eead4" strokeWidth="11" />
        <path d="M362 116 A24 24 0 0 0 340 150" fill="none" stroke="#f472b6" strokeWidth="11" />
        <path d="M180 206 h256 l-16 20 h-224z" fill="#e2e8f0" /><rect x="284" y="212" width="48" height="5" rx="2.5" fill="#94a3b8" />
      </g>
      {/* coffee */}
      <path d="M418 160 c-4-8 4-12 0-20 M432 160 c-4-8 4-12 0-20" stroke="#e5e7eb" strokeWidth="3" fill="none" strokeLinecap="round" />
      <ellipse cx="438" cy="214" rx="34" ry="8" fill="#f1f5f9" />
      <path d="M414 172 h44 l-5 40 h-34z" fill="#f43f5e" /><path d="M458 180 q14 2 10 16 q-3 8-12 8" stroke="#f43f5e" strokeWidth="5" fill="none" />
      {/* calculator */}
      <g transform="rotate(10 450 300)" filter="url(#sh)">
        <rect x="408" y="234" width="84" height="116" rx="12" fill="#475569" />
        <rect x="418" y="246" width="64" height="24" rx="5" fill="#a7f3d0" />
        <text x="450" y="263" textAnchor="middle" fontSize="11" fontWeight="700" fill="#065f46" fontFamily="Inter, sans-serif">664.86</text>
        {[0, 1, 2].map((r) => [0, 1, 2].map((c) => <rect key={`${r}${c}`} x={420 + c * 21} y={280 + r * 20} width="15" height="13" rx="3" fill="#94a3b8" />))}
      </g>
    </svg>
  );
}
