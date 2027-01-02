# Where everything is

The folders follow **what gets deployed**: each folder under `services/` is one Docker image, and each image is
one or more Container Apps in `infra/main.bicep`. The three background jobs (Invoice Agent, Payment Agent,
follow-up job) are **one worker image** started with different commands, because they share the model client,
retries, tools, audit and run context. All database writes for money and status changes live in one place,
`services/common/uc3common/books/`, used by both the API and the agents.

## "I want to find …" → go to

| I want to find … | Folder | Owner |
|---|---|---|
| The website (all screens) | `services/web/app/src/` (pages in `pages/`, charts and icons in `ui/`, look in `styles.css`) | P4 |
| The backend API (sign-in, upload, review, payment runs, Overview) | `services/api/app/` | P1 (review/batches routes: P4) |
| The 11 upload checks (intake gate) | `services/api/app/gate.py` | P1 |
| **Invoice Agent** (5 nodes) | `services/worker/uc3jobs/invoice/` (`agent.py`, `match.py`, `validate.py`, `prompts.py`) | P2 |
| **Payment Agent** (4 nodes) | `services/worker/uc3jobs/payment/` (`agent.py`, `terms.py`, `reconcile.py`, `plan.py`) | P3 |
| **Follow-up job** (every 15 min) | `services/worker/uc3jobs/followup/` | P4 (reminders: P3) |
| Model calls, Document Intelligence, retries, self-check (`run_checked`) | `services/worker/uc3jobs/ai.py` | P1 |
| Tools the model can call (calc, round_money, add_days …) | `services/worker/uc3jobs/tools.py` | P1 |
| Database writes (books: documents, invoices, reviews, batches, approvals, payments) | `services/common/uc3common/books/` | P2/P3 per file (see CODEOWNERS) |
| Review flags and allowed status moves | `services/common/uc3common/books/flags.json`, `status_machines.json` | P1 |
| Due dates (validator), reconciliation (validator), run selection (validator) | `services/worker/uc3jobs/payment/terms.py`, `reconcile.py`, `plan.py` | P3 |
| Owner's suppliers and payment settings (API + writes) | `services/api/app/routes_master.py`, `services/common/uc3common/books/masterdata.py` | P1 |
| Bank file format (UC3-BULK-1) | `services/common/uc3common/bankfile.py` | P3 |
| Settings, SQL driver, sign-in to Azure | `services/common/uc3common/` (`settings.py`, `sql.py`, `identity.py`) | P1 |
| Stand-ins for the accounting and stock systems | `services/mock/app/` | P1 |
| Database tables (20) and seed data | `db/migrations/`, `db/seed/` | P1 |
| Azure resources (Bicep) | `infra/` | P1 |
| Deploy, migrate, keys, roles scripts (Cloud Shell) | `scripts/` | P1 |
| Laptop run (`python dev.py …`) | `dev.py`, `tools/local/` | P1 |
| Sample documents and data generators | `tools/gen/`, `data/` | P1 |
| Evaluation and reports | `tools/eval/` | P4 (scores: P2, P3) |
| Answer formats (JSON schemas) | `schemas/` | P1 |
| Tests | `tests/` | everyone |
| Docs: start here, contract, local run, plans | `docs/` (`START_HERE.md` first) | P1 |

## Why not one top-level folder per agent?

- One worker image instead of three: less to build, push and pay for, and no copied shared code.
- One `books/` package for every write: the API and the agents can never disagree on money or statuses.
- Dockerfiles, CI, Bicep, `dev.py`, VS Code tasks, CODEOWNERS and the tests all point at these paths.
- There is no `mcp-server/`: on 20 Dec we chose in-process function calling instead of MCP.
