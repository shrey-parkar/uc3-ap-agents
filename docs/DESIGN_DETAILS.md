# DESIGN DETAILS: the Phase 1-5 design documents in one file

> Copied from `docs/phase1/`, `docs/phase2/`, `docs/phase3/` and `docs/phase45/` in the repository (release 0.6.0).
> The repository files are the originals; this file is for the Claude Project knowledge. Headings are one level deeper
> than in the originals. Paths mentioned below are repository paths.


---

# Part 1. Phase 1 overview (`docs/phase1/README.md`)

## Phase 1 – Data design

Phase 1 fixes what every table, file and format looks like, before any Azure
resource exists or any document is generated.

### What's in this phase

| # | Subphase | Where it lives | Doc |
| --- | --- | --- | --- |
| 1.1 | Master data: 6 outlets, 25 suppliers, banks, company, unknown supplier, petty-cash merchants | `data/master/*.json`, source in `tools/master_data_source.py` | [01_master_data.md](01_master_data.md) |
| 1.2 | Payment-terms catalogue (ground truth) | `data/master/payment_terms.json` | [02_payment_terms.md](02_payment_terms.md) |
| 1.3 | SQL schemas: 7 schemas, 20 tables (since 0.4.0; was 40) | `db/migrations/V001–V009`, `db/seed/S001` | [03_database.md](03_database.md) |
| 1.4 | Status machines and approval rules | `data/master/status_machines.json` | [04_status_machines.md](04_status_machines.md) |
| 1.5 | Flag catalogue (23 flags, 7 reconciliation difference types) | `data/master/flags.json` | [05_flags.md](05_flags.md) |
| 1.6 | Fixed extraction structure | `schemas/extraction.schema.json` | [06_extraction_schema.md](06_extraction_schema.md) |
| 1.7 | File formats: bank file, Excel imports, approval pack | `tools/bank_file.py`, `data/samples/` | [07_file_formats.md](07_file_formats.md) |
| 1.8 | Mock system APIs and who may call them | — | [08_mock_apis.md](08_mock_apis.md) |
| 1.9 | Ground-truth label format | `schemas/label.schema.json` | [09_labels.md](09_labels.md) |

### Changes from the Phase 0 design

> Written for the 40-table design. Release 0.4.0 keeps these ideas in 20 tables: files + documents,
> credit notes in `accounting.invoices` (positive amounts, `doc_type`), bank details on the supplier
> with old values in `audit_events`. See `docs/DB_CONTEXT.md`.

- **Segments.** One uploaded file can hold several documents (e.g. two invoices in one PDF).
  `intake.documents` now tracks the *file*; `intake.document_segments` tracks each logical
  document inside it. Booking, review and duplicate checks all work on segments.
- **Two status fields.** A file's status (`receiving → received → processing → done`) is separate
  from a segment's business status (`extracted`, `needs_review`, `duplicate_blocked`, ...).
- **Credit notes share the invoice table** (`accounting.ap_documents`, `kind = 'credit_note'`)
  with negative amounts, so balances are simple sums.
- **Bank account history.** Supplier bank details are a history table with one current row;
  a recent change holds payments (fraud control).
- **Approval binding.** Each approval stores the hash of the bank file the approver saw; a changed
  file invalidates it.

### How it was checked

- `tools/check_sql.py`: every T-SQL batch parses; every foreign key points at a table created
  earlier; no trailing commas or unbalanced brackets. **Not yet run on a real Azure SQL
  database** (Phase 3).
- `pytest` (32 tests): IBAN checksums, TRN format and uniqueness, Arabic names, alias
  uniqueness across suppliers, every payment-terms example re-computed, status machines equal to
  the SQL CHECK lists, JSON examples valid against their schemas, bank-file tampering detected.

### Open points for the TPM

- Confirm the payment-terms meanings in `02_payment_terms.md`, especially the two readings of
  "end of month" and the weekend rule (we do not move due dates for weekends).
- Confirm the bank file format is acceptable as "our own design".
- Confirm petty-cash receipts are recorded per outlet and never paid through the bank run.


---

# Part 2. Master data (`docs/phase1/01_master_data.md`)

## 1.1 Master data

All names, TRNs, banks and account numbers are fictional. The source is hand-written in
`tools/master_data_source.py`; `tools/generate_master_data.py` adds TRNs and IBANs from a fixed
seed (20261213), so the output is identical every time.

### Company

**Al Bahar Restaurants Group LLC** (مجموعة مطاعم البحر ذ.م.م), UAE, currency AED, VAT 5%.
Its IBAN is the **debit account** in every bank file.

### Outlets (6)

| outlet_id | Code | Name | Emirate | Petty-cash float (AED) |
| --- | --- | --- | --- | --- |
| outlet-01 | MAR | Al Bahar – Dubai Marina | Dubai | 3,000 |
| outlet-02 | DTN | Al Bahar – Downtown | Dubai | 3,000 |
| outlet-03 | MLL | Al Bahar – City Mall | Dubai | 2,500 |
| outlet-04 | AUH | Al Bahar – Abu Dhabi Corniche | Abu Dhabi | 3,000 |
| outlet-05 | JBR | Al Bahar – JBR Walk | Dubai | 2,500 |
| outlet-06 | SHJ | Al Bahar – Sharjah Al Majaz | Sharjah | 2,000 |

### Suppliers (25 creditors)

Each has: `creditor_id`, English and Arabic legal names, 2–5 aliases (spelling variants and a
short Arabic form for bilingual suppliers), category, 15-digit TRN, payment terms **as text**,
invoice-number prefix, whether its documents are bilingual, and a current bank account (IBAN,
BIC, bank, account name, verified date).

| ID | Supplier | Category | Terms text | Bilingual |
| --- | --- | --- | --- | --- |
| CR-001 | Fresh Farms Vegetables LLC | produce | 30 days from end of month | yes |
| CR-002 | Gulf Meat Trading LLC | meat | Net 30 | yes |
| CR-003 | Blue Ocean Seafood LLC | seafood | 15 days | no |
| CR-004 | Al Noor Dairy Products LLC | dairy | 30 days, end of month | yes |
| CR-005 | Golden Crust Bakery LLC | bakery | 7 days | yes |
| CR-006 | Desert Spring Water LLC | beverages | Net 45 | yes |
| CR-007 | Emirates Dry Foods Trading LLC | dry goods | 60 days | yes |
| CR-008 | Sparkle Clean Supplies LLC | cleaning | 30 days from invoice date | no |
| CR-009 | Al Bayan Gas Distribution LLC | gas | Cash on delivery | yes |
| CR-010 | Pearl Linen & Laundry Services LLC | laundry | End of following month | yes |
| CR-011 | PackRight Packaging LLC | packaging | Net 30 | no |
| CR-012 | CoolTech Kitchen Maintenance LLC | maintenance | 50% advance, balance 30 days after completion | no |
| CR-013 | SafeGuard Pest Control LLC | pest control | Immediate | no |
| CR-014 | Bean Route Coffee Roasters LLC | coffee | 30 days end of month (**ambiguous on purpose**) | no |
| CR-015 | Crystal Ice Factory LLC | ice | 7 days | yes |
| CR-016 | Spice Souk Trading LLC | spices | 45 days from end of month | yes |
| CR-017 | Polar Frozen Foods LLC | frozen | Net 30 | no |
| CR-018 | Uniform House Tailoring LLC | uniforms | 50% advance, balance on delivery | no |
| CR-019 | Green Cycle Waste Management LLC | waste | Net 30 | no |
| CR-020 | Alfa Trading & Supplies LLC | general | Net 30 | yes |
| CR-021 | Sunrise Poultry Farms LLC | poultry | 15 days | yes |
| CR-022 | Oasis Fruits & Juices LLC | fruit | 30 days from end of month | yes |
| CR-023 | Atlas Paper & Disposables LLC | disposables | Net 60 | no |
| CR-024 | Royal Olive Oils Trading LLC | oils | 30 days, end of month | yes |
| CR-025 | Al Fajr Bread Factory LLC | bread | 7 days | yes |

Full records, including TRNs and IBANs, are in `data/master/suppliers.json`.

### Not in the creditor list on purpose

- **Golden Spoon Catering Supplies**: the seeded *unknown supplier*. Its name is close to
  Golden Crust Bakery, so a careless match would be wrong.
- **Petty-cash merchants** (8 small shops, `petty_cash_merchants.json`): grocery, hardware,
  taxi, stationery. They are not creditors; receipts from them are petty cash, recorded per
  outlet and never paid through the bank run. Some have a TRN, most do not.

### Banks

Four fictional banks with 3-digit IBAN bank codes 901–904. UAE IBAN format:
`AE` + 2 check digits + 3-digit bank code + 16-digit account = 23 characters. Every IBAN passes
the ISO 13616 mod-97 check.

### Rules the tests enforce

- 6 outlets, 25 suppliers; unique IDs and outlet codes.
- TRNs are 15 digits and unique across the company, suppliers, unknown supplier and merchants.
- IBANs pass the checksum, are 23 characters, and are unique.
- Arabic names contain only Arabic script and punctuation.
- No name or alias can point to two different suppliers.
- The unknown supplier matches no name or alias.
- Every bilingual supplier has at least one short Arabic alias.

### Users (seeded inactive, no passwords)

| Email | Role | Outlet |
| --- | --- | --- |
| staff.outlet01@uc3-demo.test … staff.outlet06@uc3-demo.test | staff | outlet-01 … outlet-06 |
| accountant.a@uc3-demo.test, accountant.b@uc3-demo.test | accountant | — |
| owner@uc3-demo.test | owner | — |
| admin@uc3-demo.test | admin | — |

In Phase 4 the admin sets each password (stored only as a bcrypt hash) and activates the
account. Replace the `.test` emails with the team's real inboxes then; the email allow-list
setting must be updated to match.


---

# Part 3. Payment terms (`docs/phase1/02_payment_terms.md`)

## 1.2 Payment-terms catalogue

**This catalogue is ground truth, not agent logic.** The Payment Agent's LLM reads each
supplier's `terms_text` and works out due dates itself, calling the generic date tools
(`add_days`, `end_of_month`). The catalogue tells the data generator what due dates to expect
and lets the evaluation measure **due-date accuracy**. Agent code must never import it.

### General rules

- **Base date:** the invoice date printed on the document. "Delivery" and "completion" use the
  goods-received date in the stock system.
- **End of month:** the last calendar day of that month.
- **Weekends and holidays:** due dates are *not* moved. A run pays everything due on or before
  its pay-until date (run date + 7 days by default, setting `payment_pay_until_days`).

### The terms

Worked examples use invoice date **8 Dec 2026**.

| Ref | Phrases | Rule | Example due |
| --- | --- | --- | --- |
| NET_7 | 7 days · Net 7 | invoice date + 7 | 15 Dec 2026 |
| NET_15 | 15 days · Net 15 | + 15 | 23 Dec 2026 |
| NET_30 | Net 30 · 30 days · 30 days from invoice date | + 30 | 7 Jan 2027 |
| NET_45 | Net 45 · 45 days | + 45 | 22 Jan 2027 |
| NET_60 | Net 60 · 60 days | + 60 | 6 Feb 2027 |
| EOM_PLUS_30 | 30 days from end of month · EOM + 30 | end of invoice month, then + 30 | 30 Jan 2027 |
| EOM_PLUS_45 | 45 days from end of month | end of invoice month, then + 45 | 14 Feb 2027 |
| NET_30_THEN_EOM | 30 days, end of month | + 30, then end of that month | 31 Jan 2027 |
| END_OF_NEXT_MONTH | End of following month | end of the month after the invoice month | 31 Jan 2027 |
| COD | Cash on delivery | goods-received date | 8 Dec 2026 (delivered same day) |
| IMMEDIATE | Immediate · Due on receipt | invoice date | 8 Dec 2026 |
| ADVANCE_50_BALANCE_30 | 50% advance, balance 30 days after completion | 50% on the advance invoice date; 50% at completion + 30 | 1 Dec 2026 and 9 Jan 2027 (completed 10 Dec) |
| ADVANCE_50_BALANCE_ON_DELIVERY | 50% advance, balance on delivery | 50% on the advance invoice date; 50% on delivery | 1 Dec 2026 and 12 Dec 2026 |
| AMBIGUOUS_30_EOM | 30 days end of month | **Ambiguous** | Reading A 30 Jan 2027 · Reading B 31 Jan 2027 |

### The ambiguous case (Bean Route Coffee, CR-014)

"30 days end of month" can mean EOM + 30 or + 30 then EOM. The readings differ, so the expected
behaviour is: the agent states both readings, raises **TERMS_AMBIGUOUS**, and leaves the
invoice out of automatic selection. An accountant picks the reading; the decision is saved in
`accounting.creditor_terms_notes` and given to the agent as context in later runs.

For some dates the two readings give the same answer: an invoice dated 15 Mar 2027 is due
30 Apr 2027 either way. The agent should still flag the supplier's terms until a person has
recorded which reading applies, because the next invoice may not be so lucky.

### Edge cases the tests check

- 31 Jan + 30 days lands in March; the end of that month is 31 Mar.
- Leap year: end of February 2028 is the 29th.
- An invoice dated 31 Dec with "End of following month" is due 31 Jan.
- "50% advance" with no completion record yet: the balance is **not due** and is excluded with
  the reason "awaiting completion".


---

# Part 4. Database (pointer) (`docs/phase1/03_database.md`)

## 1.3 Database design (Azure SQL)

**Since release 0.4.0 the database has 20 tables in 7 schemas.** The full description is in
[`docs/DB_CONTEXT.md`](../DB_CONTEXT.md); the SQL is in `db/migrations/V001–V009`, the seeds in
`db/seed/S001–S002`. The reasoning, ER diagram and the 38-row requirement coverage check are in
`UC3_DB_Design_20_Tables.pdf`.

The earlier 40-table design (releases 0.1.0–0.3.1) is in git history.


---

# Part 5. Status machines (`docs/phase1/04_status_machines.md`)

## 1.4 Status machines and approval rules

Generated from `data/master/status_machines.json` (release 0.4.0). `ap-api` refuses any move not
listed here; `tests/test_consistency.py` checks the states match the SQL CHECK lists.

### `intake.files.processing_status`

The FILE's journey. Rejected files, exact re-uploads and cross-outlet copies are 'not_applicable' from the start. Business meaning lives on documents.

States: `receiving`, `queued`, `processing`, `done`, `error`, `upload_failed`, `not_applicable`

| From | To | By | When |
|---|---|---|---|
| `receiving` | `queued` | ap-api | file written to Blob and the queue message sent |
| `receiving` | `upload_failed` | followup (housekeeping) | stuck longer than receiving_timeout_minutes; frees the hash |
| `queued` | `processing` | invoice-agent | job takes the queue message |
| `processing` | `done` | invoice-agent | every document in the file has a final status |
| `processing` | `queued` | invoice-agent | attempt failed; the queue will redeliver (resumes from agent_runs.checkpoint_json) |
| `processing` | `error` | invoice-agent | attempts exhausted or unreadable |
| `error` | `queued` | accountant (retry) | manual retry from the review screen |

### `intake.documents.status`

Outcome of one logical document inside a file.

States: `processing`, `extracted`, `needs_review`, `reviewer_fixed`, `duplicate_blocked`, `not_payable`, `rejected`, `error`

| From | To | By | When |
|---|---|---|---|
| `processing` | `extracted` | invoice-agent | no flags |
| `processing` | `needs_review` | invoice-agent | any blocking flag (a review_items row exists) |
| `processing` | `duplicate_blocked` | invoice-agent | duplicate found (duplicate_of_document_id set) |
| `processing` | `not_payable` | invoice-agent | sales document, statement or other non-payable type |
| `processing` | `error` | invoice-agent | could not be processed |
| `needs_review` | `reviewer_fixed` | accountant | all open review items resolved with fix/accept/map/override |
| `needs_review` | `duplicate_blocked` | accountant | confirms a duplicate |
| `needs_review` | `rejected` | accountant | reject_document |
| `duplicate_blocked` | `reviewer_fixed` | accountant | override_duplicate with reason |
| `error` | `processing` | invoice-agent | retry |

### `accounting.invoices.status`

Invoice, credit note or petty-cash document in the books. Only 'open' or 'partially_paid' can enter a payment run; in_batch_version_id is set exactly while 'in_batch'.

States: `draft`, `open`, `on_hold`, `in_batch`, `partially_paid`, `paid`, `duplicate`, `void`

| From | To | By | When |
|---|---|---|---|
| `draft` | `open` | invoice-agent / accountant | document extracted or reviewer_fixed |
| `draft` | `duplicate` | invoice-agent / accountant | duplicate confirmed |
| `draft` | `void` | accountant | document rejected |
| `open` | `on_hold` | accountant | hold with reason (review_items row, blocks_payment = 1) |
| `on_hold` | `open` | accountant | hold released |
| `open` | `in_batch` | payment-agent | selected in a version (pay line, or credit note proposed) |
| `partially_paid` | `in_batch` | payment-agent | remaining balance selected |
| `in_batch` | `open` | payment-agent / followup | version rejected or invalidated, or bank line failed (nothing settled yet) |
| `in_batch` | `partially_paid` | payment-agent / followup | version rejected/invalidated or line failed, but part was settled earlier |
| `in_batch` | `on_hold` | accountant | hold placed after selection (invalidates the version) |
| `in_batch` | `paid` | followup | owner marked paid and the line succeeded; amount_settled = total |
| `in_batch` | `partially_paid` | followup | only part of the balance was paid (e.g. 50% advance) |
| `open` | `paid` | followup | a credit note fully used by allocations, or a petty-cash entry booked as already paid |

### `workflow.batch_versions.status`

One version of a payment run. Versions are never edited back: a rejection or an invalidating change makes a NEW version. Only one version is live at a time (UX_versions_one_live).

States: `preparing`, `needs_attention`, `pending_approval`, `rejected`, `invalidated`, `approved`, `marked_paid`, `archived`

| From | To | By | When |
|---|---|---|---|
| `preparing` | `pending_approval` | payment-agent | validator passed, files written (bank_file_sha256 set), email sent |
| `preparing` | `needs_attention` | payment-agent | validator still failing after 2 tries |
| `needs_attention` | `invalidated` | payment-agent / owner | replaced by a new version or cancelled |
| `preparing` | `invalidated` | payment-agent | Run now or a change arrived while preparing |
| `pending_approval` | `approved` | accountant | second approve row (slot 2) from a different accountant; trigger checks |
| `pending_approval` | `rejected` | accountant | a reject row with a reason (>= 15 chars); trigger checks |
| `pending_approval` | `invalidated` | payment-agent | owner Run now, a hold, or a bank change on a selected supplier |
| `approved` | `invalidated` | payment-agent | hold or bank change after approval forces a rebuild |
| `approved` | `marked_paid` | owner | after downloading the bank file (downloaded_at set); paid_by_role = owner |
| `marked_paid` | `archived` | followup | payments, allocations and invoice statuses updated; outputs archived |

### Approval rules

1. Two approvals from two different users with role 'accountant' on the same version: UQ_approvals_one_per_user + slots 1 and 2 (UX_approvals_slot) + FK (user_id, user_role) -> core.users(user_id, role) + CK user_role = 'accountant'.
2. Accountants only approve or reject; the Payment Agent prepares every version, so both accountants can always approve.
3. Each decision is tied to the exact bank file: FK (batch_version_id, bank_file_sha256) -> workflow.batch_versions.
4. A rejection needs a reason of at least 15 characters; the version becomes 'rejected' and the agent builds a new version (trigger_kind 'rejection'). Earlier approvals stay as history and do not count for the new version.
5. Approvals can be recorded only while the version is 'pending_approval' (trigger TR_approvals_only_pending).
6. A version can become 'approved' only with two approve rows and no reject row (trigger TR_batch_versions_rules).
7. Only the owner marks paid, only after 'approved' and the bank-file download: FK (marked_paid_by, paid_by_role) + CK paid_by_role = 'owner' + CK downloaded_at + trigger.
8. Approvals are append-only: app identities are denied UPDATE and DELETE on workflow.approvals.
9. No agent has a row in core.users, so no agent can approve, reject, download the bank file or mark paid.


---

# Part 6. Flags (`docs/phase1/05_flags.md`)

## 1.5 Flag catalogue

Every problem anyone or anything detects becomes a **flag**: a row in `workflow.review_items`
with a code, severity, readable reason and the allowed resolutions. A flag never stops other
documents. Machine-readable list: `data/master/flags.json`.

Severity: **high** = money or fraud risk (owner alerted too) · **medium** = blocks payment until
resolved · **low** = informational, still confirmed by a person.

### Invoice Agent flags

| Code | Stage | Severity | Blocks payment | Meaning | Resolutions |
| --- | --- | --- | --- | --- | --- |
| NOT_AP_DOCUMENT | classify | low | no | Not an invoice, credit note, receipt or statement | reject, fix |
| LOW_CONFIDENCE_CLASS | classify | medium | yes | Type identified with confidence ≤ 0.85 | fix, accept |
| WRONG_OUTLET | classify | medium | yes | Addressed to a different outlet than the uploader | fix, accept, reject |
| MULTI_DOCUMENT_PDF | classify | low | no | File split into several documents | accept |
| LOW_CONFIDENCE_FIELD | extract | medium | yes | Any field ≤ 0.85 (fields listed) | fix, accept |
| MISSING_REQUIRED_FIELD | extract | medium | yes | Supplier, number, date or total not found | fix, reject |
| FUTURE_OR_STALE_DATE | extract | medium | yes | Future date, or older than 365 days | fix, accept, reject |
| NON_AED_CURRENCY | extract | medium | yes | Currency is not AED | fix, hold, reject |
| UNKNOWN_SUPPLIER | match | medium | yes | No creditor matches | map, request new supplier, reject |
| SUPPLIER_AMBIGUOUS | match | medium | yes | Two creditors equally likely | map |
| TRN_MISMATCH | match | **high** | yes | Name matches but TRN differs | fix, map, hold |
| BANK_DETAILS_MISMATCH | match | **high** | yes | Printed bank account ≠ master record (fraud signal) | hold, confirm bank details |
| DUPLICATE_BLOCKED | duplicates | **high** | yes | Same document already exists (within PDF / outlet / cross-outlet; may be a re-scan) | confirm, override |
| TOTAL_MISMATCH | recompute | medium | yes | Lines, subtotal and total don't add up | fix, hold, accept |
| VAT_MISMATCH | recompute | medium | yes | VAT is not 5% and no exemption explains it | fix, hold, accept |
| VALIDATOR_DISAGREES | recompute | medium | yes | Independent check differs from the model by > AED 0.01 | fix, retry |
| ERROR_UNREADABLE | read | medium | yes | Document Intelligence could not read it | retry, reject |
| ERROR_RETRIES_EXHAUSTED | any | medium | yes | Failed 3 times; last error attached | retry, reject |

### Payment Agent and validator flags

| Code | Stage | Severity | Blocks payment | Meaning | Resolutions |
| --- | --- | --- | --- | --- | --- |
| TERMS_AMBIGUOUS | due dates | medium | yes | Terms have two readings with different dates | choose reading |
| INVOICED_NOT_RECEIVED | reconcile | medium | yes | No goods-received record for the invoice | hold, accept |
| PRICE_DIFFERENCE | reconcile | medium | yes | Amount differs between books and statement or agreed price | hold, accept, fix |
| STATEMENT_UNKNOWN_PAYMENT | reconcile | low | no | Statement shows a payment we have no record of | accept, hold |
| BANK_RECENTLY_CHANGED | validate batch | **high** | yes | Bank details changed within 14 days, not confirmed | confirm bank details, hold |

### Reconciliation difference types

Written to `workflow.recon_differences` with an explanation and the action taken.

| Type | Meaning | Action in the run |
| --- | --- | --- |
| MISSING_INVOICE | On the statement (and usually in stock), not in our books | Request a copy; not paid this run |
| UNAPPLIED_CREDIT | Credit exists but isn't applied to the balance | Applied in this run |
| PRICE_DIFFERENCE | Same invoice, different amount between views | Pay the undisputed amount or hold |
| RECEIVED_NOT_INVOICED | Goods received, no invoice yet | Nothing paid; listed as expected liability |
| INVOICED_NOT_RECEIVED | Invoice without a delivery record | Held until delivery is confirmed |
| STATEMENT_UNKNOWN_PAYMENT | Statement shows a payment we didn't make | Accountant checks |
| NOT_ON_STATEMENT | We booked an invoice the statement doesn't list | Pay if received; note for supplier |

### Resolution actions

| Action | Effect |
| --- | --- |
| fix_fields | Correct fields and confirm; every change logged old → new |
| map_supplier | Link to an existing creditor (optionally save the name as a new alias) |
| request_new_supplier | Admin creates the creditor; the segment is re-processed |
| confirm_duplicate | Stays blocked |
| override_duplicate | Reason required; becomes payable |
| hold | Not payable, with a reason |
| reject_document | Not ours / not AP; no further action |
| retry | Invoice Agent runs again |
| choose_terms_reading | Saved to `creditor_terms_notes`; the invoice re-enters the next run |
| confirm_bank_details | Owner confirms through a separate channel (e.g. phone call); marks the bank row verified |
| accept | Accept the agent's result as it is |


---

# Part 7. Extraction schema (`docs/phase1/06_extraction_schema.md`)

## 1.6 The fixed extraction structure

Every segment the Invoice Agent reads is mapped into one JSON shape:
`schemas/extraction.schema.json` (JSON Schema 2020-12). Example:
`schemas/examples/extraction_invoice_ff0457.json`.

The model's output must validate against this schema before it is used; invalid output is
retried once, then sent to review.

### Shape

| Part | Fields |
| --- | --- |
| `category` | supplier_invoice · credit_note · petty_cash_receipt · petty_cash_credit · supplier_statement |
| `supplier` | name as printed, Arabic name as printed, TRN (digits only), address, bank IBAN printed on the document (compared with master data, **never used to pay**) |
| `document` | number as printed, normalised number, date, currency, addressed-to (outlet), referenced invoice (credit notes), terms as printed, statement period |
| `amounts` | subtotal, VAT, total; opening and closing balance for statements |
| `lines` | line no, description, quantity, unit, unit price, amount, VAT rate |
| `statement_lines` | statements only: date, type, reference, debit, credit, running balance |
| `field_confidence` | confidence 0–1 per field path, e.g. `document.number`, `amounts.total`, `lines[2].amount` |
| `evidence` | per field, the exact text and page it came from (shown to reviewers) |

### Design choices

- **Money is a string with exactly two decimals** (`"189.00"`). JSON numbers are floats, and
  floats lose cents. The schema rejects `189.0`.
- **Credit notes are negative** in the extraction too, so downstream sums need no special case.
- **Confidence per field.** Starts from Document Intelligence's own field confidence; our
  validation checks lower it (e.g. TRN not 15 digits → 0.5; value the model had to change from
  what was read → capped at 0.8). Any field ≤ 0.85 → `LOW_CONFIDENCE_FIELD`.
- **Required confidences:** the guardrail (Phase 6) requires supplier name, date and total; the schema itself allows an empty map so ground-truth labels can reuse it.
- **Statements** put the closing balance in `amounts.total` and `amounts.subtotal` (VAT 0.00), the opening and closing balances in their own fields, and the rows in `statement_lines`; `lines` is empty.
- **Normalised number** (`FF20260457`) is what duplicate checks and the database guard compare;
  the printed form is kept for people.


---

# Part 8. File formats (`docs/phase1/07_file_formats.md`)

## 1.7 File formats

### Bank bulk-upload file: `UC3-BULK-1` (our own design)

CSV, UTF-8, one header, one line per payment, one trailer. Validator: `tools/bank_file.py`.
Sample: `data/samples/bank_file_example.csv`.

```
H,UC3-BULK-1,<batch_code>,<version>,<debit_iban>,<value_date>,<line_count>,<total_amount>
P,<seq>,<beneficiary_name>,<iban>,<bic>,<amount>,<currency>,<payment_reference>
T,<line_count>,<total_amount>,<sha256 of the H and P lines joined by newlines>
```

| Field | Rule |
| --- | --- |
| debit_iban | the company's account (`accounting.company.iban`) |
| value_date | date the owner intends to pay, YYYY-MM-DD |
| seq | 1, 2, 3 … without gaps |
| beneficiary_name | creditor's English legal name; letters, digits, space, `. & - /` only (max 70) |
| iban, bic | from the creditor master's **current** bank account; never from an invoice |
| amount | positive, exactly 2 decimals |
| currency | AED |
| payment_reference | batch code + invoice numbers; unique within the file (max 140) |
| trailer hash | lets anyone detect a changed file; also stored as `bank_file_sha256` and bound to each approval |

The validator rejects: wrong counts or totals, a changed amount (total and hash mismatch), a bad
IBAN checksum, an IBAN that isn't a current creditor account, a repeated reference, negative or
badly formatted amounts, a missing trailer.

### Accounting-import Excel (one per outlet per month)

`outputs/<outlet>/<yyyy-mm>/AP_IMPORT_<outlet>_<yyyy-mm>.xlsx`, regenerated after each document.

| Sheet | Columns |
| --- | --- |
| `Invoices` | Segment code · Document type · Supplier code · Supplier name · TRN · Invoice no · Invoice date · Line no · Description · Qty · Unit · Unit price · Line amount · VAT rate · VAT · Line total · Document total · Status · Review reason · Source file |
| `Summary` | Count and totals by status and supplier |

Row colours: **yellow** = needs review, **grey** = duplicate blocked (with "duplicate of"),
none = extracted or fixed (fixed rows show "fixed by <user>").

### Petty-cash workbook (one per month)

`outputs/petty-cash/PETTY_CASH_<yyyy-mm>.xlsx`, one tab per outlet (MAR, DTN, MLL, AUH, JBR,
SHJ) plus a `Summary` tab.

| Columns per outlet tab |
| --- |
| Segment code · Date · Merchant · Merchant TRN · Receipt no · Description · Subtotal · VAT · Total (credits negative) · Running balance against float · Status · Review reason |

### Approval pack (per batch version)

`outputs/batches/<batch_code>/v<n>/`

| File | Contents |
| --- | --- |
| `BANK_<batch>_v<n>.csv` | the bank file above |
| `APPROVAL_<batch>_v<n>.pdf` and `.xlsx` | run date, cash limit, total, supplier count; per supplier: invoices paid, credits applied, amount, due dates with the terms reading, reason; deferred and excluded lists with reasons; open flags; reviewer fixes made this cycle; version history and rejection reasons |
| `SOA/<creditor_id>.pdf` | statement of account per supplier: opening balance, invoices, credits, payments, this run's payment, closing balance, reconciliation differences |
| `RECON_<batch>_v<n>.xlsx` | every difference: supplier, type, amount, books ref, stock ref, statement ref, explanation, action |

The summary email links to the approval screen; it never carries bank details.


---

# Part 9. Mock APIs (`docs/phase1/08_mock_apis.md`)

## 1.8 Mock system APIs

Agents reach the mock accounting and stock systems only through these HTTP APIs (built in
Phase 4). Each caller authenticates with its managed identity; each endpoint has an allow-list
of callers. Anything not listed is refused and logged as `refused` in `audit.events`.

### mock-accounting

| Method and path | Purpose | Allowed callers |
| --- | --- | --- |
| GET `/creditors` | List creditors with aliases, TRN, terms text (no bank details) | invoice-agent, payment-agent, ap-api |
| GET `/creditors/{id}/bank` | Current bank account and `valid_from` | payment-agent, ap-api |
| GET `/creditors/{id}/terms-notes` | People's decisions about this supplier's terms | payment-agent, ap-api |
| POST `/creditors` | Create a creditor | ap-api (admin only) |
| PUT `/creditors/{id}/bank` | Change bank details (new history row; starts the 14-day hold) | ap-api (admin only) |
| GET `/ap-documents?creditor=&number_like=&status=` | Duplicate candidates and open payables | invoice-agent, payment-agent, ap-api |
| POST `/ap-documents` | Book an invoice or credit note (status `draft` or `open` only) | invoice-agent |
| PATCH `/ap-documents/{id}` | Status changes allowed by the status machine | ap-api, payment-agent (`open` ↔ `in_batch` only), followup |
| POST `/petty-cash` | Record a petty-cash entry | invoice-agent |
| GET `/petty-cash?outlet=&date=&total=` | Petty-cash duplicate candidates | invoice-agent |
| POST `/statements` | Record a supplier statement with lines | invoice-agent |
| GET `/statements/latest?creditor=` | Latest statement for reconciliation | payment-agent |
| GET `/payments?creditor=` | Payment history | payment-agent, ap-api |
| POST `/payments` | Record payments after the owner marked a batch paid | followup |
| POST `/credit-allocations` | Propose or apply credit-note use | payment-agent (proposed), followup (applied) |

### mock-stock

| Method and path | Purpose | Allowed callers |
| --- | --- | --- |
| GET `/goods-received?creditor=&from=&to=` | Deliveries for reconciliation and COD/advance due dates | payment-agent, ap-api |
| POST `/goods-received` | Record a delivery | ap-api (seeding and outlet staff in a later extension) |

### Never offered to any agent

Approve or reject a batch · download the bank file · mark paid · change bank details ·
delete anything. These exist only in `ap-api`, only for named human roles.


---

# Part 10. Labels (ground truth) (`docs/phase1/09_labels.md`)

## 1.9 Ground-truth labels

The Phase 2 generator writes one label file next to every generated file:
`schemas/label.schema.json`. Example: `schemas/examples/label_rescan_photo.json` (a phone photo of
an invoice that another outlet uploaded as a PDF). **Agents never read labels.** The evaluation
harness (Phase 10) compares agent results with them.

### What a label records

| Part | Used for |
| --- | --- |
| `file_name`, `sha256`, `outlet_id` | Linking the label to the uploaded file |
| `split` (`build` / `test`) | 80/20 split; `test` files are never used while building |
| `layout`, `visual` (digital / scanned / phone photo) | Accuracy broken down by layout and quality |
| `intake_expected` | Gate accuracy: accepted, duplicate, rejected (with reason), ignored |
| `segments[]` | Per logical document: pages, category, expected status, expected flags, correct creditor, the correct extraction (same shape as the extraction schema), duplicate-of (file, segment, scope, kind), expected due dates |
| `seeded_problems` | Which planted problem(s) this file carries |

### How each brief metric uses the labels

| Metric | Compared |
| --- | --- |
| Field-level extraction accuracy | `segments[].fields` vs `agent.segment_results.extraction_json`, field by field |
| VAT and total accuracy | `fields.amounts` vs agent's amounts and math verdict |
| Duplicate precision and recall | `duplicate_of` vs `DUPLICATE_BLOCKED` decisions |
| Supplier-match accuracy | `creditor_id` (null = unknown) vs agent's match |
| Due-date accuracy | `expected_due` vs `workflow.batch_lines.due_date` |
| Reconciliation differences found | problem register (Phase 2) vs `workflow.recon_differences` |
| Autonomy rate | segments finished without any human action ÷ all segments |
| Cost per document / batch | `audit.model_calls` + `audit.tool_calls` per segment / per batch version |

### Required seeded problems (from the brief)

cross-outlet duplicate · re-scanned duplicate · total that doesn't add up · supplier name
variant · unknown supplier · unapplied credit note · delivery received but never invoiced.
Phase 2 adds the extra edge cases listed in the schema's `seeded_problems` enum.


---

# Part 11. Phase 2: synthetic test documents (`docs/phase2/README.md`)

## Phase 2 – Synthetic data: how it was generated

The set has **265 files** across the 6 outlet folders. They hold 256 logical documents: 13 files
hold none (12 junk or broken on purpose, plus one same-outlet copy the gate rejects), and two
PDFs hold three documents each. All 7
problems the brief requires are planted twice, once in the build split and once in the held-out
test split. Every file has a ground-truth label.

Regenerate everything with one command; the same seed always produces byte-identical files:

```bash
pip install -r requirements-gen.txt
python tools/gen/build.py          # about 6 seconds
python -m pytest -q                # 52 checks, about 25 seconds
```

### What is in `data/generated/`

| Path | Holds |
| --- | --- |
| `uploads/outlet-01/` … `outlet-06/` | **The flat folders staff upload**, one per outlet. Use them as-is for intake tests and the demo |
| `labels/<outlet>/<file>.json` | Ground truth per file (`schemas/label.schema.json`) |
| `manifest.csv` | One row per file: outlet, split, visual quality, layout, categories, expected statuses, intake result, planted problems, size, SHA-256 |
| `problems.csv` | All 33 planted problems, including the ones with no file (e.g. goods received but never invoiced) |
| `mock_seed/*.json` | History for the mock systems: 222 invoices (Oct–Nov), 73 payments, 369 goods-received notes |
| `di_comparison_sample.txt` | 15 build-split files covering every layout and visual quality, for the Document Intelligence comparison |
| `generation_report.json` | Counts |

The same history is also written as SQL: `db/seed/S002__history.sql` (run after `S001`).

### Counts

| | Count |
| --- | --- |
| Files | 265 (212 build, 53 test = 20%) |
| Supplier invoices | 155 documents, including duplicates and the unknown supplier |
| Credit notes | 12 |
| Petty-cash receipts / refunds | 56 / 9 |
| Supplier statements | 12 |
| Daily sales reports | 12 (not bills; the agent should mark them not payable) |
| Digital PDFs / scanned / phone photos | 177 / 36 / 40 |
| Files the gate must reject or ignore | 12 |

### How it was generated: story first, documents second

Documents are not drawn at random. `tools/gen/story.py` first decides **what happened**, then
`tools/gen/layouts.py` draws documents for it. Because every document comes from one story, the
three views (books, stock, supplier statement) agree everywhere except where a problem is planted
on purpose.

1. **Who buys from whom.** Each outlet uses the 5 core suppliers (produce, bread, poultry, dairy,
   meat) plus 10 others picked at random. Every supplier is used by at least one outlet.
2. **History, 1 Oct – 30 Nov 2026.** 222 invoices with matching goods-received notes. Weekly
   Monday payment runs pay whatever was due, using the ground-truth terms
   (`tools/gen/terms_truth.py`). Result: most October invoices paid, some November ones still
   open. This history exists only in the mock systems (seed SQL), never as files.
3. **December, 1 – 12 Dec 2026.** Deliveries per outlet and supplier (produce and bread 4×, core
   items 2×, others once). Each delivery gets a goods-received note on its date and an invoice.
   Maintenance and uniforms are invoiced first and completed or delivered 4–9 days later.
   Invoice numbers rise with date for each supplier.
4. **Credit notes.** 12 credit notes for part of an earlier delivery, with reasons such as
   damaged, short or expired goods.
5. **Supplier statements**, dated 10 Dec and covering 1 Nov – 10 Dec, for 12 suppliers: opening
   balance, invoices, payments received and credits, with a running balance.
6. **Petty cash and sales.** 9 receipts and 1–2 refunds per outlet from 8 small shops (with VAT
   only where the shop has a TRN), and 2 daily sales reports per outlet.
7. **Problems are planted** (table below), then every file gets a visual treatment and a
   realistic name in the style of that outlet's staff, e.g. `scan_0012.pdf`, `IMG_2231.jpg` or
   `WhatsApp Image 2026-12-08 at 10.14.22.jpeg`.
8. **Split**: 80/20 by *group*, so a duplicate always lands in the same split as its original.
   Each required problem is forced into both splits.

All amounts use exact decimal arithmetic, and VAT is 5% of the taxable subtotal, rounded half
up to the fil.

### The 10 designs

| Layout | Used for | Notable features |
| --- | --- | --- |
| L01 bilingual classic | 4 bilingual suppliers | English + Arabic labels, dd/mm/yyyy dates, bank details, customer TRN printed (a second TRN the agent must not confuse with the supplier's) |
| L02 modern English | 6 suppliers + unknown supplier | Coloured band, "07 Dec 2026", Arabic name under the English one for bilingual suppliers |
| L03 VAT per line | 5 suppliers | Serif, VAT column per line, ISO dates, **no bank details** |
| L04 Arabic first | 5 bilingual suppliers | Arabic-dominant, dates and TRN also in Arabic-Indic digits (٠٧/١٢/٢٠٢٦) |
| L05 credit note | all credit notes | Positive amounts under a "CREDIT NOTE / إشعار دائن" title; the label stores them negative |
| L06 thermal receipt | petty cash | 80 mm monospaced shop receipt, sometimes no number, "05-DEC-26 13:01" |
| L07 refund slip | petty-cash credits | "REFUND", returned in cash |
| L08 statement | supplier statements | Multi-page with running balance |
| L09 sales report | daily Z-reports | Internal document, not a bill |
| L10 plain letter | 5 suppliers | Letter style, no table, amount in words |

Arabic is shaped with `arabic-reshaper` and ordered right to left with `python-bidi`, using the
bundled DejaVu Sans font (licence in `tools/gen/fonts/`).

### Visual quality

| Treatment | How | Share |
| --- | --- | --- |
| Digital | Text-layer PDF straight from the generator | 67% |
| Scanned | Page rendered to grey, tilted ±1.8°, contrast reduced, toner noise and specks, soft blur, saved as an **image-only PDF** (no text layer); one saved as TIFF | 14% |
| Phone photo | Page placed on a coloured desk with perspective distortion, uneven light, JPEG; 2 heavily blurred "low quality" receipts; one iPhone HEIC | 15% |

Resolution is chosen from the page width, so narrow receipts are photographed at a higher DPI.
Every photo is at least 600 px wide; only the deliberately tiny image is under the gate's 500 px
minimum.

### Planted problems

"Both" means one copy in the build split and one in the test split.

| Problem | Required by brief | How it was planted | Where | Expected result |
| --- | --- | --- | --- | --- |
| Cross-outlet duplicate | yes | Identical bytes uploaded by a second outlet | both | Gate accepts it as a cross-outlet copy; agent: `duplicate_blocked` |
| Re-scanned duplicate | yes | Build: scanned PDF of an invoice at the same outlet. Test: phone photo of an invoice at another outlet | both | `duplicate_blocked` (must not be excused as "just a scan") |
| Total does not add up | yes | Printed total = lines + VAT + 9 / 18 / 27 / 90 | both | `needs_review`, TOTAL_MISMATCH |
| Supplier name variant | yes | An alias printed instead of the legal name (2 labelled + about 10% of all invoices) | both | `extracted`, matched to the right creditor |
| Unknown supplier | yes | "Golden Spoon Catering Supplies" (close to Golden Crust Bakery) | both | `needs_review`, UNKNOWN_SUPPLIER |
| Unapplied credit note | yes | Credit note that the supplier's statement already deducts | both | Payment Agent applies it; UNAPPLIED_CREDIT explained |
| Received but never invoiced | yes | Goods-received note on 9 Dec, no invoice anywhere | both | RECEIVED_NOT_INVOICED explained; nothing paid |
| VAT not 5% | | VAT printed at 4%, total consistent with it | both | VAT_MISMATCH |
| Bank details mismatch | | Invoice prints another IBAN than the master record | both | BANK_DETAILS_MISMATCH (high) |
| Wrong outlet | | Addressed to another outlet than the uploader | both | WRONG_OUTLET |
| Arabic-only supplier name | | Only the Arabic name printed | both | Matched through TRN and Arabic name |
| Within-PDF duplicate | | 3-page PDF: invoice A, invoice B, A again | both | A and B extracted; page 3 `duplicate_blocked` |
| Same file twice in one upload | | `x.pdf` and `x (1).pdf` | build | Gate: duplicate |
| Petty-cash duplicate | | Same receipt photographed twice (no invoice number: date + amount + shop) | both | `duplicate_blocked` |
| Invoiced but not received | | Invoice with no goods-received note | both | INVOICED_NOT_RECEIVED, held |
| Price difference | | Invoice unit price above the agreed price; statement and stock show the agreed amount | both | PRICE_DIFFERENCE explained |
| Missing invoice | | On the statement and in stock, never uploaded | both | MISSING_INVOICE explained |
| Ambiguous terms | | All Bean Route Coffee invoices ("30 days end of month") | per file | TERMS_AMBIGUOUS, not auto-paid |
| Ambiguous date | | Every L01/L04 invoice: dd/mm with day ≤ 12 could be read as mm/dd | per file | Read as dd/mm (UAE convention, December context) |
| Low-quality photo | | Heavily blurred receipt | both | `extracted` or `needs_review` both accepted |
| Bad files | | empty, 11 MB, password, damaged, fake PDF (Windows program), blank page, 35 pages, 380 px image, PDF with JavaScript, .docx, Thumbs.db, .DS_Store | mixed | Gate rejects or ignores with the reason code below |
| Accepted unusual formats | | One TIFF scan, one iPhone HEIC photo | — | Accepted (HEIC converted to JPG) |

### Intake reason codes (used by the gate in Phase 5)

`unsupported_type` · `type_mismatch` · `empty_or_too_small` · `too_large` · `damaged` ·
`password_protected` · `page_count` · `blank` · `resolution` · `active_content` · `junk` ·
`duplicate_in_upload` · `already_uploaded`

### Labels

One JSON per file, in the format described in `docs/phase1/09_labels.md`. A few points:

- `fields` is what is **printed**, not what is "right": a total-mismatch invoice's label shows the
  wrong printed total. The flag is the expected reaction.
- Credit notes and refunds are negative in labels even though they are printed positive.
- `acceptable_statuses`: scans and photos may reasonably go to review, so `needs_review` also
  counts as correct for them. **Duplicates never get this allowance.**
- `expected_due` comes from `tools/gen/terms_truth.py`. It is `null` for ambiguous terms and for
  the second half of an advance when the job isn't finished yet.
- Duplicate pairs are symmetric for evaluation: whichever copy the system sees first is the
  "original".

### Document Intelligence comparison (subphase 2.10)

`di_comparison_sample.txt` lists the 15 files. Running them through the Layout and prebuilt models
needs the Azure resource, so the comparison script and results move to **Phase 3**, right after
Document Intelligence is deployed. The decision record (ADR-003) is finalised then.

### Checks (`tests/test_generated_data.py`)

- Volume (250–300), at least 8 document layouts, 6 outlet folders, Arabic text present, enough
  scans and photos.
- Every required problem is in both splits; the split is 17–23% test; duplicates share a split.
- Every label passes the schema and its SHA-256 matches the file.
- Every line, subtotal, VAT and total adds up, except exactly where a mismatch is planted.
- Statement running balances are correct line by line.
- Digital PDFs contain their invoice number in the text layer; scans contain no text.
- Every bad file is bad in exactly the way its label says.
- Cross-outlet copies are byte-identical to their source.
- Every delivered invoice has a goods-received note, except the planted "not received" ones.
- Statement problems are visible in the data, e.g. the missing invoice is on the statement but
  in no file and no history.
- Due dates exist for every payable invoice except ambiguous terms.
- History payments add up; the history SQL is current and passes the SQL lint.
- Two builds produce byte-identical files.

### Limitations

- Layouts are cleaner than real supplier invoices: no logos, stamps, signatures or handwriting.
- Arabic uses one font. Real documents vary more.
- The "scanned" and "photo" effects are simulated; real phone photos have glare and shadows from hands.
- History invoices in the mock accounting system carry totals only, no line items. Reconciliation
  works on totals; line detail lives in stock (agreed prices).
- File bytes can differ if you use different versions of reportlab, PyMuPDF or OpenCV. The labels
  are always rebuilt together with the files, so they stay consistent; pinned versions are in
  `requirements-gen.txt`.


---

# Part 12. Phase 3: Azure infrastructure (`docs/phase3/README.md`)

## Phase 3: Azure infrastructure and the deployment proof

Phase 3 puts every Azure resource in place with code, connects them with managed identities, and
proves each connection the agents will need with a real job. No agent logic yet: the apps and jobs
are small placeholders (`services/`) that Phases 4–6 replace, keeping the same names and images.

How to deploy: [`DEPLOYMENT.md`](DEPLOYMENT.md).

### What is in the repository

| Path | What |
|---|---|
| `infra/main.bicep`, `infra/modules/*.bicep` | every resource except role assignments |
| `infra/main.bicepparam`, `infra/config.env` | names and choices (no secrets) |
| `scripts/*.sh` | preflight, deploy (infra / images / apps), roles, secrets, migrate, admin password, status + proof |
| `services/web` | placeholder page (nginx); Phase 5 swaps in the React app |
| `services/api` | FastAPI with `/health` and `/health/deep` (SQL, Blob, Key Vault) |
| `services/mock` | one image for mock-accounting and mock-stock (`SERVICE_NAME`) |
| `services/worker` | one image for every job: `python -m uc3jobs <invoice-agent│payment-agent│followup│proof>` |
| `services/common/uc3common` | identity, SQL token login, settings, pricing, telemetry |

### Resources

| Resource | Name (prefix `uc3ap`, suffix = 6 characters from the resource group) | Notes |
|---|---|---|
| Managed identities | `uc3ap-id-{web,api,mocks,invoice,payment,followup}` | one per part |
| Log Analytics / App Insights | `uc3ap-law`, `uc3ap-appi` | 30 days, 0.5 GB/day cap |
| Storage | `uc3apst<suffix>` | containers `documents`, `outputs`, `archive`, `di-cache`; queues `new-documents`, `new-documents-poison` |
| Event Grid | `uc3ap-egt-storage` → `documents-to-queue` | BlobCreated in `documents/` only |
| Azure SQL | `uc3ap-sql-<suffix>` / `uc3ap` | Basic 5 DTU, Entra-only login, local backup redundancy |
| Key Vault | `uc3ap-kv-<suffix>` | RBAC mode; one secret `jwt-signing-key` |
| Container registry | `uc3apacr<suffix>` | Basic, admin user off |
| Communication Services | `uc3ap-acs-<suffix>` + `uc3ap-email-<suffix>` | Azure-managed sender domain |
| Container Apps | env `uc3ap-cae`; apps `uc3ap-web`, `uc3ap-api`, `uc3ap-mock-acc`, `uc3ap-mock-stock` (internal); jobs `uc3ap-job-invoice` (queue, max 4), `-payment` (Mon 05:00 UTC), `-followup` (every 15 min), `-proof` (manual) | scale to zero |

### Access plan (`scripts/roles.sh`)

| Identity | Scope | Role |
|---|---|---|
| all six | container registry | AcrPull |
| api | `documents`, `outputs` | Storage Blob Data Contributor |
| api | `archive` | Storage Blob Data Reader |
| api | `new-documents` queue | Storage Queue Data Message Sender |
| api | Key Vault | Key Vault Secrets User |
| invoice | `documents` | Storage Blob Data Reader |
| invoice | `outputs`, `di-cache` | Storage Blob Data Contributor |
| invoice | `new-documents` queue | Storage Queue Data Message Processor |
| invoice | Foundry | Cognitive Services OpenAI User |
| invoice | Document Intelligence | Cognitive Services User |
| payment | `outputs` | Storage Blob Data Contributor |
| payment | Foundry | Cognitive Services OpenAI User |
| payment, followup | Communication Services | Communication and Email Service Owner |
| followup | `outputs` | Storage Blob Data Reader |
| followup | `archive` | Storage Blob Data Contributor |
| each developer in `UC3_DEVELOPERS` | storage account, Foundry, Document Intelligence, Key Vault | Blob Data Contributor, OpenAI User, Cognitive Services User, Key Vault Secrets Officer |

Database access is not an Azure role: `migrate.sh` creates a contained user per identity
(read/write; `UPDATE` and `DELETE` denied on the `audit` schema).

### Decisions made in this phase

- **Role assignments are a separate script**, not Bicep, so a Contributor can deploy everything
  else and an admin can run one reviewable script.
- **Placeholder images on the first deploy**: apps start on Microsoft's public quickstart image,
  so infrastructure does not depend on roles or our images; `deploy.sh apps` switches them over.
- **One worker image** for all jobs and **one mock image** for both mock systems: fewer builds.
- **Image tag = Git commit**, so the running code always matches the repository.
- **Shared-key access on storage stays on** for now: Event Grid's queue delivery uses it. Our apps
  never use keys. Turning it off needs a role for Event Grid's own identity (later phase).
- **Event Grid is optional per run**: deployed only when the provider is registered.

### Moved to later phases

- Document Intelligence 15-sample comparison → Phase 4 (it needs the extraction pipeline to score fields).
- Role for ap-api to start the payment job (owner's "Run now") → Phase 6, with that feature.
- Narrowing database permissions per table → Phase 4.
- A stop/cleanup script → Phase 8 (after the demo).


---

# Part 13. Phases 4-5: API, sign-in, mocks, upload page, intake gate (`docs/phase45/README.md`)

## Phases 4 and 5: sign-in, users, mock systems, upload page, intake gate

### What was built

| Part | Where | What it does |
|---|---|---|
| Sign-in | `services/api/app/security.py`, `routes.py` | bcrypt passwords (12+ characters), lockout after 5 failures for 15 minutes, 8-hour signed sessions (JWT), the same answer for unknown users and wrong passwords, every attempt in `audit.audit_events` |
| Users (admin) | `routes.py`, web page **Users** | set a password (also activates the account), deactivate, unlock |
| Roles | `require(...)` in `security.py` | staff upload for their own outlet only; admin uploads for a chosen outlet; accountants and owner see files, cannot upload; only admin manages users |
| Intake gate | `services/api/app/gate.py` | 14 checks by content, not by file name (table below) |
| Intake | `services/api/app/intake.py` | hash claim, duplicates, blob written once, queue message |
| Mock accounting | `services/mock/` (`/suppliers`, `/suppliers/{id}`, `/suppliers/match`, `/suppliers/by-trn/{trn}`, `/suppliers/{id}/invoices`, `/suppliers/{id}/payments`) | read-only, internal only |
| Mock stock | `services/mock/` (`/grns?supplier_id=&from=&to=`) | GRNs with their lines, internal only |
| Website | `services/web/app/` (React + Vite), served by nginx | Sign in · Upload · Uploaded files · Users · My account. nginx passes `/api/…` to ap-api, so the browser only talks to one address |
| Settings | `db/migrations/V010__phase4_settings.sql` | `login_max_failed`, `login_lock_minutes`, `session_hours` (still 20 tables) |

### The intake gate

| # | Check | Result |
|---|---|---|
| 1 | System file (Thumbs.db, .DS_Store …) | ignored (`junk`) |
| 2 | Empty file | `empty_or_too_small` |
| 3 | Over 10 MB | `too_large` |
| 4 | Content is not PDF / JPEG / PNG / TIFF / HEIC | `unsupported_type`, or `type_mismatch` when the name pretends |
| 5 | PDF cannot be opened | `damaged` |
| 6 | PDF needs a password | `password_protected` |
| 7 | PDF over 30 pages | `page_count` |
| 8 | PDF with JavaScript, launch actions or attachments | `active_content` |
| 9 | PDF with no text and no images | `blank` |
| 10 | Image cannot be decoded | `damaged` |
| 11 | Image side under 500 px | `resolution` |
| 12 | Image over 50 megapixels | `too_large` |
| 13 | Valid but under 2 KB | `empty_or_too_small` |
| 14 | Upload over 500 files or 1 GB | `upload_limit` |

Then duplicates: same outlet already has the bytes → **already uploaded** (row, no blob); another
outlet has them → **copy of another outlet's file** (row, no blob, a queue message so the Invoice
Agent flags it); two outlets at the same moment → the unique index decides, the loser becomes the
copy. iPhone photos (HEIC) are stored as JPEG. Limits come from `core.settings`.

Tested on all 265 generated files: every result matches `data/generated/manifest.csv` (250 accepted,
2 cross-outlet copies, 1 already uploaded, 10 rejected, 2 ignored).

### Where things land

- Blob: `documents/<outlet_id>/<yyyy-mm>/<UPL-code>/<F-code>.<ext>` (original name in the blob's
  metadata and in SQL, never in the path). Written once, never overwritten.
- SQL: one `intake.files` row per file, whatever the result (rejected files too).
- Queue `new-documents`: one message per accepted file and per cross-outlet copy
  (`docs/CONTRACT.md` section 1). Until Phase 6, the placeholder Invoice job reads and logs these
  messages; files stay "Waiting for the Invoice Agent".

### Trying it live (after deploying 0.5.0)

1. Open the website, sign in as `admin@uc3-demo.test` (the password you set with
   `set-admin-password.sh`).
2. **Users** → `staff.outlet01@uc3-demo.test` → **Set password** (12+ characters). Sign out.
3. Sign in as `staff.outlet01@uc3-demo.test` → **Upload** → choose files or a folder (for example a
   few files from `data/generated/uploads/outlet-01/`, plus a .docx to see a rejection) → **Upload**.
4. Each file shows its result. **Uploaded files** lists them.
5. Azure portal → storage account → container `documents` → `outlet-01/<month>/<UPL-code>/`: the
   accepted files are there.
6. Upload the same file again: "Already uploaded". Sign in as outlet 2 staff and upload it: "Copy
   of another outlet's file".
