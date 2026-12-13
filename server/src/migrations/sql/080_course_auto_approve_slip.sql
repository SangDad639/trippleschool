-- 080: courses.auto_approve_slip — อนุมัติการซื้อคอร์สอัตโนมัติเมื่อสลิปผ่าน Thunder (opt-in ต่อคอร์ส)
--   false (ค่าเริ่มต้น) = เหมือนเดิมทุกอย่าง: ส่งสลิป → pending → แอดมินอนุมัติ
--   true  = POST /api/enrollments/:courseId/enroll ส่งสลิปไปตรวจกับ Thunder (แบบเดียวกับสมาชิก routes/subscription.ts)
--           ผ่าน → approved ทันที + ค่าคอม affiliate เหมือนแอดมินกดอนุมัติ · ไม่ผ่าน/Thunder ล่ม → pending รอแอดมินตามเดิม
--           (services/courseSlipAutoApprove.ts · กันสลิปซ้ำด้วยตาราง verified_slips ของ migration 030 ร่วมกับสมาชิก)
--   แอดมินติ๊กที่ /admin/courses ("อนุมัติสลิปอัตโนมัติ (Thunder)") — เริ่มใช้กับคอร์ส MV Studio
--   idempotent · additive-only
ALTER TABLE courses ADD COLUMN IF NOT EXISTS auto_approve_slip BOOLEAN NOT NULL DEFAULT false;
