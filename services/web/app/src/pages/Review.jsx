import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api, apiBlob } from "../api.js";
import { useAuth } from "../auth.jsx";
import { ACTIONS, DECISIONS, SEVERITY_TONE, flagName, formatAED, formatDate, formatTime, humanise } from "../labels.js";
import { Outlet, PageHead, Stat } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";
import { useToast } from "../ui/toast.jsx";

// Review: one row per document, with every issue the agents found on it. Opening a row shows the original next
// to the issues and one Resolve form; one Save settles everything it can (one database transaction).
const NEEDS_CONFIRMATION = ["TRN_MISMATCH", "SUPPLIER_NAME_MISMATCH", "NOT_ADDRESSED_TO_COMPANY", "BANK_DETAILS_MISMATCH"];
const SEV_ORDER = { high: 0, medium: 1, low: 2 };

export default function Review() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(null);
  const [sev, setSev] = useState("all");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setRows(await api("/review/documents?limit=500"));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  if (open) {
    const close = (changed) => { setOpen(null); if (changed) load(); };
    return open.document_code
      ? <DocumentReview group={open} onClose={close} />
      : <SingleItem id={open.items[0]} onClose={close} />;
  }

  const count = (k) => rows.filter((g) => (k === "blocking" ? g.blocks_payment : g.severity === k)).length;
  const shown = rows.filter((g) => sev === "all" || (sev === "blocking" ? g.blocks_payment : g.severity === sev));
  const issues = rows.reduce((n, g) => n + g.items.length, 0);
  return (
    <section>
      <PageHead title="Review" sub="Documents the agents could not complete on their own. The most important are listed first.">
        <button className="secondary" onClick={load} disabled={loading}><Icon name="refresh" size={16} />{loading ? "Loading…" : "Refresh"}</button>
      </PageHead>
      <div className="stats">
        <Stat label="Documents to review" value={rows.length} icon="doc" tone="violet" sub={`${issues} issue${issues === 1 ? "" : "s"} in total`} />
        <Stat label="Blocking payment" value={count("blocking")} icon="alert" tone="red" sub="excluded from payment runs" />
        <Stat label="High priority" value={count("high")} icon="bolt" tone="amber" sub="supplier, totals or bank details" />
        <Stat label="Low priority" value={count("low")} icon="check" tone="green" sub="usually a quick confirmation" />
      </div>
      <div className="chips">
        {[["all", "All", rows.length], ["blocking", "Blocking payment", count("blocking")], ["high", "High", count("high")],
          ["medium", "Medium", count("medium")], ["low", "Low", count("low")]].map(([k, t, n]) => (
          <button key={k} className={`chip ${sev === k ? "on" : ""}`} onClick={() => setSev(k)}>{t}<b>{n}</b></button>
        ))}
      </div>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {!loading && !error && rows.length === 0 && <div className="card center small"><Icon name="check" size={28} /><p>Nothing to review. All documents are complete.</p></div>}
      {shown.length > 0 && (
        <div className="panel">
          <table>
            <thead><tr><th>Document</th><th className="hide-sm">Outlet</th><th>Supplier</th><th className="num">Total (AED)</th><th>Issues</th><th className="hide-sm">Raised</th><th /></tr></thead>
            <tbody>
              {shown.map((g) => (
                <tr key={g.key} className="clickable" onClick={() => setOpen(g)}>
                  <td style={{ whiteSpace: "nowrap" }}>{g.invoice_number ? <b>{g.invoice_number}</b> : <span className="muted">{g.document_code ? "No number" : "Supplier-wide"}</span>}
                    <div className="muted small">{g.document_code || ""}</div></td>
                  <td className="hide-sm"><Outlet id={g.outlet_id} /></td>
                  <td>{g.supplier || <span className="muted">Unknown</span>}</td>
                  <td className="num">{g.total != null ? formatAED(g.total) : "—"}</td>
                  <td>
                    <span className={`badge ${SEVERITY_TONE[g.severity] || ""}`}>{flagName(g.flags[0])}</span>
                    {g.flags.length > 1 && <span className="badge muted">+{g.flags.length - 1} more</span>}
                    {g.blocks_payment && <span className="badge bad">Blocks payment</span>}
                  </td>
                  <td className="small muted hide-sm">{formatTime(g.created_at)}</td>
                  <td><button className="secondary">Open <Icon name="arrow" size={15} /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ one document, all its issues

function useOriginal(fileCode) {
  const [view, setView] = useState(null);
  useEffect(() => {
    let url;
    if (!fileCode) return undefined;
    apiBlob(`/files/${encodeURIComponent(fileCode)}/content`).then((f) => {
      url = URL.createObjectURL(f.blob);
      setView({ url, type: f.blob.type });
    }).catch(() => setView({ error: true }));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [fileCode]);
  return view;
}

function Viewer({ view, page, title }) {
  return (
    <div className="panel viewer">
      <h3>{title}</h3>
      {!view && <div className="empty"><div><Icon name="doc" size={40} /><p>Loading the document…</p></div></div>}
      {view?.error && <div className="empty"><div><Icon name="alert" size={40} /><p>The original file could not be loaded.</p></div></div>}
      {view?.url && (view.type.startsWith("image/")
        ? <img src={view.url} alt="Original document" style={{ maxWidth: "100%" }} />
        : <iframe title="Original document" src={`${view.url}#page=${page}`} />)}
    </div>
  );
}

// The facts worth showing from an issue's details, in plain words.
function IssueFacts({ it }) {
  const d = it.details || {};
  const facts = [];
  if (d.document_trn) facts.push(["TRN on the document", d.document_trn]);
  if (d.printed_name) facts.push(["Name on the document", d.printed_name]);
  if (d.addressed_to) facts.push(["Addressed to", d.addressed_to]);
  if (d.iban_last4) facts.push(["Bank account on the document", `ending ${d.iban_last4}`]);
  if (d.trn && it.flag_code === "SUPPLIER_REQUESTED") facts.push(["TRN", d.trn]);
  if (Array.isArray(d.candidates) && d.candidates.length) facts.push(["Possible suppliers", d.candidates.slice(0, 3).map((c) => c.name_en || c.supplier_id).join(", ")]);
  if (d.duplicate_of_document_code || d.original_number) facts.push(["Same as", d.duplicate_of_document_code || d.original_number]);
  if (Array.isArray(d.fields)) facts.push(["Fields", d.fields.join(", ")]);
  if (!facts.length) return null;
  return <div className="facts small">{facts.map(([k, v]) => <div key={k}><span>{k}</span><b>{String(v)}</b></div>)}</div>;
}

function DocumentReview({ group, onClose }) {
  const { user } = useAuth();
  const toast = useToast();
  const [doc, setDoc] = useState(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [decision, setDecision] = useState("");
  const [values, setValues] = useState({});
  const [note, setNote] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [confirmed, setConfirmed] = useState([]);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    api(`/documents/${encodeURIComponent(group.document_code)}`).then((d) => {
      setDoc(d);
      setValues(Object.fromEntries((d.form?.fields || []).map((f) => [f.key, f.value || ""])));
    }).catch((e) => setError(e.message));
  }, [group.document_code, reload]);
  const view = useOriginal(doc?.file_code);

  const open = useMemo(() => (doc?.review_items || []).filter((i) => i.status === "open")
    .sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity]), [doc]);
  const done = useMemo(() => (doc?.review_items || []).filter((i) => i.status !== "open"), [doc]);
  const acts = new Set(open.flatMap((i) => i.allowed_actions));
  const choices = useMemo(() => {
    const c = [];
    if (open.some((i) => i.allowed_actions.some((a) => ["fix_fields", "accept"].includes(a)))) c.push("save");
    if (acts.has("request_new_supplier")) c.push("request_supplier");
    if (acts.has("map_supplier")) c.push("choose_supplier");
    if (acts.has("confirm_duplicate")) c.push("confirm_duplicate");
    if (acts.has("override_duplicate")) c.push("not_duplicate");
    if (doc?.invoice) c.push("hold");
    c.push("reject");
    return c;
  }, [open, doc]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!decision && choices.length) setDecision(choices[0]); }, [choices, decision]);

  if (error) return <section><button className="back" onClick={() => onClose(false)}>← Back</button><p className="alert bad">{error}</p></section>;
  if (!doc) return <p className="muted">Loading…</p>;

  const inv = doc.invoice || {};
  const fields = doc.form?.fields || [];
  const shownFields = showAll ? fields : fields.filter((f) => f.flagged || f.low_confidence);
  const needsNote = ["hold", "reject", "not_duplicate"].includes(decision);
  const candidates = open.find((i) => i.flag_code === "SUPPLIER_AMBIGUOUS")?.details?.candidates || [];
  const owner = user.role === "owner";

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setFormError("");
    const changed = Object.fromEntries(fields.filter((f) => (values[f.key] || "") !== (f.value || "") && values[f.key] !== "")
      .map((f) => [f.key, values[f.key]]));
    try {
      const r = await api(`/review/documents/${group.document_id}/resolve`, {
        method: "POST",
        json: { decision, note: note.trim() || null, fields: decision === "save" ? changed : null,
                supplier_id: supplierId || null, confirmed },
      });
      const left = r.still_open.length;
      toast(left ? `Saved. ${left} issue${left === 1 ? "" : "s"} still need attention.` : "Saved. The document is complete.", "good");
      if (left) { setReload((n) => n + 1); setNote(""); setConfirmed([]); setDecision(""); } else onClose(true);
    } catch (err) {
      setFormError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section>
      <div className="issue-bar">
        <button className="back" onClick={() => onClose(false)}>← Back</button>
        <b>{inv.invoice_number || doc.document_code}</b>
        <span className="muted">{group.supplier || inv.supplier_name_raw || "Unknown supplier"}</span>
        {inv.total != null && <span className="badge">AED {formatAED(inv.total)}</span>}
        {inv.invoice_date && <span className="muted small">{formatDate(inv.invoice_date)}</span>}
        <Outlet id={doc.outlet_id} />
      </div>

      <div className="split">
        <Viewer view={view} page={doc.pages?.[0] || 1} title={`Original document${doc.original_name ? `: ${doc.original_name}` : ""}`} />
        <div>
          <div className="card">
            <h3>Issues found ({open.length})</h3>
            {open.length === 0 && <p className="muted">No open issues.</p>}
            {open.map((it) => (
              <div key={it.review_id} className={`issue ${SEVERITY_TONE[it.severity] || ""}`}>
                <div className="row spread">
                  <b>{flagName(it.flag_code)}</b>
                  <span>{it.blocks_payment && <span className="badge bad">Blocks payment</span>}<span className={`badge ${SEVERITY_TONE[it.severity] || ""}`}>{it.severity === "high" ? "High" : it.severity === "medium" ? "Medium" : "Low"}</span></span>
                </div>
                <p className="small">{humanise(it.reason_text)}</p>
                <IssueFacts it={it} />
                {NEEDS_CONFIRMATION.includes(it.flag_code) && !owner && (
                  <label className="check small">
                    <input type="checkbox" checked={confirmed.includes(it.review_id)}
                      onChange={(e) => setConfirmed(e.target.checked ? [...confirmed, it.review_id] : confirmed.filter((x) => x !== it.review_id))} />
                    I have checked this with the supplier or the original records
                  </label>
                )}
                <ItemExtras item={it} role={user.role} onDone={() => setReload((n) => n + 1)} />
              </div>
            ))}
          </div>

          {!owner && open.length > 0 && (
            <form className="card" onSubmit={save}>
              <h3>Resolve</h3>
              <div className="seg">
                {choices.map((c) => (
                  <button type="button" key={c} className={decision === c ? "on" : ""} onClick={() => setDecision(c)}>{DECISIONS[c]}</button>
                ))}
              </div>
              {decision === "save" && (
                <>
                  {fields.length > 0 && <p className="muted small">Fields the agent read with confidence are filled in. Fields it was unsure about are empty. Change only what is wrong.</p>}
                  <div className="form-grid">
                    {shownFields.map((f) => (
                      <label key={f.key} className={f.flagged ? "flagged" : ""}>
                        {f.label}{f.flagged && <em> · check this</em>}
                        {f.key === "doc_type"
                          ? <select value={values[f.key] || ""} onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}>
                              <option value="invoice">Invoice</option><option value="credit_note">Credit note</option>
                              <option value="petty_cash">Petty-cash receipt</option><option value="petty_refund">Petty-cash refund</option>
                            </select>
                          : <input type={f.kind === "date" ? "date" : "text"} inputMode={f.kind === "money" ? "decimal" : undefined}
                              value={values[f.key] || ""} placeholder={f.low_confidence && f.agent_read ? `Agent read: ${f.agent_read}` : ""}
                              onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />}
                        {f.low_confidence && <small className="muted">Low confidence{f.confidence != null ? ` (${Math.round(f.confidence * 100)}%)` : ""}</small>}
                      </label>
                    ))}
                  </div>
                  {fields.length > shownFields.length || showAll
                    ? <button type="button" className="link-btn" onClick={() => setShowAll(!showAll)}>{showAll ? "Show only the fields to check" : `Show all fields (${fields.length})`}</button>
                    : null}
                  {shownFields.length === 0 && !showAll && <p className="muted small">No field needs a correction. Save to approve, or show all fields to edit.</p>}
                </>
              )}
              {decision === "choose_supplier" && (
                <label>Supplier
                  <select value={supplierId} onChange={(e) => setSupplierId(e.target.value)} required>
                    <option value="">Select…</option>
                    {candidates.map((c) => <option key={c.supplier_id} value={c.supplier_id}>{c.name_en} ({c.supplier_id})</option>)}
                  </select>
                </label>
              )}
              {decision === "request_supplier" && <p className="muted small">The admin will be notified. The document continues automatically once the supplier is registered with the same TRN.</p>}
              {decision === "reject" && <p className="muted small">The document will not be paid and is removed from Review. It stays on record for audit.</p>}
              {decision === "hold" && <p className="muted small">The document stays unpayable until it is released.</p>}
              <label>Note {needsNote ? "(required)" : "(optional)"}
                <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} required={needsNote} />
              </label>
              {formError && <p className="alert bad"><Icon name="alert" />{formError}</p>}
              <div className="row"><button disabled={busy || !decision}>{busy ? "Saving…" : DECISIONS[decision] || "Save"}</button></div>
            </form>
          )}
          {owner && open.length > 0 && <p className="muted small">Accountants resolve these issues. Bank details are confirmed on the Suppliers page.</p>}

          {done.length > 0 && (
            <details className="card">
              <summary><b>Resolved issues ({done.length})</b></summary>
              {done.map((it) => (
                <div key={it.review_id} className="small">
                  <b>{flagName(it.flag_code)}</b>: {ACTIONS[it.resolution?.action] || it.resolution?.action}
                  {it.resolution?.by_name ? ` by ${it.resolution.by_name}` : ""} · <span className="muted">{formatTime(it.resolution?.at)}</span>
                  {it.resolution?.note && <div className="muted">{it.resolution.note}</div>}
                </div>
              ))}
            </details>
          )}
        </div>
      </div>
    </section>
  );
}

// Actions that belong to one issue rather than the whole document (process again, payment terms, bank details).
function ItemExtras({ item, role, onDone }) {
  const special = item.allowed_actions.filter((a) => ["retry", "choose_terms_reading"].includes(a) ||
    (a === "confirm_bank_details" && role === "owner"));
  if (!special.length || (role === "owner" && !special.includes("confirm_bank_details"))) return null;
  return <ActionForm item={item} role={role} onDone={onDone} only={special} compact />;
}

// ------------------------------------------------------------------ an issue not tied to one document

function SingleItem({ id, onClose }) {
  const { user } = useAuth();
  const [item, setItem] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api(`/review/items/${id}`).then(setItem).catch((e) => setError(e.message)); }, [id]);
  if (error) return <section><button className="back" onClick={() => onClose(false)}>← Back</button><p className="alert bad">{error}</p></section>;
  if (!item) return <p className="muted">Loading…</p>;
  return (
    <section>
      <div className="issue-bar">
        <button className="back" onClick={() => onClose(false)}>← Back</button>
        <span className={`badge ${SEVERITY_TONE[item.severity] || ""}`}>{flagName(item.flag_code)}</span>
        {item.blocks_payment && <span className="badge bad">Blocks payment</span>}
        {item.supplier && <b>{item.supplier.name_en}</b>}
      </div>
      <div className="card narrow">
        <h3>{flagName(item.flag_code)}</h3>
        <p>{humanise(item.reason_text)}</p>
        {item.meaning && <p className="muted small">{item.meaning}</p>}
        <IssueFacts it={item} />
      </div>
      <div className="narrow">
        {item.status === "open"
          ? <ActionForm item={item} role={user.role} onDone={() => onClose(true)} />
          : <p className="notice">Resolved: {ACTIONS[item.resolution?.action] || item.resolution?.action}</p>}
      </div>
    </section>
  );
}

function ActionForm({ item, role, onDone, only, compact }) {
  const toast = useToast();
  const choices = (only || item.allowed_actions).filter((a) => (a === "confirm_bank_details") === (role === "owner"));
  const [action, setAction] = useState(choices[0] || "");
  const [note, setNote] = useState("");
  const [reading, setReading] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (choices.length === 0) {
    return <p className="muted small">{role === "owner" ? "Accountants resolve this item." : "Only the owner can resolve this item."}</p>;
  }
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body = { action, note: note.trim() || null };
    if (action === "choose_terms_reading") body.fields = { terms_reading: reading };
    try {
      await api(`/review/items/${item.review_id}/resolve`, { method: "POST", json: body });
      toast("Saved.", "good");
      onDone();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const readings = item.details?.readings || item.details?.options || [];
  const needNote = ["override_duplicate", "hold", "confirm_bank_details"].includes(action);
  return (
    <form className={compact ? "inline-form" : "card"} onSubmit={submit}>
      {!compact && <h3>Resolve</h3>}
      {choices.length > 1
        ? <label>Action<select value={action} onChange={(e) => setAction(e.target.value)}>
            {choices.map((a) => <option key={a} value={a}>{ACTIONS[a] || a}</option>)}</select></label>
        : null}
      {action === "choose_terms_reading" && (readings.length > 0
        ? <label>How the terms are read
            <select value={reading} onChange={(e) => setReading(e.target.value)} required>
              <option value="">Select…</option>
              {readings.map((r, i) => { const t = typeof r === "string" ? r : r.text || JSON.stringify(r); return <option key={i} value={t}>{t}</option>; })}
            </select>
          </label>
        : <label>How the terms are read<input value={reading} onChange={(e) => setReading(e.target.value)} required /></label>)}
      {(needNote || !compact) && (
        <label>Note {needNote ? "(required)" : "(optional)"}
          <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} required={needNote} />
        </label>
      )}
      {error && <p className="error">{error}</p>}
      <div className="row"><button className={compact ? "secondary" : ""} disabled={busy || !action}>{busy ? "Saving…" : (ACTIONS[action] || "Save")}</button></div>
    </form>
  );
}
