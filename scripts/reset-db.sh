#!/usr/bin/env bash
# Empties the project database: drops every table and schema the app created (the old 40-table
# design or the 20-table one) and forgets which migrations ran. The database itself, the server,
# the Entra admin and the identity users stay. Afterwards run ./scripts/migrate.sh to build the
# 20 tables and load the seed data again.
#   ./scripts/reset-db.sh
# It asks you to type the database name before it deletes anything. There is no undo, but all
# data in it is generated sample data that migrate.sh loads again.
source "$(dirname "$0")/lib.sh"

# Only these schemas are touched. dbo (where Azure keeps its own things) is never dropped.
APP_SCHEMAS="'core','accounting','auth','settings','intake','stock','agent','workflow','audit'"

require_login
require_infra
ensure_sqlcmd
DB="$(out sqlDatabase)"
step "Reset database $DB on $(out sqlServerFqdn)"
sql_open_firewall

n_tables="$(sql_value "SELECT COUNT(*) FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name IN ($APP_SCHEMAS)")" \
  || die "Could not connect. Only the SQL admin (the person who ran deploy.sh infra) can reset the database."
info "The database has $n_tables app tables now. All of them, and their data, will be deleted."
if [ "$n_tables" = "0" ]; then
  ok "Nothing to delete."
else
  printf '   Type the database name (%s) to confirm: ' "$DB"
  read -r answer
  [ "$answer" = "$DB" ] || die "Not confirmed. Nothing was deleted."
fi

RESET_SQL="$(mktemp)"
cat >"$RESET_SQL" <<SQL
SET NOCOUNT ON;
DECLARE @sql NVARCHAR(MAX) = N'';
-- 1. foreign keys first, so tables can be dropped in any order
SELECT @sql += N'ALTER TABLE ' + QUOTENAME(s.name) + N'.' + QUOTENAME(t.name)
             + N' DROP CONSTRAINT ' + QUOTENAME(fk.name) + N';' + NCHAR(10)
FROM sys.foreign_keys fk
JOIN sys.tables t  ON t.object_id = fk.parent_object_id
JOIN sys.schemas s ON s.schema_id = t.schema_id
WHERE s.name IN ($APP_SCHEMAS);
EXEC sp_executesql @sql;
-- 2. tables (their indexes and triggers go with them)
SET @sql = N'';
SELECT @sql += N'DROP TABLE ' + QUOTENAME(s.name) + N'.' + QUOTENAME(t.name) + N';' + NCHAR(10)
FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id
WHERE s.name IN ($APP_SCHEMAS);
EXEC sp_executesql @sql;
-- 3. any views, procedures or functions left in those schemas
SET @sql = N'';
SELECT @sql += N'DROP ' + CASE o.type WHEN 'V' THEN N'VIEW' WHEN 'P' THEN N'PROCEDURE' ELSE N'FUNCTION' END
             + N' ' + QUOTENAME(s.name) + N'.' + QUOTENAME(o.name) + N';' + NCHAR(10)
FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id
WHERE s.name IN ($APP_SCHEMAS) AND o.type IN ('V', 'P', 'FN', 'IF', 'TF');
EXEC sp_executesql @sql;
-- 4. remove grants/denies on those schemas (e.g. DENY UPDATE, DELETE ON SCHEMA::audit), then the schemas
SET @sql = N'';
SELECT @sql += N'REVOKE ' + p.permission_name + N' ON SCHEMA::' + QUOTENAME(s.name)
             + N' FROM ' + QUOTENAME(dp.name) + N';' + NCHAR(10)
FROM sys.database_permissions p
JOIN sys.schemas s ON p.class = 3 AND s.schema_id = p.major_id
JOIN sys.database_principals dp ON dp.principal_id = p.grantee_principal_id
WHERE s.name IN ($APP_SCHEMAS);
EXEC sp_executesql @sql;

SET @sql = N'';
SELECT @sql += N'DROP SCHEMA ' + QUOTENAME(name) + N';' + NCHAR(10)
FROM sys.schemas WHERE name IN ($APP_SCHEMAS);
EXEC sp_executesql @sql;
-- 5. forget which migrations ran, so migrate.sh runs them all again
IF OBJECT_ID('dbo.schema_migrations') IS NOT NULL DROP TABLE dbo.schema_migrations;
GO
SQL
sql_file "$RESET_SQL" >/tmp/reset.out 2>&1 || { cat /tmp/reset.out >&2; rm -f "$RESET_SQL"; die "Reset failed (message above). Send it to the project team."; }
rm -f "$RESET_SQL"

left="$(sql_value "SELECT COUNT(*) FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name <> 'dbo'")"
[ "$left" = "0" ] || die "$left tables are still there. Send this message to the project team."
ok "Database is empty (0 app tables). Next: ./scripts/migrate.sh"
