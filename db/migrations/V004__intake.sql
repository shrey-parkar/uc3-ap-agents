-- V004: uploads, every file's intake result, stored documents and their logical segments.

CREATE TABLE intake.uploads (
    upload_id     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_uploads PRIMARY KEY,
    upload_code   AS ('UPL-' + RIGHT('000000' + CAST(upload_id AS VARCHAR(12)), 6)) PERSISTED,
    outlet_id     VARCHAR(20)  NOT NULL CONSTRAINT FK_uploads_outlet REFERENCES accounting.outlets(outlet_id),
    uploaded_by   INT          NOT NULL CONSTRAINT FK_uploads_user REFERENCES auth.users(user_id),
    folder_name   NVARCHAR(260) NULL,
    file_count    INT          NOT NULL,
    status        VARCHAR(20)  NOT NULL CONSTRAINT DF_uploads_status DEFAULT 'in_progress',
    started_at    DATETIME2(3) NOT NULL CONSTRAINT DF_uploads_started DEFAULT SYSUTCDATETIME(),
    finished_at   DATETIME2(3) NULL,
    CONSTRAINT CK_uploads_status CHECK (status IN ('in_progress', 'completed', 'abandoned'))
);
GO

CREATE TABLE intake.documents (
    doc_id          BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_documents PRIMARY KEY,
    doc_code        AS ('D-' + RIGHT('000000' + CAST(doc_id AS VARCHAR(12)), 6)) PERSISTED,
    outlet_id       VARCHAR(20)   NOT NULL CONSTRAINT FK_documents_outlet REFERENCES accounting.outlets(outlet_id),
    upload_id       BIGINT        NOT NULL CONSTRAINT FK_documents_upload REFERENCES intake.uploads(upload_id),
    sha256          CHAR(64)      NOT NULL,
    copy_of_doc_id  BIGINT        NULL CONSTRAINT FK_documents_copy_of REFERENCES intake.documents(doc_id),
    blob_path       NVARCHAR(400) NULL,      -- NULL for cross-outlet copies (they point to the original's file)
    original_name   NVARCHAR(260) NOT NULL,  -- cleaned; metadata only, never used as a path
    mime_type       VARCHAR(50)   NOT NULL,
    size_bytes      BIGINT        NOT NULL,
    page_count      INT           NULL,
    converted_from  VARCHAR(10)   NULL,      -- e.g. 'heic'
    status          VARCHAR(20)   NOT NULL CONSTRAINT DF_documents_status DEFAULT 'receiving',
    status_reason   NVARCHAR(400) NULL,
    attempts        INT           NOT NULL CONSTRAINT DF_documents_attempts DEFAULT 0,
    created_at      DATETIME2(3)  NOT NULL CONSTRAINT DF_documents_created DEFAULT SYSUTCDATETIME(),
    received_at     DATETIME2(3)  NULL,
    processed_at    DATETIME2(3)  NULL,
    updated_at      DATETIME2(3)  NOT NULL CONSTRAINT DF_documents_updated DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_documents_sha256 CHECK (sha256 NOT LIKE '%[^0-9a-f]%' AND LEN(sha256) = 64),
    CONSTRAINT CK_documents_status CHECK (status IN (
        'receiving', 'received', 'processing', 'done', 'error', 'upload_failed')),
    CONSTRAINT CK_documents_copy_has_no_blob CHECK (copy_of_doc_id IS NULL OR blob_path IS NULL)
);
GO
-- Claim-first duplicate control (see docs/phase1/03_database.md):
-- one ORIGINAL per file hash across the whole group ...
CREATE UNIQUE INDEX UX_documents_one_original_per_hash
    ON intake.documents(sha256) WHERE copy_of_doc_id IS NULL AND status <> 'upload_failed';
GO
-- ... and the same outlet can never hold the same file twice.
CREATE UNIQUE INDEX UX_documents_outlet_hash
    ON intake.documents(outlet_id, sha256) WHERE status <> 'upload_failed';
GO
CREATE INDEX IX_documents_status ON intake.documents(status, updated_at);
GO

-- One row per file in an upload, whatever happened to it (accepted, duplicate, rejected, ignored).
CREATE TABLE intake.upload_items (
    item_id        BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_upload_items PRIMARY KEY,
    upload_id      BIGINT        NOT NULL CONSTRAINT FK_items_upload REFERENCES intake.uploads(upload_id),
    original_name  NVARCHAR(260) NOT NULL,
    size_bytes     BIGINT        NULL,
    sha256         CHAR(64)      NULL,
    result         VARCHAR(12)   NOT NULL,
    reason_code    VARCHAR(40)   NULL,
    reason_text    NVARCHAR(400) NULL,
    doc_id         BIGINT        NULL CONSTRAINT FK_items_document REFERENCES intake.documents(doc_id),
    created_at     DATETIME2(3)  NOT NULL CONSTRAINT DF_items_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_items_result CHECK (result IN ('pending', 'accepted', 'duplicate', 'rejected', 'ignored', 'failed')),
    CONSTRAINT CK_items_reason CHECK (result IN ('pending', 'accepted') OR reason_code IS NOT NULL)
);
GO
CREATE INDEX IX_items_upload ON intake.upload_items(upload_id);
GO

-- A file can hold several logical documents (e.g. two invoices in one PDF). Each is a segment.
-- Everything downstream (booking, review, duplicates) works on segments.
CREATE TABLE intake.document_segments (
    segment_id     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_segments PRIMARY KEY,
    segment_code   AS ('S-' + RIGHT('000000' + CAST(segment_id AS VARCHAR(12)), 6)) PERSISTED,
    doc_id         BIGINT        NOT NULL CONSTRAINT FK_segments_document REFERENCES intake.documents(doc_id),
    segment_no     INT           NOT NULL,
    page_from      INT           NOT NULL,
    page_to        INT           NOT NULL,
    category       VARCHAR(25)   NULL,
    status         VARCHAR(20)   NOT NULL CONSTRAINT DF_segments_status DEFAULT 'processing',
    status_reason  NVARCHAR(1000) NULL,      -- one readable line written by the agent
    created_at     DATETIME2(3)  NOT NULL CONSTRAINT DF_segments_created DEFAULT SYSUTCDATETIME(),
    updated_at     DATETIME2(3)  NOT NULL CONSTRAINT DF_segments_updated DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_segments_doc_no UNIQUE (doc_id, segment_no),
    CONSTRAINT CK_segments_pages CHECK (page_from >= 1 AND page_to >= page_from),
    CONSTRAINT CK_segments_category CHECK (category IS NULL OR category IN (
        'supplier_invoice', 'credit_note', 'petty_cash_receipt', 'petty_cash_credit',
        'supplier_statement', 'sales_document', 'other')),
    CONSTRAINT CK_segments_status CHECK (status IN (
        'processing', 'extracted', 'needs_review', 'reviewer_fixed', 'duplicate_blocked',
        'not_payable', 'rejected', 'error'))
);
GO
CREATE INDEX IX_segments_status ON intake.document_segments(status, updated_at);
GO
