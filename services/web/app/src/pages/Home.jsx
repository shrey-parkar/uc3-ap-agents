import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { BATCH_STATUS, PROCESSING, formatTime } from "../labels.js";
import { Bars, Donut, Gauge, HBars, Meter, PageHead, Panel, Stat, Stepper, fmt, fmtAED, greeting, today } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

// Overview: one dashboard per role (GET /dashboard). Each person sees what they act on first.
export default function Home() {
  const { user } = useAuth();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/dashboard").then(setD).catch((e) => setError(e.message)); }, []);

  const nav = useNavigate();
  return (
    <div className="page">
      <PageHead kicker={today()} title={`${greeting()}, ${user.full_name.split(" ")[0]}`} wave sub={SUBTITLE[user.role]}>
        {user.role === "owner" && <button onClick={() => nav("/payments")}><Icon name="pay" size={16} />Payment runs</button>}
        {user.role === "accountant" && <button onClick={() => nav("/review")}><Icon name="search" size={16} />Open Review</button>}
      </PageHead>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {!d && !error && <div className="skeleton-grid"><div /><div /><div /><div /></div>}
      {d && user.role === "staff" && <StaffHome d={d} />}
      {d && user.role === "accountant" && <AccountantHome d={d} />}
      {d && user.role === "owner" && <OwnerHome d={d} />}
      {d && user.role === "admin" && <AdminHome d={d} />}
    </div>
  );
}

const SUBTITLE = {
  staff: "Your outlet's documents this week.",
  accountant: "Documents to review and the current payment run.",
  owner: "Cash position, payables and the current payment run.",
  admin: "User accounts, agent activity and running costs.",
};

function StaffHome({ d }) {
  const nav = useNavigate();
  const w = d.week;
  return (
    <>
      <div className="hero-cta compact">
        <div>
          <h2>Upload documents for {d.outlet.name}</h2>
          <p>Each document is usually processed within a minute.</p>
        </div>
        <button className="btn-light" onClick={() => nav("/upload")}><Icon name="upload" />Upload</button>
      </div>
      <div className="stats">
        <Stat label="Uploaded this week" value={fmt(w.uploaded)} icon="upload" tone="blue" sub="files accepted" />
        <Stat label="Processed" value={fmt(w.done)} icon="check" tone="green" sub={`${Math.round((w.done / Math.max(w.uploaded, 1)) * 100)}% of this week's files`} />
        <Stat label="In progress" value={fmt(w.in_progress)} icon="clock" tone="amber" sub="usually under a minute" />
        <Stat label="Not accepted" value={fmt(w.rejected)} icon="x" tone="red" sub="see Upload History" onClick={() => nav("/files")} />
      </div>
      <Panel title="Recent uploads" icon="files" action={<button className="ghost" onClick={() => nav("/files")}>Upload History <Icon name="arrow" size={15} /></button>}>
        {d.recent.length === 0 ? <p className="muted">No uploads yet.</p> : (
          <ul className="feed">
            {d.recent.slice(0, 6).map((f) => (
              <li key={f.file_code}>
                <span className={`feed-icon ${f.gate_status === "rejected" ? "bad" : f.processing_status === "done" ? "good" : "info"}`}>
                  <Icon name={f.gate_status === "rejected" ? "x" : f.processing_status === "done" ? "check" : "clock"} size={15} />
                </span>
                <div className="feed-main"><b>{f.original_name}</b><span>{f.gate_status === "rejected" ? "Not accepted" : PROCESSING[f.processing_status]}</span></div>
                <time>{formatTime(f.created_at)}</time>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </>
  );
}

export function RunCard({ run, role }) {
  const nav = useNavigate();
  if (!run) return <Panel title="Current payment run" icon="pay"><p className="muted">There is no payment run yet. One is prepared automatically on the scheduled payment day.</p></Panel>;
  const st = BATCH_STATUS[run.status] || { text: run.status, tone: "" };
  const todo = role === "owner"
    ? run.status === "approved" ? "Download the bank file and upload it in the bank portal." : run.status === "pending_approval" ? (run.approval_count ? "Waiting for second approval." : "Waiting for approval.") : null
    : run.status === "pending_approval" ? (run.i_approved ? "You have approved. Waiting for second approval." : "Please review this run and approve it, request changes or reject it.") : null;
  return (
    <section className="panel">
      <div className="run-head">
        <div>
          <h3>{run.batch_code} · Version {run.version_no} <span className={`badge ${st.tone}`}>{run.status === "pending_approval" && run.approval_count ? "Waiting for second approval" : st.text}</span></h3>
          <div className="meta"><span>{fmt(run.pay_line_count)} payments</span><span>{fmt(run.supplier_count)} suppliers</span></div>
        </div>
        <div className="run-total">{fmtAED(run.total_amount)}<small>this run</small></div>
      </div>
      <Stepper run={run} />
      {todo && (
        <div className="todo">
          <Icon name="bolt" /><span>{todo}</span>
          <button onClick={() => nav("/payments")}>Open run <Icon name="arrow" size={15} /></button>
        </div>
      )}
    </section>
  );
}

function RunMix({ run }) {
  const m = run?.mix || {};
  const v = (k) => Number(m[k]?.amount || 0);
  const slices = [
    { label: "To pay", value: v("pay"), color: "var(--s1)" },
    { label: "Credits applied", value: v("credit_applied"), color: "var(--s2)" },
    { label: "Deferred", value: v("deferred"), color: "var(--s3)" },
  ];
  if (!run) return <Panel title="This run" icon="pay"><p className="muted">No payment run yet.</p></Panel>;
  return (
    <Panel title="This run" sub="Amounts in AED by line type" icon="pay">
      <Donut centre={fmtAED(run.total_amount, true)} centreSub="to pay" slices={slices} size={170} />
    </Panel>
  );
}

function AccountantHome({ d }) {
  const nav = useNavigate();
  const sup = d.run?.by_supplier || [];
  return (
    <>
      <div className="stats">
        <Stat label="Documents to review" value={fmt(d.open_items)} icon="review" tone="amber" sub={`${fmt(d.blocking)} block a payment`} onClick={() => nav("/review")} />
        <Stat label="Invoices recorded this week" value={fmt(d.booked_week_count)} icon="doc" tone="blue" sub={fmtAED(d.booked_week_amount, true)} />
        <Stat label="Due in the next 7 days" value={fmtAED(d.due_7d_amount, true)} icon="clock" tone="violet" sub={`${fmt(d.due_7d_count)} invoices`} />
        <Stat label="Processed without issues" value={`${d.clean_rate}%`} icon="check" tone="green" sub="this week" />
      </div>
      <RunCard run={d.run} role="accountant" />
      <div className="grid-2">
        <Panel title="Documents read per day" sub="Last 14 days, all outlets" icon="files">
          <Bars labels={d.processed_per_day.map((x) => x.day)} series={[
            { name: "No issues", values: d.processed_per_day.map((x) => x.clean) },
            { name: "Sent to review", values: d.processed_per_day.map((x) => x.flagged) },
          ]} />
        </Panel>
        <RunMix run={d.run} />
      </div>
      <Panel title="Payments by supplier" sub="Current payment run, AED" icon="store">
        {sup.length ? <HBars money rows={sup.map((x) => ({ label: x.supplier, value: x.pay,
          sub: [x.deferred ? `deferred ${fmtAED(x.deferred, true)}` : "", x.excluded ? `excluded ${fmtAED(x.excluded, true)}` : ""].filter(Boolean).join(" · ") }))} />
          : <p className="muted">No payment run yet.</p>}
      </Panel>
    </>
  );
}

function OwnerHome({ d }) {
  const nav = useNavigate();
  const pct = Number(d.cash_limit) ? Math.round((Number(d.payable_week) / Number(d.cash_limit)) * 100) : 0;
  return (
    <>
      <div className="stats">
        <Stat label="To pay this week" value={fmtAED(d.payable_week)} icon="pay" tone="violet" sub={`${fmt(d.open_suppliers)} suppliers with open invoices`} />
        <Stat label="Cash limit" value={fmtAED(d.cash_limit)} icon="coin" tone="green" sub={`${pct}% used by this week's payables`} />
        <Stat label="Awaiting review" value={fmt(d.open_items)} icon="search" tone="amber" sub={`${fmt(d.blocking)} block a payment`} onClick={() => nav("/review")} />
        <Stat label="Paid this month" value={fmtAED(d.paid_month)} icon="check" tone="red" sub={`${fmt(d.paid_month_count)} payments`} />
      </div>
      <RunCard run={d.run} role="owner" />
      <div className="grid-2">
        <Panel title="Payables against the cash limit" icon="shield" action={<span className="pct-chip">{pct}%</span>}>
          <Gauge value={d.payable_week} limit={d.cash_limit} label="of the cash limit" left={fmtAED(d.payable_week, true)} right={fmtAED(d.cash_limit, true)} />
        </Panel>
        <Panel title="Limits today" icon="shield">
          <Meter label="Overdue invoices" value={d.overdue_amount} limit={Math.max(Number(d.open_payables), 1)} note={`${fmt(d.overdue_count)} past their due date`} />
          <div className="cost-line"><span>AI and document processing cost today</span><b>₹{fmt(d.ai_cost_today_inr)}</b></div>
        </Panel>
      </div>
      <div className="grid-2">
        <Panel title="Payables falling due" sub="Next 6 weeks, AED" icon="clock">
          <Bars money labels={d.due_by_week.map((x) => x.week)} series={[{ name: "Due", values: d.due_by_week.map((x) => x.amount) }]} />
        </Panel>
        <Panel title="Largest balances" sub="Top 5 suppliers, open AED" icon="store">
          <HBars money rows={d.top_suppliers.map((x) => ({ label: x.name, value: x.amount }))} />
        </Panel>
      </div>
      <Panel title="Purchases by outlet" sub="Invoices recorded this month, AED" icon="store">
        <HBars money color="var(--s2)" rows={d.by_outlet.map((x) => ({ label: x.name, value: x.amount }))} />
      </Panel>
    </>
  );
}

function AdminHome({ d }) {
  const nav = useNavigate();
  return (
    <>
      <div className="stats">
        <Stat label="Active users" value={fmt(d.users_active)} icon="users" tone="blue" sub={`${fmt(d.users_no_password)} without a password`} onClick={() => nav("/users")} />
        <Stat label="Locked accounts" value={fmt(d.users_locked)} icon="shield" tone="amber" sub="locked for 15 minutes after 5 failed sign-ins" />
        <Stat label="Agent runs today" value={fmt(d.runs_today)} icon="bolt" tone="violet" sub={`${fmt(d.errors_today)} ended with an error`} onClick={() => nav("/audit")} />
        <Stat label="Running cost today" value={`₹${fmt(d.cost_today_inr)}`} icon="coin" tone="green" sub={`₹${fmt(d.cost_14d_inr)} in the last 14 days`} />
      </div>
      <Panel title="Agent runs per day" sub="Last 14 days" icon="bolt" action={<button className="ghost" onClick={() => nav("/audit")}>Audit Trail <Icon name="arrow" size={15} /></button>}>
        <Bars labels={d.runs_per_day.map((x) => x.day)} series={[
          { name: "Completed", values: d.runs_per_day.map((x) => x.ok) },
          { name: "Error", values: d.runs_per_day.map((x) => x.failed) },
        ]} />
      </Panel>
    </>
  );
}
