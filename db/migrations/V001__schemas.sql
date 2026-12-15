-- V001: schemas for the 20-table design (release 0.4.0). Each CREATE SCHEMA must run in its own batch.
-- Conventions for all migrations:
--   * Money DECIMAL(18,2), always POSITIVE; doc_type / line_type says which way it counts.
--   * Quantities DECIMAL(18,3); unit prices DECIMAL(18,4).
--   * Timestamps DATETIME2(3) in UTC (SYSUTCDATETIME()); the UI shows UAE time (UTC+4).
--   * Status columns are VARCHAR with CHECK lists; allowed moves are in data/master/status_machines.json.
--   * Agents write only agent.* and audit.* directly; everything else goes through the API after checks.
--   * Text is NVARCHAR so Arabic stores correctly. Azure SQL default collation is case-insensitive,
--     so UNIQUE on text (e.g. supplier aliases) ignores case.
IF SCHEMA_ID('core') IS NULL EXEC('CREATE SCHEMA core');
GO
IF SCHEMA_ID('accounting') IS NULL EXEC('CREATE SCHEMA accounting');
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
