# ผลการพัฒนาคลัง Template กลาง (5 ระยะ)

เอกสารคู่กับ [PLAN.md](PLAN.md) · [AGENT-WORKFLOW.md](AGENT-WORKFLOW.md) · คู่มือ Agent ที่ใช้งานจริง: [tools/template-center/AGENT.md](../../tools/template-center/AGENT.md)

## ใช้งานแบบไหน

เจ้าของพิมพ์ในแชท Agent พร้อมแนบภาพหนึ่งภาพ เช่น

> เพิ่ม Template จากภาพนี้ ชื่อ “ครัวเช้าวันหยุด” แสงเช้าอบอุ่น ให้เห็นสินค้าเด่น ใช้ทั้งสามโปรแกรม ทำตาม tools/template-center/AGENT.md

Agent ร่าง แสดงตัวอย่างสามโปรแกรมพร้อมภาพ เจ้าของแก้ด้วยคำพูด แล้วสั่ง “เผยแพร่ร่าง N ทั้งสามโปรแกรม” โปรแกรมของลูกค้ารับรายการเองภายในประมาณ 5 นาที (หรือกด “อัปเดตคลัง Template”) ไม่ต้องแก้โค้ดหรือออกโปรแกรมรุ่นใหม่ ตราบใดที่อยู่ใน schema เดิม

## สิ่งที่ทำในแต่ละระยะ

| ระยะ | ส่งมอบ | ผลตรวจรับ |
|---|---|---|
| 1 | schema + กฎตรวจ (`schema.ts` ใช้ร่วม server/CLI), ตัวอย่างร่าง, ภาพทดสอบสังเคราะห์, CLI `tc` (validate/review/revise ออฟไลน์), คู่มือ Agent | ร่างผิด/ขาดถูกปฏิเสธพร้อมระบุโปรแกรม · แก้เฉพาะสี Ads ได้ diff เฉพาะ Ads · digest ไม่ขึ้นกับลำดับ key |
| 2 | migration 087, service, route ผู้ดูแล + ลูกค้า, ที่เก็บภาพ (S3 เดิม, key ตามเนื้อหา), preview ไม่มี metadata, สิทธิ์อ่านรายโปรแกรม, ระบบทดสอบในเครื่อง | ลูกค้าไม่เห็นร่าง · ผู้ไม่มีสิทธิ์เผยแพร่ไม่ได้ · ส่งซ้ำไม่เกิดรายการซ้ำ · กดชนกันได้ 409 ไม่ทับ · ETag/304 |
| 3 | client กลาง `programs/shared/template_catalog` (stdlib ล้วน) + Thaimart | id ใหม่เห็นใน UI และอยู่ในคำขอเขียนบท + แผนสร้างภาพจริง · 304 ไม่โหลดซ้ำ · ออฟไลน์ใช้ของเดิม |
| 4 | Shopee Auto + Ads | แนวคลิปที่ไม่อยู่ใน `CLIP_STYLES` ใช้ได้ทั้งหน้าทดลองและ Flow · Ads ได้คำแนะนำแยก square/carousel/video · index แคปชันเดิมไม่เลื่อน · `library/` ลูกค้าไม่ถูกแตะ |
| 5 | dry-run ย้ายของเดิม, บรรจุ client ในตัวติดตั้งทั้งสาม, ทดสอบ end-to-end สามโปรแกรม | 23/23 ขั้นผ่าน (ดูหลักฐานด้านล่าง) · แพ็กเกจ import ได้โดยไม่มี repo ข้างเคียง |

ตรวจโค้ดและความปลอดภัยด้วย agent แยกสองตัวหลังเขียนเสร็จ แก้ทุกข้อระดับ HIGH/MEDIUM แล้ว (สรุปท้ายเอกสาร)

## ไฟล์ที่เพิ่มหรือแก้

**Server** (`server/`)
- ใหม่: `src/migrations/sql/087_template_center.sql`, `src/services/templateCatalog/{schema,assets,service,catalog,wiring}.ts`, `probe-image-size.d.ts`, `__tests__/harness.ts`, `src/routes/templateCatalog.ts`, `src/routes/__tests__/templateCatalog.test.ts`, `scripts/template-center-sandbox.ts`
- แก้: `src/index.ts` (ลงทะเบียน 2 router), `package.json` (`test:template-center`, `tc`, devDependency `@electric-sql/pglite` สำหรับฐานข้อมูลทดสอบ)

**เครื่องมือ Agent** (`tools/template-center/`): `cli.ts`, `legacy.ts`, `tc.cmd`, `tc`, `AGENT.md`, `examples/morning-kitchen.draft.json`, `fixtures/*.jpg` (ภาพสังเคราะห์ ไม่มีบุคคลหรือข้อมูลลูกค้า), `e2e/run_e2e.py`, `e2e/program_probe.py`

**Client กลาง** (`programs/shared/`): `template_catalog/{__init__,client,store,validate,adapters}.py`, `vendor_template_catalog.py`, `test_template_catalog.py` — สำเนาในแต่ละโปรแกรมคือ `programs/<p>/template_catalog/` + `SOURCE.json` (แก้ที่ shared แล้วรัน vendor เท่านั้น)

**Thaimart** (`programs/affiliate-link-post/` — โฟลเดอร์นี้ยังไม่อยู่ใน git): ใหม่ `template_center.py`, `test_template_center.py` · แก้ `providers.py`, `engine.py` (ตรึง `templatePin` ตอนสร้างงาน), `creative_plan.py` (แนวแคปชันกลาง, custom มาก่อน), `start.py` (credentials + route ภาพ), `app.js` (สถานะคลัง, ปุ่มอัปเดต), `build.py` (บรรจุ client + ตรวจ checksum)

**Shopee Affiliate Auto**: ใหม่ `template_center.py`, `features/templates.py`, `test_template_center.py` · แก้ `creative_plan.py` (ชุดแนวคลิปตรึงไว้ใน `style-set.json`, `CLIP_STYLES` เป็น fallback), `steps/creative.py`, `engine.py`, `features/clips.py`, `features/__init__.py`, `providers.py`, `start.py`, `capabilities.py` + `test_capabilities.py` (`syncCatalog` → UNPROVEN), `app.js`

**Shopee to Facebook Ads**: ใหม่ `template_center.py`, `test_template_center.py` · แก้ `templates.py`, `workflow.py`, `routine.py`, `daily_content.py`, `start.py`, `app.js`, `build.py` (เฉพาะจุดคลัง Template — งานอื่นที่ค้างอยู่ในไฟล์เหล่านี้ไม่ถูกแตะ)

## วิธีรันและคำสั่งทดสอบ

```powershell
# server (ฐานข้อมูลแยก PGlite ไม่ต่อ DATABASE_URL) — ต้องมี ffmpeg-static หรือ FFMPEG_PATH
cd server; npm run test:template-center

# client กลาง
py -3 -m unittest programs/shared/test_template_catalog.py
py -3 programs/shared/vendor_template_catalog.py --check

# แต่ละโปรแกรม (ใช้ interpreter ของโปรแกรมนั้น)
cd programs/affiliate-link-post; $env:PYTHONPATH=".deps"; & "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -m unittest discover
cd programs/shopee-affiliate-auto; .\.venv\Scripts\python.exe -m unittest test_template_center <ชุดเดิมใน README>
cd programs/shopee-to-facebook-ads-affiliate; & "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe" -m unittest discover

# ครบสามโปรแกรม: ระบบทดสอบ + CLI จริง + โค้ดจริงของทั้งสามโปรแกรม
py -3 tools/template-center/e2e/run_e2e.py
```

## ผลทดสอบ (25 ธ.ค. 2026 บนเครื่องพัฒนา)

| ชุด | ผ่าน | ล้ม | ข้าม |
|---|---|---|---|
| Server คลัง Template (PGlite + ffmpeg จริง) | 20 | 0 | 0 |
| Server ชุดเดิม (desktop / mvstudio / tripleidol / password) | 12 / 75 / 22 / 7 | 0 | 0 |
| Client กลาง | 15 | 0 | 0 |
| Thaimart ทั้งหมด 209 ชุด (รวมใหม่ 10) | 202 | 0 | 7 (ข้ามเดิมก่อนแก้) |
| Shopee Auto ชุดหลัก (รวมใหม่ 8) + test_portal | 470 + 18 | 0 | 0 |
| Ads ทั้งหมด (รวมใหม่ 8) | 269 | 0 | 0 |
| End-to-end สามโปรแกรม | 23 ขั้น | 0 | 0 |

ไม่ได้รัน: Playwright/หน้าจอจริงของโปรแกรม (`verify_*.cjs`, `check/*.py`), การเปิดโปรแกรมจริงด้วยบัญชีจริง, Server จริง

## หลักฐานการซิงก์แยกสามโปรแกรม

ไฟล์ [evidence/e2e-result.json](evidence/e2e-result.json) (สร้างใหม่ทุกครั้งที่รัน e2e ไม่มี token/รหัสผ่าน) ตัวอย่างหลังเผยแพร่ครั้งแรก

| โปรแกรม | id ในโปรแกรม | revision | releaseId | ข้อมูลที่ไปถึงขั้นเตรียมสื่อ |
|---|---|---|---|---|
| Thaimart | `tpl_…` | 3 | 1 | `imagePrompt` อยู่ใน `creative-plan.json` และ prompt ของแผนสร้างภาพ, ภาพอ้างอิงมาจากภาพที่ตรึงไว้ |
| Shopee Auto | `tpl_…` | 3 | 1 | scene/presenter/motion/hook/videoPrompt อยู่ใน `enabledStyles` ของคำขอวางบท |
| Ads | `hub_tpl_…` | 3 | 1 | คำแนะนำ square/carousel อยู่ใน prompt ภาพแต่ละใบ, แคปชันกลางแทนค่า `{สินค้า}` ได้ |

ฉากที่ผ่าน: ร่างแล้วทั้งสามยังไม่เห็น → แก้เฉพาะสี Ads → เผยแพร่ครั้งเดียว id/revision ตรงกัน → ตรึงงาน A → ออก revision 4 → งาน A คง 3 งาน B ใช้ 4 → เน็ตหลุดใช้ของเดิม → ไฟล์ภาพเสียซ่อมเอง → ถอด Ads (อีกสองยังเห็น งาน Ads ที่ตรึงไว้ยังทำต่อได้) → ปิดรายการ (หายทั้งสาม งานที่ตรึงยังทำได้) → ย้อนรุ่นไปฉบับ 4 กลับมาครบ

## ย้ายข้อมูลเดิม (dry-run)

`tc import-legacy` พบของเดิม 38 รายการ: Thaimart 10 · Shopee Auto 8 · Ads 20 · ภาพเดียวกันหลายรายการ 10 กลุ่ม · ชื่อซ้ำ 10 กลุ่ม · ไม่มีภาพ 0 ไม่ได้ลบ รวม หรือส่งอะไรขึ้น Server ของเดิมยังทำงานจากคลังแถมของแต่ละโปรแกรมเหมือนเดิม เมื่อเจ้าของตัดสินกลุ่มที่ซ้ำแล้ว นำเข้าทีละรายการด้วย `tc draft --legacy` รายการกลางจะแทนของเดิม “โดยใช้ id เดิม” Flow และงานของลูกค้าจึงไม่ต้องย้าย

## วิธีถอยกลับ

| ระดับ | ทำอย่างไร | ผล |
|---|---|---|
| รายการเดียว | `tc rollback` ไปฉบับก่อน หรือ `tc disable` | release ใหม่ ประวัติไม่หาย งานที่ตรึงแล้วไม่เปลี่ยน |
| ทั้งโปรแกรม (ไม่ต้องออกรุ่นใหม่) | ตั้ง `TEMPLATE_CENTER_OFF_PROGRAMS=<program>` บน Server | โปรแกรมนั้นได้ `mode: off` กลับไปใช้คลังแถม cache ไม่ถูกลบ |
| เครื่องเดียว | ตั้ง env `TRIPLE_TEMPLATE_CENTER=off` ก่อนเปิด Thaimart/Shopee | ไม่รวมรายการกลาง |
| ทั้งระบบ | เอา 2 บรรทัด `app.use(...templateCatalog...)` ออกจาก `server/src/index.ts` | โปรแกรมใช้ของเดิมต่อ (ซิงก์ล้มแบบปลอดภัย) ตารางใน DB อยู่ครบ |

Thaimart ยังรองรับ URL คลังเดิม (`template_hub.py`) ของผู้ที่ตั้งไว้เอง โดยไม่ป้อน schema ใหม่ให้ตัวตรวจเก่า

## ทดสอบเฉพาะในเครื่อง vs พร้อมบน Server จริง

**ทดสอบแล้วเฉพาะในเครื่อง** (ระบบทดสอบ PGlite + โฟลเดอร์ + ffmpeg ของเครื่อง): ทุกอย่างในตารางผลทดสอบ ไม่ได้ deploy ไม่ได้รัน migration บนฐานข้อมูลจริง และไม่ได้แก้สถานะเปิดขายของโปรแกรมใด

**ต้องทำก่อนใช้จริง (ตามลำดับ)**
1. ตรวจและ merge โค้ด → deploy server (migration 087 รันเองตอนเริ่ม server ตามระบบเดิม)
2. ตั้ง `TEMPLATE_CENTER_PUBLISHERS=<อีเมลเจ้าของ>` บน Server (ไม่ตั้ง = เผยแพร่ไม่ได้)
3. ยืนยันว่า bucket เก็บ `template-center/original/*` เป็น private (ต้นฉบับยังมี EXIF; ลูกค้าได้เฉพาะ preview ที่ทำใหม่ผ่าน Server)
4. เจ้าของ `tc login` กับ Server จริง แล้วลองหนึ่งรายการจนถึง `tc status`
5. ให้สิทธิ์อ่านคลัง Ads รายบัญชีด้วย `tc grant` (Ads ใช้บัญชี Triple School ที่ล็อกอินใน MV Studio)
6. ออกโปรแกรมรุ่นใหม่ที่มี client ครั้งแรกทั้งสามตัว (`build.py` / `tools/package.py`) — หลังจากนี้เพิ่ม Template ไม่ต้องออกรุ่นใหม่
7. Shopee Auto: `syncCatalog` อยู่ใน `UNPROVEN` ตามกติกาของโปรแกรม (เปิดใน development ปิดในตัวที่ขาย) หลังเห็นซิงก์กับ Server จริงแล้ว ย้ายไป `_PROVEN` ใน `capabilities.py` ก่อนออกรุ่น
8. ทดสอบในโปรแกรมจริงด้วยบัญชีจริง (หน้าจอ ปุ่มอัปเดตคลัง ภาพตัวอย่าง) — ยังไม่ได้ทำในงานนี้

## ข้อจำกัดที่ยังมี

- Agent ใช้บัญชีของเจ้าของ Server จึงแยกไม่ออกว่าเจ้าของหรือ Agent เป็นคนสั่งเผยแพร่ `--yes` เป็นการยืนยันฝั่งเครื่องมือ ถ้าต้องการแยกเด็ดขาด ใช้บัญชีผู้ดูแลแยกสำหรับ Agent ที่ไม่อยู่ใน `TEMPLATE_CENTER_PUBLISHERS` แล้วให้เจ้าของเผยแพร่เอง
- token ของ CLI เก็บเป็นไฟล์ใน `%APPDATA%` (ยังไม่เข้ารหัสด้วย DPAPI) แต่ใช้ได้เฉพาะคลัง Template และหมดอายุ 7 วัน
- ภาพจาก Agent อาจมีลิขสิทธิ์ของผู้อื่น ระบบบังคับให้เจ้าของยืนยัน `previewCleared` และส่งภาพให้ดูก่อน แต่ตรวจสิทธิ์ภาพแทนเจ้าของไม่ได้
- ตัวกรองข้อความกันลิงก์ ชื่อเว็บ เบอร์โทร และอักขระซ่อน แต่ไม่ได้ตรวจความหมาย เจ้าของต้องอ่านข้อความเต็มที่ Agent ส่ง (ไม่ตัดทอน)
- หน้า Admin บนเว็บยังไม่ได้ทำ (แผนกำหนดเป็นงานรอง)

## ผลตรวจโค้ดและความปลอดภัย

แก้แล้ว: รายชื่อผู้เผยแพร่ว่าง = ไม่มีใครเผยแพร่ (เดิมเปิดทุกแอดมิน) · CLI เก็บเฉพาะ token ที่จำกัดขอบเขต · token ของโปรแกรม desktop ใช้กับ API ผู้ดูแลไม่ได้ · ลบบัญชีที่มีประวัติได้ (เดิมติด trigger) · ส่ง requestId เดิมซ้อนกันได้ผลเดิมแทน 409 · Shopee ไม่ตรึงชุดแนวคลิปที่ขาดระหว่างคลังใช้ไม่ได้ (ลองใหม่เอง) · Thaimart ตรึงเทมเพลตตอนเริ่มเขียนบทสำหรับงานที่ไม่มี pin และตรวจ checksum ภาพที่ตรึง · route ภาพตัวอย่างใช้ query เดียวและ rate limit แยก · ตรวจอักขระซ่อน/ชื่อเว็บ/เบอร์โทร · ffmpeg อ่านจาก pipe เท่านั้นและจำกัดงานพร้อมกัน · client จำกัดจำนวนภาพและตรวจ checksum ทุกครั้งที่แสดง · path ใน cache สั้นลงเพราะ Windows จำกัด 260 ตัวอักษร (พบระหว่าง e2e)
