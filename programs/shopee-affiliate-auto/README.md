# Shopee Affiliate Auto

เลือกสินค้า Shopee ตามกฎ สร้างคลิป แล้วโพสต์ลง Facebook Reels, YouTube Shorts และ Shopee Video ผ่านมือถือ โคลนโครงจาก Thaimart Affiliate Auto แผนอยู่ใน [MASTER-PLAN.md](MASTER-PLAN.md)

## สถานะ (26 ธ.ค. 2026): Release Candidate 1.0.0 ยังไม่ได้ทดสอบกับบริการจริง

| อยากรู้ | อ่าน |
|---|---|
| อะไรเสร็จ อะไรยังไม่พิสูจน์ | [IMPLEMENTATION-STATUS.md](IMPLEMENTATION-STATUS.md) |
| สิ่งที่เหลือก่อนขาย และชุดทดสอบจริงที่รออนุมัติ | [RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md) |
| ผลทดสอบ | [TEST-REPORT.md](TEST-REPORT.md) |
| รับช่วงงานต่อ | [CLAUDE-HANDOFF.md](CLAUDE-HANDOFF.md) |
| คู่มือลูกค้า | [ติดตั้ง](docs/INSTALL-TH.md) · [ใช้งาน](docs/USER-GUIDE-TH.md) · [มือถือ](docs/PHONE-TH.md) · [แก้ปัญหา](docs/TROUBLESHOOTING-TH.md) |

- รุ่นทดสอบ (`rc`) เปิดทุกขั้นพร้อมป้ายเตือน รุ่นขาย (`final`) สร้างได้เมื่อทุกงานใน `capabilities.KEYS` มีบันทึกว่าเห็นทำงานจริงใน `release-evidence.json`
- โหมด `simulation` (simulate.py) `development` (dev.py) `production` (start.py) แยกกัน หน้าจอแสดงป้ายโหมด
- ปุ่มของงานที่ปิดอยู่บอกเหตุผล และเซิร์ฟเวอร์กับคิวปฏิเสธซ้ำอีกชั้น บัญชีที่ตรวจในการเปิดโปรแกรมครั้งก่อนขึ้นว่า "ยังไม่ได้ตรวจใหม่"
- คลิปที่เข้าคิวมีค่าเริ่มต้นเป็น "เก็บไว้รอโพสต์" จะส่งก็ต่อเมื่อคุณเลือก "บันทึกแบบร่าง" หรือ "โพสต์"
- ตัวช่วยพิมพ์ไทยบนมือถือ: รัน `.\.venv\Scripts\python.exe tools\ime_bundle.py` (ชุดขายมีมาให้แล้ว) แล้วกด "ติดตั้งตัวช่วยพิมพ์ไทย" บนการ์ดมือถือ (ตรวจ hash ก่อนติดตั้ง)

## ติดตั้ง ADB (ครั้งเดียว)

หน้าเชื่อมต่อมือถือต้องมี ADB รุ่นที่รับรองใน `bin/adb` (ไม่ใช้ adb จาก PATH เพื่อไม่ให้ไปรีสตาร์ต ADB ที่ Triple Bot ใช้อยู่)

```powershell
.\.venv\Scripts\python.exe tools\adb_bundle.py                 # ดาวน์โหลดและตรวจ hash
.\.venv\Scripts\python.exe tools\adb_bundle.py --from <โฟลเดอร์>  # คัดลอกไฟล์ที่ hash ตรงแล้ว เช่น Triple-Bot\app\bin\adb
```

ADB server ใช้พอร์ต 15037 ร่วมกับ Triple Bot (รุ่นเดียวกัน) โปรแกรมนี้เริ่ม server เมื่อยังไม่เปิด และไม่สั่งปิดหรือรีสตาร์ตเลย

## ค้นหา Shopee จริง (โหมดพัฒนา)

ต้องมี Google Chrome, Codex CLI ที่ล็อกอินแล้ว และติดตั้งด้วย `install.ps1` หนึ่งครั้ง

```powershell
.\.venv\Scripts\python.exe dev.py
```

เปิดที่ http://127.0.0.1:8877/ ไม่ต้องล็อกอิน Triple School

1. หน้า "บัญชี" กดเข้าสู่ระบบที่การ์ด Shopee แล้วล็อกอินเองในหน้าต่าง Chrome ที่เปิดขึ้น (โปรแกรมไม่พิมพ์รหัสผ่านให้)
2. หน้า "Flow อัตโนมัติ" เพิ่มชุด เลือกบัญชี Shopee กฎสินค้า และแนวคลิป แล้วกดปุ่มเล่น → "ดูสินค้าและลิงก์ 1 ครั้ง" (ไม่ต้องเลือก Meta AI หรือปลายทาง)
3. ผลค้นหาและเหตุผลที่คัดออกอยู่ในปุ่มกฎสินค้า ลิงก์สั้นอยู่ในผลลัพธ์ของงาน

"ดูสินค้าและลิงก์" หนึ่งครั้งสร้างลิงก์ Affiliate จริง 1 ลิงก์ และใช้โควตา Codex ข้อมูลอยู่ใน `dev-data/`

โหมดนี้เปิดขั้นที่ยังไม่เคยลองจริงไว้ด้วย (สร้างคลิป โพสต์ ตามตาราง) มีป้าย "ยังไม่เคยทดสอบกับของจริง" **การกดปุ่มเหล่านั้นใช้บัญชี โควตา และโพสต์จริง** ต้องได้รับอนุญาตก่อน

แต่ละบัญชีมีโปรไฟล์ Chrome ของโปรแกรมนี้เอง ถ้าเครื่องมี Shopee to Facebook Ads โหมดพัฒนาใช้ Facebook และ Meta AI ที่ล็อกอินไว้ในโปรแกรมนั้นได้โดยไม่คัดลอกโปรไฟล์

## ลองใช้ (โหมดทดลอง)

ต้องติดตั้งก่อนหนึ่งครั้งด้วย `install.ps1` แล้วรัน

```powershell
.\.venv\Scripts\python.exe simulate.py
```

เปิดที่ http://127.0.0.1:8876/ ไม่ต้องล็อกอิน ไม่ต่อบริการจริง ไม่แตะ USB มีบัญชีและมือถือตัวอย่างที่ติดป้าย "จำลอง" ทุกหน้า ข้อมูลทดลองอยู่ใน `.test-data/`

`simulate.py` ใช้ระหว่างพัฒนาเท่านั้น ไม่ใส่ในชุดที่ขาย โปรแกรมจริงเปิดด้วย `เปิด Shopee Affiliate Auto.cmd` (พอร์ต 8875)

## คลัง Template กลาง

แนวคลิปที่หน้าจอ ตัวตรวจ และคำขอเขียนบทใช้รายการเดียวกัน: แนวจากคลังกลางของ Triple School และเทมเพลตส่วนตัว Flow และคลังเทมเพลตแสดงเฉพาะวิดีโอที่เผยแพร่จากส่วนกลางและแนวส่วนตัวแยกกลุ่ม แนวเดิมใช้กับชุดที่บันทึกไว้เท่านั้น โหมดจำลองไม่ซิงก์เซิร์ฟเวอร์จริง ความยาวของ Flow ใหม่เป็นไปตามเทมเพลต ถ้าไม่กำหนดให้ AI เลือก (`template_center.py`, client ใน `template_catalog/` คัดลอกจาก `../shared`) งานตรึงชุดแนวคลิปทั้งชุดไว้ใน `tasks/<id>/style-set.json` ก่อนเรียก AI จึงไม่เปลี่ยนเมื่อคลังออกรุ่นใหม่ หลังเข้าสู่ระบบและมีสิทธิ์ โปรแกรมซิงก์คลังกลางตอนเปิดและทุกราว 5 นาที รวมถึงตอนเปิดเฉพาะหน้าตั้งค่า รายการใหม่ขึ้นในหน้าที่เปิดอยู่โดยไม่เปลี่ยนตัวเลือกเดิม เฉพาะชุดที่เปิด “มีแบบใหม่เมื่อไหร่ ให้ชุดนี้สุ่มใช้เองเลย” เท่านั้นที่จะนำวิดีโอใหม่ไปใช้เอง ต้องตรวจการซิงก์จริงและบันทึกหลักฐานก่อนออกรุ่นขาย ดู `../../docs/template-center/RESULT.md`

## ทดสอบ

```powershell
.\.venv\Scripts\python.exe tools\run_tests.py                 # ทั้งหมด ราว 2-3 นาที รันขนานกัน
.\.venv\Scripts\python.exe tools\run_tests.py test_queue      # เฉพาะชุดที่ระบุ
```

ทุกชุดเป็นการทดสอบออฟไลน์: ใช้ ADB, Shopee, Meta AI, Facebook และ YouTube จำลอง กับข้อมูลชั่วคราว ระหว่างทดสอบ `ai.py` ไม่ยอมเรียก Codex จริง ชุดที่เปิดหน้าเว็บใช้ Chrome ของเครื่อง ภาพหน้าจออยู่ใน `.test-data/screens/` ชุดขายสร้างด้วย `.\.venv\Scripts\python.exe tools\package.py`

## ไฟล์

| ไฟล์ | หน้าที่ |
|---|---|
| `engine.py` | เก็บสถานะและรันขั้นตอน |
| `scheduler.py` | เลือกว่าขั้นไหนถึงคิว |
| `legs.py` | สถานะของแต่ละปลายทาง |
| `actions.py`, `rows.py` | คำสั่งจากหน้าจอและการตรวจค่าของ Row |
| `providers.py` | ตัวต่อบริการจริง ส่งงานต่อให้ `steps/` |
| `capabilities.py` | สิ่งที่รุ่นนี้ทำได้และเหตุผลที่ยังทำไม่ได้ ใช้ทั้งหน้าจอ API และคิว |
| `phones/` | `adb.py` เรียก ADB · `usb.py` สิ่งที่ Windows เห็น · `discovery.py` สแกนและผลตรวจ · `service.py` ชื่อและการผูกเครื่อง |
| `tools/adb_bundle.py` | ติดตั้ง ADB รุ่นที่รับรองด้วย hash |
| `features/` | คำสั่งของแต่ละหน้า: บัญชี สินค้า คลิป คิว ไฟล์วิดีโอ รายงานปัญหา |
| `steps/` | ขั้นในคิว: บท คลิป Facebook YouTube มือถือ |
| `account_checks.py`, `meta_account.py`, `facebook_account.py`, `youtube_account.py` | ตรวจบัญชีในโปรไฟล์ Chrome ของโปรแกรมนี้ |
| `creative_plan.py`, `render_plan.py`, `meta_render.py` | เขียนบท สร้างและตรวจคลิป |
| `facebook_*.py`, `youtube_*.py` | โพสต์ Reels และ Shorts อ่านโพสต์กลับ คอมเมนต์ลิงก์ กันโพสต์ซ้ำ |
| `video_artifact.py`, `media_tools.py`, `clip_store.py` | ไฟล์คลิปแบบเดียวของทุกช่องทาง FFmpeg และคลังวิดีโอ |
| `history.py`, `netcheck.py`, `readiness.py` | ประวัติระยะยาว ตรวจอินเทอร์เน็ต และตรวจความพร้อมของเครื่อง |
| `style_gate.py`, `template_center.py`, `personal_templates.py` | แนวคลิปจากคลังกลางและเทมเพลตส่วนตัว |
| `phones/locks.py`, `ui.py`, `input.py`, `ime.py`, `media.py`, `publish.py` | ส่งแบบร่างหรือโพสต์ Shopee Video ผ่านมือถือ ล็อกเครื่องร่วมกับ Triple Bot |
| `agent_plan.py` | เกลี่ยเวลาอัตโนมัติหลายชุด |
| `issue_report.py` | รายงานปัญหาที่ตัดข้อมูลส่วนตัว |
| `tools/package.py`, `tools/setup_exe.py`, `tools/release_checks.py`, `publish.py`, `updater.py` | สร้างชุดขายและตัวติดตั้ง ตรวจก่อนปล่อย อัปโหลด และอัปเดต |
| `assets/phones.js`, `phone-guide.js`, `phones.css` | หน้าเชื่อมต่อมือถือ ดูหน้าจอ และคู่มือตามยี่ห้อ (เนื้อหาคู่มือมาจาก Triple Bot) |
| `shopee_search.py` | คัดสินค้า กันซ้ำ เก็บผลค้นหาและเวลาพัก |
| `shopee_portal.py`, `shopee_chrome.py` | ใช้หน้าเว็บ Shopee Affiliate ผ่าน Chrome ของเครื่อง |
| `shopee_api.py` | รูปแบบคำขอและคำตอบของ Shopee |
| `product_lists.py`, `product_history.py`, `product_judge.py` | บัญชีดำ การห้ามซ้ำ และการเรียงสินค้า |
| `product_rules.py`, `product_relevance.py`, `ai.py` | กฎสินค้า และให้ Codex ตรวจว่าตรงคำค้น |
| `start.py` | เซิร์ฟเวอร์และล็อกอิน |
| `incidents.py` | ส่งปัญหาเข้าแชท Codex |
| `shared_logins.py` | ใช้ Facebook และ Meta AI ที่ล็อกอินไว้ใน Shopee to Facebook Ads (เฉพาะโหมดพัฒนา) |
| `dev.py`, `simulate.py` | ตัวเปิดระหว่างพัฒนา ไม่ใส่ในชุดที่ขาย |
| `design/` | หน้าตัวอย่างข้อมูลสมมติ ใช้หน้าจอชุดเดียวกับโปรแกรมจริง |
