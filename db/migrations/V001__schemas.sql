-- V001: schemas (one per area). Each CREATE SCHEMA must run in its own batch.
-- Conventions for all migrations:
--   * Money DECIMAL(18,2); quantities DECIMAL(18,3); unit prices DECIMAL(18,4)
--   * All timestamps DATETIME2(3) in UTC (SYSUTCDATETIME()); UI shows UAE time (UTC+4)
--   * Status columns are VARCHAR with CHECK lists; allowed moves are documented in docs/phase1/04_status_machines.md
--   * Agents never write tables directly except agent.* and audit.*; everything else goes through the APIs
IF SCHEMA_ID('accounting') IS NULL EXEC('CREATE SCHEMA accounting');
GO
IF SCHEMA_ID('auth') IS NULL EXEC('CREATE SCHEMA auth');
GO
IF SCHEMA_ID('settings') IS NULL EXEC('CREATE SCHEMA settings');
GO
IF SCHEMA_ID('intake') IS NULL EXEC('CREATE SCHEMA intake');
GO
IF SCHEMA_ID('stock') IS NULL EXEC('CREATE SCHEMA stock');
GO
IF SCHEMA_ID('agent') IS NULL EXEC('CREATE SCHEMA agent');
GO
IF SCHEMA_ID('workflow') IS NULL EXEC('CREATE SCHEMA workflow');
GO
IF SCHEMA_ID('audit') IS NULL EXEC('CREATE SCHEMA audit');
GO
