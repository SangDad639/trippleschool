-- 081: courses.content_type รับค่า 'program' เพิ่ม — "สินค้าโปรแกรม" ที่ขายผ่านระบบซื้อคอร์ส แต่ไม่โผล่เป็นคอร์ส
--   ใช้กับ MV Studio ตัวเต็ม (แถว courses slug = MVSTUDIO_COURSE_SLUG · ซื้อที่หน้า /programs/mv-studio)
--   ระบบซื้อเดิมทำงานเหมือนคอร์สทุกอย่าง (enroll + สลิป + Thunder auto-approve + ค่าคอม + แอดมินอนุมัติ)
--   แต่ทุกที่ที่โชว์คอร์ส/ทิปให้ผู้ใช้เห็นกรอง content_type <> 'program' ออก (routes/courses.ts, routes/enrollments.ts)
--   แทน CHECK ของ 033 ('course','tip') ด้วยตัวที่รวม 'program' — แถวเดิมผ่านเงื่อนไขใหม่ทั้งหมด
--   idempotent (DROP IF EXISTS แล้ว ADD ใหม่) · additive-only (ขยายค่าที่รับ ไม่ลบข้อมูล)
ALTER TABLE courses DROP CONSTRAINT IF EXISTS courses_content_type_check;
ALTER TABLE courses ADD CONSTRAINT courses_content_type_check
  CHECK (content_type IN ('course', 'tip', 'program'));
