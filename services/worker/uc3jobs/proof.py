"""The Phase 3 proof: every connection the agents will need, tested the way the agents connect
(managed identities, or service keys in keys mode; SQL always with the identity).

Results go to the log and to outputs/_proof/latest.json (read by scripts/status.sh --prove).
Exit code 0 only if every check passed (a skipped check, e.g. no email address yet, is not a failure).
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from uc3common.pricing import call_cost_inr
from uc3common.settings import Settings

from . import audit

log = logging.getLogger(__name__)
SAMPLE_PDF = Path(__file__).parent / "sample" / "sample_invoice.pdf"


def _describe(value: object) -> str:
    if value is None:
        return "done"
    if isinstance(value, (int, float)):
        return str(value)
    return type(value).__name__


def _step(results: list, name: str, fn) -> object:
    started = time.perf_counter()
    try:
        value = fn()
        if isinstance(value, tuple) and value[0] == "skipped":
            status, detail = "skipped", value[1]
        else:  # always text: a connection object here once stopped the result file being saved
            status, detail = "ok", value if isinstance(value, str) else _describe(value)
    except Exception as exc:
        status, detail, value = "failed", f"{type(exc).__name__}: {str(exc)[:300]}", None
    ms = round((time.perf_counter() - started) * 1000)
    results.append({"step": name, "status": status, "detail": detail, "ms": ms})
    log.info("%-8s %-22s %s (%d ms)", status.upper(), name, detail, ms)
    return value


def run(settings: Settings) -> int:
    from azure.storage.blob import BlobServiceClient
    from azure.storage.queue import QueueClient
    from uc3common import auth
    from uc3common.sql import connect

    from . import ai, email

    invoice_id = os.environ.get("INVOICE_CLIENT_ID") or None
    payment_id = os.environ.get("PAYMENT_CLIENT_ID") or None
    results: list[dict] = []
    started_at = datetime.now(timezone.utc)

    conn = _step(results, "sql: connect", lambda: connect(settings, invoice_id))
    run_id = None
    if conn is not None:
        run_id = _step(results, "sql: start run", lambda: audit.start_run(conn, "invoice_agent", "manual"))
        _step(results, "sql: read master data",
              lambda: f"{conn.cursor().execute('SELECT COUNT(*) FROM accounting.suppliers').fetchone()[0]} suppliers")

    blob_svc = BlobServiceClient(settings.blob_url, credential=auth.storage_credential(settings.storage_account, invoice_id))
    outputs = blob_svc.get_container_client("outputs")

    def blob_roundtrip() -> str:
        payload = f"phase3 proof {started_at.isoformat()}".encode()
        outputs.upload_blob("_proof/hello.txt", payload, overwrite=True)
        assert outputs.download_blob("_proof/hello.txt").readall() == payload
        return "wrote and read outputs/_proof/hello.txt"

    _step(results, "blob: write + read", blob_roundtrip)
    _step(results, "blob: read documents",
          lambda: f"{sum(1 for _ in blob_svc.get_container_client('documents').list_blobs())} files in documents/")

    queue = QueueClient(settings.queue_url, settings.queue_name,
                        credential=auth.storage_credential(settings.storage_account, invoice_id))
    _step(results, "queue: peek", lambda: f"{len(queue.peek_messages(max_messages=5))} message(s) waiting")

    tokens_in = tokens_out = 0
    cost = Decimal("0")
    for deployment in (settings.worker_deployment, settings.reasoner_deployment):
        reply = _step(results, f"model: {deployment}",
                      lambda d=deployment: ai.ask(settings.openai_base_url, d, "Reply with OK", invoice_id))
        if reply is not None:
            c = call_cost_inr(deployment, reply.tokens_in, reply.tokens_cached, reply.tokens_out)
            results[-1]["detail"] = (f"replied {reply.text!r}; {reply.tokens_in} in / {reply.tokens_out} out "
                                     f"tokens; ₹{c}")
            tokens_in += reply.tokens_in
            tokens_out += reply.tokens_out
            cost += c
            if conn is not None and run_id is not None:
                audit.model_call(conn, run_id, "phase3_proof", deployment, reply.tokens_in, reply.tokens_cached,
                                 reply.tokens_out, c, reply.latency_ms)

    di = _step(results, "document intelligence",
               lambda: ai.analyze_read(settings.docint_endpoint, SAMPLE_PDF.read_bytes(), invoice_id))
    if di is not None:
        results[-1]["detail"] = f"prebuilt-read: {di['pages']} page(s), {di['chars']} characters"

    def send_email():
        if not settings.email_allow_list:
            return ("skipped", "EMAIL_ALLOW_LIST is empty: add team addresses to infra/config.env and redeploy")
        op = email.send(settings.acs_endpoint, settings.email_sender, settings.email_allow_list[:1],
                        "UC3 AP Agents: Phase 3 test email",
                        "This is the Phase 3 deployment test. No action needed.",
                        settings.email_allow_list, payment_id)
        return f"sent to 1 allow-listed address (operation {op})"

    _step(results, "email: ACS send", send_email)

    failed = [r for r in results if r["status"] == "failed"]
    summary = {
        "ran_at": started_at.isoformat(),
        "auth_mode": auth.mode(),
        "image_tag": settings.image_tag,
        "passed": not failed,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_inr": str(cost),
        "steps": results,
    }
    if conn is not None and run_id is not None:
        audit.finish_run(conn, run_id, "failed" if failed else "succeeded", tokens_in, tokens_out, cost,
                         di_pages=(di or {}).get("pages", 0),
                         error="; ".join(r["step"] for r in failed) or None)
        conn.close()
    try:
        body = json.dumps(summary, indent=2, ensure_ascii=False, default=str).encode()
        outputs.upload_blob("_proof/latest.json", body, overwrite=True)
        outputs.upload_blob(f"_proof/proof-{started_at:%Y%m%dT%H%M%SZ}.json", body, overwrite=True)
    except Exception as exc:
        log.warning("could not save proof result: %s: %s", type(exc).__name__, str(exc)[:200])
    log.info("PROOF %s: %d step(s) failed", "PASSED" if not failed else "FAILED", len(failed))
    return 1 if failed else 0
