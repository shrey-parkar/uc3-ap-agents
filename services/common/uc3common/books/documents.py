"""intake.files progress and intake.documents rows. Owner: P2. Signatures agreed in docs/CONTRACT.md;
implement the bodies in Phase 6 (they raise NotImplementedError until then)."""
from __future__ import annotations


def start_processing(conn, file_id: int, run_id: int) -> None:
    """files: queued → processing, attempts + 1."""
    raise NotImplementedError


def finish_file(conn, file_id: int, outcome: str, reason: str | None = None) -> None:
    """files: processing → done | queued (retry) | error."""
    raise NotImplementedError


def add_document(conn, file_id: int, run_id: int, segment_no: int, page_from: int, page_to: int,
                 category: str) -> int:
    """New intake.documents row in 'processing'. Returns document_id."""
    raise NotImplementedError


def save_extraction(conn, document_id: int, extraction: dict, confidences: dict, min_confidence,
                    checks: dict) -> None:
    """Store extraction_json, confidences_json, min_confidence, checks_json (schemas/extraction.schema.json)."""
    raise NotImplementedError


def set_document_status(conn, document_id: int, new_status: str, reason: str,
                        duplicate_of_document_id: int | None = None) -> None:
    """documents: processing → extracted | needs_review | duplicate_blocked | not_payable | error …"""
    raise NotImplementedError
