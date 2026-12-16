"""accounting.payments and allocations after mark-paid (close-out by the follow-up job). Owner: P3."""
from __future__ import annotations


def post_version(conn, batch_version_id: int) -> dict:
    """One payment per supplier for succeeded lines, allocations 'applied', amount_settled and invoice
    status updated, failed lines reopened with a PAYMENT_FAILED review item, version → archived.
    Safe to call twice (does nothing the second time). Returns counts."""
    raise NotImplementedError
