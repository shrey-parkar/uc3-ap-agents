# LOCAL RUN: the whole project on your laptop, against live Azure (Stage A, release 0.8.0)

One command runs the website, the API and the mock systems; the agents run from their owners' laptops.
Everything uses the **real** shared database `uc3ap`, the real storage, the live model and Document
Intelligence, and real email (allow-listed team inboxes only). Plan and rules: `docs/LOCAL_PLAN.md`.

## 1. Install once

| What | Version | Check |
|---|---|---|
| Python | 3.11 or newer | `python --version` |
| Node.js | 20 or 22 LTS | `node --version` |
| Git | any recent | `git --version` |
| Azure CLI | any recent | `az --version` |
| SQL driver | ODBC Driver 18 **or** nothing | without admin rights skip it: `dev.py setup` installs `mssql-python` instead |
| VS Code (recommended) | + Python extension, optionally *SQL Server (mssql)* | |

Keep the project **outside OneDrive** (for example `C:\dev\uc3-ap-agents`): OneDrive locks files
that `npm` and Python need to replace.

## 2. Get the code and set up

```
git clone https://github.com/shrey-parkar/uc3-ap-agents.git C:\dev\uc3-ap-agents
cd C:\dev\uc3-ap-agents
python -m venv .venv
.venv\Scripts\activate            (macOS/Linux: source .venv/bin/activate)
python dev.py setup
```

`setup` installs the Python packages, runs `npm ci` for the website, creates your `.env.local` from
`.env.local.example` and puts a login signing key in it that works only on your laptop.

## 3. Keys and access (P1 does part of this)

1. **Keys, in person.** P1 types or copies four values into **your** `.env.local` on **your** laptop:
   `STORAGE_ACCOUNT_KEY`, `OPENAI_API_KEY`, `DOCINT_KEY`, `SMTP_PASSWORD` (plus `SMTP_USER`,
   `EMAIL_SENDER`, `EMAIL_ALLOW_LIST`). Never by chat, WhatsApp or email; never in a screenshot, a
   commit or a Claude thread. `.env.local` is git-ignored.
2. **Database user.** P1 runs `tools/local/add_teammate.sql` once for your Parkar sign-in.
3. **Firewall.** P1 adds your laptop's public IPv4 address to the SQL server (portal → `uc3ap-sql-pzhlfs`
   → Networking). Home and office addresses differ: add both.
4. **Sign in for SQL:** `az login --allow-no-subscriptions` (your Parkar account). The database uses
   this sign-in; there is no SQL password.

## 4. Check, then start

```
python dev.py check        # keys set? creates your *-local queues, then the proof: SQL, storage, queue,
                           # model, Document Intelligence and one test email. Every line ✅ = ready.
python dev.py db-check     # SQL Server compiles every SQL statement in the code; changes nothing
python dev.py start        # API :8000 + mock systems :8101 + website :5173 in one window; Ctrl+C stops all
```

Open http://localhost:5173 and sign in (the same users as the deployed site; the admin sets passwords).
API documentation: http://localhost:8000/docs.

In VS Code: **Terminal → Run Task…** has the same commands (`UC3: setup`, `UC3: check (proof)`,
`UC3: start API + mock + web`, the agents, `UC3: tests (offline)`).

## 5. The agents: only their owner runs them

| Command | Who | What it does |
|---|---|---|
| `python dev.py start invoice` | **P2 only** (P1 during the final run) | reads `new-documents-local` every 10 s, processes each uploaded file |
| `python dev.py start payment` | **P3 only** | waits on `payment-runs-local` (Run now, scheduled payment day, next version after a rejection) |
| `python dev.py run-payment` | **P3 only** | one payment run straight away |
| `python dev.py start followup` | **P4 only, one in total** | every 15 min: stuck uploads, lost queue messages, scheduled payment-run trigger, close-out, reminders |

Why: everyone shares one database and one queue. Two Invoice Agents with different code would split
the uploads between them; two follow-up jobs would race on reminders and close-out. Other people's
uploads from their own laptops still reach the one Invoice Agent, because all laptops use the same
`new-documents-local` queue. The deployed Azure jobs use `new-documents` / `payment-runs`, so laptops
and Azure never take each other's messages.

## 6. A full test, end to end

1. Staff (outlet 1) uploads 3–5 files from `data/generated/uploads/outlet-01/` (create them first with
   `python tools/gen/build.py`; never commit them).
2. P2's Invoice Agent window shows each file; *Uploaded files* turns to **Done**.
3. Accountant: **Review** lists the flagged documents; open one, see the page, resolve it.
4. Owner: **Payment runs → Run now** (P3's Payment Agent picks it up within 15 s); accountants A and B
   approve; owner downloads the bank file, then **Mark paid**; P4's follow-up job closes the run.
5. Read-only checks: `tools/local/queries.sql`. Scores: `python tools/eval/run_all.py --split build`
   (writes `local/eval/REPORT.md`).

Cost: every model and Document Intelligence call is real and there is no automatic daily cap (0.8.0):
test a few files at a time and watch the cost on the admin Overview. The 53 test-split files are run **once**, at the end, by P1.

## 7. Problems

| You see | Why | Fix |
|---|---|---|
| `No SQL Server driver found` | neither ODBC nor mssql-python | `pip install mssql-python` (no admin rights) |
| `Login failed for user '<token-identified principal>'` | not a database user yet | P1 runs `tools/local/add_teammate.sql` for you |
| `Client with IP address … is not allowed` | firewall | P1 adds your IP (step 3.3) |
| `DefaultAzureCredential failed` | not signed in | `az login --allow-no-subscriptions` |
| `MissingKey: STORAGE_ACCOUNT_KEY … .env.local` | a key is empty | ask P1 (in person) |
| `AuthenticationFailed` on storage | key copied wrongly or rotated | ask P1 again |
| `SMTPAuthenticationError (535)` | wrong Gmail app password or 2-step verification off | P1 checks the team Gmail account |
| `NotAllowed: … not on the allow-list` | email to a non-team address | add the address to `EMAIL_ALLOW_LIST` (team inboxes only) |
| `port 8000 / 5173 already in use` | an old window still runs | close it, or Task Manager → end `python` / `node` |
| website shows "Cannot reach the server" | API not running | `python dev.py start` (it starts the API too) |
| upload stays "Waiting for the Invoice Agent" | P2's agent is not running | tell P2; the follow-up job re-sends after 15 min |

## 8. Where to see what happened (live Azure)

| What | Where |
|---|---|
| Uploaded files, outputs, bank files | portal → `uc3apstpzhlfs` → Storage browser → containers `documents`, `outputs` |
| What Document Intelligence returned | same → `di-cache` → `<file sha256>/prebuilt-*.json` (sha256: `intake.files`) |
| Queue | same → Queues → `new-documents-local`, `-poison`, `payment-runs-local` |
| Cost, tokens, time per agent and per step | SQL `agent.agent_runs`, `agent.agent_calls` (queries in `tools/local/queries.sql`) or the admin Overview |
| Logs in Azure | add `APPLICATIONINSIGHTS_CONNECTION_STRING` to `.env.local`, then `uc3ap-appi` → Logs → `traces`, `requests` |
| Azure bill | Cost Management → Cost analysis → resource group `Interns_Lab_2026` (8–24 h late, per service) |
