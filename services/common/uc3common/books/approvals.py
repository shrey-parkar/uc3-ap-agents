"""workflow.approvals, bank-file download, mark paid. Owner: P3. Bodies in Phase 9.
The database also enforces these rules (V008: FKs, CHECKs, triggers)."""
from __future__ import annotations


def approve(conn, batch_version_id: int, user_id: int, bank_file_sha256: str) -> str:
    """Record an approval in slot 1 or 2; after the second (different accountant) the version becomes
    'approved'. Returns the version status after the call."""
    raise NotImplementedError


def reject(conn, batch_version_id: int, user_id: int, reason: str) -> None:
    """Record a rejection (reason ≥ 15 characters); version → rejected; invoices back; allocations cancelled.
    The Payment Agent then builds a new version (trigger_kind 'rejection')."""
    raise NotImplementedError


def record_download(conn, batch_version_id: int, owner_user_id: int) -> None:
    """Owner downloaded the bank file of an approved version (sets downloaded_by / downloaded_at)."""
    raise NotImplementedError


def mark_paid(conn, batch_version_id: int, owner_user_id: int, bank_reference: str, value_date,
              line_results: list[dict]) -> None:
    """approved → marked_paid with a result per pay line (succeeded / failed + reason)."""
    raise NotImplementedError
