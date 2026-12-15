#!/usr/bin/env bash
# Identity mode: creates the JWT signing key directly inside Key Vault.
# Keys mode: nothing to create. deploy.sh reads the service keys inside Azure and keeps them, with the
# login signing key, as Container Apps secrets. This script then only lists which secrets each app
# has (names, never values).
#   ./scripts/set-secrets.sh            create it if missing / list secrets (keys mode)
#   ./scripts/set-secrets.sh --rotate   identity mode: replace the key (everyone must sign in again)
#                                       keys mode: use ./scripts/rotate-keys.sh instead
source "$(dirname "$0")/lib.sh"

require_login
require_infra

if keys_mode; then
  step "Keys mode: secrets of each app (names only)"
  [ "${1:-}" != "--rotate" ] || die "In keys mode use ./scripts/rotate-keys.sh (it renews the keys and redeploys)."
  info "deploy.sh puts the keys in place itself; there is nothing to create here."
  if ! [[ "$(out useAcrImages)" =~ ^[Tt]rue$ ]]; then
    info "Apps still run placeholder images; the secrets appear after ./scripts/deploy.sh apps."
  fi
  for kind in appNames.web appNames.api appNames.mockAccounting jobNames.invoice jobNames.payment jobNames.followup jobNames.proof; do
    name="$(out "$kind")"
    if [[ "$kind" == jobNames.* ]]; then
      list="$(az containerapp job secret list -n "$name" -g "$UC3_RG" --query "[].name" -o tsv --only-show-errors 2>/dev/null | paste -sd' ')"
    else
      list="$(az containerapp secret list -n "$name" -g "$UC3_RG" --query "[].name" -o tsv --only-show-errors 2>/dev/null | paste -sd' ')"
    fi
    printf '   %-22s %s\n' "$name" "${list:-none}"
  done
  ok "Next: ./scripts/deploy.sh apps (if not done yet), then ./scripts/set-admin-password.sh"
  exit 0
fi

KV="$(out keyVaultName)"
NAME="jwt-signing-key"

step "JWT signing key in $KV"
if az keyvault secret show --vault-name "$KV" -n "$NAME" --query id -o tsv --only-show-errors >/dev/null 2>/tmp/kv.err; then
  if [ "${1:-}" != "--rotate" ]; then ok "$NAME already exists (use --rotate to replace it)"; exit 0; fi
elif grep -qi "Forbidden\|not authorized" /tmp/kv.err; then
  die "You can't manage secrets in $KV yet. Run ./scripts/roles.sh (it gives you 'Key Vault Secrets Officer'), wait a few minutes, retry."
fi

TMP="$(mktemp -p /dev/shm 2>/dev/null || mktemp)"
chmod 600 "$TMP"
trap 'shred -u "$TMP" 2>/dev/null || rm -f "$TMP"' EXIT
openssl rand -base64 64 | tr -d '\n' > "$TMP"
az keyvault secret set --vault-name "$KV" -n "$NAME" --file "$TMP" --encoding utf-8 \
  --content-type "HS256 key, 64 random bytes, base64" -o none --only-show-errors
ok "$NAME created (64 random bytes). The value was never shown or saved outside Key Vault."
info "Next: ./scripts/deploy.sh apps"
