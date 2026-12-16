# Team: who does what, and how work gets in

Release 0.5.0 finished Phases 4 and 5 (sign-in, users, mock systems, upload page, intake gate).
From Phase 6 the work splits into three tracks that run at the same time.

| Track | Phases | Folder(s) | Owner |
|---|---|---|---|
| Lead: API, database, infra, deploys, merges | all | `services/api/`, `db/`, `infra/`, `scripts/` | Shrey (`@shrey-parkar`) |
| Invoice Agent + Review screen | 6, 7 | `services/worker/uc3jobs/invoice/`, review routes in the API, `Review*` pages | teammate 1 (to confirm) |
| Payment Agent + follow-up + Approvals | 8, 9 | `services/worker/uc3jobs/payment/`, `…/followup/`, batch routes, approval pages | teammate 2 (to confirm) |
| Web screens and evaluation | 5-10 | `services/web/app/`, `tools/eval/` | teammate 3 (to confirm) |

Everyone: tests for their own part, and the evaluation in Phase 10.

**Read first:** `docs/PROJECT_CONTEXT.md` (the whole project), `docs/DB_CONTEXT.md` (the 20 tables),
`docs/CONTRACT.md` (what each part receives and must produce).

## How work gets in (every change)

1. Clone once: `git clone https://github.com/shrey-parkar/uc3-ap-agents.git`, then set **your own**
   name and email: `git config user.name "…"` and `git config user.email "…"`.
2. Start from the latest main: `git checkout main && git pull`.
3. Make a branch for one piece of work: `git checkout -b invoice-agent-extraction`.
4. Change files **only in your folders**. Need a change elsewhere (a table, an API route, the
   contract)? Ask the lead first; it goes in as its own pull request.
5. Run the tests: `pip install -r requirements-dev.txt` then `python -m pytest -q`.
6. `git push -u origin <branch>` and open a **pull request** on GitHub. The tests run by
   themselves (GitHub Actions); the folder owner and the lead review.
7. The lead merges into `main` and deploys (`deploy.sh images`, `deploy.sh apps`).

Rules: never commit keys, passwords or real data; never push straight to `main`; keep pull
requests small (one feature); write what changed in `CHANGES.md` under "Unreleased".

## Running things on your laptop

- Python tests: Python 3.12, `pip install -r requirements-dev.txt`, `python -m pytest -q`.
- The website: Node.js 22, then in `services/web/app`: `npm ci` and
  `UC3_API_URL=<API address> npm run dev` (opens on http://localhost:5173).
- Azure resources are deployed by the lead from Cloud Shell (`docs/phase3/DEPLOYMENT.md`).
