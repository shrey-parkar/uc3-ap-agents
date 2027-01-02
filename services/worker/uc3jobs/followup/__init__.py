"""Follow-up job (every 15 minutes in Azure; `python -m uc3jobs followup --every 15` on a laptop):
housekeeping (stuck uploads, re-queue) → scheduled payment-run trigger (owner's cycle) → close-out after mark-paid →
next version after a rejection → reminders. Only ONE follow-up job may run at a time across everything
that shares the database (LOCAL_PLAN §3 / rebuild brief §4.5)."""
from __future__ import annotations

import json
import logging

log = logging.getLogger(__name__)


def run(settings) -> int:
    from azure.storage.queue import QueueClient
    from uc3common.auth import storage_credential
    from uc3common.sql import connect

    from .. import audit, readers
    from ..payment import make_sender
    from . import housekeeping, reminders

    cred = storage_credential(settings.storage_account)
    intake_q = QueueClient(settings.queue_url, settings.queue_name, credential=cred)
    pay_q = QueueClient(settings.queue_url, settings.payment_queue_name, credential=cred)
    with connect(settings) as conn:
        run_id = audit.start_run(conn, "followup", "schedule")
        try:
            db = readers.settings(conn)
            hk = housekeeping.run(settings, conn, lambda m: intake_q.send_message(json.dumps(m)),
                                  int(db.get("receiving_timeout_minutes", 15)))
            rm = reminders.run(settings, conn, lambda m: pay_q.send_message(json.dumps(m)), make_sender(settings, conn),
                               cycle=db)
            log.info("follow-up: %s %s", hk, rm)
            audit.finish_run(conn, run_id, "succeeded")
        except Exception as exc:
            conn.rollback()
            log.exception("follow-up failed")
            audit.finish_run(conn, run_id, "failed", error=f"{type(exc).__name__}: {str(exc)[:500]}")
            raise
    return 0
