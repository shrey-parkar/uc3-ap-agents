"""accounting.invoices and invoice_lines. Owner: P2. Bodies in Phase 6."""
from __future__ import annotations


def book(conn, document_id: int, outlet_id: str, supplier_id: str | None, header: dict, lines: list[dict]) -> int:
    """Insert a 'draft' invoice (+ lines) for a document. The unique index blocks a second booking of the
    same document and a second live invoice with the same supplier + number + type. Returns invoice_id."""
    raise NotImplementedError


def open_invoice(conn, invoice_id: int) -> None:
    """draft → open, only when its document is 'extracted' or 'reviewer_fixed'."""
    raise NotImplementedError


def fix_fields(conn, invoice_id: int, user_id: int, changes: dict) -> None:
    """A reviewer's correction: update fields, keep old and new values in audit (invoice.fixed)."""
    raise NotImplementedError


def hold(conn, invoice_id: int, user_id: int, reason: str) -> None:
    """open → on_hold with a reason; also a review item with blocks_payment = 1."""
    raise NotImplementedError


def release(conn, invoice_id: int, user_id: int) -> None:
    """on_hold → open."""
    raise NotImplementedError
