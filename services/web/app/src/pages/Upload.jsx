import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { REASONS, RESULTS, formatBytes } from "../labels.js";
import { PageHead, greeting, today } from "../ui/charts.jsx";
import { FileList } from "./Files.jsx";
import Icon from "../ui/icons.jsx";

const MAX_FILES_PER_REQUEST = 10;
const MAX_BYTES_PER_REQUEST = 40 * 1024 * 1024;
const NEVER_SEND_BYTES = 50 * 1024 * 1024; // far over the 10 MB limit: not worth sending at all
const RETRY_DELAY_MS = 3000;
const MAX_RETRIES = 3;

// Groups files into requests of at most 10 files / 40 MB; a large file goes alone.
function batches(items) {
  const out = [];
  let cur = [];
  let size = 0;
  for (const it of items) {
    if (cur.length && (cur.length >= MAX_FILES_PER_REQUEST || size + it.file.size > MAX_BYTES_PER_REQUEST)) {
      out.push(cur);
      cur = [];
      size = 0;
    }
    cur.push(it);
    size += it.file.size;
  }
  if (cur.length) out.push(cur);
  return out;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export default function Upload() {
  const { user } = useAuth();
  const [outlets, setOutlets] = useState([]);
  const [outlet, setOutlet] = useState(user.role === "staff" ? user.outlet_id : "");
  const [items, setItems] = useState([]);
  const [running, setRunning] = useState(false);
  const [uploadCode, setUploadCode] = useState(null);
  const [error, setError] = useState("");
  const [drag, setDrag] = useState(false);
  const fileInput = useRef(null);
  const folderInput = useRef(null);

  const [recent, setRecent] = useState([]);
  const loadRecent = () => api("/uploads/files?limit=30").then(setRecent).catch(() => {});
  useEffect(() => { api("/outlets").then(setOutlets).catch((e) => setError(e.message)); loadRecent(); }, []);
  // While files are being read, refresh the list every 10 s.
  useEffect(() => {
    const busy = recent.some((r) => ["queued", "processing", "receiving"].includes(r.processing_status) && r.gate_status !== "rejected");
    if (!busy) return undefined;
    const t = setInterval(loadRecent, 10000);
    return () => clearInterval(t);
  }, [recent]);

  const add = (fileList) => {
    const files = Array.from(fileList || []);
    setItems((prev) => [
      ...prev,
      ...files.map((file, i) => ({
        id: `${Date.now()}-${prev.length + i}`,
        file,
        name: file.webkitRelativePath || file.name,
        status: file.size > NEVER_SEND_BYTES ? "not_sent" : "waiting",
        reason: file.size > NEVER_SEND_BYTES ? "too_large" : null,
      })),
    ]);
  };

  const update = (id, patch) => setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));

  const start = async () => {
    setError("");
    setRunning(true);
    let code = uploadCode;
    let queue = items.filter((it) => it.status === "waiting");
    try {
      for (let attempt = 0; queue.length && attempt <= MAX_RETRIES; attempt++) {
        if (attempt > 0) await sleep(RETRY_DELAY_MS);
        const again = [];
        for (const batch of batches(queue)) {
          batch.forEach((it) => update(it.id, { status: "sending" }));
          const form = new FormData();
          batch.forEach((it) => form.append("files", it.file, it.file.name));
          if (code) form.append("upload_code", code);
          if (user.role !== "staff") form.append("outlet_id", outlet);
          const res = await api("/uploads/files", { method: "POST", form });
          code = res.upload_code;
          setUploadCode(code);
          res.results.forEach((r, i) => {
            const it = batch[i];
            if (r.result === "retry" && attempt < MAX_RETRIES) {
              update(it.id, { status: "waiting", reason: null, message: r.message });
              again.push(it);
            } else {
              update(it.id, { status: r.result, reason: r.reason, message: r.message, fileCode: r.file_code,
                              duplicateOf: r.duplicate_of, originalOutlet: r.original_outlet,
                              convertedFrom: r.converted_from, pages: r.pages });
            }
          });
        }
        queue = again;
      }
    } catch (e) {
      setError(`${e.message} Files not yet sent are still waiting: press Upload again.`);
      setItems((prev) => prev.map((it) => (it.status === "sending" ? { ...it, status: "waiting" } : it)));
    } finally {
      setRunning(false);
      loadRecent();
    }
  };

  const reset = () => { setItems([]); setUploadCode(null); setError(""); };

  const counts = useMemo(() => {
    const c = {};
    items.forEach((it) => { c[it.status] = (c[it.status] || 0) + 1; });
    return c;
  }, [items]);
  const waiting = counts.waiting || 0;
  const needOutlet = user.role !== "staff" && !outlet;

  const onDrop = (e) => {
    e.preventDefault();
    setDrag(false);
    if (!running) add(e.dataTransfer.files);
  };

  return (
    <section>
      <PageHead kicker={today()} title={`${greeting()}, ${user.full_name.split(" ")[0]}`} wave
        sub="Supplier invoices, credit notes, statements and petty-cash receipts are accepted.">
        {items.length > 0 && <div className="summary">
          {(counts.accepted || 0) > 0 && <span className="badge good">{counts.accepted} uploaded</span>}
          {(counts.rejected || 0) + (counts.failed || 0) + (counts.not_sent || 0) > 0 &&
            <span className="badge bad">{(counts.rejected || 0) + (counts.failed || 0) + (counts.not_sent || 0)} not accepted</span>}
        </div>}
      </PageHead>

      {user.role !== "staff" && (
        <label className="inline">Outlet
          <select value={outlet} onChange={(e) => setOutlet(e.target.value)} disabled={running || !!uploadCode}>
            <option value="">Choose…</option>
            {outlets.map((o) => <option key={o.outlet_id} value={o.outlet_id}>{o.outlet_code} · {o.name_en}</option>)}
          </select>
        </label>
      )}

      <div className={`drop ${drag ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
           onDragLeave={() => setDrag(false)} onDrop={onDrop}>
        <div className="drop-icon"><Icon name="upload" size={30} /></div>
        <p><strong>Drag and drop files or a folder here</strong><br /><span className="muted small">PDF, JPG, JPEG, PNG, TIFF or iPhone photos (HEIC), up to 10 MB each.</span></p>
        <div className="row">
          <button type="button" disabled={running} onClick={() => fileInput.current.click()}><Icon name="upload" size={17} />Choose files</button>
          <button type="button" className="secondary" disabled={running} onClick={() => folderInput.current.click()}><Icon name="folder" size={17} />Choose folder</button>
        </div>
        <input ref={fileInput} type="file" multiple hidden onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        <input ref={folderInput} type="file" multiple hidden webkitdirectory="" directory=""
               onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      </div>

      {error && <p className="error" role="alert">{error}</p>}

      {items.length > 0 && (
        <div className="panel">
          <div className="row spread" style={{ marginTop: 0 }}>
            <div className="summary">
              {items.length} file{items.length === 1 ? "" : "s"}
              {Object.entries(counts).map(([k, n]) => <span key={k} className={`badge ${RESULTS[k]?.tone || ""}`}>{RESULTS[k]?.text || k}: {n}</span>)}
              {uploadCode && <span className="muted"> · upload {uploadCode}</span>}
            </div>
            <div className="row">
              <button onClick={start} disabled={running || waiting === 0 || needOutlet}>
                {running ? "Uploading…" : waiting ? `Upload ${waiting} file${waiting === 1 ? "" : "s"}` : "All files uploaded"}
              </button>
              <button className="secondary" onClick={reset} disabled={running}>Clear</button>
            </div>
          </div>
          {needOutlet && <p className="muted">Select the outlet these documents belong to.</p>}
          <table>
            <thead><tr><th>File</th><th>Size</th><th>Result</th><th>Details</th></tr></thead>
            <tbody>
              {items.map((it) => (
                <tr key={it.id}>
                  <td className="name">{it.name}</td>
                  <td>{formatBytes(it.file.size)}</td>
                  <td>{it.reason === "junk"
                    ? <span className="badge muted">Ignored</span>
                    : <span className={`badge ${RESULTS[it.status]?.tone || ""}`}>{RESULTS[it.status]?.text || it.status}</span>}</td>
                  <td className="small">
                    {it.reason && (REASONS[it.reason] || it.reason)}
                    {it.status === "accepted" && <>{it.fileCode}{it.pages ? ` · ${it.pages} page${it.pages > 1 ? "s" : ""}` : ""}{it.convertedFrom ? " · converted from HEIC" : ""}</>}
                    {it.status === "already_uploaded" && <>Already uploaded as {it.duplicateOf}</>}
                    {it.status === "cross_outlet_copy" && <>Same file as {it.duplicateOf} from {it.originalOutlet}. It will be checked by the accounts team.</>}
                    {(it.status === "failed" || it.status === "waiting") && it.message}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="panel">
        <div className="panel-head"><div><h3>Recent uploads</h3><p>Status of your latest files.</p></div>
          <button className="ghost" onClick={loadRecent}><Icon name="refresh" size={15} />Refresh</button></div>
        {recent.length ? <FileList rows={recent} compact /> : <p className="muted">No uploads yet.</p>}
      </div>
    </section>
  );
}
