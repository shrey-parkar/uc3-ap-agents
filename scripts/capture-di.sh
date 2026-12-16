#!/usr/bin/env bash
# Records Document Intelligence results for the BUILD files into data/fixtures/di/ (Phase 6, for P2).
# Costs about ₹50 once. Re-running skips what is already recorded. Afterwards commit the folder:
#   ./scripts/capture-di.sh --dry-run     count files and pages only
#   ./scripts/capture-di.sh               record (10-20 minutes)
# The key is read into this script's memory with your Contributor rights and never printed or saved.
source "$(dirname "$0")/lib.sh"

require_login
step "Document Intelligence fixtures"
if [ ! -d "$REPO_ROOT/data/generated/uploads" ]; then
  info "Building the generated documents first (about 2 minutes, installs the generator's packages)."
  python3 -m pip install --user --quiet -r "$REPO_ROOT/requirements-gen.txt" -r "$REPO_ROOT/services/api/requirements.txt" \
    || die "Could not install the generator's packages."
  (cd "$REPO_ROOT" && python3 tools/gen/build.py >/dev/null) || die "tools/gen/build.py failed."
fi
python3 -m pip install --user --quiet pypdf pillow pillow-heif requests >/dev/null 2>&1 || true

if [ "${1:-}" = "--dry-run" ]; then
  (cd "$REPO_ROOT" && python3 tools/capture_di.py --dry-run)
  exit $?
fi

UC3_DI_ENDPOINT="$(az cognitiveservices account show -g "$UC3_RG" -n "$UC3_DOCINT_NAME" --query properties.endpoint -o tsv --only-show-errors)" \
  || die "Document Intelligence resource $UC3_DOCINT_NAME not found."
UC3_DI_KEY="$(az cognitiveservices account keys list -g "$UC3_RG" -n "$UC3_DOCINT_NAME" --query key1 -o tsv --only-show-errors)" \
  || die "Could not read the Document Intelligence key."
export UC3_DI_ENDPOINT UC3_DI_KEY
(cd "$REPO_ROOT" && python3 tools/capture_di.py "$@") || die "Capture stopped (message above). Re-run to continue."
unset UC3_DI_KEY
ok "Fixtures in data/fixtures/di/. Commit them on a branch: git checkout -b p1-di-fixtures && git add data/fixtures && git commit -m 'DI fixtures' && git push -u origin p1-di-fixtures"
