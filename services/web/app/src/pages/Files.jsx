import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { GATE, PROCESSING, REASONS, formatBytes, formatTime } from "../labels.js";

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
      <div className="row spread">
        <h2>Uploaded files</h2>
        <div className="row">
          {user.role !== "staff" && (
            <select value={outlet} onChange={(e) => setOutlet(e.target.value)} aria-label="Outlet">
              <option value="">All outlets</option>
              {outlets.map((o) => <option key={o.outlet_id} value={o.outlet_id}>{o.outlet_code} · {o.name_en}</option>)}
            </select>
          )}
          <button className="secondary" onClick={load} disabled={loading}>{loading ? "Loading…" : "Refresh"}</button>
        </div>
      </div>
      <p className="muted">The newest 200 files. Times are UAE time.</p>
      {error && <p className="error">{error}</p>}
      {!loading && rows.length === 0 && !error && <p className="muted">Nothing uploaded yet.</p>}
      {rows.length > 0 && (
        <table>
          <thead><tr><th>File</th><th>Outlet</th><th>Uploaded</th><th>Size</th><th>Gate</th><th>Processing</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.file_code}>
                <td className="name"><div>{r.original_name}</div><div className="muted small">{r.file_code} · {r.upload_code}</div></td>
                <td>{r.outlet_id}</td>
                <td className="small">{formatTime(r.created_at)}</td>
                <td>{formatBytes(r.size_bytes)}</td>
                <td>
                  {r.reject_reason === "junk" ? <span className="badge muted">Ignored</span> :
                  <span className={`badge ${r.gate_status === "accepted" ? "good" : r.gate_status === "rejected" ? "bad" : r.gate_status === "cross_outlet_copy" ? "warn" : "muted"}`}>
                    {GATE[r.gate_status] || r.gate_status}
                  </span>}
                  {r.reject_reason && <div className="small muted">{REASONS[r.reject_reason] || r.reject_reason}</div>}
                </td>
                <td className="small">{PROCESSING[r.processing_status] || r.processing_status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
