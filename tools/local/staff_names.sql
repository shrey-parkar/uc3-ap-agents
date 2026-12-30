-- 0.9.0: fictional Arabic display names for the demo accounts. Data only: no table or column changes.
-- Matches by role and outlet, so it works whatever email addresses your team uses. Emails are not changed.
-- Run once against the shared database (agree with the team first), for example in VS Code's SQL extension
-- or with:  python dev.py sql tools/local/staff_names.sql   (if your copy has that command).
SET NOCOUNT ON;
UPDATE core.users SET full_name = N'Omar Al Mansoori'   WHERE role = 'staff' AND outlet_id = 'outlet-01';
UPDATE core.users SET full_name = N'Fatima Al Zaabi'    WHERE role = 'staff' AND outlet_id = 'outlet-02';
UPDATE core.users SET full_name = N'Khalid Al Hashimi'  WHERE role = 'staff' AND outlet_id = 'outlet-03';
UPDATE core.users SET full_name = N'Mariam Al Suwaidi'  WHERE role = 'staff' AND outlet_id = 'outlet-04';
UPDATE core.users SET full_name = N'Yousef Al Nuaimi'   WHERE role = 'staff' AND outlet_id = 'outlet-05';
UPDATE core.users SET full_name = N'Aisha Al Ketbi'     WHERE role = 'staff' AND outlet_id = 'outlet-06';
-- The two accountants, in user_id order.
WITH a AS (SELECT user_id, ROW_NUMBER() OVER (ORDER BY user_id) AS n FROM core.users WHERE role = 'accountant')
UPDATE u SET full_name = CASE a.n WHEN 1 THEN N'Layla Al Marzouqi' WHEN 2 THEN N'Hamad Al Shamsi' ELSE u.full_name END
FROM core.users u JOIN a ON a.user_id = u.user_id;
UPDATE core.users SET full_name = N'Saeed Al Falasi'    WHERE role = 'admin';
UPDATE core.users SET full_name = N'Rashid Al Bahar'    WHERE role = 'owner';
SELECT role, outlet_id, full_name, email FROM core.users ORDER BY role, outlet_id, user_id;
