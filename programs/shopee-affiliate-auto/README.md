# Shopee Affiliate Auto

เลือกสินค้า Shopee ตามกฎ สร้างคลิป แล้วโพสต์ลง Facebook Reels, YouTube Shorts และ Shopee Video ผ่านมือถือ โคลนโครงจาก Thaimart Affiliate Auto แผนทั้งหมดอยู่ใน [PLAN.md](PLAN.md)

## สถานะ (25 ธ.ค. 2026): เขียนครบระยะ 1–9 แล้ว ยังไม่ได้ทดสอบกับของจริง

เริ่มงานตาม [คำสั่งสำหรับ Claude](CLAUDE-HANDOFF.md) และ [แผนพัฒนา 9 ระยะ](PLAN.md) เก็บ [แผนเดิม](PLAN-v1.md) ไว้อ้างอิงเท่านั้น

| ส่วน | สถานะ |
|---|---|
| ตรวจมือถือ ตั้งชื่อ ดูหน้าจอ (ระยะ 2) | ทำงานจริงกับ adb แล้ว รอทดสอบกับเครื่องที่เสียบจริง |
| ค้นหาสินค้า และสร้างลิงก์ Shopee | เปิดในทุกโหมด |
| เชื่อมบัญชี Meta AI / Facebook / YouTube (3), เขียนบทและสร้างคลิป (6), ส่งแบบร่างและโพสต์ผ่านมือถือ (5), Facebook Reels / YouTube Shorts (7), ตามตารางหลายชุด (8) | เขียนและทดสอบออฟไลน์แล้ว **ยังไม่เคยลองกับบริการจริง** เปิดเฉพาะ `dev.py` พร้อมป้าย "ยังไม่เคยทดสอบกับของจริง" ส่วน `start.py` ยังปิดไว้จนกว่าจะผ่านการทดสอบจริง (`capabilities.UNPROVEN`) |
| ติดตั้ง ชุดขาย รายงานปัญหา slug เซิร์ฟเวอร์ (9) | พร้อม แต่ยังไม่เปิดขาย ชื่อขาย ราคา และช่องทางรับรายงานยังต้องตัดสินใจ |

- โหมด `simulation` (simulate.py) `development` (dev.py) `production` (start.py) แยกกัน หน้าจอแสดงป้ายโหมด
- ปุ่มของงานที่ปิดอยู่บอกเหตุผล และเซิร์ฟเวอร์กับคิวปฏิเสธซ้ำอีกชั้น บัญชีที่ตรวจในการเปิดโปรแกรมครั้งก่อนขึ้นว่า "ยังไม่ได้ตรวจใหม่"
- คลิปที่เข้าคิวมีค่าเริ่มต้นเป็น "เก็บไว้รอโพสต์" จะส่งก็ต่อเมื่อคุณเลือก "บันทึกแบบร่าง" หรือ "โพสต์"
- ตัวช่วยพิมพ์ไทยบนมือถือ: คัดลอก `Triple-Bot\app\ime\dist\tb-ime.apk` ไปไว้ที่ `bin\ime\tb-ime.apk` แล้วกด "ติดตั้งตัวช่วยพิมพ์ไทย" บนการ์ดมือถือ (ตรวจ hash ก่อนติดตั้ง)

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

การทดสอบหนึ่งครั้งสร้างลิงก์ Affiliate จริง 1 ลิงก์ และใช้โควตา Codex ข้อมูลอยู่ใน `dev-data/` โหมดนี้ไม่สร้างคลิปและไม่โพสต์

Facebook และ Meta AI ใช้โปรไฟล์ Chrome ที่ล็อกอินไว้แล้วของ Shopee to Facebook Ads ในที่เดิม (ไม่คัดลอก) กดเข้าสู่ระบบที่การ์ดเพื่อตรวจว่ายังล็อกอินอยู่และโหลดรายชื่อเพจ ถ้าเครื่องไม่มีโปรแกรมนั้น จะไม่มีบัญชีให้เลือก (ไม่สร้างบัญชีจำลองแล้ว) YouTube ยังเชื่อมไม่ได้ มือถือเป็นเครื่องจริงที่หน้าเชื่อมต่อมือถือ

## ลองใช้ (โหมดทดลอง)

ต้องติดตั้งก่อนหนึ่งครั้งด้วย `install.ps1` แล้วรัน

```powershell
.\.venv\Scripts\python.exe simulate.py
```

เปิดที่ http://127.0.0.1:8876/ ไม่ต้องล็อกอิน ไม่ต่อบริการจริง ไม่แตะ USB มีบัญชีและมือถือตัวอย่างที่ติดป้าย "จำลอง" ทุกหน้า ข้อมูลทดลองอยู่ใน `.test-data/`

`simulate.py` ใช้ระหว่างพัฒนาเท่านั้น ไม่ใส่ในชุดที่ขาย โปรแกรมจริงเปิดด้วย `เปิด Shopee Affiliate Auto.cmd` (พอร์ต 8875)

## ทดสอบ

```powershell
.\.venv\Scripts\python.exe -m unittest test_accounts test_agent_plan test_capabilities test_creative test_engine test_facebook_publish test_install test_integration test_issue_report test_media test_package test_phone_discovery test_phone_locks test_phone_publish test_phone_state test_products test_queue test_render test_safety test_server test_shared_logins test_shopee test_ui_phones test_youtube_publish
.\.venv\Scripts\python.exe -m unittest test_portal
```

ทุกชุดเป็นการทดสอบออฟไลน์: ใช้ ADB, Shopee, Meta AI, Facebook และ YouTube จำลอง กับข้อมูลชั่วคราว ระหว่างทดสอบ `ai.py` ไม่ยอมเรียก Codex จริง ชุดที่เปิดหน้าเว็บใช้ Chrome ของเครื่อง ภาพหน้าจออยู่ใน `.test-data/screens/` ชุดขายสร้างด้วย `.\.venv\Scripts\python.exe tools\package.py`

## ไฟล์

| ไฟล์ | หน้าที่ |
|---|---|
| `engine.py` | เก็บสถานะและรันขั้นตอน |
| `scheduler.py` | เลือกว่าขั้นไหนถึงคิว |
| `legs.py` | สถานะของแต่ละปลายทาง |
| `actions.py`, `rows.py` | คำสั่งจากหน้าจอและการตรวจค่าของ Row |
| `providers.py` | ตัวต่อบริการจริง ตอนนี้มีแค่ Shopee |
| `capabilities.py` | สิ่งที่รุ่นนี้ทำได้และเหตุผลที่ยังทำไม่ได้ ใช้ทั้งหน้าจอ API และคิว |
| `phones/` | `adb.py` เรียก ADB · `usb.py` สิ่งที่ Windows เห็น · `discovery.py` สแกนและผลตรวจ · `service.py` ชื่อและการผูกเครื่อง |
| `tools/adb_bundle.py` | ติดตั้ง ADB รุ่นที่รับรองด้วย hash |
| `features/` | คำสั่งของแต่ละหน้า: บัญชี สินค้า คลิป คิว ไฟล์วิดีโอ รายงานปัญหา |
| `steps/` | ขั้นในคิว: บท คลิป Facebook YouTube มือถือ |
| `account_checks.py`, `meta_account.py`, `facebook_account.py`, `youtube_account.py` | ตรวจบัญชีในโปรไฟล์ Chrome ของโปรแกรมนี้ |
| `creative_plan.py`, `render_plan.py`, `meta_render.py` | เขียนบท สร้างและตรวจคลิป |
| `facebook_publish.py`, `youtube_publish.py` | โพสต์ Reels และ Shorts กันโพสต์ซ้ำ |
| `phones/locks.py`, `ui.py`, `input.py`, `ime.py`, `media.py`, `publish.py` | ส่งแบบร่างหรือโพสต์ Shopee Video ผ่านมือถือ ล็อกเครื่องร่วมกับ Triple Bot |
| `agent_plan.py` | เกลี่ยเวลาอัตโนมัติหลายชุด |
| `issue_report.py`, `tools/package.py` | รายงานปัญหาที่ตัดข้อมูลส่วนตัว และสร้างชุดขาย |
| `assets/phones.js`, `phone-guide.js`, `phones.css` | หน้าเชื่อมต่อมือถือ ดูหน้าจอ และคู่มือตามยี่ห้อ (เนื้อหาคู่มือมาจาก Triple Bot) |
| `shopee_search.py` | คัดสินค้า กันซ้ำ เก็บผลค้นหาและเวลาพัก |
| `shopee_portal.py`, `shopee_chrome.py` | ใช้หน้าเว็บ Shopee Affiliate ผ่าน Chrome ของเครื่อง |
| `shopee_api.py` | รูปแบบคำขอและคำตอบของ Shopee |
| `product_rules.py`, `product_relevance.py`, `ai.py` | กฎสินค้า และให้ Codex ตรวจว่าตรงคำค้น |
| `start.py` | เซิร์ฟเวอร์และล็อกอิน |
| `incidents.py` | ส่งปัญหาเข้าแชท Codex |
| `shared_logins.py` | ใช้ Facebook และ Meta AI ที่ล็อกอินไว้ใน Shopee to Facebook Ads (เฉพาะโหมดพัฒนา) |
| `dev.py`, `simulate.py` | ตัวเปิดระหว่างพัฒนา ไม่ใส่ในชุดที่ขาย |
| `design/` | หน้าตัวอย่างข้อมูลสมมติ ใช้หน้าจอชุดเดียวกับโปรแกรมจริง |
