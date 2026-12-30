-- P1 runs this ONCE per teammate in the uc3ap database (Azure portal → SQL database uc3ap →
-- Query editor, signed in as the Entra admin). Replace the address, keep the brackets.
-- Same rights as the agents: read and write the tables, never change or delete the audit trail
-- or approval decisions. Nobody gets db_owner, and nobody resets the shared database alone.

DECLARE @who sysname = N'teammate@parkar.in';   -- ← the teammate's Entra sign-in

DECLARE @sql nvarchar(max) =
  N'IF DATABASE_PRINCIPAL_ID(' + QUOTENAME(@who, '''') + N') IS NULL CREATE USER ' + QUOTENAME(@who) + N' FROM EXTERNAL PROVIDER;'
+ N' ALTER ROLE db_datareader ADD MEMBER ' + QUOTENAME(@who) + N';'
+ N' ALTER ROLE db_datawriter ADD MEMBER ' + QUOTENAME(@who) + N';'
+ N' GRANT EXECUTE TO ' + QUOTENAME(@who) + N';'
+ N' DENY UPDATE, DELETE ON SCHEMA::audit TO ' + QUOTENAME(@who) + N';'
+ N' DENY UPDATE, DELETE ON OBJECT::workflow.approvals TO ' + QUOTENAME(@who) + N';';
EXEC sp_executesql @sql;

-- Check:
SELECT dp.name, r.name AS role_name
FROM sys.database_principals dp
LEFT JOIN sys.database_role_members m ON m.member_principal_id = dp.principal_id
LEFT JOIN sys.database_principals r ON r.principal_id = m.role_principal_id
WHERE dp.name = @who;

-- Firewall (portal → SQL server uc3ap-sql-pzhlfs → Networking → Add your client IPv4 address):
-- each laptop's public IP once; home and office IPs differ.
