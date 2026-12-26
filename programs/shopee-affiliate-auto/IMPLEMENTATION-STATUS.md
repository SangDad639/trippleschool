# สถานะการพัฒนา

สถานะ: `TODO` · `IN_PROGRESS` · `IMPLEMENTED` (เขียนแล้ว) · `TESTED_OFFLINE` (ผ่าน test จำลอง) · `VERIFIED_REAL` (ลองกับบริการจริงแล้ว) · `BLOCKED` (รออนุญาต) · `UNPROVEN` (ยังไม่มีหลักฐานกับของจริง)

**ยังไม่มีข้อใดเป็น `VERIFIED_REAL`** งานที่ต้องใช้บัญชี มือถือ หรือ server จริงเป็น `UNPROVEN` ทั้งหมด ชุดทดสอบจริงที่รออนุมัติอยู่ใน [RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md) ข้อ 3 อัปเดต 26 ธันวาคม 2569

ข้อที่ขึ้น `TESTED_OFFLINE · UNPROVEN` แปลว่าผ่านกับบริการจำลอง แต่ยังไม่เคยเห็นทำงานกับของจริง

## ระยะ 0–1 ตรวจระบบและแกนการทำงาน
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| เทียบ Thaimart 0.1.5 | TESTED_OFFLINE | FEATURE-PARITY.md |
| คลิปไฟล์เดียวใช้ได้ทั้ง 3 ช่องทาง (D1) | TESTED_OFFLINE | `test_pipeline` |
| พักเฉพาะเพจหรือช่องที่มีปัญหา (D3) | TESTED_OFFLINE | `test_facebook_publish`, `test_accounts` |
| จำกัดการลองใหม่ แล้วทำต่อจากขั้นเดิมได้ (D6) | TESTED_OFFLINE | `test_queue_rules.RetryLimitTests`, `test_queue_recovery.StoppedJobTests` |
| "รอตรวจสอบ" เมื่อไม่แน่ใจว่าโพสต์ขึ้น (D7) | TESTED_OFFLINE | `test_queue_rules.UnclearPostTests`, `test_queue_recovery`, `test_queue_changes` |
| รอ Chrome หรือมือถือว่างไม่นับเป็นล้มเหลว (D17) | TESTED_OFFLINE | `test_queue_rules.RetryLimitTests` |
| อินเทอร์เน็ตหลุด รอแล้วทำต่อเอง | TESTED_OFFLINE | `test_scenarios.PartOfItFailsTests` |
| ดิสก์เต็ม ไฟดับ ไม่ทำงานซ้ำ | TESTED_OFFLINE | `test_queue_recovery.FullDiskTests`, `test_scenarios.PowerCutTests` |
| ฐานข้อมูลไม่โตไม่จำกัด (D19) | TESTED_OFFLINE | `test_queue_rules.StateSizeTests` |

## ระยะ 2 บัญชี
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| หลายบัญชี ตรวจสุขภาพ หลุดแล้วพักเฉพาะบัญชี | TESTED_OFFLINE · UNPROVEN | `test_accounts`, `test_shared_logins` |
| เพจจำนวนมาก ค้นหา อัปเดตรายชื่อ (D21) | TESTED_OFFLINE · UNPROVEN | `test_facebook_site.ManyPagesTests` |
| ช่อง YouTube หลายช่อง | TESTED_OFFLINE · UNPROVEN | `test_youtube_site.ChannelMenuTests` |
| ลบบัญชีที่งานยังใช้อยู่ไม่ได้ (D22) | TESTED_OFFLINE | `test_queue_rules.AccountInUseTests` |

## ระยะ 3 สินค้า
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| กฎราคา ค่าคอม ยอดขาย คะแนน สต็อก หมวด การเรียง | TESTED_OFFLINE · UNPROVEN | `test_product_rules`, `test_ui_products` |
| บัญชีดำสินค้าและร้าน | TESTED_OFFLINE | `test_product_lists` |
| วางลิงก์สินค้าเอง | TESTED_OFFLINE · UNPROVEN | `test_product_links` |
| ห้ามซ้ำต่อชุดและต่อปลายทาง | TESTED_OFFLINE | `test_product_history` |
| ลิงก์ Affiliate ต้องเปิดไปถึงสินค้าเดียวกันก่อนใช้ | TESTED_OFFLINE · UNPROVEN | `test_product_links.ProofTests` |
| ชื่อหมวดจาก Shopee | IMPLEMENTED | รู้ชื่อเพียง 2 หมวด ที่เหลือแสดงเป็นเลขหมวดกับตัวอย่างสินค้า |

## ระยะ 4–5 บท แนวคลิป และวิดีโอ
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| บท แคปชัน แฮชแท็ก และแก้เองได้ | TESTED_OFFLINE · UNPROVEN | `test_creative` |
| เทมเพลตส่วนตัว สร้าง แก้ คัดลอก นำเข้า ส่งออก | TESTED_OFFLINE | `test_personal_templates` |
| แนวคลิปจากคลังกลาง | TESTED_OFFLINE · UNPROVEN | `test_template_center`, `test_template_flow` |
| Codex หายหรือยังไม่ล็อกอิน บอกตรงจุด (D15) | TESTED_OFFLINE | `test_setup_page.CodexTests` |
| คลิป 10/20/30 วินาที ตรวจไฟล์ และแปลงไฟล์ | TESTED_OFFLINE · UNPROVEN | `test_render`, `test_pipeline.CodecTests` |
| FFmpeg มากับโปรแกรม (D20) | TESTED_OFFLINE | `test_install.BundledFfmpegTests` |

## ระยะ 6 โพสต์
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| Facebook Reels และคอมเมนต์ลิงก์ (D4, D5) | TESTED_OFFLINE · UNPROVEN | `test_facebook_publish`, `test_facebook_site` |
| YouTube Shorts และคอมเมนต์ | TESTED_OFFLINE · UNPROVEN | `test_youtube_publish`, `test_youtube_site` |
| เปลี่ยนเพจแล้วไม่ส่งไปเพจเดิม | TESTED_OFFLINE | `test_queue_recovery.ChangedDestinationTests`, `test_queue_changes.DeletedSetTests`, `test_safety.EditTests` |

## ระยะ 7 Android และ Shopee Video
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| สแกนเบื้องหลัง ถอดแล้วเสียบกลับทำต่อเอง (D8) | TESTED_OFFLINE · UNPROVEN | `test_phone_recovery`, `test_phone_watch` |
| ส่งคลิป แคปชันไทย ปักสินค้า โพสต์ แบบร่าง (D9, D10) | TESTED_OFFLINE · UNPROVEN | `test_phone_publish`, `test_phone_care` |
| ใช้มือถือร่วมกับ Triple Bot | TESTED_OFFLINE · UNPROVEN | `test_phone_locks`, `test_phone_recovery.SharedPhoneTests` |

## ระยะ 8 ตารางเวลาและ Auto Agent
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| 30 งานต่อวัน เว้นระยะ เพดานต่อบัญชี วันในสัปดาห์ | TESTED_OFFLINE | `test_scenarios.ThirtyADayTests`, `test_queue_rules` |
| งานเลยเวลา ข้ามหรือเก็บไว้ให้เลือก | TESTED_OFFLINE | `test_queue_rules.LateWorkTests` |
| เลื่อนเวลา แก้แคปชัน พัก ข้าม (D11–D13, D18) | TESTED_OFFLINE | `test_queue`, `test_ui_pages.QueueChangeTests` |
| Auto Agent วางเวลาเอง | TESTED_OFFLINE · UNPROVEN | `test_agent_plan` |

## ระยะ 9 หน้าจอ
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| เริ่มต้นใช้งาน, Dashboard, ประวัติ, คลังวิดีโอ, ตั้งค่า, คู่มือ | TESTED_OFFLINE | `test_ui_pages`, `test_setup_page`, `test_history_page`, `test_clip_store` |
| บัญชี มือถือ สินค้า เทมเพลต Flow คิว | TESTED_OFFLINE | `test_ui_rows`, `test_ui_phones`, `test_ui_products`, `test_personal_templates` |
| วิดีโอไม่หยุดเมื่อหน้าจอรีเฟรช (D14) | TESTED_OFFLINE | `test_ui_pages` |

## ระยะ 10 สิทธิ์ Server เว็บไซต์
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| Server, หน้า COMING SOON, migration 091 และ 092 พร้อมทางย้อน | TESTED_OFFLINE | branch `feat/shopee-auto-server` · `docs/shopee-affiliate-auto/SERVER-CHANGES.md` |
| ล็อกอินจริง, ดาวน์โหลดจริง, ซื้อจริง | BLOCKED | รออนุมัติ deploy |
| ราคา | TESTED_OFFLINE | 990 บาทตาม Thaimart เจ้าของเลือก 27 ธันวาคม 2569 (migration 092) |
| ภาพแนวคลิป 8 แบบ | BLOCKED | รอ GPT ทำภาพและเจ้าของเลือก |
| เปิดขาย | BLOCKED | รอทดสอบจริงและเจ้าของสั่งเปิด |

## ระยะ 11 ติดตั้ง อัปเดต ความปลอดภัย
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| ตัวติดตั้ง `.exe` และตัวถอน | TESTED_OFFLINE | `test_install` รวมการติดตั้งจริงในโฟลเดอร์ไทยมีช่องว่างบนเครื่องพัฒนา |
| เครื่องสะอาด, Windows 10, ชื่อผู้ใช้ Windows เป็นไทย | UNPROVEN | ยังไม่มีเครื่องให้ลอง |
| อัปเดต ย้อนเมื่อพลาด | TESTED_OFFLINE · UNPROVEN | `test_updater`, `test_update_api` |
| หน้าโปรแกรมเปิดได้จากไอคอนเท่านั้น และห้ามส่งข้อมูลไปเว็บอื่น | TESTED_OFFLINE | `test_page_key` |
| AI ไม่มีเครื่องมือเปิดไฟล์หรือสั่งงาน ข้อความที่โพสต์ห้ามมีลิงก์หรือรหัส | TESTED_OFFLINE · UNPROVEN | `test_ai_limits` และการตรวจ Codex 0.180.0 กับ AI server ปลอมในเครื่อง |
| ไม่มีความลับในชุดขาย | TESTED_OFFLINE | `test_package`, `tools/release_checks.py` |
| ลายเซ็นดิจิทัล | BLOCKED | ต้องซื้อใบรับรอง |

## ระยะ 12 QA และปล่อยรุ่น
| งาน | สถานะ | หลักฐาน |
|---|---|---|
| 25 สถานการณ์ | TESTED_OFFLINE | RELEASE-CHECKLIST.md ข้อ 2 |
| สร้างรุ่น Release Candidate ในเครื่อง | TESTED_OFFLINE | TEST-REPORT.md |
| สร้างรุ่นขาย (`final`) | BLOCKED | ต้องมีหลักฐานจริงครบ 16 งาน และ commit ก่อน |
