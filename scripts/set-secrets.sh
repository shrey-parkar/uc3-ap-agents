#!/usr/bin/env bash
# Creates the JWT signing key directly inside Key Vault. It is never printed or written to the repo.
#   ./scripts/set-secrets.sh            create it if missing
#   ./scripts/set-secrets.sh --rotate   replace it (everyone must sign in again)
source "$(dirname "$0")/lib.sh"

require_login
require_infra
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
info "Next: ./scripts/migrate.sh"
