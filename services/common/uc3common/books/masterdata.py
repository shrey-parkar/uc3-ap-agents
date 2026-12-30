"""The owner's master data: suppliers (the creditor list) and the payment settings.

Changes take effect immediately: both agents read accounting.suppliers and core.settings at the start of every
file and every run. Suppliers are never deleted (old invoices and the audit trail point at them); they are
deactivated. Changing a supplier's bank account restarts the bank-change hold (payments wait until the owner
confirms the new account through another channel, from the Review screen). Every change is audited.
"""
from __future__ import annotations

import re
from datetime import date

from ..bankfile import iban_is_valid
from .base import Refused, audit

CATEGORIES = ("bakery", "beverages", "bread", "cleaning", "coffee", "dairy", "disposables", "dry_goods", "frozen",
              "fruit", "gas", "general", "ice", "laundry", "maintenance", "meat", "oils", "packaging", "pest_control",
              "poultry", "produce", "seafood", "spices", "uniforms", "waste")
EDITABLE = ("name_en", "name_ar", "category", "trn", "terms_text", "invoice_prefix", "bank_name", "account_name",
            "iban", "bic")
BANK_FIELDS = ("bank_name", "account_name", "iban", "bic")

SQL_LIST = (
    "SELECT s.supplier_id, s.name_en, s.name_ar, s.category, s.trn, s.terms_text, s.terms_reading, s.invoice_prefix,"
    " s.currency, s.bank_name, s.account_name, s.iban, s.bic, s.bank_effective_from, s.bank_verified_on, s.is_active,"
    " s.created_at, (SELECT COUNT(*) FROM accounting.invoices i WHERE i.supplier_id = s.supplier_id"
    " AND i.status IN ('open', 'partially_paid', 'in_batch', 'on_hold')) AS open_invoices"
    " FROM accounting.suppliers s ORDER BY s.supplier_id")
SQL_ONE = (
    "SELECT s.supplier_id, s.name_en, s.name_ar, s.category, s.trn, s.terms_text, s.invoice_prefix, s.bank_name,"
    " s.account_name, s.iban, s.bic, s.is_active FROM accounting.suppliers s WITH (UPDLOCK) WHERE s.supplier_id = ?")
SQL_NEXT_ID = ("SELECT ISNULL(MAX(CAST(SUBSTRING(s.supplier_id, 4, 7) AS INT)), 0) + 1 FROM accounting.suppliers s"
               " WHERE s.supplier_id LIKE 'CR-%'")
SQL_TRN_USED = "SELECT COUNT(*) FROM accounting.suppliers s WHERE s.trn = ? AND s.supplier_id <> ?"
SQL_INSERT = (
    "INSERT INTO accounting.suppliers (supplier_id, name_en, name_ar, category, trn, terms_text, invoice_prefix,"
    " currency, bank_name, account_name, iban, bic, bank_effective_from, bank_verified_on, bank_changed_by)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, 'AED', ?, ?, ?, ?, ?, NULL, ?)")
SQL_ACTIVE = "UPDATE accounting.suppliers SET is_active = ? WHERE supplier_id = ?"
SQL_SETTING_UPSERT = (
    "MERGE core.settings AS t USING (SELECT ? AS setting_key) AS s ON t.setting_key = s.setting_key"
    " WHEN MATCHED THEN UPDATE SET value = ?, updated_by = ?, updated_at = SYSUTCDATETIME()"
    " WHEN NOT MATCHED THEN INSERT (setting_key, value, value_type, description, updated_by)"
    " VALUES (?, ?, ?, ?, ?);")
SQL_SETTINGS = "SELECT s.setting_key, s.value FROM core.settings s"

PAYMENT_SETTINGS = {   # key → (value_type, description, check)
    "cash_limit_aed": ("decimal", "Most the owner pays in one payment run (AED)",
                       lambda v: 0 < float(v) <= 100_000_000),
    "payment_pay_until_days": ("int", "A run pays what falls due up to this many days after the run date",
                               lambda v: 0 <= int(v) <= 62),
    "payment_cycle": ("string", "How often a payment run starts by itself: weekly or monthly",
                      lambda v: v in ("weekly", "monthly")),
    "payment_weekday": ("int", "Weekly cycle: day of the week (0 = Monday … 6 = Sunday)", lambda v: 0 <= int(v) <= 6),
    "payment_month_day": ("int", "Monthly cycle: day of the month (1-28)", lambda v: 1 <= int(v) <= 28),
}


def _rows(conn, sql: str, *params) -> list[dict]:
    cur = conn.cursor()
    rows = cur.execute(sql, *params).fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]


def list_suppliers(conn) -> list[dict]:
    return _rows(conn, SQL_LIST)


def _clean(data: dict) -> dict:
    out = {}
    for k in EDITABLE:
        if k in data and data[k] is not None:
            v = str(data[k]).strip()
            if k in ("iban", "bic"):
                v = v.replace(" ", "").upper()
            if k == "trn":
                v = re.sub(r"\D", "", v)
            out[k] = v or None
    return out


def _validate(d: dict, conn, supplier_id: str) -> None:
    problems = []
    if "name_en" in d and not d["name_en"]:
        problems.append("the English name is required")
    if "name_ar" in d and not d["name_ar"]:
        problems.append("the Arabic name is required")
    if "category" in d and d["category"] not in CATEGORIES:
        problems.append(f"category must be one of {', '.join(CATEGORIES)}")
    if "trn" in d:
        if not d["trn"] or len(d["trn"]) != 15:
            problems.append("the TRN must have 15 digits")
        elif conn.cursor().execute(SQL_TRN_USED, d["trn"], supplier_id).fetchone()[0]:
            problems.append("another supplier already has this TRN")
    if "terms_text" in d and not d["terms_text"]:
        problems.append("payment terms are required (as the supplier writes them, e.g. '30 days from invoice')")
    if "iban" in d and (not d["iban"] or not d["iban"].startswith("AE") or not iban_is_valid(d["iban"])):
        problems.append("the IBAN is not a valid UAE IBAN (AE + 21 characters, check digits)")
    if "bic" in d and (not d["bic"] or not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?", d["bic"])):
        problems.append("the BIC/SWIFT code must have 8 or 11 characters")
    for k in ("bank_name", "account_name"):
        if k in d and not d[k]:
            problems.append(f"{k.replace('_', ' ')} is required")
    if problems:
        raise Refused("; ".join(problems))


def add_supplier(conn, user_id: int, data: dict, today: date | None = None) -> str:
    d = _clean(data)
    missing = [k for k in EDITABLE if k != "invoice_prefix" and not d.get(k)]
    if missing:
        raise Refused("missing: " + ", ".join(missing))
    _validate(d, conn, "")
    n = conn.cursor().execute(SQL_NEXT_ID).fetchone()[0]
    sid = f"CR-{int(n):03d}"
    conn.cursor().execute(SQL_INSERT, sid, d["name_en"], d["name_ar"], d["category"], d["trn"], d["terms_text"],
                          d.get("invoice_prefix"), d["bank_name"], d["account_name"], d["iban"], d["bic"],
                          today or date.today(), user_id)
    audit(conn, "user", str(user_id), "supplier.added", entity="supplier", entity_id=sid,
          new={k: v for k, v in d.items() if k not in ("iban",)} | {"iban_last4": d["iban"][-4:]})
    from . import reviews   # documents waiting for this supplier (same TRN) continue by themselves
    reviews.supplier_added(conn, sid, d["trn"], user_id)
    return sid


def update_supplier(conn, user_id: int, supplier_id: str, data: dict, today: date | None = None) -> dict:
    """Change some fields. Returns {"changed": [...], "bank_changed": bool}."""
    cur = conn.cursor()
    rows = _rows(conn, SQL_ONE, supplier_id)
    if not rows:
        raise Refused("supplier not found")
    old = rows[0]
    d = {k: v for k, v in _clean(data).items() if str(old.get(k) or "") != str(v or "")}
    if not d:
        return {"changed": [], "bank_changed": False}
    _validate(d, conn, supplier_id)
    sets, params = [], []
    for k, v in d.items():
        sets.append(f"{k} = ?")
        params.append(v)
    bank_changed = any(k in d for k in BANK_FIELDS)
    if bank_changed:
        sets += ["bank_effective_from = ?", "bank_verified_on = NULL", "bank_changed_by = ?"]
        params += [today or date.today(), user_id]
    if "terms_text" in d:   # a new wording: the earlier accountant decision no longer applies
        sets += ["terms_reading = NULL", "terms_decided_by = NULL", "terms_decided_at = NULL"]
    cur.execute(f"UPDATE accounting.suppliers SET {', '.join(sets)} WHERE supplier_id = ?", *params, supplier_id)
    mask = lambda r: {k: (("…" + str(v)[-4:]) if k == "iban" and v else v) for k, v in r.items()}
    audit(conn, "user", str(user_id), "supplier.bank_changed" if bank_changed else "supplier.changed",
          entity="supplier", entity_id=supplier_id, old=mask({k: old.get(k) for k in d}), new=mask(d))
    return {"changed": sorted(d), "bank_changed": bank_changed}


def set_active(conn, user_id: int, supplier_id: str, active: bool) -> None:
    if not _rows(conn, SQL_ONE, supplier_id):
        raise Refused("supplier not found")
    conn.cursor().execute(SQL_ACTIVE, 1 if active else 0, supplier_id)
    audit(conn, "user", str(user_id), "supplier.activated" if active else "supplier.deactivated",
          entity="supplier", entity_id=supplier_id)


def payment_settings(conn) -> dict:
    st = {r["setting_key"]: r["value"] for r in _rows(conn, SQL_SETTINGS)}
    return {"cash_limit_aed": st.get("cash_limit_aed", "150000"),
            "payment_pay_until_days": st.get("payment_pay_until_days", "7"),
            "payment_cycle": st.get("payment_cycle", "weekly"), "payment_weekday": st.get("payment_weekday", "0"),
            "payment_month_day": st.get("payment_month_day", "25")}


def save_payment_settings(conn, user_id: int, values: dict) -> dict:
    old = payment_settings(conn)
    changed = {}
    for k, v in values.items():
        if k not in PAYMENT_SETTINGS or v is None:
            continue
        vtype, desc, ok = PAYMENT_SETTINGS[k]
        v = str(v).strip()
        try:
            good = ok(v)
        except (TypeError, ValueError):
            good = False
        if not good:
            raise Refused(f"{k}: not an allowed value ({desc})")
        if str(old.get(k)) != v:
            conn.cursor().execute(SQL_SETTING_UPSERT, k, v, user_id, k, v, vtype, desc, user_id)
            changed[k] = v
    if changed:
        audit(conn, "user", str(user_id), "settings.changed", entity="settings", entity_id="payment",
              old={k: old.get(k) for k in changed}, new=changed)
    return changed


SQL_CONFIRM_BANK = "UPDATE accounting.suppliers SET bank_verified_on = ? WHERE supplier_id = ?"
SQL_OPEN_BANK_ITEMS = ("SELECT r.review_id FROM workflow.review_items r WHERE r.status = 'open' AND r.supplier_id = ?"
                       " AND r.flag_code IN ('BANK_RECENTLY_CHANGED', 'BANK_DETAILS_MISMATCH')")
SQL_CLOSE_ITEM = ("UPDATE workflow.review_items SET status = 'resolved', resolved_by = ?, resolved_at = SYSUTCDATETIME(),"
                  " resolution_action = 'confirm_bank_details', resolution_note = ? WHERE review_id = ? AND status = 'open'")


def confirm_bank(conn, user_id: int, supplier_id: str, note: str, today: date | None = None) -> int:
    """The owner confirmed the supplier's bank details through a separate channel (e.g. a call to a known contact).
    Payments are released; open bank items for the supplier are closed. Returns the items closed."""
    if not _rows(conn, SQL_ONE, supplier_id):
        raise Refused("supplier not found")
    if len((note or "").strip()) < 10:
        raise Refused("say how the bank details were confirmed (at least 10 characters)")
    cur = conn.cursor()
    cur.execute(SQL_CONFIRM_BANK, today or date.today(), supplier_id)
    items = [r[0] for r in cur.execute(SQL_OPEN_BANK_ITEMS, supplier_id).fetchall()]
    for rid in items:
        cur.execute(SQL_CLOSE_ITEM, user_id, note.strip()[:1000], rid)
    audit(conn, "user", str(user_id), "supplier.bank_confirmed", entity="supplier", entity_id=supplier_id,
          new={"note": note.strip()[:300], "items_closed": len(items)})
    return len(items)
