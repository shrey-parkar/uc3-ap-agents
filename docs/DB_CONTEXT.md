# DB_CONTEXT: the 20-table database (release 0.4.0)

Give this file to any person or AI assistant who writes code that touches the database.
The SQL itself is the source of truth: `db/migrations/V001…V009`. If this file and the SQL disagree,
the SQL wins; fix this file.

## Basics

- Azure SQL Database `uc3ap` on server `uc3ap-sql-pzhlfs` (Basic tier, Entra login only, no SQL passwords).
- 20 tables in 7 schemas. Applied migrations are recorded in `dbo.schema_migrations`.
- Money: `DECIMAL(18,2)`, **always positive**. `doc_type`, `line_type` or `source_type` says which way it counts.
- Quantities `DECIMAL(18,3)`, unit prices `DECIMAL(18,4)`, timestamps `DATETIME2(3)` in UTC.
- Text is `NVARCHAR` (Arabic). Text comparisons **ignore case** (so `PackRight` = `Packright`).
- Ids: outlets `outlet-01…06`, suppliers `CR-001…025` (text keys, same as the generated data). Every other
  table uses a `BIGINT` identity. Readable codes are computed: files `F-000001`, documents `D-000001`.
- Statuses: `VARCHAR` with a `CHECK` list. Allowed moves: `data/master/status_machines.json`.
- Agents write only `agent.*` and `audit.*` directly. Everything else goes through the API after checks.
  App identities cannot `UPDATE`/`DELETE` in `audit` or on `workflow.approvals` (append-only).

## Commands

```bash
./scripts/reset-db.sh     # empties the database (asks you to type its name). Generated data only.
./scripts/migrate.sh      # creates the 20 tables, loads seeds, creates identity users. Safe to re-run.
python tools/check_sql.py # offline lint of all migrations and seeds
python tools/build_seed_sql.py   # regenerates db/seed/S001 from data/master/*.json
python tools/gen/build.py        # regenerates documents, labels and db/seed/S002
```

## The 20 tables

| # | Table | One row is | Key rules in the database |
|---|---|---|---|
| 1 | `core.outlets` | an outlet | `outlet_code` unique |
| 2 | `core.users` | a person who logs in (no agents!) | role in staff/accountant/owner/admin; staff need an outlet, others none; active needs a password; unique `(user_id, role)` |
| 3 | `core.settings` | one setting, incl. company name/TRN/IBAN, cash limit, threshold, allow-list | `value_type` in decimal/int/string/bool |
| 4 | `accounting.suppliers` | a supplier (creditor) with its bank details | TRN unique, 15 digits; UAE IBAN format; `terms_reading` needs who/when decided |
| 5 | `accounting.supplier_aliases` | a spelling variant or Arabic name | alias unique across all suppliers, ignoring case |
| 6 | `intake.files` | every file submitted, whatever the gate said | one accepted original per hash; one file per hash per outlet; copies link to the original and have no blob; rejected needs a reason |
| 7 | `intake.documents` | one logical document inside a file | unique `(file_id, segment_no)`; `duplicate_blocked` needs `duplicate_of_document_id` |
| 8 | `accounting.invoices` | a booked invoice, credit note or petty-cash entry | one booking per document; supplier + number + type unique while live; `0 ≤ amount_settled ≤ total`; `paid` means fully settled; `in_batch` ⇔ `in_batch_version_id` set |
| 9 | `accounting.invoice_lines` | an invoice line | unique `(invoice_id, line_no)` |
| 10 | `accounting.statement_lines` | a line of a supplier statement | one opening and one closing line per statement |
| 11 | `accounting.payments` | money actually paid to a supplier | amount > 0; one payment per supplier per batch version |
| 12 | `accounting.allocations` | how much a payment or credit note settled on an invoice | exactly one source; status proposed/applied/cancelled |
| 13 | `stock.goods_received_lines` | one item of a delivery (GRN header repeated) | unique `(grn_number, line_no)`; returns negative, others positive |
| 14 | `workflow.review_items` | something a person must look at (flag, hold, failed bank line) | needs a target; resolved needs who/when/action |
| 15 | `workflow.batch_versions` | one version of a payment run | total ≤ cash limit; one live version; submitted needs a bank-file hash; marked paid only by the owner after download; trigger: approved needs 2 approvals and no reject |
| 16 | `workflow.batch_lines` | a pay / credit_applied / deferred / excluded / difference line | every line has a reason; pay lines need invoice, IBAN, BIC; an invoice paid once per version; difference types = `flags.json` |
| 17 | `workflow.approvals` | one approve or reject decision | accountants only (FK on user + role); tied to the exact bank file; one decision per user; approve slots 1 and 2; reject needs a reason ≥ 15 chars; only while pending |
| 18 | `agent.agent_runs` | one agent run, with its latest checkpoint | agent / trigger / status lists |
| 19 | `agent.agent_calls` | one model call or tool call in a run | tokens, cost, latency, outcome |
| 20 | `audit.audit_events` | one action by a person, agent or system | append-only; `dedupe_key` unique (no duplicate reminder emails) |

## How common jobs map to tables

- **Upload:** insert `intake.files` (gate result). Accepted → blob written → `processing_status = 'queued'`.
- **Invoice Agent:** `agent_runs` row → `documents` rows → `invoices` + `invoice_lines` (status `draft`) →
  flags become `review_items` → document `extracted` / `needs_review` → invoice `open` when allowed.
- **Accountant fixes a field:** update the document/invoice through the API, `audit_events` row with old and new values.
- **Hold:** `review_items` with `blocks_payment = 1`, invoice `on_hold` with `hold_reason`.
- **Payment Agent:** new `batch_versions` row → `batch_lines` (pay, credit, deferred, excluded, difference) →
  chosen invoices `in_batch` with `in_batch_version_id` → credit notes as `allocations` (proposed) →
  files written, `bank_file_sha256` set → `pending_approval`.
- **Approve:** insert `approvals` (slot 1, then slot 2 by the other accountant) → version `approved`.
- **Reject:** insert `approvals` (reject + reason) → version `rejected` → invoices back to `open`,
  proposed allocations `cancelled` → the agent builds a new version (`trigger_kind = 'rejection'`).
- **Mark paid (owner):** `downloaded_at`, then `marked_paid` → followup writes `payments` + `allocations`
  (applied), sets `bank_result` per pay line, updates `amount_settled` and invoice status, then `archived`.
- **Every email:** an `audit_events` row `email.sent` (with `dedupe_key` for reminders).

## Differences from the 40-table design (0.3.1)

Company details moved to `core.settings`; bank accounts, terms notes, aliases merged into suppliers +
aliases; uploads/upload_items/documents/segments became files + documents; ap_documents, petty cash and
credit notes became invoices; credit and payment allocations became allocations; supplier statements
became statement_lines; GRN header + lines became goods_received_lines; review edits and holds became
review_items + audit_events; batches, authors, recon differences and line results became batch_versions
and batch_lines; checkpoints and segment results became agent_runs; model and tool calls became
agent_calls; login attempts and notifications became audit_events. The PDF
`UC3_DB_Design_20_Tables.pdf` has the full reasoning and the 38-row coverage check.

Two deliberate differences from the PDF: outlet and supplier ids stay text (`outlet-01`, `CR-001`) so
all generated data and labels keep working; document categories, document statuses and difference
types keep the names already used in `flags.json` and the labels.
