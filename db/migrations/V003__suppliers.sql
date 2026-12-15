-- V003: supplier master of the mock accounting system. Tables 4-5 of 20.

-- 4. Suppliers ("creditors" in the brief). Bank details live here; the old values of any change are
--    kept in audit.audit_events, and bank_effective_from drives the "recently changed bank" hold.
CREATE TABLE accounting.suppliers (
    supplier_id          VARCHAR(10)    NOT NULL CONSTRAINT PK_suppliers PRIMARY KEY,   -- 'CR-001'
    name_en              NVARCHAR(200)  NOT NULL,
    name_ar              NVARCHAR(200)  NOT NULL,
    category             VARCHAR(30)    NOT NULL,
    trn                  CHAR(15)       NOT NULL CONSTRAINT UQ_suppliers_trn UNIQUE,
    terms_text           NVARCHAR(200)  NOT NULL,   -- free text; read by the Payment Agent's model
    terms_reading        NVARCHAR(400)  NULL,       -- agreed meaning, once a person decided an ambiguous phrase
    terms_decided_by     INT            NULL CONSTRAINT FK_suppliers_terms_user REFERENCES core.users(user_id),
    terms_decided_at     DATETIME2(3)   NULL,
    invoice_prefix       NVARCHAR(10)   NULL,
    currency             CHAR(3)        NOT NULL CONSTRAINT DF_suppliers_currency DEFAULT 'AED',
    bank_name            NVARCHAR(120)  NOT NULL,
    account_name         NVARCHAR(200)  NOT NULL,
    iban                 VARCHAR(34)    NOT NULL,   -- mod-97 check is done in code before saving
    bic                  VARCHAR(11)    NOT NULL,
    bank_effective_from  DATE           NOT NULL,
    bank_verified_on     DATE           NULL,       -- confirmed through a separate channel (e.g. phone call)
    bank_changed_by      INT            NULL CONSTRAINT FK_suppliers_bank_user REFERENCES core.users(user_id),
    is_active            BIT            NOT NULL CONSTRAINT DF_suppliers_active DEFAULT 1,
    created_at           DATETIME2(3)   NOT NULL CONSTRAINT DF_suppliers_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_suppliers_trn CHECK (trn NOT LIKE '%[^0-9]%'),
    CONSTRAINT CK_suppliers_iban_ae CHECK (iban LIKE 'AE[0-9][0-9]%' AND LEN(iban) = 23),
    CONSTRAINT CK_suppliers_terms_decided CHECK (terms_reading IS NULL OR (terms_decided_by IS NOT NULL AND terms_decided_at IS NOT NULL))
);
GO

-- 5. Spelling variants and Arabic names. Unique across ALL suppliers, ignoring case.
CREATE TABLE accounting.supplier_aliases (
    alias_id     INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_supplier_aliases PRIMARY KEY,
    supplier_id  VARCHAR(10)       NOT NULL CONSTRAINT FK_aliases_supplier REFERENCES accounting.suppliers(supplier_id),
    alias        NVARCHAR(200)     NOT NULL CONSTRAINT UQ_supplier_aliases_alias UNIQUE,
    script       VARCHAR(10)       NOT NULL,
    source       VARCHAR(10)       NOT NULL CONSTRAINT DF_aliases_source DEFAULT 'seed',
    created_at   DATETIME2(3)      NOT NULL CONSTRAINT DF_aliases_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_aliases_script CHECK (script IN ('latin', 'arabic')),
    CONSTRAINT CK_aliases_source CHECK (source IN ('seed', 'reviewer'))
);
GO
CREATE INDEX IX_aliases_supplier ON accounting.supplier_aliases(supplier_id);
GO
