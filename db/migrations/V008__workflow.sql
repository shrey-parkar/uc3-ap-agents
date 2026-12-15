-- V008: review and payment workflow. Tables 14-17 of 20. Plus the foreign keys that point
-- forward to batch_versions, and the two triggers that guard approvals and payment.

-- 15. Each version of a payment run. A rejection or an invalidating change never edits a version:
--     the Payment Agent builds a NEW version and the old one stays as history.
CREATE TABLE workflow.batch_versions (
    batch_version_id     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_batch_versions PRIMARY KEY,
    batch_code           VARCHAR(20)   NOT NULL,   -- e.g. 'B-2026-W51' (one weekly run)
    version_no           INT           NOT NULL,
    status               VARCHAR(20)   NOT NULL CONSTRAINT DF_versions_status DEFAULT 'preparing',
    trigger_kind         VARCHAR(12)   NOT NULL,
    requested_by         INT           NULL CONSTRAINT FK_versions_requested_by REFERENCES core.users(user_id),
    prepared_by          VARCHAR(30)   NOT NULL CONSTRAINT DF_versions_prepared DEFAULT 'payment-agent',
    run_date             DATE          NOT NULL,
    pay_until            DATE          NOT NULL,   -- pays what is due on or before this date
    cash_limit           DECIMAL(18,2) NOT NULL,   -- copied from core.settings when the version is built
    total_amount         DECIMAL(18,2) NULL,
    supplier_count       INT           NULL,
    pay_line_count       INT           NULL,
    bank_file_path       NVARCHAR(400) NULL,
    bank_file_sha256     CHAR(64)      NULL,
    approval_pack_path   NVARCHAR(400) NULL,
    recon_report_path    NVARCHAR(400) NULL,
    soa_folder_path      NVARCHAR(400) NULL,
    submitted_at         DATETIME2(3)  NULL,
    downloaded_by        INT           NULL CONSTRAINT FK_versions_downloaded_by REFERENCES core.users(user_id),
    downloaded_at        DATETIME2(3)  NULL,
    marked_paid_by       INT           NULL,
    paid_by_role         VARCHAR(20)   NULL,
    marked_paid_at       DATETIME2(3)  NULL,
    bank_reference       NVARCHAR(60)  NULL,
    value_date           DATE          NULL,
    archived_at          DATETIME2(3)  NULL,
    one_live             BIT           NOT NULL CONSTRAINT DF_versions_one_live DEFAULT 1,
    created_at           DATETIME2(3)  NOT NULL CONSTRAINT DF_versions_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_versions_code_no UNIQUE (batch_code, version_no),
    CONSTRAINT UQ_versions_id_sha UNIQUE (batch_version_id, bank_file_sha256),   -- target of approvals FK
    CONSTRAINT CK_versions_status CHECK (status IN (
        'preparing', 'needs_attention', 'pending_approval', 'rejected', 'invalidated', 'approved', 'marked_paid', 'archived')),
    CONSTRAINT CK_versions_trigger CHECK (trigger_kind IN ('schedule', 'run_now', 'rejection', 'invalidation')),
    CONSTRAINT CK_versions_pay_until CHECK (pay_until >= run_date),
    CONSTRAINT CK_versions_total_limit CHECK (total_amount IS NULL OR (total_amount >= 0 AND total_amount <= cash_limit)),
    CONSTRAINT CK_versions_submitted_has_file CHECK (
        status IN ('preparing', 'needs_attention', 'invalidated') OR (bank_file_sha256 IS NOT NULL AND total_amount IS NOT NULL)),
    CONSTRAINT CK_versions_sha256 CHECK (bank_file_sha256 IS NULL OR (bank_file_sha256 NOT LIKE '%[^0-9a-f]%' AND LEN(bank_file_sha256) = 64)),
    -- only the owner marks paid (enforced by the foreign key on (marked_paid_by, paid_by_role) below)
    CONSTRAINT CK_versions_paid_role CHECK (paid_by_role IS NULL OR paid_by_role = 'owner'),
    CONSTRAINT CK_versions_paid_pair CHECK ((marked_paid_by IS NULL AND paid_by_role IS NULL) OR (marked_paid_by IS NOT NULL AND paid_by_role IS NOT NULL)),
    CONSTRAINT CK_versions_paid CHECK (status NOT IN ('marked_paid', 'archived')
        OR (marked_paid_by IS NOT NULL AND marked_paid_at IS NOT NULL AND downloaded_at IS NOT NULL)),
    CONSTRAINT CK_versions_one_live CHECK (one_live = 1),
    CONSTRAINT FK_versions_paid_by FOREIGN KEY (marked_paid_by, paid_by_role) REFERENCES core.users(user_id, role)
);
GO
-- Only one live payment run at a time.
CREATE UNIQUE INDEX UX_versions_one_live ON workflow.batch_versions(one_live)
    WHERE status IN ('preparing', 'needs_attention', 'pending_approval', 'approved', 'marked_paid');
GO

-- 16. Lines of a version: what is paid, credit applied, deferred, excluded, and every
--     reconciliation difference found (several per supplier allowed). Each has a reason.
CREATE TABLE workflow.batch_lines (
    batch_line_id     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_batch_lines PRIMARY KEY,
    batch_version_id  BIGINT        NOT NULL CONSTRAINT FK_lines_version REFERENCES workflow.batch_versions(batch_version_id),
    line_type         VARCHAR(16)   NOT NULL,
    supplier_id       VARCHAR(10)   NOT NULL CONSTRAINT FK_lines_supplier REFERENCES accounting.suppliers(supplier_id),
    invoice_id        BIGINT        NULL CONSTRAINT FK_lines_invoice REFERENCES accounting.invoices(invoice_id),
    amount            DECIMAL(18,2) NULL,
    due_date          DATE          NULL,
    reason            NVARCHAR(1000) NOT NULL,  -- why paid, deferred, excluded, or what the difference is
    working_json      NVARCHAR(MAX) NULL,       -- due-date and amount working, second-model check result
    diff_type         VARCHAR(30)   NULL,       -- difference lines only; codes from data/master/flags.json
    refs_json         NVARCHAR(MAX) NULL,       -- books / stock / statement references for a difference
    iban              VARCHAR(34)   NULL,       -- copied from the supplier when the version was built
    bic               VARCHAR(11)   NULL,
    bank_result       VARCHAR(10)   NULL,       -- pay lines only, filled when the owner marks paid
    failure_reason    NVARCHAR(400) NULL,
    CONSTRAINT CK_lines_type CHECK (line_type IN ('pay', 'credit_applied', 'deferred', 'excluded', 'difference')),
    CONSTRAINT CK_lines_diff_type CHECK (diff_type IN (
        'MISSING_INVOICE', 'UNAPPLIED_CREDIT', 'PRICE_DIFFERENCE', 'RECEIVED_NOT_INVOICED',
        'INVOICED_NOT_RECEIVED', 'STATEMENT_UNKNOWN_PAYMENT', 'NOT_ON_STATEMENT')),
    CONSTRAINT CK_lines_bank_result CHECK (bank_result IN ('pending', 'succeeded', 'failed')),
    CONSTRAINT CK_lines_diff_only_difference CHECK ((line_type = 'difference' AND diff_type IS NOT NULL)
                                                 OR (line_type <> 'difference' AND diff_type IS NULL)),
    CONSTRAINT CK_lines_amount CHECK (line_type = 'difference' OR (amount IS NOT NULL AND amount >= 0)),
    CONSTRAINT CK_lines_pay CHECK (line_type <> 'pay'
        OR (invoice_id IS NOT NULL AND amount > 0 AND iban IS NOT NULL AND bic IS NOT NULL AND bank_result IS NOT NULL)),
    CONSTRAINT CK_lines_bank_result_only_pay CHECK (line_type = 'pay' OR bank_result IS NULL),
    CONSTRAINT CK_lines_failure_reason CHECK (bank_result IS NULL OR bank_result <> 'failed' OR failure_reason IS NOT NULL),
    CONSTRAINT CK_lines_needs_invoice CHECK (line_type IN ('difference') OR invoice_id IS NOT NULL)
);
GO
-- An invoice can be paid at most once per version.
CREATE UNIQUE INDEX UX_lines_pay_once ON workflow.batch_lines(batch_version_id, invoice_id) WHERE line_type = 'pay';
GO
CREATE INDEX IX_lines_version ON workflow.batch_lines(batch_version_id, line_type);
GO

-- 17. Approve / reject decisions. Accountants only (foreign key on (user_id, user_role)),
--     tied to the exact bank file they saw (foreign key on (batch_version_id, bank_file_sha256)).
--     Append-only: the app identities are denied UPDATE and DELETE (scripts/migrate.sh).
CREATE TABLE workflow.approvals (
    approval_id       BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_approvals PRIMARY KEY,
    batch_version_id  BIGINT        NOT NULL,
    bank_file_sha256  CHAR(64)      NOT NULL,
    user_id           INT           NOT NULL,
    user_role         VARCHAR(20)   NOT NULL,
    decision          VARCHAR(8)    NOT NULL,
    approval_slot     TINYINT       NULL,
    reason            NVARCHAR(1000) NULL,
    decided_at        DATETIME2(3)  NOT NULL CONSTRAINT DF_approvals_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT FK_approvals_version_file FOREIGN KEY (batch_version_id, bank_file_sha256)
        REFERENCES workflow.batch_versions(batch_version_id, bank_file_sha256),
    CONSTRAINT FK_approvals_user_role FOREIGN KEY (user_id, user_role) REFERENCES core.users(user_id, role),
    CONSTRAINT CK_approvals_role CHECK (user_role = 'accountant'),
    CONSTRAINT CK_approvals_decision CHECK (decision IN ('approve', 'reject')),
    CONSTRAINT CK_approvals_slot CHECK (approval_slot IN (1, 2)),
    CONSTRAINT CK_approvals_approve_has_slot CHECK (
        (decision = 'approve' AND approval_slot IS NOT NULL)
        OR (decision = 'reject' AND approval_slot IS NULL AND reason IS NOT NULL AND LEN(LTRIM(RTRIM(reason))) >= 15)),
    CONSTRAINT UQ_approvals_one_per_user UNIQUE (batch_version_id, user_id)
);
GO
-- Slot 1 and slot 2 can each be filled once per version, so exactly two different accountants approve.
CREATE UNIQUE INDEX UX_approvals_slot ON workflow.approvals(batch_version_id, approval_slot) WHERE decision = 'approve';
GO

-- 14. Everything that needs a person: review flags on documents and invoices, terms decisions,
--     holds (blocks_payment = 1), failed bank lines.
CREATE TABLE workflow.review_items (
    review_id          BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_review_items PRIMARY KEY,
    flag_code          VARCHAR(40)   NOT NULL,   -- from data/master/flags.json, or 'HOLD' / 'PAYMENT_FAILED'
    severity           VARCHAR(6)    NOT NULL,
    blocks_payment     BIT           NOT NULL CONSTRAINT DF_review_blocks DEFAULT 0,
    document_id        BIGINT        NULL CONSTRAINT FK_review_document REFERENCES intake.documents(document_id),
    invoice_id         BIGINT        NULL CONSTRAINT FK_review_invoice REFERENCES accounting.invoices(invoice_id),
    supplier_id        VARCHAR(10)   NULL CONSTRAINT FK_review_supplier REFERENCES accounting.suppliers(supplier_id),
    batch_version_id   BIGINT        NULL CONSTRAINT FK_review_version REFERENCES workflow.batch_versions(batch_version_id),
    reason_text        NVARCHAR(1000) NOT NULL,  -- readable explanation from the agent
    details_json       NVARCHAR(MAX) NULL,
    status             VARCHAR(10)   NOT NULL CONSTRAINT DF_review_status DEFAULT 'open',
    created_by         VARCHAR(30)   NOT NULL,   -- 'invoice-agent', 'payment-agent', 'followup' or 'user:<id>'
    created_at         DATETIME2(3)  NOT NULL CONSTRAINT DF_review_created DEFAULT SYSUTCDATETIME(),
    resolved_by        INT           NULL CONSTRAINT FK_review_resolver REFERENCES core.users(user_id),
    resolved_at        DATETIME2(3)  NULL,
    resolution_action  VARCHAR(30)   NULL,       -- from flags.json resolution_actions
    resolution_note    NVARCHAR(1000) NULL,
    CONSTRAINT CK_review_severity CHECK (severity IN ('low', 'medium', 'high')),
    CONSTRAINT CK_review_status CHECK (status IN ('open', 'resolved', 'dismissed')),
    CONSTRAINT CK_review_target CHECK (document_id IS NOT NULL OR invoice_id IS NOT NULL
                                       OR supplier_id IS NOT NULL OR batch_version_id IS NOT NULL),
    CONSTRAINT CK_review_resolved CHECK (status = 'open'
        OR (resolved_by IS NOT NULL AND resolved_at IS NOT NULL AND resolution_action IS NOT NULL))
);
GO
CREATE INDEX IX_review_open ON workflow.review_items(status, severity, created_at);
GO
CREATE INDEX IX_review_invoice ON workflow.review_items(invoice_id, status) WHERE invoice_id IS NOT NULL;
GO

-- Foreign keys that point forward to batch_versions.
ALTER TABLE accounting.invoices ADD CONSTRAINT FK_invoices_batch_version
    FOREIGN KEY (in_batch_version_id) REFERENCES workflow.batch_versions(batch_version_id);
GO
ALTER TABLE accounting.payments ADD CONSTRAINT FK_payments_batch_version
    FOREIGN KEY (batch_version_id) REFERENCES workflow.batch_versions(batch_version_id);
GO
ALTER TABLE accounting.allocations ADD CONSTRAINT FK_alloc_batch_version
    FOREIGN KEY (batch_version_id) REFERENCES workflow.batch_versions(batch_version_id);
GO
ALTER TABLE agent.agent_runs ADD CONSTRAINT FK_runs_batch_version
    FOREIGN KEY (batch_version_id) REFERENCES workflow.batch_versions(batch_version_id);
GO

-- Approvals can only be recorded while the version is waiting for approval.
CREATE TRIGGER workflow.TR_approvals_only_pending ON workflow.approvals
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    IF EXISTS (SELECT 1 FROM inserted i
               JOIN workflow.batch_versions v ON v.batch_version_id = i.batch_version_id
               WHERE v.status <> 'pending_approval')
        THROW 51001, 'Approvals can only be recorded for a version in pending_approval.', 1;
END;
GO

-- Status rules on a version that a CHECK cannot express (they need other rows):
--   approved / marked_paid / archived  -> two approve rows from two accountants on THIS bank file, no reject
--   rejected                           -> at least one reject row
--   the bank file cannot change once the version left 'preparing'
CREATE TRIGGER workflow.TR_batch_versions_rules ON workflow.batch_versions
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    IF EXISTS (
        SELECT 1 FROM inserted i
        WHERE i.status IN ('approved', 'marked_paid', 'archived')
          AND ((SELECT COUNT(DISTINCT a.user_id) FROM workflow.approvals a
                WHERE a.batch_version_id = i.batch_version_id AND a.decision = 'approve'
                  AND a.bank_file_sha256 = i.bank_file_sha256) < 2
               OR EXISTS (SELECT 1 FROM workflow.approvals a
                          WHERE a.batch_version_id = i.batch_version_id AND a.decision = 'reject')))
        THROW 51002, 'A version needs two approvals from two different accountants, and no rejection.', 1;
    IF EXISTS (
        SELECT 1 FROM inserted i
        WHERE i.status = 'rejected'
          AND NOT EXISTS (SELECT 1 FROM workflow.approvals a
                          WHERE a.batch_version_id = i.batch_version_id AND a.decision = 'reject'))
        THROW 51003, 'A version can only be rejected through a reject decision with a reason.', 1;
    IF EXISTS (
        SELECT 1 FROM inserted i JOIN deleted d ON d.batch_version_id = i.batch_version_id
        WHERE d.status NOT IN ('preparing', 'needs_attention')
          AND ISNULL(d.bank_file_sha256, '') <> ISNULL(i.bank_file_sha256, ''))
        THROW 51004, 'The bank file of a submitted version cannot change; build a new version instead.', 1;
END;
GO
