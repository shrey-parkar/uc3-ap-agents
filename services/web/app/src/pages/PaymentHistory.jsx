import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { BATCH_STATUS, formatAED, formatDate, formatTime } from "../labels.js";
import { PageHead, Stat } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const TRIGGERS = { schedule: "Scheduled", run_now: "Run now", rejection: "After rejection", invalidation: "Replacement" };

// Every payment run and version, filtered by year and month.
export default function PaymentHistory() {
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [openCode, setOpenCode] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setData(await api(`/batches/history?year=${year}${month ? `&month=${month}` : ""}`));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [year, month]);
  useEffect(() => { load(); }, [load]);

  const runs = data?.runs || [];
  const byCode = runs.reduce((m, r) => { (m[r.batch_code] = m[r.batch_code] || []).push(r); return m; }, {});
  const years = Array.from({ length: 4 }, (_, i) => now.getFullYear() - i);

  return (
    <section>
      <PageHead title="Payment History" sub="All payment runs and their versions for the selected period.">
        <select aria-label="Year" value={year} onChange={(e) => setYear(Number(e.target.value))}>
          {years.map((y) => <option key={y} value={y}>{y}</option>)}
        </select>
        <select aria-label="Month" value={month} onChange={(e) => setMonth(Number(e.target.value))}>
          <option value={0}>All months</option>
          {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
        </select>
        <button className="secondary" onClick={load} disabled={loading}><Icon name="refresh" size={16} />{loading ? "Loading…" : "Refresh"}</button>
      </PageHead>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {data && (
        <div className="stats">
          <Stat label="Payment runs" value={data.summary.runs} icon="pay" tone="violet" sub={`${data.summary.versions} version(s)`} />
          <Stat label="Paid runs" value={data.summary.paid_runs} icon="check" tone="green" sub="paid or closed" />
          <Stat label="Amount paid" value={`AED ${formatAED(data.summary.paid_total)}`} icon="coin" tone="amber" sub={`${formatDate(data.from)} to ${formatDate(data.to)}`} />
        </div>
      )}
      {data && runs.length === 0 && <div className="panel center muted">No payment runs in this period.</div>}
      {Object.entries(byCode).map(([code, versions]) => {
        const latest = versions[0];
        const st = BATCH_STATUS[latest.status] || { text: latest.status, tone: "" };
        return (
          <div key={code} className="panel">
            <button className="row spread plain-btn" onClick={() => setOpenCode(openCode === code ? null : code)} aria-expanded={openCode === code}>
              <div>
                <h3 style={{ margin: 0 }}>{code} <span className={`badge ${st.tone}`}>{st.text}</span></h3>
                <div className="muted small">Run date {formatDate(latest.run_date)} · {versions.length} version{versions.length === 1 ? "" : "s"}
                  {latest.approved_by ? ` · Approved by ${latest.approved_by}` : ""}{latest.bank_reference ? ` · Bank reference ${latest.bank_reference}` : ""}</div>
              </div>
              <div className="run-total">AED {formatAED(latest.total_amount || 0)}<small>{latest.supplier_count || 0} suppliers · {latest.pay_line_count || 0} invoices</small></div>
            </button>
            {openCode === code && (
              <table>
                <thead><tr><th>Version</th><th>Status</th><th>Started by</th><th>Prepared</th><th className="num">Total (AED)</th><th>Approved by</th><th>Paid</th><th>Notes</th></tr></thead>
                <tbody>
                  {versions.map((v) => (
                    <tr key={v.batch_version_id}>
                      <td>Version {v.version_no}</td>
                      <td><span className={`badge ${(BATCH_STATUS[v.status] || {}).tone || ""}`}>{(BATCH_STATUS[v.status] || {}).text || v.status}</span></td>
                      <td className="small">{v.requested_by_name || TRIGGERS[v.trigger_kind] || v.trigger_kind}</td>
                      <td className="small muted">{formatTime(v.submitted_at || v.created_at)}</td>
                      <td className="num">{v.total_amount != null ? formatAED(v.total_amount) : "—"}</td>
                      <td className="small">{v.approved_by || "—"}</td>
                      <td className="small">{v.marked_paid_at ? `${formatDate(v.value_date || v.marked_paid_at)}${v.paid_by_name ? ` by ${v.paid_by_name}` : ""}` : "—"}</td>
                      <td className="small muted">{v.reject_reason ? `Rejected: ${v.reject_reason}` : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        );
      })}
    </section>
  );
}
