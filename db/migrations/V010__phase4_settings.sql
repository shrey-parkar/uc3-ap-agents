-- V010: settings for sign-in (Phase 4). No new tables: the database stays at 20.
IF NOT EXISTS (SELECT 1 FROM core.settings WHERE setting_key = 'login_max_failed')
    INSERT INTO core.settings (setting_key, value, value_type, description)
    VALUES ('login_max_failed', '5', 'int', 'Failed sign-ins in a row before the account is locked');
IF NOT EXISTS (SELECT 1 FROM core.settings WHERE setting_key = 'login_lock_minutes')
    INSERT INTO core.settings (setting_key, value, value_type, description)
    VALUES ('login_lock_minutes', '15', 'int', 'How long a locked account stays locked (an admin can unlock sooner)');
IF NOT EXISTS (SELECT 1 FROM core.settings WHERE setting_key = 'session_hours')
    INSERT INTO core.settings (setting_key, value, value_type, description)
    VALUES ('session_hours', '8', 'decimal', 'How long a sign-in lasts before the user must sign in again');
GO
