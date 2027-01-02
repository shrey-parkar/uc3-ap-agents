"""workflow.review_items: raise (agents), list and resolve (people on the Review screen).

Flag codes, severities and allowed actions: flags.json (a copy of data/master/flags.json, kept
identical by tests). Three codes used by the books themselves are added below (EXTRA_FLAGS).
"""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from . import base

SQL_FIND_OPEN = (
    "SELECT r.review_id FROM workflow.review_items r WHERE r.status = 'open' AND r.flag_code = ?"
    " AND ISNULL(r.document_id, -1) = ISNULL(?, -1) AND ISNULL(r.invoice_id, -1) = ISNULL(?, -1)"
    " AND ISNULL(r.supplier_id, '') = ISNULL(?, '') AND ISNULL(r.batch_version_id, -1) = ISNULL(?, -1)")
SQL_INSERT = (
    "INSERT INTO workflow.review_items (flag_code, severity, blocks_payment, document_id, invoice_id, supplier_id,"
    " batch_version_id, reason_text, details_json, created_by) OUTPUT INSERTED.review_id"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
SQL_ITEMS = (
    "SELECT r.review_id, r.flag_code, r.severity, r.blocks_payment, r.status, r.reason_text, r.details_json,"
    " r.created_by, r.created_at, r.resolved_by, r.resolved_at, r.resolution_action, r.resolution_note,"
    " r.document_id, r.invoice_id, r.supplier_id, r.batch_version_id,"
    " d.document_code, d.category, d.status AS document_status, d.page_from, d.page_to,"
    " f.file_code, f.outlet_id AS file_outlet_id,"
    " i.invoice_number, i.total, i.status AS invoice_status, i.outlet_id AS invoice_outlet_id,"
    " s.name_en AS supplier_name, i.supplier_name_raw, i.invoice_date, d.document_id AS group_document_id,"
    " ru.full_name AS resolved_by_name"
    " FROM workflow.review_items r"
    " LEFT JOIN accounting.invoices i ON i.invoice_id = r.invoice_id"
    " LEFT JOIN intake.documents d ON d.document_id = COALESCE(r.document_id, i.document_id)"
    " LEFT JOIN intake.files f ON f.file_id = d.file_id"
    " LEFT JOIN accounting.suppliers s ON s.supplier_id = COALESCE(r.supplier_id, i.supplier_id)"
    " LEFT JOIN core.users ru ON ru.user_id = r.resolved_by")
SQL_OPEN_ITEMS = SQL_ITEMS + (
    " WHERE r.status = 'open' ORDER BY CASE r.severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,"
    " r.created_at DESC OFFSET 0 ROWS FETCH NEXT ? ROWS ONLY")
SQL_ONE_ITEM = SQL_ITEMS + " WHERE r.review_id = ?"
SQL_ITEMS_FOR_DOCUMENT = SQL_ITEMS + (" WHERE (r.document_id = ? OR i.document_id = ?)"
                                      " ORDER BY CASE r.status WHEN 'open' THEN 0 ELSE 1 END, r.created_at")
SQL_INVOICE_OF_DOC = ("SELECT i.invoice_id, i.status, i.supplier_name_raw, i.trn_raw, i.outlet_id FROM accounting.invoices i"
                      " WHERE i.document_id = ?")
SQL_SUPPLIER_EXISTS_ACTIVE = "SELECT s.supplier_id FROM accounting.suppliers s WHERE s.supplier_id = ? AND s.is_active = 1"
SQL_REQUESTED_OPEN = ("SELECT r.review_id, r.document_id, r.invoice_id, r.details_json FROM workflow.review_items r"
                      " WHERE r.status = 'open' AND r.flag_code = 'SUPPLIER_REQUESTED'")
SQL_SET_INVOICE_SUPPLIER = ("UPDATE accounting.invoices SET supplier_id = ?, updated_at = SYSUTCDATETIME()"
                            " WHERE invoice_id = ? AND supplier_id IS NULL")
SQL_OPEN_SUPPLIER_ITEMS = ("SELECT r.review_id FROM workflow.review_items r LEFT JOIN accounting.invoices i"
                           " ON i.invoice_id = r.invoice_id WHERE r.status = 'open'"
                           " AND r.flag_code IN ('UNKNOWN_SUPPLIER', 'SUPPLIER_AMBIGUOUS', 'SUPPLIER_REQUESTED')"
                           " AND (r.document_id = ? OR i.document_id = ?)")
SQL_RESOLVE = (
    "UPDATE workflow.review_items SET status = ?, resolved_by = ?, resolved_at = SYSUTCDATETIME(),"
    " resolution_action = ?, resolution_note = ? WHERE review_id = ? AND status = 'open'")
SQL_OPEN_BLOCKING_FOR_DOC = (
    "SELECT COUNT(*) FROM workflow.review_items r WHERE r.status = 'open' AND r.blocks_payment = 1"
    " AND (r.document_id = ? OR r.invoice_id IN (SELECT i.invoice_id FROM accounting.invoices i WHERE i.document_id = ?))")
SQL_OPEN_FOR_INVOICE_FLAG = (
    "SELECT r.review_id FROM workflow.review_items r WHERE r.status = 'open' AND r.invoice_id = ? AND r.flag_code = ?")
SQL_SUPPLIER_TERMS = (
    "UPDATE accounting.suppliers SET terms_reading = ?, terms_decided_by = ?, terms_decided_at = SYSUTCDATETIME()"
    " WHERE supplier_id = ?")
SQL_SUPPLIER_BANK_VERIFIED = "UPDATE accounting.suppliers SET bank_verified_on = ? WHERE supplier_id = ?"
SQL_SUPPLIER_EXISTS = "SELECT s.supplier_id, s.name_en FROM accounting.suppliers s WHERE s.supplier_id = ? AND s.is_active = 1"
SQL_ALIAS_EXISTS = "SELECT COUNT(*) FROM accounting.supplier_aliases a WHERE a.alias = ?"
SQL_ALIAS_INSERT = ("INSERT INTO accounting.supplier_aliases (supplier_id, alias, script, source)"
                    " VALUES (?, ?, ?, 'reviewer')")
SQL_INVOICE_DOC = "SELECT i.invoice_id, i.document_id, i.status, i.supplier_name_raw FROM accounting.invoices i WHERE i.invoice_id = ?"
SQL_DOC_INVOICE = "SELECT i.invoice_id, i.status, i.supplier_name_raw FROM accounting.invoices i WHERE i.document_id = ?"
SQL_DOC_STATUS = "SELECT d.status, d.file_id FROM intake.documents d WHERE d.document_id = ?"

EXTRA_FLAGS = {
    "MANUAL_HOLD": {"severity": "medium", "blocks_payment": True, "actions": ["accept"],
                    "meaning": "An accountant put the invoice on hold; release it from the invoice."},
    "PAYMENT_FAILED": {"severity": "high", "blocks_payment": False, "actions": ["accept", "hold"],
                       "meaning": "The bank returned this payment; the invoice is open again for the next run."},
    "TERMS_CONFIRM": {"severity": "low", "blocks_payment": False, "actions": ["choose_terms_reading", "accept"],
                      "meaning": "Confirm once how this supplier's payment terms are read (used until then)."},
}
USER_ACTIONS = ("fix_fields", "map_supplier", "request_new_supplier", "confirm_duplicate", "override_duplicate",
                "hold", "reject_document", "retry", "choose_terms_reading", "confirm_bank_details", "accept")


@lru_cache(maxsize=1)
def flags() -> dict[str, dict]:
    data = json.loads(Path(__file__).with_name("flags.json").read_text(encoding="utf-8"))
    out = {f["code"]: f for f in data["flags"]}
    out.update(EXTRA_FLAGS)
    return out


def allowed_actions(flag_code: str) -> list[str]:
    return list(flags().get(flag_code, {}).get("actions", ["accept"]))


def raise_item(conn, flag_code: str, severity: str | None, reason_text: str, created_by: str, *,
               document_id: int | None = None, invoice_id: int | None = None, supplier_id: str | None = None,
               batch_version_id: int | None = None, details: dict | None = None,
               blocks_payment: bool | None = None) -> int:
    """Open a review item (or return the open one with the same flag and target). Severity and blocks_payment
    default to flags.json. Returns review_id."""
    meta = flags().get(flag_code, {})
    severity = severity or meta.get("severity", "medium")
    blocks = meta.get("blocks_payment", True) if blocks_payment is None else blocks_payment
    if not any(v is not None for v in (document_id, invoice_id, supplier_id, batch_version_id)):
        raise ValueError("a review item needs a document, invoice, supplier or batch")
    cur = conn.cursor()
    found = cur.execute(SQL_FIND_OPEN, flag_code, document_id, invoice_id, supplier_id, batch_version_id).fetchone()
    if found:
        return int(found[0])
    return int(cur.execute(
        SQL_INSERT, flag_code[:40], severity, 1 if blocks else 0, document_id, invoice_id, supplier_id,
        batch_version_id, reason_text[:1000], json.dumps(details, ensure_ascii=False, default=str) if details else None,
        created_by[:30]).fetchone()[0])


def _shape(row: dict) -> dict:
    flag = row["flag_code"]
    return {
        "review_id": row["review_id"], "flag_code": flag, "severity": row["severity"], "status": row["status"],
        "reason_text": row["reason_text"], "blocks_payment": bool(row["blocks_payment"]),
        "created_at": row["created_at"], "created_by": row["created_by"],
        "details": json.loads(row["details_json"]) if row.get("details_json") else None,
        "meaning": flags().get(flag, {}).get("meaning"),
        "document": None if row["document_id"] is None else {
            "document_id": row["document_id"], "document_code": row["document_code"], "file_code": row["file_code"],
            "outlet_id": row["file_outlet_id"], "category": row["category"], "status": row["document_status"],
            "pages": [row["page_from"], row["page_to"]]},
        "invoice": None if row["invoice_id"] is None else {
            "invoice_id": row["invoice_id"], "invoice_number": row["invoice_number"],
            "total": None if row["total"] is None else str(row["total"]), "status": row["invoice_status"],
            "outlet_id": row["invoice_outlet_id"]},
        "supplier": None if row["supplier_name"] is None else {
            "supplier_id": row["supplier_id"], "name_en": row["supplier_name"]},
        "batch_version_id": row["batch_version_id"],
        "group_document_id": row.get("group_document_id"),
        "supplier_name_printed": row.get("supplier_name_raw"),
        "invoice_date": row.get("invoice_date"),
        "resolution": None if row["status"] == "open" else {
            "action": row["resolution_action"], "note": row["resolution_note"], "by": row["resolved_by"],
            "by_name": row.get("resolved_by_name"), "at": row["resolved_at"]},
        "allowed_actions": allowed_actions(flag) if row["status"] == "open" else [],
    }


def _rows(cur, sql: str, *params) -> list[dict]:
    rows = cur.execute(sql, *params).fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]


def open_items(conn, limit: int = 200) -> list[dict]:
    """Open items for the review queue (high severity first, newest first)."""
    return [_shape(r) for r in _rows(conn.cursor(), SQL_OPEN_ITEMS, max(1, min(int(limit), 500)))]


def get_item(conn, review_id: int) -> dict | None:
    rows = _rows(conn.cursor(), SQL_ONE_ITEM, review_id)
    return _shape(rows[0]) if rows else None


def items_for_document(conn, document_id: int) -> list[dict]:
    """Every item about a document, including those raised on its invoice (holds, payment checks)."""
    return [_shape(r) for r in _rows(conn.cursor(), SQL_ITEMS_FOR_DOCUMENT, document_id, document_id)]


def close_for_invoice(conn, invoice_id: int, user_id: int, flag_code: str, action: str, note: str | None = None) -> None:
    cur = conn.cursor()
    for (rid,) in cur.execute(SQL_OPEN_FOR_INVOICE_FLAG, invoice_id, flag_code).fetchall():
        cur.execute(SQL_RESOLVE, "resolved", user_id, action, note, rid)


def _script(text: str) -> str:
    return "arabic" if any("\u0600" <= ch <= "\u06ff" for ch in text) else "latin"


def resolve(conn, review_id: int, user_id: int, action: str, note: str | None = None,
            fields: dict | None = None, supplier_id: str | None = None, fields_applied: bool = False) -> dict:
    """Apply a resolution action (flags.json "actions"), move document/invoice status as the
    status machines allow, audit review.resolved. Returns {"item": ..., "requeue_file_id": id | None}."""
    from . import documents, invoices

    item = get_item(conn, review_id)
    if item is None:
        raise base.Refused("review item not found")
    if item["status"] != "open":
        raise base.Refused("this item is already resolved")
    if action not in USER_ACTIONS:
        raise base.Refused(f"unknown action {action}")
    if action not in allowed_actions(item["flag_code"]):
        raise base.Refused(f"'{action}' is not allowed for {item['flag_code']}")
    fields = fields or {}
    cur = conn.cursor()
    doc_id = item["document"]["document_id"] if item["document"] else None
    inv_id = item["invoice"]["invoice_id"] if item["invoice"] else None
    if inv_id is None and doc_id is not None:
        r = cur.execute(SQL_DOC_INVOICE, doc_id).fetchone()
        inv_id = int(r[0]) if r else None
    if doc_id is None and inv_id is not None:           # an item raised on the invoice (hold, payment check)
        r = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone()
        doc_id = int(r[1]) if r and r[1] is not None else None
    doc_status = item["document"]["status"] if item["document"] else (
        cur.execute(SQL_DOC_STATUS, doc_id).fetchone()[0] if doc_id is not None else None)
    requeue_file_id = None

    if action == "fix_fields" and fields_applied:
        pass                               # resolve_document already applied the corrections once
    elif action == "fix_fields":
        if not fields:
            raise base.Refused("give at least one corrected field")
        if inv_id is None:
            raise base.Refused("this document has no booked invoice to correct; use retry or reject")
        invoices.fix_fields(conn, inv_id, user_id, fields)
    elif action == "map_supplier":
        # Only for "Supplier match uncertain": the accountant picks one of the candidates the agent found.
        cands = {c.get("supplier_id") for c in ((item.get("details") or {}).get("candidates") or [])}
        if not supplier_id or not cur.execute(SQL_SUPPLIER_EXISTS, supplier_id).fetchone():
            raise base.Refused("choose one of the suppliers suggested by the agent")
        if cands and supplier_id not in cands:
            raise base.Refused("choose one of the suppliers suggested by the agent")
        if inv_id is None:
            raise base.Refused("no booked invoice to link")
        inv = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone()
        invoices.fix_fields(conn, inv_id, user_id, {"supplier_id": supplier_id})
        raw = (inv[3] or "").strip() if inv else ""
        if raw and not cur.execute(SQL_ALIAS_EXISTS, raw[:200]).fetchone()[0]:
            cur.execute(SQL_ALIAS_INSERT, supplier_id, raw[:200], _script(raw))
    elif action == "confirm_duplicate":
        if doc_status == "needs_review":
            dup = (item.get("details") or {}).get("duplicate_of_document_id")
            if not dup:
                raise base.Refused("no original document recorded for this duplicate")
            documents.set_document_status(conn, doc_id, "duplicate_blocked", "Confirmed duplicate by a reviewer", int(dup))
        if inv_id is not None:
            inv = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone()
            if inv and inv[2] == "draft":
                invoices.mark_duplicate(conn, inv_id)
    elif action == "override_duplicate":
        if (note or "").strip() == "" or len(note.strip()) < 10:
            raise base.Refused("say why this is a different document (at least 10 characters)")
        if doc_status == "duplicate_blocked":
            documents.set_document_status(conn, doc_id, "reviewer_fixed", f"Not a duplicate: {note}")
    elif action == "reject_document":
        if doc_status in ("needs_review",):
            documents.set_document_status(conn, doc_id, "rejected", note or "Rejected by a reviewer")
        if inv_id is not None:
            inv = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone()
            if inv and inv[2] == "draft":
                invoices.void(conn, inv_id)
    elif action == "hold":
        reason = (note or "").strip()
        if len(reason) < 5:
            raise base.Refused("give a reason for the hold (at least 5 characters)")
        if inv_id is not None:
            inv = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone()
            if inv and inv[2] == "open":
                invoices.hold(conn, inv_id, user_id, reason)
            elif inv and inv[2] == "draft":
                # A draft cannot be paid anyway; the hold keeps it in Review, with the reason, until released.
                raise_item(conn, "MANUAL_HOLD", "medium", f"Held by a reviewer: {reason}", f"user:{user_id}",
                           invoice_id=inv_id, blocks_payment=True, details={"held_while": "draft"})
                base.audit(conn, "user", str(user_id), "invoice.hold", entity="invoice", entity_id=str(inv_id),
                           new={"reason": reason, "status": "draft"})
    elif action == "retry":
        if doc_id is not None:
            r = cur.execute(SQL_DOC_STATUS, doc_id).fetchone()
            file_id = int(r[1])
            f = documents.get_file(conn, file_id)
            if f and f["processing_status"] == "error":
                documents.requeue_file(conn, file_id, f"Retry requested by user {user_id}")
            requeue_file_id = file_id
    elif action == "choose_terms_reading":
        reading = fields.get("terms_reading")
        sid = supplier_id or (item["supplier"] or {}).get("supplier_id")
        if not reading or not sid:
            raise base.Refused("choose a terms reading for the supplier")
        text = reading if isinstance(reading, str) else json.dumps(reading, separators=(",", ":"))
        if len(text) > 400:
            raise base.Refused("terms reading too long")
        cur.execute(SQL_SUPPLIER_TERMS, text, user_id, sid)
        base.audit(conn, "user", str(user_id), "supplier.terms_decided", entity="supplier", entity_id=sid,
                   new={"terms_reading": reading})
    elif action == "confirm_bank_details":
        sid = supplier_id or (item["supplier"] or {}).get("supplier_id")
        if not sid:
            raise base.Refused("no supplier on this item")
        cur.execute(SQL_SUPPLIER_BANK_VERIFIED, date.today(), sid)
    elif action == "request_new_supplier":
        if inv_id is None and doc_id is None:
            raise base.Refused("no document to keep waiting")
        inv = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone() if inv_id is not None else None
        printed = (inv[3] if inv else None) or (item.get("details") or {}).get("printed_name")
        trn = None
        if inv_id is not None:
            r = cur.execute("SELECT i.trn_raw FROM accounting.invoices i WHERE i.invoice_id = ?", inv_id).fetchone()
            trn = r[0] if r else None
        raise_item(conn, "SUPPLIER_REQUESTED", None,
                   f"The admin has been asked to register '{printed or 'this supplier'}'"
                   + (f" (TRN {trn})" if trn else "") + ". The document continues once the supplier is added.",
                   f"user:{user_id}", document_id=doc_id, invoice_id=inv_id if doc_id is None else None,
                   details={"printed_name": printed, "trn": trn, "note": note})
        base.audit(conn, "user", str(user_id), "supplier.requested", entity="document",
                   entity_id=str(doc_id or inv_id), new={"printed_name": printed, "trn": trn, "note": note})
    elif action == "accept" and item["flag_code"] == "MANUAL_HOLD" and inv_id is not None:
        inv = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone()
        if inv and inv[2] == "on_hold":
            base.move_status(conn, "accounting.invoices", "invoice_id", inv_id, invoices.INV, "open",
                             invoices.SQL_RELEASE_EXTRA)
            base.audit(conn, "user", str(user_id), "invoice.released", entity="invoice", entity_id=str(inv_id))
    # accept: nothing else changes

    cur.execute(SQL_RESOLVE, "resolved", user_id, action, (note or None) and note[:1000], review_id)
    base.audit(conn, "user", str(user_id), "review.resolved", entity="review_item", entity_id=str(review_id),
               new={"flag": item["flag_code"], "action": action, "note": note})

    # When nothing blocking is left on a document in review, it becomes reviewer_fixed and payable.
    if doc_id is not None and action not in ("reject_document", "confirm_duplicate", "retry"):
        status = cur.execute(SQL_DOC_STATUS, doc_id).fetchone()[0]
        blocking = cur.execute(SQL_OPEN_BLOCKING_FOR_DOC, doc_id, doc_id).fetchone()[0]
        if status in ("needs_review", "duplicate_blocked") and blocking == 0 and action != "hold":
            documents.set_document_status(conn, doc_id, "reviewer_fixed", "All review items resolved")
            status = "reviewer_fixed"
        if status == "reviewer_fixed" and inv_id is not None:
            inv = cur.execute(SQL_INVOICE_DOC, inv_id).fetchone()
            if inv and inv[2] == "draft":
                try:
                    invoices.open_invoice(conn, inv_id)
                except base.Refused as exc:
                    if str(exc) == "duplicate_number":
                        raise base.Refused("another live invoice already has this supplier and number; fix the "
                                           "number or confirm it as a duplicate") from exc
                    raise
    return {"item": get_item(conn, review_id), "requeue_file_id": requeue_file_id}


# ---------------------------------------------------------------- one decision for a whole document
DECISIONS = ("save", "hold", "reject", "request_supplier", "confirm_duplicate", "not_duplicate", "choose_supplier")
OWNER_ONLY = ("confirm_bank_details",)
# Possible-fraud flags: Save settles them only when the reviewer ticks "I have checked this" for each one.
NEEDS_CONFIRMATION = ("TRN_MISMATCH", "SUPPLIER_NAME_MISMATCH", "NOT_ADDRESSED_TO_COMPANY", "BANK_DETAILS_MISMATCH",
                      "DUPLICATE_BLOCKED")


def document_open_items(conn, document_id: int) -> list[dict]:
    return [i for i in items_for_document(conn, document_id) if i["status"] == "open"]


def resolve_document(conn, document_id: int, user_id: int, decision: str, note: str | None = None,
                     fields: dict | None = None, supplier_id: str | None = None, role: str = "accountant",
                     confirmed: list[int] | None = None) -> dict:
    """The Review screen's single Save for a document with several flags. Runs inside the caller's transaction:
    everything is applied, or nothing.

    save              apply the corrected fields once, then resolve every open item that a correction or an
                      acceptance settles (fix_fields / accept); items that need something else stay open
    hold              keep the document unpayable with a reason (other items stay open)
    reject            not ours / not valid: the document is rejected, its invoice void, every item closed
    request_supplier  ask the admin to register the supplier (UNKNOWN_SUPPLIER)
    confirm_duplicate / not_duplicate   the duplicate decision (not_duplicate needs a reason)
    choose_supplier   pick one of the agent's candidate suppliers (SUPPLIER_AMBIGUOUS)
    Returns {"resolved": [...], "still_open": [...], "requeue_file_id": id | None}."""
    from . import invoices

    if decision not in DECISIONS:
        raise base.Refused(f"unknown decision {decision}")
    items = document_open_items(conn, document_id)
    if not items:
        raise base.Refused("nothing is waiting for review on this document")
    mine = [i for i in items if not (set(i["allowed_actions"]) <= set(OWNER_ONLY))] if role != "owner" else items
    resolved, requeue = [], None

    def do(item, action, **kw):
        nonlocal requeue
        out = resolve(conn, item["review_id"], user_id, action, note, **kw)
        resolved.append({"review_id": item["review_id"], "flag_code": item["flag_code"], "action": action})
        requeue = requeue or out.get("requeue_file_id")

    if decision == "save":
        fields = {k: v for k, v in (fields or {}).items() if v is not None and v != ""}
        if fields:
            r = conn.cursor().execute(SQL_INVOICE_OF_DOC, document_id).fetchone()
            if r is None:
                raise base.Refused("this document has no booked invoice to correct")
            invoices.fix_fields(conn, int(r[0]), user_id, fields)
        confirmed_ids = {int(x) for x in (confirmed or [])}
        for it in mine:
            acts = it["allowed_actions"]
            if it["flag_code"] in NEEDS_CONFIRMATION and it["review_id"] not in confirmed_ids:
                continue                   # stays open until the reviewer confirms it was checked
            if "fix_fields" in acts and fields:
                do(it, "fix_fields", fields_applied=True)
            elif "accept" in acts:
                do(it, "accept")
            elif "fix_fields" in acts:
                do(it, "fix_fields", fields_applied=True)
        if not resolved:
            raise base.Refused("Nothing was settled. Tick “I have checked this” for the issues you verified, or "
                               "choose another decision.")
    elif decision == "hold":
        it = next((i for i in mine if "hold" in i["allowed_actions"]), None)
        if it is not None:
            do(it, "hold")
        else:
            reason = (note or "").strip()
            if len(reason) < 5:
                raise base.Refused("give a reason for the hold (at least 5 characters)")
            r = conn.cursor().execute(SQL_INVOICE_OF_DOC, document_id).fetchone()
            if r is None:
                raise base.Refused("there is no invoice to hold")
            if r[1] == "open":
                invoices.hold(conn, int(r[0]), user_id, reason)
            else:
                raise_item(conn, "MANUAL_HOLD", "medium", f"Held by a reviewer: {reason}", f"user:{user_id}",
                           invoice_id=int(r[0]), blocks_payment=True, details={"held_while": r[1]})
                base.audit(conn, "user", str(user_id), "invoice.hold", entity="invoice", entity_id=str(r[0]),
                           new={"reason": reason, "status": r[1]})
    elif decision == "reject":
        if len((note or "").strip()) < 5:
            raise base.Refused("say why the document is rejected (at least 5 characters)")
        first = next((i for i in items if "reject_document" in i["allowed_actions"]), None)
        if first is not None:
            do(first, "reject_document")
        else:
            from . import documents
            st = conn.cursor().execute(SQL_DOC_STATUS, document_id).fetchone()[0]
            if st == "needs_review":
                documents.set_document_status(conn, document_id, "rejected", note)
            r = conn.cursor().execute(SQL_INVOICE_OF_DOC, document_id).fetchone()
            if r is not None and r[1] == "draft":
                invoices.void(conn, int(r[0]))
        for it in document_open_items(conn, document_id):     # nothing is left open on a rejected document
            conn.cursor().execute(SQL_RESOLVE, "resolved", user_id, "reject_document", (note or "")[:1000], it["review_id"])
            resolved.append({"review_id": it["review_id"], "flag_code": it["flag_code"], "action": "reject_document"})
        base.audit(conn, "user", str(user_id), "review.document_rejected", entity="document",
                   entity_id=str(document_id), new={"note": note})
    else:
        want = {"request_supplier": "request_new_supplier", "confirm_duplicate": "confirm_duplicate",
                "not_duplicate": "override_duplicate", "choose_supplier": "map_supplier"}[decision]
        it = next((i for i in mine if want in i["allowed_actions"]), None)
        if it is None:
            raise base.Refused("this decision does not apply to this document")
        do(it, want, supplier_id=supplier_id)
    return {"resolved": resolved, "still_open": document_open_items(conn, document_id), "requeue_file_id": requeue}


def grouped_open(conn, limit: int = 500) -> list[dict]:
    """The Review list: one row per document (items without a document stay one row each)."""
    order = {"high": 0, "medium": 1, "low": 2}
    groups: dict = {}
    for it in open_items(conn, limit):
        key = ("doc", it["group_document_id"]) if it.get("group_document_id") else ("item", it["review_id"])
        g = groups.get(key)
        if g is None:
            g = groups[key] = {"key": f"{key[0]}-{key[1]}", "document_id": it.get("group_document_id"),
                               "document_code": (it["document"] or {}).get("document_code"),
                               "file_code": (it["document"] or {}).get("file_code"),
                               "outlet_id": (it["document"] or {}).get("outlet_id") or (it["invoice"] or {}).get("outlet_id"),
                               "supplier": (it["supplier"] or {}).get("name_en") or it.get("supplier_name_printed"),
                               "invoice_number": (it["invoice"] or {}).get("invoice_number"),
                               "total": (it["invoice"] or {}).get("total"), "created_at": it["created_at"],
                               "severity": it["severity"], "blocks_payment": False, "flags": [], "items": []}
        g["items"].append(it["review_id"])
        if it["flag_code"] not in g["flags"]:
            g["flags"].append(it["flag_code"])
        g["blocks_payment"] = g["blocks_payment"] or it["blocks_payment"]
        if order.get(it["severity"], 3) < order.get(g["severity"], 3):
            g["severity"] = it["severity"]
    return sorted(groups.values(), key=lambda g: (order.get(g["severity"], 3), -(len(g["items"]))))


def supplier_added(conn, supplier_id: str, trn: str | None, user_id: int) -> list[int]:
    """The admin registered a supplier: documents waiting for it (SUPPLIER_REQUESTED with the same TRN) get it
    and continue by themselves. Matching is on the TRN the agent read, exactly. Returns the documents moved on."""
    from . import documents, invoices

    moved = []
    t = "".join(ch for ch in (trn or "") if ch.isdigit())
    if len(t) != 15:
        return moved
    cur = conn.cursor()
    for rid, doc_id, inv_id, details in cur.execute(SQL_REQUESTED_OPEN).fetchall():
        d = json.loads(details) if details else {}
        if "".join(ch for ch in (d.get("trn") or "") if ch.isdigit()) != t:
            continue
        r = cur.execute(SQL_INVOICE_OF_DOC, doc_id).fetchone() if doc_id else None
        inv = int(r[0]) if r else inv_id
        if inv is not None:
            cur.execute(SQL_SET_INVOICE_SUPPLIER, supplier_id, inv)
            base.audit(conn, "user", str(user_id), "invoice.supplier_set", entity="invoice", entity_id=str(inv),
                       new={"supplier_id": supplier_id, "how": "supplier registered by the admin"})
        for (other,) in cur.execute(SQL_OPEN_SUPPLIER_ITEMS, doc_id, doc_id).fetchall():
            cur.execute(SQL_RESOLVE, "resolved", user_id, "accept", f"Supplier {supplier_id} registered", other)
        if doc_id is not None:
            st = cur.execute(SQL_DOC_STATUS, doc_id).fetchone()[0]
            if st == "needs_review" and cur.execute(SQL_OPEN_BLOCKING_FOR_DOC, doc_id, doc_id).fetchone()[0] == 0:
                documents.set_document_status(conn, doc_id, "reviewer_fixed", "Supplier registered; all items resolved")
                if r is not None and r[1] == "draft":
                    try:
                        invoices.open_invoice(conn, int(r[0]))
                    except base.Refused:
                        pass
            moved.append(doc_id)
    return moved
