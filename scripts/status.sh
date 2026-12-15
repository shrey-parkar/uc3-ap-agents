#!/usr/bin/env bash
# What is deployed and is it healthy?
#   ./scripts/status.sh           URLs, health checks, last run of each job
#   ./scripts/status.sh --prove   run the Phase 3 proof job and show its result
source "$(dirname "$0")/lib.sh"

require_login
require_infra

show_status() {
  step "Deployment"
  printf '   %-16s %s\n' "Web" "$(out webUrl)" "API" "$(out apiUrl)" \
    "Images" "$( [[ "$(out useAcrImages)" =~ ^[Tt]rue$ ]] && echo "ours ($(out imageTag))" || echo "placeholder (run deploy.sh images, then apps)")" \
    "Sign-in mode" "$(out authMode)" \
    "Event Grid" "$( [[ "$(out eventGridEnabled)" =~ ^[Tt]rue$ ]] && echo on || echo "off (provider not registered yet)")" \
    "Email sender" "$(out emailSender)"

  step "Health"
  for pair in "web|$(out webUrl)/health" "api|$(out apiUrl)/health"; do
    if curl -fsS --max-time 60 "${pair#*|}" >/dev/null 2>&1; then ok "${pair%%|*}"; else fail "${pair%%|*} not answering (${pair#*|})"; fi
  done
  if [[ "$(out useAcrImages)" =~ ^[Tt]rue$ ]]; then
    info "API deep check:"; curl -fsS --max-time 60 "$(out apiUrl)/health/deep" | python3 -m json.tool || true
  fi

  step "Jobs: last run"
  for j in invoice payment followup proof; do
    name="$(out "jobNames.$j")"
    last="$(az containerapp job execution list -n "$name" -g "$UC3_RG" \
            --query "sort_by(@, &properties.startTime)[-1].[properties.status, properties.startTime]" -o tsv --only-show-errors 2>/dev/null | paste -sd' ')"
    printf '   %-22s %s\n' "$name" "${last:-never run}"
  done
}

prove() {
  [[ "$(out useAcrImages)" =~ ^[Tt]rue$ ]] || die "The proof needs our images. Run ./scripts/deploy.sh images and ./scripts/deploy.sh apps first."
  local job exec status _
  job="$(out jobNames.proof)"
  step "Starting $job"
  exec="$(az containerapp job start -n "$job" -g "$UC3_RG" --query name -o tsv --only-show-errors)"
  info "execution $exec: usually 1-2 minutes"
  for _ in $(seq 1 60); do
    status="$(az containerapp job execution show -n "$job" -g "$UC3_RG" --job-execution-name "$exec" \
              --query properties.status -o tsv --only-show-errors 2>/dev/null || true)"
    case "$status" in Succeeded|Failed|Stopped|Degraded) break ;; esac
    sleep 10
  done
  info "finished: ${status:-unknown}"

  step "Result"
  local dir file
  dir="$(mktemp -d)"; file="$dir/latest.json"   # a new path: az may refuse to overwrite an existing file
  if az storage blob download --account-name "$(out storageName)" -c outputs -n _proof/latest.json \
       -f "$file" --auth-mode "$(keys_mode && echo key || echo login)" -o none --only-show-errors 2>"$dir/err"; then
    python3 - "$file" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
icons = {"ok": "✅", "failed": "❌", "skipped": "⏭️ "}
for s in r["steps"]:
    print(f"   {icons.get(s['status'], '?')} {s['step']:<26} {s['detail']}")
print(f"\n   sign-in mode {r.get('auth_mode', 'identity')}")
print(f"   ran {r['ran_at']} · images {r['image_tag']} · tokens {r['tokens_in']} in / {r['tokens_out']} out · ₹{r['cost_inr']}")
print("\n   " + ("✅ PROOF PASSED" if r["passed"] else "❌ PROOF FAILED: send this output to the project team"))
PY
  else
    warn "Could not read outputs/_proof/latest.json: $(head -c 300 "$dir/err")"
    info "Job finished '$status': Succeeded means every check passed (the job exits with an error if any fails)."
    info "Job logs:"
    az extension add --name log-analytics --only-show-errors >/dev/null 2>&1 || true
    az monitor log-analytics query -w "$(out workspaceCustomerId)" --only-show-errors -o tsv --analytics-query \
      "ContainerAppConsoleLogs_CL | where ContainerJobName_s == '$job' | where TimeGenerated > ago(30m) | project TimeGenerated, Log_s | order by TimeGenerated asc" \
      || info "Logs appear in Log Analytics after a few minutes: portal → $job → Execution history → Console logs"
  fi
  rm -rf "$dir"
}

case "${1:-}" in
  --prove) prove ;;
  "")      show_status ;;
  *)       sed -n '2,4p' "$0"; exit 2 ;;
esac
