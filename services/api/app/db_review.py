"""The API's adapter to the books layer (review, invoices, batches). Routes call this; tests replace it
(get_books dependency). Business writes happen only inside uc3common.books."""
from __future__ import annotations

import json
from typing import Iterator

from fastapi import Depends

from .db import Repo, get_repo

SQL_FILE_BY_CODE = (
    "SELECT f.file_id, f.file_code, f.outlet_id, f.blob_path, f.mime_type, f.original_name, f.gate_status,"
    " f.copy_of_file_id FROM intake.files f WHERE f.file_code = ?")
SQL_DOC_ID_BY_CODE = "SELECT d.document_id FROM intake.documents d WHERE d.document_code = ?"
SQL_HISTORY = (
    "SELECT a.occurred_at, a.actor_type, a.actor_id, a.action, a.outcome, a.new_json FROM audit.audit_events a"
    " WHERE (a.entity = 'invoice' AND a.entity_id = ?) OR (a.entity = 'review_item' AND a.entity_id IN"
    " (SELECT CAST(r.review_id AS VARCHAR(60)) FROM workflow.review_items r WHERE r.document_id = ?))"
    " ORDER BY a.occurred_at")
SQL_SUPPLIERS = "SELECT s.supplier_id, s.name_en, s.name_ar, s.terms_text, s.terms_reading FROM accounting.suppliers s WHERE s.is_active = 1 ORDER BY s.name_en"
SQL_VERSION_USERS = "SELECT u.user_id, u.full_name, u.role FROM core.users u WHERE u.user_id = ?"


def _rows(conn, sql: str, *params) -> list[dict]:
    cur = conn.cursor()
    rows = cur.execute(sql, *params).fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]


class Books:
    def __init__(self, conn) -> None:
        self.conn = conn

    # ---------------------------------------------------------------- review
    def open_items(self, limit: int) -> list[dict]:
        from uc3common.books import reviews

        return reviews.open_items(self.conn, limit)

    def item(self, review_id: int) -> dict | None:
        from uc3common.books import reviews

        return reviews.get_item(self.conn, review_id)

    def resolve(self, review_id: int, user_id: int, action: str, note, fields, supplier_id) -> dict:
        from uc3common.books import base, reviews

        with base.transaction(self.conn):
            return reviews.resolve(self.conn, review_id, user_id, action, note, fields, supplier_id)

    def grouped(self, limit: int) -> list[dict]:
        from uc3common.books import reviews

        return reviews.grouped_open(self.conn, limit)

    def resolve_document(self, document_id: int, user_id: int, role: str, decision: str, note, fields,
                         supplier_id, confirmed) -> dict:
        from uc3common.books import base, reviews

        with base.transaction(self.conn):
            return reviews.resolve_document(self.conn, document_id, user_id, decision, note, fields, supplier_id,
                                            role, confirmed)

    def document_detail(self, document_code: str) -> dict | None:
        from uc3common.books import documents, invoices, reviews

        rows = _rows(self.conn, SQL_DOC_ID_BY_CODE, document_code)
        if not rows:
            return None
        doc = documents.get_document(self.conn, int(rows[0]["document_id"]))
        inv = invoices.invoice_for_document(self.conn, doc["document_id"])
        invoice = invoices.get_invoice(self.conn, inv["invoice_id"]) if inv else None
        items = reviews.items_for_document(self.conn, doc["document_id"])
        history = _rows(self.conn, SQL_HISTORY, str(invoice["invoice_id"]) if invoice else "-", doc["document_id"])
        return {"document_code": doc["document_code"], "file_code": doc["file_code"], "outlet_id": doc["outlet_id"],
                "status": doc["status"], "status_reason": doc["status_reason"], "category": doc["category"],
                "pages": [doc["page_from"], doc["page_to"]], "original_name": doc["original_name"],
                "extraction": json.loads(doc["extraction_json"]) if doc.get("extraction_json") else None,
                "confidences": json.loads(doc["confidences_json"]) if doc.get("confidences_json") else {},
                "checks": json.loads(doc["checks_json"]) if doc.get("checks_json") else {},
                "invoice": _plain(invoice), "review_items": items, "history": history,
                "form": review_form(doc, invoice, items, threshold=float(_setting(self.conn, "confidence_threshold", 0.85)))}

    def file_by_code(self, file_code: str) -> dict | None:
        rows = _rows(self.conn, SQL_FILE_BY_CODE, file_code)
        return rows[0] if rows else None

    def suppliers(self) -> list[dict]:
        return _rows(self.conn, SQL_SUPPLIERS)

    def hold(self, invoice_id: int, user_id: int, reason: str) -> None:
        from uc3common.books import base, invoices

        with base.transaction(self.conn):
            invoices.hold(self.conn, invoice_id, user_id, reason)

    def release(self, invoice_id: int, user_id: int) -> None:
        from uc3common.books import base, invoices

        with base.transaction(self.conn):
            invoices.release(self.conn, invoice_id, user_id)

    def requeue(self, file_id: int) -> dict | None:
        from uc3common.books import documents

        return documents.get_file(self.conn, file_id)

    # ---------------------------------------------------------------- batches
    def current_batch(self) -> dict | None:
        from uc3common.books import batches

        return _plain(batches.current(self.conn))

    def batch(self, batch_version_id: int) -> dict | None:
        from uc3common.books import batches

        return _plain(batches.get_version(self.conn, batch_version_id))

    def live_batch(self) -> dict | None:
        from uc3common.books import batches

        return batches.live_version(self.conn)

    def approve(self, vid: int, user_id: int, sha: str) -> str:
        from uc3common.books import approvals, base

        with base.transaction(self.conn):
            return approvals.approve(self.conn, vid, user_id, sha)

    def reject(self, vid: int, user_id: int, reason: str) -> None:
        from uc3common.books import approvals, base

        with base.transaction(self.conn):
            approvals.reject(self.conn, vid, user_id, reason)

    def record_download(self, vid: int, user_id: int, sha: str) -> None:
        from uc3common.books import approvals, base

        with base.transaction(self.conn):
            approvals.record_download(self.conn, vid, user_id, sha)

    def mark_paid(self, vid: int, user_id: int, bank_reference: str, value_date, lines: list[dict]) -> None:
        from uc3common.books import approvals, base

        with base.transaction(self.conn):
            approvals.mark_paid(self.conn, vid, user_id, bank_reference, value_date, lines)


def _plain(value):
    """Decimals and dates to JSON-friendly values."""
    from datetime import date, datetime
    from decimal import Decimal

    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return None
    return value


def get_books(repo: Repo = Depends(get_repo)) -> Iterator[Books]:
    yield Books(repo.conn)


def _setting(conn, key: str, default):
    rows = _rows(conn, "SELECT value FROM core.settings WHERE setting_key = ?", key)
    try:
        return type(default)(rows[0]["value"]) if rows else default
    except (TypeError, ValueError):
        return default


# Review form: which invoice fields each flag is about (they are shown first and highlighted).
FLAG_FIELDS = {
    "TOTAL_MISMATCH": ["subtotal", "vat_amount", "total"], "VAT_MISMATCH": ["vat_amount", "total"],
    "VALIDATOR_DISAGREES": ["subtotal", "vat_amount", "total"], "FUTURE_OR_STALE_DATE": ["invoice_date"],
    "NON_AED_CURRENCY": ["currency"], "DUPLICATE_BLOCKED": ["invoice_number", "invoice_date", "total"],
    "PRICE_DIFFERENCE": ["total"], "LOW_CONFIDENCE_CLASS": ["doc_type"], "NOT_AP_DOCUMENT": ["doc_type"],
}
CONF_KEY = {"invoice_number": "document.number", "invoice_date": "document.date", "subtotal": "amounts.subtotal",
            "vat_amount": "amounts.vat", "total": "amounts.total"}
DETAIL_FIELD = {"document.number": "invoice_number", "document.date": "invoice_date", "amounts.subtotal": "subtotal",
                "amounts.vat": "vat_amount", "amounts.total": "total", "document.currency": "currency"}
FORM_FIELDS = [("invoice_number", "Invoice number", "text"), ("invoice_date", "Invoice date", "date"),
               ("due_date", "Due date", "date"), ("subtotal", "Subtotal (AED)", "money"),
               ("vat_amount", "VAT (AED)", "money"), ("total", "Total (AED)", "money"),
               ("currency", "Currency", "text"), ("doc_type", "Document type", "choice")]


def review_form(doc: dict, invoice: dict | None, items: list[dict], threshold: float = 0.85) -> dict:
    """The Resolve form, pre-filled: a field the agent read with confidence at or above the threshold is filled
    in (still editable); a field it was unsure about is left empty, with what it read shown as a hint.
    Fields linked to an open issue come first and are marked."""
    if invoice is None:
        return {"fields": [], "flagged": []}
    conf = json.loads(doc["confidences_json"]) if doc.get("confidences_json") else {}
    flagged: list[str] = []
    for it in items:
        if it["status"] != "open":
            continue
        for f in FLAG_FIELDS.get(it["flag_code"], []):
            if f not in flagged:
                flagged.append(f)
        for k in ((it.get("details") or {}).get("fields") or []):
            f = DETAIL_FIELD.get(k)
            if f and f not in flagged:
                flagged.append(f)
    out = []
    for key, label, kind in FORM_FIELDS:
        raw = invoice.get(key)
        value = raw.isoformat() if hasattr(raw, "isoformat") else (None if raw is None else str(raw))
        c = conf.get(CONF_KEY.get(key, ""), None)
        sure = c is None or float(c) >= threshold
        out.append({"key": key, "label": label, "kind": kind, "value": value if sure else "",
                    "agent_read": value, "confidence": None if c is None else round(float(c), 2),
                    "low_confidence": not sure, "flagged": key in flagged})
    out.sort(key=lambda f: (not f["flagged"], not f["low_confidence"]))
    return {"fields": out, "flagged": flagged, "threshold": threshold}
