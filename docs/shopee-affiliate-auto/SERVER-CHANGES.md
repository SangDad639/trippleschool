# Shopee Affiliate Auto: สิ่งที่แก้ใน server และเว็บ

สถานะ 29 ธ.ค. 2026: รวมหน้าเว็บและ API เข้ากับฐาน `origin/main` ในสาขา `codex/shopee-sale-local` หน้าเว็บตั้งเป็น **COMING SOON** และพร้อมทดสอบในสภาพแวดล้อมก่อนขาย
งานภาพส่งต่อใน [GPT-HANDOFF.md](GPT-HANDOFF.md)
slug คือ `shopee-affiliate-auto`

## ค่าขายที่เจ้าของเลือก (27 ธ.ค. 2026: เหมือน Thaimart ทุกข้อ)

| เรื่อง | ค่า | อยู่ที่ไหน |
|---|---|---|
| ราคา | 990 บาท ซื้อขาด ไม่มีราคาลด | `sql/093_shopee_affiliate_program.sql` เป็นร่างที่ยังไม่เปิดขาย |
| อนุมัติสลิป | อัตโนมัติ | แถวเดียวกัน |
| สมาชิกรายปี | ใช้ได้โดยไม่ต้องซื้อเพิ่ม เมื่อเปิดขาย | `mvstudioEdition` ใน `mvstudioAccess.ts` |
| ลายเซ็นดิจิทัล | ไม่ซื้อ | ลูกค้าอาจเจอคำเตือนของ Windows |
| นโยบายความเป็นส่วนตัว | ไม่ทำหน้าแยก | Thaimart และเว็บก็ไม่มีหน้านี้ |
| สิทธิ์แจกจ่ายโปรแกรมของผู้อื่น | ไม่รอที่ปรึกษากฎหมาย | ใบอนุญาตและที่มาแนบไปกับโปรแกรมแล้ว (`docs/THIRD-PARTY.md`) |

## หลัง deploy ใครเห็นอะไร

| | คนทั่วไปและสมาชิก | แอดมิน |
|---|---|---|
| หน้าแรก หน้ารวมโปรแกรม ค้นหา | เห็นพร้อมป้าย COMING SOON | เหมือนกัน |
| ช่องใหญ่ในหัวข้อ "โปรแกรมใหม่" ของหน้าแรก | Shopee Affiliate Auto แทน Thaimart ซึ่งย้ายไปช่องเล็ก (Thaimart ยังมีแบนเนอร์บนสุดของหน้าแรก) และ Triple Idol หลุดจาก 5 อันดับ | เหมือนกัน |
| `/programs/shopee-affiliate-auto` | หน้า COMING SOON ไม่มีราคา ปุ่มซื้อ หรือดาวน์โหลด | เหมือนกัน และมีแถบดาวน์โหลดกับจัดการคลิป |
| ล็อกอินในโปรแกรม | ล็อกอินได้ แต่ได้สิทธิ์ `free` รวมถึงสมาชิกรายปี | ได้สิทธิ์ `full` |
| ดาวน์โหลด อัปเดต | 403 | ได้ เมื่อปล่อยรุ่นแล้ว |
| สั่งซื้อ | 404 แม้มีแถวใน `courses` | 404 |
| คลิปสอนของโปรแกรม | ได้รายการว่าง | เห็น จัดการที่ `/admin/programs?slug=shopee-affiliate-auto` |

ตัวล็อกจริงอยู่ที่ server คือ `COMING_SOON_PROGRAMS` ใน `server/src/services/mvstudioAccess.ts`
ส่วน `comingSoon: true` ในเว็บเปลี่ยนแค่หน้าจอ ถ้าอยากซ่อนทั้งโปรแกรมอีกครั้ง ให้เพิ่ม `hidden: true` ในรายการเดียวกัน

## ไฟล์ที่แก้และเหตุผล

### Server (`server/`)

| ไฟล์ | แก้อะไร |
|---|---|
| `src/services/mvstudioAccess.ts` | `COMING_SOON_PROGRAMS`, `isComingSoon` และกติกาสิทธิ์: ยังไม่เปิดขาย = แอดมินเท่านั้น |
| `src/services/autoMotionPost.ts` | รู้จัก slug ใหม่และปิดข้อมูลขายช่วงเตรียมเปิดตัว |
| `src/services/adminProductApproval.ts` | แอดมินอนุมัติสิทธิ์ซื้อของโปรแกรมที่ยังไม่เปิดขายไม่ได้ |
| `src/services/templateCatalog/catalog.ts` | แก้คำอธิบายเรื่องสิทธิ์อ่านคลังแนวคลิป ไม่ได้แก้การทำงาน |
| `src/routes/motionAuth.ts`, `motionAuthHandlers.ts` | API ล็อกอินของโปรแกรม `/api/programs/shopee-affiliate-auto/auth/*` ใช้โค้ดเดียวกับ Thaimart |
| `src/routes/programs.ts` | `/product`, `/download`, `/version` ของ slug นี้ · ลูกค้าใหม่ได้ไฟล์ติดตั้ง `.exe` ส่วนการอัปเดตในโปรแกรมได้ `.zip` · **แก้บั๊ก:** `/:slug/videos` เคยเปิดคลิปของโปรแกรมที่ยังไม่เปิดขายให้ทุกคนดู |
| `src/routes/mvstudioFeedback.ts` | แยกคิวแจ้งปัญหาและการปล่อยรุ่นของ Shopee · ก่อนปล่อยรุ่นตรวจ `.zip` และ `.exe` ว่าชื่อ, sha256 และขนาดตรงกับไฟล์ที่อัปโหลด |
| `src/routes/enrollments.ts` | รับออเดอร์ไม่ได้ถ้ายังไม่เปิดขาย ไม่มีไฟล์ติดตั้ง หรือไม่แนบสลิป (กติกาเดิมของ Thaimart ใช้ร่วมกัน ข้อความของ Thaimart เหมือนเดิม) |
| `src/migrations/sql/092_*.sql`, `093_*.sql` | ดูหัวข้อ Migration |
| `src/migrations/launch/094_shopee_affiliate_launch.sql` | เปิดขาย ระบบไม่รันเอง ต้องย้ายไป `sql/` ในวันเปิดขาย |
| `src/migrations/rollback/092_*.sql`, `093_*.sql` | สคริปต์ย้อนและคืนข้อมูล ระบบไม่รันเอง |
| `src/routes/__tests__/shopeeAuto.test.ts`, `src/migrations/__tests__/shopeeMigration.test.ts` | ทดสอบ API, migration และสิทธิ์ด้วยฐานข้อมูลจำลอง |
| `package.json` | คำสั่ง `test:shopee` |

### เว็บ

| ไฟล์ | แก้อะไร |
|---|---|
| `src/components/programs/programsData.ts` | รายการ Shopee ที่เป็น COMING SOON, ช่อง `hidden` และ `VISIBLE_PROGRAMS` |
| `src/pages/Storefront.tsx`, `src/pages/Programs.tsx` | ใช้ `VISIBLE_PROGRAMS` ทั้งรายการ จำนวน และผลค้นหา · คำโปรยหน้าแรก |
| `src/components/browse/NewestMosaic.tsx` | การ์ดใหญ่ตั้งข้อความปุ่มเองได้ โปรแกรมที่ยังไม่เปิดตัวใช้ "ดูว่าโปรแกรมทำอะไรได้" |
| `src/pages/ProgramDetail.tsx` | เปิดหน้าของ Shopee · โปรแกรมที่ตั้ง `hidden` คนทั่วไปเห็น "ไม่พบโปรแกรม" |
| `src/pages/AdminPrograms.tsx` | ป้าย "ซ่อนอยู่" |
| `src/pages/ShopeeAffiliateAutoLanding.tsx` | หน้าโปรแกรม แสดง COMING SOON จนกว่าจะเอา `comingSoon` ออก |
| `src/components/programs/ShopeeAffiliateAuto{Demos,Offer}.tsx`, `shopeeAffiliateAutoContent.ts` | ตัวอย่าง ส่วนซื้อ/ดาวน์โหลด และข้อความ ไม่มีราคาในโค้ด ราคามาจาก server เท่านั้น |
| `src/components/mvstudio/MvStudioPurchaseProvider.tsx`, `src/lib/api.ts` | ให้หน้าต่างซื้อและปุ่มดาวน์โหลดเดิมรู้จัก slug นี้ |
| `public/programs/shopee-affiliate-auto/*.svg` | ภาพวาดใหม่ 5 ภาพ |

ตรวจเส้นทางลูกค้าด้วย `python scripts/verify-shopee-sale.py` จากราก repo หลัง `npm run build:check` ใช้ Chrome และ Python Playwright ชุดทดสอบจำลอง API และการเปิดขายภายในเบราว์เซอร์เท่านั้น ทั้งการซื้อและไฟล์ดาวน์โหลดใช้ข้อมูลทดสอบ

### คลังแนวคลิป

`tools/template-center/library/shopee/` มีร่าง 8 แบบกับ `library.json` และมีวิธีใช้ใน `tools/template-center/AGENT.md`
ยังเผยแพร่ไม่ได้ เพราะยังไม่มีภาพตัวอย่าง เจ้าของให้ GPT ทำภาพ ([GPT-HANDOFF.md](GPT-HANDOFF.md))

## Migration 092 และ 093

- **093** เพิ่มแถวสินค้า 990 บาทใน `courses` แบบ `is_active = false` ถ้ามีแถวอยู่แล้วจะไม่แก้อะไร
- **092** ขยาย `mvstudio_feedback.product` จาก 16 เป็น 32 ตัวอักษร และเพิ่มค่า `shopee-affiliate-auto` ไม่แก้แถวเดิม ไม่สร้างสินค้า
- **server รัน migration เองตอนเริ่มทำงาน** ดังนั้นแค่ deploy branch นี้ ทั้ง 092 และ 093 ก็ลงฐานข้อมูลจริงทันที (ปิดได้ด้วย `RUN_MIGRATIONS=false`)
- ทดสอบในฐานข้อมูลจำลอง: รันครบทุกไฟล์, รันซ้ำไม่มีอะไรค้าง, ย้อน, รันใหม่ และคืนข้อมูล ผ่านทั้งหมด
- ฐานข้อมูลเปล่าจริง ๆ รันไม่ผ่านที่ migration เก่า 005, 016, 020, 021, 045 เป็นปัญหาเดิม ไม่เกี่ยวกับงานนี้ ชุดทดสอบจึงเริ่มจากตารางพื้นฐาน

### ย้อนกลับ

ปกติย้อนเฉพาะโค้ดก็พอ โค้ดเก่าใช้กับตารางที่ขยายแล้วได้

ถ้าต้องย้อนฐานข้อมูลด้วย ให้ทำตามลำดับนี้

1. สำรองฐานข้อมูล
2. deploy โค้ดที่ไม่มีไฟล์ 092 ก่อน ไม่อย่างนั้น server จะรัน 092 ซ้ำตอนเริ่มทำงาน
3. รัน `server/src/migrations/rollback/092_shopee_affiliate_feedback.down.sql` รายงานของ Shopee ย้ายไปอยู่ใน `mvstudio_feedback_092_archive` ไม่ถูกลบทิ้ง
4. ถ้ากลับมาใช้ 092 อีกครั้ง ให้รัน `092_shopee_affiliate_feedback.restore.sql` เพื่อคืนรายงาน

ย้อน 093 ด้วย `093_shopee_affiliate_program.down.sql` ลบเฉพาะร่างที่ยังไม่เปิดขายและไม่มีคนซื้อ

## ขั้นตอนวันเปิดขาย

**ทุกข้อต้องให้เจ้าของอนุมัติก่อน** และทำตามลำดับ

1. **deploy branch นี้แบบ COMING SOON** 092 และ 093 จะรันเอง จากนั้นเช็กว่าคนทั่วไปยังซื้อและดาวน์โหลดไม่ได้
2. **ทดสอบจริงให้ครบ** แล้วปล่อยไฟล์โปรแกรม ในโฟลเดอร์โปรแกรม: `python tools/package.py --channel final` แล้ว `railway run --service be py publish.py --go` (หรือมี `publish.local.env` แล้วใช้ `python publish.py --go`) แล้วกดปุ่ม 🚀 ในอีเมล
   ทำก่อนเปิดขายได้ มีแค่แอดมินที่ดาวน์โหลดได้ ให้แอดมินลองติดตั้งจากปุ่มในเว็บจริงหนึ่งรอบ
3. **ย้าย `server/src/migrations/launch/094_shopee_affiliate_launch.sql` ไปไว้ใน `sql/`** ถ้าเลข 094 ถูกใช้แล้วให้ใช้เลขว่างถัดไป
   **เช็กในฐานข้อมูลก่อน deploy** ว่ามีแถวสินค้าและราคายังเป็น 990 ถ้าไม่ตรงให้แก้ตัวเลขในไฟล์ก่อน ถ้า deploy ไปทั้งที่ไม่ตรง สินค้าจะไม่เปิดขายแต่ระบบจำว่ารันแล้ว ต้องสร้างไฟล์เลขใหม่
4. **ลบ slug ออกจาก `COMING_SOON_PROGRAMS`** ใน `server/src/services/mvstudioAccess.ts` ข้อ 3 กับ 4 ต้องทำพร้อมกัน
5. **แก้ข้อทดสอบที่ยืนยันว่า "ยังไม่เปิดขาย"** ใน `shopeeAuto.test.ts` ให้ตรงกับสถานะใหม่ อย่าลบทิ้ง ได้แก่ sign-in, not on sale, release, catalog, videos, grant, installer และบรรทัด `assert.deepEqual([...COMING_SOON_PROGRAMS], [SHOPEE])`
   ใช้ข้อ "launch rehearsal" เป็นแบบได้ ข้อนั้นจำลองสถานะหลังเปิดขายไว้แล้ว
   ใน `shopeeMigration.test.ts` แถวสินค้าจะเริ่มจากเปิดขาย ให้แก้ค่าที่คาดไว้ตามนั้น
6. **deploy server ก่อน** แล้วเช็กว่า `/api/programs/shopee-affiliate-auto/product` คืนราคา 990 และ `downloadReady: true`
7. **deploy เว็บทีหลัง** โดยลบ `comingSoon: true` ใน `programsData.ts`
8. **ลองซื้อจริงหนึ่งรายการ** ตั้งแต่แนบสลิป อนุมัติ ดาวน์โหลด จนล็อกอินในโปรแกรม

**ถ้าต้องหยุดขายด่วน:** ใส่ slug กลับใน `COMING_SOON_PROGRAMS` แล้ว deploy server การซื้อจะหยุด แต่คนที่ซื้อไปแล้วจะใช้โปรแกรมไม่ได้ด้วย
ถ้ามีคนซื้อแล้ว ให้ตั้ง `courses.is_active = false` แทน คนที่ซื้อแล้วยังใช้และอัปเดตในโปรแกรมได้ แต่ปุ่มดาวน์โหลดในเว็บจะหายไปจนกว่าจะเปิดขายอีกครั้ง

## เช็กลิสต์ก่อนเปิดขาย

### ยังขวางการเปิดขายอยู่

- [ ] โปรแกรมยังไม่มี `release-evidence.json` งาน 16 อย่างยังไม่มีบันทึกว่าเคยใช้กับบริการจริง: `connectSp`, `search`, `makeLink`, `phoneScan`, `phoneView`, `connectAi`, `connectFb`, `connectYt`, `creative`, `render`, `phoneDraft`, `publishPh`, `publishFb`, `publishYt`, `schedule`, `syncCatalog` สร้างรุ่นขายไม่ได้จนกว่าจะมีครบ หน้าขายพูดถึงงานพวกนี้ จึงห้ามเปิดขายก่อนทดสอบจริงครบ
- [x] เจ้าของเลือกราคาและตอบเรื่องสมาชิกรายปีแล้ว (27 ธ.ค. 2026)
- [ ] ปล่อยรุ่น `final` ที่มีไฟล์ติดตั้ง และลองติดตั้งบนเครื่องที่ไม่เคยลงโปรแกรม

### ต้องตรวจกับของจริง

- [ ] ล็อกอินด้วยรหัสผ่านและ Google จากโปรแกรมที่ติดตั้งแล้ว
- [ ] อัปโหลดไฟล์ขึ้นที่เก็บจริง อีเมลปล่อยรุ่น และการอัปเดตจากรุ่นเก่าไปรุ่นใหม่
- [ ] ส่งแจ้งปัญหาจากโปรแกรม แล้วเข้าคิว Shopee
- [ ] อ่านหน้าขายซ้ำเทียบกับรุ่นที่จะขาย โดยเฉพาะรายการสิ่งที่ต้องมี เช่น Codex CLI
- [ ] ทำภาพตัวอย่างและเผยแพร่แนวคลิป 8 แบบ ต้องมีบัญชีใน `TEMPLATE_CENTER_PUBLISHERS`
- [ ] เพิ่มคลิปสอนที่ `/admin/programs?slug=shopee-affiliate-auto`

### เรื่องที่ควรรู้

- ไฟล์ติดตั้งยังไม่ได้เซ็นดิจิทัล Windows SmartScreen อาจเตือนลูกค้า
- โปรแกรมต้องต่อเน็ตเพื่อตรวจสิทธิ์ ไม่มีช่วงผ่อนผันตอนออฟไลน์ โทเคนมีอายุ 7 วัน
- หนึ่งบัญชีใช้ได้ทีละเครื่อง เครื่องที่ล็อกอินล่าสุดใช้ได้ เครื่องเก่าถูกออกจากระบบ
- `/version` และ `/download` ตรวจบัญชีและสิทธิ์ แต่ไม่ตรวจว่าเป็นเครื่องไหน เหมือนโปรแกรมอื่นที่มีอยู่
- `tc grant` ให้แค่สิทธิ์อ่านแนวคลิป ไม่ได้ให้สิทธิ์ใช้โปรแกรม
- ตัวติดตั้ง Shopee มาจาก setup ใน manifest ที่เผยแพร่แล้ว ระบบรายงานว่ายังไม่พร้อมเมื่อมีเฉพาะไฟล์อัปเดต ZIP

## ตรวจซ้ำเอง

ทุกคำสั่งใช้ฐานข้อมูลจำลองในหน่วยความจำ ไม่ต้องมี `.env`

```bash
cd server
npm run test:shopee        # 21
npm run test:mvstudio      # 82
npm run test:enrollments   # 15
npm run test:template-center   # 22
npm run test:template-studio   # 10
npx tsc --noEmit
cd .. && npm run build:check
```

ตัวเลขคือจำนวนข้อที่ผ่านเมื่อ 27 ธ.ค. 2026 ไม่มีข้อที่ตก
ห้ามใช้ `migrate:dev` หรือ `server:dev` เพื่อทดสอบ
