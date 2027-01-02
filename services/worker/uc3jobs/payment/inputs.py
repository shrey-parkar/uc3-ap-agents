"""Read-only inputs of the Payment Agent (SQL). Deliveries come from the stock system (mock API)."""
from __future__ import annotations

SQL_PAYABLE = (
    "SELECT i.invoice_id, i.document_id, i.outlet_id, i.supplier_id, i.doc_type, i.invoice_number,"
    " i.invoice_number_norm, i.invoice_date, i.currency, i.subtotal, i.vat_amount, i.total, i.amount_settled,"
    " i.due_date, i.status, i.source, i.credit_for_invoice_id, d.status AS document_status, d.document_code,"
    " JSON_VALUE(d.extraction_json, '$.document.payment_terms_as_printed') AS printed_terms"
    " FROM accounting.invoices i LEFT JOIN intake.documents d ON d.document_id = i.document_id"
    " WHERE i.status IN ('open', 'partially_paid') AND i.doc_type IN ('invoice', 'credit_note')"
    " AND i.supplier_id IS NOT NULL")
SQL_BOOKS_SINCE = (
    "SELECT i.invoice_id, i.outlet_id, i.supplier_id, i.doc_type, i.invoice_number, i.invoice_number_norm,"
    " i.invoice_date, i.total, i.amount_settled, i.status FROM accounting.invoices i"
    " WHERE i.supplier_id IS NOT NULL AND i.invoice_date >= ? AND i.status NOT IN ('void', 'duplicate', 'draft')"
    " AND i.doc_type IN ('invoice', 'credit_note')")
SQL_LATEST_STATEMENTS = (
    "SELECT s.stmt_line_id, s.supplier_id, s.statement_ref, s.statement_date, s.line_no, s.line_type, s.ref_number,"
    " s.doc_date, s.outlet_id, s.amount FROM accounting.statement_lines s"
    " WHERE s.statement_date = (SELECT MAX(s2.statement_date) FROM accounting.statement_lines s2"
    " WHERE s2.supplier_id = s.supplier_id) ORDER BY s.supplier_id, s.line_no")
SQL_PAYMENTS_SINCE = (
    "SELECT p.payment_id, p.supplier_id, p.payment_date, p.amount, p.status FROM accounting.payments p"
    " WHERE p.payment_date >= ? AND p.status = 'posted'")
SQL_BLOCKING_ITEMS = (
    "SELECT r.flag_code, r.invoice_id, r.supplier_id, r.document_id FROM workflow.review_items r"
    " WHERE r.status = 'open' AND r.blocks_payment = 1")
SQL_LAST_VERSION = (
    "SELECT TOP 1 v.batch_version_id, v.batch_code, v.version_no, v.status FROM workflow.batch_versions v"
    " ORDER BY v.created_at DESC")
SQL_RESUME = (
    "SELECT TOP 1 r.checkpoint_json FROM agent.agent_runs r WHERE r.agent = 'payment_agent' AND r.status = 'failed'"
    " AND r.checkpoint_json IS NOT NULL AND r.started_at >= CAST(CAST(SYSUTCDATETIME() AS DATE) AS DATETIME2)"
    " ORDER BY r.run_id DESC")
SQL_REJECT_REASONS = (
    "SELECT v.version_no, a.reason FROM workflow.batch_versions v JOIN workflow.approvals a"
    " ON a.batch_version_id = v.batch_version_id WHERE v.batch_code = ? AND a.decision = 'reject'"
    " ORDER BY v.version_no")


def _rows(conn, sql: str, *params) -> list[dict]:
    cur = conn.cursor()
    rows = cur.execute(sql, *params).fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]


def payable(conn) -> list[dict]:
    return _rows(conn, SQL_PAYABLE)


def books_since(conn, since) -> list[dict]:
    return _rows(conn, SQL_BOOKS_SINCE, since)


def latest_statements(conn) -> list[dict]:
    return _rows(conn, SQL_LATEST_STATEMENTS)


def payments_since(conn, since) -> list[dict]:
    return _rows(conn, SQL_PAYMENTS_SINCE, since)


def blocking_items(conn) -> list[dict]:
    return _rows(conn, SQL_BLOCKING_ITEMS)


def last_version(conn) -> dict | None:
    rows = _rows(conn, SQL_LAST_VERSION)
    return rows[0] if rows else None


def reject_reasons(conn, batch_code: str) -> list[dict]:
    return _rows(conn, SQL_REJECT_REASONS, batch_code)


def resume_state(conn) -> dict | None:
    """The checkpoint of today's last failed Payment Agent run, if any (to resume instead of starting over)."""
    import json

    rows = _rows(conn, SQL_RESUME)
    if not rows or not rows[0]["checkpoint_json"]:
        return None
    try:
        return json.loads(rows[0]["checkpoint_json"])
    except json.JSONDecodeError:
        return None


SQL_CHANGES = (
    "SELECT TOP 1 a.new_json, a.occurred_at FROM audit.audit_events a"
    " WHERE a.action = 'batch.changes_requested' AND a.entity_id = ?"
    " AND a.occurred_at > ISNULL((SELECT MAX(v.created_at) FROM workflow.batch_versions v WHERE v.batch_code = ?),"
    " '2000-01-01') ORDER BY a.event_id DESC")


def changes_requested(conn, batch_code: str) -> dict:
    """The accountant's requested changes for the next version of this run: {"drop": [ids], "add": [ids], "reason"}.
    Only a request made after the newest version counts (it is used once)."""
    import json

    rows = _rows(conn, SQL_CHANGES, batch_code, batch_code)
    if not rows or not rows[0].get("new_json"):
        return {"drop": [], "add": [], "reason": None}
    d = json.loads(rows[0]["new_json"])
    return {"drop": [int(x) for x in d.get("drop") or []], "add": [int(x) for x in d.get("add") or []],
            "reason": d.get("reason")}
