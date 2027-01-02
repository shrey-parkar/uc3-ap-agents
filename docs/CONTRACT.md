# CONTRACT: what each part receives and must produce (Phases 6-10)

The agreement between the four tracks in `docs/WORK_PLAN.md`. Build against it. To change it, open a
pull request that changes **this file first**, reviewed by the lead and the affected owner. Tables and
columns: `docs/DB_CONTEXT.md`; status moves: `data/master/status_machines.json`; flag codes and reviewer
actions: `data/master/flags.json`; file layouts: `docs/phase1/07_file_formats.md`.

## 0. Rules for every part

- **Ground rule 2.** Every figure shows its working (`checks_json`, `working_json`, `due_working`) and
  passes the validator code, which recomputes it independently. **One model (gpt-5-mini) since 20 Dec
  2026**; a supplier's terms reading is confirmed once by an accountant (`TERMS_CONFIRM`). Code never
  silently corrects a model; a disagreement becomes a review item.
- **Tools** are in-process Python functions given to the model by function calling (no MCP server).
- **Who writes what.** Agents write `agent.*` directly (`uc3jobs/audit.py`). Everything else
  (documents, invoices, review items, batch versions and lines, approvals, payments, allocations) is
  written **only through `services/common/uc3common/books/`**. The functions and their signatures
  are implemented in 0.7.0 (owners keep them; new functions may be added):

  | Module | Owner | Functions |
  |---|---|---|
  | `base.py` | P1 (done) | `transaction`, `check_move`, `move_status`, `audit`, errors `InvalidMove`, `Refused` |
  | `documents.py` | P2 | `get_file`, `start_processing`, `finish_file`, `requeue_file`, `add_document`, `save_extraction`, `set_document_status` |
  | `invoices.py` | P2 | `book`, `open_invoice`, `mark_duplicate`, `void`, `set_due`, `fix_fields`, `hold`, `release`, `save_statement` |
  | `reviews.py` | P2 | `raise_item`, `open_items`, `get_item`, `items_for_document`, `resolve` (returns `{"item", "requeue_file_id"}`), `close_for_invoice` |
  | `batches.py` | P3 | `live_version`, `new_version`, `add_lines`, `submit`, `needs_attention`, `invalidate`, `release_invoices`, `get_version`, `current` |
  | `approvals.py` | P3 | `approve`, `reject`, `record_download(conn, version_id, owner_user_id, recomputed_sha256)`, `mark_paid` |
  | `payments.py` | P3 | `post_version` |

  Flags added by code (not in flags.json): `MANUAL_HOLD` (an accountant held the invoice),
  `PAYMENT_FAILED` (the bank returned a line; the invoice is open again), `TERMS_CONFIRM` (confirm a
  supplier's terms reading once).

  Callers wrap each business action in `with base.transaction(conn):`. A signature change is a
  contract change (this file first). New functions may be added by the module's owner.
- **Logging.** One `agent.agent_runs` row per run; one `agent.agent_calls` row per model or tool call
  (`uc3jobs/audit.py`: `start_run`, `checkpoint`, `model_call`, `tool_call`, `finish_run`); one
  `audit.audit_events` row per human action and per email (`books.base.audit`, names in §6).
- **Money** is `Decimal` in Python and a string in JSON (`"105.00"`), never `float`.
- **Secrets** never in code, logs, files or chat. Connect only with `uc3common.auth` and `uc3common.sql`.

## 1. Intake → Invoice Agent (built in 0.5.0; P2 consumes it)

**Queue** `new-documents` (laptops: `new-documents-local`), one JSON message per file, always sent by ap-api (no Event Grid since 20 Dec 2026); the follow-up job re-sends it for a file still `queued` with no run after 15 minutes:

```json
{"id": "…", "eventType": "uc3.FileReceived | uc3.CrossOutletCopy",
 "data": {"url": "https://uc3apstpzhlfs.blob.core.windows.net/documents/outlet-01/2026-12/UPL-20261216-ABCDEF/F-000123.pdf"},
 "uc3": {"file_id": 123, "file_code": "F-000123", "outlet_id": "outlet-01", "upload_code": "UPL-…",
         "sha256": "…", "copy_of_file_id": null}}
```
`uc3jobs.events.parse_blob_created` reads both kinds (anything else goes to the poison queue). For `uc3.CrossOutletCopy`, `data.url` is the
**original's** blob and `uc3.file_id` is the copy's row in the other outlet: raise a review item
(`WRONG_OUTLET` or `DUPLICATE_BLOCKED`) instead of booking twice.

**On arrival** `intake.files`: `gate_status = 'accepted'`, `processing_status = 'queued'`, `blob_path`,
`page_count`, `converted_from = 'heic'` for iPhone photos (stored as JPEG).

**The Invoice Agent must** (each step through `books.*`, checkpoint after each):
1. `documents.start_processing` (queued → processing); `audit.start_run(agent='invoice_agent', file_id)`.
2. Read with Document Intelligence (cache by sha256 in `di-cache/`); split into documents
   (`documents.add_document`, one per segment, with category).
3. Extract each document to `schemas/extraction.schema.json`; `documents.save_extraction`.
4. Match the supplier (mock accounting `/suppliers/match`, `/suppliers/by-trn/{trn}`).
5. Checks: VAT and totals recomputed (validator code), duplicates; flags as
   `reviews.raise_item` (codes from flags.json; any field ≤ `confidence_threshold` 0.85 →
   `LOW_CONFIDENCE_FIELD`).
6. Payable documents: `invoices.book` (draft) → `documents.set_document_status` → `invoices.open_invoice`
   when the document is `extracted`.
7. Rebuild the outlet-month accounting Excel and the petty-cash workbook in `outputs/`.
8. `documents.finish_file` (done, or queued for a retry, or error); `audit.finish_run`.

**Housekeeping (P1, follow-up job):** files in `receiving` > 15 min → `upload_failed`; files `queued`
with no run for > 15 min → queue message sent again (covers files the placeholder consumed).

## 2. Review screen (Phase 7): API routes (P4) using `books.reviews` / `books.invoices` (P2)

File: `services/api/app/routes_review.py`. Roles: accountant and owner. Accountants resolve; the owner
reads everything and is the only one who may use `confirm_bank_details`.

| Route | Response / body |
|---|---|
| `GET /review/items?status=open&limit=200` | `[ReviewItem]` |
| `GET /documents/{document_code}` | `DocumentDetail` |
| `GET /files/{file_code}/content` | the stored original, streamed (no public blob URL); staff only for their outlet |
| `POST /review/items/{review_id}/resolve` | body `{"action": "fix_fields|accept|map_supplier|confirm_duplicate|override_duplicate|hold|reject_document|retry|choose_terms_reading|confirm_bank_details", "note": "…", "fields": {"invoice_number": "…", …}, "supplier_id": "CR-001"}` → `ReviewItem` |
| `GET /suppliers` | active suppliers (no bank details), for `map_supplier` |
| `POST /invoices/{invoice_id}/hold` `{"reason"}` / `POST /invoices/{invoice_id}/release` | `{"ok": true}` |

`retry` puts the file back on the intake queue (`requeue_file_id`). A refused action (books `Refused` /
`InvalidMove`) is HTTP 409 with the reason in `detail`.

```json
ReviewItem = {"review_id": 12, "flag_code": "TOTAL_MISMATCH", "severity": "high", "status": "open",
  "reason_text": "Lines add to 1,250.00 + VAT 62.50 = 1,312.50 but the printed total is 1,321.50",
  "blocks_payment": false, "created_at": "2026-12-17T09:12:00", "created_by": "invoice-agent",
  "document": {"document_code": "D-000041", "file_code": "F-000039", "outlet_id": "outlet-02",
               "category": "supplier_invoice", "status": "needs_review", "pages": [1, 1]},
  "invoice": {"invoice_id": 33, "invoice_number": "FF-2026-0457", "total": "1321.50", "status": "draft"},
  "supplier": {"supplier_id": "CR-001", "name_en": "Fresh Farms Vegetables LLC"},
  "allowed_actions": ["fix_fields", "accept", "hold", "reject_document"]}
DocumentDetail = {"document_code": "D-000041", "file_code": "F-000039", "status": "needs_review",
  "extraction": {…schemas/extraction.schema.json…}, "confidences": {"total": 0.97, …},
  "checks": {"vat": {"working": "…", "ok": false}, …}, "review_items": [ReviewItem], "history": [AuditEvent]}
```

## 3. Payment Agent (Phase 8, P3)

**Input:** open / partially paid invoices due by `pay_until`; suppliers (terms text, decided
`terms_reading`, bank details, `bank_effective_from`); GRNs (mock stock `/grns`); statement lines;
settings `cash_limit_aed`, `payment_pay_until_days`, `bank_change_hold_days`.

**Output, one new version per run** (never edit an old one), through `books.batches`:
`new_version` (preparing) → `add_lines` (`pay` with IBAN/BIC copied from the supplier and
`bank_result = 'pending'`, `credit_applied`, `deferred`, `excluded`, one `difference` per reconciliation
difference; every line has a `reason`) → files in `outputs/batches/<batch>/v<n>/` (bank file UC3-BULK-1,
approval pack PDF + XLSX, SOA per supplier, reconciliation XLSX) → `submit` (pending_approval, with
`bank_file_sha256`) or `needs_attention`. Email "batch ready" to the allow-listed accountants
(`audit` `email.sent`). After a rejection or invalidation: build the next version (`trigger_kind`
`rejection` / `invalidation`).

**Start:** one message on queue `payment-runs` (laptops `payment-runs-local`):
`{"trigger": "schedule | run_now | rejection | invalidation", "requested_by": <user id or null>}`.
The follow-up job sends `schedule` on the owner's payment day (Payment settings: weekly on a weekday, or monthly on a day; default Monday) after 05:00 UTC and the next-version messages; ap-api sends
`run_now`. In Azure the payment job is started by KEDA from that queue, one run at a time.

## 3b. Overview (`GET /dashboard`, read-only, every role)

File: `services/api/app/dashboard.py`. Returns one shape per role (staff / accountant / owner / admin); all
numbers are computed from the live tables on each call, in UAE time. Open payables = `doc_type = 'invoice'`
in open / partially_paid / in_batch, at `total - amount_settled`.

## 4. Approval, payment and close (Phase 9): routes (P4) using `books.batches|approvals` (P3)

File: `services/api/app/routes_batches.py`.

| Route | Who | Notes |
|---|---|---|
| `GET /batches/current` | accountant, owner | `BatchVersion` or `null` |
| `GET /batches/{id}` | accountant, owner | `BatchVersion` (also old versions) |
| `GET /batches/{id}/files/{kind}` | accountant, owner | `approval_pack_pdf`, `approval_pack_xlsx`, `recon`, `soa:<supplier_id>`; streamed |
| `POST /batches/{id}/approve` `{"bank_file_sha256"}` | accountant | the hash the person saw; DB checks slot, role, file |
| `POST /batches/{id}/reject` `{"reason"}` (≥ 15 chars) | accountant | |
| `GET /batches/{id}/bank-file` | owner, version `approved` | file validated (`uc3common.bankfile`) and hash recomputed, then `record_download`; header `X-Bank-File-SHA256` |
| `POST /batches/{id}/mark-paid` `{"bank_reference", "value_date", "lines": [{"batch_line_id", "result": "succeeded|failed", "failure_reason"}]}` | owner | after download |
| `POST /batches/run-now` | owner | 409 while a version is live (except `needs_attention`); else a `run_now` message on `payment-runs` |

```json
BatchVersion = {"batch_version_id": 7, "batch_code": "B-2026-W52", "version_no": 2,
  "status": "pending_approval", "run_date": "2026-12-21", "pay_until": "2026-12-28",
  "cash_limit": "150000.00", "total_amount": "149646.60", "supplier_count": 22,
  "bank_file_sha256": "…", "approvals": [{"user": "Accountant A", "decision": "approve", "slot": 1, "at": "…"}],
  "lines": [{"batch_line_id": 101, "line_type": "pay", "supplier_id": "CR-001", "supplier_name": "…",
             "invoice_id": 33, "invoice_number": "FF-2026-0457", "amount": "1321.50", "due_date": "2026-12-31",
             "reason": "Due 31 Dec (30 days from end of November); within the cash limit", "diff_type": null}],
  "files": [{"name": "Approval pack (PDF)", "kind": "approval_pack_pdf"}],
  "history": [{"version_no": 1, "status": "rejected", "reason": "Gulf Meat agreed price is 38.00/kg"}]}
```
**Close-out (P3, follow-up job):** `payments.post_version` after mark-paid; reminders with
`dedupe_key = 'reminder:<kind>:<batch>:v<n>:<date>'`.

## 5. Evaluation (Phase 10)

- **Export (`tools/eval/export.py`, read-only):** files, documents, flags, invoices and the latest
  payment run from SQL into `local/eval/system.json`, keyed by `<outlet_id>|<sha256>` (no keys).
- **Scores (offline, anyone):** `tools/eval/score_invoice.py` (P2) and `score_payment.py` (P3) compare
  a results file with `data/generated/labels/` → metrics of PROJECT_CONTEXT §19.
- **Report (P4):** `tools/eval/report.py` → `local/eval/REPORT.md`; `run_all.py` does all three.
- Build split for tuning; the 53 test files are run **once**, at the end, by the lead.

## 6. Audit action names

`login.ok` · `login.failed` · `login.locked` · `logout` · `password.change` · `user.password_set` ·
`user.activated` · `user.deactivated` · `user.unlocked` · `upload.batch` · `intake.queue_failed` ·
`review.resolved` · `invoice.fixed` · `invoice.hold` · `invoice.released` · `batch.prepared` ·
`approval.recorded` · `batch.rejected` · `bank_file.downloaded` · `batch.marked_paid` ·
`batch.archived` · `email.sent` · `supplier.bank_changed` · `supplier.terms_decided` ·
`batch.run_now` · `intake.requeued` · `intake.upload_failed` · `followup.asked`.
New names: add them here first.

## Added in 0.9.0 (no database change)

| Endpoint | Who | What |
|---|---|---|
| `POST /auth/forgot` `{"email"}` | anyone | emails a 6-digit code (10 min, 5 tries, 3 per hour); same reply for unknown emails; 403 for a deactivated account |
| `POST /auth/reset` `{"email","code","new_password"}` | anyone | sets the password with the code |
| `POST /admin/users` `{"full_name","email","outlet_id","password"}` | admin | new outlet staff user (temporary password) |
| `PUT /admin/users/{id}` `{"full_name"?,"email"?}` | admin | edit name or email |
| `GET /review/documents` | accountant, owner | open review items grouped one row per document |
| `POST /review/documents/{document_id}/resolve` | accountant | `{"decision","note","fields","supplier_id","confirmed":[review_id…]}` settles every item of the document |
| `GET /notifications`, `POST /notifications/read` | all but staff | bell items built from audit events |
| `GET /batches/history?year&month` | accountant, owner | every payment run version in the period |
| `POST /batches/{vid}/request-changes` `{"reason","drop_invoice_ids","add_invoice_ids"}` | accountant | rejects the version and records the changes; the Payment Agent builds the next version |
| `GET /audit`, `GET /audit/export` (`day` / `year`+`week` / `year`+`month` / `year`, `kind=all|people|agents`) | admin, owner | activity, agent runs and cost; Excel download |
| `POST /master/suppliers/{id}/confirm-bank` `{"note"}` | owner | releases payments held after a bank-detail change |

A user whose password was set by the admin (`core.users.password_changed_at` is NULL) gets 403 "Please set your own
password to continue." on every call except `/auth/me`, `/auth/password` and `/auth/logout`.
