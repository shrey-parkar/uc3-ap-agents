# Changes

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
