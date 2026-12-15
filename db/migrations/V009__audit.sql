-- V009: audit trail. Append-only: the application identity gets INSERT and SELECT only (Phase 3).

CREATE TABLE audit.events (
    event_id      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_audit_events PRIMARY KEY,
    occurred_at   DATETIME2(3)  NOT NULL CONSTRAINT DF_audit_at DEFAULT SYSUTCDATETIME(),
    actor_type    VARCHAR(8)    NOT NULL,
    actor_id      VARCHAR(50)   NOT NULL,   -- user id, 'invoice-agent', 'payment-agent', 'followup', 'system'
    action        VARCHAR(60)   NOT NULL,   -- e.g. login, upload.accepted, review.fix, batch.approve, batch.mark_paid, email.sent
    object_type   VARCHAR(30)   NULL,
    object_id     VARCHAR(60)   NULL,
    outcome       VARCHAR(8)    NOT NULL,
    details_json  NVARCHAR(MAX) NULL,       -- ids and amounts only; never document text or secrets
    trace_id      VARCHAR(64)   NULL,       -- links to Application Insights
    CONSTRAINT CK_audit_actor CHECK (actor_type IN ('user', 'agent', 'system')),
    CONSTRAINT CK_audit_outcome CHECK (outcome IN ('ok', 'refused', 'error'))
);
GO
CREATE INDEX IX_audit_object ON audit.events(object_type, object_id);
GO

CREATE TABLE audit.model_calls (
    call_id           BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_model_calls PRIMARY KEY,
    run_id            BIGINT        NOT NULL CONSTRAINT FK_model_calls_run REFERENCES agent.runs(run_id),
    node_name         VARCHAR(60)   NOT NULL,
    deployment        VARCHAR(60)   NOT NULL,
    tokens_in         INT           NOT NULL,
    tokens_cached     INT           NOT NULL CONSTRAINT DF_model_cached DEFAULT 0,
    tokens_out        INT           NOT NULL,
    cost_inr          DECIMAL(12,4) NOT NULL,
    latency_ms        INT           NOT NULL,
    outcome           VARCHAR(12)   NOT NULL,
    called_at         DATETIME2(3)  NOT NULL CONSTRAINT DF_model_calls_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_model_outcome CHECK (outcome IN ('ok', 'invalid_json', 'throttled', 'error'))
);
GO

CREATE TABLE audit.tool_calls (
    call_id        BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_tool_calls PRIMARY KEY,
    run_id         BIGINT        NOT NULL CONSTRAINT FK_tool_calls_run REFERENCES agent.runs(run_id),
    tool_name      VARCHAR(60)   NOT NULL,   -- calc, add_days, end_of_month, list_creditors, find_duplicate_candidates, di_analyze ...
    arguments_json NVARCHAR(MAX) NULL,
    result_json    NVARCHAR(MAX) NULL,
    outcome        VARCHAR(8)    NOT NULL,
    latency_ms     INT           NOT NULL,
    cost_inr       DECIMAL(12,4) NOT NULL CONSTRAINT DF_tool_cost DEFAULT 0,   -- e.g. Document Intelligence pages
    called_at      DATETIME2(3)  NOT NULL CONSTRAINT DF_tool_calls_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_tool_outcome CHECK (outcome IN ('ok', 'refused', 'error'))
);
GO
