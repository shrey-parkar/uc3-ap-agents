import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { PROCESSING, REASONS, formatBytes, formatTime } from "../labels.js";
import { Outlet, PageHead, Progress } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

// One status per file (1 uploaded, 2 processing, 3 finished). A file whose documents needed an accountant shows
// "Under review" while items are open, then "Reviewed by <name>"; a file read without help shows "Done".
export function fileStage(r) {
  if (r.gate_status === "rejected" || ["error", "upload_failed"].includes(r.processing_status)) {
    return { key: "failed", text: "Failed", tone: "bad", step: 3, bad: true };
  }
  if (r.gate_status === "already_uploaded" || r.gate_status === "cross_outlet_copy") {
    return { key: "duplicate", text: "Duplicate", tone: "", step: 3 };
  }
  if (r.processing_status === "processing") return { key: "processing", text: "Processing", tone: "info", step: 2 };
  if (r.processing_status === "done") {
    if (r.open_items > 0) return { key: "review", text: "Under review", tone: "warn", step: 3 };
    if (r.reviewed_by) return { key: "reviewed", text: `Reviewed by ${r.reviewed_by}`, tone: "good", step: 3 };
    return { key: "done", text: "Done", tone: "good", step: 3 };
  }
  return { key: "queued", text: "Queued", tone: "violet", step: 1 };
}

const STAGES = [["all", "All"], ["queued", "Queued"], ["processing", "Processing"], ["done", "Done"], ["review", "Under review"],
  ["reviewed", "Reviewed"], ["duplicate", "Duplicate"], ["failed", "Failed"]];

function why(r) {
  if (r.reject_reason) return REASONS[r.reject_reason] || r.reject_reason;
  if (r.gate_status === "cross_outlet_copy") return "Already uploaded by another outlet. The accounts team will check it.";
  if (r.gate_status === "already_uploaded") return "This file was already uploaded by your outlet.";
  if (r.open_items > 0) return `${r.open_items} item(s) awaiting review by the accounts team.`;
  return PROCESSING[r.processing_status] || r.processing_status;
}

// The list with filter chips. Used on Uploads and under the drop area on Upload.
export function FileList({ rows, compact = false }) {
  const [stage, setStage] = useState("all");
  const tagged = rows.map((r) => ({ ...r, st: fileStage(r) }));
  const count = (k) => (k === "all" ? tagged.length : tagged.filter((r) => r.st.key === k).length);
  const shown = tagged.filter((r) => stage === "all" || r.st.key === stage);
  return (
    <>
      <div className="chips">
        {STAGES.map(([k, t]) => (
          <button key={k} className={`chip ${stage === k ? "on" : ""}`} onClick={() => setStage(k)}>{t}<b>{count(k)}</b></button>
        ))}
      </div>
      {shown.length === 0 ? <p className="muted">No files in this list.</p> : (
        <table>
          <thead><tr><th>File</th>{!compact && <th className="hide-sm">Outlet</th>}<th className="hide-sm">Uploaded</th>{!compact && <th className="hide-sm">Size</th>}<th>Status</th><th className="hide-sm">Progress</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.file_code}>
                <td className="name">{r.original_name}{!compact && <div className="muted small">{r.file_code}</div>}
                  <div className="muted small show-sm">{formatTime(r.created_at)}</div></td>
                {!compact && <td className="hide-sm"><Outlet id={r.outlet_id} /></td>}
                <td className="muted hide-sm">{formatTime(r.created_at)}</td>
                {!compact && <td className="muted hide-sm">{formatBytes(r.size_bytes)}</td>}
                <td><span className={`badge ${r.st.tone}`} title={why(r)}>{r.st.text}</span>
                  {(r.st.bad || r.st.key === "duplicate") && <div className="muted small">{why(r)}</div>}</td>
                <td className="hide-sm"><Progress step={r.st.step} bad={r.st.bad} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

export default function Files() {
  const { user } = useAuth();
  const [rows, setRows] = useState([]);
  const [outlets, setOutlets] = useState([]);
  const [outlet, setOutlet] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const q = outlet ? `&outlet_id=${encodeURIComponent(outlet)}` : "";
      setRows(await api(`/uploads/files?limit=200${q}`));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [outlet]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (user.role !== "staff") api("/outlets").then(setOutlets).catch(() => {}); }, [user.role]);

  return (
    <section>
      <PageHead title="Upload History" sub="The latest 200 files and their status. Times are shown in UAE time.">
        {user.role !== "staff" && (
          <select value={outlet} onChange={(e) => setOutlet(e.target.value)} aria-label="Outlet">
            <option value="">All outlets</option>
            {outlets.map((o) => <option key={o.outlet_id} value={o.outlet_id}>{o.outlet_code} · {o.name_en}</option>)}
          </select>
        )}
        <button className="secondary" onClick={load} disabled={loading}><Icon name="refresh" size={16} />{loading ? "Loading…" : "Refresh"}</button>
      </PageHead>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {!loading && rows.length === 0 && !error && <div className="panel center muted">No uploads yet.</div>}
      {rows.length > 0 && <div className="panel"><FileList rows={rows} /></div>}
    </section>
  );
}
