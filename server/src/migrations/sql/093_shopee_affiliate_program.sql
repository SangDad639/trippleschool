-- สินค้า Shopee Affiliate Auto: ราคาและการอนุมัติสลิปเหมือน Thaimart (088) ตามที่เจ้าของกำหนด 27 ธ.ค. 2026
-- is_active = false: ยังไม่เปิดขาย วันเปิดขายใช้ migrations/launch/094_shopee_affiliate_launch.sql
INSERT INTO courses (slug, name, content_type, price, discount_price, is_free, is_active, auto_approve_slip)
VALUES ('shopee-affiliate-auto', 'Shopee Affiliate Auto', 'program', 990, NULL, false, false, true)
ON CONFLICT (slug) DO NOTHING;
