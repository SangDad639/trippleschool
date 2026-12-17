-- Use the existing program checkout. Leave subsequent admin edits intact.
INSERT INTO courses (slug, name, content_type, price, is_free, is_active, auto_approve_slip)
VALUES ('vdo-eng-post', 'Auto Motion Post', 'program', 990, false, true, true)
ON CONFLICT (slug) DO NOTHING;
