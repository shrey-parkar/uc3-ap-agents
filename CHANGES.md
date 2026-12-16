# Changes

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
