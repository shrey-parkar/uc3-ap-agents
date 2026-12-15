-- V008: human workflow. Review queue, edits, holds, payment batches, versions, approvals.

CREATE TABLE workflow.review_items (
    review_id          BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_review_items PRIMARY KEY,
    segment_id         BIGINT        NULL CONSTRAINT FK_review_segment REFERENCES intake.document_segments(segment_id),
    ap_doc_id          BIGINT        NULL CONSTRAINT FK_review_ap_doc REFERENCES accounting.ap_documents(ap_doc_id),
    batch_version_id   BIGINT        NULL,   -- FK added below
    flag_code          VARCHAR(40)   NOT NULL,   -- from data/master/flags.json
    severity           VARCHAR(6)    NOT NULL,
    details_json       NVARCHAR(MAX) NULL,
    reason_text        NVARCHAR(1000) NOT NULL,  -- readable explanation from the agent
    status             VARCHAR(10)   NOT NULL CONSTRAINT DF_review_status DEFAULT 'open',
    created_at         DATETIME2(3)  NOT NULL CONSTRAINT DF_review_created DEFAULT SYSUTCDATETIME(),
    resolved_by        INT           NULL CONSTRAINT FK_review_resolver REFERENCES auth.users(user_id),
    resolved_at        DATETIME2(3)  NULL,
    resolution_action  VARCHAR(30)   NULL,
    resolution_note    NVARCHAR(1000) NULL,
    CONSTRAINT CK_review_severity CHECK (severity IN ('low', 'medium', 'high')),
    CONSTRAINT CK_review_status CHECK (status IN ('open', 'resolved')),
    CONSTRAINT CK_review_target CHECK (segment_id IS NOT NULL OR ap_doc_id IS NOT NULL OR batch_version_id IS NOT NULL),
    CONSTRAINT CK_review_resolved CHECK (status = 'open' OR (resolved_by IS NOT NULL AND resolution_action IS NOT NULL))
);
GO
CREATE INDEX IX_review_open ON workflow.review_items(status, severity, created_at);
GO

CREATE TABLE workflow.review_edits (
    edit_id      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_review_edits PRIMARY KEY,
    review_id    BIGINT        NOT NULL CONSTRAINT FK_edits_review REFERENCES workflow.review_items(review_id),
    field_path   NVARCHAR(200) NOT NULL,   -- e.g. 'invoice_no' or 'lines[2].unit_price'
    old_value    NVARCHAR(MAX) NULL,
    new_value    NVARCHAR(MAX) NULL,
    reason       NVARCHAR(500) NOT NULL,
    edited_by    INT           NOT NULL CONSTRAINT FK_edits_user REFERENCES auth.users(user_id),
    edited_at    DATETIME2(3)  NOT NULL CONSTRAINT DF_edits_at DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE workflow.holds (
    hold_id      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_holds PRIMARY KEY,
    ap_doc_id    BIGINT        NOT NULL CONSTRAINT FK_holds_doc REFERENCES accounting.ap_documents(ap_doc_id),
    reason       NVARCHAR(500) NOT NULL,
    placed_by    INT           NOT NULL CONSTRAINT FK_holds_placed REFERENCES auth.users(user_id),
    placed_at    DATETIME2(3)  NOT NULL CONSTRAINT DF_holds_at DEFAULT SYSUTCDATETIME(),
    released_by  INT           NULL CONSTRAINT FK_holds_released REFERENCES auth.users(user_id),
    released_at  DATETIME2(3)  NULL
);
GO

CREATE TABLE workflow.batches (
    batch_id             BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_batches PRIMARY KEY,
    batch_code           VARCHAR(20)   NOT NULL CONSTRAINT UQ_batches_code UNIQUE,   -- e.g. B-2026-W51
    status               VARCHAR(16)   NOT NULL CONSTRAINT DF_batches_status DEFAULT 'open',
    run_date             DATE          NOT NULL,
    pay_until            DATE          NOT NULL,   -- pays what is due on or before this date
    current_version_no   INT           NOT NULL CONSTRAINT DF_batches_version DEFAULT 0,
    paid_by              INT           NULL CONSTRAINT FK_batches_paid_by REFERENCES auth.users(user_id),
    paid_at              DATETIME2(3)  NULL,
    bank_reference       NVARCHAR(60)  NULL,
    archived_at          DATETIME2(3)  NULL,
    created_at           DATETIME2(3)  NOT NULL CONSTRAINT DF_batches_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_batches_status CHECK (status IN ('open', 'paid', 'partially_paid', 'archived', 'cancelled')),
    CONSTRAINT CK_batches_paid CHECK (status NOT IN ('paid', 'partially_paid', 'archived') OR (paid_by IS NOT NULL AND paid_at IS NOT NULL))
);
GO
-- Only one open batch at a time.
CREATE UNIQUE INDEX UX_batches_one_open ON workflow.batches(status) WHERE status = 'open';
GO

CREATE TABLE workflow.batch_versions (
    batch_version_id     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_batch_versions PRIMARY KEY,
    batch_id             BIGINT        NOT NULL CONSTRAINT FK_versions_batch REFERENCES workflow.batches(batch_id),
    version_no           INT           NOT NULL,
    status               VARCHAR(20)   NOT NULL CONSTRAINT DF_versions_status DEFAULT 'preparing',
    trigger_kind         VARCHAR(25)   NOT NULL,
    triggered_by         INT           NULL CONSTRAINT FK_versions_trigger_user REFERENCES auth.users(user_id),
    prepared_by          VARCHAR(30)   NOT NULL CONSTRAINT DF_versions_prepared DEFAULT 'payment-agent',
    cash_limit           DECIMAL(18,2) NOT NULL,
    total_amount         DECIMAL(18,2) NULL,
    supplier_count       INT           NULL,
    payment_line_count   INT           NULL,
    bank_file_path       NVARCHAR(400) NULL,
    bank_file_sha256     CHAR(64)      NULL,
    approval_sheet_path  NVARCHAR(400) NULL,
    recon_report_path    NVARCHAR(400) NULL,
    soa_folder_path      NVARCHAR(400) NULL,
    created_at           DATETIME2(3)  NOT NULL CONSTRAINT DF_versions_created DEFAULT SYSUTCDATETIME(),
    submitted_at         DATETIME2(3)  NULL,
    CONSTRAINT UQ_versions UNIQUE (batch_id, version_no),
    CONSTRAINT CK_versions_status CHECK (status IN (
        'preparing', 'pending_approval', 'approved', 'rejected', 'superseded', 'needs_attention', 'paid')),
    CONSTRAINT CK_versions_trigger CHECK (trigger_kind IN ('schedule', 'run_now', 'rebuild_after_reject', 'owner_change', 'hold_after_approval')),
    CONSTRAINT CK_versions_total_limit CHECK (total_amount IS NULL OR total_amount <= cash_limit),
    CONSTRAINT CK_versions_submitted_has_file CHECK (status IN ('preparing', 'needs_attention') OR bank_file_sha256 IS NOT NULL)
);
GO

-- Anyone (person or agent) who prepared or edited a version. Used to enforce
-- "whoever prepared or edited the batch cannot approve it".
CREATE TABLE workflow.batch_version_authors (
    batch_version_id  BIGINT       NOT NULL CONSTRAINT FK_authors_version REFERENCES workflow.batch_versions(batch_version_id),
    actor             VARCHAR(30)  NOT NULL,   -- 'payment-agent' or 'user:<user_id>'
    role_in_version   VARCHAR(10)  NOT NULL,
    CONSTRAINT PK_batch_version_authors PRIMARY KEY (batch_version_id, actor),
    CONSTRAINT CK_authors_role CHECK (role_in_version IN ('prepared', 'edited'))
);
GO

CREATE TABLE workflow.batch_lines (
    batch_line_id     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_batch_lines PRIMARY KEY,
    batch_version_id  BIGINT        NOT NULL CONSTRAINT FK_lines_version REFERENCES workflow.batch_versions(batch_version_id),
    creditor_id       VARCHAR(10)   NOT NULL CONSTRAINT FK_lines_creditor REFERENCES accounting.creditors(creditor_id),
    ap_doc_id         BIGINT        NULL CONSTRAINT FK_lines_doc REFERENCES accounting.ap_documents(ap_doc_id),
    line_type         VARCHAR(12)   NOT NULL,
    amount            DECIMAL(18,2) NOT NULL,
    due_date          DATE          NULL,
    terms_reading     NVARCHAR(400) NULL,      -- how the model read the terms text, with working
    reason            NVARCHAR(1000) NOT NULL, -- why paid, deferred or excluded
    iban_snapshot     VARCHAR(34)   NULL,      -- copied from the creditor master when the version was built
    bic_snapshot      VARCHAR(11)   NULL,
    CONSTRAINT CK_lines_type CHECK (line_type IN ('pay', 'credit_applied', 'deferred', 'excluded')),
    CONSTRAINT CK_lines_pay_has_bank CHECK (line_type <> 'pay' OR (iban_snapshot IS NOT NULL AND amount > 0))
);
GO
-- An invoice can be paid at most once per version.
CREATE UNIQUE INDEX UX_lines_doc_once ON workflow.batch_lines(batch_version_id, ap_doc_id) WHERE line_type = 'pay' AND ap_doc_id IS NOT NULL;
GO

CREATE TABLE workflow.recon_differences (
    diff_id           BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_recon_diff PRIMARY KEY,
    batch_version_id  BIGINT        NOT NULL CONSTRAINT FK_diff_version REFERENCES workflow.batch_versions(batch_version_id),
    creditor_id       VARCHAR(10)   NOT NULL CONSTRAINT FK_diff_creditor REFERENCES accounting.creditors(creditor_id),
    diff_type         VARCHAR(30)   NOT NULL,
    amount_aed        DECIMAL(18,2) NULL,
    books_ref         NVARCHAR(100) NULL,
    stock_ref         NVARCHAR(100) NULL,
    statement_ref     NVARCHAR(100) NULL,
    explanation       NVARCHAR(2000) NOT NULL,
    action_taken      NVARCHAR(400) NOT NULL,
    evidence_json     NVARCHAR(MAX) NULL,
    CONSTRAINT CK_diff_type CHECK (diff_type IN (
        'MISSING_INVOICE', 'UNAPPLIED_CREDIT', 'PRICE_DIFFERENCE', 'RECEIVED_NOT_INVOICED',
        'INVOICED_NOT_RECEIVED', 'STATEMENT_UNKNOWN_PAYMENT', 'NOT_ON_STATEMENT'))
);
GO

CREATE TABLE workflow.approvals (
    approval_id             BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_approvals PRIMARY KEY,
    batch_version_id        BIGINT        NOT NULL CONSTRAINT FK_approvals_version REFERENCES workflow.batch_versions(batch_version_id),
    user_id                 INT           NOT NULL CONSTRAINT FK_approvals_user REFERENCES auth.users(user_id),
    decision                VARCHAR(8)    NOT NULL,
    reason                  NVARCHAR(1000) NULL,
    bank_file_sha256_seen   CHAR(64)      NOT NULL,   -- the file the approver actually saw
    decided_at              DATETIME2(3)  NOT NULL CONSTRAINT DF_approvals_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_approvals_one_per_user UNIQUE (batch_version_id, user_id),
    CONSTRAINT CK_approvals_decision CHECK (decision IN ('approve', 'reject')),
    CONSTRAINT CK_approvals_reject_reason CHECK (decision = 'approve' OR reason IS NOT NULL)
);
GO

-- Per-line outcome reported by the owner when marking the batch paid (some bank lines can fail).
CREATE TABLE workflow.payment_line_results (
    batch_line_id  BIGINT        NOT NULL CONSTRAINT PK_line_results PRIMARY KEY
                                 CONSTRAINT FK_results_line REFERENCES workflow.batch_lines(batch_line_id),
    result         VARCHAR(8)    NOT NULL,
    note           NVARCHAR(400) NULL,
    reported_by    INT           NOT NULL CONSTRAINT FK_line_results_user REFERENCES auth.users(user_id),
    reported_at    DATETIME2(3)  NOT NULL CONSTRAINT DF_line_results_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_line_results CHECK (result IN ('paid', 'failed'))
);
GO

CREATE TABLE workflow.notifications (
    notification_id  BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_notifications PRIMARY KEY,
    kind             VARCHAR(30)   NOT NULL,   -- batch_ready | reminder_approve | reminder_pay | escalation | security_alert
    to_address       NVARCHAR(254) NOT NULL,
    batch_id         BIGINT        NULL CONSTRAINT FK_notif_batch REFERENCES workflow.batches(batch_id),
    status           VARCHAR(8)    NOT NULL,
    attempts         INT           NOT NULL CONSTRAINT DF_notif_attempts DEFAULT 1,
    error_text       NVARCHAR(400) NULL,
    provider         VARCHAR(10)   NOT NULL CONSTRAINT DF_notif_provider DEFAULT 'acs',   -- acs | smtp (fallback)
    provider_message_id NVARCHAR(100) NULL,   -- ACS send operation id, used to look up delivery status
    created_at       DATETIME2(3)  NOT NULL CONSTRAINT DF_notif_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_notif_status CHECK (status IN ('sent', 'failed')),
    CONSTRAINT CK_notif_provider CHECK (provider IN ('acs', 'smtp'))
);
GO

-- Foreign keys that point forward to tables created in this migration.
ALTER TABLE workflow.review_items ADD CONSTRAINT FK_review_version
    FOREIGN KEY (batch_version_id) REFERENCES workflow.batch_versions(batch_version_id);
GO
ALTER TABLE accounting.credit_allocations ADD CONSTRAINT FK_alloc_version
    FOREIGN KEY (batch_version_id) REFERENCES workflow.batch_versions(batch_version_id);
GO
ALTER TABLE accounting.payments ADD CONSTRAINT FK_payments_version
    FOREIGN KEY (batch_version_id) REFERENCES workflow.batch_versions(batch_version_id);
GO
ALTER TABLE agent.runs ADD CONSTRAINT FK_runs_batch
    FOREIGN KEY (batch_id) REFERENCES workflow.batches(batch_id);
GO
