-- Match MV Studio's offer. The owner activates the listing after verifying the Windows download.
INSERT INTO courses (slug, name, content_type, price, discount_price, is_free, is_active, auto_approve_slip)
VALUES ('affiliate-link-post', 'Thaimart Affiliate Auto', 'program', 2000, 990, false, false, true)
ON CONFLICT (slug) DO NOTHING;
