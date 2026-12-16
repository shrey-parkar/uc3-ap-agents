"""workflow.batch_versions and batch_lines. Owner: P3. Bodies in Phase 8."""
from __future__ import annotations


def new_version(conn, batch_code: str, trigger_kind: str, run_date, pay_until, cash_limit,
                requested_by: int | None = None) -> int:
    """Insert a 'preparing' version (version_no = previous + 1). The one-live-version index refuses a second
    live run. Returns batch_version_id."""
    raise NotImplementedError


def add_lines(conn, batch_version_id: int, lines: list[dict]) -> None:
    """pay / credit_applied / deferred / excluded / difference lines, each with a reason; pay lines move
    their invoice open|partially_paid → in_batch (in_batch_version_id set); credits become proposed
    allocations."""
    raise NotImplementedError


def submit(conn, batch_version_id: int, totals: dict, files: dict, bank_file_sha256: str) -> None:
    """preparing → pending_approval with totals, output paths and the bank file hash."""
    raise NotImplementedError


def needs_attention(conn, batch_version_id: int, reason: str) -> None:
    """preparing → needs_attention (validator failed twice)."""
    raise NotImplementedError


def invalidate(conn, batch_version_id: int, reason: str) -> None:
    """Live version → invalidated; its invoices back to open/partially_paid, proposed allocations cancelled."""
    raise NotImplementedError


def current(conn) -> dict | None:
    """The live version (or the latest) with its lines, for the API."""
    raise NotImplementedError
