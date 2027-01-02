# Phase 3: Azure infrastructure and the deployment proof

> **Changed in 0.7.0 (20 Dec 2026):** no Event Grid (ap-api always sends the queue message), no Azure
> Communication Services (email is SMTP through the team Gmail account; the app password is asked once by
> `deploy.sh` and kept only as a job secret), one model (gpt-5-mini), and a `payment-runs` queue that starts
> the Payment Agent. Lines below that mention Event Grid or ACS describe 0.3.0–0.6.0.


Phase 3 puts every Azure resource in place with code, connects them with managed identities, and
proves each connection the agents will need with a real job. No agent logic yet: the apps and jobs
are small placeholders (`services/`) that Phases 4–6 replace, keeping the same names and images.

How to deploy: [`DEPLOYMENT.md`](DEPLOYMENT.md).

## What is in the repository

| Path | What |
|---|---|
| `infra/main.bicep`, `infra/modules/*.bicep` | every resource except role assignments |
| `infra/main.bicepparam`, `infra/config.env` | names and choices (no secrets) |
| `scripts/*.sh` | preflight, deploy (infra / images / apps), roles, secrets, migrate, admin password, status + proof |
| `services/web` | placeholder page (nginx); Phase 5 swaps in the React app |
| `services/api` | FastAPI with `/health` and `/health/deep` (SQL, Blob, Key Vault) |
| `services/mock` | one image for mock-accounting and mock-stock (`SERVICE_NAME`) |
| `services/worker` | one image for every job: `python -m uc3jobs <invoice-agent│payment-agent│followup│proof>` |
| `services/common/uc3common` | identity, SQL token login, settings, pricing, telemetry |

## Resources

| Resource | Name (prefix `uc3ap`, suffix = 6 characters from the resource group) | Notes |
|---|---|---|
| Managed identities | `uc3ap-id-{web,api,mocks,invoice,payment,followup}` | one per part |
| Log Analytics / App Insights | `uc3ap-law`, `uc3ap-appi` | 30 days, 0.5 GB/day cap |
| Storage | `uc3apst<suffix>` | containers `documents`, `outputs`, `archive`, `di-cache`; queues `new-documents`, `new-documents-poison` |
| Event Grid | `uc3ap-egt-storage` → `documents-to-queue` | BlobCreated in `documents/` only |
| Azure SQL | `uc3ap-sql-<suffix>` / `uc3ap` | Basic 5 DTU, Entra-only login, local backup redundancy |
| Key Vault | `uc3ap-kv-<suffix>` | RBAC mode; one secret `jwt-signing-key` |
| Container registry | `uc3apacr<suffix>` | Basic, admin user off |
| Communication Services | `uc3ap-acs-<suffix>` + `uc3ap-email-<suffix>` | Azure-managed sender domain |
| Container Apps | env `uc3ap-cae`; apps `uc3ap-web`, `uc3ap-api`, `uc3ap-mock-acc`, `uc3ap-mock-stock` (internal); jobs `uc3ap-job-invoice` (queue, max 4), `-payment` (Mon 05:00 UTC), `-followup` (every 15 min), `-proof` (manual) | scale to zero |

## Access plan (`scripts/roles.sh`)

| Identity | Scope | Role |
|---|---|---|
| all six | container registry | AcrPull |
| api | `documents`, `outputs` | Storage Blob Data Contributor |
| api | `archive` | Storage Blob Data Reader |
| api | `new-documents` queue | Storage Queue Data Message Sender |
| api | Key Vault | Key Vault Secrets User |
| invoice | `documents` | Storage Blob Data Reader |
| invoice | `outputs`, `di-cache` | Storage Blob Data Contributor |
| invoice | `new-documents` queue | Storage Queue Data Message Processor |
| invoice | Foundry | Cognitive Services OpenAI User |
| invoice | Document Intelligence | Cognitive Services User |
| payment | `outputs` | Storage Blob Data Contributor |
| payment | Foundry | Cognitive Services OpenAI User |
| payment, followup | Communication Services | Communication and Email Service Owner |
| followup | `outputs` | Storage Blob Data Reader |
| followup | `archive` | Storage Blob Data Contributor |
| each developer in `UC3_DEVELOPERS` | storage account, Foundry, Document Intelligence, Key Vault | Blob Data Contributor, OpenAI User, Cognitive Services User, Key Vault Secrets Officer |

Database access is not an Azure role: `migrate.sh` creates a contained user per identity
(read/write; `UPDATE` and `DELETE` denied on the `audit` schema).

## Decisions made in this phase

- **Role assignments are a separate script**, not Bicep, so a Contributor can deploy everything
  else and an admin can run one reviewable script.
- **Placeholder images on the first deploy**: apps start on Microsoft's public quickstart image,
  so infrastructure does not depend on roles or our images; `deploy.sh apps` switches them over.
- **One worker image** for all jobs and **one mock image** for both mock systems: fewer builds.
- **Image tag = Git commit**, so the running code always matches the repository.
- **Shared-key access on storage stays on** for now: Event Grid's queue delivery uses it. Our apps
  never use keys. Turning it off needs a role for Event Grid's own identity (later phase).
- **Event Grid is optional per run**: deployed only when the provider is registered.

## Moved to later phases

- Document Intelligence 15-sample comparison → Phase 4 (it needs the extraction pipeline to score fields).
- Role for ap-api to start the payment job (owner's "Run now") → Phase 6, with that feature.
- Narrowing database permissions per table → Phase 4.
- A stop/cleanup script → Phase 8 (after the demo).
