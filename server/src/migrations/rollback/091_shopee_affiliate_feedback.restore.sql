-- คืนรายงาน Shopee ที่ 091_shopee_affiliate_feedback.down.sql ย้ายไว้ (รันเองเท่านั้น หลัง 091 ถูกรันใหม่แล้ว)
-- id เดิมทั้งหมด · แถวที่คืนแล้วไม่ถูกทับ · รันซ้ำได้ · ไม่ลบตารางสำรอง
INSERT INTO mvstudio_feedback SELECT * FROM mvstudio_feedback_091_archive ON CONFLICT DO NOTHING;
