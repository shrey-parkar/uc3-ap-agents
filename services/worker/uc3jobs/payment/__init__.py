"""Payment Agent job.

Started by a message on the `payment-runs` queue (Azure: KEDA starts the job; laptop: `--watch`):
  {"trigger": "schedule" | "run_now" | "rejection" | "invalidation", "requested_by": <user id or null>}
The weekly message is sent by the follow-up job on Monday 05:00 UTC (09:00 UAE); Run now by ap-api
(owner only); after a rejection the follow-up job asks for the next version.

`python -m uc3jobs payment-agent`         one pass over the queue
`python -m uc3jobs payment-agent --now`   one run straight away (laptop; trigger run_now)
"""
from __future__ import annotations

import json
import logging
import types

log = logging.getLogger(__name__)

RUN_KIND = {"schedule": "schedule", "run_now": "manual", "rejection": "retry", "invalidation": "retry"}


def books_namespace():
    from uc3common.books import base, batches, invoices, reviews

    return types.SimpleNamespace(base=base, batches=batches, invoices=invoices, reviews=reviews)


def make_sender(settings, conn):
    """Send to the allow-listed team inboxes once per dedupe key (audit email.sent)."""
    from .. import audit
    from .. import email as email_mod

    def send(subject: str, text: str, dedupe_key: str, html: str | None = None) -> bool:
        to = settings.email_allow_list
        if not to or not settings.smtp_user:
            log.info("email skipped (no allow-list or SMTP user): %s", subject)
            return False
        try:
            audit.event(conn, "payment-agent", "email.sent", entity="email", entity_id=dedupe_key[:60],
                        new={"subject": subject, "to": len(to)}, dedupe_key=dedupe_key[:120])
        except Exception:  # the dedupe key exists: this email was already sent
            conn.rollback()
            return False
        try:
            email_mod.send(settings, to, subject, text, html=html)
            return True
        except Exception as exc:
            log.warning("email failed: %s", type(exc).__name__)
            audit.event(conn, "payment-agent", "email.failed", outcome="error", entity="email",
                        entity_id=dedupe_key[:60], new={"error": type(exc).__name__})
            return False

    return send


def run_once(settings, trigger: str = "run_now", requested_by: int | None = None, systems=None, blob=None) -> dict:
    from datetime import date

    from uc3common.sql import connect

    from .. import audit, readers
    from ..runctx import BlobStore, RunContext
    from ..systems import Systems
    from . import inputs
    from .agent import PayDeps, PaymentAgent

    with connect(settings) as conn:
        run_id = audit.start_run(conn, "payment_agent", RUN_KIND.get(trigger, "manual"))
        ctx = RunContext(settings, conn, run_id, "payment_agent", blob=blob or BlobStore(settings))
        resume = inputs.resume_state(conn)
        deps = PayDeps(conn=conn, blob=ctx.blob, systems=systems or Systems(settings), books=books_namespace(),
                       inputs=inputs, readers=readers, send_email=make_sender(settings, conn), run_date=date.today())
        try:
            state = PaymentAgent(ctx, deps).run(trigger, requested_by, resume=resume)
        except Exception as exc:
            conn.rollback()
            log.exception("payment agent failed")
            ctx.finish("failed", f"{type(exc).__name__}: {str(exc)[:500]}")
            raise
        ctx.finish("succeeded" if state.get("outcome") in ("pending_approval",) else "skipped", state.get("reason"))
        log.info("payment run: %s", {k: state.get(k) for k in ("outcome", "reason", "batch_version_id", "total")})
        return dict(state)


def run(settings) -> int:
    """One pass over the payment-runs queue (each message = one run)."""
    from azure.storage.queue import QueueClient
    from uc3common.auth import storage_credential

    queue = QueueClient(settings.queue_url, settings.payment_queue_name,
                        credential=storage_credential(settings.storage_account))
    for msg in queue.receive_messages(messages_per_page=4, visibility_timeout=3600, max_messages=4):
        try:
            body = json.loads(msg.content)
        except json.JSONDecodeError:
            queue.delete_message(msg)
            continue
        try:
            run_once(settings, body.get("trigger", "schedule"), body.get("requested_by"))
        finally:
            queue.delete_message(msg)   # one attempt per message; the follow-up job asks again if needed
    return 0
