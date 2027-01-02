"""intake.files progress and intake.documents rows (agent progress, extraction results).

Every function runs inside the caller's `base.transaction(conn)` and never commits itself.
All SQL is in module constants (SQL_*), checked against the table design by tests/test_books_sql.py.
"""
from __future__ import annotations

import json
from decimal import Decimal

from . import base

FILES = "intake.files.processing_status"
DOCS = "intake.documents.status"

SQL_FILE = (
    "SELECT f.file_id, f.file_code, f.outlet_id, f.upload_code, f.uploaded_by, f.original_name, f.mime_type,"
    " f.sha256, f.gate_status, f.copy_of_file_id, f.blob_path, f.page_count, f.processing_status, f.attempts,"
    " f.created_at FROM intake.files f WHERE f.file_id = ?")
SQL_DOCS_FOR_FILE = (
    "SELECT d.document_id, d.document_code, d.file_id, d.segment_no, d.page_from, d.page_to, d.category, d.status,"
    " d.status_reason, d.extraction_json, d.confidences_json, d.min_confidence, d.checks_json,"
    " d.duplicate_of_document_id, d.run_id, d.updated_at FROM intake.documents d WHERE d.file_id = ? ORDER BY d.segment_no")
SQL_DOC = (
    "SELECT d.document_id, d.document_code, d.file_id, d.segment_no, d.page_from, d.page_to, d.category, d.status,"
    " d.status_reason, d.extraction_json, d.confidences_json, d.min_confidence, d.checks_json,"
    " d.duplicate_of_document_id, d.run_id, d.updated_at, f.file_code, f.outlet_id, f.blob_path, f.original_name, f.mime_type"
    " FROM intake.documents d JOIN intake.files f ON f.file_id = d.file_id WHERE d.document_id = ?")
SQL_DOC_BY_CODE = (
    "SELECT d.document_id FROM intake.documents d WHERE d.document_code = ?")
SQL_DOC_FIND = (
    "SELECT d.document_id, d.status FROM intake.documents d WHERE d.file_id = ? AND d.segment_no = ?")
SQL_DOC_INSERT = (
    "INSERT INTO intake.documents (file_id, segment_no, page_from, page_to, category, status, run_id)"
    " OUTPUT INSERTED.document_id VALUES (?, ?, ?, ?, ?, 'processing', ?)")
SQL_DOC_RESTART = (
    "UPDATE intake.documents SET page_from = ?, page_to = ?, category = ?, run_id = ?, updated_at = SYSUTCDATETIME()"
    " WHERE document_id = ?")
SQL_DOC_SAVE = (
    "UPDATE intake.documents SET category = ?, extraction_json = ?, confidences_json = ?, min_confidence = ?,"
    " checks_json = ?, updated_at = SYSUTCDATETIME() WHERE document_id = ?")
SQL_DOC_STATUS_EXTRA = ", status_reason = ?, duplicate_of_document_id = ?, updated_at = SYSUTCDATETIME()"
SQL_FILE_STATUS_EXTRA = ", status_reason = ?, updated_at = SYSUTCDATETIME()"
SQL_FILE_DONE_EXTRA = ", status_reason = ?, processed_at = SYSUTCDATETIME(), updated_at = SYSUTCDATETIME()"
SQL_FILE_START_EXTRA = ", attempts = attempts + 1, status_reason = NULL, updated_at = SYSUTCDATETIME()"


def _row(cur, sql: str, *params) -> dict | None:
    row = cur.execute(sql, *params).fetchone()
    if row is None:
        return None
    return dict(zip([c[0] for c in cur.description], row))


def _rows(cur, sql: str, *params) -> list[dict]:
    rows = cur.execute(sql, *params).fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]


def get_file(conn, file_id: int) -> dict | None:
    return _row(conn.cursor(), SQL_FILE, file_id)


def documents_for_file(conn, file_id: int) -> list[dict]:
    return _rows(conn.cursor(), SQL_DOCS_FOR_FILE, file_id)


def get_document(conn, document_id: int) -> dict | None:
    return _row(conn.cursor(), SQL_DOC, document_id)


def document_id_by_code(conn, document_code: str) -> int | None:
    r = _row(conn.cursor(), SQL_DOC_BY_CODE, document_code)
    return None if r is None else int(r["document_id"])


def start_processing(conn, file_id: int, run_id: int) -> None:
    """files: queued → processing, attempts + 1. A file already 'processing' (a crashed run whose
    queue message came back) stays 'processing' and gets another attempt."""
    base.move_status(conn, "intake.files", "file_id", file_id, FILES, "processing",
                     SQL_FILE_START_EXTRA)


def finish_file(conn, file_id: int, outcome: str, reason: str | None = None) -> None:
    """files: processing → done | queued (retry later) | error."""
    if outcome not in ("done", "queued", "error"):
        raise ValueError("outcome must be done, queued or error")
    extra = SQL_FILE_DONE_EXTRA if outcome == "done" else SQL_FILE_STATUS_EXTRA
    base.move_status(conn, "intake.files", "file_id", file_id, FILES, outcome, extra, ((reason or None) and reason[:400],))


def requeue_file(conn, file_id: int, reason: str) -> None:
    """files: error → queued (a person pressed Retry). The caller sends the queue message."""
    base.move_status(conn, "intake.files", "file_id", file_id, FILES, "queued", SQL_FILE_STATUS_EXTRA, (reason[:400],))


def add_document(conn, file_id: int, run_id: int, segment_no: int, page_from: int, page_to: int,
                 category: str) -> int:
    """New intake.documents row in 'processing'. Safe to repeat: a retried run reuses the row of the same
    segment (an 'error' row is moved back to 'processing'). Returns document_id."""
    cur = conn.cursor()
    found = _row(cur, SQL_DOC_FIND, file_id, segment_no)
    if found:
        doc_id = int(found["document_id"])
        if found["status"] == "error":
            base.move_status(conn, "intake.documents", "document_id", doc_id, DOCS, "processing")
        if found["status"] in ("processing", "error"):
            cur.execute(SQL_DOC_RESTART, page_from, page_to, category, run_id, doc_id)
        return doc_id
    return int(cur.execute(SQL_DOC_INSERT, file_id, segment_no, page_from, page_to, category, run_id).fetchone()[0])


def save_extraction(conn, document_id: int, extraction: dict, confidences: dict, min_confidence,
                    checks: dict, category: str | None = None) -> None:
    """Store the extraction (schemas/extraction.schema.json), the field confidences and the checks with
    their working (VAT, totals, validator results, duplicates)."""
    mc = None if min_confidence is None else Decimal(str(min_confidence)).quantize(Decimal("0.0001"))
    conn.cursor().execute(
        SQL_DOC_SAVE, category or extraction.get("category"),
        json.dumps(extraction, ensure_ascii=False, default=str),
        json.dumps(confidences, ensure_ascii=False, default=str), mc,
        json.dumps(checks, ensure_ascii=False, default=str), document_id)


def set_document_status(conn, document_id: int, new_status: str, reason: str,
                        duplicate_of_document_id: int | None = None) -> str:
    """documents: processing → extracted | needs_review | duplicate_blocked | not_payable | error, and the
    reviewer moves (status_machines.json). Returns the old status."""
    return base.move_status(conn, "intake.documents", "document_id", document_id, DOCS, new_status,
                            SQL_DOC_STATUS_EXTRA, ((reason or "")[:1000] or None, duplicate_of_document_id))
