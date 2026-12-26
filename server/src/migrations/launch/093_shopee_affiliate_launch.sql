-- เปิดขาย Shopee Affiliate Auto · ยังไม่รันเอง: runner.ts อ่านเฉพาะ sql/ และ build คัดลอกเฉพาะ sql/
-- วันเปิดขาย: ย้ายไฟล์นี้ไป sql/ พร้อมลบ slug ออกจาก COMING_SOON_PROGRAMS (docs/shopee-affiliate-auto/SERVER-CHANGES.md)
-- เปิดเฉพาะร่างที่ยังเป็น 990 บาท ตรวจราคาในฐานข้อมูลก่อน deploy ถ้าไม่ตรงต้องแก้เลขบรรทัดสุดท้ายก่อน
-- ไม่ตรงแล้ว deploy ไป = ไม่เปิดขาย แต่ระบบจำว่ารันแล้ว แก้ไฟล์นี้ทีหลังไม่มีผล ต้องสร้างไฟล์เลขใหม่
UPDATE courses SET is_active = true, auto_approve_slip = true
 WHERE slug = 'shopee-affiliate-auto' AND content_type = 'program' AND NOT is_active AND NOT is_free
   AND COALESCE(discount_price, price) = 990;
