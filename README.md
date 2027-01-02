# UC3 – Accounts-Payable Agents (Invoice + Payment)

> Where is everything? See **[STRUCTURE.md](STRUCTURE.md)** (folder map and owners).

Parkar AI Engineering, Wave 2, Use Case 3. Two cooperating agents on Azure:
the **Invoice Agent** books every supplier invoice, petty-cash receipt and credit
note; the **Payment Agent** prepares a weekly payment run and its approval pack.
Two accountants approve; the owner marks the batch paid. Agents never approve,
upload to a bank or mark anything paid.

Design: see the Phase 0 architecture doc (shared separately) and `docs/`.

## Repository layout

| Folder | Holds |
| --- | --- |
| `data/master/` | Master data (company, outlets, suppliers, banks), payment-terms catalogue, flag catalogue, status machines |
| `data/samples/` | Small example files (e.g. a valid bank bulk-upload file) |
| `data/generated/` | Phase 2 synthetic documents: outlet upload folders, labels, manifest, problem register, mock-system history |
| `db/migrations/` | T-SQL migrations for Azure SQL (20 tables), run in order V001 → V010 |
| `db/seed/` | Generated seed data (do not edit by hand) |
| `schemas/` | JSON Schemas: the fixed extraction structure and the ground-truth label format, with examples |
| `tools/` | Generators and validators (master data, seed SQL, bank file, SQL lint) |
| `tools/gen/` | Phase 2 document generator: story, layouts, scan/photo effects, bundled fonts |
| `infra/` | Bicep for every Azure resource; `config.env` holds names only |
| `scripts/` | Cloud Shell scripts: preflight, deploy, roles, secrets, migrate, status |
| `services/` | Container images: web, api, mock systems, worker (all jobs) |
| `tests/` | Automated checks that everything above agrees |
| `docs/phase1/` … `docs/phase45/` | Design documents per phase (Phase 2 = how the data was generated; Phase 3 = how to deploy; Phases 4-5 = sign-in and uploads) |
| `docs/WORK_PLAN.md`, `docs/CONTRACT.md` | Who does what (4 tracks, folder owners, GitHub and deploy flow), and what each part receives and produces |

## Phase status

| Phase | Status |
| --- | --- |
| 0 – Design and approvals | Doc written; awaiting AI Team review |
| 1 – Data design | Delivered |
| 2 – Synthetic data | Delivered |
| 3 – Azure foundation | **Delivered** (0.3.0–0.4.2): proof passed in Azure (keys mode) |
| 4 – Backend: API, sign-in, users, mock systems | **Delivered** (0.5.0) |
| 5 – Upload page and intake gate | **Delivered** (0.5.0) |
| 6–10 – Invoice Agent, Payment Agent, follow-up job, review and payment screens, evaluation tools | **Built** (0.7.0), being tested on laptops against live Azure (Stage A): `docs/LOCAL_RUN.md` |
| 11 – Deploy (Stage B), hardening, demo | After the Stage A gate (`docs/LOCAL_PLAN.md` §8) |

## Run it on a laptop

```
python dev.py setup     # once
python dev.py check     # keys in .env.local, local queues, proof
python dev.py start     # website http://localhost:5173, API :8000, mock systems :8101
```
Agents: `python dev.py start invoice | payment | followup` (each only by its owner). Details: `docs/LOCAL_RUN.md`.

## Quick start

Requires Python 3.11+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-gen.txt

python tools/generate_master_data.py      # data/master/*.json (deterministic)
python tools/build_seed_sql.py            # db/seed/S001__master_data.sql
python tools/make_sample_bank_file.py     # data/samples/bank_file_example.csv
python tools/gen/build.py                 # Phase 2: 265 documents + labels + history SQL (~6 s)
python tools/check_sql.py                 # lint the T-SQL migrations and seeds
python -m pytest -q                       # all checks (113), ~25 s
```

`scripts/migrate.sh` runs the SQL in Azure (see `docs/phase3/DEPLOYMENT.md`).

## Ground rules this repo follows

1. Nothing runs from a laptop in the final system; everything deploys to our Azure resource group.
2. The LLM makes the business decisions and does the arithmetic (through tools). Code here is
   limited to data access, validation, permissions, hard safety limits and evaluation.
   Files marked "ground truth" (e.g. `data/master/payment_terms.json`) are for data generation
   and evaluation only and must never be read by agent code.
3. No credentials anywhere in this repo. Users are seeded inactive without passwords.

## Deploying

See `docs/phase3/DEPLOYMENT.md` (Azure Cloud Shell, step by step).

## Updating

Each release arrives as a full-snapshot zip. See `docs/UPDATING.md` to apply it to the GitHub
repository from Azure Cloud Shell, and `CHANGES.md` for what each release changed.
