#!/usr/bin/env bash
# Creates the database: runs migrations and seeds that have not run yet, then creates one
# database user per managed identity. Safe to re-run.
#   ./scripts/migrate.sh
source "$(dirname "$0")/lib.sh"

require_login
require_infra
ensure_sqlcmd
step "Connecting to $(out sqlServerFqdn) / $(out sqlDatabase)"
sql_open_firewall

sqlcmd_base -Q "IF OBJECT_ID('dbo.schema_migrations') IS NULL
  CREATE TABLE dbo.schema_migrations (
    version    VARCHAR(100) NOT NULL CONSTRAINT PK_schema_migrations PRIMARY KEY,
    applied_at DATETIME2(3) NOT NULL CONSTRAINT DF_schema_migrations_at DEFAULT SYSUTCDATETIME());" >/tmp/migrate.out 2>&1 \
  || { cat /tmp/migrate.out >&2
       die "Could not connect as $(az account show --query user.name -o tsv) (message above). 'Login failed' means you are not the SQL admin: the person who ran deploy.sh infra is."; }
ok "Connected with your Entra login (no SQL password exists)"

step "Migrations and seeds"
applied=0
for f in db/migrations/V*.sql db/seed/S*.sql; do
  v="$(basename "$f" .sql)"
  if [ "$(sql_value "SELECT COUNT(*) FROM dbo.schema_migrations WHERE version = '$v'")" = "1" ]; then
    info "$v already applied"; continue
  fi
  info "applying $v …"
  sql_file "$f" >/tmp/migrate.out 2>&1 || { cat /tmp/migrate.out >&2; die "$v failed. Nothing after it ran. Send this error to the project team."; }
  sqlcmd_base -Q "INSERT INTO dbo.schema_migrations (version) VALUES ('$v');" >/dev/null
  ok "$v"
  applied=$((applied + 1))
done
[ "$applied" -gt 0 ] || ok "Database already up to date"

step "Database users for the managed identities"
USERS_SQL="$(mktemp)"
for part in api mocks invoice payment followup; do
  name="$(out "identityNames.$part")"
  cat >>"$USERS_SQL" <<SQL
IF DATABASE_PRINCIPAL_ID('$name') IS NULL CREATE USER [$name] FROM EXTERNAL PROVIDER;
ALTER ROLE db_datareader ADD MEMBER [$name];
ALTER ROLE db_datawriter ADD MEMBER [$name];
GRANT EXECUTE TO [$name];
DENY UPDATE, DELETE ON SCHEMA::audit TO [$name];          -- the audit trail is append-only
DENY UPDATE, DELETE ON OBJECT::workflow.approvals TO [$name]; -- approve/reject decisions are append-only
GO
SQL
done
sql_file "$USERS_SQL" >/tmp/migrate.out 2>&1 || { cat /tmp/migrate.out >&2; die "Creating database users failed."; }
rm -f "$USERS_SQL"
ok "5 identity users (api, mocks, invoice, payment, followup): read/write; audit and approvals append-only"
info "Phase 4 narrows these to the exact tables each part needs."

step "What's in the database"
tables="$(sql_value "SELECT COUNT(*) FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name <> 'dbo'")"
printf '   %-26s %s\n' \
  "tables (expect 20)" "$tables" \
  "outlets" "$(sql_value "SELECT COUNT(*) FROM core.outlets")" \
  "users" "$(sql_value "SELECT COUNT(*) FROM core.users")" \
  "settings" "$(sql_value "SELECT COUNT(*) FROM core.settings")" \
  "suppliers" "$(sql_value "SELECT COUNT(*) FROM accounting.suppliers")" \
  "supplier aliases" "$(sql_value "SELECT COUNT(*) FROM accounting.supplier_aliases")" \
  "history invoices" "$(sql_value "SELECT COUNT(*) FROM accounting.invoices")" \
  "history payments" "$(sql_value "SELECT COUNT(*) FROM accounting.payments")" \
  "goods received (lines)" "$(sql_value "SELECT COUNT(*) FROM stock.goods_received_lines")" \
  "goods received (GRNs)" "$(sql_value "SELECT COUNT(DISTINCT grn_number) FROM stock.goods_received_lines")"
if [ "$tables" != "20" ]; then
  warn "Expected 20 tables. If the old 40-table design is still there, run ./scripts/reset-db.sh first, then this script again."
  exit 1
fi
ok "Database ready (20 tables). Next: ./scripts/deploy.sh images"
