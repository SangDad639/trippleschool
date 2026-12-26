-- ย้อน migration 091 (รันเองเท่านั้น) · ผ่านการทดสอบใน src/migrations/__tests__/shopeeMigration.test.ts
--
-- ไม่มีทางรันเอง: runner.ts อ่านเฉพาะโฟลเดอร์ sql/ (ไม่ลงโฟลเดอร์ย่อย) และ `npm run build` คัดลอกเฉพาะ sql/ ลง dist
--
-- ปกติไม่ต้องใช้ไฟล์นี้: 091 แค่ขยายคอลัมน์และเพิ่มค่าที่ยอมรับ โค้ดรุ่นก่อนทำงานกับ schema ใหม่ได้
-- ถอยเฉพาะโค้ดก็พอ ใช้ไฟล์นี้เมื่อต้องเอา Shopee Affiliate Auto ออกจากฐานข้อมูลจริง ๆ
--
-- ลำดับ: 1) สำรองฐานข้อมูล  2) deploy โค้ดที่ไม่มีไฟล์ 091 ก่อน (โค้ดที่ยังมี 091 จะรันซ้ำตอน boot)  3) รันไฟล์นี้
-- รายงานของ Shopee ไม่หาย: ย้ายไป mvstudio_feedback_091_archive คืนได้ด้วย 091_shopee_affiliate_feedback.restore.sql
-- ไม่แตะ program_live_release, desktop_app_access, courses, course_enrollments · รันซ้ำได้
BEGIN;

LOCK TABLE mvstudio_feedback IN ACCESS EXCLUSIVE MODE;

CREATE TABLE IF NOT EXISTS mvstudio_feedback_091_archive (LIKE mvstudio_feedback);
-- ย้อนรอบก่อนแล้วคืนมาแก้ต่อ: เก็บเฉพาะสถานะล่าสุดของแต่ละรายงาน
DELETE FROM mvstudio_feedback_091_archive a USING mvstudio_feedback f WHERE f.id = a.id;
INSERT INTO mvstudio_feedback_091_archive SELECT * FROM mvstudio_feedback WHERE product = 'shopee-affiliate-auto';
DELETE FROM mvstudio_feedback WHERE product = 'shopee-affiliate-auto';

ALTER TABLE mvstudio_feedback DROP CONSTRAINT IF EXISTS mvstudio_feedback_product_check;
ALTER TABLE mvstudio_feedback ALTER COLUMN product TYPE VARCHAR(16);
ALTER TABLE mvstudio_feedback ADD CONSTRAINT mvstudio_feedback_product_check
  CHECK (product IN ('mvstudio', 'vdo-eng-post'));

DELETE FROM _migrations WHERE name = '091_shopee_affiliate_feedback';

COMMIT;
