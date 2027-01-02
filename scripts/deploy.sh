#!/usr/bin/env bash
# Deploy UC3 to Azure.
#   ./scripts/deploy.sh infra [--what-if]   create/update every Azure resource (Bicep)
#   ./scripts/deploy.sh images              build the 4 container images inside ACR
#   ./scripts/deploy.sh apps                switch apps and jobs to our images, then health-check
#   ./scripts/deploy.sh all                 infra → images → apps (roles must already be in place)
# Safe to re-run: Bicep only changes what differs and never deletes resources (incremental mode).
source "$(dirname "$0")/lib.sh"

MODE="${1:-}"
WHAT_IF="false"
[ "${2:-}" = "--what-if" ] && WHAT_IF="true"
IMAGES=(web api mock worker)

usage() { sed -n '2,7p' "$0"; exit 2; }
[[ "$MODE" =~ ^(infra|images|apps|all)$ ]] || usage

# The Gmail app password for SMTP: reused from the running payment job (a redeploy keeps it), else taken
# from UC3_SMTP_PASSWORD if you exported it in this shell, else asked once without echo. It only ever
# lives in this process and in the jobs' Container Apps secrets; never in a file or in the repository.
prepare_smtp_password() {
  if [ -z "${UC3_SMTP_PASSWORD:-}" ]; then
    UC3_SMTP_PASSWORD="$(az containerapp job secret show -n "${UC3_PREFIX}-job-payment" -g "$UC3_RG" \
      --secret-name smtp-password --query value -o tsv --only-show-errors 2>/dev/null || true)"
  fi
  if [ -z "${UC3_SMTP_PASSWORD:-}" ] && [ -n "${UC3_SMTP_USER:-}" ] && [ "$WHAT_IF" != "true" ] && [ -t 0 ]; then
    read -r -s -p "   Gmail app password for $UC3_SMTP_USER (16 letters; Enter = no email for now): " UC3_SMTP_PASSWORD
    echo
  fi
  if [ -z "${UC3_SMTP_PASSWORD:-}" ]; then
    warn "No SMTP password: everything deploys, emails are skipped (set UC3_SMTP_USER in infra/config.env, then re-run)."
  fi
  export UC3_SMTP_PASSWORD="${UC3_SMTP_PASSWORD:-}"
}

prepare_parameters() {
  local me
  me="$(signed_in_user)" || die "Could not read your Entra user."
  export UC3_SQL_ADMIN_OBJECT_ID="${me%% *}"
  export UC3_SQL_ADMIN_LOGIN="${me#* }"
  # Keep the existing SQL admin if the deployment already exists (someone else may re-run it).
  local existing_admin
  existing_admin="$(az sql server list -g "$UC3_RG" --query "[?starts_with(name, '${UC3_PREFIX}-sql-')].administrators.login | [0]" -o tsv --only-show-errors 2>/dev/null || true)"
  if [ -n "$existing_admin" ] && [ "$existing_admin" != "None" ]; then
    UC3_SQL_ADMIN_LOGIN="$existing_admin"
    UC3_SQL_ADMIN_OBJECT_ID="$(az sql server list -g "$UC3_RG" --query "[?starts_with(name, '${UC3_PREFIX}-sql-')].administrators.sid | [0]" -o tsv)"
    export UC3_SQL_ADMIN_LOGIN UC3_SQL_ADMIN_OBJECT_ID
  fi
  prepare_smtp_password
  UC3_AUTH_MODE="$(auth_mode)"; export UC3_AUTH_MODE
  if keys_mode; then
    check_key_access
    # Reuse the login signing key the API already has, so a redeploy doesn't sign everyone out.
    # It only ever lives in this process and in the API's Container Apps secrets.
    UC3_JWT_SIGNING_KEY="$(az containerapp secret show -n "${UC3_PREFIX}-api" -g "$UC3_RG" \
      --secret-name jwt-signing-key --query value -o tsv --only-show-errors 2>/dev/null || true)"
    if [ -z "$UC3_JWT_SIGNING_KEY" ] || [ "${UC3_NEW_JWT:-}" = "1" ]; then
      UC3_JWT_SIGNING_KEY="$(openssl rand -base64 64 | tr -d '\n')"
      info "New login signing key created (kept only as a Container Apps secret of the API)."
    fi
    export UC3_JWT_SIGNING_KEY
  fi
  # Don't switch running apps back to placeholder images on an infra-only re-run.
  if [ -z "${UC3_USE_ACR_IMAGES:-}" ]; then
    if [ "$(out useAcrImages)" = "True" ] || [ "$(out useAcrImages)" = "true" ]; then
      UC3_IMAGE_TAG="$(out imageTag)"
      export UC3_USE_ACR_IMAGES=true UC3_IMAGE_TAG
    else
      export UC3_USE_ACR_IMAGES=false UC3_IMAGE_TAG=latest
    fi
  fi
}

deploy_infra() {
  prepare_parameters
  local verb="create"
  [ "$WHAT_IF" = "true" ] && verb="what-if"
  step "Infrastructure ($verb) → $UC3_RG"
  info "Sign-in mode: $UC3_AUTH_MODE$(keys_mode && echo " (service keys as Container Apps secrets; SQL still uses identities)")"
  info "SQL admin: $UC3_SQL_ADMIN_LOGIN · email: ${UC3_SMTP_USER:-off} · images: $([ "$UC3_USE_ACR_IMAGES" = true ] && echo "ours ($UC3_IMAGE_TAG)" || echo placeholder)"
  if [ "$verb" = "what-if" ]; then
    az deployment group what-if -g "$UC3_RG" -n "$UC3_DEPLOYMENT_NAME" \
      --parameters infra/main.bicepparam --mode Incremental --only-show-errors
    echo; info "Nothing was changed. If the list looks right: ./scripts/deploy.sh infra"
    keys_mode && info "Azure hides secret values in this preview. Still, share screenshots of the summary only, not of 'secrets' lines."
    return
  fi
  info "This takes 10-20 minutes the first time. Progress: portal → $UC3_RG → Deployments."
  az deployment group create -g "$UC3_RG" -n "$UC3_DEPLOYMENT_NAME" \
    --parameters infra/main.bicepparam --mode Incremental -o none --only-show-errors
  ok "Infrastructure deployed"
  printf '   %-16s %s\n' "Web" "$(out webUrl)" "API" "$(out apiUrl)" "Storage" "$(out storageName)" \
    "SQL" "$(out sqlServerFqdn) / $(out sqlDatabase)" "Key Vault" "$(out keyVaultName)" \
    "Registry" "$(out acrLoginServer)" "Email sender" "$(out emailSender)"
}

build_images() {
  require_infra
  local acr tag
  acr="$(out acrName)"; tag="$(image_tag)"
  step "Building ${#IMAGES[@]} images in $acr (tag $tag)"
  info "ACR builds them itself: no Docker needed here. About 3-4 minutes per image."
  for name in "${IMAGES[@]}"; do
    info "→ uc3/$name:$tag"
    if ! az acr build -r "$acr" -t "uc3/$name:$tag" -f "services/$name/Dockerfile" services \
         --only-show-errors --no-logs -o none 2>/tmp/acr-build.err; then
      if grep -q "TasksOperationsNotAllowed" /tmp/acr-build.err; then
        die "This subscription does not allow ACR builds (TasksOperationsNotAllowed). Send this to the project team: images will be built another way."
      fi
      cat /tmp/acr-build.err >&2
      die "Build of $name failed. Full log: az acr task logs -r $acr (send the output to the project team)."
    fi
    ok "uc3/$name:$tag"
  done
}

roles_in_place() {
  local pid acr_id
  pid="$(identity_field "$(out identityNames.api)" principalId)"
  acr_id="$(resource_id "$(out acrName)" Microsoft.ContainerRegistry/registries)"
  [ "$(az role assignment list --scope "$acr_id" --query "[?principalId=='$pid' && roleDefinitionName=='AcrPull'] | length(@)" -o tsv --only-show-errors)" != "0" ]
}

wait_healthy() { # wait_healthy <label> <url>
  local _
  for _ in $(seq 1 30); do
    if curl -fsS --max-time 20 "$2" >/dev/null 2>&1; then ok "$1 healthy ($2)"; return 0; fi
    sleep 10
  done
  fail "$1 did not answer at $2 after 5 minutes"; return 1
}

deploy_apps() {
  require_infra
  local acr tag missing=()
  acr="$(out acrName)"; tag="$(image_tag)"
  for name in "${IMAGES[@]}"; do
    az acr repository show-tags -n "$acr" --repository "uc3/$name" -o tsv --only-show-errors 2>/dev/null | grep -qx "$tag" || missing+=("$name")
  done
  [ ${#missing[@]} -eq 0 ] || die "Images for tag $tag not built yet (${missing[*]}). Run: ./scripts/deploy.sh images"
  keys_mode || roles_in_place || die "Role assignments are missing (apps could not pull their images). Run ./scripts/roles.sh first (you or Ananya), or use keys mode (UC3_AUTH_MODE=\"keys\" in infra/config.env)."
  export UC3_USE_ACR_IMAGES=true UC3_IMAGE_TAG="$tag"
  WHAT_IF="false" deploy_infra
  step "Health checks (first start can take a minute)"
  local bad=0
  wait_healthy "web" "$(out webUrl)/health" || bad=1
  wait_healthy "api" "$(out apiUrl)/health" || bad=1
  info "API deep check (SQL, Blob, login key):"
  curl -fsS --max-time 60 "$(out apiUrl)/health/deep" | python3 -m json.tool || bad=1
  [ "$bad" -eq 0 ] || die "Some checks failed. Send this output to the project team."
  ok "Apps running on images $tag. Open $(out webUrl)"
}

require_login
case "$MODE" in
  infra)  deploy_infra ;;
  images) build_images ;;
  apps)   deploy_apps ;;
  all)    deploy_infra; keys_mode || roles_in_place || die "Run ./scripts/roles.sh, wait 10 minutes, then ./scripts/deploy.sh images && ./scripts/deploy.sh apps"
          build_images; deploy_apps ;;
esac
