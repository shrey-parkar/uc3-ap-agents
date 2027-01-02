import React, { useCallback, useEffect, useState } from "react";
import { api, apiBlob, saveBlob } from "../api.js";
import { formatDate, formatTime } from "../labels.js";
import { PageHead, Stat } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const isoWeek = (d) => {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const day = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - day);
  return Math.ceil(((t - new Date(Date.UTC(t.getUTCFullYear(), 0, 1))) / 86400000 + 1) / 7);
};

// Who did what and when, what the agents did and what they cost. Filter by day, week, month or year; download as Excel.
export default function AuditTrail() {
  const now = new Date();
  const [period, setPeriod] = useState("week");
  const [day, setDay] = useState(now.toISOString().slice(0, 10));
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [week, setWeek] = useState(isoWeek(now));
  const [kind, setKind] = useState("all");
  const [tab, setTab] = useState("events");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");

  const query = () => {
    const p = new URLSearchParams({ kind });
    if (period === "day") p.set("day", day);
    if (period === "week") { p.set("year", year); p.set("week", week); }
    if (period === "month") { p.set("year", year); p.set("month", month); }
    if (period === "year") p.set("year", year);
    return p.toString();
  };
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try { setData(await api(`/audit?${query()}`)); } catch (e) { setError(e.message); } finally { setLoading(false); }
  }, [period, day, year, month, week, kind]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);

  const download = async () => {
    setError("");
    try { saveBlob(await apiBlob(`/audit/export?${query()}`)); } catch (e) { setError(e.message); }
  };
  const years = Array.from({ length: 4 }, (_, i) => now.getFullYear() - i);
  const q = search.trim().toLowerCase();
  const events = (data?.events || []).filter((e) => !q || `${e.who} ${e.action} ${e.item} ${e.details}`.toLowerCase().includes(q));
  const runs = (data?.agent_runs || []).filter((r) => !q || `${r.agent} ${r.file} ${r.status}`.toLowerCase().includes(q));

  return (
    <section>
      <PageHead title="Audit Trail" sub="All user and agent activity, with agent processing cost.">
        <button onClick={download} disabled={loading}><Icon name="download" size={16} />Download Excel</button>
      </PageHead>
      <div className="panel filters">
        <div className="seg">
          {[["day", "Day"], ["week", "Week"], ["month", "Month"], ["year", "Year"]].map(([k, t]) => (
            <button key={k} className={period === k ? "on" : ""} onClick={() => setPeriod(k)}>{t}</button>
          ))}
        </div>
        {period === "day" && <input type="date" aria-label="Day" value={day} onChange={(e) => setDay(e.target.value)} />}
        {period !== "day" && <select aria-label="Year" value={year} onChange={(e) => setYear(Number(e.target.value))}>{years.map((y) => <option key={y}>{y}</option>)}</select>}
        {period === "month" && <select aria-label="Month" value={month} onChange={(e) => setMonth(Number(e.target.value))}>{MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select>}
        {period === "week" && <select aria-label="Week" value={week} onChange={(e) => setWeek(Number(e.target.value))}>{Array.from({ length: 53 }, (_, i) => <option key={i} value={i + 1}>Week {i + 1}</option>)}</select>}
        <select aria-label="Activity" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="all">All activity</option><option value="people">Users only</option><option value="agents">Agents and system</option>
        </select>
        <input type="search" placeholder="Search" aria-label="Search" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {data && (
        <div className="stats">
          <Stat label="Activities" value={data.events.length} icon="audit" tone="violet" sub={`${formatDate(data.from)} to ${formatDate(data.to)}`} />
          <Stat label="Agent runs" value={data.agent_runs.length} icon="bolt" tone="amber" sub="invoice, payment and follow-up" />
          <Stat label="Agent cost" value={`₹${data.total_cost_inr.toFixed(2)}`} icon="coin" tone="green"
            sub={data.cost_by_agent.map((c) => `${c.agent} ₹${c.cost_inr.toFixed(2)}`).join(" · ") || "no runs"} />
        </div>
      )}
      <div className="tabs" role="tablist">
        <button role="tab" className={tab === "events" ? "on" : ""} onClick={() => setTab("events")}>Activity<em>{events.length}</em></button>
        <button role="tab" className={tab === "runs" ? "on" : ""} onClick={() => setTab("runs")}>Agent runs and cost<em>{runs.length}</em></button>
      </div>
      {loading && <p className="muted">Loading…</p>}
      {tab === "events" && data && (
        <div className="panel">
          {events.length === 0 ? <p className="muted">No activity in this period.</p> : (
            <table>
              <thead><tr><th>Date and time</th><th>Who</th><th>Action</th><th className="hide-sm">Item</th><th>Result</th><th className="hide-sm">Details</th></tr></thead>
              <tbody>
                {events.map((e) => (
                  <tr key={e.id}>
                    <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(e.at)}</td>
                    <td><b>{e.who}</b><div className="muted small">{e.role}</div></td>
                    <td>{e.action}</td>
                    <td className="small muted hide-sm">{e.item}</td>
                    <td><span className={`badge ${e.result === "Done" ? "good" : "bad"}`}>{e.result}</span></td>
                    <td className="small muted hide-sm" style={{ maxWidth: 320 }}>{e.details}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
      {tab === "runs" && data && (
        <div className="panel">
          {runs.length === 0 ? <p className="muted">No agent runs in this period.</p> : (
            <table>
              <thead><tr><th>Started</th><th>Agent</th><th>File</th><th>Status</th><th className="num">Duration (s)</th><th className="num hide-sm">Tokens</th><th className="num hide-sm">DI pages</th><th className="num">Cost (₹)</th></tr></thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td className="small" style={{ whiteSpace: "nowrap" }}>{formatTime(r.started)}</td>
                    <td>{r.agent}</td>
                    <td className="small">{r.file || "—"}</td>
                    <td><span className={`badge ${r.status === "Succeeded" ? "good" : r.status === "Failed" ? "bad" : "muted"}`}>{r.status}</span></td>
                    <td className="num">{r.seconds ?? "—"}</td>
                    <td className="num hide-sm">{(r.tokens_in + r.tokens_out).toLocaleString()}</td>
                    <td className="num hide-sm">{r.di_pages}</td>
                    <td className="num">{r.cost_inr.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
