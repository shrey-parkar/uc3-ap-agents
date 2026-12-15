-- V007: agent memory. Runs, LangGraph checkpoints (resume after a crash) and per-segment results.

CREATE TABLE agent.runs (
    run_id         BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_runs PRIMARY KEY,
    agent          VARCHAR(20)   NOT NULL,
    trigger_kind   VARCHAR(12)   NOT NULL,
    triggered_by   INT           NULL CONSTRAINT FK_runs_user REFERENCES auth.users(user_id),
    doc_id         BIGINT        NULL CONSTRAINT FK_runs_document REFERENCES intake.documents(doc_id),
    batch_id       BIGINT        NULL,      -- FK added in V008
    attempt        INT           NOT NULL CONSTRAINT DF_runs_attempt DEFAULT 1,
    status         VARCHAR(12)   NOT NULL CONSTRAINT DF_runs_status DEFAULT 'running',
    error_text     NVARCHAR(2000) NULL,
    tokens_in      INT           NOT NULL CONSTRAINT DF_runs_tin DEFAULT 0,
    tokens_out     INT           NOT NULL CONSTRAINT DF_runs_tout DEFAULT 0,
    di_pages       INT           NOT NULL CONSTRAINT DF_runs_dip DEFAULT 0,
    cost_inr       DECIMAL(12,4) NOT NULL CONSTRAINT DF_runs_cost DEFAULT 0,
    started_at     DATETIME2(3)  NOT NULL CONSTRAINT DF_runs_started DEFAULT SYSUTCDATETIME(),
    finished_at    DATETIME2(3)  NULL,
    CONSTRAINT CK_runs_agent CHECK (agent IN ('invoice_agent', 'payment_agent', 'followup')),
    CONSTRAINT CK_runs_trigger CHECK (trigger_kind IN ('queue', 'schedule', 'manual', 'retry')),
    CONSTRAINT CK_runs_status CHECK (status IN ('running', 'succeeded', 'failed', 'skipped'))
);
GO
CREATE INDEX IX_runs_doc ON agent.runs(doc_id);
GO

-- LangGraph state after each node, so a retried run resumes where it stopped.
CREATE TABLE agent.checkpoints (
    thread_id      VARCHAR(60)   NOT NULL,   -- e.g. 'doc:D-000901' or 'batch:B-2026-W51:v1'
    checkpoint_no  INT           NOT NULL,
    node_name      VARCHAR(60)   NOT NULL,
    run_id         BIGINT        NOT NULL CONSTRAINT FK_checkpoints_run REFERENCES agent.runs(run_id),
    state_json     NVARCHAR(MAX) NOT NULL,
    created_at     DATETIME2(3)  NOT NULL CONSTRAINT DF_checkpoints_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_checkpoints PRIMARY KEY (thread_id, checkpoint_no),
    CONSTRAINT CK_checkpoints_json CHECK (ISJSON(state_json) = 1)
);
GO

-- The Invoice Agent's full answer per segment: what it read, decided and why.
CREATE TABLE agent.segment_results (
    result_id             BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_segment_results PRIMARY KEY,
    segment_id            BIGINT        NOT NULL CONSTRAINT FK_results_segment REFERENCES intake.document_segments(segment_id),
    run_id                BIGINT        NOT NULL CONSTRAINT FK_results_run REFERENCES agent.runs(run_id),
    is_current            BIT           NOT NULL,
    classification_json   NVARCHAR(MAX) NULL,
    extraction_json       NVARCHAR(MAX) NULL,   -- fixed structure: schemas/extraction.schema.json
    supplier_match_json   NVARCHAR(MAX) NULL,
    duplicate_json        NVARCHAR(MAX) NULL,
    math_json             NVARCHAR(MAX) NULL,   -- model's working (calculator calls)
    validator_json        NVARCHAR(MAX) NULL,   -- independent re-check
    final_status          VARCHAR(20)   NOT NULL,
    status_reason         NVARCHAR(1000) NULL,
    created_at            DATETIME2(3)  NOT NULL CONSTRAINT DF_results_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_results_extraction_json CHECK (extraction_json IS NULL OR ISJSON(extraction_json) = 1)
);
GO
CREATE UNIQUE INDEX UX_results_one_current ON agent.segment_results(segment_id) WHERE is_current = 1;
GO
