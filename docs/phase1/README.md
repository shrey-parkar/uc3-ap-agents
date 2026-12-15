# Phase 1 – Data design

Phase 1 fixes what every table, file and format looks like, before any Azure
resource exists or any document is generated.

## What's in this phase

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

## Changes from the Phase 0 design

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

## How it was checked

- `tools/check_sql.py`: every T-SQL batch parses; every foreign key points at a table created
  earlier; no trailing commas or unbalanced brackets. **Not yet run on a real Azure SQL
  database** (Phase 3).
- `pytest` (32 tests): IBAN checksums, TRN format and uniqueness, Arabic names, alias
  uniqueness across suppliers, every payment-terms example re-computed, status machines equal to
  the SQL CHECK lists, JSON examples valid against their schemas, bank-file tampering detected.

## Open points for the TPM

- Confirm the payment-terms meanings in `02_payment_terms.md`, especially the two readings of
  "end of month" and the weekend rule (we do not move due dates for weekends).
- Confirm the bank file format is acceptable as "our own design".
- Confirm petty-cash receipts are recorded per outlet and never paid through the bank run.
