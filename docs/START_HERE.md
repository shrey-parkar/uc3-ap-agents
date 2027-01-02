# START HERE: UC3 Accounts-Payable Agents, Stage A (team of four)

> The first file for every teammate and every Claude thread. It says what this pack is, how the
> Claude Project and the four threads are set up, how the four of us share one GitHub repository
> without getting in each other's way, and what happens from today until the demo.
> State: 16 Dec 2026, release 0.6.0 + CI. Lead: Shrey (`shrey-parkar`).

---

## 1. Where we are, in eight lines

1. The project: two AI agents (Invoice Agent, Payment Agent) for a fictional UAE restaurant group,
   Al Bahar Restaurants Group LLC (6 outlets, 25 suppliers, AED, VAT 5%). Full story: `PROJECT_CONTEXT.md`.
2. **Built and working (Phases 0–5):** design, master data, 265 synthetic test documents, Azure
   infrastructure, a 20-table Azure SQL database with seeds and history, the API with sign-in and users,
   mock accounting and stock systems, the website with the upload page, and the 14-check intake gate with
   duplicate detection. PDFs are stored in Azure Blob storage. About 200 automated tests.
3. **GitHub:** `github.com/shrey-parkar/uc3-ap-agents` (private). CI (GitHub Actions, `ci.yml`) tests
   every pull request and every push to `main`.
4. **Not built yet (Phases 6–11):** the Invoice Agent, the Review screen, the Payment Agent, approvals,
   payment, close-out, reminders, the evaluation, the demo.
5. **Decision of 16 Dec: Stage A first.** We build and run **the whole project on our laptops**
   (React and FastAPI on localhost, agents as local Python), using **the real Azure services, live,
   nothing faked**: Azure SQL `uc3ap`, Blob/Queue storage, Document Intelligence, Foundry models, email.
6. **Stage B after:** the same code is deployed to Azure Container Apps, then CD. No rewrite; only
   settings differ.
7. The plan for Stage A, phase by phase and day by day: `LOCAL_PLAN.md`. Who owns which files and the
   detailed steps per person: `WORK_PLAN.md`.
8. Access: SQL with your own Parkar login (`az login`); storage, Document Intelligence, models and email
   with endpoints + keys in your own git-ignored `.env.local`, handed over by Shrey **in person**
   (`LOCAL_PLAN.md` §2).

## 2. The files in this pack (Claude Project knowledge)

| File | What it holds | Read it when |
|---|---|---|
| `START_HERE.md` | this file | first |
| `PROJECT_CONTEXT.md` | the whole project: brief, decisions (what/why/when), architecture, Azure, database, intake, both agents, approvals, ground rule 2, security, logging, data, phases | always; the single source of truth |
| `LOCAL_PLAN.md` | Stage A: what runs where, access, sharing the database, phases L0–L6 with "done when", day plan, gate to Stage B | planning and running locally |
| `WORK_PLAN.md` | the four people, folder ownership, full repository tree, GitHub rules, step lists per person, PR checklist | before writing any code |
| `CONTRACT.md` | what each part receives and produces: queue message, books functions, JSON shapes, routes | when two parts connect |
| `DB_CONTEXT.md` | the 20 tables in 7 schemas, status columns, triggers | any SQL or books code |
| `DESIGN_DETAILS.md` | the detailed Phase 1–5 designs: master data, payment terms, status machines, flags, extraction schema, file formats, mock APIs, labels, synthetic data, intake/API | building an agent or a screen |

The code itself is in GitHub. If the Claude Project offers **Add content → GitHub**, connect the
repository too (refresh it after merges). Otherwise paste the file you need from your up-to-date `main`.

## 3. Setting up the Claude Project (Shrey, once)

1. Create a Claude Project **"UC3 AP Agents"** and upload the 7 files above as project knowledge.
   If the project cannot be shared between your accounts, each person creates the same project in
   their own account with the same files.
2. Paste the **project instructions** (§6) into the project's custom instructions.
3. Each person opens **one thread** with their first message (§7) and keeps using it.
4. When one of these files changes on `main`, its owner uploads the new version to the project.

## 4. One repository, four people: how work stays separate

**Everyone clones the same repository once:**
```powershell
mkdir C:\dev; cd C:\dev                      # not inside OneDrive (it locks files)
git clone https://github.com/shrey-parkar/uc3-ap-agents.git
cd uc3-ap-agents
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt -r requirements-gen.txt
python dev.py setup                          # packages, website, your .env.local (git-ignored)
python tools/gen/build.py                    # creates the 265 test documents locally (never commit them)
python dev.py test                           # all green before you start
```
Then follow `docs/LOCAL_RUN.md`: keys in person, `python dev.py check`, `python dev.py start`.

**What keeps four people's work apart:**
1. **Own folders.** Every file has one owner (`WORK_PLAN.md` §2): P2 works in `uc3jobs/invoice/` and the
   invoice `books` files, P3 in `uc3jobs/payment/`, close-out and the batch `books` files, P4 in the
   website and the review/batch routes, P1 in everything shared (database, settings, API core, scripts,
   `.github/`). Two people never edit the same file in the same week, so there are no merge conflicts.
2. **Own branches.** One feature = one branch = one pull request, named after you:
   `p2-invoice-extract`, `p3-terms`, `p4-review-page`. You never work on `main` directly.
3. **The contract between parts.** Parts talk only through the functions and shapes in `CONTRACT.md`
   (for example P4's routes call P2's `books.reviews.resolve`). Each side can be built and tested alone,
   with a fake of the other side, until both are merged. A contract change is agreed first, in the
   stand-up, and written into `CONTRACT.md` before the code.
4. **Shared database rules.** Writes go only through `uc3common/books/`; each agent or job runs only from
   its owner's laptop (`LOCAL_PLAN.md` §3).
5. **Own notes.** Each PR adds `changes/unreleased/<your-branch>.md` instead of editing `CHANGES.md`.

**Every piece of work:**
```powershell
git checkout main; git pull                  # start from the newest main
git checkout -b p2-invoice-extract           # your branch
# ... ask your Claude thread; paste each complete file into its exact path ...
python -m pytest -q                          # green
git add <your files>; git commit -m "Invoice Agent: extraction node with confidence"
git push -u origin p2-invoice-extract
```
Then on GitHub: **Compare & pull request → Create** (a Draft PR early is fine). CI runs on GitHub
(Python tests + website build). When it is ✅, Shrey reviews and **Squash and merge**s. Everyone runs
`git checkout main; git pull` each morning, so all four have each other's merged work.

**Rules:** never push to `main`; only Shrey merges, only on ✅; never commit `.env.local`, keys,
`data/generated/`, regenerated `db/seed/`, `local/`; never paste `.env.local` or a key into Claude,
chat, WhatsApp, email or a screenshot.

## 5. From today to the demo

1. **L0, local runtime (Shrey, day 1–2):** `.env.local.example`, local start scripts, local queue
   `new-documents-local`, teammate access (SQL user + firewall, keys in person), email allow-list.
2. **L1 (P4 leads, day 2–3):** the existing upload page and intake gate proven on localhost: every
   check, duplicates, rows in Azure SQL, files in Blob.
3. **L2–L5 (days 2–7):** P2 Invoice Agent, P4 Review screen, P3 Payment Agent, then approvals, payment,
   close-out and reminders, each run and checked on localhost with the live services.
4. **L6 (day 8):** everything on `main`, run end to end on Shrey's laptop, the 4 demo scenarios, the
   evaluation on the 53 held-out files.
5. **Stage A gate → Stage B:** Shrey deploys the same code to Azure (`deploy.sh`), repeats the run on
   the Azure URL, then CD (the CI/CD guide is added in Stage B), hardening, key rotation, demo.

## 6. Project instructions (paste into the Claude Project)

> You are helping one member of a 4-person intern team build UC3 Accounts-Payable Agents.
> We are in **Stage A**: the whole project runs on our laptops (React and FastAPI on localhost, agents
> and jobs as local Python processes) using the **real, live Azure services** (Azure SQL `uc3ap`,
> storage, Document Intelligence, Foundry models, email); nothing is faked and nothing new is deployed
> to Azure until the Stage A gate (LOCAL_PLAN.md §8). Follow START_HERE.md, PROJECT_CONTEXT.md,
> LOCAL_PLAN.md, WORK_PLAN.md, CONTRACT.md, DB_CONTEXT.md and DESIGN_DETAILS.md exactly. The same code
> must later run in Azure: never hard-code localhost, laptop paths, endpoints or keys; everything that
> differs comes from settings (environment / `.env.local`). Only change files the member owns
> (WORK_PLAN.md §2); propose anything else as a separate pull request for its owner. Always give
> complete files with their full repository path, plus tests and the git and PowerShell commands
> (Windows); never zips or fragments. Never ask for, print or store keys or passwords, and tell the
> member never to paste `.env.local`. Writes only through `uc3common/books/`. Ground rule 2: worker model
> + second model + validator code; code never silently corrects a model. Use Decimal for money.
> Explain step by step; the team are interns.

## 7. First message in each thread

**P1 Shrey (lead, platform, local runtime, merges, later deploys)**
> I am **P1 (lead, platform)**. Read the project knowledge. In 10 lines: what I own in Stage A, what the
> others wait for from me, and my day-1 list. Then start **L0 (local runtime)** from LOCAL_PLAN §5 with
> me, one pull request at a time, starting with `.env.local.example` and loading it when not in Azure.

**P2 (Invoice Agent)**
> I am **P2 (Invoice Agent)**. Read the project knowledge. In 10 lines: what I own, what I receive and
> must produce (CONTRACT §1), how I run and test my part on my laptop in Stage A with the live services,
> and my steps for days 1–2. Then start WORK_PLAN §6 P2 step 1 with me.

**P3 (Payment Agent and close)**
> I am **P3 (Payment Agent and close)**. Read the project knowledge. In 10 lines: what I own, what I
> receive and must produce (CONTRACT §3–4), how I run and test my part on my laptop in Stage A, and my
> steps for days 1–2. Then start WORK_PLAN §6 P3 step 1 (understand) and step 2 (`payment/terms.py`).

**P4 (Screens and evaluation)**
> I am **P4 (Screens and evaluation)**. Read the project knowledge. In 10 lines: what I own, which routes
> and pages I build (CONTRACT §2, §4, §5), how I run the website and API on localhost in Stage A, and my
> steps for days 1–2. Then help me write the **L1 intake checklist** (LOCAL_PLAN §5) and start the
> Review page with fake data.
