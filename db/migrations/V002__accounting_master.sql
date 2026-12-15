-- V002: master data of the mock accounting system (company, outlets, creditors).

CREATE TABLE accounting.company (
    company_id      VARCHAR(10)    NOT NULL CONSTRAINT PK_company PRIMARY KEY,
    legal_name_en   NVARCHAR(200)  NOT NULL,
    legal_name_ar   NVARCHAR(200)  NOT NULL,
    trn             CHAR(15)       NOT NULL,
    currency        CHAR(3)        NOT NULL CONSTRAINT DF_company_currency DEFAULT 'AED',
    vat_rate        DECIMAL(5,4)   NOT NULL CONSTRAINT DF_company_vat DEFAULT 0.05,
    iban            VARCHAR(34)    NOT NULL,
    bic             VARCHAR(11)    NOT NULL,
    bank_name       NVARCHAR(120)  NOT NULL
);
GO

CREATE TABLE accounting.outlets (
    outlet_id           VARCHAR(20)    NOT NULL CONSTRAINT PK_outlets PRIMARY KEY,
    code                CHAR(3)        NOT NULL CONSTRAINT UQ_outlets_code UNIQUE,
    name_en             NVARCHAR(120)  NOT NULL,
    name_ar             NVARCHAR(120)  NOT NULL,
    emirate             NVARCHAR(40)   NOT NULL,
    area                NVARCHAR(80)   NOT NULL,
    petty_cash_float    DECIMAL(18,2)  NOT NULL,
    active              BIT            NOT NULL CONSTRAINT DF_outlets_active DEFAULT 1
);
GO

CREATE TABLE accounting.creditors (
    creditor_id     VARCHAR(10)    NOT NULL CONSTRAINT PK_creditors PRIMARY KEY,
    name_en         NVARCHAR(200)  NOT NULL,
    name_ar         NVARCHAR(200)  NOT NULL,
    category        VARCHAR(30)    NOT NULL,
    trn             CHAR(15)       NOT NULL CONSTRAINT UQ_creditors_trn UNIQUE,
    terms_text      NVARCHAR(200)  NOT NULL,   -- free text; interpreted by the Payment Agent's LLM
    invoice_prefix  NVARCHAR(10)   NULL,
    currency        CHAR(3)        NOT NULL CONSTRAINT DF_creditors_currency DEFAULT 'AED',
    active          BIT            NOT NULL CONSTRAINT DF_creditors_active DEFAULT 1,
    created_at      DATETIME2(3)   NOT NULL CONSTRAINT DF_creditors_created DEFAULT SYSUTCDATETIME(),
    created_by      NVARCHAR(50)   NOT NULL CONSTRAINT DF_creditors_created_by DEFAULT 'seed',
    CONSTRAINT CK_creditors_trn CHECK (trn NOT LIKE '%[^0-9]%')
);
GO

-- Spelling variants and Arabic forms the supplier name may appear as.
CREATE TABLE accounting.creditor_aliases (
    alias_id     INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_creditor_aliases PRIMARY KEY,
    creditor_id  VARCHAR(10)       NOT NULL CONSTRAINT FK_aliases_creditor REFERENCES accounting.creditors(creditor_id),
    alias        NVARCHAR(200)     NOT NULL,
    source       VARCHAR(20)       NOT NULL CONSTRAINT DF_aliases_source DEFAULT 'seed', -- seed | reviewer
    CONSTRAINT UQ_creditor_aliases_alias UNIQUE (alias)
);
GO

-- Bank account history: one current row per creditor; changes create a new row (fraud control).
CREATE TABLE accounting.creditor_bank_accounts (
    bank_account_id  INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_creditor_bank PRIMARY KEY,
    creditor_id      VARCHAR(10)       NOT NULL CONSTRAINT FK_bank_creditor REFERENCES accounting.creditors(creditor_id),
    iban             VARCHAR(34)       NOT NULL,
    bic              VARCHAR(11)       NOT NULL,
    bank_name        NVARCHAR(120)     NOT NULL,
    account_name     NVARCHAR(200)     NOT NULL,
    valid_from       DATETIME2(3)      NOT NULL CONSTRAINT DF_bank_valid_from DEFAULT SYSUTCDATETIME(),
    valid_to         DATETIME2(3)      NULL,
    is_current       BIT               NOT NULL,
    verified_on      DATE              NULL,       -- confirmed through a separate channel (e.g. phone call)
    verified_by      NVARCHAR(50)      NULL,
    CONSTRAINT CK_bank_iban_ae CHECK (iban LIKE 'AE[0-9][0-9]%' AND LEN(iban) = 23)
);
GO
CREATE UNIQUE INDEX UX_bank_one_current ON accounting.creditor_bank_accounts(creditor_id) WHERE is_current = 1;
GO

-- Decisions people made about a supplier's terms (e.g. which reading of an ambiguous phrase applies).
-- Given to the Payment Agent as context; it does not replace the LLM's reasoning.
CREATE TABLE accounting.creditor_terms_notes (
    note_id      INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_terms_notes PRIMARY KEY,
    creditor_id  VARCHAR(10)       NOT NULL CONSTRAINT FK_terms_notes_creditor REFERENCES accounting.creditors(creditor_id),
    note         NVARCHAR(500)     NOT NULL,
    decided_by   NVARCHAR(50)      NOT NULL,
    decided_at   DATETIME2(3)      NOT NULL CONSTRAINT DF_terms_notes_at DEFAULT SYSUTCDATETIME()
);
GO
