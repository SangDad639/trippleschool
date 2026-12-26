-- 091: Shopee Affiliate Auto ใช้ระบบแจ้งปัญหา / ปล่อยอัพเดทเดียวกับ Auto Motion Post (routes/mvstudioFeedback.ts)
--   product เดิมเป็น VARCHAR(16) + CHECK สองค่า จึงเก็บ 'shopee-affiliate-auto' (21 ตัว) ไม่ได้
--   ไม่แก้แถวเดิม · รันซ้ำได้ · ไม่สร้างแถว courses (ยังไม่เปิดขาย)
ALTER TABLE mvstudio_feedback ALTER COLUMN product TYPE VARCHAR(32);
ALTER TABLE mvstudio_feedback DROP CONSTRAINT IF EXISTS mvstudio_feedback_product_check;
ALTER TABLE mvstudio_feedback ADD CONSTRAINT mvstudio_feedback_product_check
  CHECK (product IN ('mvstudio', 'vdo-eng-post', 'shopee-affiliate-auto'));
