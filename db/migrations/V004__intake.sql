-- V004: intake. Tables 6-7 of 20: intake.files (every file submitted) and intake.documents
-- (each logical document found inside a file; a PDF can hold several).

-- 6. One row per file in an upload, whatever happened to it at the gate.
CREATE TABLE intake.files (
    file_id            BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_files PRIMARY KEY,
    file_code          AS ('F-' + RIGHT('000000' + CAST(file_id AS VARCHAR(12)), 6)) PERSISTED,
    upload_code        VARCHAR(20)   NOT NULL,   -- groups the files of one upload, e.g. 'UPL-20261216-0001'
    outlet_id          VARCHAR(20)   NOT NULL CONSTRAINT FK_files_outlet REFERENCES core.outlets(outlet_id),
    uploaded_by        INT           NOT NULL CONSTRAINT FK_files_user REFERENCES core.users(user_id),
    original_name      NVARCHAR(260) NOT NULL,   -- cleaned; metadata only, never used as a path
    mime_type          VARCHAR(50)   NULL,
    size_bytes         BIGINT        NULL,
    sha256             CHAR(64)      NULL,       -- NULL only when the file was rejected before hashing
    gate_status        VARCHAR(20)   NOT NULL,
    reject_reason      VARCHAR(40)   NULL,       -- e.g. bad_type, too_big, password_protected, too_small
    copy_of_file_id    BIGINT        NULL CONSTRAINT FK_files_copy_of REFERENCES intake.files(file_id),
    blob_path          NVARCHAR(400) NULL,       -- NULL for rejected files and cross-outlet copies
    page_count         INT           NULL,
    converted_from     VARCHAR(10)   NULL,       -- e.g. 'heic'
    processing_status  VARCHAR(20)   NOT NULL,
    status_reason      NVARCHAR(400) NULL,
    attempts           INT           NOT NULL CONSTRAINT DF_files_attempts DEFAULT 0,
    created_at         DATETIME2(3)  NOT NULL CONSTRAINT DF_files_created DEFAULT SYSUTCDATETIME(),
    received_at        DATETIME2(3)  NULL,
    processed_at       DATETIME2(3)  NULL,
    updated_at         DATETIME2(3)  NOT NULL CONSTRAINT DF_files_updated DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_files_sha256 CHECK (sha256 IS NULL OR (sha256 NOT LIKE '%[^0-9a-f]%' AND LEN(sha256) = 64)),
    CONSTRAINT CK_files_gate_status CHECK (gate_status IN ('accepted', 'rejected', 'already_uploaded', 'cross_outlet_copy')),
    CONSTRAINT CK_files_processing_status CHECK (processing_status IN (
        'receiving', 'queued', 'processing', 'done', 'error', 'upload_failed', 'not_applicable')),
    CONSTRAINT CK_files_reject_reason CHECK (gate_status <> 'rejected' OR reject_reason IS NOT NULL),
    CONSTRAINT CK_files_hash_needed CHECK (gate_status = 'rejected' OR sha256 IS NOT NULL),
    CONSTRAINT CK_files_copy_link CHECK ((gate_status IN ('cross_outlet_copy', 'already_uploaded')) OR copy_of_file_id IS NULL),
    CONSTRAINT CK_files_copy_needs_link CHECK (gate_status <> 'cross_outlet_copy' OR copy_of_file_id IS NOT NULL),
    CONSTRAINT CK_files_blob_only_accepted CHECK (gate_status = 'accepted' OR blob_path IS NULL),
    CONSTRAINT CK_files_not_processed CHECK (gate_status = 'accepted' OR processing_status = 'not_applicable'),
    CONSTRAINT CK_files_attempts CHECK (attempts >= 0)
);
GO
-- Claim-first duplicate control: one ORIGINAL per file hash across the whole group ...
CREATE UNIQUE INDEX UX_files_one_original_per_hash
    ON intake.files(sha256) WHERE gate_status = 'accepted' AND processing_status <> 'upload_failed';
GO
-- ... and the same outlet can never hold the same file twice (an exact re-upload is 'already_uploaded').
CREATE UNIQUE INDEX UX_files_outlet_hash
    ON intake.files(outlet_id, sha256) WHERE gate_status IN ('accepted', 'cross_outlet_copy') AND processing_status <> 'upload_failed';
GO
CREATE INDEX IX_files_upload ON intake.files(upload_code);
GO
CREATE INDEX IX_files_processing ON intake.files(processing_status, updated_at);
GO

-- 7. Each logical document inside a file (segment). Everything downstream works on documents.
CREATE TABLE intake.documents (
    document_id               BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_documents PRIMARY KEY,
    document_code             AS ('D-' + RIGHT('000000' + CAST(document_id AS VARCHAR(12)), 6)) PERSISTED,
    file_id                   BIGINT        NOT NULL CONSTRAINT FK_documents_file REFERENCES intake.files(file_id),
    segment_no                INT           NOT NULL,
    page_from                 INT           NOT NULL,
    page_to                   INT           NOT NULL,
    category                  VARCHAR(25)   NULL,
    status                    VARCHAR(20)   NOT NULL CONSTRAINT DF_documents_status DEFAULT 'processing',
    status_reason             NVARCHAR(1000) NULL,     -- one readable line written by the agent
    extraction_json           NVARCHAR(MAX) NULL,      -- schemas/extraction.schema.json
    confidences_json          NVARCHAR(MAX) NULL,      -- per-field confidence
    min_confidence            DECIMAL(5,4)  NULL,
    checks_json               NVARCHAR(MAX) NULL,      -- VAT and total working, second-model check, validator result
    duplicate_of_document_id  BIGINT        NULL CONSTRAINT FK_documents_duplicate_of REFERENCES intake.documents(document_id),
    run_id                    BIGINT        NULL,      -- FK to agent.agent_runs added in V007
    created_at                DATETIME2(3)  NOT NULL CONSTRAINT DF_documents_created DEFAULT SYSUTCDATETIME(),
    updated_at                DATETIME2(3)  NOT NULL CONSTRAINT DF_documents_updated DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_documents_file_segment UNIQUE (file_id, segment_no),
    CONSTRAINT CK_documents_pages CHECK (page_from >= 1 AND page_to >= page_from),
    CONSTRAINT CK_documents_category CHECK (category IN (
        'supplier_invoice', 'credit_note', 'petty_cash_receipt', 'petty_cash_credit',
        'supplier_statement', 'sales_document', 'other')),
    CONSTRAINT CK_documents_status CHECK (status IN (
        'processing', 'extracted', 'needs_review', 'reviewer_fixed', 'duplicate_blocked',
        'not_payable', 'rejected', 'error')),
    CONSTRAINT CK_documents_confidence CHECK (min_confidence IS NULL OR (min_confidence >= 0 AND min_confidence <= 1)),
    CONSTRAINT CK_documents_duplicate_link CHECK (status <> 'duplicate_blocked' OR duplicate_of_document_id IS NOT NULL),
    CONSTRAINT CK_documents_not_self_duplicate CHECK (duplicate_of_document_id IS NULL OR duplicate_of_document_id <> document_id)
);
GO
CREATE INDEX IX_documents_status ON intake.documents(status, updated_at);
GO
