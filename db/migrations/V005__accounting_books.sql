-- V005: booked documents and money of the mock accounting system. Tables 8-12 of 20.
-- All amounts are POSITIVE; doc_type / line_type / source_type says which way they count.

-- 8. Supplier invoices, credit notes and petty-cash receipts/refunds, one row per booked document.
CREATE TABLE accounting.invoices (
    invoice_id             BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_invoices PRIMARY KEY,
    document_id            BIGINT        NULL CONSTRAINT FK_invoices_document REFERENCES intake.documents(document_id),
    outlet_id              VARCHAR(20)   NOT NULL CONSTRAINT FK_invoices_outlet REFERENCES core.outlets(outlet_id),
    supplier_id            VARCHAR(10)   NULL CONSTRAINT FK_invoices_supplier REFERENCES accounting.suppliers(supplier_id),
    supplier_name_raw      NVARCHAR(200) NOT NULL,   -- as printed (merchant name for petty cash)
    trn_raw                VARCHAR(20)   NULL,
    doc_type               VARCHAR(12)   NOT NULL,
    invoice_number         NVARCHAR(60)  NOT NULL,   -- as printed
    invoice_number_norm    NVARCHAR(60)  NOT NULL,   -- normalised, e.g. 'FF-2026-0457' -> 'FF20260457'
    invoice_date           DATE          NOT NULL,
    credit_for_invoice_id  BIGINT        NULL CONSTRAINT FK_invoices_credit_for REFERENCES accounting.invoices(invoice_id),
    currency               CHAR(3)       NOT NULL CONSTRAINT DF_invoices_currency DEFAULT 'AED',
    subtotal               DECIMAL(18,2) NOT NULL,
    vat_amount             DECIMAL(18,2) NOT NULL,
    total                  DECIMAL(18,2) NOT NULL,
    amount_settled         DECIMAL(18,2) NOT NULL CONSTRAINT DF_invoices_settled DEFAULT 0,  -- paid, or credit used
    due_date               DATE          NULL,
    due_working            NVARCHAR(1000) NULL,      -- how the due date was worked out from the terms
    status                 VARCHAR(16)   NOT NULL,
    hold_reason            NVARCHAR(400) NULL,
    in_batch_version_id    BIGINT        NULL,       -- FK added in V008; one live batch per invoice
    source                 VARCHAR(16)   NOT NULL,
    booked_at              DATETIME2(3)  NOT NULL CONSTRAINT DF_invoices_booked DEFAULT SYSUTCDATETIME(),
    updated_at             DATETIME2(3)  NOT NULL CONSTRAINT DF_invoices_updated DEFAULT SYSUTCDATETIME(),
    row_version            ROWVERSION,
    CONSTRAINT CK_invoices_doc_type CHECK (doc_type IN ('invoice', 'credit_note', 'petty_cash', 'petty_refund')),
    CONSTRAINT CK_invoices_status CHECK (status IN (
        'draft', 'open', 'on_hold', 'in_batch', 'partially_paid', 'paid', 'duplicate', 'void')),
    CONSTRAINT CK_invoices_source CHECK (source IN ('invoice_agent', 'reviewer', 'seed_history')),
    CONSTRAINT CK_invoices_amounts CHECK (subtotal >= 0 AND vat_amount >= 0 AND total >= 0),
    CONSTRAINT CK_invoices_settled CHECK (amount_settled >= 0 AND amount_settled <= total),
    CONSTRAINT CK_invoices_paid_means_settled CHECK (status <> 'paid' OR amount_settled = total),
    CONSTRAINT CK_invoices_needs_supplier CHECK (
        status IN ('draft', 'duplicate', 'void') OR doc_type IN ('petty_cash', 'petty_refund') OR supplier_id IS NOT NULL),
    CONSTRAINT CK_invoices_hold_reason CHECK (status <> 'on_hold' OR hold_reason IS NOT NULL),
    CONSTRAINT CK_invoices_batch_link CHECK ((status = 'in_batch' AND in_batch_version_id IS NOT NULL)
                                          OR (status <> 'in_batch' AND in_batch_version_id IS NULL)),
    CONSTRAINT CK_invoices_credit_for CHECK (credit_for_invoice_id IS NULL OR doc_type = 'credit_note')
);
GO
-- One booking per document (a queue message delivered twice cannot book twice).
CREATE UNIQUE INDEX UX_invoices_one_per_document ON accounting.invoices(document_id) WHERE document_id IS NOT NULL;
GO
-- Last-line safety net against double payment: one live document per supplier + number + type.
CREATE UNIQUE INDEX UX_invoices_live_number
    ON accounting.invoices(supplier_id, doc_type, invoice_number_norm)
    WHERE supplier_id IS NOT NULL AND status IN ('open', 'on_hold', 'in_batch', 'partially_paid', 'paid');
GO
CREATE INDEX IX_invoices_supplier_status ON accounting.invoices(supplier_id, status);
GO

-- 9. Line items of an invoice.
CREATE TABLE accounting.invoice_lines (
    line_id      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_invoice_lines PRIMARY KEY,
    invoice_id   BIGINT        NOT NULL CONSTRAINT FK_invoice_lines_invoice REFERENCES accounting.invoices(invoice_id),
    line_no      INT           NOT NULL,
    description  NVARCHAR(300) NOT NULL,
    quantity     DECIMAL(18,3) NOT NULL,
    unit         NVARCHAR(20)  NULL,
    unit_price   DECIMAL(18,4) NOT NULL,
    net_amount   DECIMAL(18,2) NOT NULL,
    vat_rate     DECIMAL(5,4)  NOT NULL,
    vat_amount   DECIMAL(18,2) NOT NULL,
    line_total   DECIMAL(18,2) NOT NULL,
    CONSTRAINT UQ_invoice_lines UNIQUE (invoice_id, line_no),
    CONSTRAINT CK_invoice_lines_vat_rate CHECK (vat_rate >= 0 AND vat_rate <= 1)
);
GO

-- 10. Lines of supplier statements (statement of account), incl. opening and closing balance lines.
--     amount is positive; line_type says whether it adds to (invoice) or reduces (credit_note, payment)
--     what we owe. For opening/closing lines it is the balance itself.
CREATE TABLE accounting.statement_lines (
    stmt_line_id    BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_statement_lines PRIMARY KEY,
    supplier_id     VARCHAR(10)   NOT NULL CONSTRAINT FK_stmt_supplier REFERENCES accounting.suppliers(supplier_id),
    statement_ref   NVARCHAR(60)  NOT NULL,
    statement_date  DATE          NOT NULL,
    document_id     BIGINT        NULL CONSTRAINT FK_stmt_document REFERENCES intake.documents(document_id),
    line_no         INT           NOT NULL,
    line_type       VARCHAR(16)   NOT NULL,
    ref_number      NVARCHAR(60)  NULL,
    doc_date        DATE          NULL,
    outlet_id       VARCHAR(20)   NULL CONSTRAINT FK_stmt_outlet REFERENCES core.outlets(outlet_id),
    amount          DECIMAL(18,2) NOT NULL,
    CONSTRAINT UQ_statement_lines UNIQUE (supplier_id, statement_ref, line_no),
    CONSTRAINT CK_stmt_line_type CHECK (line_type IN ('opening_balance', 'invoice', 'credit_note', 'payment', 'closing_balance')),
    CONSTRAINT CK_stmt_amount CHECK (amount >= 0 OR line_type IN ('opening_balance', 'closing_balance'))
);
GO
CREATE UNIQUE INDEX UX_stmt_one_closing ON accounting.statement_lines(supplier_id, statement_ref) WHERE line_type = 'closing_balance';
GO
CREATE UNIQUE INDEX UX_stmt_one_opening ON accounting.statement_lines(supplier_id, statement_ref) WHERE line_type = 'opening_balance';
GO

-- 11. Money actually paid: one row per supplier per batch version (history rows have no batch).
CREATE TABLE accounting.payments (
    payment_id        BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_payments PRIMARY KEY,
    supplier_id       VARCHAR(10)   NOT NULL CONSTRAINT FK_payments_supplier REFERENCES accounting.suppliers(supplier_id),
    batch_version_id  BIGINT        NULL,       -- FK added in V008
    payment_date      DATE          NOT NULL,
    amount            DECIMAL(18,2) NOT NULL,
    iban_used         VARCHAR(34)   NOT NULL,
    bank_reference    NVARCHAR(60)  NULL,
    status            VARCHAR(10)   NOT NULL CONSTRAINT DF_payments_status DEFAULT 'posted',
    recorded_by       NVARCHAR(50)  NOT NULL,   -- 'followup' or 'seed_history'
    created_at        DATETIME2(3)  NOT NULL CONSTRAINT DF_payments_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_payments_amount CHECK (amount > 0),
    CONSTRAINT CK_payments_status CHECK (status IN ('posted', 'reversed'))
);
GO
CREATE UNIQUE INDEX UX_payments_one_per_supplier_version
    ON accounting.payments(batch_version_id, supplier_id) WHERE batch_version_id IS NOT NULL;
GO

-- 12. What settled what: a payment or a credit note against an invoice, and how much.
CREATE TABLE accounting.allocations (
    allocation_id      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_allocations PRIMARY KEY,
    source_type        VARCHAR(12)   NOT NULL,
    payment_id         BIGINT        NULL CONSTRAINT FK_alloc_payment REFERENCES accounting.payments(payment_id),
    credit_invoice_id  BIGINT        NULL CONSTRAINT FK_alloc_credit REFERENCES accounting.invoices(invoice_id),
    invoice_id         BIGINT        NOT NULL CONSTRAINT FK_alloc_invoice REFERENCES accounting.invoices(invoice_id),
    amount             DECIMAL(18,2) NOT NULL,
    status             VARCHAR(10)   NOT NULL,
    batch_version_id   BIGINT        NULL,      -- FK added in V008
    created_at         DATETIME2(3)  NOT NULL CONSTRAINT DF_alloc_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_alloc_amount CHECK (amount > 0),
    CONSTRAINT CK_alloc_status CHECK (status IN ('proposed', 'applied', 'cancelled')),
    CONSTRAINT CK_alloc_source_type CHECK (source_type IN ('payment', 'credit_note')),
    CONSTRAINT CK_alloc_one_source CHECK (
        (source_type = 'payment' AND payment_id IS NOT NULL AND credit_invoice_id IS NULL)
        OR (source_type = 'credit_note' AND credit_invoice_id IS NOT NULL AND payment_id IS NULL)),
    CONSTRAINT CK_alloc_not_self CHECK (credit_invoice_id IS NULL OR credit_invoice_id <> invoice_id)
);
GO
CREATE INDEX IX_alloc_invoice ON accounting.allocations(invoice_id, status);
GO
CREATE INDEX IX_alloc_credit ON accounting.allocations(credit_invoice_id, status) WHERE credit_invoice_id IS NOT NULL;
GO
