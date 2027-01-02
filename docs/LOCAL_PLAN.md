# LOCAL PLAN: Stage A, the whole project running on our laptops

> Shared by all four Claude threads. **This file overrides `docs/WORK_PLAN.md` §5 (deploying) and §7
> (timeline) until Stage A is finished.** Everything else in WORK_PLAN (who owns which folder, the step
> lists per person, GitHub rules, PR checklist) stays valid. Read together with `docs/PROJECT_CONTEXT.md`,
> `docs/CONTRACT.md` and `docs/DB_CONTEXT.md`. Decided 16 Dec 2026, release 0.6.0 + CI; updated for 0.7.0
> (20 Dec: no Event Grid, SMTP email, one model, `python dev.py` to run everything; steps in `docs/LOCAL_RUN.md`).

---

## 0. The decision in five lines

1. **Stage A (now):** the whole project runs **on our laptops**: React on `localhost`, FastAPI on
   `localhost`, the agents and the follow-up job as Python processes on the laptop. They **use the real
   Azure services** (Azure SQL, Document Intelligence, Foundry models, email, and Blob/Queue storage).
   Nothing new is deployed to Container Apps.
2. **Stage B (after the Stage A gate, §8):** the same code is deployed to Azure (images, Container Apps,
   jobs), then CD. **No code is rewritten for Azure; only settings differ** (`.env.local` on a laptop,
   Bicep settings in Azure). That is why what works locally also works in Azure.
3. **Same repository** (`shrey-parkar/uc3-ap-agents`). Phases 0–5 stay as they are, the Azure resources
   stay (they scale to zero and cost almost nothing while idle), CI keeps checking every PR.
4. **Paused until Stage B:** daily deploys, the CD pipeline, role-assignment requests to Ananya.
5. **Everything is real for everyone:** one shared database `uc3ap`, the real storage, live Document
   Intelligence, live models, real email (allow-list only). No recordings, no emulators, no copies.
   Each agent or job runs only from its owner's laptop (§3).

---

## 1. What runs where

| Part | Stage A (laptop) | Stage B (Azure) |
|---|---|---|
| Website (React) | `python dev.py start` → http://localhost:5173 (Vite sends `/api` to the local API) | Container App `uc3ap-web` |
| API (FastAPI) | same command → http://localhost:8000 (docs at `/docs`) | Container App `uc3ap-api` |
| Mock accounting / mock stock | same command → both on http://localhost:8101 | `uc3ap-mock-acc` / `uc3ap-mock-stock` (internal) |
| Invoice Agent | `python dev.py start invoice` (polls `new-documents-local` every 10 s) | Job, queue-triggered (KEDA) |
| Payment Agent | `python dev.py start payment` (polls `payment-runs-local`; the owner's **Run now** puts a message there) or `python dev.py run-payment` | Job, started by a message on `payment-runs` (KEDA) |
| Follow-up | `python dev.py start followup` (every 15 min; also sends the scheduled payment-run message on the owner's payment day) | Job, every 15 min |
| Azure SQL | **`uc3ap`, shared by all four**, signed in with your own `az login` (Entra) | `uc3ap` via managed identities |
| Blob + Queue | **real storage `uc3apstpzhlfs`**, queues `new-documents-local`, `payment-runs-local` | `uc3apstpzhlfs`, queues `new-documents`, `payment-runs` |
| Document Intelligence | **live** | live |
| Model (gpt-5-mini) | **live** | live |
| Email (SMTP, team Gmail) | **live**, only to addresses on the allow-list | live |

## 2. Access: how each laptop reaches the Azure services

Every laptop has its own `.env.local` (copied from `.env.local.example`, **git-ignored, never
committed**). It holds the same setting names the Azure apps use (`SQL_SERVER`, `STORAGE_ACCOUNT`,
`OPENAI_BASE_URL`, `DOCINT_ENDPOINT`, `SMTP_USER`, `EMAIL_SENDER`, `EMAIL_ALLOW_LIST` …),
so no code changes between laptop and Azure.

- **SQL:** everyone signs in with their own Parkar account (`az login`). P1 adds each teammate as a
  database user and their IP to the SQL firewall (§3). No password, no key.
- **Storage, Document Intelligence, models, email:** **decided: keys mode** (`UC3_AUTH_MODE=keys`):
  endpoints + keys in each person's `.env.local`, exactly as the Azure apps use them. The code also
  supports the other way, if roles arrive later:
  - **`identity` (optional later):** Ananya gives the three teammates' accounts the data roles on our four
    resources (*Storage Blob Data Contributor* + *Storage Queue Data Contributor* on `uc3apstpzhlfs`,
    *Cognitive Services User* on `acc-pay-proj-doc-int-777`, *Cognitive Services OpenAI User* on
    `accpayableproj`). Email needs no Azure role: it is SMTP with the team Gmail app password.
    Then `az login` is enough; no keys on any laptop.
  - **`keys` (now):** P1 gives each teammate the four secrets (storage key, model key, Document
    Intelligence key, Gmail app password) **once, in person**
    (typed or copied on their laptop, never through chat, WhatsApp or email); they go only into that
    person's `.env.local`. After Stage A, P1 runs `./scripts/rotate-keys.sh`, which makes every copied
    key useless, and replaces the Gmail app password by hand (see the top of that script).
- Rules for keys mode: never in a file other than `.env.local`, never in a screenshot, a terminal
  recording, a commit or a Claude thread; a lost laptop or a leaked key → tell P1 at once → rotate.
- **Cost guard:** live calls cost money for every run by every person. There is no automatic daily cap
  (removed in 0.8.0): every run's cost is in `agent.agent_runs.cost_inr` and on the admin Overview; P1 checks it
  each evening; Cost Management in the Azure portal shows the real bill.
  Test on a few files at a time; the full 53-file evaluation run is done once, by P1 (L6).
- **Email:** only the allow-list addresses (`infra/config.env`), so test emails can only reach the team.

## 3. Sharing one database and one storage account

Each person works on a different part (§5), so the four of you rarely do the same thing at the same
time. One simple rule covers the rest: **each agent or job runs from its owner's laptop only.**

| Process | Runs on | Why |
|---|---|---|
| Website, API, mocks | everyone's laptop (each person's own copy) | each person tests their own screens and routes |
| Invoice Agent watcher | **P2** (P1 in L6) | it takes every upload from the shared queue `new-documents-local`; two watchers with different code would split the files between them |
| Payment Agent | **P3** (P1 in L6) | it builds the batch for all payable invoices |
| Follow-up (reminders, close-out) | **P1** | it acts on everyone's rows and sends emails |

Why `new-documents-local`: the Azure invoice job (still deployed from Phase 5) listens to
`new-documents` and would take the laptops' uploads away. `.env.local.example` sets
`QUEUE_NAME=new-documents-local` (P1 creates that queue once), so Azure and the laptops never meet.

Two habits:
- **Uploads are shared.** A file uploaded once is a duplicate for everyone after (that is the duplicate
  check working). When you need a "first time" upload of a file someone already used, say so in the team
  chat and P1 resets, or pick another file.
- **Before running something big** (many files, a payment run), say so in the team chat, so nobody is
  surprised by new rows or emails.

Resetting: `uc3ap` is reset only by P1, with the team's OK (`reset-db.sh` + `migrate.sh` re-creates the
20 tables, seeds and history). P1 resets it once before L6 so the integration run starts clean.

## 4. Running it (after L0)

```powershell
cd C:\dev\uc3-ap-agents          # never inside OneDrive
.\.venv\Scripts\Activate.ps1
.\scripts\local\setup.ps1         # once: checks Python, Node, Azure CLI, installs packages, creates .env.local
az login                           # your own Parkar account (SQL)
.\scripts\local\start-all.ps1     # opens one terminal per part: API, 2 mocks, web (agents/jobs: owner only, §3)
```
Then open http://localhost:5173 and sign in. Stop everything with `.\scripts\local\stop-all.ps1`.
Single parts: `.\scripts\local\start.ps1 api|web|mocks|invoice|followup|payment`.

Watching it work:
- **SQL:** VS Code extension *SQL Server (mssql)* → server `uc3ap-sql-pzhlfs.database.windows.net`,
  your database, authentication *Microsoft Entra ID*. Ready-made queries: `scripts/local/queries.sql`.
- **Blob/Queue:** *Azure Storage Explorer*, signed in with your account (identity mode) or attached
  with the account key (keys mode).
- **Agents:** each run and each model/tool call is in `agent.agent_runs` / `agent.agent_calls`.
- **Emails:** the real inboxes on the allow-list.

## 5. Phases of Stage A, with "done when"

The step lists per person are WORK_PLAN §6. Below is where each one runs and how it is checked
locally. "Dev run" in WORK_PLAN now means **running it yourself on localhost**, not a deploy.

### L0 Local runtime (P1, day 1, before the others need it)
- Settings: `.env.local` loading when not in Azure; queue `new-documents-local` (+ `-poison`) created.
- `uc3jobs`: `invoice-agent --watch`, `followup --every N`, `payment-agent` run by hand.
- Vite already sends `/api` to `http://localhost:8000` (`vite.config.js`); check sign-in cookies/CORS on localhost.
- `scripts/local/` (`setup.ps1`, `start-all.ps1`, `start.ps1`, `stop-all.ps1`, `queries.sql`), `.env.local.example`, `local/` git-ignored.
- `scripts/add-teammate.sh` (Cloud Shell, P1): database user + SQL firewall IP for one teammate; the four role assignments to send to Ananya, or the key hand-over in person (§2).
- Email allow-list with the team's inboxes.
- `docs/LOCAL_RUN.md` quick start.

*Done when:* on P1's laptop, an upload on localhost creates rows in `uc3ap`, a blob in the real storage
and a queue message that the local invoice watcher picks up; the same on one teammate's laptop with
their own login. CI green.

### L1 Intake checked locally (P4 leads, everyone runs it once)
Already built in Phase 5; now proven on localhost. Checklist (`docs/phase45/LOCAL_CHECKS.md`, P4 writes it):
one valid PDF · a folder of 20 files (sent 10 per request) · same file again (*already uploaded*) · same
file from another outlet (*cross-outlet copy*) · junk / empty / too large / wrong extension / extension
that does not match the content / damaged / password-protected / active content / too many pages / blank
page / low resolution / upload limit · HEIC turned into JPEG · staff see only their own outlet ·
accountant cannot upload · wrong password 5 times locks for 15 min.
For each: what the screen shows, the `intake.files` row, the blob path, the queue message.
*Done when:* every line ✅ on P4's and P1's laptops.

### L2 Invoice Agent (P2), WORK_PLAN §6 P2 steps 1–6
Unit tests with fakes first, then on localhost with live Document Intelligence and models, a few files at a time.
*Done when:* uploading build files on localhost ends each in the right status with fields, supplier,
duplicates and flags in SQL, and the Excel files in `outputs/`; scores from `score_invoice.py`.

### L3 Review screen (P4 + P2), WORK_PLAN P4 steps 2–3, P2 step 7
*Done when:* on localhost an accountant opens a flagged document, sees the page image and the fields,
fixes or accepts, and the invoice becomes *reviewer_fixed* → payable.

### L4 Payment Agent (P3), WORK_PLAN §6 P3 steps 1–6
*Done when:* `python -m uc3jobs payment-agent` (or **Run now**) on localhost produces a
*pending_approval* version with lines, the 4 files in `outputs/`, a reason per supplier, every
reconciliation difference explained, and the email to the accountants.

### L5 Approve, pay, close, reminders (P3 backend + P4 screens + P1 live email)
*Done when:* on localhost: approve by two different accountants · reject with a reason → v2 · owner
downloads the bank file (hash re-checked) · marks paid with a failed line · follow-up posts payments,
reopens the failed line, archives · reminders arrive at the set times (`--every 1` with shortened
reminder settings for the test).

### L6 Integration on P1's laptop, everything live (all four watching)
`main` only, database `uc3ap` reset first. Run the whole story from the uploads to *paid and
closed*, the 4 demo scenarios, then the evaluation on the 53 held-out test files (WORK_PLAN step 8 for
P2/P3/P4, run locally by P1). Note any change needed and fix it with normal PRs.

## 6. Day plan (from Thu 17 Dec)

L0 + L1 take 1–2 days. The agents still need the effort estimated in WORK_PLAN (≈ 8 working days);
running locally removes deploy waiting, it does not remove the work.

| Day | P1 | P2 | P3 | P4 | End of day |
|---|---|---|---|---|---|
| 1 | L0 runtime, collaborators, teammate access (§2–3) | setup; read; DI comparison | setup; read; terms.py | setup; read; L1 checklist draft | P1 local upload works |
| 2 | L0 done for teammates; allow-list | DI decision; books P2 | terms done; books P3 | **L1 on localhost**; Review page (fake data) | everyone runs the app locally |
| 3 | housekeeping; merges | graph offline | select, reconcile | routes_review | L1 ✅ |
| 4 | merges; support | first 20 files on localhost | bank file, pack, SOA | payment pages (fake data) | first bookings in SQL |
| 5 | live runs | 212 build files, Excel | graph, email | routes_batches | L2 metrics v1 |
| 6 | Run now (owner button) | review rules | first version locally | approvals pages | L3 ✅, L4 ✅ |
| 7 | merges; support | support | close-out, reminders | eval tools | L5 ✅ |
| 8 | **L6 integration + evaluation** | invoice scores | payment scores | report | Stage A gate (§8) |

Daily: 10:00 stand-up (15 min). P1 merges green PRs during the day; everyone pulls `main` each morning.

## 7. Day-1 setup for every person

1. Accept the GitHub invitation. Install Git, Python 3.12, Node 22, Azure CLI, VS Code.
2. `mkdir C:\dev; cd C:\dev; git clone https://github.com/shrey-parkar/uc3-ap-agents.git; cd uc3-ap-agents`
3. `python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements-dev.txt -r requirements-gen.txt`
4. `python tools/gen/build.py` (creates the 265 test documents locally; never commit them), then
   `python -m pytest -q` → all green.
5. Send P1 your Parkar email and your public IP (https://ifconfig.me) for SQL access.
6. After L0 is merged: `.\scripts\local\setup.ps1`, `az login`, `.\scripts\local\start-all.ps1`.
7. First PR: `changes/unreleased/<your-branch>.md` and your name in WORK_PLAN §1. See CI run.

## 8. Stage A gate → Stage B

Stage B starts only when all are ✅, checked on P1's laptop with everything live:
L1 checklist · L2 statuses and scores · L3 review fixes · L4 version with files and explanations ·
L5 approvals, payment, close, reminders, emails · evaluation report · CI green on `main` ·
no keys or `.env.local` in Git history.

**Stage B (P1, with everyone testing):** `migrate.sh` on `uc3ap`, `deploy.sh images`, `deploy.sh apps`,
`status.sh --prove`; repeat the L6 run on the Azure URL; then CD (`deploy.yml` starts only after CI
succeeds on `main`, OIDC identity `uc3ap-id-github`, one role from Ananya, `docs/CICD.md`); then
hardening, key rotation, demo (WORK_PLAN P1 step 9).

## 9. Why one repository, and when RBAC and CI/CD happen

- **Same repository:** the code was built to run in both places (when it is not inside Azure it signs
  in with `az login` and reads settings from the environment). Phases 0–5 (database, intake gate, API,
  website, 200 tests, CI) are needed locally too; a new repository would redo them and lose the history.
- **CI:** already active, unchanged: every PR is tested in Stage A.
- **RBAC / roles:** in Stage A only for teammates' laptops, and only if we choose identity mode (§2);
  otherwise keys in each `.env.local`, rotated after. The deploy identity's role is a Stage B item.
- **CD:** Stage B only.
