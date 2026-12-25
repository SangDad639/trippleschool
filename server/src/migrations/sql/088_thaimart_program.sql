-- Launch the Windows product. Only promote the original inactive draft on conflict.
INSERT INTO courses (slug, name, content_type, price, discount_price, is_free, is_active, auto_approve_slip)
VALUES ('affiliate-link-post', 'Thaimart Affiliate Auto', 'program', 990, NULL, false, true, true)
ON CONFLICT (slug) DO UPDATE
   SET is_active = true, auto_approve_slip = true, name = EXCLUDED.name
 WHERE courses.content_type = 'program' AND NOT courses.is_active AND NOT courses.is_free
   AND COALESCE(courses.discount_price, courses.price) = 990;
