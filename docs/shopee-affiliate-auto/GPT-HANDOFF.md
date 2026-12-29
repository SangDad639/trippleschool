# ส่งต่องานให้ GPT: ภาพของ Shopee Affiliate Auto

> **สถานะล่าสุด 29 ธ.ค. 2026** เจ้าของขอให้ใช้ภาพจากเทมเพลตของโปรแกรม หน้า Home และหน้าขายรุ่น 1.0.2 ในเครื่องใช้ภาพจาก `catalog.json` แล้ว ตรวจภาพทั้ง 8 แบบด้วย `scripts/verify-shopee-sale.py` หลัง build เว็บ ข้อเสนอภาพโคมไฟ 12 ภาพและชื่อไฟล์ด้านล่างเป็นแผนเก่า เก็บไว้อ้างอิงเท่านั้น เว็บยังอยู่ในสถานะ Coming Soon

อัปเดต 27 ธ.ค. 2026 สถานะโปรแกรม: Release Candidate 1.0.0 หน้าเว็บเป็น **COMING SOON** ยังไม่ deploy ยังไม่เปิดขาย

งานของคุณคือทำภาพ 12 ภาพ ให้เจ้าของดูก่อน แล้วค่อยใส่ลงเว็บและโปรแกรม

## พื้นที่ทำงาน

| ส่วน | โฟลเดอร์ | branch |
|---|---|---|
| เว็บและ server | `D:\Github\content-scheduler-extension\shopee-auto-server` | `feat/shopee-auto-server` |
| โปรแกรม | `D:\Github\content-scheduler-extension\trippleschool\programs\shopee-affiliate-auto` | `feat/shopee-affiliate-auto` |
| ภาพร่าง (นอก git) | `D:\Github\content-scheduler-extension\shopee-image-drafts` | ไม่มี |

อ่าน `AGENTS.md` และ `CLAUDE-HANDOFF.md` ของโปรแกรม กับ [SERVER-CHANGES.md](SERVER-CHANGES.md) ก่อนแก้โค้ด
โฟลเดอร์ `trippleschool` มีงานอื่นที่ยังไม่ commit ปนอยู่ ให้ `git add` เฉพาะ `programs/shopee-affiliate-auto`

## ห้ามทำจนกว่าเจ้าของจะสั่ง

- deploy, merge เข้า `main`, รัน migration หรือใช้ `server/.env` (ชี้ฐานข้อมูลจริง)
- ลบ `comingSoon: true`, ลบ slug จาก `COMING_SOON_PROGRAMS` หรือย้ายไฟล์ใน `migrations/launch/`
- โพสต์ สร้างลิงก์ สร้างคลิป หรือใช้บัญชีจริงใด ๆ
- เผยแพร่แนวคลิปด้วย `tc publish`

## ขั้นที่ 1: ทำภาพร่างให้เจ้าของดู

บันทึก 12 ภาพใน `shopee-image-drafts` แล้วส่งให้เจ้าของเลือก **หยุดรอคำตอบ** ก่อนทำขั้นที่ 2
ทำ `cover` กับ `scene-1` ก่อน ถ้าเจ้าของชอบโทน ค่อยทำที่เหลือให้เข้าชุดกัน

### กฎของทุกภาพ

- ภาพเหมือนถ่ายจริง ไม่มีตัวอักษร ตัวเลข ราคา ป้าย ลายน้ำ หรือโลโก้ใด ๆ รวมถึงโลโก้ Shopee, Meta, Facebook และ YouTube
- คนในภาพเป็นคนไทยวัยผู้ใหญ่ที่แต่งขึ้น ไม่เหมือนคนดัง แต่งตัวสุภาพ มือและนิ้วถูกต้อง
- **สินค้าชิ้นเดียวกันทุกภาพ:** `a small cream-white metal desk lamp with a cone-shaped shade, a slim jointed arm, one terracotta-orange round joint and a round base, unbranded`
  ทำภาพโคมไฟเดี่ยว ๆ หนึ่งภาพก่อน แล้วใช้เป็นภาพอ้างอิงของทุกภาพ
- โทนหน้าเว็บคือน้ำตาลเข้ม `#191310` กับส้ม `#ff9a1f` ภาพชุดเว็บให้เป็นแสงอุ่นตอนเย็น ส่วนภาพแนวคลิปใช้แสงตามแนวนั้น
- ไฟล์ JPEG แบบ sRGB ไม่เกิน 400 KB ต่อภาพ

### ภาพหน้าเว็บ 4 ภาพ

| ไฟล์ | ขนาด | ใช้ที่ไหน | เว้นที่ตรงไหน |
|---|---|---|---|
| `cover.jpg` | 1600×900 | การ์ดหน้าแรกและหน้ารวมโปรแกรม | มุมซ้ายบนมีป้าย COMING SOON ทับ ส่วนล่าง 40% มีชื่อโปรแกรมทับ ของสำคัญอยู่กลางค่อนบนไปทางขวา |
| `scene-1.jpg` | 1080×1920 | คลิปตัวอย่าง ช่วงที่ 1 | ส่วนล่าง 35% มีบทพูดทับ |
| `scene-2.jpg` | 1080×1920 | ช่วงที่ 2 | เหมือนกัน |
| `scene-3.jpg` | 1080×1920 | ช่วงที่ 3 | เหมือนกัน |

ทั้ง 3 ฉากเป็นห้องเดียวกัน โต๊ะตัวเดียวกัน เรียงเป็นเรื่องเดียว

- **cover** `Photorealistic wide shot, dark warm brown room at dusk. A smartphone stands upright right of centre; its screen shows a vertical video frame of the desk lamp glowing on a wooden desk with books. The real lamp stands softly blurred behind it. Orange rim light, deep shadows on the left and at the bottom, generous empty dark space. No text, no logos, no interface icons.`
- **scene-1** บท: "มุมอ่านหนังสือที่บ้านมืดไปหน่อย เลยลองหาโคมไฟตั้งโต๊ะมาวางสักตัว"
  `Photorealistic vertical smartphone shot of a home reading corner at dusk, wooden desk, stack of books, the desk lamp switched off, window with fading blue-orange light, dim room. Subject in the upper two thirds, darker empty desk in the lower third. No text.`
- **scene-2** บท: "ตัวนี้หมุนปรับความสว่างได้ที่หัวโคม แสงออกโทนอุ่น"
  `Photorealistic vertical close-up in the same room, an adult Thai hand turning the small dial on the lamp head, warm light just coming on, soft glow on the fingers. Subject in the upper two thirds. No text.`
- **scene-3** บท: "ใครกำลังจัดโต๊ะอยู่ ลองดูขนาดกับรายละเอียดที่หน้าร้านก่อนได้เลย"
  `Photorealistic vertical shot of the same desk at night, the lamp lit over an open book with blank-looking blurred pages and a plain ceramic mug, cosy warm light. Subject in the upper two thirds. No text.`

### ภาพแนวคลิป 8 ภาพ

ขนาด 1080×1920 ทุกภาพ โปรแกรมครอปบางจุดเป็นสี่เหลี่ยมจัตุรัสกลางภาพ จึงให้หน้าคนและโคมไฟอยู่ในช่วงกลาง
ต่อท้ายทุก prompt ด้วย `Photorealistic vertical 9:16 video still, same unbranded desk lamp, no text, no price tags, no logos.`

| ไฟล์ | แนว | prompt |
|---|---|---|
| `style-authentic.jpg` | ใช้งานจริง | `Thai woman in her 30s at a lived-in home desk, adjusting the lamp while glancing at the camera, natural window light, handheld phone look.` |
| `style-review.jpg` | ถือสินค้า | `Thai man in his 30s, half body, holding the lamp at chest height close to the camera, looking into the lens, tidy room corner blurred behind, soft front light.` |
| `style-feature-demo.jpg` | เดโมสินค้า | `Bright pale tabletop, one pair of hands demonstrating the lamp's adjustable arm, no face visible, even light, soft shadow, nothing else on the table.` |
| `style-ugc-quick-review.jpg` | รีวิวตัดไว | `Front-camera selfie of a Thai woman in her 20s in her own room, excited expression, lamp held up beside her face, ordinary room light, casual clothes.` |
| `style-showroom-host.jpg` | พิธีกรหน้าร้าน | `Smiling Thai host in smart clothes inside a bright tidy home-goods showroom, presenting the lamp from a display shelf, other goods generic and out of focus, blank signs.` |
| `style-minimal.jpg` | มินิมอล | `Studio product shot, the lamp centred on a plain terracotta background, one soft directional light, thin shadow, wide empty space, no people, no hands, no props.` |
| `style-warehouse.jpg` | โกดัง | `Thai seller in plain work clothes in a clean warehouse aisle, taking the lamp from a shelf, rows of blank brown cardboard boxes on both sides, bright ceiling light.` |
| `style-product-curation.jpg` | คัดของน่าซื้อ | `Overhead three-quarter view of a wooden table with neatly arranged generic household items, a Thai woman picking up the lamp from the centre, lamp larger and brighter than everything else, warm light.` |

## ขั้นที่ 2: ใส่ภาพหลังเจ้าของเลือกแล้ว

### เว็บ (`shopee-auto-server`)

1. วาง 12 ไฟล์ใน `public/programs/shopee-affiliate-auto/` ลบ `cover.svg` และ `scene-1..3.svg` เก็บ `icon.svg` ไว้
2. `src/components/programs/programsData.ts`: `thumbnail` ของ `shopee-affiliate-auto` เป็น `cover.jpg`
3. `src/components/programs/shopeeAffiliateAutoContent.ts`: `clipParts` ใช้ `.jpg` และแก้ `alt` ที่เขียนว่า "ภาพวาด" ให้ตรงกับภาพใหม่ เพิ่ม `image` ให้ `clipStyles` แต่ละแบบ
4. `src/components/programs/ShopeeAffiliateAutoDemos.tsx`:
   - ข้อความ "ภาพประกอบเป็นภาพวาด" เปลี่ยนเป็น "ภาพประกอบสร้างด้วย AI"
   - `ClipStyles` แสดงภาพของแนวที่เลือกคู่กับคำอธิบาย ใส่ `width`, `height`, `loading="lazy"` และข้อความเดียวกันว่าภาพสร้างด้วย AI
   - ห้ามบอกว่าเป็นคลิปที่โปรแกรมทำ เพราะยังไม่ใช่
5. ดูหน้าจริงที่ความกว้าง 320, 390 และ 1440 ทั้งหน้าแรก `/programs` และ `/programs/shopee-affiliate-auto`
6. รัน `npm run build:check` แล้ว `cd server && npm run test:shopee`

### โปรแกรม (`shopee-affiliate-auto`)

ตอนนี้แนวคลิป 8 แบบในโปรแกรมยังใช้ภาพคริสต์มาสของ Thaimart อยู่ ต้องเปลี่ยนก่อนขาย

1. ย่อ 8 ภาพแนวคลิปให้ด้านยาวไม่เกิน 1024 แล้ววางเป็น `assets/style-<id>.jpg`
2. แก้ `preview` ใน `catalog.json` และรายการเดียวกันใน `design/mock.js`
3. ภาพ `assets/c0aee*.jpg` ลบได้เฉพาะไฟล์ที่ไม่มีใครเรียกแล้ว `test_template_center.py` ยังใช้ `c0aee3000020.jpg`
4. รัน `.venv\Scripts\python.exe tools\run_tests.py` แล้วเปิดดูด้วย `simulate.py`
5. สร้างไฟล์ติดตั้งใหม่ เพราะไฟล์ใน `dist/1.0.0-rc` ยังเป็นภาพเก่า

### คลังแนวคลิปบน server

ทำหลังเจ้าของอนุญาตเท่านั้น เพราะเขียนลงระบบจริง เจ้าของต้อง `tc login` เอง ขั้นตอนอยู่ใน `tools/template-center/AGENT.md` ใช้ร่างใน `tools/template-center/library/shopee/` และคง `previewKind` เป็น `reference` เพราะภาพไม่ได้มาจากคลิปที่โปรแกรมทำ

## ค่าขายที่เจ้าของเลือกแล้ว (ตาม Thaimart)

ไม่ต้องถามซ้ำ รายละเอียดอยู่ใน [SERVER-CHANGES.md](SERVER-CHANGES.md)

- 990 บาท ซื้อขาด ไม่มีราคาลด อนุมัติสลิปอัตโนมัติ
- สมาชิกรายปีใช้ได้โดยไม่ต้องซื้อเพิ่ม
- ไม่ซื้อลายเซ็นดิจิทัล และไม่รอที่ปรึกษากฎหมาย
- หน้า COMING SOON ไม่แสดงราคา

## สิ่งที่ยังขวางการขาย

ภาพเสร็จแล้วยังเปิดขายไม่ได้ โปรแกรมยังไม่เคยลองกับ Shopee, Facebook, YouTube, Meta AI, มือถือ หรือ server จริง ต้องทำชุดทดสอบ A–L ใน `RELEASE-CHECKLIST.md` ของโปรแกรมก่อน ทุกชุดต้องให้เจ้าของอนุญาต
