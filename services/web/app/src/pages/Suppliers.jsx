import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useToast } from "../ui/toast.jsx";
import { PageHead, Stat } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

const EMPTY = { name_en: "", name_ar: "", category: "produce", trn: "", terms_text: "", invoice_prefix: "", bank_name: "",
  account_name: "", iban: "", bic: "" };

// The supplier list. The admin and the owner add, edit and deactivate suppliers; accountants see it read-only.
// A bank-detail change holds that supplier's payments until the owner confirms it (or 14 days pass) and is
// notified to the owner by bell and email.
export default function Suppliers() {
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const [editing, setEditing] = useState(null);   // null | "new" | supplier
  const [confirming, setConfirming] = useState(null);
  const toast = useToast();
  const setMsg = (t) => { if (t) toast(t, "good"); };
  const [error, setError] = useState("");
  const load = () => api("/master/suppliers").then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  if (!data) return <div className="center muted">{error || "Loading…"}</div>;
  const list = data.suppliers.filter((s) => (showInactive || s.is_active)
    && `${s.supplier_id} ${s.name_en} ${s.name_ar} ${s.trn}`.toLowerCase().includes(q.toLowerCase()));
  const toggle = async (s) => {
    setError("");
    try {
      await api(`/master/suppliers/${s.supplier_id}/active`, { method: "POST", json: { active: !s.is_active } });
      setMsg(`${s.name_en} is now ${s.is_active ? "inactive. New invoices will not be matched to it" : "active"}.`);
      load();
    } catch (e) { setError(e.message); }
  };
  return (
    <section>
      <PageHead title="Suppliers"
        sub="The supplier list used by both agents. Changes take effect immediately.">
        <input placeholder="Search by name, TRN or code" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
        {data.can_edit && <button onClick={() => { setMsg(""); setEditing("new"); }}><Icon name="plus" size={16} />Add supplier</button>}
      </PageHead>
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      <div className="stats">
        <Stat label="Active suppliers" value={data.suppliers.filter((s) => s.is_active).length} icon="store" tone="violet" sub={`${data.suppliers.length} in total`} />
        <Stat label="With open invoices" value={data.suppliers.filter((s) => s.open_invoices > 0).length} icon="doc" tone="green" sub="to be paid" />
        <Stat label="Bank details to confirm" value={data.suppliers.filter((s) => s.is_active && !s.bank_confirmed).length} icon="bank" tone="amber" sub="payments on hold until confirmed" />
        <Stat label="Inactive" value={data.suppliers.filter((s) => !s.is_active).length} icon="x" tone="red" sub="kept for records" />
      </div>
      <div className="panel">
        <div className="row spread" style={{ marginTop: 0 }}>
          <label className="row small" style={{ display: "flex" }}><input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Show inactive</label>
          <span className="muted small">{list.length} shown</span>
        </div>
        <table>
          <thead><tr><th>Supplier</th><th className="hide-sm">TRN</th><th>Payment terms</th><th className="hide-sm">Bank</th><th className="num">Open invoices</th><th>Status</th>{(data.can_edit || data.can_confirm_bank) && <th />}</tr></thead>
          <tbody>
            {list.map((s) => (
              <tr key={s.supplier_id} className={s.is_active ? "" : "inactive"}>
                <td><b>{s.name_en}</b><div className="muted small">{s.supplier_id} · <span dir="rtl">{s.name_ar}</span></div></td>
                <td className="hide-sm" style={{ whiteSpace: "nowrap" }}><code style={{ wordBreak: "normal" }}>{s.trn}</code></td>
                <td className="small">{s.terms_text}</td>
                <td className="small hide-sm">{s.bank_name}<div className="muted">{s.iban}</div></td>
                <td className="num">{s.open_invoices}</td>
                <td>{!s.is_active ? <span className="badge">Inactive</span> : s.bank_confirmed ? <span className="badge good">Active</span>
                  : <span className="badge warn" title="Payments are on hold until the owner confirms the new account">Bank details to confirm</span>}</td>
                {(data.can_edit || data.can_confirm_bank) && <td style={{ whiteSpace: "nowrap" }}>
                  {data.can_confirm_bank && s.is_active && !s.bank_confirmed &&
                    <button className="ghost" onClick={() => setConfirming(s)}><Icon name="check" size={15} />Confirm bank details</button>}
                  {data.can_edit && <>
                    <button className="ghost" onClick={() => setEditing(s)}><Icon name="edit" size={15} />Edit</button>
                    <button className="ghost" onClick={() => toggle(s)}>{s.is_active ? "Deactivate" : "Activate"}</button>
                  </>}
                </td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && <SupplierForm supplier={editing === "new" ? null : editing} categories={data.categories}
        onClose={(text) => { setEditing(null); if (text) { setMsg(text); load(); } }} />}
      {confirming && <ConfirmBank supplier={confirming} onClose={(text) => { setConfirming(null); if (text) { setMsg(text); load(); } }} />}
    </section>
  );
}

function SupplierForm({ supplier, categories, onClose }) {
  const [f, setF] = useState(supplier ? { ...EMPTY, ...supplier, invoice_prefix: supplier.invoice_prefix || "" } : EMPTY);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setError("");
    const body = Object.fromEntries(Object.keys(EMPTY).map((k) => [k, f[k]]));
    try {
      if (supplier) {
        const r = await api(`/master/suppliers/${supplier.supplier_id}`, { method: "PUT", json: body });
        onClose(r.changed.length ? `${f.name_en} updated (${r.changed.join(", ")}).` + (r.bank_changed
          ? " The bank details changed, so payments to this supplier are on hold until the owner confirms them (at most 14 days)." : "") : "No changes were made.");
      } else {
        const r = await api("/master/suppliers", { method: "POST", json: body });
        onClose(`${f.name_en} has been added as ${r.supplier_id}.${r.continued ? ` ${r.continued} held document(s) will now continue.` : ""}`);
      }
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <div className="modal-back" role="dialog" aria-modal="true">
      <form className="modal" onSubmit={save}>
        <h3>{supplier ? `Edit ${supplier.name_en}` : "Add a supplier"}</h3>
        <div className="form-grid">
          <label>Name (English)<input required value={f.name_en} onChange={set("name_en")} /></label>
          <label>Name (Arabic)<input required dir="rtl" value={f.name_ar} onChange={set("name_ar")} /></label>
          <label>TRN (15 digits)<input required inputMode="numeric" value={f.trn} onChange={set("trn")} /></label>
          <label>Category<select value={f.category} onChange={set("category")}>{categories.map((c) => <option key={c}>{c}</option>)}</select></label>
          <label className="full">Payment terms, as stated by the supplier
            <input required placeholder="e.g. 30 days from end of month" value={f.terms_text} onChange={set("terms_text")} />
            <span className="hint">Used by the Payment Agent. Terms printed on an invoice take priority for that invoice.</span>
          </label>
          <label>Bank<input required value={f.bank_name} onChange={set("bank_name")} /></label>
          <label>Account name<input required value={f.account_name} onChange={set("account_name")} /></label>
          <label>IBAN<input required={!supplier} placeholder={supplier ? "Leave blank to keep the current IBAN" : "AE07 0331 2345 6789 0123 456"} value={f.iban?.startsWith("…") ? "" : f.iban} onChange={set("iban")} /></label>
          <label>BIC / SWIFT<input required value={f.bic} onChange={set("bic")} /></label>
          <label>Invoice prefix (optional)<input value={f.invoice_prefix} onChange={set("invoice_prefix")} /></label>
        </div>
        {supplier && <p className="hint"><Icon name="lock" size={13} /> Changing bank details puts this supplier's payments on hold. The owner is notified and must confirm the new account (at most 14 days).</p>}
        {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
        <div className="row" style={{ marginTop: 16 }}>
          <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
          <button type="button" className="secondary" onClick={() => onClose(null)}>Cancel</button>
        </div>
      </form>
    </div>
  );
}

function ConfirmBank({ supplier, onClose }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await api(`/master/suppliers/${supplier.supplier_id}/confirm-bank`, { method: "POST", json: { note: note.trim() } });
      onClose(`Bank details for ${supplier.name_en} confirmed. Its payments are released.`);
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };
  return (
    <div className="modal-back" role="dialog" aria-modal="true">
      <form className="modal narrow" onSubmit={save}>
        <h3>Confirm bank details: {supplier.name_en}</h3>
        <p className="small">{supplier.bank_name}<br /><span className="muted">{supplier.iban}</span></p>
        <p className="hint">Confirm only after verifying the new account with the supplier by phone, using a number from your own records.</p>
        <label>How was this verified? (at least 10 characters)<textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} required /></label>
        {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
        <div className="row"><button type="submit" disabled={busy || note.trim().length < 10}>Confirm</button>
          <button type="button" className="secondary" onClick={() => onClose(null)}>Cancel</button></div>
      </form>
    </div>
  );
}
