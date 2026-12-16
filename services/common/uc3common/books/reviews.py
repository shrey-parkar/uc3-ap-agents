"""workflow.review_items. Owner: P2. Bodies in Phase 6 (raise) and Phase 7 (resolve)."""
from __future__ import annotations


def raise_item(conn, flag_code: str, severity: str, reason_text: str, created_by: str, *,
               document_id: int | None = None, invoice_id: int | None = None, supplier_id: str | None = None,
               batch_version_id: int | None = None, details: dict | None = None,
               blocks_payment: bool = False) -> int:
    """Open a review item (flag codes and severities: data/master/flags.json). Returns review_id."""
    raise NotImplementedError


def open_items(conn, limit: int = 200) -> list[dict]:
    """Open items for the review queue (newest high severity first), with document/invoice/supplier info."""
    raise NotImplementedError


def resolve(conn, review_id: int, user_id: int, action: str, note: str | None = None,
            fields: dict | None = None) -> None:
    """Apply a resolution action from flags.json resolution_actions; move the document/invoice status as
    the status machines allow; audit review.resolved."""
    raise NotImplementedError
