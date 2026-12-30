"""workflow.batch_versions and batch_lines: one version per Payment Agent run (never edited afterwards).

Live statuses (only one live version at a time, enforced by UX_versions_one_live):
preparing, needs_attention, pending_approval, approved, marked_paid.
"""
from __future__ import annotations

import json
from decimal import Decimal

from . import base

VER = "workflow.batch_versions.status"
INV = "accounting.invoices.status"
LIVE = ("preparing", "needs_attention", "pending_approval", "approved", "marked_paid")

SQL_NEXT_NO = "SELECT ISNULL(MAX(v.version_no), 0) + 1 FROM workflow.batch_versions v WHERE v.batch_code = ?"
SQL_LIVE = ("SELECT v.batch_version_id, v.batch_code, v.version_no, v.status FROM workflow.batch_versions v"
            " WHERE v.status IN ('preparing', 'needs_attention', 'pending_approval', 'approved', 'marked_paid')")
# No OUTPUT clause here: batch_versions has a trigger, and SQL Server refuses OUTPUT without INTO on such a
# table. The new id is read back through the unique (batch_code, version_no) key in the same transaction.
SQL_INSERT = (
    "INSERT INTO workflow.batch_versions (batch_code, version_no, status, trigger_kind, requested_by, run_date,"
    " pay_until, cash_limit) VALUES (?, ?, 'preparing', ?, ?, ?, ?, ?)")
SQL_NEW_ID = "SELECT v.batch_version_id FROM workflow.batch_versions v WHERE v.batch_code = ? AND v.version_no = ?"
SQL_LINE = (
    "INSERT INTO workflow.batch_lines (batch_version_id, line_type, supplier_id, invoice_id, amount, due_date, reason,"
    " working_json, diff_type, refs_json, iban, bic, bank_result) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
SQL_INV_IN_BATCH_EXTRA = ", in_batch_version_id = ?, updated_at = SYSUTCDATETIME()"
SQL_INV_OUT_OF_BATCH_EXTRA = ", in_batch_version_id = NULL, updated_at = SYSUTCDATETIME()"
SQL_ALLOC_PROPOSE = (
    "INSERT INTO accounting.allocations (source_type, credit_invoice_id, invoice_id, amount, status, batch_version_id)"
    " VALUES ('credit_note', ?, ?, ?, 'proposed', ?)")
SQL_ALLOC_CANCEL = ("UPDATE accounting.allocations SET status = 'cancelled' WHERE batch_version_id = ?"
                    " AND status = 'proposed'")
SQL_SUBMIT_FIELDS = (
    "UPDATE workflow.batch_versions SET total_amount = ?, supplier_count = ?, pay_line_count = ?, bank_file_path = ?,"
    " bank_file_sha256 = ?, approval_pack_path = ?, recon_report_path = ?, soa_folder_path = ? WHERE batch_version_id = ?")
SQL_SUBMITTED_EXTRA = ", submitted_at = SYSUTCDATETIME()"
SQL_IN_BATCH_INVOICES = (
    "SELECT i.invoice_id, i.amount_settled FROM accounting.invoices i WHERE i.in_batch_version_id = ?"
    " AND i.status = 'in_batch'")
SQL_VERSION = (
    "SELECT v.batch_version_id, v.batch_code, v.version_no, v.status, v.trigger_kind, v.requested_by, v.prepared_by,"
    " v.run_date, v.pay_until, v.cash_limit, v.total_amount, v.supplier_count, v.pay_line_count, v.bank_file_path,"
    " v.bank_file_sha256, v.approval_pack_path, v.recon_report_path, v.soa_folder_path, v.submitted_at,"
    " v.downloaded_by, v.downloaded_at, v.marked_paid_by, v.marked_paid_at, v.bank_reference, v.value_date,"
    " v.archived_at, v.created_at FROM workflow.batch_versions v WHERE v.batch_version_id = ?")
SQL_LATEST = ("SELECT TOP 1 v.batch_version_id FROM workflow.batch_versions v"
              " ORDER BY CASE WHEN v.status IN ('preparing', 'needs_attention', 'pending_approval', 'approved',"
              " 'marked_paid') THEN 0 ELSE 1 END, v.created_at DESC")
SQL_LINES = (
    "SELECT l.batch_line_id, l.line_type, l.supplier_id, s.name_en AS supplier_name, l.invoice_id, i.invoice_number,"
    " i.invoice_date, i.outlet_id, l.amount, l.due_date, l.reason, l.working_json, l.diff_type, l.refs_json,"
    " l.iban, l.bic, l.bank_result, l.failure_reason FROM workflow.batch_lines l"
    " JOIN accounting.suppliers s ON s.supplier_id = l.supplier_id"
    " LEFT JOIN accounting.invoices i ON i.invoice_id = l.invoice_id"
    " WHERE l.batch_version_id = ? ORDER BY s.name_en, l.line_type, l.batch_line_id")
SQL_APPROVALS = (
    "SELECT a.approval_id, a.user_id, u.full_name, a.decision, a.approval_slot, a.reason, a.decided_at,"
    " a.bank_file_sha256 FROM workflow.approvals a JOIN core.users u ON u.user_id = a.user_id"
    " WHERE a.batch_version_id = ? ORDER BY a.decided_at")
SQL_HISTORY = (
    "SELECT v.batch_version_id, v.version_no, v.status, v.total_amount, v.created_at,"
    " (SELECT TOP 1 a.reason FROM workflow.approvals a WHERE a.batch_version_id = v.batch_version_id"
    " AND a.decision = 'reject') AS reject_reason"
    " FROM workflow.batch_versions v WHERE v.batch_code = ? ORDER BY v.version_no")


class AnotherRunOpen(base.Refused):
    """Another payment run is still open (one live version at a time)."""


def _row(cur, sql: str, *params) -> dict | None:
    row = cur.execute(sql, *params).fetchone()
    return None if row is None else dict(zip([c[0] for c in cur.description], row))


def _rows(cur, sql: str, *params) -> list[dict]:
    rows = cur.execute(sql, *params).fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]


def live_version(conn) -> dict | None:
    return _row(conn.cursor(), SQL_LIVE)


def new_version(conn, batch_code: str, trigger_kind: str, run_date, pay_until, cash_limit,
                requested_by: int | None = None) -> int:
    """Insert a 'preparing' version (version_no = previous + 1). Refused while another version is live."""
    cur = conn.cursor()
    live = _row(cur, SQL_LIVE)
    if live:
        raise AnotherRunOpen(f"payment run {live['batch_code']} v{live['version_no']} is still {live['status']}")
    no = int(cur.execute(SQL_NEXT_NO, batch_code).fetchone()[0])
    cur.execute(SQL_INSERT, batch_code, no, trigger_kind, requested_by, run_date, pay_until, Decimal(str(cash_limit)))
    return int(cur.execute(SQL_NEW_ID, batch_code, no).fetchone()[0])


def add_lines(conn, batch_version_id: int, lines: list[dict]) -> None:
    """pay / credit_applied / deferred / excluded / difference lines, each with a reason.
    pay lines move their invoice open|partially_paid → in_batch; credit_applied lines become proposed
    allocations (refs.credit_invoice_id → invoice_id)."""
    cur = conn.cursor()
    for ln in lines:
        lt = ln["line_type"]
        amount = None if ln.get("amount") is None else Decimal(str(ln["amount"])).quantize(Decimal("0.01"))
        cur.execute(SQL_LINE, batch_version_id, lt, ln["supplier_id"], ln.get("invoice_id"), amount, ln.get("due_date"),
                    str(ln["reason"])[:1000],
                    json.dumps(ln["working"], ensure_ascii=False, default=str) if ln.get("working") else None,
                    ln.get("diff_type") if lt == "difference" else None,
                    json.dumps(ln["refs"], ensure_ascii=False, default=str) if ln.get("refs") else None,
                    ln.get("iban") if lt == "pay" else None, ln.get("bic") if lt == "pay" else None,
                    "pending" if lt == "pay" else None)
        if lt == "pay":
            base.move_status(conn, "accounting.invoices", "invoice_id", ln["invoice_id"], INV, "in_batch",
                             SQL_INV_IN_BATCH_EXTRA, (batch_version_id,))
        elif lt == "credit_applied":
            credit_id = (ln.get("refs") or {}).get("credit_invoice_id")
            if credit_id and ln.get("invoice_id") and amount and amount > 0:
                cur.execute(SQL_ALLOC_PROPOSE, credit_id, ln["invoice_id"], amount, batch_version_id)


def submit(conn, batch_version_id: int, totals: dict, files: dict, bank_file_sha256: str) -> None:
    """preparing → pending_approval with totals, output paths and the bank file hash."""
    conn.cursor().execute(
        SQL_SUBMIT_FIELDS, Decimal(str(totals["total_amount"])).quantize(Decimal("0.01")), int(totals["supplier_count"]),
        int(totals["pay_line_count"]), files.get("bank_file"), bank_file_sha256, files.get("approval_pack"),
        files.get("recon_report"), files.get("soa_folder"), batch_version_id)
    base.move_status(conn, "workflow.batch_versions", "batch_version_id", batch_version_id, VER, "pending_approval",
                     SQL_SUBMITTED_EXTRA)
    base.audit(conn, "agent", "payment-agent", "batch.prepared", entity="batch_version", entity_id=str(batch_version_id),
               new={"total": str(totals["total_amount"]), "suppliers": totals["supplier_count"]})


def needs_attention(conn, batch_version_id: int, reason: str) -> None:
    """preparing → needs_attention (the checks failed twice); its invoices are released."""
    release_invoices(conn, batch_version_id)
    base.move_status(conn, "workflow.batch_versions", "batch_version_id", batch_version_id, VER, "needs_attention")
    base.audit(conn, "agent", "payment-agent", "batch.needs_attention", outcome="error", entity="batch_version",
               entity_id=str(batch_version_id), new={"reason": reason[:500]})


def release_invoices(conn, batch_version_id: int) -> int:
    """Invoices in this version go back to open / partially_paid; proposed allocations are cancelled."""
    cur = conn.cursor()
    rows = _rows(cur, SQL_IN_BATCH_INVOICES, batch_version_id)
    for r in rows:
        target = "partially_paid" if Decimal(str(r["amount_settled"] or 0)) > 0 else "open"
        base.move_status(conn, "accounting.invoices", "invoice_id", r["invoice_id"], INV, target, SQL_INV_OUT_OF_BATCH_EXTRA)
    cur.execute(SQL_ALLOC_CANCEL, batch_version_id)
    return len(rows)


def invalidate(conn, batch_version_id: int, reason: str, actor: str = "payment-agent") -> None:
    """Live version → invalidated; its invoices back to open/partially_paid, proposed allocations cancelled."""
    release_invoices(conn, batch_version_id)
    base.move_status(conn, "workflow.batch_versions", "batch_version_id", batch_version_id, VER, "invalidated")
    base.audit(conn, "agent" if actor == "payment-agent" else "user", actor, "batch.invalidated",
               entity="batch_version", entity_id=str(batch_version_id), new={"reason": reason[:500]})


def get_version(conn, batch_version_id: int) -> dict | None:
    cur = conn.cursor()
    v = _row(cur, SQL_VERSION, batch_version_id)
    if v is None:
        return None
    lines = _rows(cur, SQL_LINES, batch_version_id)
    for ln in lines:
        ln["working"] = json.loads(ln.pop("working_json")) if ln.get("working_json") else None
        ln["refs"] = json.loads(ln.pop("refs_json")) if ln.get("refs_json") else None
        ln["amount"] = None if ln["amount"] is None else str(ln["amount"])
    v["lines"] = lines
    v["approvals"] = _rows(cur, SQL_APPROVALS, batch_version_id)
    v["history"] = _rows(cur, SQL_HISTORY, v["batch_code"])
    for k in ("cash_limit", "total_amount"):
        v[k] = None if v[k] is None else str(v[k])
    return v


def current(conn) -> dict | None:
    """The live version, or else the latest one, with lines, approvals and history."""
    r = conn.cursor().execute(SQL_LATEST).fetchone()
    return None if r is None else get_version(conn, int(r[0]))
