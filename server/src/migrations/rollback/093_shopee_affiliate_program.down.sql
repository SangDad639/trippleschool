-- ย้อน migration 093 (รันเองเท่านั้น) · ลำดับเดียวกับ 092: สำรองฐานข้อมูล และ deploy โค้ดที่ไม่มีไฟล์ 093 ก่อน
-- ลบเฉพาะร่างที่ยังไม่เปิดขายและไม่มีคำสั่งซื้อ ถ้าเปิดขายหรือมีคนซื้อแล้ว แถวจะอยู่ต่อ · รันซ้ำได้
BEGIN;
DELETE FROM courses c
 WHERE c.slug = 'shopee-affiliate-auto' AND NOT c.is_active
   AND NOT EXISTS (SELECT 1 FROM course_enrollments e WHERE e.course_id = c.id);
DELETE FROM _migrations WHERE name = '093_shopee_affiliate_program';
COMMIT;
