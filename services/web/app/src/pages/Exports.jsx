import React, { useEffect, useState } from "react";
import { api, apiBlob, saveBlob } from "../api.js";
import { formatBytes, formatTime } from "../labels.js";
import { Outlet, PageHead, Stat } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

const monthName = (ym) => new Date(`${ym}-01T00:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });

// The accounting imports the Invoice Agent keeps up to date after every file: one AP import per outlet per month,
// and one petty-cash workbook per month with a tab per outlet. Rows needing review are highlighted in the files.
export default function Exports() {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const load = () => api("/exports").then(setRows).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  const get = async (path) => {
    setError("");
    try { saveBlob(await apiBlob(`/exports/file?path=${encodeURIComponent(path)}`)); } catch (e) { setError(e.message); }
  };
  const months = rows ? [...new Set(rows.map((r) => r.month))] : [];
  return (
    <section>
      <PageHead title="Accounting Exports"
        sub="Excel files for import into the accounting system. They are updated after each document and after each review decision. Rows that need review are highlighted in yellow; duplicates in grey.">
        <button className="secondary" onClick={load}><Icon name="refresh" size={16} />Refresh</button>
      </PageHead>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {rows && (
        <div className="stats">
          <Stat label="AP import files" value={rows.filter((r) => r.kind === "ap_import").length} icon="sheet" tone="violet" sub="one per outlet per month" />
          <Stat label="Petty-cash workbooks" value={rows.filter((r) => r.kind === "petty_cash").length} icon="coin" tone="green" sub="one per month, one sheet per outlet" />
          <Stat label="Months" value={months.length} icon="clock" tone="amber" sub={months[0] ? `latest: ${monthName(months[0])}` : "none yet"} />
          <Stat label="Outlets" value={new Set(rows.filter((r) => r.outlet_id).map((r) => r.outlet_id)).size} icon="store" tone="red" sub="with an AP import" />
        </div>
      )}
      {rows && rows.length === 0 && <div className="panel center muted">No exports yet: they appear after the first invoice is booked.</div>}
      {months.map((m) => (
        <div className="panel" key={m}>
          <div className="panel-head"><div><h3><Icon name="sheet" />{monthName(m)}</h3><p>{m}</p></div></div>
          <table>
            <thead><tr><th>File</th><th>What it is</th><th>Outlet</th><th className="hide-sm">Size</th><th className="hide-sm">Last rebuilt</th><th /></tr></thead>
            <tbody>
              {rows.filter((r) => r.month === m).map((r) => (
                <tr key={r.path}>
                  <td className="name">{r.file_name}</td>
                  <td>{r.kind === "petty_cash" ? <span className="badge good">Petty cash · tab per outlet</span> : <span className="badge violet">AP import</span>}</td>
                  <td>{r.outlet_id ? <Outlet id={r.outlet_id} /> : <span className="muted">All outlets</span>}</td>
                  <td className="muted hide-sm">{formatBytes(r.size_bytes)}</td>
                  <td className="muted hide-sm">{formatTime(r.updated_at)}</td>
                  <td><button className="secondary" onClick={() => get(r.path)}><Icon name="download" size={15} />Download</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}
