-- V009: audit trail. Table 20 of 20. Append-only: every app identity gets INSERT and SELECT only
-- (UPDATE and DELETE are denied by scripts/migrate.sh).

CREATE TABLE audit.audit_events (
    event_id      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_audit_events PRIMARY KEY,
    occurred_at   DATETIME2(3)  NOT NULL CONSTRAINT DF_audit_at DEFAULT SYSUTCDATETIME(),
    actor_type    VARCHAR(8)    NOT NULL,
    actor_id      VARCHAR(50)   NOT NULL,   -- user id, 'invoice-agent', 'payment-agent', 'followup', 'system'
    action        VARCHAR(60)   NOT NULL,   -- e.g. login.failed, upload.rejected, invoice.fixed, approval.recorded,
                                            --      bank_file.downloaded, batch.marked_paid, email.sent
    entity        VARCHAR(30)   NULL,       -- e.g. invoice, document, batch_version, supplier
    entity_id     VARCHAR(60)   NULL,
    outcome       VARCHAR(8)    NOT NULL,
    old_json      NVARCHAR(MAX) NULL,       -- values before a change (e.g. old bank details, a fixed field)
    new_json      NVARCHAR(MAX) NULL,       -- values after; ids and amounts only, never document text or secrets
    dedupe_key    VARCHAR(120)  NULL,       -- e.g. 'reminder:approve:B-2026-W51:v2:2026-12-16'
    trace_id      VARCHAR(64)   NULL,       -- links to Application Insights
    CONSTRAINT CK_audit_actor CHECK (actor_type IN ('user', 'agent', 'system')),
    CONSTRAINT CK_audit_outcome CHECK (outcome IN ('ok', 'denied', 'error'))
);
GO
CREATE INDEX IX_audit_entity ON audit.audit_events(entity, entity_id);
GO
CREATE INDEX IX_audit_time ON audit.audit_events(occurred_at);
GO
-- Stops the same reminder or alert email from being sent twice.
CREATE UNIQUE INDEX UX_audit_dedupe ON audit.audit_events(dedupe_key) WHERE dedupe_key IS NOT NULL;
GO
