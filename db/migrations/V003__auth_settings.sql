-- V003: users, login attempts, application settings.

CREATE TABLE auth.users (
    user_id              INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_users PRIMARY KEY,
    email                NVARCHAR(254)     NOT NULL CONSTRAINT UQ_users_email UNIQUE,
    display_name         NVARCHAR(120)     NOT NULL,
    role                 VARCHAR(20)       NOT NULL,
    outlet_id            VARCHAR(20)       NULL CONSTRAINT FK_users_outlet REFERENCES accounting.outlets(outlet_id),
    password_hash        VARCHAR(100)      NULL,      -- bcrypt; NULL until the admin sets a password
    is_active            BIT               NOT NULL CONSTRAINT DF_users_active DEFAULT 0,
    failed_attempts      INT               NOT NULL CONSTRAINT DF_users_failed DEFAULT 0,
    locked_until         DATETIME2(3)      NULL,
    password_changed_at  DATETIME2(3)      NULL,
    created_at           DATETIME2(3)      NOT NULL CONSTRAINT DF_users_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_users_role CHECK (role IN ('staff', 'accountant', 'owner', 'admin')),
    -- staff belong to exactly one outlet; nobody else has an outlet
    CONSTRAINT CK_users_outlet CHECK ((role = 'staff' AND outlet_id IS NOT NULL) OR (role <> 'staff' AND outlet_id IS NULL)),
    CONSTRAINT CK_users_active_needs_password CHECK (is_active = 0 OR password_hash IS NOT NULL)
);
GO

CREATE TABLE auth.login_attempts (
    attempt_id   BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_login_attempts PRIMARY KEY,
    email        NVARCHAR(254)        NOT NULL,
    user_id      INT                  NULL CONSTRAINT FK_login_user REFERENCES auth.users(user_id),
    succeeded    BIT                  NOT NULL,
    reason       VARCHAR(30)          NULL,   -- bad_password | locked | inactive | unknown_user
    client_ip    VARCHAR(45)          NULL,
    attempted_at DATETIME2(3)         NOT NULL CONSTRAINT DF_login_at DEFAULT SYSUTCDATETIME()
);
GO
CREATE INDEX IX_login_attempts_email_time ON auth.login_attempts(email, attempted_at);
GO

CREATE TABLE settings.app_settings (
    setting_key  VARCHAR(60)    NOT NULL CONSTRAINT PK_app_settings PRIMARY KEY,
    value        NVARCHAR(400)  NOT NULL,
    value_type   VARCHAR(10)    NOT NULL,
    description  NVARCHAR(300)  NOT NULL,
    updated_by   INT            NULL CONSTRAINT FK_settings_user REFERENCES auth.users(user_id),
    updated_at   DATETIME2(3)   NOT NULL CONSTRAINT DF_settings_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_settings_type CHECK (value_type IN ('decimal', 'int', 'string', 'bool'))
);
GO
