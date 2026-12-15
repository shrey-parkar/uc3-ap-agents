-- V005: booked documents of the mock accounting system: invoices, credit notes, petty cash,
--       supplier statements, payments.

-- Invoices and credit notes share one table. Credit notes are stored with NEGATIVE amounts.
CREATE TABLE accounting.ap_documents (
    ap_doc_id               BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_ap_documents PRIMARY KEY,
    kind                    VARCHAR(12)   NOT NULL,
    segment_id              BIGINT        NULL CONSTRAINT FK_ap_segment REFERENCES intake.document_segments(segment_id),
    outlet_id               VARCHAR(20)   NOT NULL CONSTRAINT FK_ap_outlet REFERENCES accounting.outlets(outlet_id),
    creditor_id             VARCHAR(10)   NULL CONSTRAINT FK_ap_creditor REFERENCES accounting.creditors(creditor_id),
    supplier_name_raw       NVARCHAR(200) NOT NULL,   -- as printed
    trn_raw                 VARCHAR(20)   NULL,
    invoice_no              NVARCHAR(60)  NOT NULL,   -- as printed
    invoice_no_norm         NVARCHAR(60)  NOT NULL,   -- normalised by the agent (e.g. 'FF-2026-0457' -> 'FF20260457')
    invoice_date            DATE          NOT NULL,
    references_invoice_no   NVARCHAR(60)  NULL,       -- credit notes: invoice they relate to
    currency                CHAR(3)       NOT NULL,
    subtotal                DECIMAL(18,2) NOT NULL,
    vat_amount              DECIMAL(18,2) NOT NULL,
    total                   DECIMAL(18,2) NOT NULL,
    amount_paid             DECIMAL(18,2) NOT NULL CONSTRAINT DF_ap_paid DEFAULT 0,
    status                  VARCHAR(20)   NOT NULL,
    duplicate_of_ap_doc_id  BIGINT        NULL CONSTRAINT FK_ap_duplicate_of REFERENCES accounting.ap_documents(ap_doc_id),
    hold_reason             NVARCHAR(400) NULL,
    source                  VARCHAR(20)   NOT NULL,   -- invoice_agent | seed_history
    booked_at               DATETIME2(3)  NOT NULL CONSTRAINT DF_ap_booked DEFAULT SYSUTCDATETIME(),
    updated_at              DATETIME2(3)  NOT NULL CONSTRAINT DF_ap_updated DEFAULT SYSUTCDATETIME(),
    row_version             ROWVERSION,
    CONSTRAINT CK_ap_kind CHECK (kind IN ('invoice', 'credit_note')),
    CONSTRAINT CK_ap_sign CHECK ((kind = 'invoice' AND total >= 0) OR (kind = 'credit_note' AND total <= 0)),
    CONSTRAINT CK_ap_status CHECK (status IN (
        'draft', 'open', 'on_hold', 'in_batch', 'partially_paid', 'paid', 'blocked_duplicate', 'cancelled')),
    CONSTRAINT CK_ap_open_needs_creditor CHECK (status IN ('draft', 'blocked_duplicate', 'cancelled') OR creditor_id IS NOT NULL),
    CONSTRAINT CK_ap_hold_reason CHECK (status <> 'on_hold' OR hold_reason IS NOT NULL)
);
GO
-- Last-line safety net against double payment: one live document per supplier + number + kind.
CREATE UNIQUE INDEX UX_ap_live_number
    ON accounting.ap_documents(creditor_id, kind, invoice_no_norm)
    WHERE status IN ('open', 'on_hold', 'in_batch', 'partially_paid', 'paid');
GO
CREATE UNIQUE INDEX UX_ap_one_booking_per_segment ON accounting.ap_documents(segment_id) WHERE segment_id IS NOT NULL;
GO
CREATE INDEX IX_ap_creditor_status ON accounting.ap_documents(creditor_id, status);
GO

CREATE TABLE accounting.ap_document_lines (
    line_id      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_ap_lines PRIMARY KEY,
    ap_doc_id    BIGINT        NOT NULL CONSTRAINT FK_ap_lines_doc REFERENCES accounting.ap_documents(ap_doc_id),
    line_no      INT           NOT NULL,
    description  NVARCHAR(300) NOT NULL,
    quantity     DECIMAL(18,3) NOT NULL,
    unit         NVARCHAR(20)  NULL,
    unit_price   DECIMAL(18,4) NOT NULL,
    amount       DECIMAL(18,2) NOT NULL,
    vat_rate     DECIMAL(5,4)  NOT NULL,
    vat_amount   DECIMAL(18,2) NULL,
    CONSTRAINT UQ_ap_lines UNIQUE (ap_doc_id, line_no)
);
GO

-- How credit notes are used: against a specific invoice or against the supplier's balance.
CREATE TABLE accounting.credit_allocations (
    allocation_id       BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_credit_alloc PRIMARY KEY,
    credit_ap_doc_id    BIGINT        NOT NULL CONSTRAINT FK_alloc_credit REFERENCES accounting.ap_documents(ap_doc_id),
    invoice_ap_doc_id   BIGINT        NULL CONSTRAINT FK_alloc_invoice REFERENCES accounting.ap_documents(ap_doc_id),
    amount              DECIMAL(18,2) NOT NULL,   -- positive amount of credit used
    batch_version_id    BIGINT        NULL,       -- FK added in V008
    status              VARCHAR(10)   NOT NULL,
    created_at          DATETIME2(3)  NOT NULL CONSTRAINT DF_alloc_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_alloc_amount CHECK (amount > 0),
    CONSTRAINT CK_alloc_status CHECK (status IN ('proposed', 'applied', 'reversed'))
);
GO

CREATE TABLE accounting.petty_cash_entries (
    entry_id        BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_petty_cash PRIMARY KEY,
    segment_id      BIGINT        NULL CONSTRAINT FK_petty_segment REFERENCES intake.document_segments(segment_id),
    outlet_id       VARCHAR(20)   NOT NULL CONSTRAINT FK_petty_outlet REFERENCES accounting.outlets(outlet_id),
    kind            VARCHAR(10)   NOT NULL,       -- receipt (money out) | credit (money back in)
    merchant_name   NVARCHAR(200) NOT NULL,
    merchant_trn    VARCHAR(20)   NULL,
    receipt_no      NVARCHAR(60)  NULL,           -- often missing on small receipts
    entry_date      DATE          NOT NULL,
    description     NVARCHAR(300) NULL,
    subtotal        DECIMAL(18,2) NOT NULL,
    vat_amount      DECIMAL(18,2) NOT NULL,
    total           DECIMAL(18,2) NOT NULL,       -- positive for receipts, negative for credits
    status          VARCHAR(20)   NOT NULL,
    duplicate_of_entry_id BIGINT  NULL CONSTRAINT FK_petty_dup REFERENCES accounting.petty_cash_entries(entry_id),
    booked_at       DATETIME2(3)  NOT NULL CONSTRAINT DF_petty_booked DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_petty_kind CHECK (kind IN ('receipt', 'credit')),
    CONSTRAINT CK_petty_sign CHECK ((kind = 'receipt' AND total >= 0) OR (kind = 'credit' AND total <= 0)),
    CONSTRAINT CK_petty_status CHECK (status IN ('draft', 'recorded', 'blocked_duplicate', 'cancelled'))
);
GO
CREATE UNIQUE INDEX UX_petty_one_booking_per_segment ON accounting.petty_cash_entries(segment_id) WHERE segment_id IS NOT NULL;
GO
CREATE INDEX IX_petty_outlet_date_total ON accounting.petty_cash_entries(outlet_id, entry_date, total);
GO

CREATE TABLE accounting.supplier_statements (
    statement_id     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_statements PRIMARY KEY,
    segment_id       BIGINT        NULL CONSTRAINT FK_statement_segment REFERENCES intake.document_segments(segment_id),
    creditor_id      VARCHAR(10)   NULL CONSTRAINT FK_statement_creditor REFERENCES accounting.creditors(creditor_id),
    statement_date   DATE          NOT NULL,
    period_from      DATE          NULL,
    period_to        DATE          NULL,
    opening_balance  DECIMAL(18,2) NULL,
    closing_balance  DECIMAL(18,2) NOT NULL,
    currency         CHAR(3)       NOT NULL,
    status           VARCHAR(15)   NOT NULL,
    booked_at        DATETIME2(3)  NOT NULL CONSTRAINT DF_statement_booked DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_statement_status CHECK (status IN ('draft', 'recorded', 'superseded'))
);
GO

CREATE TABLE accounting.statement_lines (
    statement_line_id  BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_statement_lines PRIMARY KEY,
    statement_id       BIGINT        NOT NULL CONSTRAINT FK_stmt_lines_statement REFERENCES accounting.supplier_statements(statement_id),
    line_no            INT           NOT NULL,
    line_date          DATE          NOT NULL,
    line_type          VARCHAR(12)   NOT NULL,
    reference          NVARCHAR(60)  NULL,
    debit              DECIMAL(18,2) NOT NULL CONSTRAINT DF_stmt_debit DEFAULT 0,   -- what we owe more
    credit             DECIMAL(18,2) NOT NULL CONSTRAINT DF_stmt_credit DEFAULT 0,  -- payments and credit notes
    running_balance    DECIMAL(18,2) NULL,
    CONSTRAINT UQ_stmt_lines UNIQUE (statement_id, line_no),
    CONSTRAINT CK_stmt_line_type CHECK (line_type IN ('invoice', 'credit_note', 'payment', 'opening', 'other'))
);
GO

CREATE TABLE accounting.payments (
    payment_id        BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_payments PRIMARY KEY,
    creditor_id       VARCHAR(10)   NOT NULL CONSTRAINT FK_payments_creditor REFERENCES accounting.creditors(creditor_id),
    batch_version_id  BIGINT        NULL,       -- FK added in V008; NULL for seeded history
    payment_date      DATE          NOT NULL,
    amount            DECIMAL(18,2) NOT NULL,
    iban_paid_to      VARCHAR(34)   NOT NULL,
    bank_reference    NVARCHAR(60)  NULL,
    status            VARCHAR(10)   NOT NULL,
    recorded_at       DATETIME2(3)  NOT NULL CONSTRAINT DF_payments_recorded DEFAULT SYSUTCDATETIME(),
    recorded_by       NVARCHAR(50)  NOT NULL,
    CONSTRAINT CK_payments_amount CHECK (amount > 0),
    CONSTRAINT CK_payments_status CHECK (status IN ('paid', 'failed', 'reversed'))
);
GO

CREATE TABLE accounting.payment_allocations (
    payment_id  BIGINT        NOT NULL CONSTRAINT FK_pay_alloc_payment REFERENCES accounting.payments(payment_id),
    ap_doc_id   BIGINT        NOT NULL CONSTRAINT FK_pay_alloc_doc REFERENCES accounting.ap_documents(ap_doc_id),
    amount      DECIMAL(18,2) NOT NULL,
    CONSTRAINT PK_payment_allocations PRIMARY KEY (payment_id, ap_doc_id),
    CONSTRAINT CK_pay_alloc_amount CHECK (amount > 0)
);
GO
