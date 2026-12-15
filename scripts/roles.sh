#!/usr/bin/env bash
# Every role assignment UC3 needs, and nothing else. Run once after `deploy.sh infra`.
# Needs Owner, User Access Administrator or Role Based Access Control Administrator on the
# resource group: if you only have Contributor, send this repository to your admin.
#   ./scripts/roles.sh --dry-run   list what would be assigned (changes nothing)
#   ./scripts/roles.sh             assign (skips assignments that already exist)
source "$(dirname "$0")/lib.sh"

DRY_RUN="false"
[ "${1:-}" = "--dry-run" ] && DRY_RUN="true"

require_login
require_infra

step "Looking up identities and resources"
ST_ID="$(out storageId)"
QUEUE="$(out queueName)"
blob_scope()  { echo "$ST_ID/blobServices/default/containers/$1"; }
QUEUE_SCOPE="$ST_ID/queueServices/default/queues/$QUEUE"
ACR_ID="$(resource_id "$(out acrName)" Microsoft.ContainerRegistry/registries)"
KV_ID="$(resource_id "$(out keyVaultName)" Microsoft.KeyVault/vaults)"
ACS_ID="$(resource_id "$(out acsName)" Microsoft.Communication/communicationServices)"
FOUNDRY_ID="$(resource_id "$UC3_FOUNDRY_NAME" Microsoft.CognitiveServices/accounts)"
DOCINT_ID="$(resource_id "$UC3_DOCINT_NAME" Microsoft.CognitiveServices/accounts)"

declare -A PID
for part in web api mocks invoice payment followup; do
  PID[$part]="$(identity_field "$(out "identityNames.$part")" principalId)"
done
ok "Found 6 identities and 7 resources"

PLAN=() # "label|principalId|principalType|role|scope"
add() { PLAN+=("$1|$2|$3|$4|$5"); }
sp()  { add "$1" "${PID[$1]}" ServicePrincipal "$2" "$3"; }

# --- every app and job pulls its image
for part in web api mocks invoice payment followup; do sp "$part" "AcrPull" "$ACR_ID"; done
# --- ap-api
sp api      "Storage Blob Data Contributor"       "$(blob_scope documents)"
sp api      "Storage Blob Data Contributor"       "$(blob_scope outputs)"
sp api      "Storage Blob Data Reader"            "$(blob_scope archive)"
sp api      "Storage Queue Data Message Sender"   "$QUEUE_SCOPE"
sp api      "Key Vault Secrets User"              "$KV_ID"
# --- invoice-agent
sp invoice  "Storage Blob Data Reader"            "$(blob_scope documents)"
sp invoice  "Storage Blob Data Contributor"       "$(blob_scope outputs)"
sp invoice  "Storage Blob Data Contributor"       "$(blob_scope di-cache)"
sp invoice  "Storage Queue Data Message Processor" "$QUEUE_SCOPE"
sp invoice  "Cognitive Services OpenAI User"      "$FOUNDRY_ID"
sp invoice  "Cognitive Services User"             "$DOCINT_ID"
# --- payment-agent
sp payment  "Storage Blob Data Contributor"       "$(blob_scope outputs)"
sp payment  "Cognitive Services OpenAI User"      "$FOUNDRY_ID"
sp payment  "Communication and Email Service Owner" "$ACS_ID"
# --- followup
sp followup "Storage Blob Data Reader"            "$(blob_scope outputs)"
sp followup "Storage Blob Data Contributor"       "$(blob_scope archive)"
sp followup "Communication and Email Service Owner" "$ACS_ID"

# --- developers (testing from Cloud Shell, setting the JWT key, reading proof results)
for upn in ${UC3_DEVELOPERS//;/ }; do
  uid="$(az ad user show --id "$upn" --query id -o tsv --only-show-errors 2>/dev/null || true)"
  if [ -z "$uid" ]; then warn "Developer $upn not found in Entra ID: skipped"; continue; fi
  add "dev:$upn" "$uid" User "Storage Blob Data Contributor"  "$ST_ID"
  add "dev:$upn" "$uid" User "Cognitive Services OpenAI User" "$FOUNDRY_ID"
  add "dev:$upn" "$uid" User "Cognitive Services User"        "$DOCINT_ID"
  add "dev:$upn" "$uid" User "Key Vault Secrets Officer"      "$KV_ID"
done

short_scope() { echo "$1" | sed -E 's#.*/providers/##; s#/blobServices/default/containers/# › #; s#/queueServices/default/queues/# › queue › #'; }

step "${#PLAN[@]} role assignments"
printf '   %-34s %-38s %s\n' "WHO" "ROLE" "ON"
for line in "${PLAN[@]}"; do
  IFS='|' read -r label _ _ role scope <<<"$line"
  printf '   %-34s %-38s %s\n' "$label" "$role" "$(short_scope "$scope")"
done

if [ "$DRY_RUN" = "true" ]; then
  echo; info "Dry run: nothing was changed. To apply: ./scripts/roles.sh"
  exit 0
fi

step "Assigning"
created=0; existing=0
for line in "${PLAN[@]}"; do
  IFS='|' read -r label pid ptype role scope <<<"$line"
  have="$(az role assignment list --scope "$scope" \
          --query "[?principalId=='$pid' && roleDefinitionName=='$role'] | length(@)" -o tsv --only-show-errors)"
  if [ "$have" != "0" ]; then existing=$((existing + 1)); continue; fi
  for attempt in 1 2 3 4 5; do
    # New identities can take a minute to become visible: retry PrincipalNotFound.
    if az role assignment create --assignee-object-id "$pid" --assignee-principal-type "$ptype" \
         --role "$role" --scope "$scope" -o none --only-show-errors 2>/tmp/role.err; then
      created=$((created + 1)); ok "$label → $role"; break
    fi
    if grep -q "PrincipalNotFound" /tmp/role.err && [ "$attempt" -lt 5 ]; then sleep 20; continue; fi
    cat /tmp/role.err >&2
    die "Could not assign '$role' to $label. If it says AuthorizationFailed, you need a higher role: send this repository to your admin."
  done
done
echo
ok "$created created, $existing already in place."
info "Azure can take up to 10 minutes to apply new roles. Next: ./scripts/set-secrets.sh"
