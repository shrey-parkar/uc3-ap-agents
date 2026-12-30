# Changes

## 0.9.0 (27 Dec 2026): fixes from the test log, review and payment changes, accounts, notifications, styling

No database table or column changes. Optional data-only script: tools/local/staff_names.sql (Arabic demo names).

Agents
- Invoice Agent: format slips in the model's answer ("" for VAT rate, quantity or unit price; "9 kg" as a
  quantity; "5%"; commas in amounts; a missing working block) are repaired by code before the schema check.
  Code never fills a value the model did not give. A line with no VAT rate uses the standard rate.
- Invoice Agent: up to 3 files at once, and the segments of one file read in parallel (up to 4). Supplier matching
  and duplicate checks still run one at a time. Same nodes, same checks, same retry counts. A throttled file is
  retried after 30 seconds instead of 15 minutes. New calc_many tool: several sums in one model call.
- Supplier matching uses TRN and name. Same TRN with a different business name -> SUPPLIER_NAME_MISMATCH.
  A document addressed to another company -> NOT_ADDRESSED_TO_COMPANY.
- Payment Agent: nothing to pay -> no version and no bank file (it used to fail bank-file validation); the
  accountants get an email and a notification. A failed check on one supplier now holds only the invoices that
  failed, not the whole supplier. Request changes (leave out / add lines with a reason) builds a new version.
- Excel exports are rebuilt after review decisions, not only after new files.

Review and payments
- Review: one row per document with all its issues; one Resolve form, pre-filled with the fields the agent read
  confidently (unsure fields empty, marked "check this"). "Link to existing supplier" removed; Unknown supplier
  -> Reject (kept on record) or Ask admin to add supplier (continues by itself when a supplier with that TRN is
  added). Hold works on draft invoices.
- Payment Runs: "Excluded payments" tab; credit notes shown under Payments; approval wording without numbers;
  Request changes. New Payment History page with year and month filters.

Accounts
- First sign-in after the admin sets a password: the user must choose their own password.
- Forgot password: 6-digit code by email, valid 10 minutes, 5 tries, 3 codes per hour; stored only as a keyed hash.
- Deactivated accounts get their own message (only after the correct password) and no Forgot password link.
- Admin: New user (outlet staff only), Edit, Remove (= deactivate). Admin can add and edit suppliers, including
  bank details; the owner is notified (bell and email) and payments stay on hold until the owner confirms
  (at most 14 days).

Website
- Al Bahar branding, notifications bell and toasts, initials avatar with name and outlet or role, sign-out icon
  points outward, Audit Trail page (day/week/month/year, agent costs, Excel download) for admin and owner,
  simpler Overviews per role, Upload History, professional wording.

Files and email
- Excel: title rows, capitalised headers with units, borders, colours, legends, outlet details on each
  petty-cash sheet, one date format (23-Dec-2026), review rows highlighted with an English reason.
- PDF approval sheet and statements of account restyled. Every email is HTML with a plain-text copy.

Hotfix (27 Dec): the Invoice Agent asked the queue for max 6 messages with pages of 8, which the Azure SDK
refuses, so every pass failed. Fixed, with a test that enforces the SDK rule.
Hotfix 2 (27 Dec): statements of account failed 4 times on the answer format (no subtotal or VAT printed,
"15,555.63" running balances, empty evidence entries). The answer may now say "not printed" (null) for
subtotal, VAT, total, debit and credit; balances lose their commas; empty evidence and confidence entries are
dropped. An invoice without a total is still flagged for review (MISSING_REQUIRED_FIELD).
Hotfix 3 (27 Dec): the model put its `working` and notes inside the extraction. They are moved to their place
unchanged. Field names the format does not have are removed (and logged). Dates like 10-Dec-2026 or 10/12/2026
become 2026-12-10 (day first; impossible dates are left for the model to fix), "Dhs" becomes AED, statement rows
such as "Payment received" become payment, and numbers sent as text become numbers.
Hotfix 4 (27 Dec): a field the document does not print (subtotal and VAT on a statement) no longer raises
"Field not clearly legible". That flag held every payment to the supplier until someone accepted it.
Hotfix 5 (27 Dec): a payment run left in "Being prepared" by an agent that stopped part-way (crash, Ctrl+C,
laptop closed) blocked every later run and hid Run now. The follow-up job now releases a version that has been
preparing for over an hour with no Payment Agent activity (to needs_attention, invoices released), and the
Payment Runs page explains both states.
Hotfix 6 (27 Dec): line amounts read from a VAT-inclusive Total column (invoice with both Net and Total
columns) made the checks report wrong figures ("lines add to 1497.01", "VAT should be 74.85"). The agent is told
to use the net column, and the check recognises VAT-inclusive line amounts from the document itself (quantity ×
price + VAT, or lines = subtotal + VAT) and uses the net amounts. A genuine line error is still flagged.
Hotfix 7 (27 Dec): the payment terminal now prints, per supplier, why its due dates or reconciliation were not
verified (before, only "nothing_to_pay" was shown and the reasons were only in Review).
Hotfix 8 (28 Dec): most suppliers failed the payment checks on format, not on facts: a missing `confidence`
(information only, now optional) and shares/amounts written as "100%", "AED 1,051.74" or 500 (now tidied before
the check). A GRN that names one of our invoices is matched by code when the model leaves it out, and the model is
told to match only invoices in our records (statement-only invoices are MISSING_INVOICE).

Tests: tests/test_release_090.py (24), payment nothing-to-pay test; the determinism test is skipped on Windows.

## 0.8.3 (24 Dec 2026): fix: Review showed "Nothing extracted"

- The "What the agent read" card read flat keys (supplier_name, invoice_number ...) but the agent stores
  extraction_json in the nested extraction.schema.json shape (supplier / document / amounts). It now reads the
  nested shape, and also shows the Arabic name, the IBAN printed on the document, "Addressed to" and the printed
  terms. Website only; no agent or database change.

## 0.8.2 (22 Dec 2026): fix: payment run failed with "String or binary data would be truncated"

- When the model's answer failed a validator check, the agent logged the note "self_check_failed" in
  agent.agent_calls.outcome. That column is VARCHAR(12) and only allows ok / retry / invalid_json / throttled /
  refused / error, so the insert failed and the whole node (and run) stopped. Same risk in the Invoice Agent.
- audit.py now stores the nearest allowed outcome (self_check_failed → retry, self_check_failed_again → refused,
  self_check_fixed → ok, filled_missing → retry, anything unknown → error) and keeps the note in output_json.
  No database change.
- New tests/test_audit_outcomes.py reads the CHECK list from V007 so code and database cannot drift apart again.

## 0.8.1 (22 Dec 2026): faster payment runs

- Payment Agent node 2 asks the model for up to 6 suppliers at the same time (each supplier is independent).
  Model and tool logging from those threads is kept in memory and written by the main thread, so the SQL
  connection is never shared between threads. A payment run over ~25 suppliers takes minutes, not a quarter-hour.
- One supplier's unexpected error no longer stops the others: that supplier gets a "PAYMENT_CHECK_FAILED" item.

## 0.8.0 (22 Dec 2026): the brief's "the model reasons and does the maths", new name, owner tools

The brief says matching, totals, tax, due dates and exception decisions are made by the model; our code may only
do data access, validation, permissions, safety limits and testing. 0.8.0 moves every remaining decision to the
model and turns the code into validators that check it.

**Agents**
- Every model answer that matters is checked by validator code; if the check finds problems the model is shown
  them and asked once to fix its answer (`ai.run_checked`); what is still wrong goes to a person.
- Invoice Agent, supplier: code only finds candidates (TRN, spellings, Arabic name, aliases); the model decides
  which supplier issued the document; code checks the choice (e.g. against a matching TRN).
- Payment Agent, node 2 (`due_dates_and_reconcile`): one model call per supplier, with date and calc tools:
  - due date and amount of **every invoice**, from the terms printed on that invoice (else the supplier's terms
    on file); the validator replays every date step and checks the parts add up to the invoice;
  - GRN matching and the 3-way reconciliation in the brief's **4 categories** (missing invoice, unapplied credit,
    price difference, received but not invoiced), each explained; the validator independently works out what
    must be found and checks category, amount, nothing missed, nothing invented.
  - Goods not received yet and statement payments we do not know are reported separately (review items).
- Payment Agent, node 3 (`select_and_check`): code applies only the safety limits (blocking review items, bank
  change hold, price difference, goods not received, invalid IBAN, not AED); the model proposes the run within
  the cash limit (pay / defer / credits) with a reason per supplier and line; validator, then the hard checks.
- New review flag `PAYMENT_CHECK_FAILED` when a supplier's working fails the checks twice (nothing paid to it).
- **Resume from the last checkpoint**: a retried Invoice Agent run continues after the last node that finished
  (full state saved in `agent.agent_runs.checkpoint_json`); a retried Payment Agent run of the same day reuses
  the validated per-supplier answers when the facts are unchanged.
- **No daily spend cap** any more (costs are still recorded per run and shown on the admin Overview).
- Summary email to the accountants: total, suppliers with reasons, deferred, left out, differences, files.

**Website** (name and logo: **Bahar Ledger**)
- New pages: **Accounting exports** (the AP import per outlet per month and the petty-cash workbook, download),
  **Suppliers** (owner adds, edits, deactivates; accountants read), **Payment settings** (owner: cash limit,
  pay-until days, weekly on a weekday or monthly on a day such as the 25th).
- Payment run **Files** tab shows the 4 outputs with what each is; bank file only for the owner after 2 approvals.
- Reconciliation tab shows the 4 category names.

**API**: `/master/suppliers` (GET, POST, PUT, `/active`), `/master/payment-settings` (GET, PUT), `/exports`,
`/exports/file`. No database changes (settings are rows in `core.settings`, written with MERGE).

## 0.7.2 (21 Dec 2026): new look (AP Portal), folder map

**Changed**
- Website restyled: white sidebar with a gradient role card and a red count of open review items, top bar with
  the page name and who is signed in, violet → teal gradients, tinted stat tiles with gradient icons, pill badges,
  coloured outlet pills, half-circle gauge for cash-limit use, payment-run tracker in one row with tabs
  (Payments, Credits and left out, Reconciliation, Files, History), illustrated sign-in page, greeting with the
  UAE date on Overview, Upload and Review. Works on phones (menu button, compact tables).
- Upload page now also shows "Where are my files" (refreshes every 10 s while files are being read), with
  filters Waiting / Reading / Done / Review / Duplicate / Failed and a 3-step progress bar.
- Review item: "What the agent read" as fields with each field's confidence, and the validator's checks as
  ✓ / ✕ pills.

**Added**
- `GET /uploads/files` returns `open_items` per file (open review items on its documents).
- `GET /dashboard`: the run now carries `mix` (amount per line type); the owner also gets `items_by_flag`.
- `STRUCTURE.md`: where everything is, and who owns it.

## 0.7.1 (21 Dec 2026): first live test on a laptop, new design, Overview dashboards

Everything from the first end-to-end run against live Azure (upload → Invoice Agent → Review → payment run →
two approvals → bank file → mark paid) plus the new look.

**Added**
- New design for the whole website: sidebar, role colours, stat tiles, charts (bars, donut, meters), payment-run
  progress tracker, readable issue names, filters on Review, "Where the money goes" on Payment runs.
- **Overview** page for every role and `GET /dashboard` (`services/api/app/dashboard.py`): staff (this week's
  files), accountant (review items, run, documents per day, ageing), owner (to pay, overdue, paid, limits, due by
  week, top suppliers, by outlet), admin (users, agent runs, errors, cost against the daily cap).
- SQL driver choice: ODBC Driver 18/17 if installed, otherwise Microsoft's `mssql-python` (pip only, no admin
  rights). `dev.py setup` installs it when no ODBC driver is found.
- Tests: SQL Server rules a syntax check misses (no OUTPUT without INTO on tables with triggers; status pieces
  only name real columns), dashboard builders, token cache, model answers missing their working.

**Fixed (found by the live run)**
- New payment run failed on the live database: `INSERT … OUTPUT` on `workflow.batch_versions`, which has a
  trigger. The id is now read back through the unique (batch_code, version_no).
- API requests failed when `az` took more than 10 s to give a token: tokens are cached until 5 minutes before
  they expire, and `az` gets 60 s.
- Invoice Agent failed a whole file when the model left out its own `working` twice: it is filled in as empty
  (the validator recomputes every figure anyway).
- `tools/local/db_smoke.py`: works with mssql-python (statement sent as N'…'), compiles status pieces inside
  their UPDATE with the right status column.
- `test_web_builds` on Windows (npm.cmd); sample PDFs identical on every machine (OpenCV single thread).

## 0.7.0 (20 Dec 2026): the whole project, runnable on laptops against live Azure (Stage A)

One complete build of Phases 6–10 plus the decisions of 20 Dec. Tested offline (fakes, labels,
SQL checked against the migrations); the live test on laptops is the next step (`docs/LOCAL_RUN.md`).

**Decisions applied (20 Dec)**
- No Event Grid: ap-api always puts the queue message; the follow-up job re-sends lost ones.
- Email by SMTP through a dedicated team Gmail account (app password as a secret); ACS removed.
- One model, gpt-5-mini; independent checks by validator code and a one-time terms confirmation by an
  accountant; retries with back-off instead of a fallback model.
- No MCP: in-process function calling. Invoice Agent 5 nodes, Payment Agent 4 nodes (LangGraph).

**Added**
- Invoice Agent (`uc3jobs/invoice/`): classify/split, extract, match supplier, validate (VAT, totals,
  dates, confidence), duplicates (in PDF, outlet, cross-outlet), book, outlet-month Excel and petty cash.
- Payment Agent (`uc3jobs/payment/`): terms rules (cached, confirmed once), reconciliation with GRNs
  and statements, plan within the cash limit, hard checks, bank file UC3-BULK-1, approval pack PDF/XLSX,
  statements of account, reconciliation XLSX; started from queue `payment-runs`.
- Follow-up job: stuck uploads, re-queue, Monday trigger, next version after a rejection, close-out after
  mark-paid, reminders (once a day each).
- All `books/*` functions; `uc3common.bankfile`; `localenv` (reads `.env.local` on laptops).
- API: review routes (`/review/items`, `/documents/{code}`, `/files/{code}/content`, `/suppliers`, hold,
  release) and payment-run routes (current, files, approve, reject, bank file with hash re-check,
  mark paid, Run now). Website: **Review** and **Payment runs** pages.
- `python dev.py setup | check | start | db-check | test` and VS Code tasks (no new shell scripts);
  `.env.local.example`; `tools/local/` (queue setup, read-only SQL checks, teammate SQL user, queries).
- `tools/eval/`: export, invoice and payment scores, report, run_all.
- Tests: agents against the labels, follow-up, routes, SQL statements against the migration schema,
  copies identical, evaluation scorers.

**Changed**
- Bicep: no Event Grid or ACS modules; queues `payment-runs`, `*-local`; payment job queue-triggered;
  SMTP settings and `smtp-password` secret for payment, follow-up and proof; `MODEL_DEPLOYMENT`, `WEB_URL`.
- Scripts: deploy asks once (hidden) for the Gmail app password or reuses the job's; roles, preflight,
  rotate-keys and status without ACS / Event Grid / second model.
- Docs: PROJECT_CONTEXT, CONTRACT, LOCAL_PLAN, DESIGN_DETAILS, WORK_PLAN, START_HERE, README;
  new `docs/LOCAL_RUN.md`. CODEOWNERS fixed (leading spaces, follow-up owners).
- From the unreleased notes: `docs/LOCAL_PLAN.md`, `docs/START_HERE.md`, `docs/DESIGN_DETAILS.md`,
  `.gitignore` (`.env.local`, `/local/`).

**Fixed**
- Review actions were read from the wrong key of flags.json (every flag offered only "accept").

**Removed**
- `infra/modules/eventgrid.bicep`, `infra/modules/acs.bicep`, `uc3jobs/hello.py`, `docs/p1-local-plan.md`.

**After applying** (Stage A, nothing is deployed): `python dev.py setup`, keys in `.env.local` in person,
`python dev.py check`. Stage B later: `./scripts/deploy.sh infra` (asks for the Gmail app password),
`images`, `apps`; then the ACS resources and the Event Grid system topic (if any) can be deleted by P1.

## 0.6.0 (16 Dec 2026): team scaffold, the last zip release

From now on all work arrives as GitHub pull requests (docs/WORK_PLAN.md).

**Added**
- `docs/WORK_PLAN.md`: four tracks (P1 platform, P2 Invoice Agent, P3 Payment Agent, P4 screens),
  folder ownership, the full repository tree with owners, GitHub workflow, deploy flow, day-by-day plan,
  Claude Project setup, pull-request checklist.
- `services/common/uc3common/books/`: the only code that writes business tables. `base.py`
  (transactions, status-move checks from the status machines, audit rows) works; the domain modules
  have agreed signatures for P2 and P3 to fill in.
- One package per job: `uc3jobs/invoice/`, `payment/`, `followup/` (still the placeholders);
  `routes_review.py` and `routes_batches.py` for P4, already included by `main.py`.
- `tools/capture_di.py` + `scripts/capture-di.sh`: record Document Intelligence results for the build
  files into `data/fixtures/di/` (about ₹35), so the Invoice Agent can be built offline.
- `changes/unreleased/` (one note per pull request instead of editing CHANGES.md), `tools/eval/README.md`.
- Tests for the scaffold (202 tests in total).

**Fixed**
- GitHub Actions failed at "Install dependencies": `requirements-gen.txt` pinned exact versions
  that are not on public PyPI. It now gives minimum versions only.

**Changed**
- `docs/PROJECT_CONTEXT.md` rewritten for the team (state, decision log with dates, keys mode,
  Azure access, phase owners); `docs/CONTRACT.md` (books functions, route owners, JSON shapes, evaluation);
  `.github/CODEOWNERS` (per-file owners); `docs/TEAM.md` points to the work plan.

**After applying this release** (Cloud Shell): commit and push; `./scripts/deploy.sh images` and
`./scripts/deploy.sh apps` (worker and API code moved; behaviour unchanged). No database change.

## 0.5.0 (16 Dec 2026): Phases 4 and 5 (sign-in, users, mock systems, upload page, intake gate)

**Added**
- ap-api: sign-in (bcrypt, lockout after 5 failures for 15 min, 8-hour JWT sessions, uniform
  error for unknown users), sign-out, change own password; admin user management (set password +
  activate, deactivate, unlock); `/outlets`; `POST /uploads/files` and `GET /uploads/files`.
- Intake gate (`services/api/app/gate.py`): 14 content checks with reason codes that match the
  generated test data; HEIC → JPEG; claim-first duplicate handling with the unique indexes
  (`services/api/app/intake.py`); blobs written once under
  `documents/<outlet_id>/<yyyy-mm>/<UPL-code>/<F-code>.<ext>`; queue message per file.
- Without Event Grid (not registered yet) ap-api sends the "new file" queue message itself
  (`API_SENDS_QUEUE_MESSAGE`, set by Bicep from `enableEventGrid`).
- Mock accounting (`/suppliers…`) and mock stock (`/grns`) read endpoints; money as exact strings.
- Website: React + Vite app (Sign in, Upload with folder drop and batching, Uploaded files, Users,
  My account), built in the image; nginx passes `/api/` to ap-api (same origin, no CORS) and sets
  security headers (CSP, no framing).
- `db/migrations/V010__phase4_settings.sql`: sign-in settings (no new tables).
- Team: `docs/TEAM.md`, `docs/CONTRACT.md` (Phases 6-9), `.github/CODEOWNERS`,
  `.github/workflows/tests.yml` (tests and web build on every pull request).
- Tests: API sign-in, roles, uploads, duplicates, races, storage failure, all 265 generated files
  through the API; mocks; website build and limits. 183 tests.

**Changed**
- Worker: reads ap-api's messages (`uc3.FileReceived`, `uc3.CrossOutletCopy`); the placeholder
  Invoice job logs `phase5.file_seen`.
- Docs: `PROJECT_CONTEXT.md` (phase plan now 0-11, blob layout), `README.md`, `docs/phase45/README.md`.

**After applying this release** (Cloud Shell): `./scripts/migrate.sh` (adds V010),
`./scripts/deploy.sh images`, `./scripts/deploy.sh apps`. Then follow "Trying it live" in
`docs/phase45/README.md`.

## 0.4.2 (16 Dec 2026): fix from the first keys-mode deployment

**Fixed**
- `status.sh --prove` said "The proof needs our images" although the apps ran our images: Azure CLI
  printed the deployment output as `true`, and the script only accepted `True`. `status.sh`,
  `set-secrets.sh` and `rotate-keys.sh` now accept both (deploy.sh already did). New test.
- `status.sh --prove`: downloads the result to a new file (az refused to overwrite the empty temp
  file), shows the real error if the download fails, and installs the log-analytics extension without asking.
- Proof job: the result file `outputs/_proof/latest.json` was not saved, because one step's detail
  was a database connection object, which cannot be written as JSON. Details are now always text. The
  proof itself was unaffected (it logged `PROOF PASSED: 0 step(s) failed`). New test.

## 0.4.1 (16 Dec 2026): keys mode (works without role assignments)

The team has Contributor only, and role assignments from an admin are not available yet. Keys mode
lets everything run without them. It is a switch, so going back to identities later changes no code.

**Added**
- `UC3_AUTH_MODE` in `infra/config.env` (`keys` now, `identity` later). Bicep param `authMode`.
- Keys mode in `infra/modules/containerapps.bicep`: the deployment reads each service key itself
  (`listKeys`) and stores it as a Container Apps secret of only the apps that need it (web and mocks:
  registry only; api: storage + login key; invoice: storage, models, Document Intelligence; payment:
  storage, models, email; follow-up: storage, email). The invoice job's queue trigger uses the storage
  connection secret. Keys never appear in outputs, files or the repository.
- Container registry admin login on in keys mode (apps pull images without AcrPull).
- `services/common/uc3common/auth.py`: one place that picks identity or key for Storage, the models,
  Document Intelligence and ACS email (HMAC-signed requests). SQL always uses the identity.
- `scripts/rotate-keys.sh`: renews every key the apps use and redeploys (`--jwt` also renews the
  login signing key).
- `tests/test_keys_mode.py`: which app gets which key, key reads only in keys mode, no keys in outputs,
  settings or logs, request signing, script behaviour.

**Changed**
- `deploy.sh`: in keys mode it checks the AI resources accept keys, keeps the existing login signing
  key (or creates one), and no longer requires role assignments before `apps`.
- `set-secrets.sh`: in keys mode lists each app's secrets by name instead of using Key Vault.
- `status.sh`: shows the sign-in mode; `--prove` reads the result with the storage key in keys mode.
- `roles.sh`: says role assignments are not needed in keys mode (`--emit` still works for later).
- API deep check: "login-key" (Key Vault in identity mode, Container Apps secret in keys mode).
- Docs: `DEPLOYMENT.md` (keys mode section and limitation), `PROJECT_CONTEXT.md`.

**After applying this release** (Cloud Shell): `./scripts/deploy.sh infra --what-if`,
`./scripts/deploy.sh infra`, `./scripts/deploy.sh images`, `./scripts/set-secrets.sh`,
`./scripts/deploy.sh apps`, `./scripts/set-admin-password.sh`, `./scripts/status.sh --prove`.

## 0.4.0 (16 Dec 2026): database rebuilt as 20 tables

The team asked for at most 20 tables. The 40-table design is replaced by the 20-table design in
`UC3_DB_Design_20_Tables.pdf`, with every money and approval rule still enforced by the database.
All data in the database is generated, so the database is emptied and rebuilt.

**Changed**
- `db/migrations/V001…V009` rewritten: 20 tables in 7 schemas (`core`, `accounting`, `intake`, `stock`,
  `workflow`, `agent`, `audit`). Old schemas `auth` and `settings` are gone (now `core`).
- New rules in the database: approvals only by accountants (FK on user + role), tied to the bank-file
  hash, approval slots 1 and 2, reject reason ≥ 15 characters; triggers for "approved needs 2 approvals",
  "approvals only while pending" and "bank file fixed after submission"; marked paid only by the owner
  after download; `invoices.in_batch_version_id` (one live batch per invoice); `amount_settled ≤ total`;
  one live batch version; `dedupe_key` on audit events.
- All money is positive (credit notes too); `doc_type` / `line_type` / `source_type` says the direction.
- `tools/build_seed_sql.py` (S001) and `tools/gen/build.py` (S002) write the new tables. Company details
  are now rows in `core.settings`. Generated documents and labels are unchanged, byte for byte.
- `scripts/migrate.sh`: prints counts of the new tables, stops with a hint if it does not find exactly 20,
  and denies `UPDATE`/`DELETE` on `workflow.approvals` too.
- `scripts/set-admin-password.sh`, the API and mock health checks, the worker (`uc3jobs/audit.py`,
  `proof.py`, `hello.py`) use the new table names. `audit.py` gains `checkpoint()` and `tool_call()`.
- `data/master/status_machines.json`: machines for files, documents, invoices and batch versions.

**Added**
- `scripts/reset-db.sh`: empties the database (only the app's schemas; asks you to type the database
  name first) so `migrate.sh` can rebuild it.
- `docs/DB_CONTEXT.md`: the 20 tables for coders and AI assistants.
- `tests/test_database_20.py`: exact table list, seed columns, seed counts, money rules present, no code
  left using the old tables, append-only grants, reset safety.

**After applying this release** (Cloud Shell): `./scripts/reset-db.sh`, `./scripts/migrate.sh`,
`./scripts/deploy.sh images`.

## 0.3.1 (15 Dec 2026): fixes from the first real deployment

**Fixed**
- Supplier CR-011 had the aliases `PackRight` and `Packright`. Azure SQL compares text ignoring case,
  so S001 broke the unique alias rule. The second alias is now `PACKRIGHT PKG`; master data and
  `S001` regenerated (documents and `S002` unchanged, byte for byte). New test: aliases must be unique
  ignoring case.
- `scripts/lib.sh`, `scripts/preflight.sh`: recognise go-sqlcmd's version line (`Version: v1.11.0` on its own line).
  Before, migrate.sh installed sqlcmd and then wrongly reported "Could not install sqlcmd".
- `scripts/lib.sh`: removed `-f 65001` (go-sqlcmd has no code-page option; it reads UTF-8 already).
- `scripts/migrate.sh`: shows sqlcmd's own message when the first connection fails.

**Added**
- `scripts/roles.sh --emit`: writes `roles-for-admin.sh`, one plain `az` command per assignment with
  real ids, for an admin to review and run in their own Cloud Shell without the repository.

## 0.3.0 (15 Dec 2026): Phase 3, Azure infrastructure

Everything needed to deploy from Azure Cloud Shell, plus small placeholder apps that prove every
connection. Start with `docs/phase3/DEPLOYMENT.md`.

**Added**
- `infra/`: Bicep for 6 managed identities, monitoring, storage (4 containers, 2 queues), Event Grid
  trigger, Azure SQL (Entra-only), Key Vault, container registry, Communication Services Email and
  Container Apps (4 apps, 4 jobs). `infra/config.env` holds names only.
- `scripts/`: `preflight.sh`, `deploy.sh` (infra / images / apps / all, `--what-if`), `roles.sh`
  (`--dry-run`), `set-secrets.sh`, `migrate.sh`, `set-admin-password.sh`, `status.sh` (`--prove`).
- `services/`: placeholder web page, API with deep health checks, mock systems, and one worker image
  for every job, including the Phase 3 proof job.
- `docs/phase3/README.md` (what and why) and `docs/phase3/DEPLOYMENT.md` (step by step).
- Tests: Bicep compiles without warnings, security settings, the access plan, no secrets in source,
  shellcheck, and unit tests for the service code (113 tests in total).

**Changed**
- `requirements-dev.txt`: packages for the service unit tests.

**Moved to later phases**
- Document Intelligence 15-sample comparison → Phase 4; ap-api's right to start the payment job → Phase 6.

## 0.2.1 (15 Dec 2026): baseline for the GitHub repository

First release meant to be committed to GitHub. Contains Phases 0–2 plus the decisions made since.

**Changed**
- `db/migrations/V008__workflow.sql`: `workflow.notifications` gains `provider` (`acs` | `smtp`)
  and `provider_message_id` (the Azure Communication Services send-operation id, used to check
  delivery). Email now goes through Azure Communication Services; Gmail SMTP is only a fallback.

**Added**
- `VERSION`, `CHANGES.md` (this file).
- `docs/UPDATING.md`: how to apply each release zip to the repository from Azure Cloud Shell.

**Decisions recorded in the Phase 0 doc** (no code yet; Phase 3 builds them)
- Email: Azure Communication Services Email with an Azure-managed domain and managed identities.
- Container images: Azure Container Registry Basic (replaces GitHub Container Registry).
- Document Intelligence: S0 resource `acc-pay-proj-doc-int-777` in Central India.
- Models: `gpt-5-mini` (2025-08-07) and `gpt-5.4-mini` (2026-03-17), GlobalStandard, Foundry `accpayableproj`.
- Key Vault holds one secret: the JWT signing key.
- Payment run: weekly by default, frequency to become a setting.

**Not in the zip**
- `data/generated/uploads/` (the 265 generated documents). Rebuild with `python tools/gen/build.py`.

## 0.2.0: Phase 2, synthetic data
## 0.1.0: Phase 1, master data, database schema, formats
