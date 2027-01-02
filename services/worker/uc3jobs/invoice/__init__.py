"""Invoice Agent job: read the queue, process each file, delete the message when done.

`python -m uc3jobs invoice-agent`          one pass over the waiting messages (Azure: started by KEDA)
`python -m uc3jobs invoice-agent --watch`  keep polling every 10 s (laptops, Stage A)

Speed (0.9): up to 3 files are read at the same time; duplicate checks and booking stay one file at a time.
A failed file comes back after 30 s (not 15 min) and resumes after its last finished node.

Retries: a message that fails stays on the queue and comes back after its visibility timeout. After
5 deliveries it is moved to the poison queue and the file is set to error (ERROR_RETRIES_EXHAUSTED).
Resume: when an earlier run of the same file failed after finishing some nodes, the retry continues after the
last finished node (its saved state is in agent.agent_runs.checkpoint_json) instead of starting again.
"""
from __future__ import annotations

import logging
import threading
import types

log = logging.getLogger(__name__)

MAX_DELIVERIES = 5
VISIBILITY_S = 900


def books_namespace():
    from uc3common.books import base, documents, invoices, reviews

    return types.SimpleNamespace(base=base, documents=documents, invoices=invoices, reviews=reviews)


def build_deps(settings, conn, blob, systems=None):
    from .. import readers
    from ..systems import Systems
    from . import excel
    from .agent import Deps

    return Deps(conn=conn, blob=blob, systems=systems or Systems(settings), books=books_namespace(), readers=readers,
                db_settings=readers.settings(conn), suppliers=readers.suppliers(conn), aliases=readers.aliases(conn),
                outlets=readers.outlets(conn), excel=excel.rebuild, serial_lock=_SERIAL)


def handle_copy(settings, conn, event, run_id: int) -> str:
    """A cross-outlet copy: block it as a duplicate of the original's documents (demo scenario 1)."""
    b = books_namespace()
    copy = b.documents.get_file(conn, event.file_id)
    if copy is None:
        return "skip"
    original = b.documents.get_file(conn, copy["copy_of_file_id"]) if copy.get("copy_of_file_id") else None
    if original is None:
        return "skip"
    if original["processing_status"] != "done":
        return "retry_later"   # the original has not been read yet
    if b.documents.documents_for_file(conn, copy["file_id"]):
        return "skip"          # already handled
    with b.base.transaction(conn):
        for d in b.documents.documents_for_file(conn, original["file_id"]):
            doc_id = b.documents.add_document(conn, copy["file_id"], run_id, d["segment_no"], d["page_from"], d["page_to"],
                                              d["category"] or "other")
            reason = (f"Same file as {original['file_code']} uploaded by {original['outlet_id']} "
                      f"(document {d['document_code']}); it is booked there only.")
            b.documents.set_document_status(conn, doc_id, "duplicate_blocked", reason, d["document_id"])
            b.reviews.raise_item(conn, "DUPLICATE_BLOCKED", None, reason, "invoice-agent", document_id=doc_id,
                                 details={"scope": "cross_outlet", "kind": "same_file",
                                          "duplicate_of_document_id": d["document_id"],
                                          "original_outlet_id": original["outlet_id"]})
    return "done"


def handle_message(settings, conn, blob, content: str, deliveries: int = 1, systems=None) -> str:
    """Process one queue message. Returns done | skip | retry_later | stop."""
    from uc3common.books import base, documents, reviews

    from .. import audit, readers
    from ..events import parse_blob_created
    from ..runctx import RunContext
    from .agent import InvoiceAgent

    try:
        event = parse_blob_created(content)
    except ValueError as exc:
        log.warning("unreadable queue message: %s", exc)
        return "skip"
    if event.file_id is None:
        return "skip"
    run_id = audit.start_run(conn, "invoice_agent", "queue", event.file_id)
    if event.event_type == "uc3.CrossOutletCopy":
        outcome = handle_copy(settings, conn, event, run_id)
        audit.finish_run(conn, run_id, "succeeded" if outcome == "done" else "skipped")
        return outcome

    file = documents.get_file(conn, event.file_id)
    if file is None or file["gate_status"] != "accepted" or file["processing_status"] in ("done", "upload_failed",
                                                                                         "receiving", "error"):
        audit.finish_run(conn, run_id, "skipped")
        return "skip"
    db = readers.settings(conn)
    ctx = RunContext(settings, conn, run_id, "invoice_agent", blob=blob)
    resume = readers.resume_point(conn, file["file_id"])
    with base.transaction(conn):
        documents.start_processing(conn, file["file_id"], run_id)
    file = documents.get_file(conn, file["file_id"])
    try:
        state = InvoiceAgent(ctx, build_deps(settings, conn, blob, systems)).process(file, vars(event), resume)
        with base.transaction(conn):
            if state.get("outcome") == "error":
                documents.finish_file(conn, file["file_id"], "error", state.get("reason"))
            else:
                documents.finish_file(conn, file["file_id"], "done",
                                      f"{len(state.get('segments', []))} document(s) processed")
        ctx.finish("succeeded" if state.get("outcome") != "error" else "failed", state.get("reason"))
        return "done"
    except Exception as exc:
        conn.rollback()
        log.exception("invoice agent failed for %s", file.get("file_code"))
        max_attempts = int(db.get("invoice_agent_max_attempts", 3))
        last = deliveries >= MAX_DELIVERIES or int(file.get("attempts") or 0) >= max_attempts
        with base.transaction(conn):
            if last:
                documents.finish_file(conn, file["file_id"], "error", f"Failed {file.get('attempts')} times: "
                                      f"{type(exc).__name__}")
                docs = documents.documents_for_file(conn, file["file_id"])
                doc_id = docs[0]["document_id"] if docs else documents.add_document(
                    conn, file["file_id"], run_id, 1, 1, max(1, int(file.get("page_count") or 1)), "other")
                if (documents.get_document(conn, doc_id) or {}).get("status") == "processing":
                    documents.set_document_status(conn, doc_id, "error", "Processing failed repeatedly")
                reviews.raise_item(conn, "ERROR_RETRIES_EXHAUSTED", None,
                                   f"The Invoice Agent failed {file.get('attempts')} times "
                                   f"({type(exc).__name__}). Retry or reject.", "invoice-agent", document_id=doc_id)
            else:
                documents.finish_file(conn, file["file_id"], "queued", f"Will retry: {type(exc).__name__}")
        ctx.finish("failed", f"{type(exc).__name__}: {str(exc)[:500]}")
        return "skip" if last else "retry_later"


PARALLEL_FILES = 3          # files read at the same time (nodes 1-2); booking stays one file at a time
RETRY_AFTER_S = 30          # a file that failed comes back after 30 s (it resumes after its last finished node)

_SERIAL = threading.Lock()

SQL_STALE = (
    "SELECT DISTINCT i.outlet_id, CONVERT(char(7), i.invoice_date, 126) AS ym, i.doc_type"
    " FROM audit.audit_events a"
    " JOIN workflow.review_items r ON a.entity = 'review_item' AND a.entity_id = CAST(r.review_id AS VARCHAR(60))"
    " JOIN accounting.invoices i ON i.invoice_id = r.invoice_id"
    "   OR i.document_id = r.document_id"
    " WHERE a.occurred_at > ? AND a.action LIKE 'review.%'"
    " UNION"
    " SELECT DISTINCT i.outlet_id, CONVERT(char(7), i.invoice_date, 126), i.doc_type"
    " FROM audit.audit_events a JOIN accounting.invoices i ON a.entity = 'invoice'"
    "   AND a.entity_id = CAST(i.invoice_id AS VARCHAR(60))"
    " WHERE a.occurred_at > ? AND a.action IN ('invoice.fixed', 'invoice.hold', 'invoice.released', 'invoice.supplier_set')")
SQL_LAST_SWEEP = ("SELECT MAX(a.occurred_at) FROM audit.audit_events a WHERE a.action = 'export.rebuilt'"
                  " AND a.actor_id = 'invoice-agent'")


def refresh_exports(settings, conn, blob) -> int:
    """Rebuild the Excel exports touched by people since the last rebuild (Review actions, holds), so a fixed
    row stops showing as 'Needs review' without waiting for the next upload. Returns the files rewritten."""
    from datetime import datetime, timedelta

    from .. import audit
    from . import excel

    since = conn.cursor().execute(SQL_LAST_SWEEP).fetchone()[0] or (datetime.utcnow() - timedelta(days=2))
    rows = conn.cursor().execute(SQL_STALE, since, since).fetchall()
    if not rows:
        return 0
    deps = build_deps(settings, conn, blob)
    by_outlet: dict[str, set] = {}
    petty: set[str] = set()
    for outlet_id, ym, doc_type in rows:
        if not ym:
            continue
        if doc_type in ("petty_cash", "petty_refund"):
            petty.add(ym)
        else:
            by_outlet.setdefault(outlet_id, set()).add(ym)
    written = 0
    for outlet_id, months in by_outlet.items():
        written += len(excel.rebuild(deps, None, outlet_id, sorted(months), []))
    if petty:
        written += len(excel.rebuild(deps, None, next(iter(by_outlet), "all"), [], sorted(petty)))
    audit.event(conn, "invoice-agent", "export.rebuilt", entity="export", entity_id=str(written),
                new={"outlets": sorted(by_outlet), "petty_months": sorted(petty)})
    conn.commit()
    return written


def _one(settings, blob, msg):
    """One queue message on its own SQL connection (threads never share a connection)."""
    from uc3common.sql import connect

    with connect(settings) as conn:
        return handle_message(settings, conn, blob, msg.content, msg.dequeue_count or 1)


def run(settings) -> int:
    """One pass: up to PARALLEL_FILES x 2 messages, read side by side; then refresh stale Excel exports."""
    from concurrent.futures import ThreadPoolExecutor

    from azure.storage.queue import QueueClient
    from uc3common.auth import storage_credential
    from uc3common.sql import connect

    from ..runctx import BlobStore

    cred = storage_credential(settings.storage_account)
    queue = QueueClient(settings.queue_url, settings.queue_name, credential=cred)
    poison = QueueClient(settings.queue_url, f"{settings.queue_name}-poison", credential=cred)
    blob = BlobStore(settings)
    handled = 0
    # Taking only as many messages as can finish well inside the 15-minute visibility timeout means a file is
    # never picked up a second time while it is still being read.
    batch = PARALLEL_FILES * 2   # the SDK refuses max_messages smaller than messages_per_page
    msgs = list(queue.receive_messages(messages_per_page=batch, visibility_timeout=VISIBILITY_S,
                                       max_messages=batch))
    if msgs:
        with ThreadPoolExecutor(max_workers=PARALLEL_FILES) as pool:
            outcomes = list(pool.map(lambda m: _safe_one(settings, blob, m), msgs))
        for msg, outcome in zip(msgs, outcomes):
            log.info("message %s → %s", msg.id, outcome)
            if outcome in ("done", "skip"):
                queue.delete_message(msg)
                handled += 1
            elif (msg.dequeue_count or 1) >= MAX_DELIVERIES:
                poison.send_message(msg.content)
                queue.delete_message(msg)
            elif outcome == "retry_later":
                try:   # come back in 30 s, not 15 min; the retry resumes after the last finished node
                    queue.update_message(msg, pop_receipt=msg.pop_receipt, visibility_timeout=RETRY_AFTER_S)
                except Exception:  # noqa: BLE001 - it still comes back after the normal timeout
                    pass
    try:
        with connect(settings) as conn:
            refresh_exports(settings, conn, blob)
    except Exception:  # noqa: BLE001 - exports are rebuilt on the next pass
        log.exception("refreshing the Excel exports failed")
    log.info("invoice agent pass finished: %d message(s) handled", handled)
    return 0


def _safe_one(settings, blob, msg) -> str:
    try:
        return _one(settings, blob, msg)
    except Exception:  # noqa: BLE001 - e.g. the SQL connection dropped; the message comes back
        log.exception("message %s failed before processing", msg.id)
        return "retry_later"
