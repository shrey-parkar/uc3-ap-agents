import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { PageHead } from "../ui/charts.jsx";
import Icon from "../ui/icons.jsx";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

// Owner: cash limit and payment cycle. Accountants see them read-only.
export default function Settings() {
  const [s, setS] = useState(null);
  const [form, setForm] = useState({});
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const load = () => api("/master/payment-settings").then((r) => { setS(r); setForm(r); }).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  if (!s) return <div className="center muted">{error || "Loading…"}</div>;
  const edit = s.can_edit;
  const set = (k) => (e) => setForm({ ...form, [k]: e.target ? e.target.value : e });
  const save = async () => {
    setMsg(""); setError("");
    try {
      const keys = ["cash_limit_aed", "payment_pay_until_days", "payment_cycle", "payment_weekday", "payment_month_day"];
      const r = await api("/master/payment-settings", { method: "PUT", json: Object.fromEntries(keys.map((k) => [k, String(form[k])])) });
      setS({ ...s, ...r }); setForm({ ...s, ...r });
      setMsg(Object.keys(r.changed).length ? "Saved. The agents use it from their next run." : "Nothing changed.");
    } catch (e) { setError(e.message); }
  };
  const n = Number(form.payment_month_day);
  const nth = `${n}${n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th"}`;
  const when = form.payment_cycle === "monthly" ? `every month on the ${nth}` : `every ${DAYS[Number(form.payment_weekday)]}`;
  return (
    <section>
      <PageHead title="Payment Settings"
        sub={`A payment run starts by itself ${when} at 09:00 UAE time. The owner can also start one with Run now.`} />
      {error && <p className="alert bad"><Icon name="alert" />{error}</p>}
      {msg && <p className="notice">{msg}</p>}
      <div className="grid-2">
        <div className="panel">
          <div className="panel-head"><div><h3><Icon name="coin" />Cash limit</h3><p>The most one run may pay in total.</p></div></div>
          <div className="form-grid">
            <label className="full">Cash limit (AED)
              <input type="number" min="1" step="0.01" disabled={!edit} value={form.cash_limit_aed} onChange={set("cash_limit_aed")} />
            </label>
            <label className="full">Pay what falls due within (days after the run)
              <input type="number" min="0" max="62" disabled={!edit} value={form.payment_pay_until_days} onChange={set("payment_pay_until_days")} />
              <span className="hint">7 for a weekly cycle; about 31 for a monthly one.</span>
            </label>
          </div>
        </div>
        <div className="panel">
          <div className="panel-head"><div><h3><Icon name="clock" />Payment cycle</h3><p>When the Payment Agent starts on its own.</p></div></div>
          <div className="seg" role="radiogroup">
            {["weekly", "monthly"].map((c) => (
              <button key={c} type="button" disabled={!edit} className={form.payment_cycle === c ? "on" : ""} onClick={() => setForm({ ...form, payment_cycle: c })}>
                {c === "weekly" ? "Weekly" : "Monthly"}
              </button>
            ))}
          </div>
          <div className="form-grid" style={{ marginTop: 14 }}>
            {form.payment_cycle === "monthly" ? (
              <label className="full">Day of the month
                <select disabled={!edit} value={form.payment_month_day} onChange={set("payment_month_day")}>
                  {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
                <span className="hint">1 to 28, so every month has it.</span>
              </label>
            ) : (
              <label className="full">Day of the week
                <select disabled={!edit} value={form.payment_weekday} onChange={set("payment_weekday")}>
                  {DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
                </select>
              </label>
            )}
          </div>
        </div>
      </div>
      {edit && <div className="row"><button onClick={save}><Icon name="check" size={16} />Save settings</button></div>}
    </section>
  );
}
