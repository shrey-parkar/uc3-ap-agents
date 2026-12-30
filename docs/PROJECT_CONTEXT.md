# UC3 Accounts-Payable Agents: complete project context

> **For every teammate and every AI assistant (Claude threads).** Read this whole file before writing
> code, answering design questions or planning work. It records what the project is, what exists in
> the repository and in Azure, every decision made (what, why, when), and what comes next.
> Who does what and how work reaches GitHub and Azure: **`docs/WORK_PLAN.md`**. The 20 tables:
> **`docs/DB_CONTEXT.md`**. What each part receives and produces: **`docs/CONTRACT.md`**.
> **Current stage: Stage A, the whole project runs on our laptops using the real Azure services;
> Azure hosting comes after (Stage B). How: `docs/LOCAL_PLAN.md` (it overrides WORK_PLAN §5 and §7).**
> State as of **16 Dec 2026, release 0.6.0**. If `VERSION` is newer, read `CHANGES.md` and
> `changes/unreleased/` for what changed since.

---

## 0. Rules for everyone who continues this project

1. **GitHub is the source of truth** (`github.com/shrey-parkar/uc3-ap-agents`, private). From 0.6.0 on
   there are no more release zips: everyone pulls `main`, works on a branch, opens a pull request; the
   lead merges and deploys (`docs/WORK_PLAN.md` §4–5).
2. **Claude threads give complete files, never fragments or zips.** Each answer names the full path of
   every file it creates or changes and gives the whole file content, ready to paste.
3. **Stay in your own folders** (ownership table in `docs/WORK_PLAN.md` §2). A change elsewhere (a
   table, a shared module, the contract) is proposed in its own pull request to the owner.
4. **Do not re-open locked decisions** (section 4) unless the lead agrees.
5. **Never put a key, password, token or connection string** in code, files, logs, chat or the repo.
   Stage A exception: a person's own git-ignored `.env.local` on their own laptop, keys handed over in
   person only and rotated after Stage A (`docs/LOCAL_PLAN.md` §2).
6. **Deployment to Azure runs only from Azure Cloud Shell, by the lead**, with the scripts in `scripts/`.
   In Stage A nothing new is deployed (`docs/LOCAL_PLAN.md`).
7. **The model reasons; code checks and writes.** Agent tools only read and calculate. Writes happen
   through `services/common/uc3common/books/` after the validator passes. No tool may approve, reject,
   mark paid, upload to a bank, change bank details or delete.
8. **Every figure shows its working and is checked independently** (ground rule 2, section 13).
9. **Test before a pull request.** `python -m pytest -q` passes; the website builds (`npm run build`);
   new code has tests. GitHub Actions runs the same checks on every pull request.
10. Explain simply and step by step; the team are interns. Sample data is fictional (UAE); never use
    real brands or colleagues as sample data.

---

## 1. The project in one page

- **Client scenario:** *Al Bahar Restaurants Group LLC* (مجموعة مطاعم البحر ذ.م.م), a UAE restaurant
  group with **6 outlets** and **25 suppliers**. Currency **AED**, **VAT 5%**.
- **Goal:** two cooperating AI agents on Azure.
  - **Invoice Agent** reads every uploaded document (supplier invoices, credit notes, petty-cash
    receipts and refunds, supplier statements, sales reports), classifies it, extracts fields with
    per-field confidence, matches the supplier (incl. Arabic names and spelling variants), detects
    duplicates (within a PDF, within an outlet, across the group), recomputes VAT and totals, sets a
    status, books it in the mock accounting system and writes Excel files per outlet per month plus a
    petty-cash workbook.
  - **Payment Agent** runs weekly: works out due dates from free-text payment terms, reconciles books,
    stock and supplier statements, proposes a payment run within the cash limit with a reason per
    supplier, and produces a bank bulk file, an approval pack, a statement of account per supplier and a
    reconciliation report. It emails the accountants and follows up until **two different accountants
    approve** and **the owner marks the batch paid**.
- **People are never replaced:** agents never approve, upload to the bank or mark paid.
- **Programme:** Parkar AI Engineering, Wave 2 interns, **Use Case 3**. Team of 4 working (earlier 5).
  TPM: **Uttam**. AI-team contact and Azure admin: **Ananya**. Lead and only deployer: **Shrey**
  (`SRaveshia@parkar.in`, GitHub `shrey-parkar`).

---

## 2. The brief (Parkar "Intern Use Cases, Wave 2", Use Case 3)

**Must do:** the two agents above. Status per document: *extracted*; *needs review* if any field
confidence **≤ 0.85** or any mismatch; *error*. Excel per outlet per month (accounting import) and a
petty-cash workbook. Payment run within the cash limit, a **reason per supplier**, three-way
reconciliation, bank bulk file, approval sheet, statement of account per supplier, reconciliation
report, email. Follow up until two accountants approve and the owner marks the batch paid.

**Non-negotiables:** agents never approve, upload or mark paid; two **different** accountants approve;
the preparer or editor of a batch cannot approve it; only invoices that passed checks or were fixed by
a person can be paid; credentials never in code, files or logs; each agent has its own identity with
only the access it needs, an allow-list of actions and a list of actions it may never take.

**Ground rules:** Azure only (nothing on a laptop in the final system); the LLM reasons, **every figure
shows its working and is checked independently**; near-autonomous; log every request, tool call, model
call (tokens and cost) and approval; **20% of the data held out** for evaluation; tag resources; stop
what is idle.

**Data:** 6 outlets, 25 suppliers, 250–300 PDFs in 8+ layouts with seeded problems and labels.

**Deliverables:** deployed URLs; code repository; architecture diagram and decision records; labelled
data plus a generation note; evaluation report; deployment guide; assumptions and limitations; a demo
of **4 scenarios**: (1) a cross-outlet duplicate blocked; (2) a total mismatch flagged for review;
(3) a batch with a supplier difference explained; (4) a batch that stays unpaid until the second
accountant approves.

**Metrics:** field-level extraction accuracy; VAT/total accuracy; duplicate precision and recall;
supplier-match accuracy; due-date accuracy; reconciliation differences found; autonomy rate; cost per
document and per batch.

---

## 3. Ways of working

**Budget:** about ₹10,000 shared by 4 teams → about **₹2,500 for this team** (dollar ≈ ₹95).
Estimate for the whole project ₹1,450–2,750: models ₹700–1,500, Document Intelligence ₹400–800, SQL
≈ ₹15/day, registry ≈ ₹16/day, the rest near zero. The Phase 3 proof cost ₹0.0118. No Azure budget
alerts (team decision); spend is recorded per call in `agent.agent_calls` and capped per day in code.

**Releases so far:** 0.1.0 Phase 1 · 0.2.0 Phase 2 · 0.2.1 first commit to GitHub · 0.3.0 Phase 3
infrastructure · 0.3.1 fixes from the first deployment · 0.4.0 database rebuilt as 20 tables · 0.4.1 keys
mode · 0.4.2 proof fixes (Phase 3 proof passed) · 0.5.0 Phases 4 + 5 · **0.6.0 team scaffold** (the
last zip; from now on everything goes through GitHub pull requests).

**Team and tracks:** 4 people, 4 tracks, one owner per folder (`docs/WORK_PLAN.md`):
P1 Shrey (lead, platform, deploys) · P2 Invoice Agent · P3 Payment Agent · P4 Web + API screens.
Everyone uses a Claude Project with one thread per person and this file as shared knowledge.

---

## 4. Decisions (what, why, when)

### 4.1 Locked architecture decisions (13–15 Dec 2026, Phase 0)

| Area | Decision | Why / alternative rejected |
|---|---|---|
| Region | Resource group `Interns_Lab_2026` (Central US) given by Parkar; every service in **South India**, except Document Intelligence (**Central India**, no capacity in South India) | Given |
| Hosting | **Azure Container Apps**; apps scale to zero; agents are **Container Apps Jobs** | App Service (always-on cost); Functions (awkward for long runs) |
| Trigger | **ap-api** saves the file, then puts one message on Storage Queue `new-documents` (+ poison) → KEDA starts the Invoice job; the follow-up job re-sends any lost message. **No Event Grid** (20 Dec) | Event Grid (one more service, provider never registered, nothing it adds) |
| Document reading | **Azure AI Document Intelligence only**: cheap Read pass, LLM classifies/splits, then prebuilt-invoice / receipt / layout per segment; results cached by file hash in `di-cache/` | PyMuPDF + vision model (confidence only self-reported) |
| Models | **One model: gpt-5-mini** (2025-08-07, 925K TPM, GlobalStandard, Foundry `accpayableproj`, Responses API). The independent check is **Python validator code** plus an accountant confirming each supplier's terms reading once; no fallback model, retries with back-off instead (20 Dec) | gpt-5.4-mini as a second checker (cost, and code checks arithmetic better) |
| Agent framework | **LangGraph**, state checkpointed in `agent.agent_runs.checkpoint_json` | Foundry Agent Service (not needed) |
| Agent tools | **In-process function calling** (Responses API tools → Python functions), no MCP server (20 Dec) | MCP adds a server, an auth surface and cost; only our two agents use the tools |
| Database | **Azure SQL Basic** (5 DTU), Entra-only login, admin Shrey | Serverless (cold starts), PostgreSQL (cost) |
| Login | **Own login**: bcrypt, own JWT, roles enforced on the server, lockout after 5 failures | Entra sign-in (needs tenant admin) |
| Email | **SMTP through a dedicated team Gmail account** (`smtp.gmail.com:587`, STARTTLS, app password as a secret), allow-listed recipients, links only (20 Dec) | Azure Communication Services (sender domain and roles; removed) |
| Images | **Azure Container Registry Basic** (approved), built with `az acr build` | GitHub Container Registry |
| Deployment | **Bicep + bash scripts in Cloud Shell**, by the lead | GitHub Actions deploy (needs an app registration and role assignments we cannot create) |
| Logging | Application Insights + SQL (`agent_calls`, `audit_events`) | Logs only |
| Users | **10**: 6 outlet staff, 2 accountants, 1 owner, 1 admin | 3 accountants |
| Approval | Accountants **only approve or reject** (reject needs a reason); the **agent prepares every version**, so no person is ever "preparer" and both accountants can approve; a rejection creates a new version; each approval is bound to the bank file's SHA-256; **only the owner** presses Run now and marks paid | Accountants editing batches (deadlock with 2 accountants) |
| Upload | **Flat folder upload through the app**, any time; subfolders flattened; **the agent assigns the category** | Category folders |
| Payment run | **Weekly**, Monday 09:00 UAE (cron `0 5 * * 1` UTC), pays everything due by run date + 7 days, cash limit **AED 150,000** (settings) | Monthly only |
| Terms | Both readings of "30 days end of month" supported; ambiguous ones (Bean Route CR-014) flagged `TERMS_AMBIGUOUS` and decided once by a person | Guessing |
| Bank file | Own format **UC3-BULK-1** (H/P/T lines, trailer SHA-256), IBAN mod-97 checked (`tools/bank_file.py`) | A real bank's format |
| Petty cash | Never paid by bank transfer | |
| Excel "per month" | Grouped by **document date** (Blob month is only the upload month) | |

### 4.2 Decisions made while building (15–16 Dec 2026)

| When | Decision | Why |
|---|---|---|
| 15 Dec (0.3.x) | Releases as full zips applied with rsync in Cloud Shell, committed to GitHub | Before the team split; replaced by pull requests in 0.6.0 |
| 15 Dec | `go-sqlcmd` installed by the scripts; SQL firewall opened only for the Cloud Shell's IP during a script | Cloud Shell has no modern sqlcmd; no permanent firewall holes |
| 16 Dec (0.4.0) | **20 tables instead of 40**, all rules still enforced by the database (FKs, CHECKs, unique indexes, 2 triggers); old database emptied with `reset-db.sh` and rebuilt | The team asked for ≤ 20 tables; only generated data was in it |
| 16 Dec (0.4.0) | Money always positive; `doc_type` / `line_type` / `source_type` gives the direction; text ids `outlet-01`, `CR-001` kept | Simpler checks; generated data unchanged |
| 16 Dec (0.4.1) | **Keys mode** (`UC3_AUTH_MODE=keys`): apps use service keys kept as Container Apps secrets instead of role assignments | We are Contributor and cannot assign roles; Ananya could not give RBAC Administrator (details in section 6) |
| 16 Dec (0.4.2) | Proof job and `status.sh` fixes; **Phase 3 proof passed** (SQL, Blob, queue, both models, Document Intelligence; email skipped until the allow-list has addresses) | |
| 16 Dec (0.5.0) | Website rebuilt in **React + Vite**; nginx passes `/api/` to ap-api (same address, no CORS); token in sessionStorage | One address for users; simpler security |
| 16 Dec (0.5.0) | Intake gate reason codes = the generated data's codes; HEIC stored as JPEG; "retry" instead of HTTP 409 when another outlet's original is still uploading | Tested on all 265 files |
| 16 Dec (0.6.0) | Work split into 4 tracks with folder ownership; **writes only through `uc3common/books/`** (owners: P1 base, P2 documents/invoices/reviews, P3 batches/approvals/payments); API route modules per screen owned by P4; `changes/unreleased/` instead of editing `CHANGES.md` | Parallel work without merge conflicts |

---

## 5. Architecture and end-to-end flow

### 5.1 What runs in Azure (resource suffix `pzhlfs`)

| Component | Azure name | Code | What it does |
|---|---|---|---|
| Website | Container App `uc3ap-web` (external) | `services/web/` | React app served by nginx; `/api/…` passed to ap-api. Pages: Sign in, Upload, Uploaded files, Users (admin), My account; Phases 7-9 add Review, Payment run, Approvals |
| API | Container App `uc3ap-api` (external) | `services/api/` | FastAPI: sign-in, users, outlets, uploads + intake gate (built); review and batch routes (Phases 7, 9) |
| Mock accounting | Container App `uc3ap-mock-acc` (**internal only**) | `services/mock/` (`SERVICE_NAME=mock-accounting`) | Read API over suppliers, invoices, payments |
| Mock stock | Container App `uc3ap-mock-stock` (**internal only**) | same image (`SERVICE_NAME=mock-stock`) | Read API over goods received (GRNs) |
| Invoice Agent | Job `uc3ap-job-invoice` | `services/worker/uc3jobs/invoice/` | Queue-triggered (KEDA, polls every 30 s), up to 4 in parallel, 0.5 vCPU / 1 GB, 15-min timeout. Today: placeholder that logs messages |
| Payment Agent | Job `uc3ap-job-payment` | `…/uc3jobs/payment/` | Cron Monday 05:00 UTC + owner's Run now. Today: placeholder |
| Follow-up | Job `uc3ap-job-followup` | `…/uc3jobs/followup/` | Every 15 min: housekeeping, reminders, close-out after mark-paid. Today: placeholder |
| Proof | Job `uc3ap-job-proof` | `…/uc3jobs/proof.py` | Manual: tests every connection (`status.sh --prove`) |
| Environment | `uc3ap-cae` | | Consumption plan; scale to zero |
| Storage | `uc3apstpzhlfs` | | Containers `documents`, `outputs`, `archive`, `di-cache`; queues `new-documents`, `payment-runs` (+ `-poison`), laptops: `new-documents-local`, `payment-runs-local` |
| SQL | `uc3ap-sql-pzhlfs` / db `uc3ap` | `db/` | 20 tables; Entra-only; admin Shrey |
| Key Vault | `uc3ap-kv-pzhlfs` | | Used only in identity mode (JWT key); unused in keys mode |
| Registry | `uc3apacrpzhlfs.azurecr.io` | | Images `uc3/web`, `uc3/api`, `uc3/mock`, `uc3/worker`; tag = Git commit (8 chars) |
| Email | team Gmail account (SMTP) | `uc3jobs/email.py` | `UC3_SMTP_USER` and allow-list in `infra/config.env`; app password only as the `smtp-password` secret of the payment, follow-up and proof jobs (and in `.env.local` during Stage A). The old ACS resources can be deleted by P1 |
| Logs | `uc3ap-law`, `uc3ap-appi` | `uc3common/telemetry.py` | 30 days, 0.5 GB/day cap |
| Identities | `uc3ap-id-{web,api,mocks,invoice,payment,followup}` | | One per part; used for SQL in both modes |
| Models | Foundry `accpayableproj` (`https://accpayableproj.services.ai.azure.com/openai/v1/`) | `uc3jobs/ai.py` | gpt-5-mini only |
| Document Intelligence | `acc-pay-proj-doc-int-777` (Central India), API 2024-11-30 | `uc3jobs/ai.py` | prebuilt-read / invoice / receipt / layout |
| URLs | web `https://uc3ap-web.ashycoast-2bb6cf0c.southindia.azurecontainerapps.io`; API same host with `uc3ap-api` | | |

One worker image runs every job (`python -m uc3jobs <invoice-agent|payment-agent|followup|proof>`);
one mock image serves both mocks. Settings reach containers as environment variables from Bicep;
business settings live in `core.settings`. The resource group is shared with other interns' projects;
our scripts never touch their resources.

### 5.2 Invoice flow
1. Outlet staff sign in and upload files or a folder (website batches 10 files per request).
2. **ap-api** runs the 14-check intake gate, claims the file by SHA-256 in `intake.files`, writes the
   original once to `documents/<outlet_id>/<yyyy-mm>/<UPL-code>/<F-code>.<ext>` and sends a queue
   message (`docs/CONTRACT.md` §1). *(built, 0.5.0)*
3. **Invoice Agent** (Phase 6) per file: Document Intelligence Read → LLM classifies and splits into
   documents → prebuilt model per document → LLM extracts with per-field confidence → supplier match →
   duplicate checks → VAT/total recomputed by tools, checked by the second model and the validator →
   flags → status → booking → Excel rebuilt for the affected outlet-months. Checkpoint after each step.
4. Flagged documents appear in the **Review** screen (Phase 7); an accountant fixes or accepts →
   *reviewer_fixed* → payable.

### 5.3 Payment flow
1. Weekly (or the owner's Run now): payable invoices, credits, terms, bank details, deliveries,
   statements and payments are read.
2. Due dates (worker model + checker model + validator), amounts and credits, three-way reconciliation
   (every difference explained), selection within the cash limit with a reason per supplier, hard checks.
3. New batch version with lines; files to `outputs/batches/<batch>/v<n>/` (bank CSV, approval pack PDF +
   XLSX, SOA per supplier, reconciliation XLSX); status *pending_approval*; email to the accountants.
4. Accountant A approves; B approves — or one rejects with a reason → the agent builds a new version.
5. Owner downloads the bank file (hash re-checked), pays it in the bank portal **outside the system**,
   then marks paid with the bank reference and a result per line.
6. Follow-up posts payments and allocations, sets invoices paid / partially paid, reopens failed lines,
   archives to `archive/batches/<batch>/`. Next week's run continues from the data.

Worked example used in the design: batch **B-2026-W52**, run Monday 21 Dec, pay-until 28 Dec, v1 AED
149,820.60 to 22 suppliers, rejected by Accountant B (Gulf Meat agreed price), v2 AED 149,646.60, one
bank line failed (Al Bayan Gas, account closed).

---

## 6. Azure access: RBAC, and the keys-mode alternative we implemented

**The problem.** Shrey's role is **Contributor** on the resource group. Contributor can create and
manage resources (control plane) but cannot use the data inside them (data plane: read blobs, call
models, send email) and **cannot assign roles**. Managed identities need data-plane roles to work.
`scripts/roles.sh --emit` produced `roles-for-admin.sh` with **27 role assignments** (23 for the app
identities, 4 for the developer). Ananya said RBAC Administrator cannot be given on the resource group
and agreed to try running the file; it has not been run yet.

**Why RBAC is the better design** (for discussions): the agents' tool list limits what the *model* may
ask for; RBAC limits what the *program* can do in Azure (for example the Invoice Agent can only read
`documents`, cannot send email, cannot touch bank files). With keys, whoever holds a key has full
control of that service.

**What we did (0.4.1, keys mode).** A switch in `infra/config.env`: `UC3_AUTH_MODE="keys"`.
- The Bicep deployment reads each service key itself (`listKeys`) and stores it as a **Container Apps
  secret** of only the apps that need it. Keys never pass through Cloud Shell, files, outputs or chat.
- Which app gets which key: web, mocks → registry only; api → registry, storage, login key; invoice →
  registry, storage (+ queue trigger), models, Document Intelligence; payment → registry, storage, models,
  email; follow-up → registry, storage, email; proof → all except the login key.
- The registry's admin login is on (to pull images without AcrPull); storage key access is on.
- **SQL still uses managed identities** in both modes: database users were created inside the database
  (`migrate.sh`), which needs no Azure role. UPDATE/DELETE are denied on `audit` and `workflow.approvals`.
- The login signing key is a Container Apps secret of the API (Key Vault needs a role to read).
- Code picks identity or key in one place: `services/common/uc3common/auth.py`.
- `scripts/rotate-keys.sh` renews every key and redeploys (after the demo, or if a key may have leaked).
- **To switch back:** Ananya runs `roles-for-admin.sh` → set `UC3_AUTH_MODE="identity"` → `deploy.sh infra`,
  `set-secrets.sh`, `deploy.sh apps`. No code change.
- Documented as a known limitation in `docs/phase3/DEPLOYMENT.md`.

**Teammates and Azure:** teammates need **no Azure access** to build and test their parts (they work
with fakes and recorded data locally); only the lead deploys. Optional asks to Ananya that would help:
give teammates **Reader** on the resource group (to see logs) and
**Cognitive Services OpenAI User** on Foundry (to try prompts with their own `az login`, no keys).

---

## 7. Azure state (16 Dec 2026)

| Item | State |
|---|---|
| Infrastructure (34 resources) | ✅ deployed (`deploy.sh infra`), keys mode |
| Database | ✅ 20 tables + V010 settings; 25 suppliers, 75 aliases, 10 users, 222 history invoices, 73 payments, 888 GRN lines (369 GRNs) |
| Images and apps | ✅ our images running (0.5.0 after `deploy.sh images` + `apps`) |
| Admin account | ✅ `admin@uc3-demo.test` active (password set with `set-admin-password.sh`) |
| Phase 3 proof | ✅ PROOF PASSED (email skipped) |
| Phases 4 + 5 live | ✅ sign-in, users, upload page; files land in Blob and `intake.files` (status "Waiting for the Invoice Agent" until Phase 6) |
| Event Grid | ✖ dropped (20 Dec): ap-api sends the queue message, always |
| Email allow-list | ⏳ empty: needs 3 team inboxes |
| Role assignments | optional now (keys mode) |

Cloud Shell is ephemeral: each session `gh auth login` (open github.com/login/device yourself),
`git clone https://github.com/shrey-parkar/uc3-ap-agents.git ~/uc3-ap-agents`, `git config user.name/email`.

---

## 8. Database (20 tables, 7 schemas)

`core` (outlets, users, settings) · `accounting` (suppliers, supplier_aliases, invoices, invoice_lines,
statement_lines, payments, allocations) · `intake` (files, documents) · `stock` (goods_received_lines) ·
`workflow` (review_items, batch_versions, batch_lines, approvals) · `agent` (agent_runs, agent_calls) ·
`audit` (audit_events). Column-level description: **`docs/DB_CONTEXT.md`**. Migrations
`db/migrations/V001…V010`, seeds `db/seed/S001` (master data) and `S002` (history). Applied migrations
are recorded in `dbo.schema_migrations`; `migrate.sh` runs only new ones; a new migration is a new file
`V011__…sql` (never edit an applied one).

Enforced by the database: one accepted original per file hash and one per outlet; one booking per
document; supplier + number + type unique while live; `0 ≤ amount_settled ≤ total`; an invoice in one
live batch and paid once per version; total ≤ cash limit; one live version; approvals only by
accountants, tied to the bank-file hash, slots 1/2, reject reason ≥ 15 chars; triggers: *approved* needs
two approvals and no reject, approvals only while pending, bank file fixed after submission;
*marked_paid* only by the owner after download; case-insensitive unique aliases; `dedupe_key` on audit
events; CHECK lists on every status. Status moves: `data/master/status_machines.json` (also used by code
through `uc3common/books/base.py`).

---

## 9. Intake gate and duplicates (built in 0.5.0)

14 checks by content (not by file name): system file → ignored; empty; over 10 MB; not PDF/JPEG/PNG/
TIFF/HEIC (`unsupported_type` or `type_mismatch`); damaged; password-protected PDF; over 30 pages; PDF
with scripts/attachments; blank PDF; image under 500 px; image over 50 MP; under 2 KB; upload over 500
files / 1 GB. Rejected files get a row with the reason and no blob.
Duplicates: same outlet already has the bytes → *already uploaded*; another outlet has them → *copy of
another outlet's file* (row, no blob, queue message so the Invoice Agent flags it); two outlets at the
same moment → the unique index decides; original still uploading → the browser retries.
Further duplicate layers in Phase 6: LLM content check (re-scans with different bytes), per-supplier
lock around check + booking, the database's live-number index, and a re-check before the bank file.
Verified on all 265 generated files (250 accepted, 2 cross-outlet copies, 1 already uploaded, 10
rejected, 2 ignored).

## 10. Invoice Agent (Phase 6, P2)

Model tools (read and calculate only): `di_read`, `di_analyze`, `search_suppliers`, `get_supplier`
(no bank details), `find_similar_documents`, `calc`, `round_money`, `days_between`, `get_goods_received`.
Done by code: validation, locking, booking, review items, Excel. Status: *extracted* (all checks pass),
*needs_review* (any field ≤ 0.85, any mismatch, unknown supplier, duplicate suspicion), *error*,
*reviewer_fixed* after a person's fix. Flags: `data/master/flags.json` (23 codes). Extraction structure:
`schemas/extraction.schema.json` (money as 2-decimal strings; per-field confidence). Interface:
`docs/CONTRACT.md` §1.

## 11. Payment Agent (Phase 8, P3)

Model tools: `list_payable_invoices`, `get_supplier_terms`, `get_credit_notes`, `get_goods_received`,
`get_statement`, `get_payments`, `calc`, `add_days`, `end_of_month`, `days_between`, `round_money`,
`get_cash_limit`. Done by code: saving the version and lines, hard checks, files, email. Hard checks:
total ≤ cash limit; only open/partially paid invoices from extracted or reviewer-fixed documents; no
invoice twice or already paid; amounts match recalculation; bank details only from the supplier record,
IBAN valid, no bank change in the last 14 days; no negative net payment. Reconciliation difference
types: MISSING_INVOICE, UNAPPLIED_CREDIT, PRICE_DIFFERENCE, RECEIVED_NOT_INVOICED,
INVOICED_NOT_RECEIVED, STATEMENT_UNKNOWN_PAYMENT, NOT_ON_STATEMENT. Terms catalogue:
`data/master/payment_terms.json`; expected due dates for the test data: `tools/gen/terms_truth.py`;
bank file writer: `tools/bank_file.py`. Interface: `docs/CONTRACT.md` §3.

## 12. Approval, payment and close (Phase 9, P3 + P4)

Approve: accountant, version pending, not already decided, hash seen = stored = recomputed; second
distinct approval → *approved*. Reject: reason ≥ 15 characters → *rejected* → the agent builds a new
version. Download: owner only, approved, every line re-checked, streamed by ap-api (no public link).
Mark paid: owner only, after download, bank reference + result per line. Close-out (follow-up job, safe
to repeat): payments, allocations, statuses, failed lines reopened, credits applied, archive, email
summary. Reminders: approvers after 1 day, owner after 3 days, download after 1 day, mark-paid after 2
days; never twice a day (`dedupe_key`). Interface: `docs/CONTRACT.md` §4.

## 13. Ground rule 2 (every figure shows its working, checked independently)

1. The **worker model** (gpt-5-mini) computes using generic tools (`calc`, `add_days`, `end_of_month`,
   `days_between`, `round_money`) and records its working.
2. **Validator code** recomputes every figure independently and only compares (VAT, totals, due dates
   from the terms rule, cash limit, bank file); an accountant confirms each supplier's terms reading
   once (TERMS_CONFIRM), after which code applies it. Sanity limits apply. (One model since 20 Dec.)
3. Disagreement → one retry → review item or exclusion. **Code never auto-corrects.**
Open point: confirm with Uttam that validator code plus the accountant's one-time confirmation counts
as the independent check.

## 14. Security

Own login (bcrypt, JWT, lockout, uniform error messages); server-side roles (staff see only their
outlet; accountants cannot upload; only admin manages users); keys only as Container Apps secrets (keys
mode) or managed identities; email allow-list; links only in emails; SHA-256 on the bank file at approve
and download; prompt-injection defence (document text is data; no dangerous tools; schema-validated
outputs; instruction-like text flagged); parameterised SQL only; nginx security headers (CSP, no
framing); tests that scan for secret-shaped strings and for keys in logs.

## 15. Logging and cost

App Insights (requests, dependencies, exceptions) + SQL: `agent.agent_runs` (one per run, checkpoint),
`agent.agent_calls` (every model and tool call: tokens, cost, latency), `audit.audit_events` (every human
action and email). Helpers: `services/worker/uc3jobs/audit.py`. Cost per call = fresh input × price +
cached × cached price + output × price, × ₹95 (`uc3common/pricing.py`). Prices per 1M tokens: gpt-5-mini
$0.25 / $0.025 / $2.00 (the only model). Guards: daily spend cap (setting),
per-document call limit, DI cache.

## 16. Data

- **Master data** (`data/master/`, generated by `tools/generate_master_data.py`): company, 6 outlets
  (MAR Dubai Marina, DTN Downtown, MLL City Mall, AUH Abu Dhabi Corniche, JBR JBR Walk, SHJ Sharjah Al
  Majaz), 4 fictional banks, 25 suppliers CR-001…CR-025 with terms text, 75 aliases, unknown supplier
  "Golden Spoon", 8 petty-cash merchants, 10 users (inactive until a password is set).
- **Generated documents** (`tools/gen/build.py`, deterministic, not committed: run it to get
  `data/generated/uploads/`): **265 files**, split **212 build / 53 test** (held out; `manifest.csv`
  column `split`), 10 layouts, digital/scanned/photo/TIFF/HEIC, 12 bad files, **33 seeded problems**.
  Ground truth per file: `data/generated/labels/` (`schemas/label.schema.json`, `docs/phase1/09_labels.md`).
  15-file Document Intelligence comparison list: `data/generated/di_comparison_sample.txt`.
- **History** in the database: Oct–Nov 2026, 222 invoices, 73 payments, 369 GRNs; December documents
  are the uploads; statements dated 10 Dec.

## 17. Repository

Full tree with owners: `docs/WORK_PLAN.md` §3. Checks: `python -m pytest -q` (202 tests in 0.6.0),
`python tools/check_sql.py`, `npm run build` in `services/web/app`, Bicep build, `shellcheck`.

## 18. Phase plan

| Phase | Content | Status / owner |
|---|---|---|
| 0–2 | Design, master data, synthetic data | Done |
| 3 | Azure infrastructure, scripts, proof | **Done** (proof passed) |
| 4 | API, sign-in, users, mock systems | **Done** (0.5.0, live) |
| 5 | Upload page and intake gate | **Done** (0.5.0, live) |
| 6 | Invoice Agent + housekeeping | P2 (agent), P1 (housekeeping, `books/base.py`) |
| 7 | Review screen | P4 (routes + page), P2 (`books/reviews.py`) |
| 8 | Payment Agent | P3 |
| 9 | Approvals, download, mark paid, close | P3 (`books/batches|approvals|payments.py`, close-out, reminders), P4 (routes + pages) |
| 10 | Evaluation on the 53 held-out files | P2 + P3 (scores), P4 (runner + report), P1 (runs it in Azure) |
| 11 | Hardening, demo, stop/cleanup | P1 (with everyone) |

## 19. Evaluation and demo

Harness compares system results (SQL + Excel) with labels: per-field exact match after normalisation;
VAT/total; duplicates precision/recall (target recall 100%); supplier match (≥ 98%); due dates (100% on
clear terms, ambiguous flagged); reconciliation differences found; autonomy rate (≥ 75%); cost per
document (≈ ₹4–6) and per batch (≈ ₹40); status within `acceptable_statuses`. Tune on the 212 build
files only; run the 53 test files once at the end; disclose any re-run. Demo: the 4 brief scenarios on
the live URLs after a reset, plus extras (Arabic supplier, bad file, ambiguous terms, cost view).

## 20. Open items

- Lead: email allow-list (3 inboxes); add teammates as GitHub collaborators and in `CODEOWNERS`;
  `books/base.py` is in; DI fixtures for P2 (WORK_PLAN §6, P1 step 2).
- Ananya (optional): Reader + OpenAI User for teammates; the role file from `roles.sh --emit`.
- Uttam: validator counts as validation?; weekly vs monthly demo batch (weekly + setting assumed);
  agent-assigned category instead of wrong-folder detection OK; own bank file format OK; petty cash never
  paid by bank OK; MCP not used OK; one model + validator code OK (20 Dec).
- Improvement: batch files in their own `payments` container (Phase 11).

## 21. Lessons from deployments (all fixed)

go-sqlcmd prints `Version: v1.11.0` and has no `-f`; Azure SQL compares text case-insensitively
(alias collision); what-if/deploy are silent for minutes; `gh auth login` cannot open a browser in Cloud
Shell (open github.com/login/device yourself); pushing GitHub Actions files needs `gh auth refresh -s
workflow`; Azure CLI prints booleans as `true` or `True` (scripts accept both); a proof result with a
non-JSON value was not saved (details are now always text); first push needs `git branch -M main`.

## 22. Glossary

AP accounts payable · GRN goods-received note · SOA statement of account · TRN UAE tax number · DI
Document Intelligence · SMTP mail-sending protocol (Gmail) · ACR Container Registry · RBAC role-based access ·
managed identity Azure identity for an app, no password · Contributor manages resources, cannot use their
data or grant roles · keys mode our alternative to role assignments · LangGraph agent framework with
checkpoints · KEDA starts jobs from the queue · Bicep infrastructure as code · what-if deployment preview ·
cash limit maximum of one run · batch / version one weekly run / one prepared version of it · tie-out
books + explained differences = statement closing balance · PR pull request · CODEOWNERS file naming who
reviews which folder.
