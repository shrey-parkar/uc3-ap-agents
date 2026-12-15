-- V002: access and settings. Tables 1-3 of 20: core.outlets, core.users, core.settings.

-- 1. The 6 outlets. outlet_id is also the Blob folder name (documents/<outlet_id>/...).
CREATE TABLE core.outlets (
    outlet_id         VARCHAR(20)    NOT NULL CONSTRAINT PK_outlets PRIMARY KEY,   -- 'outlet-01'
    outlet_code       CHAR(3)        NOT NULL CONSTRAINT UQ_outlets_code UNIQUE,   -- 'MAR'
    name_en           NVARCHAR(150)  NOT NULL,
    name_ar           NVARCHAR(150)  NOT NULL,
    emirate           NVARCHAR(40)   NOT NULL,
    area              NVARCHAR(80)   NOT NULL,
    petty_cash_float  DECIMAL(18,2)  NOT NULL,
    is_active         BIT            NOT NULL CONSTRAINT DF_outlets_active DEFAULT 1,
    created_at        DATETIME2(3)   NOT NULL CONSTRAINT DF_outlets_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_outlets_float CHECK (petty_cash_float >= 0)
);
GO

-- 2. People who log in. There is NO row for any agent: agents cannot approve, upload or mark paid.
CREATE TABLE core.users (
    user_id              INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_users PRIMARY KEY,
    email                NVARCHAR(254)     NOT NULL CONSTRAINT UQ_users_email UNIQUE,
    full_name            NVARCHAR(120)     NOT NULL,
    role                 VARCHAR(20)       NOT NULL,
    outlet_id            VARCHAR(20)       NULL CONSTRAINT FK_users_outlet REFERENCES core.outlets(outlet_id),
    password_hash        VARCHAR(100)      NULL,      -- bcrypt; NULL until the admin sets a password
    is_active            BIT               NOT NULL CONSTRAINT DF_users_active DEFAULT 0,
    failed_attempts      INT               NOT NULL CONSTRAINT DF_users_failed DEFAULT 0,
    locked_until         DATETIME2(3)      NULL,
    last_login_at        DATETIME2(3)      NULL,
    password_changed_at  DATETIME2(3)      NULL,
    created_at           DATETIME2(3)      NOT NULL CONSTRAINT DF_users_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_users_role CHECK (role IN ('staff', 'accountant', 'owner', 'admin')),
    -- staff belong to exactly one outlet; nobody else has an outlet
    CONSTRAINT CK_users_outlet CHECK ((role = 'staff' AND outlet_id IS NOT NULL) OR (role <> 'staff' AND outlet_id IS NULL)),
    CONSTRAINT CK_users_active_needs_password CHECK (is_active = 0 OR password_hash IS NOT NULL),
    CONSTRAINT CK_users_failed CHECK (failed_attempts >= 0),
    -- lets other tables require a role with a foreign key, e.g. approvals (user_id, 'accountant')
    CONSTRAINT UQ_users_id_role UNIQUE (user_id, role)
);
GO

-- 3. Settings, including the company details (name, TRN, bank) the bank file needs.
CREATE TABLE core.settings (
    setting_key  VARCHAR(60)    NOT NULL CONSTRAINT PK_settings PRIMARY KEY,
    value        NVARCHAR(400)  NOT NULL,
    value_type   VARCHAR(10)    NOT NULL,
    description  NVARCHAR(300)  NOT NULL,
    updated_by   INT            NULL CONSTRAINT FK_settings_user REFERENCES core.users(user_id),
    updated_at   DATETIME2(3)   NOT NULL CONSTRAINT DF_settings_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_settings_type CHECK (value_type IN ('decimal', 'int', 'string', 'bool'))
);
GO
