"""accounting.invoices, invoice_lines and statement_lines: booking, fixes, holds.

Money is Decimal, always positive in the table (doc_type says which way it counts).
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from . import base

INV = "accounting.invoices.status"

SQL_BY_DOCUMENT = "SELECT i.invoice_id, i.status FROM accounting.invoices i WHERE i.document_id = ?"
SQL_INVOICE = (
    "SELECT i.invoice_id, i.document_id, i.outlet_id, i.supplier_id, i.supplier_name_raw, i.trn_raw, i.doc_type,"
    " i.invoice_number, i.invoice_number_norm, i.invoice_date, i.credit_for_invoice_id, i.currency, i.subtotal,"
    " i.vat_amount, i.total, i.amount_settled, i.due_date, i.due_working, i.status, i.hold_reason,"
    " i.in_batch_version_id, i.source, i.booked_at FROM accounting.invoices i WHERE i.invoice_id = ?")
SQL_LINES = (
    "SELECT l.line_no, l.description, l.quantity, l.unit, l.unit_price, l.net_amount, l.vat_rate, l.vat_amount,"
    " l.line_total FROM accounting.invoice_lines l WHERE l.invoice_id = ? ORDER BY l.line_no")
SQL_INSERT = (
    "INSERT INTO accounting.invoices (document_id, outlet_id, supplier_id, supplier_name_raw, trn_raw, doc_type,"
    " invoice_number, invoice_number_norm, invoice_date, credit_for_invoice_id, currency, subtotal, vat_amount,"
    " total, due_date, due_working, status, source) OUTPUT INSERTED.invoice_id"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)")
SQL_INSERT_LINE = (
    "INSERT INTO accounting.invoice_lines (invoice_id, line_no, description, quantity, unit, unit_price,"
    " net_amount, vat_rate, vat_amount, line_total) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
SQL_DOC_STATUS = "SELECT d.status FROM intake.documents d WHERE d.document_id = ?"
SQL_LIVE_SAME_NUMBER = (
    "SELECT i.invoice_id, i.document_id FROM accounting.invoices i WHERE i.supplier_id = ? AND i.doc_type = ?"
    " AND i.invoice_number_norm = ? AND i.invoice_id <> ?"
    " AND i.status IN ('open', 'on_hold', 'in_batch', 'partially_paid', 'paid')")
SQL_TOUCH = ", updated_at = SYSUTCDATETIME()"
SQL_HOLD_EXTRA = ", hold_reason = ?, updated_at = SYSUTCDATETIME()"
SQL_RELEASE_EXTRA = ", hold_reason = NULL, updated_at = SYSUTCDATETIME()"
SQL_FIX = {
    "supplier_id": "UPDATE accounting.invoices SET supplier_id = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
    "invoice_number": ("UPDATE accounting.invoices SET invoice_number = ?, invoice_number_norm = ?,"
                       " updated_at = SYSUTCDATETIME() WHERE invoice_id = ?"),
    "invoice_date": "UPDATE accounting.invoices SET invoice_date = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
    "doc_type": "UPDATE accounting.invoices SET doc_type = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
    "subtotal": "UPDATE accounting.invoices SET subtotal = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
    "vat_amount": "UPDATE accounting.invoices SET vat_amount = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
    "total": "UPDATE accounting.invoices SET total = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
    "currency": "UPDATE accounting.invoices SET currency = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
    "due_date": "UPDATE accounting.invoices SET due_date = ?, updated_at = SYSUTCDATETIME() WHERE invoice_id = ?",
}
SQL_SET_DUE = ("UPDATE accounting.invoices SET due_date = ?, due_working = ?, updated_at = SYSUTCDATETIME()"
               " WHERE invoice_id = ?")
SQL_STMT_EXISTS = "SELECT COUNT(*) FROM accounting.statement_lines s WHERE s.supplier_id = ? AND s.statement_ref = ?"
SQL_STMT_INSERT = (
    "INSERT INTO accounting.statement_lines (supplier_id, statement_ref, statement_date, document_id, line_no,"
    " line_type, ref_number, doc_date, outlet_id, amount) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")

FIXABLE = tuple(SQL_FIX)
DOC_TYPES = ("invoice", "credit_note", "petty_cash", "petty_refund")


def normalise_number(number: str | None) -> str:
    """Upper case, letters and digits only (FF-2026/0457 → FF20260457)."""
    return re.sub(r"[^0-9A-Z]", "", (number or "").upper())[:60]


def _money(v) -> Decimal:
    return abs(Decimal(str(v))).quantize(Decimal("0.01"))


def _row(cur, sql: str, *params) -> dict | None:
    row = cur.execute(sql, *params).fetchone()
    return None if row is None else dict(zip([c[0] for c in cur.description], row))


def get_invoice(conn, invoice_id: int) -> dict | None:
    cur = conn.cursor()
    inv = _row(cur, SQL_INVOICE, invoice_id)
    if inv is not None:
        rows = cur.execute(SQL_LINES, invoice_id).fetchall()
        cols = [c[0] for c in cur.description]
        inv["lines"] = [dict(zip(cols, r)) for r in rows]
    return inv


def invoice_for_document(conn, document_id: int) -> dict | None:
    return _row(conn.cursor(), SQL_BY_DOCUMENT, document_id)


def book(conn, document_id: int, outlet_id: str, supplier_id: str | None, header: dict, lines: list[dict]) -> int:
    """Insert a 'draft' invoice (+ lines) for a document. Safe to repeat: a document that is already booked
    returns its invoice_id. header: supplier_name_raw, trn_raw, doc_type, invoice_number, invoice_date,
    credit_for_invoice_id, currency, subtotal, vat_amount, total, due_date, due_working."""
    cur = conn.cursor()
    existing = _row(cur, SQL_BY_DOCUMENT, document_id)
    if existing:
        return int(existing["invoice_id"])
    doc_type = header.get("doc_type", "invoice")
    if doc_type not in DOC_TYPES:
        raise base.Refused(f"unknown document type {doc_type}")
    number = (header.get("invoice_number") or "").strip()[:60] or f"NO-NUMBER-{document_id}"
    invoice_id = int(cur.execute(
        SQL_INSERT, document_id, outlet_id, supplier_id, (header.get("supplier_name_raw") or "unknown")[:200],
        (header.get("trn_raw") or None) and str(header["trn_raw"])[:20], doc_type, number, normalise_number(number),
        header["invoice_date"], header.get("credit_for_invoice_id"), (header.get("currency") or "AED")[:3],
        _money(header.get("subtotal", 0)), _money(header.get("vat_amount", 0)), _money(header.get("total", 0)),
        header.get("due_date"), (header.get("due_working") or None) and str(header["due_working"])[:1000],
        header.get("source", "invoice_agent")).fetchone()[0])
    for i, ln in enumerate(lines, start=1):
        cur.execute(SQL_INSERT_LINE, invoice_id, int(ln.get("line_no") or i), str(ln.get("description") or "")[:300],
                    abs(Decimal(str(ln.get("quantity") or "0"))), (ln.get("unit") or None),
                    abs(Decimal(str(ln.get("unit_price") or "0"))), _money(ln.get("net_amount") or ln.get("amount") or 0),
                    Decimal(str(ln.get("vat_rate") or "0")), _money(ln.get("vat_amount") or 0),
                    _money(ln.get("line_total") or ln.get("net_amount") or ln.get("amount") or 0))
    return invoice_id


def same_number_live(conn, invoice_id: int, supplier_id: str, doc_type: str, number_norm: str) -> dict | None:
    """A live invoice of the same supplier with the same number and type (a duplicate), if any."""
    return _row(conn.cursor(), SQL_LIVE_SAME_NUMBER, supplier_id, doc_type, number_norm, invoice_id)


def open_invoice(conn, invoice_id: int) -> None:
    """draft → open, only when its document is 'extracted' or 'reviewer_fixed'. Refused when another live
    invoice already has the same supplier + number + type (the caller raises DUPLICATE_BLOCKED)."""
    cur = conn.cursor()
    inv = _row(cur, SQL_INVOICE, invoice_id)
    if inv is None:
        raise base.Refused(f"invoice {invoice_id} not found")
    if inv["status"] != "draft":
        return
    if inv["document_id"] is not None:
        doc = _row(cur, SQL_DOC_STATUS, inv["document_id"])
        if doc is None or doc["status"] not in ("extracted", "reviewer_fixed"):
            raise base.Refused("the document must be extracted or fixed by a reviewer first")
    if inv["supplier_id"] and same_number_live(conn, invoice_id, inv["supplier_id"], inv["doc_type"], inv["invoice_number_norm"]):
        raise base.Refused("duplicate_number")
    base.move_status(conn, "accounting.invoices", "invoice_id", invoice_id, INV, "open", SQL_TOUCH)


def mark_duplicate(conn, invoice_id: int) -> None:
    """draft → duplicate (never payable)."""
    base.move_status(conn, "accounting.invoices", "invoice_id", invoice_id, INV, "duplicate", SQL_TOUCH)


def void(conn, invoice_id: int) -> None:
    """draft → void (the document was rejected)."""
    base.move_status(conn, "accounting.invoices", "invoice_id", invoice_id, INV, "void", SQL_TOUCH)


def set_due(conn, invoice_id: int, due_date: date | None, working: str) -> None:
    conn.cursor().execute(SQL_SET_DUE, due_date, working[:1000], invoice_id)


def fix_fields(conn, invoice_id: int, user_id: int, changes: dict) -> dict:
    """A reviewer's correction: update fields, keep old and new values in audit (invoice.fixed).
    Only draft, open or on_hold invoices can be fixed. Returns the changes applied."""
    cur = conn.cursor()
    inv = _row(cur, SQL_INVOICE, invoice_id)
    if inv is None:
        raise base.Refused(f"invoice {invoice_id} not found")
    if inv["status"] not in ("draft", "open", "on_hold"):
        raise base.Refused(f"an invoice in status {inv['status']} cannot be changed")
    unknown = set(changes) - set(FIXABLE)
    if unknown:
        raise base.Refused(f"these fields cannot be changed: {', '.join(sorted(unknown))}")
    old, new = {}, {}
    for field, value in changes.items():
        value = clean_fix_value(field, value)
        if field in inv and _same(inv.get(field), value):
            continue                      # unchanged (the form sends every pre-filled field)
        if field == "supplier_id" and not cur.execute(
                "SELECT 1 FROM accounting.suppliers s WHERE s.supplier_id = ?", value).fetchone():
            raise base.Refused(f"supplier {value} does not exist")
        if field in ("subtotal", "vat_amount", "total"):
            value = _money(value)
        if field == "doc_type" and value not in DOC_TYPES:
            raise base.Refused(f"unknown document type {value}")
        if field == "invoice_number":
            value = str(value).strip()[:60]
            if not value:
                raise base.Refused("the invoice number cannot be empty")
            cur.execute(SQL_FIX[field], value, normalise_number(value), invoice_id)
        else:
            cur.execute(SQL_FIX[field], value, invoice_id)
        old[field], new[field] = inv.get(field), value
    base.audit(conn, "user", str(user_id), "invoice.fixed", entity="invoice", entity_id=str(invoice_id), old=old, new=new)
    return new


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y")


def clean_fix_value(field: str, value):
    """A reviewer's typed value → what the column takes, or a clear refusal (never a database error)."""
    from datetime import date, datetime

    if isinstance(value, str):
        value = value.strip()
    if field in ("invoice_date", "due_date"):
        if value in (None, ""):
            if field == "due_date":
                return None
            raise base.Refused("the invoice date cannot be empty")
        if isinstance(value, date):
            return value
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(str(value), fmt).date()
            except ValueError:
                continue
        raise base.Refused(f"'{value}' is not a date; use DD/MM/YYYY")
    if field in ("subtotal", "vat_amount", "total"):
        text = str(value).replace(",", "").replace("AED", "").strip()
        try:
            return Decimal(text).quantize(Decimal("0.01"))
        except Exception:
            raise base.Refused(f"'{value}' is not an amount") from None
    if field == "currency":
        v = str(value or "").upper()
        if not re.fullmatch(r"[A-Z]{3}", v):
            raise base.Refused("currency must be a 3-letter code, e.g. AED")
        return v
    return value


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:
        return str(a)[:10] == str(b)[:10] if hasattr(a, "isoformat") or hasattr(b, "isoformat") else str(a) == str(b)


def hold(conn, invoice_id: int, user_id: int, reason: str) -> None:
    """open → on_hold with a reason; also a review item with blocks_payment = 1."""
    from . import reviews

    reason = (reason or "").strip()
    if len(reason) < 5:
        raise base.Refused("give a reason for the hold")
    base.move_status(conn, "accounting.invoices", "invoice_id", invoice_id, INV, "on_hold", SQL_HOLD_EXTRA, (reason[:400],))
    base.audit(conn, "user", str(user_id), "invoice.hold", entity="invoice", entity_id=str(invoice_id), new={"reason": reason})
    reviews.raise_item(conn, "MANUAL_HOLD", "medium", f"Held by a reviewer: {reason}", f"user:{user_id}",
                       invoice_id=invoice_id, blocks_payment=True)


def release(conn, invoice_id: int, user_id: int) -> None:
    """on_hold → open."""
    from . import reviews

    base.move_status(conn, "accounting.invoices", "invoice_id", invoice_id, INV, "open", SQL_RELEASE_EXTRA)
    base.audit(conn, "user", str(user_id), "invoice.released", entity="invoice", entity_id=str(invoice_id))
    reviews.close_for_invoice(conn, invoice_id, user_id, "MANUAL_HOLD", "released")


def save_statement(conn, document_id: int, supplier_id: str, statement_ref: str, statement_date,
                   outlet_id: str | None, lines: list[dict]) -> int:
    """Store a supplier statement's lines once (a re-read of the same statement adds nothing).
    lines: [{line_type, ref_number, doc_date, amount}] with line_type opening_balance | invoice | credit_note |
    payment | closing_balance. Returns the number of lines written."""
    cur = conn.cursor()
    ref = (statement_ref or f"DOC-{document_id}")[:60]
    if cur.execute(SQL_STMT_EXISTS, supplier_id, ref).fetchone()[0]:
        return 0
    for n, ln in enumerate(lines, start=1):
        amount = Decimal(str(ln["amount"])).quantize(Decimal("0.01"))
        if ln["line_type"] not in ("opening_balance", "closing_balance"):
            amount = abs(amount)
        cur.execute(SQL_STMT_INSERT, supplier_id, ref, statement_date, document_id, n, ln["line_type"],
                    (ln.get("ref_number") or None), ln.get("doc_date"), outlet_id, amount)
    return len(lines)
