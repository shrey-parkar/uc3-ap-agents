# 1.3 Database design (Azure SQL)

Eight schemas, 40 tables, in `db/migrations/V001–V009`. Run them in order, then
`db/seed/S001__master_data.sql`.

## Conventions

| Topic | Rule |
| --- | --- |
| Money | `DECIMAL(18,2)`; quantities `DECIMAL(18,3)`; unit prices `DECIMAL(18,4)`. Never floats. |
| Signs | Invoices and petty-cash receipts positive; credit notes and petty-cash credits **negative**. A supplier's balance is a plain sum. |
| Time | `DATETIME2(3)` in **UTC** (`SYSUTCDATETIME()`); the UI shows UAE time (UTC+4). Business dates (invoice date, due date) are `DATE`. |
| IDs | Internal `BIGINT IDENTITY`; readable codes are computed columns: `D-000901` (file), `S-000912` (segment), `UPL-000042` (upload). Master data uses fixed codes (`outlet-01`, `CR-001`). |
| Statuses | `VARCHAR` + `CHECK (status IN (...))`. Allowed moves: [04_status_machines.md](04_status_machines.md). |
| JSON columns | `NVARCHAR(MAX)` with `ISJSON(...) = 1` checks where it matters. |
| Who writes | Agents write only `agent.*` and `audit.*` directly. Everything else goes through `ap-api` or the mock system APIs ([08_mock_apis.md](08_mock_apis.md)). |

## Schemas and tables

### `accounting`: the mock accounting system
| Table | Holds |
| --- | --- |
| `company` | Our company, its TRN and the debit IBAN |
| `outlets` | The 6 outlets |
| `creditors` | The 25 suppliers, TRN, **terms as text** |
| `creditor_aliases` | Spelling variants and Arabic forms (one alias → one creditor, enforced UNIQUE) |
| `creditor_bank_accounts` | Bank details **with history**; exactly one current row per creditor |
| `creditor_terms_notes` | People's decisions about a supplier's terms (e.g. which reading of an ambiguous phrase) |
| `ap_documents` | Booked invoices and credit notes (credit notes negative) |
| `ap_document_lines` | Their lines |
| `credit_allocations` | How credit notes are used: against an invoice or the balance |
| `petty_cash_entries` | Petty-cash receipts and credits per outlet |
| `supplier_statements`, `statement_lines` | Supplier statements read by the Invoice Agent |
| `payments`, `payment_allocations` | Payments made and which documents they settled |

### `stock`: the mock stock system
| Table | Holds |
| --- | --- |
| `goods_received` | One row per delivery (or completed service, or return) per outlet |
| `goods_received_lines` | Items, quantities, agreed unit price |

### `intake`: uploads and files
| Table | Holds |
| --- | --- |
| `uploads` | One row per folder upload |
| `upload_items` | **Every** file in the upload with its result: accepted, duplicate, rejected (reason), ignored |
| `documents` | Each accepted file: hash, outlet, Blob path, file status |
| `document_segments` | Each logical document inside a file, with its category and business status |

### `auth` and `settings`
| Table | Holds |
| --- | --- |
| `auth.users` | 10 named users, role, outlet (staff only), bcrypt hash, lockout fields |
| `auth.login_attempts` | Every login attempt |
| `settings.app_settings` | Cash limit, thresholds, limits, caps, allow-list (all changeable without code) |

### `agent`: the agents' memory
| Table | Holds |
| --- | --- |
| `runs` | One row per agent run: trigger, attempt, outcome, tokens, ₹ cost |
| `checkpoints` | LangGraph state after each node, so a retried run resumes where it stopped |
| `segment_results` | The Invoice Agent's full answer per segment: classification, extraction, supplier match, duplicate decision, maths working, validator result |

### `workflow`: people's work
| Table | Holds |
| --- | --- |
| `review_items` | The review queue: one row per flag, with severity, reason and resolution |
| `review_edits` | Every field a person changed: old → new, who, why |
| `holds` | Invoices held from payment, with reasons |
| `batches` | Payment runs (only one open at a time) |
| `batch_versions` | Each version of a run, its totals, files and file hash |
| `batch_version_authors` | Who prepared or edited each version (blocks them from approving) |
| `batch_lines` | What each version pays, defers or excludes, and why; bank details snapshot |
| `recon_differences` | Every three-way reconciliation difference with its explanation |
| `approvals` | Approve / reject per user per version, with the file hash they saw |
| `payment_line_results` | Owner's per-line result after paying (paid / failed) |
| `notifications` | Every email sent or failed |

### `audit`: append-only trail
| Table | Holds |
| --- | --- |
| `events` | Every login, upload result, review action, approval, mark-paid, email, refusal |
| `model_calls` | Every LLM call: node, deployment, tokens, ₹ cost, latency, outcome |
| `tool_calls` | Every tool call, including Document Intelligence pages and cost |

## Rules the database itself enforces

These are last-line guards; the API checks them first and gives friendly messages.

| Rule | How |
| --- | --- |
| One original per file hash across the group | Filtered UNIQUE index `UX_documents_one_original_per_hash` |
| The same outlet can't hold the same file twice | Filtered UNIQUE index `UX_documents_outlet_hash` |
| A failed upload frees its hash for a retry | Both indexes exclude `status = 'upload_failed'` |
| A cross-outlet copy stores no second file | `CK_documents_copy_has_no_blob` |
| One booking per segment | `UX_ap_one_booking_per_segment`, `UX_petty_one_booking_per_segment` |
| No two live invoices with the same supplier + normalised number | `UX_ap_live_number` (filtered on live statuses) |
| Credit notes are negative, invoices positive | `CK_ap_sign`, `CK_petty_sign` |
| An open (payable) invoice has a known creditor | `CK_ap_open_needs_creditor` |
| One current bank account per creditor; UAE IBAN shape | `UX_bank_one_current`, `CK_bank_iban_ae` |
| Only one open payment batch | `UX_batches_one_open` |
| A version's total never exceeds its cash limit | `CK_versions_total_limit` |
| An invoice is paid at most once per version | `UX_lines_doc_once` |
| A pay line carries bank details and a positive amount | `CK_lines_pay_has_bank` |
| One decision per user per version; rejections need a reason | `UQ_approvals_one_per_user`, `CK_approvals_reject_reason` |
| Staff have an outlet, others don't; active users have a password | `CK_users_outlet`, `CK_users_active_needs_password` |

The two-different-accountants rule, the not-the-preparer rule and the file-hash match are
enforced in `ap-api` (Phase 9), because they span several tables.

## Claim-first intake, step by step

1. `INSERT intake.documents (..., status = 'receiving')`.
   - Fails on `UX_documents_outlet_hash` → same outlet, same file → *already uploaded*.
   - Fails on `UX_documents_one_original_per_hash` → another outlet holds it → insert again with
     `copy_of_doc_id` = the original and no Blob path (a cross-outlet copy), and put a queue
     message for it directly (no Blob event will fire).
2. Write the file to Blob.
3. `UPDATE ... status = 'received'`.
4. A row stuck at `receiving` past `receiving_timeout_minutes` becomes `upload_failed`, freeing
   the hash.

## Who may access what (granted in Phase 3)

| Identity | Access |
| --- | --- |
| `ap-api` | read/write `auth`, `settings`, `intake`, `workflow`; read `accounting`, `stock`, `agent`; insert `audit` |
| `mock-accounting` | read/write `accounting`; insert `audit` |
| `mock-stock` | read/write `stock` |
| `invoice-agent` | read/write `agent`; read `intake`, `settings`; insert `audit`; everything else through APIs |
| `payment-agent` | read/write `agent`; read `settings`; insert `audit`; everything else through APIs |
| `followup` | read/write `intake` (housekeeping only), `workflow.notifications`; insert `audit`; everything else through APIs |

`audit.*` is insert-only for every identity: nobody can edit or delete history.

## Running the scripts locally (optional, before Phase 3)

Install Docker Desktop, then:

```bash
docker run -e "ACCEPT_EULA=Y" -e "MSSQL_SA_PASSWORD=<choose-a-strong-one>" -p 1433:1433 -d mcr.microsoft.com/mssql/server:2022-latest
# create a database, then run each file in order with sqlcmd or Azure Data Studio:
#   db/migrations/V001__schemas.sql ... V009__audit.sql, then db/seed/S001__master_data.sql
```

Keep that password out of the repo. SQL Server 2022 supports everything used here
(filtered indexes, `ISJSON`, computed columns).
