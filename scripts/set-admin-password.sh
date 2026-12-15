#!/usr/bin/env bash
# Sets the admin password. You type it (hidden); only its bcrypt hash reaches the database.
#   ./scripts/set-admin-password.sh
source "$(dirname "$0")/lib.sh"

require_login
require_infra
ensure_sqlcmd

python3 -c "import bcrypt" 2>/dev/null || pip install --user --quiet bcrypt >/dev/null 2>&1 \
  || die "Could not install the bcrypt Python package."

step "Admin password (login: admin@uc3-demo.test)"
info "At least 12 characters. Nothing appears while you type: that's normal."
read -rsp "   Password: " P1; echo
read -rsp "   Again:    " P2; echo
[ "$P1" = "$P2" ] || die "The two passwords differ."
[ "${#P1}" -ge 12 ] || die "Too short: use at least 12 characters."

HASH="$(printf '%s' "$P1" | python3 -c 'import sys, bcrypt; print(bcrypt.hashpw(sys.stdin.buffer.read(), bcrypt.gensalt(12)).decode())')"
unset P1 P2
[[ "$HASH" == \$2* ]] || die "Hashing failed."

sql_open_firewall
SQL_FILE="$(mktemp -p /dev/shm 2>/dev/null || mktemp)"
chmod 600 "$SQL_FILE"
cat >"$SQL_FILE" <<SQL
UPDATE core.users
   SET password_hash = '$HASH', is_active = 1, failed_attempts = 0, locked_until = NULL,
       password_changed_at = SYSUTCDATETIME()
 WHERE role = 'admin';
INSERT INTO audit.audit_events (actor_type, actor_id, action, entity, entity_id, outcome)
VALUES ('system', 'set-admin-password.sh', 'user.password_set', 'user', 'admin', 'ok');
SQL
sql_file "$SQL_FILE" >/dev/null || { rm -f "$SQL_FILE"; die "Could not update the admin user."; }
rm -f "$SQL_FILE"
ok "Admin password set and the admin account activated."
