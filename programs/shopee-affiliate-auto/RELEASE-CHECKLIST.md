# เช็กลิสต์ก่อนขาย • Shopee Affiliate Auto 1.0.0

สถานะรุ่น: **Release Candidate** ยังขายไม่ได้ อัปเดต 27 ธันวาคม 2569

เครื่องหมาย
- `[x]` ครบ มีหลักฐาน
- `[~]` ทำและทดสอบออฟไลน์แล้ว แต่**ยังไม่เคยลองกับของจริง** ยังนับว่าไม่ครบ
- `[ ]` ยังไม่ครบ

รันชุดทดสอบเอง: `.venv\Scripts\python.exe tools\run_tests.py` ผลล่าสุดอยู่ใน [TEST-REPORT.md](TEST-REPORT.md)

## 1. เกณฑ์จบงาน 26 ข้อ

| # | ข้อ | สถานะ | หลักฐาน / สิ่งที่ขาด |
|---|---|---|---|
| 1 | เทียบกับ Thaimart 0.1.5 ครบ | [x] | [FEATURE-PARITY.md](FEATURE-PARITY.md) |
| 2 | ฟีเจอร์หลักทำงานทั้งหน้าจอและหลังบ้าน | [~] | `test_ui_*`, `test_server`, `test_capabilities` · รอของจริงข้อ 3–6, 8 |
| 3 | สายงานสร้างวิดีโอต่อกันครบ | [~] | `test_pipeline`, `test_render` · รอลอง Meta AI จริง |
| 4 | Facebook Reels | [~] | `test_facebook_publish`, `test_facebook_site` · รอโพสต์จริง |
| 5 | YouTube Shorts | [~] | `test_youtube_publish`, `test_youtube_site` · รอโพสต์จริง |
| 6 | Shopee Video พร้อมปักตะกร้า | [~] | `test_phone_publish`, `test_phone_recovery` · รอมือถือจริง |
| 7 | ไม่โพสต์ซ้ำ | [~] | `test_queue_recovery`, `test_queue_changes`, `test_queue_rules`, `test_scenarios`, `test_pipeline.RestartTests` · รอดูกับของจริง |
| 8 | ไม่ใช้เครดิต AI ซ้ำ | [~] | `test_render` (ปิดกลางทางไม่ส่งคำขอซ้ำ), `test_pipeline` · รอ Meta AI จริง |
| 9 | ปิดแล้วเปิดใหม่ทำต่อได้ | [x] | `test_scenarios.PowerCutTests`, `test_pipeline.RestartTests`, `test_queue_recovery.FullDiskTests` |
| 10 | หลายบัญชี | [~] | `test_scenarios` (หลายสินค้า หลายบัญชี), `test_accounts`, `test_facebook_site.ManyPagesTests` |
| 11 | หลายมือถือตามที่ประกาศ | [~] | `test_phone_recovery.TwoPhoneTests` ทดสอบ 2 เครื่องจำลอง · รอ 2 เครื่องจริงก่อนโฆษณาว่ารองรับ |
| 12 | ตารางเวลาถูกต้อง | [x] | `test_scenarios.ThirtyADayTests`, `test_queue_rules` |
| 13 | Auto Agent ครบวงจร | [~] | `test_agent_plan`, `test_scenarios` · รอรันจริงหนึ่งวัน |
| 14 | ต่อ Template Center แล้ว | [~] | `test_template_center`, `test_template_flow` · แนวคลิป 8 แบบยังเป็นร่าง ไม่มีภาพตัวอย่าง |
| 15 | สิทธิ์ใช้งานถูกต้อง | [~] | `test_server`, `test_scenarios.NotAllowedTests`, `test:shopee` ฝั่ง server · รอล็อกอินจริงหลัง deploy |
| 16 | Server และเว็บไซต์พร้อม | [~] | หน้า COMING SOON และสินค้า 990 บาท (ยังไม่เปิดขาย) อยู่ใน branch `feat/shopee-auto-server` ยังไม่ deploy |
| 17 | สร้างตัวติดตั้งได้และทดสอบแล้ว | [~] | ติดตั้งจริงบนเครื่องพัฒนา โฟลเดอร์ชื่อไทยมีช่องว่าง ผ่าน · ยังไม่ได้ลองเครื่องสะอาด |
| 18 | ตัวอัปเดตทำงาน | [~] | `test_updater`, `test_update_api` และอัปเดตด้วย zip จริงในเครื่อง · รออัปเดตจาก server จริง |
| 19 | ไม่มีความลับในไฟล์ที่แจก | [x] | `test_package` และตัวตรวจใน `tools/package.py` ทุกครั้งที่สร้าง |
| 20 | ไม่มีบั๊กระดับวิกฤตที่รู้ | [x] | ดูข้อ 6 |
| 21 | ไม่มีบั๊กระดับสูงในงานหลัก | [x] | ดูข้อ 6 |
| 22 | คู่มือติดตั้งภาษาไทย | [x] | [docs/INSTALL-TH.md](docs/INSTALL-TH.md) |
| 23 | คู่มือใช้งานภาษาไทย | [x] | [docs/USER-GUIDE-TH.md](docs/USER-GUIDE-TH.md), [docs/PHONE-TH.md](docs/PHONE-TH.md) |
| 24 | คู่มือแก้ปัญหา | [x] | [docs/TROUBLESHOOTING-TH.md](docs/TROUBLESHOOTING-TH.md) |
| 25 | ผลทดสอบพร้อมหลักฐาน | [x] | [TEST-REPORT.md](TEST-REPORT.md) |
| 26 | เช็กลิสต์ปล่อยรุ่นที่ตรวจย้อนได้ | [x] | ไฟล์นี้ และ `release-evidence.json` เมื่อทดสอบจริงแล้ว |

## 2. 25 สถานการณ์ กับข้อทดสอบ

ทั้งหมดเป็นผลจำลอง ใช้คิวตัวจริงของโปรแกรม แต่บริการภายนอกเป็นของปลอม

| # | สถานการณ์ | ข้อทดสอบ |
|---|---|---|
| 1 | 1 สินค้า 1 ช่องทาง | `test_scenarios.NormalDayTests` |
| 2 | 1 สินค้า 3 ช่องทาง | `test_scenarios.NormalDayTests`, `test_pipeline.OneProductThreePostsTests` |
| 3 | หลายสินค้า หลายบัญชี | `test_scenarios.NormalDayTests.test_several_products_on_several_accounts_never_cross` |
| 4 | 30 งานต่อวัน เวลาจำลอง | `test_scenarios.ThirtyADayTests` |
| 5 | Facebook ผ่าน YouTube ล้ม | `test_scenarios.PartOfItFailsTests`, `test_pipeline.PartialFailureTests` |
| 6 | YouTube ผ่าน Shopee ล้ม | `test_scenarios.PartOfItFailsTests` |
| 7 | ปิดโปรแกรมระหว่างสร้างวิดีโอ | `test_scenarios.PowerCutTests`, `test_render.QueueTests` |
| 8 | ปิดโปรแกรมหลังเริ่มโพสต์ | `test_scenarios.PowerCutTests`, `test_pipeline.RestartTests` |
| 9 | อินเทอร์เน็ตหลุด | `test_scenarios.PartOfItFailsTests` (3 ข้อ) |
| 10 | ล็อกอินหมดอายุ | `test_scenarios` (หยุดเฉพาะบัญชีนั้น), `test_accounts` |
| 11 | Meta AI ค้าง | `test_render.RenderTests.test_unclear_answers_stop_for_a_person_after_a_few_looks` |
| 12 | ถอดสายมือถือ | `test_phone_recovery.ComingBackTests` |
| 13 | มือถือกลับมา | `test_phone_recovery.ComingBackTests` |
| 14 | ลิงก์ Affiliate ผิด | `test_product_links.ProofTests`, `test_shopee.LinkReplyTests` |
| 15 | สินค้าถูกลบ | `test_products.ResolveTests`, `test_shopee.SearchTests` |
| 16 | วิดีโอเสีย | `test_render.ClipCheckTests`, `test_pipeline` (ไฟล์เปลี่ยนหลังตรวจ = ไม่ส่ง) |
| 17 | พื้นที่เครื่องเต็ม | `test_clip_store.RoomTests`, `test_queue_recovery.FullDiskTests` |
| 18 | เครดิต AI หมด | `test_scenarios.PartOfItFailsTests.test_no_credit_left_waits_without_asking_again` |
| 19 | สิทธิ์ใช้งานหมดอายุ | `test_scenarios.NotAllowedTests` |
| 20 | Server ล่ม | `test_scenarios.NotAllowedTests`, `test_server.LoginClientTests` |
| 21 | Template server ล่ม | `test_template_center`, `test_template_flow.WaitingTests` |
| 22 | ยกเลิกก่อนโพสต์ | `test_scenarios.NotAllowedTests`, `test_queue_recovery.CancelTests`, `test_queue_changes.CancelAndPowerCutTests` |
| 23 | ลองใหม่งานที่ทำไปบางส่วน | `test_scenarios.PartOfItFailsTests`, `test_queue_recovery.ChangedDestinationTests` |
| 24 | เปิดโปรแกรมสองครั้ง | `test_safety.SecondCopyTests`, `test_server.OpeningTests` |
| 25 | อัปเดตแล้วข้อมูลเดิมอยู่ครบ | `test_updater`, ติดตั้งทับจริงในเครื่องพัฒนา |

## 3. การทดสอบจริงที่ต้องให้เจ้าของอนุมัติ

โปรแกรมสร้างรุ่นขายไม่ได้จนกว่างานทั้ง 16 อย่างใน `capabilities.KEYS` จะมีบันทึกใน `release-evidence.json` เรียงจากผลกระทบน้อยไปมาก ทำผ่าน `dev.py` หรือรุ่นทดสอบ

| ชุด | ทำอะไร | บัญชี | ปลายทาง | ค่าใช้จ่าย | ผลกระทบ | ปลดล็อก |
|---|---|---|---|---|---|---|
| A | เชื่อม Shopee ค้นหาสินค้า สร้างลิงก์ 2 ลิงก์ | Shopee Affiliate ของเจ้าของ | ไม่โพสต์ที่ไหน | ไม่มี | มีลิงก์ใหม่ 2 ลิงก์ในบัญชี Affiliate | `connectSp`, `search`, `makeLink` |
| B | เสียบมือถือ ดูสถานะ ดูหน้าจอ ติดตั้งแป้นพิมพ์ไทย | - | Android 1 เครื่อง | ไม่มี | ติดตั้งแอปแป้นพิมพ์ 1 ตัวเมื่อกดเอง ถอนได้ | `phoneScan`, `phoneView` |
| C | เชื่อม Meta AI, Facebook, YouTube แล้วโหลดรายชื่อเพจและช่อง | Meta AI 1, Facebook 1, Google 1 | ไม่โพสต์ | ไม่มี | เปิด Chrome ด้วยโปรไฟล์ของบัญชี | `connectAi`, `connectFb`, `connectYt` |
| D | เขียนบท 3 ชุด โดย Codex ถูกปิดเครื่องมือทั้งหมด | ChatGPT (Codex) | ไม่โพสต์ | โควตา Codex ราว 3–6 คำขอ | ไม่มี | `creative` |
| E | ทำคลิป 10, 20 และ 30 วินาที อย่างละ 1 | Meta AI | ไม่โพสต์ | โควตา Meta AI: ภาพ และวิดีโอรวม 6 ท่อน | มีแชทและคลิปในบัญชี Meta AI | `render` |
| F | ส่งแบบร่าง 1 คลิป | บัญชี Shopee ในมือถือ | แบบร่างในแอป Shopee | ไม่มี | มีแบบร่าง 1 รายการ ลบได้ | `phoneDraft` |
| G | โพสต์ Reels 1 คลิป พร้อมคอมเมนต์ลิงก์ | Facebook | เพจทดสอบ 1 เพจ | ไม่มี | **คนทั่วไปเห็น** จนกว่าจะลบ | `publishFb` |
| H | โพสต์ Shorts 1 คลิป พร้อมคอมเมนต์ | YouTube | ช่องทดสอบ 1 ช่อง | ไม่มี | **คนทั่วไปเห็น** จนกว่าจะลบ | `publishYt` |
| I | โพสต์ Shopee Video 1 คลิป ปักสินค้า 1 ชิ้น | บัญชี Shopee ในมือถือ | Shopee Video | ไม่มี | **คนทั่วไปเห็น** จนกว่าจะลบ | `publishPh` |
| J | เปิดตาราง 1 ชุด 3 คลิปในหนึ่งวัน ปิดเปิดโปรแกรมกลางทาง ถอดเสียบมือถือ 1 ครั้ง | ทุกบัญชีข้างบน | เพจ ช่อง และมือถือทดสอบ | โควตา Codex และ Meta AI 3 คลิป | **โพสต์จริง 9 รายการ** | `schedule` |
| K | deploy server และเว็บแบบ COMING SOON แล้วล็อกอินด้วยรหัสและ Google โหลดแนวคลิป | บัญชีแอดมิน Triple School | server และฐานข้อมูลจริง | ไม่มี | **migration 091 และ 092 รันกับฐานข้อมูลจริงทันทีที่ deploy** (ขยายคอลัมน์ และเพิ่มสินค้า 1 แถวที่ยังไม่เปิดขาย ไม่แก้แถวเดิม) | `syncCatalog` |
| L | ติดตั้งบนเครื่อง Windows ที่ไม่เคยลงโปรแกรม แล้วอัปเดตจากรุ่นเก่า | บัญชีแอดมิน | เครื่องทดสอบ | ไม่มี | อัปโหลดไฟล์ขึ้นที่เก็บจริง | ข้อ 17, 18 |
| M | ซื้อจริง 1 รายการ | บัญชีลูกค้าทดสอบ | หน้าขาย | ราคาโปรแกรม 1 ครั้ง | ทำหลังเปิดขาย คืนเงินเองได้ | วันเปิดขาย |

หลังแต่ละชุดผ่าน ให้เพิ่มบันทึกแบบนี้ใน `release-evidence.json` (ไม่ใส่ชื่อบัญชี ลิงก์ส่วนตัว หรือรหัส)

```json
{"publishFb": {"at": "2026-12-28T14:00:00+07:00", "version": "1.0.0", "what": "โพสต์ Reels 1 คลิปที่เพจทดสอบ เห็นโพสต์และลิงก์ในคอมเมนต์"}}
```

## 4. ค่าที่ต้องตั้งก่อนขาย

เจ้าของเลือกเมื่อ 27 ธันวาคม 2569 ให้ใช้แบบเดียวกับ Thaimart ทุกข้อ

- [x] ราคา 990 บาท ซื้อขาด อนุมัติสลิปอัตโนมัติ
- [x] สมาชิกรายปีใช้ได้โดยไม่ต้องซื้อเพิ่ม
- [x] ไม่ซื้อลายเซ็นดิจิทัลของไฟล์ติดตั้ง Windows จะเตือน และบางเครื่องอาจเปิดไม่ได้เลย
- [x] ไม่ทำหน้านโยบายความเป็นส่วนตัวแยก Thaimart ก็ไม่มี ข้อเท็จจริงเก็บไว้ใน [docs/DATA-FOR-POLICY-TH.md](docs/DATA-FOR-POLICY-TH.md) เผื่อต้องใช้
- [x] ไม่รอที่ปรึกษากฎหมาย ที่ต่างจาก Thaimart คือโปรแกรมนี้แถม FFmpeg กับ ADB และใช้ Inno Setup ใบอนุญาตและที่มาอยู่ใน [docs/THIRD-PARTY.md](docs/THIRD-PARTY.md)
- [ ] ภาพตัวอย่างของแนวคลิป 8 แบบ ตอนนี้โปรแกรมยังใช้ภาพคริสต์มาสของ Thaimart ส่งต่อให้ GPT ทำ รายละเอียดอยู่ใน `docs/shopee-affiliate-auto/GPT-HANDOFF.md` ของ branch `feat/shopee-auto-server`
- [ ] เผยแพร่แนวคลิป 8 แบบ ด้วยบัญชีใน `TEMPLATE_CENTER_PUBLISHERS` ที่ใช้กับ Thaimart

## 5. ขั้นตอนวันปล่อย

ทุกข้อต้องให้เจ้าของอนุมัติก่อน ลำดับละเอียดของ server และเว็บอยู่ใน `docs/shopee-affiliate-auto/SERVER-CHANGES.md` ของ branch `feat/shopee-auto-server`

1. ใส่ภาพใหม่ และ commit งานทั้งสอง branch
2. deploy server และเว็บแบบ COMING SOON (ชุด K)
3. ทำชุด A–J แล้วเขียน `release-evidence.json`
4. `python tools/package.py --channel final` ถ้ายังขาดหลักฐานหรือมีไฟล์ไม่ได้ commit คำสั่งนี้จะปฏิเสธเอง
5. `python publish.py` ดูรายการก่อน แล้ว `python publish.py --go`
6. ทำชุด L
7. เปิดขายตามขั้นตอนใน `SERVER-CHANGES.md` (ราคา 990 บาทเตรียมไว้แล้ว) แล้ว deploy server ตามด้วยเว็บ
8. ทำชุด M

## 6. เรื่องที่รู้แล้วและยังอยู่

| ระดับ | เรื่อง |
|---|---|
| ต้องพิสูจน์ | หน้าเว็บ Facebook, YouTube Studio, Meta AI และแอป Shopee เปลี่ยนได้ตลอด ตัวจำลองพิสูจน์ได้แค่ลำดับการทำงาน ไม่ได้พิสูจน์ว่าปุ่มจริงอยู่ตรงนั้น |
| กลาง | ไฟล์ติดตั้งไม่มีลายเซ็นดิจิทัล |
| กลาง | การอัปเดตเชื่อ server ของ Triple School อย่างเดียว (https และ sha256 จาก server เดียวกัน) ถ้า server หรือที่เก็บไฟล์ถูกยึด คนร้ายส่งโปรแกรมปลอมได้ ควรเซ็นไฟล์อัปเดตด้วยกุญแจที่เจ้าของเก็บเองในรุ่นถัดไป |
| กลาง | ระหว่างที่ Chrome ของบัญชีเปิดอยู่ ผู้ใช้ Windows คนอื่นหรือโปรแกรมอื่นในเครื่องเดียวกันต่อเข้ามาดูได้ ไม่ควรติดตั้งบนเครื่องที่ใช้ร่วมกับคนที่ไม่ไว้ใจ เช่น VPS ที่มีหลายผู้ใช้ |
| กลาง | ต้องต่อเน็ตเพื่อตรวจสิทธิ์ ไม่มีช่วงผ่อนผันออฟไลน์ โทเคนอายุ 7 วัน และหนึ่งบัญชีใช้ได้ทีละเครื่อง |
| กลาง | ลูกค้าต้องมี Codex CLI และบัญชี ChatGPT ของตัวเอง |
| ต่ำ | YouTube: ถ้าขึ้นกล่องปฏิเสธก่อนหน้ารายละเอียดเปิด รอบถัดไปจะอัปใหม่ อาจเหลือแบบร่างส่วนตัวซ้ำ 1 รายการ ไม่ใช่คลิปสาธารณะซ้ำ |
| ต่ำ | กุญแจเปิดหน้าโปรแกรมใช้ได้จนกว่าจะเปิดโปรแกรมครั้งใหม่ โปรแกรมอื่นที่รันด้วยบัญชี Windows เดียวกันอ่านได้ เหมือนกับไฟล์อื่นของลูกค้า |
| ต่ำ | Codex รุ่นหน้าที่เปลี่ยนชื่อเครื่องมือ จะทำให้โปรแกรมหยุดเขียนบทและขอให้แจ้งทีมงาน ตั้งใจให้หยุดแทนที่จะเสี่ยง |
| ต่ำ | โปรแกรมไม่อ่านไฟล์ตั้งค่า Codex ของลูกค้า จึงใช้โมเดลเริ่มต้นของ Codex และถ้าลูกค้าตั้งให้เก็บการล็อกอินไว้ที่อื่น อาจต้องล็อกอินใหม่ |
| ต่ำ | ผลของ Shopee Video อ่านกลับจากแอปไม่ได้ ถ้าไม่แน่ใจลูกค้าต้องกดยืนยันเอง |
| ต่ำ | ฐานข้อมูลเปล่ารัน migration เก่า 005, 016, 020, 021, 045 ไม่ผ่าน เป็นของเดิม ไม่กระทบฐานข้อมูลจริง |
| ต่ำ | การทดสอบรอบก่อนทิ้งไฟล์บันทึกเล็ก ๆ 53 ไฟล์ใน `%TEMP%\triplebot-adb-15037` ที่ใช้ร่วมกับ Triple Bot ไม่ได้ลบเพราะบางไฟล์อาจเป็นของ Triple Bot |
