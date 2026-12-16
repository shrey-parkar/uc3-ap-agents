# CONTRACT: what each part receives and must produce (Phases 6-9)

This is the agreement between the three tracks in `docs/TEAM.md`. Build against it; if it has to
change, change this file first in its own pull request, reviewed by the lead. Names of tables and
columns are in `docs/DB_CONTEXT.md`; status moves in `data/master/status_machines.json`; flag codes
and reviewer actions in `data/master/flags.json`; file layouts in `docs/phase1/07_file_formats.md`.

## 0. Rules for every part

- **Ground rule 2.** Every figure shows its working (`checks_json`, `working_json`, `due_working`),
  is checked by the second model, and passes the validator code. Code never silently corrects a
  model; a disagreement becomes a review item.
- **Who writes what.** Agents write `agent.*` and `audit.*` directly. Everything else (documents,
  invoices, review items, batch versions, allocations, payments) is written **only through the
  shared module `services/common/uc3common/books.py`** (added in Phase 6 by the lead together with
  track 1). Both the API (reviewer and approver actions) and the agents call it, so the status
  machines and money rules are checked in one place. No other code runs INSERT/UPDATE on those tables.
- **Logging.** One `agent.agent_runs` row per run; one `agent.agent_calls` row per model or tool
  call (`uc3jobs/audit.py`: `start_run`, `checkpoint`, `model_call`, `tool_call`, `finish_run`).
  One `audit.audit_events` row per human action and per email (with `dedupe_key` for reminders).
- **Money** is `Decimal`, never `float`; amounts in JSON are strings (`"105.00"`).
- **Secrets** never in code, logs, files or chat. Connect with `uc3common.auth` and `uc3common.sql`.

## 1. Intake → Invoice Agent (built in 0.5.0; Phase 6 consumes it)

**Queue** `new-documents`. One message per file, JSON, either an Event Grid `BlobCreated` event or
a message from ap-api in the same shape:

```json
{"id": "…", "eventType": "uc3.FileReceived | uc3.CrossOutletCopy | Microsoft.Storage.BlobCreated",
 "data": {"url": "https://<account>.blob.core.windows.net/documents/outlet-01/2026-12/UPL-20261216-ABCDEF/F-000123.pdf"},
 "uc3": {"file_id": 123, "file_code": "F-000123", "outlet_id": "outlet-01", "upload_code": "UPL-…",
         "sha256": "…", "copy_of_file_id": null}}
```
`uc3jobs.events.parse_blob_created` already reads all three. For `uc3.CrossOutletCopy`, `data.url` is the
**original's** blob; the copy row (`uc3.file_id`) belongs to the other outlet: raise a review item
(flag `WRONG_OUTLET` or `DUPLICATE_BLOCKED`, see flags.json) instead of booking it twice.

**intake.files** on arrival: `gate_status = 'accepted'`, `processing_status = 'queued'`, `blob_path`
set, `page_count` set, `converted_from = 'heic'` for iPhone photos (stored as JPEG).

**The Invoice Agent must:**
1. Move the file `queued → processing` (attempts + 1); start a run with `file_id`.
2. Split the file into documents (segments) and insert one `intake.documents` row each
   (`segment_no`, pages, `category`, `run_id`).
3. Extract each document to `schemas/extraction.schema.json`; store `extraction_json`,
   `confidences_json`, `min_confidence`, `checks_json`.
4. Match the supplier (mock-accounting `/suppliers/match`, `/suppliers/by-trn/{trn}`).
5. Raise flags as `workflow.review_items` (codes from flags.json, `severity`, `reason_text`).
   Any field at or below `confidence_threshold` (0.85) → `LOW_CONFIDENCE_FIELD`.
6. Book payable documents as `accounting.invoices` + `invoice_lines` (`draft`, then `open` when
   the document is `extracted` or `reviewer_fixed`).
7. Rebuild the outlet's monthly Excel and the petty-cash workbook (07_file_formats.md) in `outputs/`.
8. Move the file to `done` (or back to `queued` on a retryable failure, or `error`).
9. Checkpoint after each step (`audit.checkpoint`) so a redelivered message resumes, never re-books
   (`UX_invoices_one_per_document` stops a second booking anyway).

**Housekeeping (follow-up job, Phase 6):** files stuck in `receiving` > 15 min → `upload_failed`;
files `queued` with no run for > 15 min → send the queue message again (also covers files the
0.5.0 placeholder job already consumed).

## 2. Review (Phase 7) — API routes to add (track 1 with the lead)

| Route | Who | Does |
|---|---|---|
| `GET /review/items?status=open` | accountant, owner | open review items with document, invoice, supplier |
| `GET /documents/{code}` | accountant, owner | extraction, confidences, checks, flags, file info |
| `GET /files/{code}/content` | accountant, owner, uploader's outlet | streams the stored original (no public blob URLs) |
| `POST /review/items/{id}/resolve` | accountant | `{action, fields?, note}`; `action` from flags.json `resolution_actions`; field edits keep old/new in `audit_events` |
| `POST /invoices/{id}/hold` / `release` | accountant | hold with reason (a review item with `blocks_payment = 1`) |

Screen: a queue of open items; one item shows the page image next to the extracted fields, the
flag's reason and the allowed actions.

## 3. Payment Agent (Phase 8)

**Input:** open / partially-paid invoices due by `pay_until`; suppliers (terms text, decided
`terms_reading`, bank details and `bank_effective_from`); GRNs (mock-stock `/grns`); statement
lines; settings (`cash_limit_aed`, `payment_pay_until_days`, `bank_change_hold_days`).

**Output, one new version per run** (never edit an old one):
- `workflow.batch_versions` (`preparing` → `pending_approval` or `needs_attention`), `cash_limit`
  copied from settings, `total_amount ≤ cash_limit`.
- `workflow.batch_lines`: `pay` (invoice, amount, IBAN/BIC copied from the supplier,
  `bank_result = 'pending'`), `credit_applied`, `deferred`, `excluded`, and one `difference` line
  per reconciliation difference (`diff_type` from flags.json). Every line has a `reason`.
- Chosen invoices `open → in_batch` with `in_batch_version_id`; credit notes as
  `accounting.allocations` with `status = 'proposed'`.
- Files in `outputs/batches/<batch>/v<n>/`: bank file (UC3-BULK-1), approval pack (PDF + Excel),
  SOA per supplier, reconciliation Excel; `bank_file_sha256` stored on the version.
- Email "batch ready" to the allow-listed accountants (audit `email.sent`).

## 4. Approval, payment and close (Phase 9) — API routes to add (track 2 with the lead)

| Route | Who | Database rule that also guards it |
|---|---|---|
| `GET /batches/current` | accountant, owner | — |
| `POST /batches/{id}/approve` `{bank_file_sha256}` | accountant | FK on (user, role) and (version, file hash); slots 1 and 2; one decision per user |
| `POST /batches/{id}/reject` `{reason ≥ 15 chars}` | accountant | CHECK on reason; trigger |
| `GET /batches/{id}/bank-file` | owner, only when `approved` | sets `downloaded_by/at` |
| `POST /batches/{id}/mark-paid` `{bank_reference, value_date, lines: [{line_id, result}]}` | owner | FK + CHECK owner, trigger needs 2 approvals and the download |
| `POST /batches/run-now` | owner | one live version (unique index) |

After a rejection the Payment Agent builds a new version (`trigger_kind = 'rejection'`), proposed
allocations of the old one become `cancelled`, its invoices go back to `open`.
**Follow-up after mark-paid:** one `accounting.payments` row per supplier, allocations `applied`,
`amount_settled` and invoice status updated, failed lines reopened (`PAYMENT_FAILED` review item),
outputs copied to `archive/`, version `archived`. Reminders (approve / pay) once a day with
`dedupe_key = 'reminder:<kind>:<batch>:v<n>:<date>'`.

## 5. Audit action names

`login.ok` · `login.failed` · `login.locked` · `logout` · `password.change` · `user.password_set` ·
`user.activated` · `user.deactivated` · `user.unlocked` · `upload.batch` · `intake.queue_failed` ·
`review.resolved` · `invoice.fixed` · `invoice.hold` · `invoice.released` · `batch.prepared` ·
`approval.recorded` · `batch.rejected` · `bank_file.downloaded` · `batch.marked_paid` ·
`batch.archived` · `email.sent` · `supplier.bank_changed` · `supplier.terms_decided`.
New names: add them here first.
