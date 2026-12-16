"""Placeholder versions of the three jobs: prove the trigger, the identity and the database work.

Phase 4 (Invoice Agent) and Phase 6 (Payment Agent, follow-up) replace these.
"""
from __future__ import annotations

import logging

from uc3common.settings import Settings

from . import audit

log = logging.getLogger(__name__)


def invoice_agent(settings: Settings) -> int:
    """Take every waiting message, log which blob it is about, record it, delete it."""
    from azure.storage.queue import QueueClient
    from uc3common.auth import storage_credential
    from uc3common.sql import connect

    from .events import parse_blob_created

    queue = QueueClient(settings.queue_url, settings.queue_name,
                        credential=storage_credential(settings.storage_account))
    handled = rejected = 0
    with connect(settings) as conn:
        run_id = audit.start_run(conn, "invoice_agent", "queue")
        for msg in queue.receive_messages(messages_per_page=16, visibility_timeout=600, max_messages=32):
            try:
                blob = parse_blob_created(msg.content)
                log.info("new blob %s/%s (event %s)", blob.container, blob.blob_path, blob.event_id)
                # Phase 5 placeholder: the file stays 'queued' in intake.files; the real Invoice Agent
                # (Phase 6) processes it, and its housekeeping re-queues files this placeholder saw.
                audit.event(conn, "invoice-agent", "phase5.file_seen", entity="file" if blob.file_code else "blob",
                            entity_id=blob.file_code or blob.blob_path[-60:], new={"event_type": blob.event_type})
                handled += 1
            except ValueError as exc:
                log.warning("unreadable message %s: %s", msg.id, exc)
                audit.event(conn, "invoice-agent", "phase3.bad_message", outcome="error",
                            new={"message_id": msg.id})
                rejected += 1
            queue.delete_message(msg)
        audit.finish_run(conn, run_id, "succeeded")
    log.info("done: %d handled, %d unreadable", handled, rejected)
    return 0


def payment_agent(settings: Settings) -> int:
    from uc3common.sql import connect

    with connect(settings) as conn:
        run_id = audit.start_run(conn, "payment_agent", "schedule")
        audit.event(conn, "payment-agent", "phase3.hello")
        audit.finish_run(conn, run_id, "skipped")
    log.info("payment-agent placeholder ran (Phase 6 builds the real run)")
    return 0


def followup(settings: Settings) -> int:
    from uc3common.sql import connect

    with connect(settings) as conn:
        run_id = audit.start_run(conn, "followup", "schedule")
        audit.finish_run(conn, run_id, "skipped")
    log.info("followup placeholder ran")
    return 0
