#!/usr/bin/env bash
# Keys mode only: renews every service key the apps use, then redeploys so the apps get the new
# ones. Use it after the demo, or at once if a key may have leaked. Apps fail for a few minutes
# between the renewal and the redeploy.
#   ./scripts/rotate-keys.sh           storage, model, Document Intelligence, registry
# The Gmail app password is not an Azure key: revoke it at myaccount.google.com → App passwords, create
# a new one, then run: UC3_SMTP_PASSWORD= ./scripts/deploy.sh infra  (it asks for the new one, hidden).
# Do it after Stage A too (teammates had it in .env.local).
#   ./scripts/rotate-keys.sh --jwt     the same, plus a new login signing key (everyone signs in again)
# New key values are never printed: every renew command's output is discarded.
source "$(dirname "$0")/lib.sh"

require_login
require_infra
keys_mode || die "UC3_AUTH_MODE is not 'keys': there are no app keys to rotate (identity mode uses none)."
case "${1:-}" in ""|--jwt) ;; *) sed -n '2,7p' "$0"; exit 2 ;; esac

step "Renewing keys (the apps use key 1 / primary)"
az storage account keys renew -g "$UC3_RG" -n "$(out storageName)" --key primary -o none --only-show-errors \
  && ok "storage $(out storageName)" || die "Could not renew the storage key."
az cognitiveservices account keys regenerate -g "$UC3_RG" -n "$UC3_FOUNDRY_NAME" --key-name Key1 -o none --only-show-errors \
  && ok "models $UC3_FOUNDRY_NAME" || die "Could not renew the Foundry key."
az cognitiveservices account keys regenerate -g "$UC3_RG" -n "$UC3_DOCINT_NAME" --key-name Key1 -o none --only-show-errors \
  && ok "Document Intelligence $UC3_DOCINT_NAME" || die "Could not renew the Document Intelligence key."
az acr credential renew -n "$(out acrName)" --password-name password -o none --only-show-errors \
  && ok "registry $(out acrName)" || die "Could not renew the registry password."

[ "${1:-}" = "--jwt" ] && export UC3_NEW_JWT=1

step "Redeploying so the apps receive the new keys"
if [[ "$(out useAcrImages)" =~ ^[Tt]rue$ ]]; then
  "$REPO_ROOT/scripts/deploy.sh" apps
else
  "$REPO_ROOT/scripts/deploy.sh" infra
fi
ok "Keys rotated. Old keys no longer work anywhere."
warn "Gmail app password: rotate it yourself (see the top of this script)."
