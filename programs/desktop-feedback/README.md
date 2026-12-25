# MV Studio feedback ต้นฉบับ

ชุดนี้คัดลอก HTML, CSS และ JavaScript ของปุ่มแจ้งปัญหาจากส่วนท้าย programs/mv-studio/ui/index.html โดยไม่แก้เนื้อหา รวมถึงคัดลอก tools/feedback.py กับ tools/statusio.py ทั้งไฟล์โดยไม่แก้ไข ตรวจเทียบกับต้นทางด้วย test_original_source_is_copied_without_changes และเก็บ SHA-256 ใน ORIGINAL.json

ไฟล์ JavaScript ต้นฉบับอยู่ใน assets/feedback-original.js และถูกวางทั้งก้อนไว้ใน assets/feedback.js ระหว่างเครื่องหมาย BEGIN/END UNMODIFIED MV STUDIO

ส่วนเชื่อมเฉพาะโปรแกรมอยู่คนละไฟล์ ได้แก่ feedback_service.py, feedback_host.py และ feedback_cli.py ส่วนเชื่อมนี้กำหนดบัญชี โฟลเดอร์ข้อมูล HTTP endpoint และโทเค็น โดยใช้คลาส Chat การเก็บประวัติ การ claim/ack รายงาน และ CLI ของ MV Studio ตัวเดิม ไม่สร้างเอนจินตอบแชทใหม่

ตัวรับใช้ tools/watch.py ของ MV Studio ทั้งไฟล์และฟังก์ชันอ่าน .listener จาก start.py ต้นทาง โดยแต่ละบัญชีใช้โฟลเดอร์ของตนเอง AI เรียก feedback_cli.py watch เพื่อรอข้อความ จากนั้นใช้ feedback_cli.py reply/report/ack ซึ่งเรียก main() ต้นฉบับของ MV Studio ทีมงานจะได้รับรายงานเมื่อผู้ใช้กดส่งเอง

กำหนด name และ offline ใน data-config ของ .desktop-feedback เพื่อปรับชื่อโปรแกรมและคำแนะนำ ตั้งค่า `"offline":false` เพื่อปิดกล่องคำแนะนำและคงสถานะ AI ที่หัวแชทไว้

ประวัติใช้ feedback/<account hash>/chat.jsonl ตาม MV Studio และรูปอยู่ใน library/uploads ภายใต้โฟลเดอร์ข้อมูลของแต่ละโปรแกรม ข้อมูล SQLite ที่เคยสร้างจากการดัดแปลงรอบก่อนจะไม่ถูกนำมาใช้และไม่ถูกลบ

ใช้ python programs/desktop-feedback/sync.py programs/<program> เพื่อคัดลอกชุดนี้ไปยังโปรแกรมอื่น โดยต้องต่อ host adapter ให้เข้ากับโปรแกรมนั้นก่อน ตอนนี้ติดตั้งใน Thaimart ส่วน MV Studio ต้นทางไม่ได้ถูกแก้ไข
