"""Housekeeping (every follow-up run):
- uploads stuck in 'receiving' longer than the timeout → upload_failed (frees the hash for a new upload)
- files 'queued' with no agent run for 15 minutes → their queue message is sent again (covers a message
  that failed after the blob was saved; at most once per hour per file)
- a payment-run version left in 'preparing' for over an hour with no Payment Agent run in that hour (the agent
  stopped part-way: crash, Ctrl+C, laptop closed) → needs_attention; its invoices are released and the owner can
  press Run now again. Without this, one stopped run blocks every later run.
"""
from __future__ import annotations

import logging
import uuid

log = logging.getLogger(__name__)

SQL_STUCK_RECEIVING = (
    "SELECT f.file_id, f.file_code FROM intake.files f WHERE f.processing_status = 'receiving'"
    " AND f.updated_at < DATEADD(MINUTE, ?, SYSUTCDATETIME())")
SQL_UPLOAD_FAILED = (
    "UPDATE intake.files SET processing_status = 'upload_failed', status_reason = ?, updated_at = SYSUTCDATETIME()"
    " WHERE file_id = ? AND processing_status = 'receiving'")
SQL_QUEUED_WITHOUT_RUN = (
    "SELECT f.file_id, f.file_code, f.outlet_id, f.upload_code, f.sha256, f.blob_path, f.copy_of_file_id"
    " FROM intake.files f WHERE f.processing_status = 'queued' AND f.updated_at < DATEADD(MINUTE, -15, SYSUTCDATETIME())"
    " AND NOT EXISTS (SELECT 1 FROM agent.agent_runs r WHERE r.file_id = f.file_id"
    " AND r.started_at > DATEADD(MINUTE, -60, SYSUTCDATETIME()))"
    " AND NOT EXISTS (SELECT 1 FROM audit.audit_events a WHERE a.entity = 'file' AND a.entity_id = f.file_code"
    " AND a.action = 'intake.requeued' AND a.occurred_at > DATEADD(MINUTE, -60, SYSUTCDATETIME()))")


SQL_STALE_PREPARING = (
    "SELECT v.batch_version_id, v.batch_code, v.version_no FROM workflow.batch_versions v"
    " WHERE v.status = 'preparing' AND v.created_at < DATEADD(MINUTE, ?, SYSUTCDATETIME())"
    " AND NOT EXISTS (SELECT 1 FROM agent.agent_runs r WHERE r.agent = 'payment_agent' AND r.status = 'running'"
    " AND r.started_at > DATEADD(MINUTE, ?, SYSUTCDATETIME()))")
STALE_PREPARING_MIN = 60


def release_stale_runs(conn, minutes: int = STALE_PREPARING_MIN) -> int:
    from uc3common.books import batches

    rows = conn.cursor().execute(SQL_STALE_PREPARING, -abs(minutes), -abs(minutes)).fetchall()
    for vid, code, no in rows:
        batches.needs_attention(conn, int(vid), f"Preparation stopped before it finished (no Payment Agent activity for "
                                                f"{minutes} minutes). Press Run now to prepare it again.")
        conn.commit()
        log.warning("payment run %s v%s was stuck in preparing; released", code, no)
    return len(rows)


def file_message(storage_account: str, f: dict) -> dict:
    from urllib.parse import quote

    return {"id": str(uuid.uuid4()), "eventType": "uc3.FileReceived",
            "data": {"url": f"https://{storage_account}.blob.core.windows.net/documents/{quote(f['blob_path'])}"},
            "uc3": {k: f.get(k) for k in ("file_id", "file_code", "outlet_id", "upload_code", "sha256", "copy_of_file_id")}}


def run(settings, conn, queue_send, receiving_timeout_min: int = 15) -> dict:
    """queue_send(dict) sends one message to the intake queue."""
    from .. import audit

    cur = conn.cursor()
    stuck = cur.execute(SQL_STUCK_RECEIVING, -abs(int(receiving_timeout_min))).fetchall()
    for file_id, code in stuck:
        cur.execute(SQL_UPLOAD_FAILED, "Upload did not finish; upload the file again", file_id)
        audit.event(conn, "followup", "intake.upload_failed", entity="file", entity_id=code, actor_type="system")
    conn.commit()
    cols = None
    requeued = 0
    for row in cur.execute(SQL_QUEUED_WITHOUT_RUN).fetchall():
        cols = cols or [c[0] for c in cur.description]
        f = dict(zip(cols, row))
        if not f.get("blob_path"):
            continue
        try:
            queue_send(file_message(settings.storage_account, f))
            audit.event(conn, "followup", "intake.requeued", entity="file", entity_id=f["file_code"], actor_type="system")
            requeued += 1
        except Exception as exc:
            log.warning("re-queue failed for %s: %s", f["file_code"], type(exc).__name__)
    try:
        released = release_stale_runs(conn)
    except Exception as exc:  # never stop the rest of housekeeping for this
        conn.rollback()
        log.warning("stuck payment-run check failed: %s", type(exc).__name__)
        released = 0
    return {"upload_failed": len(stuck), "requeued": requeued, "stuck_runs_released": released}
