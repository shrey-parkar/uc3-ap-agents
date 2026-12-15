#!/usr/bin/env bash
# Shared helpers for every script. Sourced, never run directly.
# shellcheck disable=SC2034  # variables used by the scripts that source this file

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../infra/config.env
set -a; source "$REPO_ROOT/infra/config.env"; set +a
cd "$REPO_ROOT"

if [ -t 1 ]; then
  BOLD=$'\e[1m'; GREEN=$'\e[32m'; YELLOW=$'\e[33m'; RED=$'\e[31m'; DIM=$'\e[2m'; NC=$'\e[0m'
else
  BOLD=""; GREEN=""; YELLOW=""; RED=""; DIM=""; NC=""
fi

ok()   { printf '%s✅ %s%s\n' "$GREEN" "$*" "$NC"; }
warn() { printf '%s⚠️  %s%s\n' "$YELLOW" "$*" "$NC"; }
fail() { printf '%s❌ %s%s\n' "$RED" "$*" "$NC" >&2; }
info() { printf '%s   %s%s\n' "$DIM" "$*" "$NC"; }
step() { printf '\n%s▶ %s%s\n' "$BOLD" "$*" "$NC"; }
die()  { fail "$*"; exit 1; }

require_login() {
  az account show --only-show-errors -o none 2>/dev/null \
    || die "Not signed in to Azure. Reopen Cloud Shell (it signs you in automatically)."
}

# Value from the last infrastructure deployment, e.g. `out storageName` or `out jobNames.proof`.
out() {
  local first="${1%%.*}" rest query
  rest="${1#*.}"
  if [ "$rest" = "$1" ]; then query="properties.outputs.${first}.value"; else query="properties.outputs.${first}.value.${rest}"; fi
  az deployment group show -g "$UC3_RG" -n "$UC3_DEPLOYMENT_NAME" --query "$query" -o tsv --only-show-errors 2>/dev/null || true
}

require_infra() {
  [ -n "$(out storageName)" ] || die "Infrastructure not deployed yet. Run: ./scripts/deploy.sh infra"
}

resource_id() { # resource_id <name> <type>
  az resource show -g "$UC3_RG" -n "$1" --resource-type "$2" --query id -o tsv --only-show-errors
}

identity_field() { # identity_field <identity name> <principalId|clientId>
  az identity show -g "$UC3_RG" -n "$1" --query "$2" -o tsv --only-show-errors
}

signed_in_user() { # prints "<objectId> <upn>"
  az ad signed-in-user show --query "[id, userPrincipalName]" -o tsv --only-show-errors | paste -sd' '
}

# identity | keys (infra/config.env). Keys mode: apps use service keys kept as Container Apps secrets.
auth_mode() {
  case "${UC3_AUTH_MODE:-identity}" in
    identity|keys) echo "${UC3_AUTH_MODE:-identity}" ;;
    *) die "UC3_AUTH_MODE in infra/config.env must be 'identity' or 'keys' (now '${UC3_AUTH_MODE}')." ;;
  esac
}
keys_mode() { [ "$(auth_mode)" = "keys" ]; }

# Keys mode needs key access switched on for the two AI resources (it is on by default).
check_key_access() {
  local name disabled
  for name in "$UC3_FOUNDRY_NAME" "$UC3_DOCINT_NAME"; do
    disabled="$(az cognitiveservices account show -g "$UC3_RG" -n "$name" --query properties.disableLocalAuth -o tsv --only-show-errors 2>/dev/null || true)"
    [ "$disabled" != "true" ] || die "$name has key access switched off (disableLocalAuth). Keys mode needs it on: portal → $name → Keys and Endpoint, or ask the project team."
  done
}

provider_registered() {
  [ "$(az provider show -n "$1" --query registrationState -o tsv --only-show-errors 2>/dev/null)" = "Registered" ]
}

image_tag() {
  # The image tag is the Git commit, so the code in the repo and the code running always match.
  if git -C "$REPO_ROOT" rev-parse --short=8 HEAD >/dev/null 2>&1; then
    local tag; tag="$(git -C "$REPO_ROOT" rev-parse --short=8 HEAD)"
    if [ -n "$(git -C "$REPO_ROOT" status --porcelain -- services)" ]; then tag="${tag}-dirty"; fi
    echo "$tag"
  else
    echo "v$(cat "$REPO_ROOT/VERSION")"
  fi
}

# ---------------------------------------------------------------- SQL helpers

SQLCMD_AUTH="${UC3_SQLCMD_AUTH:-ActiveDirectoryAzCli}"
SQL_FW_RULE=""

ensure_sqlcmd() {
  if command -v sqlcmd >/dev/null && sqlcmd --version 2>&1 | grep -qiE 'sqlcmd: v?[0-9]|Version: v[0-9]'; then return; fi
  info "Installing the modern sqlcmd (go-sqlcmd) into ~/.local/bin …"
  mkdir -p "$HOME/.local/bin"
  curl -fsSL https://github.com/microsoft/go-sqlcmd/releases/latest/download/sqlcmd-linux-amd64.tar.bz2 \
    | tar -xj -C "$HOME/.local/bin" sqlcmd
  export PATH="$HOME/.local/bin:$PATH"
  sqlcmd --version 2>&1 | grep -qiE 'sqlcmd: v?[0-9]|Version: v[0-9]' || die "Could not install sqlcmd."
}

sql_open_firewall() {
  local server ip
  server="$(out sqlServerName)"
  ip="$(curl -fsS --max-time 10 https://api.ipify.org || curl -fsS --max-time 10 https://ifconfig.me)"
  [ -n "$ip" ] || die "Could not find this Cloud Shell's public address."
  SQL_FW_RULE="cloudshell-temp-$(date +%s)"
  az sql server firewall-rule create -g "$UC3_RG" -s "$server" -n "$SQL_FW_RULE" \
    --start-ip-address "$ip" --end-ip-address "$ip" -o none --only-show-errors
  info "Opened the SQL firewall for this Cloud Shell only ($ip); it closes when the script ends."
  trap sql_close_firewall EXIT
  sleep 10 # firewall rules take a few seconds
}

sql_close_firewall() {
  [ -n "$SQL_FW_RULE" ] || return 0
  az sql server firewall-rule delete -g "$UC3_RG" -s "$(out sqlServerName)" -n "$SQL_FW_RULE" -o none --only-show-errors \
    && info "Closed the temporary SQL firewall rule." \
    || warn "Could not remove firewall rule $SQL_FW_RULE; delete it in the portal (SQL server → Networking)."
  SQL_FW_RULE=""
}

sqlcmd_base() {
  sqlcmd -S "tcp:$(out sqlServerFqdn),1433" -d "$(out sqlDatabase)" \
    --authentication-method "$SQLCMD_AUTH" -b -I "$@"
}

sql_file()  { sqlcmd_base -i "$1"; }
sql_value() { sqlcmd_base -h -1 -W -Q "SET NOCOUNT ON; $1" | head -n1 | tr -d '[:space:]'; }
