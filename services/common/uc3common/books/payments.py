"""accounting.payments and allocations after mark-paid (close-out by the follow-up job).

post_version is safe to call twice: an archived version is left alone, and payments that already exist
for (version, supplier) are not written again.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from . import base, reviews
from .batches import INV, SQL_INV_OUT_OF_BATCH_EXTRA, VER

SQL_VERSION = ("SELECT v.batch_version_id, v.batch_code, v.version_no, v.status, v.value_date, v.bank_reference"
               " FROM workflow.batch_versions v WITH (UPDLOCK, ROWLOCK) WHERE v.batch_version_id = ?")
SQL_PAY_LINES = (
    "SELECT l.batch_line_id, l.supplier_id, l.invoice_id, l.amount, l.iban, l.bank_result, l.failure_reason"
    " FROM workflow.batch_lines l WHERE l.batch_version_id = ? AND l.line_type = 'pay'")
SQL_PAYMENT_EXISTS = ("SELECT p.payment_id FROM accounting.payments p WHERE p.batch_version_id = ?"
                      " AND p.supplier_id = ?")
SQL_PAYMENT_INSERT = (
    "INSERT INTO accounting.payments (supplier_id, batch_version_id, payment_date, amount, iban_used, bank_reference,"
    " status, recorded_by) OUTPUT INSERTED.payment_id VALUES (?, ?, ?, ?, ?, ?, 'posted', 'followup')")
SQL_ALLOC_PAYMENT = (
    "INSERT INTO accounting.allocations (source_type, payment_id, invoice_id, amount, status, batch_version_id)"
    " VALUES ('payment', ?, ?, ?, 'applied', ?)")
SQL_PROPOSED_CREDITS = (
    "SELECT a.allocation_id, a.credit_invoice_id, a.invoice_id, a.amount FROM accounting.allocations a"
    " WHERE a.batch_version_id = ? AND a.status = 'proposed' AND a.source_type = 'credit_note'")
SQL_ALLOC_STATUS = "UPDATE accounting.allocations SET status = ? WHERE allocation_id = ?"
SQL_INVOICE = ("SELECT i.invoice_id, i.status, i.total, i.amount_settled FROM accounting.invoices i"
               " WITH (UPDLOCK, ROWLOCK) WHERE i.invoice_id = ?")
SQL_SETTLE = ("UPDATE accounting.invoices SET amount_settled = ?, updated_at = SYSUTCDATETIME()"
              " WHERE invoice_id = ?")
SQL_ARCHIVE_EXTRA = ", archived_at = SYSUTCDATETIME()"


def _settle(conn, invoice_id: int, add: Decimal, *, from_batch: bool) -> str:
    """Add to amount_settled and move the invoice: in_batch → paid | partially_paid, or open → paid for a
    credit note used up. Returns the new status."""
    cur = conn.cursor()
    row = cur.execute(SQL_INVOICE, invoice_id).fetchone()
    status, total, settled = row[1], Decimal(str(row[2])), Decimal(str(row[3] or 0))
    new_settled = min(total, settled + add)
    cur.execute(SQL_SETTLE, new_settled, invoice_id)
    if new_settled >= total:
        target = "paid"
    elif new_settled > 0:
        target = "partially_paid"
    else:
        target = "open"
    if status == "in_batch":
        base.move_status(conn, "accounting.invoices", "invoice_id", invoice_id, INV, target, SQL_INV_OUT_OF_BATCH_EXTRA)
        return target
    if status in ("open", "partially_paid") and target == "paid":
        if status == "open":
            base.move_status(conn, "accounting.invoices", "invoice_id", invoice_id, INV, "paid")
        return "paid"
    return status


def post_version(conn, batch_version_id: int) -> dict:
    """One payment per supplier for succeeded lines, allocations 'applied', amount_settled and invoice status
    updated, failed lines reopened with a PAYMENT_FAILED review item, version → archived. Returns counts."""
    cur = conn.cursor()
    row = cur.execute(SQL_VERSION, batch_version_id).fetchone()
    if row is None:
        raise base.Refused("payment run not found")
    v = dict(zip([c[0] for c in cur.description], row))
    if v["status"] == "archived":
        return {"already_archived": True}
    if v["status"] != "marked_paid":
        raise base.Refused(f"run is {v['status']}, not marked paid")

    cols = None
    lines = []
    for r in cur.execute(SQL_PAY_LINES, batch_version_id).fetchall():
        cols = cols or [c[0] for c in cur.description]
        lines.append(dict(zip(cols, r)))
    by_supplier: dict[str, list[dict]] = defaultdict(list)
    for ln in lines:
        if ln["bank_result"] == "succeeded":
            by_supplier[ln["supplier_id"]].append(ln)

    payments = paid_invoices = failed = 0
    succeeded_invoices = set()
    for supplier_id, sl in by_supplier.items():
        amount = sum((Decimal(str(x["amount"])) for x in sl), Decimal("0"))
        existing = cur.execute(SQL_PAYMENT_EXISTS, batch_version_id, supplier_id).fetchone()
        if existing:
            continue
        payment_id = int(cur.execute(SQL_PAYMENT_INSERT, supplier_id, batch_version_id, v["value_date"], amount,
                                     sl[0]["iban"], v["bank_reference"]).fetchone()[0])
        payments += 1
        for ln in sl:
            cur.execute(SQL_ALLOC_PAYMENT, payment_id, ln["invoice_id"], Decimal(str(ln["amount"])), batch_version_id)
            succeeded_invoices.add(ln["invoice_id"])

    # Credit notes proposed in this run: applied when the invoice they reduce was paid, else cancelled.
    credit_add: dict[int, Decimal] = defaultdict(Decimal)
    for alloc_id, credit_id, target_id, amount in cur.execute(SQL_PROPOSED_CREDITS, batch_version_id).fetchall():
        if target_id in succeeded_invoices:
            cur.execute(SQL_ALLOC_STATUS, "applied", alloc_id)
            credit_add[target_id] += Decimal(str(amount))
            _settle(conn, credit_id, Decimal(str(amount)), from_batch=False)
        else:
            cur.execute(SQL_ALLOC_STATUS, "cancelled", alloc_id)

    for ln in lines:
        if ln["bank_result"] == "succeeded":
            add = Decimal(str(ln["amount"])) + credit_add.get(ln["invoice_id"], Decimal("0"))
            if _settle(conn, ln["invoice_id"], add, from_batch=True) == "paid":
                paid_invoices += 1
        else:
            failed += 1
            _settle(conn, ln["invoice_id"], Decimal("0"), from_batch=True)
            reviews.raise_item(conn, "PAYMENT_FAILED", "high",
                               f"Bank returned the payment: {ln.get('failure_reason') or 'no reason given'}. "
                               "The invoice is open again for the next run.", "followup",
                               invoice_id=ln["invoice_id"], supplier_id=ln["supplier_id"],
                               batch_version_id=batch_version_id, blocks_payment=False)

    base.move_status(conn, "workflow.batch_versions", "batch_version_id", batch_version_id, VER, "archived",
                     SQL_ARCHIVE_EXTRA)
    base.audit(conn, "system", "followup", "batch.archived", entity="batch_version", entity_id=str(batch_version_id),
               new={"payments": payments, "invoices_paid": paid_invoices, "failed_lines": failed})
    return {"payments": payments, "invoices_paid": paid_invoices, "failed_lines": failed}
