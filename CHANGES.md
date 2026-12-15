# Changes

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
