import React, { useCallback, useEffect, useState } from "react";
import { api, apiBlob, saveBlob } from "../api.js";
import { useAuth } from "../auth.jsx";
import { BATCH_STATUS, CATEGORY_NAMES, LINE_TYPES, formatAED, formatDate, formatTime, humanise } from "../labels.js";
import { Gauge, HBars, PageHead, Panel, Stepper, fmtAED } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

// Payment runs (CONTRACT §4). Accountants: approve (2 different people) or reject with a reason.
// Owner: Run now, download the bank file after 2 approvals, pay it in the bank portal, then mark paid.
export default function Payments() {
  const { user } = useAuth();
  const [run, setRun] = useState(undefined);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setRun(await api("/batches/current"));
    } catch (e) {
      setError(e.message);
      setRun(null);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const act = async (fn, okText) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const r = await fn();
      setNotice(okText || r?.message || r?.next || "Done.");
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const canRunNow = user.role === "owner" && (!run || ["rejected", "invalidated", "archived", "needs_attention"].includes(run.status));

  return (
    <section>
      <PageHead title="Payment Runs" sub="Payment runs are prepared on the scheduled payment day, or on request. Two accountants approve each run before the owner pays it.">
        {canRunNow && <button disabled={busy} onClick={() => act(() => api("/batches/run-now", { method: "POST" }))}><Icon name="bolt" size={16} />Run now</button>}
        <button className="secondary" onClick={load} disabled={busy}><Icon name="refresh" size={16} />Refresh</button>
      </PageHead>
      {error && <p className="error">{error}</p>}
      {notice && <p className="notice">{notice}</p>}
      {run === undefined && <p className="muted">Loading…</p>}
      {run && run.status === "preparing" && <p className="notice"><Icon name="clock" size={14} /> The Payment Agent is preparing this run, which usually takes a few minutes. If the agent stopped part-way, the run is released automatically after an hour and Run now becomes available again.</p>}
      {run && run.status === "needs_attention" && <p className="alert bad"><Icon name="alert" size={14} /> This run could not be completed{run.attention_reason ? `: ${run.attention_reason}` : "."} {user.role === "owner" ? "Press Run now to prepare it again." : "The owner can press Run now to prepare it again."}</p>}
      {run === null && !error && <p className="muted">There are no payment runs yet. A run is prepared automatically on the scheduled payment day, or the owner can start one with Run now.</p>}
      {run && <Run run={run} user={user} busy={busy} act={act} />}
    </section>
  );
}

const TYPE_TONE = { pay: "good", credit_applied: "violet", deferred: "warn", excluded: "", difference: "bad" };

function Run({ run, user, busy, act }) {
  const [tab, setTab] = useState("pay");
  const st = BATCH_STATUS[run.status] || { text: run.status, tone: "" };
  const pay = run.lines.filter((l) => l.line_type === "pay");
  const others = run.lines.filter((l) => l.line_type !== "pay");
  const diffs = others.filter((l) => l.line_type === "difference");
  const approvedBy = run.approvals.filter((a) => a.decision === "approve");
  const iApproved = approvedBy.some((a) => a.user_id === user.user_id);
  const credits = others.filter((l) => l.line_type === "credit_applied");
  const excludedLines = others.filter((l) => ["deferred", "excluded"].includes(l.line_type));
  const approvalText = run.status === "pending_approval"
    ? (approvedBy.length === 0 ? null : `First approval by ${approvedBy[0].full_name}`)
    : approvedBy.length ? `Approved by ${approvedBy.map((a) => a.full_name).join(" and ")}` : null;
  const tabs = [["pay", "Payments", pay.length], ["other", "Excluded payments", excludedLines.length],
    ["diff", "Reconciliation", diffs.length], ["files", "Files", 4], ["history", "History", run.history?.length || 0]];

  return (
    <>
      <section className="panel">
        <div className="run-head">
          <div>
            <h3>{run.batch_code} · Version {run.version_no} <span className={`badge ${st.tone}`}>{run.status === "pending_approval" && approvedBy.length ? "Waiting for second approval" : run.status === "pending_approval" ? "Waiting for approval" : st.text}</span></h3>
            <div className="meta">
              {run.created_at && <span>{formatTime(run.created_at)}</span>}
              {run.pay_until && <span>Invoices due by {formatDate(run.pay_until)}</span>}
              <span>{run.supplier_count ?? 0} suppliers</span>
              {approvalText && <span>{approvalText}</span>}
            </div>
          </div>
          <div className="run-total">AED {formatAED(run.total_amount)}{run.cash_limit && <small>Cash limit AED {formatAED(run.cash_limit)}</small>}</div>
        </div>
        <Stepper run={run} />
        {run.bank_file_sha256 && <div className="sha">Bank file fingerprint (SHA-256) <code>{run.bank_file_sha256}</code></div>}
        {user.role === "accountant" && run.status === "pending_approval" && <Approve run={run} busy={busy} act={act} already={iApproved} />}
        {user.role === "owner" && run.status === "approved" && <OwnerPay run={run} pay={pay} busy={busy} act={act} />}

        <div className="tabs" role="tablist">
          {tabs.map(([k, t, n]) => <button key={k} role="tab" className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{t}<em>{n}</em></button>)}
        </div>
        {tab === "pay" && (pay.length === 0 ? <p className="muted">No payments in this run.</p> : (<>
          <table>
            <thead><tr><th>Invoice</th><th>Supplier</th><th>Due date</th><th className="num">Amount (AED)</th><th>Reason</th>{run.status === "archived" && <th>Bank result</th>}</tr></thead>
            <tbody>
              {pay.map((l) => (
                <tr key={l.batch_line_id}>
                  <td>{l.invoice_number}<div className="muted small">{formatDate(l.invoice_date)}</div></td>
                  <td>{l.supplier_name}</td>
                  <td>{formatDate(l.due_date)}</td>
                  <td className="num"><b>{formatAED(l.amount)}</b></td>
                  <td className="small muted" style={{ maxWidth: 300 }}>{humanise(l.reason)}</td>
                  {run.status === "archived" && <td className="small">{l.bank_result === "failed" ? <span className="badge bad">Returned{l.failure_reason ? `: ${l.failure_reason}` : ""}</span> : <span className="badge good">Paid</span>}</td>}
                </tr>
              ))}
            </tbody>
            <tfoot><tr><td colSpan={3}>Total</td><td className="num">{formatAED(run.total_amount)}</td><td colSpan={run.status === "archived" ? 2 : 1} /></tr></tfoot>
          </table>
          {credits.length > 0 && <><h4 style={{ marginTop: 16 }}>Credit notes applied</h4><LineTable lines={credits} /></>}
        </>))}
        {(tab === "other" || tab === "diff") && (
          <LineTable lines={tab === "diff" ? diffs : excludedLines} />
        )}
        {tab === "files" && <Files run={run} role={user.role} />}
        {tab === "history" && (
          <div className="feed">
            {(run.history || []).map((h) => (
              <li key={h.batch_version_id} style={{ listStyle: "none" }}>
                <span className="feed-icon info"><Icon name="pay" size={15} /></span>
                <div className="feed-main"><b>Version {h.version_no} · {(BATCH_STATUS[h.status] || {}).text || h.status}</b>
                  <span>AED {formatAED(h.total_amount)}{h.reject_reason ? ` · Reason: ${h.reject_reason}` : ""}</span></div>
                <time>{formatTime(h.created_at)}</time>
              </li>
            ))}
          </div>
        )}
      </section>

      <div className="grid-2">
        <Panel title="Payments by supplier" sub="This run, AED" icon="store">
          <HBars money rows={bySupplier(pay)} />
        </Panel>
        <Panel title="Run total against the cash limit" icon="shield">
          {run.cash_limit ? <Gauge value={run.total_amount} limit={run.cash_limit} label="of the cash limit"
            left={fmtAED(run.total_amount, true)} right={fmtAED(run.cash_limit, true)} /> : <p className="muted">No cash limit set.</p>}
        </Panel>
      </div>
    </>
  );
}

function LineTable({ lines }) {
  if (!lines.length) return <p className="muted">None.</p>;
  return (
    <table>
      <thead><tr><th>Type</th><th>Invoice</th><th>Supplier</th><th className="num">Amount (AED)</th><th>Reason</th></tr></thead>
      <tbody>
        {lines.map((l) => (
          <tr key={l.batch_line_id}>
            <td><span className={`badge ${TYPE_TONE[l.line_type] || ""}`}>{LINE_TYPES[l.line_type] || l.line_type}</span>
              {l.diff_type && <div className="small"><b>{CATEGORY_NAMES[l.diff_type] || l.diff_type}</b></div>}</td>
            <td>{l.invoice_number || "—"}</td>
            <td>{l.supplier_name}</td>
            <td className="num">{l.amount != null ? formatAED(l.line_type === "credit_applied" ? -Math.abs(l.amount) : l.amount) : "—"}</td>
            <td className="small muted" style={{ maxWidth: 340 }}>{humanise(l.reason)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function bySupplier(pay) {
  const m = {};
  pay.forEach((l) => { m[l.supplier_name] = (m[l.supplier_name] || 0) + Number(l.amount); });
  return Object.entries(m).sort((a, b) => b[1] - a[1]).map(([label, value]) => ({ label, value }));
}

// The Payment Agent's 4 outputs. The bank file is the owner's to download, and only after both approvals.
function Files({ run, role }) {
  const [error, setError] = useState("");
  const get = async (path) => {
    setError("");
    try { saveBlob(await apiBlob(path)); } catch (e) { setError(e.message); }
  };
  const has = (k) => run.files?.some((f) => f.kind === k);
  const soas = (run.files || []).filter((f) => f.kind.startsWith("soa:"));
  const names = Object.fromEntries(run.lines.map((l) => [l.supplier_id, l.supplier_name]));
  const base = `/batches/${run.batch_version_id}`;
  const bankOpen = role === "owner" && ["approved", "downloaded"].includes(run.status);
  return (
    <>
      <div className="files-grid">
        <div className="file-card">
          <h4><span className="file-ico bank"><Icon name="bank" size={17} /></span>Bank bulk-upload file</h4>
          <p>The file to upload in the bank portal. Its fingerprint is what the approvers confirm.</p>
          {bankOpen ? <OwnerBankButton run={run} />
            : <span className="lock"><Icon name="lock" size={14} />{role === "owner" ? "Available after both approvals" : "Downloaded by the owner after both approvals"}</span>}
        </div>
        <div className="file-card">
          <h4><span className="file-ico pack"><Icon name="doc" size={17} /></span>Approval sheet</h4>
          <p>Every payment with its reason, deferred and excluded payments, and the total against the cash limit.</p>
          <div className="row">
            {has("approval_pack_pdf") && <button className="secondary" onClick={() => get(`${base}/files/approval_pack_pdf`)}><Icon name="download" size={15} />PDF</button>}
            {has("approval_pack_xlsx") && <button className="secondary" onClick={() => get(`${base}/files/approval_pack_xlsx`)}><Icon name="download" size={15} />Excel</button>}
          </div>
        </div>
        <div className="file-card">
          <h4><span className="file-ico recon"><Icon name="sheet" size={17} /></span>Reconciliation report</h4>
          <p>Our records compared with goods received and supplier statements, with each difference explained.</p>
          {has("recon") && <div className="row"><button className="secondary" onClick={() => get(`${base}/files/recon`)}><Icon name="download" size={15} />Excel</button></div>}
        </div>
        <div className="file-card">
          <h4><span className="file-ico soa"><Icon name="files" size={17} /></span>Statements of account</h4>
          <p>One PDF per supplier: open items, payments in this run and the balance.</p>
          <div className="row">
            {soas.map((f) => {
              const sid = f.kind.slice(4);
              return <button key={f.kind} className="secondary" title={names[sid] || sid} onClick={() => get(`${base}/files/${encodeURIComponent(f.kind)}`)}>
                <Icon name="download" size={15} />{names[sid] || sid}</button>;
            })}
          </div>
        </div>
      </div>
      <p className="small muted" style={{ marginTop: 12 }}><Icon name="mail" size={13} /> A summary of this run was emailed to the accountants.</p>
      {error && <p className="error">{error}</p>}
    </>
  );
}

function OwnerBankButton({ run }) {
  const [err, setErr] = useState("");
  return (
    <div className="row">
      <button onClick={async () => { setErr(""); try { saveBlob(await apiBlob(`/batches/${run.batch_version_id}/bank-file`)); } catch (e) { setErr(e.message); } }}>
        <Icon name="download" size={15} />Download bank file</button>
      {err && <span className="error small">{err}</span>}
    </div>
  );
}

function Approve({ run, busy, act, already }) {
  const [mode, setMode] = useState("decide"); // decide | reject | changes
  const [reason, setReason] = useState("");
  const [drop, setDrop] = useState([]);
  const [add, setAdd] = useState([]);
  if (already) return <p className="notice">You have approved this version. Waiting for a second accountant to approve.</p>;
  const pay = run.lines.filter((l) => l.line_type === "pay" && l.invoice_id);
  const out = run.lines.filter((l) => ["deferred", "excluded"].includes(l.line_type) && l.invoice_id);
  const toggle = (list, set, id) => set(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  return (
    <div className="card" style={{ background: "#f8fbff" }}>
      <h3>Your decision</h3>
      <p className="small muted">Approving confirms exactly this bank file (fingerprint above). Any change creates a new version that needs new approvals.</p>
      <div className="row">
        <button disabled={busy} onClick={() => act(() => api(`/batches/${run.batch_version_id}/approve`,
          { method: "POST", json: { bank_file_sha256: run.bank_file_sha256 } }), "Approved.")}><Icon name="check" size={16} />Approve</button>
        <button className="secondary" disabled={busy} onClick={() => setMode(mode === "changes" ? "decide" : "changes")}><Icon name="edit" size={16} />Request changes</button>
        <button className="secondary" disabled={busy} onClick={() => setMode(mode === "reject" ? "decide" : "reject")}>Reject</button>
      </div>
      {mode === "changes" && (
        <div className="changes">
          <p className="small muted">Select payments to leave out, or excluded invoices to pay now. The Payment Agent prepares a new version with your changes; added invoices still pass every safety check.</p>
          <div className="grid-2">
            <div>
              <h4>Leave out of this run</h4>
              {pay.length === 0 && <p className="muted small">No payments.</p>}
              {pay.map((l) => (
                <label key={l.batch_line_id} className="check small"><input type="checkbox" checked={drop.includes(l.invoice_id)} onChange={() => toggle(drop, setDrop, l.invoice_id)} />
                  {l.supplier_name} · {l.invoice_number} · AED {formatAED(l.amount)}</label>
              ))}
            </div>
            <div>
              <h4>Pay in this run</h4>
              {out.length === 0 && <p className="muted small">No excluded invoices.</p>}
              {out.map((l) => (
                <label key={l.batch_line_id} className="check small"><input type="checkbox" checked={add.includes(l.invoice_id)} onChange={() => toggle(add, setAdd, l.invoice_id)} />
                  {l.supplier_name} · {l.invoice_number} · AED {formatAED(l.amount)}</label>
              ))}
            </div>
          </div>
          <label>Reason (at least 15 characters)<textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} /></label>
          <div className="row">
            <button disabled={busy || reason.trim().length < 15 || (drop.length + add.length === 0)}
              onClick={() => act(() => api(`/batches/${run.batch_version_id}/request-changes`, { method: "POST",
                json: { reason: reason.trim(), drop_invoice_ids: drop, add_invoice_ids: add } }))}>Send changes</button>
          </div>
        </div>
      )}
      {mode === "reject" && (
        <>
          <label>Reason for rejection (at least 15 characters)
            <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} />
          </label>
          <div className="row">
            <button className="danger" disabled={busy || reason.trim().length < 15}
              onClick={() => act(() => api(`/batches/${run.batch_version_id}/reject`, { method: "POST", json: { reason: reason.trim() } }))}>
              Reject this version
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function OwnerPay({ run, pay, busy, act }) {
  const [ref, setRef] = useState("");
  const [valueDate, setValueDate] = useState(new Date().toISOString().slice(0, 10));
  const [failed, setFailed] = useState({}); // batch_line_id -> reason
  const [error, setError] = useState("");

  const download = async () => {
    setError("");
    try {
      const f = await apiBlob(`/batches/${run.batch_version_id}/bank-file`);
      saveBlob(f);
    } catch (e) {
      setError(e.message);
    }
  };
  const lines = pay.map((l) => (l.batch_line_id in failed
    ? { batch_line_id: l.batch_line_id, result: "failed", failure_reason: failed[l.batch_line_id] || "returned by the bank" }
    : { batch_line_id: l.batch_line_id, result: "succeeded" }));

  return (
    <div className="card">
      <h3>Pay this run</h3>
      <ol className="small">
        <li>Download the bank file and upload it in the bank portal. {run.downloaded_at && <span className="muted">(downloaded {formatTime(run.downloaded_at)})</span>}</li>
        <li>When the bank has processed it, enter the bank reference, select any payment the bank returned, and mark the run as paid.</li>
      </ol>
      <div className="row"><button onClick={download} disabled={busy}><Icon name="download" size={16} />Download bank file</button></div>
      {error && <p className="error">{error}</p>}
      {run.downloaded_at && (
        <>
          <div className="row">
            <label>Bank reference<input value={ref} onChange={(e) => setRef(e.target.value)} maxLength={60} /></label>
            <label>Value date<input type="date" value={valueDate} onChange={(e) => setValueDate(e.target.value)} /></label>
          </div>
          <details>
            <summary className="small">Record a payment returned by the bank</summary>
            {pay.map((l) => (
              <div key={l.batch_line_id} className="row small">
                <label className="inline row">
                  <input type="checkbox" checked={l.batch_line_id in failed} onChange={(e) => {
                    const next = { ...failed };
                    if (e.target.checked) next[l.batch_line_id] = ""; else delete next[l.batch_line_id];
                    setFailed(next);
                  }} />
                  {l.supplier_name} · {l.invoice_number} · AED {formatAED(l.amount)}
                </label>
                {l.batch_line_id in failed && (
                  <input placeholder="Reason given by the bank" value={failed[l.batch_line_id]}
                    onChange={(e) => setFailed({ ...failed, [l.batch_line_id]: e.target.value })} />
                )}
              </div>
            ))}
          </details>
          <div className="row">
            <button disabled={busy || ref.trim().length < 3}
              onClick={() => act(() => api(`/batches/${run.batch_version_id}/mark-paid`,
                { method: "POST", json: { bank_reference: ref.trim(), value_date: valueDate, lines } }))}>
              Mark as paid
            </button>
          </div>
        </>
      )}
    </div>
  );
}
