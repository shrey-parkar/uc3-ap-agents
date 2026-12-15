#!/usr/bin/env bash
# Checks everything before a deployment. Creates and changes NOTHING.
# Usage: ./scripts/preflight.sh
source "$(dirname "$0")/lib.sh"

BLOCKERS=0
block() { fail "$*"; BLOCKERS=$((BLOCKERS + 1)); }

step "1/7 Azure sign-in and subscription"
require_login
SUB_ID="$(az account show --query id -o tsv)"
ok "Signed in to subscription: $(az account show --query name -o tsv)"

step "2/7 Resource group"
if RG_LOC="$(az group show -n "$UC3_RG" --query location -o tsv --only-show-errors 2>/dev/null)"; then
  ok "$UC3_RG exists (group location $RG_LOC; our services go to $UC3_LOCATION)"
else
  block "Resource group $UC3_RG not found or not visible to you."
fi

step "3/7 Resource providers"
for p in Microsoft.App Microsoft.ContainerRegistry Microsoft.Communication Microsoft.Sql Microsoft.KeyVault \
         Microsoft.Storage Microsoft.ManagedIdentity Microsoft.OperationalInsights Microsoft.Insights; do
  if provider_registered "$p"; then ok "$p"; else block "$p is not registered: ask the subscription admin to run: az provider register -n $p"; fi
done
if provider_registered Microsoft.EventGrid; then
  ok "Microsoft.EventGrid"
else
  warn "Microsoft.EventGrid is not registered: everything else deploys; the upload trigger is added on a later run once it is."
fi

step "4/7 Resources created by hand"
if az cognitiveservices account show -g "$UC3_RG" -n "$UC3_FOUNDRY_NAME" -o none --only-show-errors 2>/dev/null; then
  ok "Foundry resource $UC3_FOUNDRY_NAME found"
  DEPLOYS="$(az cognitiveservices account deployment list -g "$UC3_RG" -n "$UC3_FOUNDRY_NAME" --query "[].name" -o tsv --only-show-errors)"
  for d in "$UC3_WORKER_DEPLOYMENT" "$UC3_REASONER_DEPLOYMENT"; do
    if grep -qx "$d" <<<"$DEPLOYS"; then ok "  model deployment $d"; else block "  model deployment $d not found in $UC3_FOUNDRY_NAME"; fi
  done
else
  block "Foundry resource $UC3_FOUNDRY_NAME not found in $UC3_RG"
fi
if DI="$(az cognitiveservices account show -g "$UC3_RG" -n "$UC3_DOCINT_NAME" --query "[location, sku.name]" -o tsv --only-show-errors 2>/dev/null | paste -sd' ')"; then
  ok "Document Intelligence $UC3_DOCINT_NAME found ($DI)"
else
  block "Document Intelligence $UC3_DOCINT_NAME not found in $UC3_RG"
fi

step "5/7 Your identity (becomes the SQL server's Entra admin)"
if ME="$(signed_in_user 2>/dev/null)" && [ -n "$ME" ]; then
  ok "You are ${ME#* } (object id ${ME%% *})"
else
  block "Could not read your Entra user (az ad signed-in-user show)."
fi
if [ -n "${UC3_DEVELOPERS// /}" ]; then
  for upn in ${UC3_DEVELOPERS//;/ }; do
    if az ad user show --id "$upn" --query id -o tsv --only-show-errors >/dev/null 2>&1; then ok "Developer $upn found"; else warn "Developer $upn not found in Entra ID (check UC3_DEVELOPERS in infra/config.env)"; fi
  done
fi

step "6/7 Can you create role assignments?"
PERMS="$(az rest --method get --only-show-errors \
  --url "https://management.azure.com/subscriptions/$SUB_ID/resourceGroups/$UC3_RG/providers/Microsoft.Authorization/permissions?api-version=2022-04-01" 2>/dev/null || echo '{}')"
CAN_ASSIGN="$(python3 - "$PERMS" <<'PY'
import json, sys, fnmatch
want = "microsoft.authorization/roleassignments/write"
data = json.loads(sys.argv[1] or "{}").get("value", [])
allowed = any(any(fnmatch.fnmatch(want, a.lower()) for a in p.get("actions", [])) and
              not any(fnmatch.fnmatch(want, n.lower()) for n in p.get("notActions", [])) for p in data)
print("yes" if allowed else "no")
PY
)"
if [ "$CAN_ASSIGN" = "yes" ]; then
  ok "Yes: you can run ./scripts/roles.sh yourself"
else
  warn "No: someone with 'Role Based Access Control Administrator' (or Owner) must run ./scripts/roles.sh"
fi

step "7/7 Tools and settings"
command -v python3 >/dev/null && ok "python3" || block "python3 missing"
command -v openssl >/dev/null && ok "openssl" || block "openssl missing"
if az bicep version --only-show-errors >/dev/null 2>&1; then ok "Bicep ($(az bicep version 2>/dev/null | head -n1))"; else
  info "Installing Bicep …"; az bicep install --only-show-errors >/dev/null 2>&1 && ok "Bicep installed" || block "Could not install Bicep (az bicep install)"
fi
if command -v sqlcmd >/dev/null && sqlcmd --version 2>&1 | grep -qiE 'sqlcmd: v?[0-9]|Version: v[0-9]'; then ok "sqlcmd"; else info "sqlcmd: migrate.sh installs it when needed"; fi
if [ -z "${UC3_EMAIL_ALLOW_LIST// /}" ]; then
  warn "UC3_EMAIL_ALLOW_LIST is empty in infra/config.env: the email test will be skipped"
else
  ok "Email allow-list: ${UC3_EMAIL_ALLOW_LIST//;/, }"
fi

echo
if [ "$BLOCKERS" -gt 0 ]; then
  die "$BLOCKERS problem(s) above must be fixed before deploying. Send this output to the project team."
fi
ok "Ready. Next: ./scripts/deploy.sh infra --what-if"
