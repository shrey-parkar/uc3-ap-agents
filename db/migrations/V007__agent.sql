-- V007: agent memory and logging. Tables 18-19 of 20.

-- 18. One row per agent run. checkpoint_json holds the latest LangGraph state so a retried run
--     resumes where it stopped (replaces the separate checkpoints table of the 40-table design).
CREATE TABLE agent.agent_runs (
    run_id            BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_agent_runs PRIMARY KEY,
    agent             VARCHAR(20)   NOT NULL,
    trigger_kind      VARCHAR(12)   NOT NULL,
    triggered_by      INT           NULL CONSTRAINT FK_runs_user REFERENCES core.users(user_id),
    file_id           BIGINT        NULL CONSTRAINT FK_runs_file REFERENCES intake.files(file_id),
    batch_version_id  BIGINT        NULL,      -- FK added in V008
    attempt           INT           NOT NULL CONSTRAINT DF_runs_attempt DEFAULT 1,
    status            VARCHAR(12)   NOT NULL CONSTRAINT DF_runs_status DEFAULT 'running',
    checkpoint_step   VARCHAR(60)   NULL,
    checkpoint_json   NVARCHAR(MAX) NULL,
    error_text        NVARCHAR(2000) NULL,
    tokens_in         INT           NOT NULL CONSTRAINT DF_runs_tin DEFAULT 0,
    tokens_out        INT           NOT NULL CONSTRAINT DF_runs_tout DEFAULT 0,
    di_pages          INT           NOT NULL CONSTRAINT DF_runs_dip DEFAULT 0,
    cost_inr          DECIMAL(12,4) NOT NULL CONSTRAINT DF_runs_cost DEFAULT 0,
    started_at        DATETIME2(3)  NOT NULL CONSTRAINT DF_runs_started DEFAULT SYSUTCDATETIME(),
    finished_at       DATETIME2(3)  NULL,
    CONSTRAINT CK_runs_agent CHECK (agent IN ('invoice_agent', 'payment_agent', 'followup')),
    CONSTRAINT CK_runs_trigger CHECK (trigger_kind IN ('queue', 'schedule', 'manual', 'retry')),
    CONSTRAINT CK_runs_status CHECK (status IN ('running', 'succeeded', 'failed', 'skipped')),
    CONSTRAINT CK_runs_finished CHECK (status = 'running' OR finished_at IS NOT NULL)
);
GO
CREATE INDEX IX_runs_file ON agent.agent_runs(file_id);
GO
CREATE INDEX IX_runs_started ON agent.agent_runs(started_at);
GO

-- 19. Every model call (tokens, cost, latency) and every tool call (inputs, outputs) inside a run.
CREATE TABLE agent.agent_calls (
    call_id        BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_agent_calls PRIMARY KEY,
    run_id         BIGINT        NOT NULL CONSTRAINT FK_calls_run REFERENCES agent.agent_runs(run_id),
    kind           VARCHAR(6)    NOT NULL,
    name           VARCHAR(60)   NOT NULL,   -- deployment (gpt-5-mini) or tool name (calc, di_analyze ...)
    node_name      VARCHAR(60)   NULL,       -- LangGraph node that made the call
    call_role      VARCHAR(8)    NOT NULL,
    input_json     NVARCHAR(MAX) NULL,       -- tool arguments; never secrets; model prompts are not stored
    output_json    NVARCHAR(MAX) NULL,
    tokens_in      INT           NOT NULL CONSTRAINT DF_calls_tin DEFAULT 0,
    tokens_cached  INT           NOT NULL CONSTRAINT DF_calls_tcached DEFAULT 0,
    tokens_out     INT           NOT NULL CONSTRAINT DF_calls_tout DEFAULT 0,
    cost_inr       DECIMAL(12,4) NOT NULL CONSTRAINT DF_calls_cost DEFAULT 0,
    latency_ms     INT           NOT NULL,
    outcome        VARCHAR(12)   NOT NULL,
    called_at      DATETIME2(3)  NOT NULL CONSTRAINT DF_calls_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_calls_kind CHECK (kind IN ('model', 'tool')),
    CONSTRAINT CK_calls_role CHECK (call_role IN ('worker', 'checker', 'tool')),
    CONSTRAINT CK_calls_kind_role CHECK ((kind = 'tool' AND call_role = 'tool') OR (kind = 'model' AND call_role <> 'tool')),
    CONSTRAINT CK_calls_outcome CHECK (outcome IN ('ok', 'retry', 'invalid_json', 'throttled', 'refused', 'error'))
);
GO
CREATE INDEX IX_calls_run ON agent.agent_calls(run_id);
GO

ALTER TABLE intake.documents ADD CONSTRAINT FK_documents_run
    FOREIGN KEY (run_id) REFERENCES agent.agent_runs(run_id);
GO
