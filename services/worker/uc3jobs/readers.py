"""Read-only SQL for the agents (no writes here; writes go through uc3common.books)."""
from __future__ import annotations

from decimal import Decimal

SQL_SETTINGS = "SELECT s.setting_key, s.value, s.value_type FROM core.settings s"
SQL_SPENT_TODAY = (
    "SELECT ISNULL(SUM(r.cost_inr), 0) FROM agent.agent_runs r"
    " WHERE r.started_at >= CAST(CAST(SYSUTCDATETIME() AS DATE) AS DATETIME2)")
SQL_RESUME_FILE = (
    "SELECT TOP 1 r.checkpoint_step, r.checkpoint_json FROM agent.agent_runs r WHERE r.file_id = ?"
    " AND r.agent = 'invoice_agent' AND r.status = 'failed' AND r.checkpoint_json IS NOT NULL"
    " AND r.started_at >= DATEADD(day, -2, SYSUTCDATETIME()) ORDER BY r.run_id DESC")
SQL_SUPPLIERS = (
    "SELECT s.supplier_id, s.name_en, s.name_ar, s.category, s.trn, s.terms_text, s.terms_reading, s.terms_decided_at,"
    " s.invoice_prefix, s.currency, s.bank_name, s.account_name, s.iban, s.bic, s.bank_effective_from,"
    " s.bank_verified_on, s.is_active FROM accounting.suppliers s")
SQL_ALIASES = "SELECT a.supplier_id, a.alias, a.script FROM accounting.supplier_aliases a"
SQL_OUTLETS = ("SELECT o.outlet_id, o.outlet_code, o.name_en, o.name_ar, o.emirate, o.area, o.petty_cash_float"
               " FROM core.outlets o WHERE o.is_active = 1")
SQL_SAME_INVOICE = (
    "SELECT i.invoice_id, i.document_id, i.outlet_id, i.invoice_number, i.invoice_number_norm, i.invoice_date, i.total,"
    " i.status, d.document_code FROM accounting.invoices i LEFT JOIN intake.documents d ON d.document_id = i.document_id"
    " WHERE i.supplier_id = ? AND i.doc_type = ? AND i.status NOT IN ('void', 'duplicate') AND i.invoice_id <> ?"
    " AND (i.invoice_number_norm = ? OR (i.invoice_date = ? AND i.total = ?))")
SQL_SAME_PETTY = (
    "SELECT i.invoice_id, i.document_id, i.outlet_id, i.invoice_number, i.invoice_date, i.total, i.status,"
    " d.document_code FROM accounting.invoices i LEFT JOIN intake.documents d ON d.document_id = i.document_id"
    " WHERE i.doc_type = ? AND i.status NOT IN ('void', 'duplicate') AND i.invoice_id <> ?"
    " AND i.invoice_date = ? AND i.total = ? AND (i.invoice_number_norm = ? OR i.supplier_name_raw = ?)")
SQL_FINISHED_RUNS = (
    "SELECT COUNT(*) FROM agent.agent_runs r WHERE r.file_id = ? AND r.agent = 'invoice_agent'"
    " AND r.status = 'succeeded'")
SQL_INVOICE_BY_NUMBER_ANY = (
    "SELECT TOP 1 i.invoice_id FROM accounting.invoices i WHERE i.supplier_id = ? AND i.invoice_number_norm = ?"
    " AND i.doc_type = 'invoice' AND i.status NOT IN ('void', 'duplicate') ORDER BY i.invoice_date DESC")
SQL_MONTH_INVOICES = (
    "SELECT d.document_code, i.doc_type, i.supplier_id, s.name_en AS supplier_name, s.trn, i.supplier_name_raw,"
    " i.trn_raw, i.invoice_number, i.invoice_date, i.subtotal, i.vat_amount, i.total, i.status AS invoice_status,"
    " d.status AS document_status, d.status_reason, f.original_name, f.file_code, i.invoice_id,"
    " i.outlet_id, l.line_no, l.description, l.quantity, l.unit, l.unit_price, l.net_amount, l.vat_rate,"
    " l.vat_amount AS line_vat, l.line_total"
    " FROM accounting.invoices i"
    " JOIN intake.documents d ON d.document_id = i.document_id"
    " JOIN intake.files f ON f.file_id = d.file_id"
    " LEFT JOIN accounting.suppliers s ON s.supplier_id = i.supplier_id"
    " LEFT JOIN accounting.invoice_lines l ON l.invoice_id = i.invoice_id"
    " WHERE i.outlet_id = ? AND i.invoice_date >= ? AND i.invoice_date < ? AND i.doc_type IN ('invoice', 'credit_note')"
    " ORDER BY i.invoice_date, d.document_code, l.line_no")
SQL_MONTH_PETTY = (
    "SELECT d.document_code, i.doc_type, i.supplier_name_raw, i.trn_raw, i.invoice_number, i.invoice_date,"
    " i.subtotal, i.vat_amount, i.total, i.status AS invoice_status, d.status AS document_status, d.status_reason,"
    " i.outlet_id, (SELECT TOP 1 l.description FROM accounting.invoice_lines l WHERE l.invoice_id = i.invoice_id"
    " ORDER BY l.line_no) AS description"
    " FROM accounting.invoices i JOIN intake.documents d ON d.document_id = i.document_id"
    " WHERE i.invoice_date >= ? AND i.invoice_date < ? AND i.doc_type IN ('petty_cash', 'petty_refund')"
    " ORDER BY i.outlet_id, i.invoice_date, d.document_code")
SQL_DUPLICATE_DOCS = (
    "SELECT d.document_id, d.document_code, d.status FROM intake.documents d WHERE d.file_id = ? ORDER BY d.segment_no")


def _rows(conn, sql: str, *params) -> list[dict]:
    cur = conn.cursor()
    rows = cur.execute(sql, *params).fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]


def settings(conn) -> dict:
    out = {}
    for r in _rows(conn, SQL_SETTINGS):
        v = r["value"]
        if r["value_type"] == "decimal":
            v = Decimal(v)
        elif r["value_type"] == "int":
            v = int(v)
        elif r["value_type"] == "bool":
            v = str(v).lower() in ("1", "true", "yes")
        out[r["setting_key"]] = v
    return out


def spent_today(conn) -> Decimal:
    return Decimal(str(conn.cursor().execute(SQL_SPENT_TODAY).fetchone()[0] or 0))


def suppliers(conn) -> list[dict]:
    return _rows(conn, SQL_SUPPLIERS)


def aliases(conn) -> list[dict]:
    return _rows(conn, SQL_ALIASES)


def outlets(conn) -> list[dict]:
    return _rows(conn, SQL_OUTLETS)


def same_invoice(conn, supplier_id: str, doc_type: str, invoice_id: int, number_norm: str, invoice_date, total) -> list[dict]:
    return _rows(conn, SQL_SAME_INVOICE, supplier_id, doc_type, invoice_id, number_norm, invoice_date, total)


def same_petty(conn, doc_type: str, invoice_id: int, invoice_date, total, number_norm: str, merchant: str) -> list[dict]:
    return _rows(conn, SQL_SAME_PETTY, doc_type, invoice_id, invoice_date, total, number_norm, merchant)


def finished_runs(conn, file_id: int) -> int:
    return int(conn.cursor().execute(SQL_FINISHED_RUNS, file_id).fetchone()[0])


def invoice_id_by_number(conn, supplier_id: str, number_norm: str) -> int | None:
    r = conn.cursor().execute(SQL_INVOICE_BY_NUMBER_ANY, supplier_id, number_norm).fetchone()
    return None if r is None else int(r[0])


def month_invoices(conn, outlet_id: str, start, end) -> list[dict]:
    return _rows(conn, SQL_MONTH_INVOICES, outlet_id, start, end)


def month_petty(conn, start, end) -> list[dict]:
    return _rows(conn, SQL_MONTH_PETTY, start, end)


def documents_of_file(conn, file_id: int) -> list[dict]:
    return _rows(conn, SQL_DUPLICATE_DOCS, file_id)


def resume_point(conn, file_id: int) -> dict | None:
    """{"step", "state"} of the last failed Invoice Agent run of this file (last 2 days), to resume after it."""
    import json

    rows = _rows(conn, SQL_RESUME_FILE, file_id)
    if not rows:
        return None
    try:
        return {"step": rows[0]["checkpoint_step"], "state": json.loads(rows[0]["checkpoint_json"])}
    except (TypeError, json.JSONDecodeError):
        return None
