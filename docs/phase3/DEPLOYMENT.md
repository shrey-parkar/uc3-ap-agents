# Deploying UC3 from Azure Cloud Shell

> **Changed in 0.7.0 (20 Dec 2026):** no Event Grid (ap-api always sends the queue message), no Azure
> Communication Services (email is SMTP through the team Gmail account; the app password is asked once by
> `deploy.sh` and kept only as a job secret), one model (gpt-5-mini), and a `payment-runs` queue that starts
> the Payment Agent. Lines below that mention Event Grid or ACS describe 0.3.0–0.6.0.


This guide deploys the whole system into one resource group. It is written for someone who has
never used Cloud Shell. Another team can follow it to redeploy into a fresh resource group: change
the names in `infra/config.env` first.

**Time:** about 60 minutes the first time, mostly waiting. **Cost:** see the Phase 0 cost table.

---

## 0. What you need

| | Where to check |
|---|---|
| Contributor (or higher) on the resource group | Resource group → Access control (IAM) → View my access |
| Someone with *Role Based Access Control Administrator*, *User Access Administrator* or *Owner* on the resource group, for step 5 | Your Azure admin |
| These providers registered on the subscription: Microsoft.App, ContainerRegistry, Sql, KeyVault, Storage, ManagedIdentity, OperationalInsights, Insights | `preflight.sh` checks them |
| A Foundry resource with two model deployments, and a Document Intelligence resource, in the resource group | names go in `infra/config.env` |
| The repository on GitHub | `docs/UPDATING.md` |

## 1. Open Cloud Shell and get the code

1. portal.azure.com → the **`>_`** icon in the top bar → **Bash**.
   Storage question: **No storage account required** is fine.
2. Sign in to GitHub. The code it shows goes into https://github.com/login/device
   (Cloud Shell cannot open the browser itself; ignore that message and do not press Ctrl+C):
   ```bash
   gh auth login        # GitHub.com → HTTPS → Yes → Login with a web browser
   ```
3. Get the repository (first time) or update it (later):
   ```bash
   git clone https://github.com/<owner>/uc3-ap-agents.git ~/uc3-ap-agents   # first time in this session
   cd ~/uc3-ap-agents && git pull                                            # later
   ```

## 2. Check the settings

```bash
cd ~/uc3-ap-agents
cat infra/config.env
```
To change something (for example the email allow-list), use the Cloud Shell editor:
`code infra/config.env`, edit, **Ctrl+S**, close. Then commit and push the change
(`git commit -am "Update settings" && git push`) and tell the project team, so the next release keeps it.

## 3. Preflight (creates nothing)

```bash
./scripts/preflight.sh
```
Every line should be ✅ or ⚠️. Any ❌ stops here: send the output to the project team.

## 4. Infrastructure (Bicep)

Preview first; nothing is created:
```bash
./scripts/deploy.sh infra --what-if
```
You will see a list of resources marked **+ Create**. If anything says **- Delete**, stop.

Then create them (10–20 minutes):
```bash
./scripts/deploy.sh infra
```
It ends with the web and API addresses. They show Microsoft's placeholder page until step 9.

What it creates: 6 managed identities, Log Analytics + Application Insights, a storage account
(4 containers, 2 queues), the Event Grid trigger (if the provider is registered), Azure SQL with
you as its Entra admin (no SQL password exists), Key Vault, a container registry, Communication
Services Email with an Azure-managed sender domain, and the Container Apps environment with 4 apps
and 4 jobs.

## 5. Role assignments (you or your admin), or keys mode

`infra/config.env` has a switch, **`UC3_AUTH_MODE`**:

| | `identity` | `keys` (current setting) |
|---|---|---|
| How apps reach Storage, models, Document Intelligence, email, registry | managed identities + role assignments | service keys, kept as Container Apps secrets |
| Needs an admin | yes, once (this step) | no: Contributor is enough |
| SQL | managed identities | managed identities (same) |
| Login signing key | Key Vault | Container Apps secret of the API |

**Keys mode: skip this step.** `deploy.sh` reads each key inside Azure (the deployment's own
`listKeys`) and gives each app only the keys it needs (see the table in "Keys mode" below). To
switch back later: set `UC3_AUTH_MODE="identity"`, have the roles assigned (below), then run
`./scripts/deploy.sh infra`, `./scripts/set-secrets.sh`, `./scripts/deploy.sh apps`.

**Identity mode:**

```bash
./scripts/roles.sh --dry-run    # shows every assignment; changes nothing
./scripts/roles.sh              # creates them (skips any that exist)
```
With only Contributor you will get *AuthorizationFailed*. Instead, write a plain script for your admin:
```bash
./scripts/roles.sh --emit       # writes roles-for-admin.sh with every assignment spelled out
```
Download it (Cloud Shell toolbar → Manage files → Download → `uc3-ap-agents/roles-for-admin.sh`)
and send it to your admin, who runs `bash roles-for-admin.sh` in their own Cloud Shell. The script only creates role
assignments, only inside this resource group. Roles can take **up to 10 minutes** to apply.

## 6. The JWT signing key

```bash
./scripts/set-secrets.sh
```
Identity mode: creates 64 random bytes directly in Key Vault. The value is never shown.
Keys mode: nothing to create (deploy.sh keeps the key as a secret of the API app); the script lists
which secrets each app has, by name only.

## 7. The database

```bash
./scripts/migrate.sh
```
Opens the SQL firewall for this Cloud Shell only, runs every migration and seed not yet applied,
creates one database user per managed identity, closes the firewall, then prints row counts
(expect 20 tables).

To start the database again from empty (for example when a release replaces the design, as 0.4.0 did):
```bash
./scripts/reset-db.sh   # asks you to type the database name; only generated data is lost
./scripts/migrate.sh
```

## 8. Build the images (about 15 minutes)

```bash
./scripts/deploy.sh images
```
The registry builds the 4 images itself (no Docker needed). The tag is the Git commit, so the
running code always matches a commit in the repository.

## 9. Start the apps on our images

```bash
./scripts/deploy.sh apps
```
Switches every app and job to our images and runs health checks. Open the web address it prints:
a table shows the API's checks of SQL, Blob and Key Vault.

## 10. Admin password

```bash
./scripts/set-admin-password.sh
```
Type it twice (nothing shows while typing). Login: `admin@uc3-demo.test`.

## 11. The proof

```bash
./scripts/status.sh --prove
```
Runs a job that uses the agents' real identities to: connect to SQL and write a run, write and read
a blob, peek at the queue, ask **both** models "Reply with OK", read a sample PDF with Document
Intelligence, and send one test email by SMTP to the first allow-listed address. Every line ✅
(email may be ⏭️ skipped if the allow-list is empty) means Phase 3 is done.

`./scripts/status.sh` (no option) shows the addresses, health and each job's last run at any time.

---

## Keys mode

Known limitation: the team has Contributor only, and role assignments were not available, so the
apps use service keys. What each app receives:

| App / job | Keys |
|---|---|
| web, mock accounting, mock stock | registry only |
| api | registry, storage, login signing key |
| invoice job | registry, storage (+ queue trigger), models, Document Intelligence |
| payment job | registry, storage, models, email |
| follow-up job | registry, storage, email |
| proof job | registry, storage, models, Document Intelligence, email |

How the risk is limited: keys are read inside Azure by the deployment and stored only as Container
Apps secrets (encrypted; never in the repository, a file, a log, an output or chat); each app gets
only the keys above; SQL stays identity-only with the audit trail and approvals append-only.
Container registry admin login is on (needed to pull images without AcrPull).

**Rotate the keys** after the demo, or at once if one may have leaked:
```bash
./scripts/rotate-keys.sh          # storage, models, Document Intelligence, email, registry
./scripts/rotate-keys.sh --jwt    # also a new login signing key (everyone signs in again)
```
It renews key 1 of each service and redeploys, so the apps pick up the new keys (a few minutes of
errors in between).

## Updating later

| Change | Commands |
|---|---|
| New release zip | apply it (`docs/UPDATING.md`), then `./scripts/deploy.sh images && ./scripts/deploy.sh apps` |
| Infrastructure change in a release | `./scripts/deploy.sh infra --what-if`, then `./scripts/deploy.sh infra` |
| New migration in a release | `./scripts/migrate.sh` |
| Release that replaces the database design (0.4.0) | `./scripts/reset-db.sh`, `./scripts/migrate.sh`, then rebuild images |
| New Gmail app password | `UC3_SMTP_PASSWORD= ./scripts/deploy.sh infra` (asks for it, hidden) |

## When something fails

| Message | Meaning | What to do |
|---|---|---|
| `AuthorizationFailed` | your role does not allow it | send the output to the project team / your admin |
| `MissingSubscriptionRegistration` | a provider is not registered | admin: `az provider register -n <name>` |
| `… already exists` / name not available | a global name is taken | change `UC3_PREFIX` in `infra/config.env` |
| `Forbidden` / 403 right after roles.sh | roles not applied yet | wait 10 minutes, re-run |
| `MissingKey: … is not set` in a log (keys mode) | the app was deployed before keys mode | `./scripts/deploy.sh apps` |
| `… has key access switched off (disableLocalAuth)` | that AI resource refuses keys | portal → the resource → enable key access, or ask the project team |
| `TasksOperationsNotAllowed` (images) | the subscription blocks registry builds | tell the project team: images get built another way |
| `Login failed` in migrate.sh | you are not the SQL admin | the person who ran `deploy.sh infra` runs it |
| Cloud Shell disconnected | 20 minutes idle | reopen, `cd ~/uc3-ap-agents`, re-run the same command |

All scripts are safe to re-run. Bicep runs in incremental mode: it never deletes a resource.
