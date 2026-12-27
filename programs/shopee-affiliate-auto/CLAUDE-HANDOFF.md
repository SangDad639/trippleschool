# รับช่วงงาน • Shopee Affiliate Auto

สำหรับ AI หรือนักพัฒนาที่มาทำต่อ อัปเดต 27 ธันวาคม 2569 สถานะ: **Release Candidate 1.0.0** ทุกอย่างผ่านการทดสอบจำลอง **ยังไม่เคยลองกับบริการจริง**

## อ่านก่อนแก้
1. [AGENTS.md](AGENTS.md) กฎของโฟลเดอร์นี้ และ [MASTER-PLAN.md](MASTER-PLAN.md) ข้อ 2 สิ่งที่ต้องขออนุญาตเจ้าของ
2. [IMPLEMENTATION-STATUS.md](IMPLEMENTATION-STATUS.md) อะไรเสร็จ อะไรยังไม่พิสูจน์
3. [RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md) สิ่งที่เหลือก่อนขาย
4. [TEST-REPORT.md](TEST-REPORT.md) ผลทดสอบล่าสุด และข้อที่ต้องเปิดเผย

`PLAN.md`, `PLAN-v1.md` และ `AGENTS-BRIEF.md` เป็นแผนเก่า เก็บไว้อ้างอิงเท่านั้น

## งานถัดไป ตามลำดับ
**งานภาพ (GPT ทำอยู่):** `docs/shopee-affiliate-auto/GPT-HANDOFF.md` ใน worktree ของเว็บ ค่าขายเลือกตาม Thaimart แล้ว ไม่ต้องถามซ้ำ (RELEASE-CHECKLIST ข้อ 4)

1. ขอเจ้าของอนุมัติชุดทดสอบจริง A–F ใน RELEASE-CHECKLIST ข้อ 3 (ยังไม่มีโพสต์สาธารณะ) แล้วจึง G–L
2. หน้าเว็บจริงอาจต่างจากตัวจำลอง ถ้าขั้นไหนไม่ผ่าน ให้เก็บภาพและข้อความที่เห็น แก้ตัวจำลองให้ตรงก่อน แล้วแก้โค้ด
3. ทุกชุดที่ผ่าน เขียนบันทึกใน `release-evidence.json` เมื่อครบ 16 งานจึงสร้างรุ่น `final` ได้

## โครงที่ต้องรู้
| เรื่อง | ไฟล์ |
|---|---|
| เซิร์ฟเวอร์ในเครื่อง | `start.py` (8875), `dev.py` (8877), `simulate.py` (8876) |
| คิวและการบันทึกผล | `engine.py`, `legs.py` (สถานะต่อช่องทาง), `actions.py` (คำสั่งจากหน้าจอ), `scheduler.py`, `history.py` |
| ขั้นตอน | `providers.py`, `steps/`, `shopee_search.py`, `creative_plan.py`, `meta_render.py`, `render_plan.py` |
| ตัวโพสต์ | `facebook_*.py`, `youtube_*.py`, `phones/publish.py` |
| ลิงก์และรหัสในข้อความที่จะโพสต์ | `posted_text.py` ใช้กับบท แคปชัน ชื่อสินค้า และเทมเพลต |
| ใครเปิดหน้าโปรแกรมได้ | `page_key.py` สร้างกุญแจใหม่ทุกครั้งที่เปิด ยกเว้นตอนเปิดใหม่หลังอัปเดต |
| ไฟล์คลิป | `video_artifact.py`, `media_tools.py`, `clip_store.py` |
| หน้าจอ | `app.js`, `assets/*.js` ลงทะเบียนผ่าน `featureTabs` · ฝั่งเซิร์ฟเวอร์ `features/*.py` |
| อะไรเปิดใช้ได้ในรุ่นไหน | `capabilities.py` |

## กฎที่ห้ามทำพัง
- ใบเสร็จ (`receipt`) แปลว่าเห็นโพสต์จริงแล้วเท่านั้น
- เขียนเจตนาลงดิสก์ก่อนกดปุ่มที่ทำให้เป็นสาธารณะ ถ้าไม่รู้ผลให้ไปหาโพสต์ก่อน ห้ามส่งใหม่
- `ServiceError(nothing_sent=True)` ใช้ได้เมื่อมั่นใจว่ายังไม่ได้ส่งอะไรออกไป
- ถามคิวอีกครั้งก่อนกดส่ง (`engine.refuse_send`)
- เรียก Codex ผ่าน `ai.cli_json` เท่านั้น มันปิดเครื่องมือทุกอย่างของ Codex ก่อนถาม เพราะชื่อสินค้าและเทมเพลตเขียนโดยคนนอก
- `/api` และ `/media` ตอบเฉพาะหน้าที่มีคุกกี้จาก `page_key.py` ข้อความทุกอย่างที่ใส่ในหน้าเว็บต้องผ่าน `esc()`
- ผลลัพธ์ที่บันทึกไม่ได้ต้องรอบันทึกจนสำเร็จ (`engine._unsaved`) ห้ามทำขั้นนั้นซ้ำ

## ทดสอบ
`.venv\Scripts\python.exe tools\run_tests.py [ชื่อ test ...]` รันขนานกัน ใช้โฟลเดอร์และพอร์ตชั่วคราว ไม่แตะบริการจริง
ดูหน้าจอด้วย `simulate.py` การติดตั้งจริงบนเครื่อง: ตั้ง `SHOPEE_REAL_INSTALL=1` แล้วรัน `test_install.RealInstallTests`

## Server และเว็บไซต์
อยู่ใน worktree `D:\Github\content-scheduler-extension\shopee-auto-server` branch `feat/shopee-auto-server` อย่าแก้ `server/` และ `src/` ใน trippleschool
**การ deploy จะรัน migration 091 และ 092 กับฐานข้อมูลจริงเอง** และ `server/.env` คือของจริง ห้ามรัน dev server หรือ migration เพื่อทดสอบ
