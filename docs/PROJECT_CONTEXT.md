# UC3 Accounts-Payable Agents: complete project context

> **For any AI assistant or new teammate.** Read this whole file before writing code, answering design
> questions or planning work. It records what the project is, every decision already made and why,
> what is deployed in Azure, how work is released, and what comes next.
> State as of **16 Dec 2026, release 0.5.0**. If the repository's `VERSION` is newer, read `CHANGES.md`
> for what changed since.

---

## 0. Rules for whoever continues this project

1. **Do not re-open locked decisions** (section 4) unless the user asks. They were discussed at length.
2. **Never put a key, password, token or connection string** in code, files, logs, chat or the repo.
   Azure access is by managed identity; the only secret (JWT signing key) lives in Key Vault.
3. **Every release is a full-snapshot zip** of the repository, versioned (`VERSION`, `CHANGES.md`),
   applied with the rsync steps in `docs/UPDATING.md`. Never hand out loose files to "place somewhere".
4. **Deployment runs only from Azure Cloud Shell** with the scripts in `scripts/`. Nothing in the final
   system runs on a laptop.
5. **The model reasons; code checks and writes.** Agents' tools only read and calculate. Writes happen
   in code after the validator passes. No tool may approve, reject, mark paid, upload to a bank, change
   bank details or delete.
6. **Every figure shows its working and is checked independently** (ground rule 2, section 13).
7. **Test before handing over.** `python -m pytest -q` must pass; Bicep must compile without warnings;
   scripts must pass `shellcheck`. Then deploy and verify in Azure step by step.
8. Explain things simply; the user is an intern new to Azure. Give exact commands, one step at a time,
   and ask for a screenshot of the result.
9. Sample data is fictional (UAE). Never use real brands or real colleagues' names as sample data.

---

## 1. The project in one page

- **Client scenario:** *Al Bahar Restaurants Group LLC* (Arabic: مجموعة مطاعم البحر ذ.م.م), a UAE
  restaurant group with **6 outlets** and **25 suppliers**. Currency **AED**, **VAT 5%**.
- **Goal:** two cooperating AI agents on Azure.
  - **Invoice Agent** reads every uploaded document (supplier invoices, credit notes, petty-cash
    receipts and refunds, supplier statements, sales reports), classifies it, extracts fields with
    per-field confidence, matches the supplier (incl. Arabic names and spelling variants), detects
    duplicates (within a PDF, within an outlet, across the group), recomputes VAT and totals, sets a
    status, books it in a mock accounting system and writes Excel files per outlet per month plus a
    petty-cash workbook.
  - **Payment Agent** runs weekly: works out due dates from free-text payment terms, does a three-way
    reconciliation (books, stock, supplier statement), proposes a payment run within a cash limit with a
    reason per supplier, and produces a bank bulk file, an approval pack, a statement of account per
    supplier and a reconciliation report. It emails the accountants and follows up until **two
    different accountants approve** and **the owner marks the batch paid**.
- **People never replaced:** agents never approve, upload to the bank or mark paid.
- **Programme:** Parkar AI Engineering, Wave 2 interns, **Use Case 3**. Team of 5 interns.
  TPM: **Uttam**. AI-team contact (Azure admin): **Ananya**. Deployer/lead: **Shrey**
  (`SRaveshia@parkar.in`, GitHub `shrey-parkar`).

---

## 2. The brief (source: Parkar "Intern Use Cases, Wave 2", Use Case 3)

### Must do
- Invoice Agent and Payment Agent as described above.
- Status per document: *extracted*; *needs review* if any field confidence **≤ 0.85** or any mismatch;
  *error*.
- Excel per outlet per month (accounting import) and a petty-cash workbook.
- Payment run within the cash limit, a **reason per supplier**, three-way reconciliation, bank bulk
  file, approval sheet, statement of account per supplier, reconciliation report, email.
- Follow up until two accountants approve and the owner marks the batch paid.

### Non-negotiables
- Agents never approve, upload or mark paid. Two **different** accountants approve.
- The preparer or editor of a batch cannot approve it.
- Only invoices that passed checks, or were fixed by a person, can be paid.
- Credentials and keys never appear in code, files or logs.
- Each agent has its own identity with only the access it needs, an allow-list of actions and a list of
  actions it may never take.

### General ground rules
- Azure only; nothing on localhost in the final system.
- The LLM does the reasoning and calculations; **every figure shows its working and is checked
  independently**.
- Near-autonomous. Log every request, tool call, model call (with tokens and cost) and approval.
- 20% of the data held out for evaluation. Tag resources; stop what is idle.

### Data required
6 outlets, 25 suppliers, **250–300 PDFs in 8+ layouts** with seeded problems and labels.

### Deliverables
Deployed URLs; code repository; architecture diagram and decision records; labelled data plus a
generation note; evaluation report (metrics); deployment guide; assumptions and limitations; a demo of
**4 scenarios**:
1. a cross-outlet duplicate blocked;
2. a total mismatch flagged for review;
3. a (monthly) batch with a supplier difference explained;
4. a batch that stays unpaid until the second accountant approves.

### Evaluation metrics (from the brief)
Field-level extraction accuracy; VAT/total accuracy; duplicate precision and recall; supplier-match
accuracy; due-date accuracy; reconciliation differences found; autonomy rate; cost per document and
per batch.

---

## 3. Ways of working

### Budget
About **₹10,000 shared by 4 teams**, so about **₹2,500 for this team**. Dollar ≈ ₹95.
Estimated total: **₹1,450–2,750** (models ≈ ₹700–1,500, Document Intelligence ≈ ₹400–800,
SQL ≈ ₹155 for 10 days, container registry ≈ ₹160 for 10 days, the rest near zero). Fixed cost while
idle ≈ **₹31/day** (SQL + registry). No Azure budget alerts (team decision); spend is tracked per call
in the database and capped per day in the app.

### Releases and GitHub
- Repository: **`github.com/shrey-parkar/uc3-ap-agents`** (private).
- Releases so far: 0.1.0 (Phase 1), 0.2.0 (Phase 2), **0.2.1** (baseline committed to GitHub),
  **0.3.0** (Phase 3 infrastructure), **0.3.1** (fixes from the first real deployment), **0.4.0** (database
  rebuilt as 20 tables), **0.4.1** (keys mode: runs without role assignments), **0.4.2** (proof fixes; Phase 3 proof
  passed), **0.5.0** (Phases 4 + 5: sign-in, users, mocks, upload page, intake gate; team files). See `CHANGES.md`.
- Each release is a full-snapshot zip, without `data/generated/uploads/` (rebuild with
  `python tools/gen/build.py`, byte-identical). Apply with `docs/UPDATING.md` (rsync `--delete`, commit,
  push). Hand edits not sent back are overwritten by the next release.

### Team rotation (proposed, not yet confirmed)
After the database decision (section 8), remaining work splits into **4 parallel workstreams, one folder
each**, each person committing from their own GitHub account on their own branch with a pull request:

| Workstream | Folder |
|---|---|
| Shrey: database, infrastructure, merge and deploy | `db/`, `infra/`, `scripts/` |
| Teammate 1: API (login, upload gate, review, approvals, Run now, mark paid) | `services/api/` |
| Teammate 2: Invoice Agent | `services/worker/uc3jobs/invoice/` |
| Teammate 3: Payment Agent + follow-up | `services/worker/uc3jobs/payment/`, `.../followup/` |
| Teammate 4: Web app (React) + evaluation and demo scripts | `services/web/`, `eval/` |

A shared contract (DB schema, API endpoint list, agent tool list, queue message format) is released first
so parallel work agrees. Each person should understand and be able to explain their part.

---

## 4. Locked decisions

- **Keys mode (0.4.1):** with only Contributor and no role assignments, apps use service keys as
  Container Apps secrets (each app only its own; SQL still identity-only). Switch back with
  `UC3_AUTH_MODE="identity"`. Rotate with `scripts/rotate-keys.sh` after the demo.

| Area | Decision | Why / rejected alternative |
|---|---|---|
| Region | Resource group `Interns_Lab_2026` is in Central US; **every service is created in South India**, except Document Intelligence (**Central India**, South India had no capacity) and global ACS | Given by Parkar |
| Hosting | **Azure Container Apps**: apps scale to zero; agents are **Container Apps Jobs** | App Service (always-on cost), Functions (awkward for long runs) |
| Trigger | Blob Storage → **Event Grid** (BlobCreated, `documents/` only) → **Storage Queue** `new-documents` (+ `new-documents-poison`) | Polling |
| Document reading | **Azure AI Document Intelligence only**: cheap Read pass, LLM classifies, then prebuilt-invoice / prebuilt-receipt / layout per segment; results cached by file hash in `di-cache/` | PyMuPDF + vision model (confidence only self-reported) |
| LLM | **gpt-5-mini** (worker, version 2025-08-07, 925K TPM) + **gpt-5.4-mini** (reasoning and independent checking, version 2026-03-17, 1M TPM), **GlobalStandard**, Foundry resource `accpayableproj` | gpt-5.4 deleted (over budget); one model (no independent check) |
| Agent framework | **LangGraph**, checkpoints in SQL | Foundry Agent Service (not needed) |
| Agent tools | **In-process Python tools**, no MCP server | MCP adds a server, auth surface and cost for no benefit (only our two agents use the tools) |
| Database | **Azure SQL, Basic DTU** (5 DTU, ~₹15/day), Entra-only login | Serverless (cold starts), PostgreSQL (cost) |
| Login | **Own login**: bcrypt hashes, own JWT signed with a Key Vault key, roles enforced on the server, lockout after 5 failures | Entra ID sign-in (needs tenant admin) |
| Secrets | **Managed identities** everywhere; Key Vault holds **one** secret (JWT signing key) | Keys in Key Vault (fallback only) |
| Email | **Azure Communication Services Email**, Azure-managed sender domain, managed identity, allow-listed recipients, links only (no reply-to-approve) | Gmail SMTP (kept only as a fallback setting) |
| Images | **Azure Container Registry Basic** (approved by Parkar), built with `az acr build`, pulled by managed identity | GitHub Container Registry |
| Deployment | **Bicep + bash scripts run in Azure Cloud Shell**; GitHub Actions maybe later | GitHub Actions now (needs app registration + roles) |
| Logging | Application Insights + SQL audit tables | Logs only |
| Users | **10**: 6 outlet staff, 2 accountants, 1 owner, 1 admin | 3 accountants |
| Approval | Accountants **only approve or reject** (reject needs a reason); the **agent prepares every version**; a rejection creates a new version and clears approvals; each approval is bound to the bank file's SHA-256; **only the owner** presses Run now and marks paid | Accountants editing batches (deadlocks with 2 accountants) |
| Upload | **Flat folder upload through the app**, at any time (ad hoc, not monthly); subfolders flattened; **the agent assigns the category**; no wrong-folder flag | Category folders |
| Payment run | **Weekly**, Monday 09:00 UAE (cron `0 5 * * 1` UTC), pay everything due by run date + 7 days, cash limit **AED 150,000**; frequency to become a setting (demo may show a month-end run) | Monthly only |
| Terms | Both readings of "30 days end of month" supported; ambiguous ones (Bean Route, CR-014) are flagged `TERMS_AMBIGUOUS` and decided once by a person | Guessing |
| Bank file | Our own format **UC3-BULK-1** (H/P/T lines, trailer with SHA-256), IBAN mod-97 checked | A real bank's format |
| Petty cash | Never paid by bank transfer | |
| Excel "per month" | Grouped by **document date**; the Blob path month is only the upload month | |

---

## 5. Architecture and end-to-end flow

### Components (Azure resource names, suffix `pzhlfs`)

| Component | Name | Role |
|---|---|---|
| Web app | `uc3ap-web` | React app (Phase 3: placeholder check page) |
| API | `uc3ap-api` | FastAPI: login, upload gate, review, approvals, downloads, Run now, mark paid |
| Mock accounting | `uc3ap-mock-acc` (internal only) | The "accounting system" API the agents book into |
| Mock stock | `uc3ap-mock-stock` (internal only) | Goods-received data |
| Invoice Agent | job `uc3ap-job-invoice` | Queue-triggered, max 4 in parallel, 0.5 vCPU / 1 GB, 15-min timeout, polls every 30 s |
| Payment Agent | job `uc3ap-job-payment` | Scheduled Monday 05:00 UTC + owner's Run now |
| Follow-up | job `uc3ap-job-followup` | Every 15 min: housekeeping; daily 09:00 UAE: reminders; posts payments after mark-paid; archives |
| Proof | job `uc3ap-job-proof` | Phase 3 connectivity test (removable later) |
| Storage | `uc3apstpzhlfs` | Containers `documents`, `outputs`, `archive`, `di-cache`; queues `new-documents`, `new-documents-poison` |
| SQL | `uc3ap-sql-pzhlfs` / db `uc3ap` | Entra-only; admin = Shrey |
| Key Vault | `uc3ap-kv-pzhlfs` | `jwt-signing-key` (not yet created) |
| Registry | `uc3apacrpzhlfs.azurecr.io` | Images `uc3/web`, `uc3/api`, `uc3/mock`, `uc3/worker` (tag = Git commit, e.g. `40259f47`) |
| Email | `uc3ap-acs-pzhlfs` + `uc3ap-email-pzhlfs` | Sender `DoNotReply@ed632158-5e4a-44b2-9f40-f3295a5e5c03.azurecomm.net` |
| Logs | `uc3ap-law`, `uc3ap-appi` | 30 days, 0.5 GB/day cap |
| Environment | `uc3ap-cae` | Consumption profile |
| Identities | `uc3ap-id-{web,api,mocks,invoice,payment,followup}` | One per part |
| Models | Foundry `accpayableproj`, base URL `https://accpayableproj.services.ai.azure.com/openai/v1/` | Responses API, Entra token scope `https://cognitiveservices.azure.com/.default` |
| Document Intelligence | `acc-pay-proj-doc-int-777`, `https://acc-pay-proj-doc-int-777.cognitiveservices.azure.com/` | S0, Central India; API 2024-11-30 |
| Web URL | `https://uc3ap-web.ashycoast-2bb6cf0c.southindia.azurecontainerapps.io` | |
| API URL | `https://uc3ap-api.ashycoast-2bb6cf0c.southindia.azurecontainerapps.io` | |

The resource group is **shared** with other interns (e.g. `billguard-…-mrudula`); our deployment
ignores and never touches their resources.

### Invoice flow
1. Outlet staff log in and upload a folder of files (any size, any time).
2. **ap-api** runs the 14-check intake gate (browser checks are only for speed; the server decides),
   claims the file by SHA-256 hash in SQL, writes the original to
   `documents/<outlet_id>/<upload yyyy-mm>/<UPL-code>/<F-code>.<ext>` and records it in `intake.files`.
3. **Event Grid** puts one message per new blob on `new-documents` (until Event Grid is registered,
   ap-api sends that message itself). ap-api always enqueues messages for cross-outlet copies.
4. **Invoice Agent** job wakes (KEDA), takes messages until the queue is empty or 15 min, and per file:
   Document Intelligence Read → LLM classifies and splits into segments → prebuilt model per segment →
   LLM extracts with per-field confidence → supplier match → duplicate checks under a per-supplier lock →
   VAT/total recomputed by tools and checked by the validator → status → booking in mock accounting →
   Excel rebuilt for the affected outlet-months. Everything is logged; a crash resumes from the checkpoint.
5. Documents needing review appear in the review queue; an accountant fixes fields → re-checked →
   *reviewer_fixed* (payable).

### Payment flow
1. Weekly (or Run now by the owner): snapshot of payable invoices, credits, terms, bank details,
   deliveries, statements and payments.
2. Due dates (worker + independent checker + validator), amounts due and credits, three-way
   reconciliation (every difference explained, tie-out to the statement closing balance), selection
   within the cash limit with a reason per supplier, hard checks.
3. Saves the version and lines, writes files to `outputs/batches/<batch>/v<n>/` (bank CSV, approval
   pack PDF + XLSX, statements of account, reconciliation XLSX), status *pending_approval*, emails the
   accountants a link.
4. Accountant A approves; B approves (or one rejects with a reason → agent builds v2, approvals reset).
5. Owner downloads the bank file (hash re-checked, every line re-checked), pays it in the bank portal
   **outside the system**, then marks paid with the bank reference and a result per line.
6. Follow-up job posts payments and allocations, sets invoices paid / partially paid, reopens failed
   lines (supplier's bank account flagged), applies credits, archives to `archive/batches/<batch>/`.
7. Next week's run remembers everything through the data (paid invoices excluded, deferred ones now
   overdue, failed ones held until new bank details, terms decisions reused).

Worked example used throughout the design: batch **B-2026-W52**, run Monday 21 Dec, pay-until 28 Dec,
v1 AED 149,820.60 to 22 suppliers, rejected by Accountant B (Gulf Meat agreed price), v2 AED 149,646.60,
one bank line failed (Al Bayan Gas, account closed).

---

## 6. Azure state (what is done, what is waiting)

| Step | Command | Status |
|---|---|---|
| Preflight | `./scripts/preflight.sh` | ✅ 9/10 providers; **Microsoft.EventGrid not registered** |
| Infrastructure (34 resources) | `./scripts/deploy.sh infra` | ✅ deployed, Event Grid trigger skipped |
| Database | `reset-db.sh` + `./scripts/migrate.sh` | ✅ **20 tables** (0.4.0), 25 suppliers, 10 users, 222 history invoices, 888 GRN lines (369 GRNs), 5 identity DB users |
| Role file for admin | `./scripts/roles.sh --emit` → `roles-for-admin.sh` | ✅ **27 assignments**, sent to Ananya |
| Images | `./scripts/deploy.sh images` | ✅ rebuilt for 0.4.0; **rebuild again after 0.4.1** |
| Sign-in mode | `UC3_AUTH_MODE` in `infra/config.env` | **keys** (0.4.1): runs without role assignments; a documented limitation. Role file (27 assignments) still with Ananya; if she runs it, switch to `identity` |
| Register Event Grid | `az provider register -n Microsoft.EventGrid` (by Ananya) | ⏳ waiting; then re-run `deploy.sh infra` |
| Keys mode in place | `./scripts/deploy.sh infra` (after `--what-if`), `deploy.sh images` | next (0.4.1) |
| JWT key | `./scripts/set-secrets.sh` (keys mode: lists secrets) | after infra |
| Switch apps to our images | `./scripts/deploy.sh apps` | after images |
| Admin password | `./scripts/set-admin-password.sh` (login `admin@uc3-demo.test`) | after apps |
| Proof | `./scripts/status.sh --prove` | after apps; Phase 3 finish line |
| Email allow-list | `UC3_EMAIL_ALLOW_LIST` in `infra/config.env` | **empty**: need 3 team inboxes |

Cloud Shell is ephemeral: each session run `gh auth login`, `git clone
https://github.com/shrey-parkar/uc3-ap-agents.git ~/uc3-ap-agents`, set `git config user.name/email`.

### Role assignments (`scripts/roles.sh`)

| Identity | Scope | Role |
|---|---|---|
| all six | registry | AcrPull |
| api | `documents`, `outputs` | Storage Blob Data Contributor |
| api | `archive` | Storage Blob Data Reader |
| api | `new-documents` queue | Storage Queue Data Message Sender |
| api | Key Vault | Key Vault Secrets User |
| invoice | `documents` | Storage Blob Data **Reader** |
| invoice | `outputs`, `di-cache` | Storage Blob Data Contributor |
| invoice | `new-documents` queue | Storage Queue Data Message Processor |
| invoice | Foundry | Cognitive Services OpenAI User |
| invoice | Document Intelligence | Cognitive Services User |
| payment | `outputs` | Storage Blob Data Contributor |
| payment | Foundry | Cognitive Services OpenAI User |
| payment, followup | Communication Services | Communication and Email Service Owner |
| followup | `outputs` | Storage Blob Data Reader |
| followup | `archive` | Storage Blob Data Contributor |
| Shrey (developer) | storage account, Foundry, DI, Key Vault | Blob Data Contributor, OpenAI User, Cognitive Services User, Key Vault Secrets Officer |

**Why RBAC (for discussions with the Azure admin):** Contributor manages resources (control plane) but
cannot use data inside them (data plane) and cannot grant roles. Managed identities need data-plane roles
to read blobs, use the queue, call models, read secrets or send email. The tool list limits what the
**model** may ask for; RBAC limits what the **program** can do in Azure, and tools still need a login.
The alternative (master keys in Key Vault) gives every agent full access and breaks the brief's
non-negotiables. **Planned improvements:** a separate `payments` container (so the Invoice Agent cannot
touch bank files) and, in Phase 6, a role for ap-api to start the payment job (Run now).

---

## 7. Blob layout

```
documents/<outlet_id>/<upload yyyy-mm>/<UPL-code>/<F-code>.<ext>   originals; written once by ap-api only
outputs/<OUTLET>/<doc yyyy-mm>/AP_IMPORT_<OUTLET>_<yyyy-mm>.xlsx rebuilt after every change
outputs/petty-cash/PETTY_CASH_<yyyy-mm>.xlsx                    one tab per outlet + summary
outputs/batches/<batch>/v<n>/BANK_…csv, APPROVAL_…pdf/.xlsx, RECON_…xlsx, SOA/<CR-xxx>.pdf   written once
archive/batches/<batch>/ v1/…, v2/…, CLOSE_SUMMARY_<batch>.pdf  read-only after close
di-cache/<first 2 of sha256>/<sha256>/read.json, prebuilt-invoice_p1-2.json …
```
Outlet codes: **MAR** (Dubai Marina), **DTN** (Downtown), **MLL** (City Mall), **AUH** (Abu Dhabi
Corniche), **JBR** (JBR Walk), **SHJ** (Sharjah Al Majaz). Original file names are kept in SQL and blob
metadata, not in the path. No blob for rejected files or cross-outlet copies. Blobs are never moved.

---

## 8. Database

### Current state: 20 tables in 7 schemas (release 0.4.0)
`core` (outlets, users, settings) · `accounting` (suppliers, supplier_aliases, invoices, invoice_lines,
statement_lines, payments, allocations) · `intake` (files, documents) · `stock` (goods_received_lines) ·
`workflow` (review_items, batch_versions, batch_lines, approvals) · `agent` (agent_runs, agent_calls) ·
`audit` (audit_events). Full description for coders: **`docs/DB_CONTEXT.md`**. Reasoning and coverage of
all 38 requirements: `UC3_DB_Design_20_Tables.pdf`.

Migrations `db/migrations/V001…V009`, seeds `db/seed/S001` (master data, from `tools/build_seed_sql.py`)
and `S002` (history: 222 invoices, 73 payments, 369 GRNs = 888 lines, from `tools/gen/build.py`).
Applied migrations are recorded in `dbo.schema_migrations`. `scripts/reset-db.sh` empties the database
(typed confirmation) so `migrate.sh` can rebuild it. Identity DB users: read/write; `UPDATE`/`DELETE`
denied on schema `audit` and on `workflow.approvals`.

Database-enforced rules: one accepted original per file hash and one per outlet; one booking per
document; supplier + number + type unique while live; `0 ≤ amount_settled ≤ total`; an invoice in one
live batch (`in_batch_version_id`) and paid once per version; total ≤ cash limit; one live version;
approvals only by accountants (FK on user + role), tied to the bank-file hash, slots 1/2, reject reason
≥ 15 chars; triggers: *approved* needs 2 approvals and no reject, approvals only while pending, the
bank file cannot change after submission; *marked_paid* only by the owner after download; case-insensitive
unique aliases; `dedupe_key` on audit events; CHECK lists on every status.

The earlier 40-table design (0.1–0.3.1) was replaced in 0.4.0 after the team asked for at most 20 tables.

---

## 9. Intake gate and duplicate control

- **14 gate checks** (type by content not extension, size, page count, password, readable, image size
  ≥ 500 px, etc.). Rejected files get no blob, only a row with the reason.
- **Claim-first hashing:** unique SHA-256 for originals; unique (outlet, sha256).
  Same outlet again → "already uploaded". Another outlet → a copy row with no blob plus a queue message;
  if the original is still *receiving* → HTTP 409 and the browser retries. Housekeeping repairs or frees
  rows stuck in *receiving* after 15 min.
- **Four duplicate layers:** (1) hash claim; (2) LLM content check (re-scans, different bytes);
  (3) per-supplier `sp_getapplock` (session-owned) around check + insert; (4) re-check before the bank
  file is downloaded. Plus the DB guard `UX_ap_live_number`.

## 10. Invoice Agent

Model tools (read and calculate only): `di_read`, `di_analyze`, `search_creditors`, `get_creditor` (no
bank details), `find_similar_documents`, `calc`, `round_money`, `days_between`, `get_goods_received`.
Done by code: validation, locking, booking, review items, Excel. Status rules: *extracted* (all checks
pass) · *needs_review* (any field confidence ≤ 0.85, any mismatch, unknown supplier, duplicate suspicion)
· *error* · *reviewer_fixed* after a person's fix. Flags: see `data/master/flags.json` (23 codes, e.g.
LOW_CONFIDENCE_FIELD, TOTAL_MISMATCH, VAT_MISMATCH, UNKNOWN_SUPPLIER, DUPLICATE_BLOCKED,
TERMS_AMBIGUOUS, BANK_RECENTLY_CHANGED). Extraction structure: `schemas/extraction.schema.json` (money as
2-decimal strings; per-field confidence).

## 11. Payment Agent

Model tools: `list_payable_invoices`, `get_creditor_terms`, `get_credit_notes`, `get_goods_received`,
`get_statement`, `get_payments`, `calc`, `add_days`, `end_of_month`, `days_between`, `round_money`,
`get_cash_limit`. Done by code: saving the version and lines, hard checks, files, email.
Hard checks before approval: total ≤ cash limit; only open/partially paid invoices from extracted or
reviewer-fixed segments; no invoice twice or already paid; amounts match recalculation; bank details only
from the master record, IBAN valid, no bank change in the last 14 days; no negative net payment.
Reconciliation difference types: MISSING_INVOICE, UNAPPLIED_CREDIT, PRICE_DIFFERENCE,
RECEIVED_NOT_INVOICED, INVOICED_NOT_RECEIVED, STATEMENT_UNKNOWN_PAYMENT, NOT_ON_STATEMENT.
Payment terms catalogue: `data/master/payment_terms.json` (NET_x, EOM_PLUS_x, NET_30_THEN_EOM,
END_OF_NEXT_MONTH, COD, IMMEDIATE, ADVANCE_50_BALANCE_30, ADVANCE_50_BALANCE_ON_DELIVERY,
AMBIGUOUS_30_EOM). The follow-up job uses no model.

## 12. Approval, payment and close

Approve: server checks role = accountant, version pending, approver not an author, not already decided,
hash seen = stored hash = recomputed blob hash; insert under `UPDLOCK`; second distinct approval promotes
the version and batch. Reject: reason ≥ 15 characters → version rejected → agent builds a new version.
Download: owner only, batch approved, every line re-checked, hash re-checked, streamed by ap-api (no SAS
link). Mark paid: owner only, after download, bank reference + result per line. Close-out (follow-up job,
idempotent keys): payments, allocations, statuses, failed lines reopened, credits applied, archive,
email summary. Reminders: missing approvers after 1 day, owner escalation after 3 days, download
reminder after 1 day, mark-paid reminder after 2 days; never twice a day.

## 13. Ground rule 2 (every figure shows its working, checked independently)

1. The **worker model** computes using generic tools (`calc`, `add_days`, `end_of_month`,
   `days_between`, `round_money`) and records its working.
2. Independent check: **validator code** recomputes arithmetic and only compares; the **second model**
   independently re-derives judgement figures (due dates, selections); the validator re-runs each
   model's stated method; sanity limits apply.
3. Disagreement → one retry → review item or exclusion. **Code never auto-corrects.**
Open point: confirm with Uttam that the validator counts as allowed validation.

## 14. Security

Own login (bcrypt, JWT from Key Vault, lockout); server-side roles (staff see only their outlet);
managed identities; Key Vault with one secret; email allow-list; links only in emails; SHA-256 on the
bank file at approve and download; prompt-injection defence (document text is data; no dangerous tools;
schema-validated outputs; instruction-like text flagged); parameterised SQL; secret scanning; no keys in
logs (test checks for secret-shaped strings).

## 15. Logging and cost

App Insights (requests, dependencies, exceptions) + SQL audit (events, model calls with tokens/cost,
tool calls with inputs/outputs). A correlation ID follows a document from upload to Excel. Cost per call
= fresh input × price + cached × cached price + output × price, × ₹95. Prices per 1M tokens: gpt-5-mini
$0.25 / $0.025 / $2.00; gpt-5.4-mini $0.75 / $0.075 / $4.50 (code: `services/common/uc3common/
pricing.py`). Guards: daily spend cap (setting), per-document call/token limit, DI cache.

---

## 16. Data

- **Master data** (`data/master/`, generated deterministically by `tools/generate_master_data.py` from
  `tools/master_data_source.py`, seed 20261213): company (TRN `100…3` format, AE IBAN mod-97), 6 outlets,
  4 fictional banks (codes 901–904), 25 suppliers CR-001…CR-025 with terms text (e.g. CR-001 Fresh Farms
  "30 days from end of month", CR-009 Al Bayan Gas "Cash on delivery", CR-012 CoolTech "50% advance,
  balance 30 days after completion", CR-014 Bean Route "30 days end of month" = ambiguous), 75 aliases
  (10 bilingual suppliers), unknown supplier "Golden Spoon", 8 petty-cash merchants, 10 users (inactive,
  no passwords; admin `admin@uc3-demo.test`).
- **Generated documents** (Phase 2, `tools/gen/build.py`, deterministic): **265 files** (212 build /
  **53 test** held out, split by story group), 256 segments (155 supplier invoices, 12 credit notes, 56
  petty-cash receipts, 9 refunds, 12 statements, 12 sales reports), **10 layouts** L01–L10 (bilingual,
  Arabic-first, thermal receipts, statements…), visuals: 177 digital, 36 scanned, 40 photos (incl. TIFF,
  HEIC), 12 bad files. **33 seeded problems** (2 each: cross-outlet, re-scanned, within-PDF and
  petty-cash duplicates; total and VAT mismatch; unknown supplier; Arabic-only name; name variant; wrong
  outlet; bank details mismatch; missing invoice; price difference; unapplied credit; received-not-
  invoiced; invoiced-not-received). History Oct–Nov: 222 invoices, 73 payments, 369 GRNs; December 1–12
  documents; statements dated 10 Dec. Labels: `schemas/label.schema.json` (incl. `acceptable_statuses`).
  Generation note: `docs/phase2/README.md`.
- The Phase 3 proof uses `services/worker/uc3jobs/sample/sample_invoice.pdf` (a build-split file).

## 17. Repository

```
data/master/  data/samples/  data/generated/ (uploads not committed)
db/migrations/ V001…V009   db/seed/ S001, S002
schemas/   tools/ (+ tools/gen/)   infra/ (main.bicep, modules/, main.bicepparam, config.env)
scripts/ (lib, preflight, deploy, roles, set-secrets, migrate, set-admin-password, status)
services/ common/uc3common, api, mock, worker/uc3jobs, web
tests/ (114 tests)   docs/ phase1…phase3, UPDATING.md, PROJECT_CONTEXT.md
```
Checks: `python tools/check_sql.py`, `python -m pytest -q`, Bicep compile, shellcheck.
Image build context is `services/`; one worker image runs every job (`python -m uc3jobs <job>`), one mock
image serves both mocks (`SERVICE_NAME`). Settings reach containers as environment variables from Bicep.

## 18. Phase plan

| Phase | Content | Status |
|---|---|---|
| 0 | Architecture, decision records (Claude doc "AP Agents – Phase 0 Architecture and Decision Records") | Done; awaiting review |
| 1 | Master data, terms, flags, state machines, schema, bank file format, extraction/label schemas | Done (0.1.0) |
| 2 | Synthetic documents, labels, history | Done (0.2.0) |
| 3 | Azure infrastructure, scripts, placeholder apps, proof | **Done** (0.3.0–0.4.2): proof passed 16 Dec 2026 in keys mode |
| 4 | Backend: API, sign-in (bcrypt, lockout, JWT), users admin, mock accounting and stock services | **Built** (0.5.0) |
| 5 | Upload page and intake gate (14 checks, hash claim, duplicates, blob + queue) | **Built** (0.5.0) |
| 6 | Invoice Agent (DI comparison, extraction, checks, booking, Excel outputs) + housekeeping | Next: track 1 (`docs/TEAM.md`) |
| 7 | Review screen | Track 1 |
| 8 | Payment Agent + reconciliation + approval pack | Track 2 |
| 9 | Approval workflow, bank file download, mark paid, close | Track 2 |
| 10 | Evaluation on the 53 held-out files | Everyone |
| 11 | Hardening, narrower database permissions, demo, stop/cleanup script | Lead |

## 19. Evaluation and demo

Harness compares system results (SQL + Excel) with labels: per-field exact match after normalisation;
VAT/total; duplicates P/R (target recall 100%); supplier match (≥ 98%); due dates (100% on clear terms,
ambiguous flagged); reconciliation differences found; autonomy rate (≥ 75%); cost per document (≈ ₹4–6)
and per batch (≈ ₹40); status within `acceptable_statuses`. Tune on the 212 build files only; run the 53
test files once at the end; disclose any re-run. Demo uses the 4 brief scenarios on live URLs after a
reset, with extras (Arabic supplier, bad file, ambiguous terms, cost dashboard).

## 20. Open questions and pending actions

- **Ananya:** (optional now, keys mode runs without it) run `roles-for-admin.sh` (27 assignments); register Microsoft.EventGrid
  (needed for the automatic upload trigger; until then Phase 5's API puts the queue message itself). (She said RBAC
  Administrator cannot be given on the resource group; running our script was accepted to try.)
- **Team:** assign workstreams; GitHub usernames (add as collaborators);
  work emails for `UC3_DEVELOPERS`; 3 inboxes for `UC3_EMAIL_ALLOW_LIST`; second SQL admin if teammates
  run migrations.
- **Uttam:** validator counts as validation?; weekly vs monthly demo batch (assumed weekly + setting);
  does an invoice fix count as a batch edit (proposed no); can an accountant who rejected approve the
  next version (proposed yes); agent-assigned category instead of wrong-folder detection OK; own bank file
  format OK; petty cash never paid by bank OK; MCP wanted or not.
- Improvement: move batch files to their own `payments` container.

## 21. Lessons from the first deployment (already fixed)

- go-sqlcmd prints its version as `Version: v1.11.0` on its own line; detection fixed.
- go-sqlcmd has no `-f` code-page option (reads UTF-8 already); removed.
- Azure SQL compares text case-insensitively: aliases `PackRight`/`Packright` collided; now `PACKRIGHT
  PKG`, with a test.
- What-if and deploy print nothing for several minutes; that is normal.
- `gh auth login` cannot open a browser in Cloud Shell: open github.com/login/device manually, do not
  press Ctrl+C.
- First `git push` needs `git branch -M main`.

## 22. Glossary

AP accounts payable · GRN goods-received note · SOA statement of account · TRN UAE tax registration
number · DI Azure AI Document Intelligence · ACS Azure Communication Services · ACR Azure Container
Registry · RBAC role-based access control · managed identity Azure-issued identity for an app, no password
· Contributor role that manages resources but cannot use their data or grant roles · LangGraph agent
framework with checkpoints · KEDA autoscaler that starts jobs from the queue · Bicep Azure
infrastructure-as-code · what-if preview of a Bicep deployment · cash limit maximum total of one payment
run · batch / version one weekly run / one prepared version of it · tie-out books + explained differences
= statement closing balance.
