# WORK PLAN: four people, four tracks, one repository (Phases 6-11)

> Shared by all four Claude threads. Read together with `docs/PROJECT_CONTEXT.md` (everything about
> the project), `docs/CONTRACT.md` (what each part receives and produces) and `docs/DB_CONTEXT.md`
> (the 20 tables). State: release **0.6.0**, 16 Dec 2026. Phases 0-5 are done and live in Azure.
>
> **Stage A first (16 Dec decision):** everything is built and tested on our laptops using the real
> Azure services, then deployed (Stage B). `docs/LOCAL_PLAN.md` replaces §5 and §7 of this file until
> then; "dev run" below means running it yourself on localhost against the real services. Ownership (§1–2), steps (§6), GitHub (§4)
> and the PR checklist (§9) are unchanged.

---

## 1. The four people

| Who | Track | Owns | Phases | Effort |
|---|---|---|---|---|
| **P1 Shrey** (lead) | Platform | API core, database, infrastructure, scripts, `books/base.py`, housekeeping, DI fixtures, every merge and every deploy, hardening, demo | 6 (support), 10 (runs), 11 | ≈ 45 h |
| **P2 Dhanshree** | Invoice Agent | `uc3jobs/invoice/`, `books/documents.py`, `books/invoices.py`, `books/reviews.py`, invoice scoring | 6, 7 (data rules), 10 | ≈ 50 h |
| **P3 Ananya** | Payment Agent | `uc3jobs/payment/`, follow-up close-out and reminders, `books/batches.py`, `books/approvals.py`, `books/payments.py`, payment scoring | 8, 9 (backend), 10 | ≈ 50 h |
| **P4 Ritesh** | Screens | website (`services/web/app/`), `routes_review.py`, `routes_batches.py`, evaluation export + report | 7, 9 (routes + pages), 10 | ≈ 48 h |
| **P5 Sanika** | Tests and QA | `tests/` (the test suite, fakes and CI checks), end-to-end test runs and the test checklist | 10, 11 | as agreed |
 
GitHub: P1 `shrey-parkar`, P2 `DhanshreeOG`, P3 `ananyaladda-parkar`, P4 `ritesh-parkar`, P5 `sanikaghogare185`.
Everyone writes tests for their own code; P5 owns the `tests/` folder, reviews every test change and runs the end-to-end checklist. One demo scenario each in Phase 11.

---

## 2. Who may change which folder

| Path | Owner | Others |
|---|---|---|
| `services/worker/uc3jobs/invoice/` | P2 | read only |
| `services/worker/uc3jobs/payment/` | P3 | read only |
| `services/worker/uc3jobs/followup/housekeeping.py` | P1 | read only |
| `services/worker/uc3jobs/followup/closeout.py`, `reminders.py` | P3 | read only |
| `services/worker/uc3jobs/` other files (`ai.py`, `audit.py`, `email.py`, `events.py`, `__main__.py`) | P1 | ask P1 (P2/P3 may propose a PR) |
| `services/common/uc3common/books/documents.py`, `invoices.py`, `reviews.py` | P2 | P4 calls them |
| `services/common/uc3common/books/batches.py`, `approvals.py`, `payments.py` | P3 | P4 calls them |
| `services/common/uc3common/` everything else (`books/base.py`, `auth.py`, `sql.py` …) | P1 | ask P1 |
| `services/api/app/routes_review.py`, `routes_batches.py` | P4 | read only |
| `services/api/app/` other files | P1 | ask P1 |
| `services/web/app/` | P4 | others propose a PR |
| `services/mock/` | P1 | P2/P3 propose new read endpoints |
| `db/`, `infra/`, `scripts/`, `.github/` | P1 | never edit |
| `docs/CONTRACT.md` | P1 (with the affected owner) | propose changes first |
| `docs/phase6/` | P2 · `docs/phase8/` P3 · `docs/phase7_9/` P4 · `docs/phase11/` P1 | |
| `tools/eval/score_invoice.py` | P2 · `score_payment.py` P3 · `export.py`, `report.py`, `run_all.py` P4 | |
| `tests/` P5 (reviews every change) · `test_invoice_*.py` written with P2 · `test_payment_*.py` with P3 · `test_routes_*.py`, `test_web_*.py` with P4 | | |
| `requirements*.txt`, `services/*/requirements.txt`, `services/web/app/package.json` | P1 (P4 for package.json) | ask for a new library in your PR description |
| `changes/unreleased/<your-branch>.md` | you | never edit `CHANGES.md` (the lead does at release) |

If you need a change in someone else's file: ask in the team chat, or open a small separate PR and
tag the owner. Never mix it into your feature PR.

---

## 3. The repository, every folder and file

`✅` exists today · `🆕` to be created (owner) · `✏️` exists, will change (owner)

```
uc3-ap-agents/
├── .github/
│   ├── CODEOWNERS                         ✏️ P1: put real GitHub usernames
│   └── workflows/tests.yml                ✅ tests + website build on every PR
├── .gitignore  README.md  VERSION  CHANGES.md   ✅ (CHANGES.md only by P1 at release)
├── changes/unreleased/README.md           ✅ each PR adds one <branch>.md here
├── requirements-dev.txt                   ✅ test packages (P1)
├── requirements-gen.txt                   ✅ data-generator packages
│
├── data/
│   ├── master/                            ✅ company, outlets, banks, suppliers, payment_terms, flags,
│   │                                         status_machines, petty_cash_merchants, unknown_suppliers (.json)
│   ├── samples/bank_file_example.csv      ✅ a valid UC3-BULK-1 file
│   ├── generated/                         ✅ manifest.csv (split build/test), problems.csv, labels/<outlet>/…,
│   │                                         mock_seed/, di_comparison_sample.txt, generation_report.json
│   │   └── uploads/                          not in git: python tools/gen/build.py creates the 265 files
│   └── fixtures/di/                       🆕 P1 (capture-di.sh): recorded Document Intelligence results,
│                                             build files only: <sha[:2]>/<sha>/<model>.json.gz + index.csv
│
├── db/
│   ├── migrations/V001…V010               ✅ 20 tables; new changes = new file V011__….sql (P1 only)
│   └── seed/S001 master data, S002 history ✅ generated, never edited by hand
│
├── docs/
│   ├── START_HERE.md                      ✅ first page for every teammate
│   ├── PROJECT_CONTEXT.md                 ✅ everything about the project (P1 keeps it current)
│   ├── LOCAL_PLAN.md, LOCAL_RUN.md        ✅ Stage A: run on laptops against live Azure (python dev.py …)
│   ├── DESIGN_DETAILS.md                  ✅ agent flows, nodes, edge cases
│   ├── WORK_PLAN.md                       ✅ this file
│   ├── CONTRACT.md                        ✅ interfaces between tracks
│   ├── DB_CONTEXT.md                      ✅ the 20 tables
│   ├── phase1/ 01…09 + README             ✅ master data, terms, database, status machines, flags,
│   │                                         extraction schema, file formats, mock APIs, labels
│   ├── phase2/README.md                   ✅ how the data was generated
│   ├── phase3/README.md, DEPLOYMENT.md    ✅ Azure and deploying (keys mode section)
│   ├── phase45/README.md                  ✅ sign-in, upload, intake gate, live test
│   ├── phase6/README.md, DI_DECISION.md   🆕 P2
│   ├── phase7_9/README.md                 🆕 P4 (screens and routes)
│   ├── phase8/README.md                   🆕 P3
│   ├── phase10/EVALUATION.md              🆕 P4 (with P2, P3 numbers)
│   └── phase11/DEMO.md, LIMITATIONS.md    🆕 P1
│
├── schemas/
│   ├── extraction.schema.json             ✅ what the Invoice Agent must output per document
│   ├── label.schema.json                  ✅ ground-truth label format
│   └── examples/                          ✅
│
├── infra/                                 ✅ P1 only
│   ├── config.env                         ✅ names + UC3_AUTH_MODE="keys" + email allow-list
│   ├── main.bicep, main.bicepparam
│   └── modules/ acr, containerapps, identities, keyvault, monitoring, sql, storage (.bicep)
│
├── scripts/                               ✅ P1 only, run in Cloud Shell
│   ├── lib.sh  preflight.sh  deploy.sh (infra|images|apps|all)  migrate.sh  reset-db.sh
│   ├── roles.sh  set-secrets.sh  set-admin-password.sh  status.sh (--prove)  rotate-keys.sh
│   ├── capture-di.sh                      ✅ records DI fixtures (P1, day 1)
│   └── stop-all.sh                        🆕 P1 (Phase 11: stop costs after the demo)
│
├── services/                              image build context (az acr build … services)
│   ├── .dockerignore
│   ├── common/uc3common/                  shared by api, mock, worker
│   │   ├── settings.py identity.py auth.py sql.py telemetry.py pricing.py   ✅ P1
│   │   └── books/                         THE ONLY CODE THAT WRITES BUSINESS TABLES
│   │       ├── __init__.py  base.py  status_machines.json                   ✅ P1
│   │       ├── documents.py  invoices.py  reviews.py                       ✏️ P2 (signatures exist)
│   │       └── batches.py  approvals.py  payments.py                       ✏️ P3 (signatures exist)
│   ├── api/                               ap-api (FastAPI)
│   │   ├── Dockerfile  requirements.txt                                     ✅ P1
│   │   └── app/
│   │       ├── main.py                    ✅ P1 (already includes the two route files below)
│   │       ├── routes.py                  ✅ P1: /auth/*, /admin/users/*, /outlets, /uploads/files
│   │       ├── security.py db.py storage.py intake.py gate.py               ✅ P1
│   │       ├── routes_review.py           ✏️ P4 (Phase 7 routes, CONTRACT §2)
│   │       └── routes_batches.py          ✏️ P4 (Phase 9 routes, CONTRACT §4)
│   ├── mock/                              mock accounting + mock stock (one image)  ✅ P1
│   │   └── app/main.py, repo.py
│   ├── worker/                            one image, every job: python -m uc3jobs <job>
│   │   ├── Dockerfile  requirements.txt   ✅ P1 (P2/P3 ask for langgraph, openpyxl, reportlab …)
│   │   └── uc3jobs/
│   │       ├── __main__.py                ✅ dispatches to the packages below
│   │       ├── ai.py audit.py email.py events.py hello.py proof.py sample/  ✅ P1
│   │       ├── invoice/                   P2
│   │       │   ├── __init__.py            ✅ run(settings) (placeholder until Phase 6)
│   │       │   ├── graph.py               🆕 LangGraph: load → read → split → extract → check → match
│   │       │   │                                 → duplicates → flag → book → outputs (checkpoint each)
│   │       │   ├── nodes/ read.py split.py extract.py check.py match.py duplicates.py flag.py book.py 🆕
│   │       │   ├── tools.py               🆕 calc, round_money, days_between, search_suppliers …
│   │       │   ├── prompts/ classify.md extract.md check.md 🆕
│   │       │   ├── di.py                  🆕 Document Intelligence calls + di-cache + fixtures for tests
│   │       │   └── excel.py               🆕 accounting-import Excel + petty-cash workbook
│   │       ├── payment/                   P3
│   │       │   ├── __init__.py            ✅ run(settings) (placeholder until Phase 8)
│   │       │   ├── graph.py               🆕 snapshot → terms → due dates → reconcile → select → check → files → submit
│   │       │   ├── terms.py select.py reconcile.py checks.py 🆕
│   │       │   ├── bankfile.py            🆕 UC3-BULK-1 writer (start from tools/bank_file.py)
│   │       │   ├── pack.py soa.py recon_report.py 🆕 approval pack PDF/XLSX, SOA PDFs, reconciliation XLSX
│   │       │   └── prompts/ terms.md select.md check.md 🆕
│   │       └── followup/
│   │           ├── __init__.py            ✅ run(settings) (placeholder)
│   │           ├── housekeeping.py        🆕 P1 (stuck uploads, re-queue missed files)
│   │           ├── closeout.py            🆕 P3 (after mark-paid)
│   │           └── reminders.py           🆕 P3 (approve / download / mark-paid reminders)
│   └── web/                               P4
│       ├── Dockerfile                     ✅ builds the React app, serves it with nginx
│       ├── templates/default.conf.template ✅ nginx: /api/ → ap-api, security headers
│       └── app/  package.json package-lock.json vite.config.js index.html ✅
│           └── src/
│               ├── main.jsx App.jsx api.js auth.jsx labels.js styles.css ✅ (App.jsx: add new pages)
│               └── pages/
│                   ├── Login Upload Files Users Account (.jsx) ✅
│                   ├── Review.jsx ReviewItem.jsx 🆕 Phase 7
│                   ├── PaymentRun.jsx Approvals.jsx 🆕 Phase 9
│                   └── Costs.jsx                    🆕 optional (cost per document / batch)
│
├── tests/
│   ├── fakes.py (in-memory DB/storage for API tests)   ✅ P1
│   ├── test_*.py (202 tests today)                     ✅
│   ├── test_invoice_*.py                               🆕 P2
│   ├── test_payment_*.py                               🆕 P3
│   └── test_routes_review.py test_routes_batches.py     🆕 P4
│
└── tools/
    ├── generate_master_data.py master_data_source.py build_seed_sql.py check_sql.py ✅
    ├── bank_file.py make_sample_bank_file.py                                        ✅
    ├── capture_di.py                                   ✅ (used by scripts/capture-di.sh)
    ├── gen/ build.py story.py layouts.py degrade.py catalog.py terms_truth.py fonts/ ✅ data generator
    └── eval/
        ├── README.md                                   ✅
        ├── export.py run_all.py report.py              🆕 P4
        ├── score_invoice.py                            🆕 P2
        └── score_payment.py                            🆕 P3
```

---

## 4. GitHub: how everyone works (no more zips)

### 4.1 Once per person
1. P1 adds you: GitHub → repository → **Settings → Collaborators → Add people** → your username. Accept
   the email invitation.
2. Install Git, Python 3.12, Node.js 22 and VS Code. Then:
   ```bash
   git clone https://github.com/shrey-parkar/uc3-ap-agents.git
   cd uc3-ap-agents
   git config user.name  "Your Name"
   git config user.email "the email of your GitHub account"   # so commits count as yours
   python -m venv .venv && source .venv/bin/activate          # Windows: .venv\Scripts\activate
   pip install -r requirements-dev.txt -r requirements-gen.txt
   python tools/gen/build.py                                   # creates the 265 test files (2 min)
   python -m pytest -q                                         # must be all green
   cd services/web/app && npm ci && npm run build && cd ../../..
   ```
3. Set up your Claude thread (section 8).

### 4.2 Every piece of work (one feature = one branch = one pull request)
```bash
git checkout main && git pull                   # always start from the newest main
git checkout -b p2-invoice-extract-node         # branch name: <p1|p2|p3|p4>-<what>
# … ask your Claude thread; paste each complete file it gives into that exact path …
python -m pytest -q                             # all green before you push
git add <the files you changed>                 # never `git add .` blindly; check `git status`
git commit -m "Invoice Agent: extraction node with per-field confidence"
git push -u origin p2-invoice-extract-node
```
Then on GitHub: **Compare & pull request** → describe what and how you tested → the tests run
automatically (green ✅ needed) → the folder owner (CODEOWNERS) and P1 review → P1 clicks **Squash and
merge** (the commit on `main` keeps your name: it counts in your GitHub contributions).

### 4.3 Rules
- Never push to `main` directly. Never commit keys, passwords, `.env` files, `node_modules/`, generated
  uploads or large outputs.
- Small PRs (one node, one route, one page): easier to review, fewer conflicts. Aim for ≥ 1 PR per day.
- Pull `main` every morning: `git checkout main && git pull && git checkout <your-branch> && git merge main`.
- Add `changes/unreleased/<branch>.md` (2–5 lines) to every PR.
- Conflict? Only in a shared file. Ask your Claude thread: paste the file with the `<<<<<<<` markers.
- New library? Say so in the PR description; P1 adds it to the requirements file.

### 4.4 How Claude gives code (all threads)
Claude answers with **complete files**, each starting with its full path, for example
`services/worker/uc3jobs/invoice/nodes/extract.py`, plus the test file, plus the exact git commands.
You create or replace that file in VS Code, save, run the tests, commit. Never ask Claude for a zip.

---

## 5. From GitHub to Azure (only P1 deploys)

**Why only P1:** deploying needs Contributor on the resource group, the SQL admin login and Cloud
Shell; the others have no Azure roles and do not need them. One deployer also protects the shared
resource group and the budget. GitHub Actions cannot deploy for us (it would need an app registration
and role assignments we cannot create). If P1 is away for several days, ask Ananya to give one
teammate Contributor on the resource group as a stand-in.

**Daily deploy window (17:00):** P1 merges the day's green PRs, then in Cloud Shell:
```bash
gh auth login                                   # new session only (github.com/login/device)
git clone https://github.com/shrey-parkar/uc3-ap-agents.git ~/uc3-ap-agents 2>/dev/null || true
cd ~/uc3-ap-agents && git checkout main && git pull
./scripts/migrate.sh                            # only if db/migrations changed
./scripts/deploy.sh images                      # only if services/ changed (15-20 min)
./scripts/deploy.sh apps                        # switches every app and job to the new images
./scripts/status.sh                             # everything running?
```
Image tags are the Git commit, so everyone can see which version is live (`status.sh`, `/` of the API).
After the deploy, P1 posts in the team chat: commit, what changed, and the result of a live check.
Something broken? P1 redeploys the previous commit: `git checkout <old-commit> && ./scripts/deploy.sh images && ./scripts/deploy.sh apps`, then fixes forward.

**Trying real Azure services while building:**
- P2/P3 build offline with fakes and recorded data (DI fixtures, `tests/fakes.py`). Model prompts:
  ask P1 for a **dev run** (P1 deploys your merged branch and runs the job on a few build files, then
  shares `agent_calls` and outputs with `tools/eval/export.py`). Optional ask to Ananya: *Cognitive
  Services OpenAI User* on Foundry for P2/P3 so they can try prompts with their own `az login` (no keys).
- P4 can run the website locally against the **live API** (it is public): `UC3_API_URL=https://uc3ap-api.ashycoast-2bb6cf0c.southindia.azurecontainerapps.io npm run dev`
  and sign in with the demo accounts P1 activates for testing.
- Nobody else gets keys. Never send a key in chat, WhatsApp or email.

---

## 6. Step by step per person (with "done when")

### P1 Shrey: platform, merges, deploys
1. **Setup (day 1).** Add collaborators; real usernames in `CODEOWNERS` and §1; share this file and the
   Claude Project (§8); activate demo accounts (Users page) for testing: 1 staff per outlet you need,
   2 accountants, owner. *Done when:* everyone ran `pytest` green on their laptop and opened a test PR.
2. **DI fixtures (day 1).** `./scripts/capture-di.sh --dry-run`, then `./scripts/capture-di.sh`
   (≈ ₹35, 10-20 min), commit `data/fixtures/di/` on branch `p1-di-fixtures`, PR, merge.
   *Done when:* 240 results in `index.csv` and P2 can load them in a test.
3. **Email allow-list (day 1).** 3 team inboxes → `UC3_EMAIL_ALLOW_LIST` in `infra/config.env` → PR →
   `deploy.sh apps` → `status.sh --prove`. *Done when:* email ✅.
4. **Housekeeping (day 2-3).** `followup/housekeeping.py`: receiving > 15 min → upload_failed; queued
   without a run > 15 min → re-send the queue message. Tests. *Done when:* files uploaded in Phase 5 get
   re-queued after Phase 6 is deployed.
5. **Review and merge (daily).** Check: tests green, only owner's folders, no secrets, contract kept.
6. **Deploy and dev runs (daily 17:00).** §5. Dev runs for P2 (day 4 onwards) and P3 (day 5 onwards).
7. **Run-now permission (day 6).** Let ap-api start the payment job (keys mode: management API call with
   the API's identity, or a queue message the payment job listens for: decide with P3/P4).
8. **Evaluation run (day 8).** Reset data, upload the 53 test files once, let the agents run, export
   results (`tools/eval/export.py`), hand to P2/P3/P4. *Done when:* the report exists.
9. **Hardening and demo (day 8-9).** Narrower database permissions per identity (V011), rotate keys after
   the demo, `scripts/stop-all.sh`, `docs/phase11/DEMO.md` and `LIMITATIONS.md` (keys mode, SMTP through Gmail),
   rehearsal of the 4 scenarios.

### P2: Invoice Agent
1. **Day 1 — understand.** Read PROJECT_CONTEXT §5.2, §9, §10, §13; CONTRACT §0-2; DB_CONTEXT;
   `docs/phase1/05_flags.md`, `06_extraction_schema.md`, `09_labels.md`. Open 10 generated files and
   their labels. *Done when:* you can explain the 8 CONTRACT §1 steps to P1.
2. **Day 1-2 — Document Intelligence decision.** With the fixtures, compare read / layout / invoice /
   receipt on the 15 files (fields found, tables, Arabic, photos, cost). Write `docs/phase6/DI_DECISION.md`.
   *Done when:* P1 agrees the choice.
3. **Day 2 — books.** Implement `books/documents.py`, `invoices.py`, `reviews.py` (SQL, parameterised,
   status moves via `base.move_status`). Tests with a fake connection that records SQL.
   *Done when:* PR merged; P4 can call `reviews.open_items` and `resolve`.
4. **Day 3-4 — graph offline.** `invoice/graph.py` and `nodes/` with fakes: fixtures instead of DI, a
   fake model that returns recorded JSON. Tests per node (split, VAT/total check, duplicates, flags).
   *Done when:* a test runs the whole graph on 5 fixture files and books them in the fake.
5. **Day 4 — first dev run.** P1 deploys; job runs on 20 build files. Read `agent_calls`, fix prompts.
   *Done when:* those 20 files end in a correct status.
6. **Day 5 — all 212 build files + Excel.** `excel.py` (accounting import per outlet-month, petty-cash
   workbook). `tools/eval/score_invoice.py` on the dev-run export. *Done when:* field accuracy, VAT/total,
   duplicates, supplier match measured; numbers in `docs/phase6/README.md`.
7. **Day 6-7 — fixes and review rules.** Make `resolve` handle every action; support P4 on the Review
   screen; scenario 1 (cross-outlet duplicate) and 2 (total mismatch) work live.
8. **Day 8 — evaluation** on the 53 test files (scores only; no tuning after it).

### P3: Payment Agent and close
1. **Day 1 — understand.** PROJECT_CONTEXT §5.3, §11-13; CONTRACT §0, §3-4; DB_CONTEXT;
   `docs/phase1/02_payment_terms.md`, `07_file_formats.md`; `tools/gen/terms_truth.py`, `tools/bank_file.py`.
2. **Day 1-2 — due dates.** `payment/terms.py`: model reads the terms text, code computes with `add_days`,
   `end_of_month`; checker model + validator. Tests against `terms_truth.py` for every supplier.
   *Done when:* 100% on clear terms, `TERMS_AMBIGUOUS` for CR-014.
3. **Day 2-3 — books.** `books/batches.py`, `approvals.py`, `payments.py` with tests (fake connection).
   *Done when:* merged; P4 can call `batches.current`, `approvals.approve` …
4. **Day 3-4 — selection and reconciliation.** `select.py` (due by pay_until, cash limit, holds, bank
   change hold, credits, reason per supplier), `reconcile.py` (books vs GRNs vs statement lines; 7 types),
   `checks.py` (hard checks). Pure functions, tested on the seeded history.
5. **Day 4-5 — files.** `bankfile.py` (UC3-BULK-1 + SHA-256), `pack.py`, `soa.py`, `recon_report.py`.
   *Done when:* files for a test version open correctly and the bank file passes `tools/bank_file.py`'s checks.
6. **Day 5-6 — graph, email, dev run.** `graph.py`, submit, email to accountants. P1 dev run on the
   database (history + build uploads). *Done when:* a pending_approval version with files in `outputs/`.
7. **Day 6-7 — close.** `followup/closeout.py` (`payments.post_version`), `reminders.py`; rejection →
   new version. Scenarios 3 (difference explained) and 4 (unpaid until 2nd approval) work live.
8. **Day 8 — `tools/eval/score_payment.py`** and payment numbers for the report.

### P4: Screens (routes + pages) and evaluation report
1. **Day 1 — understand and run.** PROJECT_CONTEXT §5, §12, §14; CONTRACT §2, §4, §5; `docs/phase45`.
   Run the website locally against the live API (§5). Read `Upload.jsx`, `Files.jsx`, `routes.py`.
2. **Day 1-2 — Review page with fake data.** `pages/Review.jsx` (queue) and `ReviewItem.jsx` (page image
   + fields + reason + action buttons) using the `ReviewItem` / `DocumentDetail` shapes from CONTRACT §2
   as fake JSON. *Done when:* P2 agrees the screen.
3. **Day 2-3 — `routes_review.py`.** Routes of CONTRACT §2 calling `books.reviews` / `books.invoices`;
   tests with the books functions replaced by fakes (monkeypatch). File streaming for `/files/{code}/content`
   (reuse `storage.py` pattern; ask P1 for a read helper). *Done when:* merged; page uses the real routes.
4. **Day 3-4 — Payment run and approval pages with fake data.** `PaymentRun.jsx` (version, lines,
   differences, files, history), `Approvals.jsx` (approve with the hash shown, reject with reason; owner:
   download bank file, mark paid with a result per line).
5. **Day 4-6 — `routes_batches.py`.** CONTRACT §4 routes calling P3's books; tests. *Done when:* scenario 4
   can be clicked through live.
6. **Day 6-7 — evaluation tools.** `tools/eval/export.py` (SQL → results JSON, run by P1),
   `run_all.py`, `report.py` (HTML/Excel with all metrics). Optional `Costs.jsx`.
7. **Day 8 — report and demo polish.** `docs/phase10/EVALUATION.md`.

---

## 7. Timeline (8 working days from Thu 17 Dec) and sync points

| Day | P1 | P2 | P3 | P4 | End of day |
|---|---|---|---|---|---|
| 1 | setup, DI fixtures, allow-list | read, DI comparison | read, terms.py | read, Review page (fake) | everyone green, first PRs |
| 2 | housekeeping | DI decision, books P2 | terms done, books P3 | Review page, routes_review | books merged → P4 unblocked |
| 3 | merges, deploy | graph offline | select, reconcile | routes_review merged | Review route live (empty queue) |
| 4 | dev run (invoice) | first 20 files live | files (bank, pack) | payment pages (fake) | first real bookings |
| 5 | dev runs | 212 build files, Excel | graph, email | routes_batches | invoice metrics v1 |
| 6 | run-now permission | fixes, review rules | dev run, rejection → v2 | approvals live | scenarios 1, 2 live |
| 7 | merges, deploy | support | close-out, reminders | eval tools | scenarios 3, 4 live |
| 8 | evaluation run, hardening | invoice scores | payment scores | report | evaluation report |
| 9 | demo rehearsal, rotate keys, stop costs | demo part | demo part | demo part | demo ready |

**Daily:** 10:00 stand-up, 15 minutes (yesterday, today, blocked by whom). 17:00 merge + deploy (P1).
**Blocked?** Say so at once; the owner of the other side answers the same day. Contract changes are
agreed in the stand-up and written into `docs/CONTRACT.md` first.

---

## 8. Claude Project: shared context, one thread per person

1. Create a **Claude Project** "UC3 AP Agents". Add to the project's knowledge: `docs/PROJECT_CONTEXT.md`,
   `docs/WORK_PLAN.md`, `docs/CONTRACT.md`, `docs/DB_CONTEXT.md`, `docs/LOCAL_PLAN.md` (and, if your plan shows **Add content →
   GitHub**, connect the repository so Claude can read the real code; refresh it after merges).
   If the project cannot be shared between your accounts, each person creates the same project in their
   own account with the same four files.
2. Project instructions (paste into the project's custom instructions):
   > You are helping one member of a 4-person intern team build UC3 Accounts-Payable Agents on Azure.
   > Follow docs/PROJECT_CONTEXT.md, docs/WORK_PLAN.md, docs/LOCAL_PLAN.md and docs/CONTRACT.md exactly.
   > We are in Stage A: everything runs on laptops (localhost) using the real Azure services; nothing
   > is deployed until the Stage A gate (LOCAL_PLAN §8). Only change files
   > that the member owns (WORK_PLAN §2); propose anything else as a separate pull request for its owner.
   > Always give complete files with their full repository path, plus tests and the git commands; never
   > zips or fragments. Never ask for, print or store keys or passwords. Ground rule 2: worker model +
   > second model + validator code; code never silently corrects a model. Use Decimal for money. Explain
   > step by step; the team are interns.
3. Each person starts **one thread** for their track and keeps using it. First message:
   > "I am **P2 (Invoice Agent)** in WORK_PLAN.md. Read the project knowledge. Tell me in 10 lines what
   > I own, what I receive and must produce, and my steps for days 1-2. Then start step 1 with me."
   (P1: "lead, platform, deploys" · P3: "Payment Agent" · P4: "Screens and evaluation".)
4. After every merge that changes a shared document, the owner of that document re-uploads it to the
   project knowledge (or refreshes the GitHub sync), so every thread sees the same truth.
5. When Claude needs another person's code, paste that file from your up-to-date `main` into the chat.

---

## 9. Pull request checklist (author and reviewer)

- [ ] Only files I own (or a separate PR for others).
- [ ] `python -m pytest -q` green locally; new code has tests; GitHub Actions green.
- [ ] No keys, passwords, `.env`, personal data; no `float` for money; SQL parameterised.
- [ ] Writes only through `uc3common.books`; status moves allowed by the status machines.
- [ ] Every model figure has its working, a second-model check and a validator check.
- [ ] `changes/unreleased/<branch>.md` added; docs updated if behaviour changed.
- [ ] Contract unchanged — or `docs/CONTRACT.md` changed first and the affected owner approved.
