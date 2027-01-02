import React, { useState } from "react";
import Icon from "./icons.jsx";

// Small SVG/HTML charts, no chart library. Rules (dataviz method): one hue for a single series, fixed
// categorical order for 2-3 series, status colours only for states (always with a label), thin marks
// with rounded data ends, recessive grid, a tooltip on every mark, numbers in text colours.

export const SERIES = ["var(--s1)", "var(--s2)", "var(--s3)"];
const nf = new Intl.NumberFormat("en-AE", { maximumFractionDigits: 0 });
export const fmt = (v) => nf.format(Number(v || 0));
export const fmtAED = (v, compact = false) => {
  const n = Number(v || 0);
  if (compact && Math.abs(n) >= 1000) {
    return `AED ${new Intl.NumberFormat("en-AE", { notation: "compact", maximumFractionDigits: 1 }).format(n)}`;
  }
  return `AED ${n.toLocaleString("en-AE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

// Hero number tile with an optional delta/sub line and an accent icon.
export function Stat({ label, value, sub, icon, tone = "blue", onClick }) {
  return (
    <div className={`stat tone-${tone} ${onClick ? "clickable" : ""}`} onClick={onClick} role={onClick ? "button" : undefined}>
      <div className="stat-top">
        <span className="stat-label">{label}</span>
        {icon && <span className="stat-icon"><Icon name={icon} size={18} /></span>}
      </div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

// Vertical bars. series: [{name, values:[...]}] (1 = single hue, 2-3 = stacked, legend shown).
export function Bars({ labels, series, height = 200, money = false, highlightLast = false }) {
  const [hover, setHover] = useState(null);
  const W = 640, H = height, L = 44, B = 26, T = 10, R = 8;
  const totals = labels.map((_, i) => series.reduce((s, se) => s + Number(se.values[i] || 0), 0));
  const max = niceMax(Math.max(...totals, 0));
  const ih = H - T - B, iw = W - L - R;
  const slot = iw / labels.length, bw = Math.min(34, slot * 0.58);
  const y = (v) => T + ih - (v / max) * ih;
  const ticks = [0, max / 2, max];
  const tickTxt = (v) => (money ? new Intl.NumberFormat("en-AE", { notation: "compact" }).format(v) : fmt(v));
  return (
    <div className="chart">
      {series.length > 1 && <Legend items={series.map((s, i) => ({ name: s.name, color: SERIES[i] }))} />}
      <div className="chart-box">
        <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" role="img"
          aria-label={`Bar chart: ${labels.map((l, i) => `${l} ${totals[i]}`).join(", ")}`}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" />
              <text x={L - 8} y={y(t) + 4} className="tick" textAnchor="end">{tickTxt(t)}</text>
            </g>
          ))}
          {labels.map((lab, i) => {
            const cx = L + slot * i + slot / 2;
            let acc = 0;
            return (
              <g key={lab} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={L + slot * i} y={T} width={slot} height={ih} fill="transparent" />
                {series.map((se, k) => {
                  const v = Number(se.values[i] || 0);
                  if (!v) return null;
                  const top = y(acc + v), bottom = y(acc);
                  acc += v;
                  const isTop = k === series.length - 1 || series.slice(k + 1).every((s2) => !Number(s2.values[i]));
                  const h = Math.max(bottom - top - (k > 0 ? 2 : 0), 1);
                  return <rect key={k} x={cx - bw / 2} y={top} width={bw} height={h} rx={isTop ? 4 : 0}
                    fill={SERIES[k]} opacity={hover === null || hover === i ? (highlightLast && i !== labels.length - 1 && series.length === 1 ? 0.55 : 1) : 0.35} />;
                })}
                <text x={cx} y={H - 8} className="tick" textAnchor="middle">{lab}</text>
              </g>
            );
          })}
        </svg>
        {hover !== null && (
          <div className="tip" style={{ left: `${((L + slot * hover + slot / 2) / W) * 100}%` }}>
            <b>{labels[hover]}</b>
            {series.map((se, k) => (
              <div key={k}><i style={{ background: SERIES[k] }} />{se.name}: {money ? fmtAED(se.values[hover]) : fmt(se.values[hover])}</div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// Horizontal bars, one hue, sorted by the caller. rows: [{label, value, sub}]
export function HBars({ rows, money = false, color = "var(--s1)", max: maxIn }) {
  const max = maxIn || Math.max(...rows.map((r) => Number(r.value)), 1);
  return (
    <div className="hbars">
      {rows.map((r) => (
        <div className="hbar" key={r.label} title={`${r.label}: ${money ? fmtAED(r.value) : fmt(r.value)}`}>
          <div className="hbar-label"><span>{r.label}</span>{r.sub && <small>{r.sub}</small>}</div>
          <div className="hbar-track"><div className="hbar-fill" style={{ width: `${(Number(r.value) / max) * 100}%`, background: color }} /></div>
          <div className="hbar-value">{money ? fmtAED(r.value, true) : fmt(r.value)}</div>
        </div>
      ))}
    </div>
  );
}

// Donut with a centre total; slices are states or 2-3 categories, each named in the legend with its count.
export function Donut({ slices, centre, centreSub, size = 150, side = false }) {
  const [hover, setHover] = useState(null);
  const total = slices.reduce((s, x) => s + Number(x.value), 0) || 1;
  const r = 52, c = 2 * Math.PI * r;
  let acc = 0;
  return (
    <div className={`donut ${side ? "side-legend" : ""}`}>
      <svg viewBox="0 0 140 140" width={size} height={size} role="img"
        aria-label={slices.map((s) => `${s.label} ${s.value}`).join(", ")}>
        <circle cx="70" cy="70" r={r} fill="none" stroke="var(--track)" strokeWidth="18" />
        {slices.map((s, i) => {
          const frac = Number(s.value) / total;
          const len = Math.max(frac * c - (slices.length > 1 ? 2 : 0), 0);
          const el = (
            <circle key={s.label} cx="70" cy="70" r={r} fill="none" stroke={s.color} strokeWidth={hover === i ? 22 : 18} strokeLinecap="butt"
              strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-acc * c} transform="rotate(-90 70 70)"
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} style={{ transition: "stroke-width .15s" }}>
              <title>{`${s.label}: ${s.value}`}</title>
            </circle>
          );
          acc += frac;
          return el;
        })}
        <text x="70" y="68" textAnchor="middle" className="donut-total"
          style={{ fontSize: String(hover === null ? centre : fmt(slices[hover].value)).length > 6 ? 13 : 20 }}>{hover === null ? centre : fmt(slices[hover].value)}</text>
        <text x="70" y="86" textAnchor="middle" className="donut-sub">{hover === null ? centreSub : slices[hover].label}</text>
      </svg>
      <ul className="donut-legend">
        {slices.map((s, i) => (
          <li key={s.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <i style={{ background: s.color }} />{s.label}<b>{fmt(s.value)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

// Progress against a limit (cash limit, daily AI budget). Turns warning colour past 85 %, critical past 100 %.
export function Meter({ label, value, limit, money = true, prefix = "", note }) {
  const show = (v) => (prefix ? `${prefix}${fmt(v)}` : money ? fmtAED(v, true) : fmt(v));
  const pct = limit ? (Number(value) / Number(limit)) * 100 : 0;
  const tone = pct > 100 ? "critical" : pct > 85 ? "warning" : "ok";
  return (
    <div className="meter">
      <div className="meter-head">
        <span>{label}</span>
        <span className="meter-num">{show(value)} <small>of {show(limit)}</small></span>
      </div>
      <div className="meter-track"><div className={`meter-fill ${tone}`} style={{ width: `${Math.min(pct, 100)}%` }} /></div>
      <div className="meter-foot"><span>{pct.toFixed(0)} % used</span>{note && <span>{note}</span>}</div>
    </div>
  );
}

// Where a payment run is: prepared → 2 approvals → bank file → paid → closed.
export const RUN_STEPS = [
  { key: "pending_approval", label: "Prepared", icon: "doc" },
  { key: "approval_1", label: "First approval", icon: "check" },
  { key: "approved", label: "Second approval", icon: "shield" },
  { key: "downloaded", label: "Bank file", icon: "download" },
  { key: "marked_paid", label: "Paid", icon: "bank" },
  { key: "archived", label: "Closed", icon: "check" },
];

// Index of the step being worked on now; steps before it are done (6 = all done).
export function runStepIndex(run) {
  if (!run) return -1;
  const s = run.status;
  if (s === "archived") return 6;
  if (s === "marked_paid") return 5;
  if (s === "approved") return run.downloaded_at ? 4 : 3;
  if (s === "pending_approval") return (run.approval_count || run.approvals?.filter((a) => a.decision === "approve").length || 0) >= 1 ? 2 : 1;
  return 0;
}

export function Stepper({ run }) {
  const at = runStepIndex(run);
  const stopped = run && ["rejected", "invalidated", "needs_attention"].includes(run.status);
  return (
    <ol className={`stepper ${stopped ? "stopped" : ""}`}>
      {RUN_STEPS.map((st, i) => (
        <li key={st.key} className={i < at ? "done" : i === at ? "now" : ""}>
          <span className="dot">{i < at ? <Icon name="check" size={14} /> : i + 1}</span>
          <span className="lbl">{st.label}</span>
        </li>
      ))}
    </ol>
  );
}

export function Legend({ items }) {
  return (
    <div className="legend">
      {items.map((it) => <span key={it.name}><i style={{ background: it.color }} />{it.name}</span>)}
    </div>
  );
}

export function Panel({ title, sub, icon, action, children, className = "" }) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-head">
        <div>
          <h3>{icon && <Icon name={icon} size={17} />}{title}</h3>
          {sub && <p>{sub}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function PageHead({ title, sub, kicker, wave = false, children }) {
  return (
    <div className="page-head">
      <div className="page-title">
        {kicker && <p className="kicker">{kicker}</p>}
        <h1>{title}{wave && <> <span className="wave" aria-hidden="true">👋</span></>}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
      {children && <div className="page-actions">{children}</div>}
    </div>
  );
}

// "Thursday, 17 December" in UAE time, and a greeting for the hour.
export function today() {
  return new Date().toLocaleDateString("en-GB", { timeZone: "Asia/Dubai", weekday: "long", day: "numeric", month: "long" });
}
export function greeting() {
  const h = Number(new Date().toLocaleString("en-GB", { timeZone: "Asia/Dubai", hour: "2-digit", hour12: false }));
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

// Half-circle gauge: share of a limit used. Turns amber past 85 %, red past 100 %; the number is always printed.
export function Gauge({ value, limit, label = "used", left, right }) {
  const pct = limit ? (Number(value) / Number(limit)) * 100 : 0;
  const shown = Math.min(Math.max(pct, 0), 100);
  const r = 80, len = Math.PI * r;
  const col = pct > 100 ? "url(#gRed)" : pct > 85 ? "url(#gAmber)" : "url(#gViolet)";
  return (
    <div className="gauge">
      <svg viewBox="0 0 200 120" width="100%" style={{ maxWidth: 260 }} role="img" aria-label={`${pct.toFixed(0)} % ${label}`}>
        <defs>
          <linearGradient id="gViolet" x1="0" x2="1"><stop offset="0" stopColor="#a78bfa" /><stop offset="1" stopColor="#6366f1" /></linearGradient>
          <linearGradient id="gAmber" x1="0" x2="1"><stop offset="0" stopColor="#fbbf24" /><stop offset="1" stopColor="#f97316" /></linearGradient>
          <linearGradient id="gRed" x1="0" x2="1"><stop offset="0" stopColor="#fb7185" /><stop offset="1" stopColor="#e11d48" /></linearGradient>
        </defs>
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="var(--track)" strokeWidth="16" strokeLinecap="round" />
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke={col} strokeWidth="16" strokeLinecap="round"
          strokeDasharray={`${Math.max((shown / 100) * len, 0.1)} ${len}`} />
        <text x="100" y="92" textAnchor="middle" className="gauge-num">{pct < 1 && pct > 0 ? "<1" : pct.toFixed(0)} %</text>
        <text x="100" y="112" textAnchor="middle" className="gauge-sub">{label}</text>
      </svg>
      {(left || right) && <div className="gauge-foot"><span>{left}</span><span>{right}</span></div>}
    </div>
  );
}

// Outlet pill: the same outlet always gets the same colour.
export function Outlet({ id }) {
  if (!id) return <span className="muted">—</span>;
  const n = parseInt(String(id).replace(/\D/g, ""), 10) || 0;
  return <span className={`outlet o${n % 6}`}>{id}</span>;
}

// Three-step progress: uploaded → read → done. step 1..3; bad = stopped.
export function Progress({ step, bad = false }) {
  return (
    <span className={`progress ${bad ? "bad" : step >= 3 ? "done" : ""}`} role="img" aria-label={bad ? "stopped" : `step ${step} of 3`}>
      {[1, 2, 3].map((i) => <i key={i} className={i <= step ? "on" : ""} />)}
    </span>
  );
}
