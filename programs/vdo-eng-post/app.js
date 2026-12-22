const $ = s => document.querySelector(s)
const offlineDemo=location.protocol==='file:'
const esc = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const names = {facebook:'Facebook',instagram:'Instagram',tiktok:'TikTok',youtube:'YouTube'}
const icons = {facebook:'f',instagram:'◎',tiktok:'♪',youtube:'▶'}
const postingPlatforms=['facebook','tiktok','youtube']
const deliveryStates={queued:'รอส่ง',uploading:'กำลังอัปโหลด',submitting:'กำลังส่งโพสต์',processing:'กำลังประมวลผล',posted:'โพสต์แล้ว',needs_login:'รอเข้าสู่ระบบ',failed:'ส่งไม่สำเร็จ',unknown:'ยังยืนยันไม่ได้',scheduled:'ตั้งเวลาแล้ว',cancelled:'ยกเลิกแล้ว'}
const labels = ['หน้าแรก','บัญชี','เวลาทำงาน','คอนเซปต์','Task','ผลลัพธ์']
const states = {queued:'รอผลิต',making:'กำลังผลิต',ready:'พร้อมโพสต์',sending:'กำลังโพสต์',pending:'รอยืนยันโพสต์',posted:'โพสต์สำเร็จ',failed:'ไม่สำเร็จ',partial:'สำเร็จบางส่วน',missed:'เลยเวลา',unknown:'ยังยืนยันโพสต์ไม่ได้',cancelled:'เปลี่ยนแผน'}
const days = ['จ.','อ.','พ.','พฤ.','ศ.','ส.','อา.']
const oldBase = 'เปิด 5 วินาทีแรกด้วยคำถาม พา “คุณ” ไปเจอเรื่องขำจากความเชื่อผิด ๆ หักมุมด้วยหลักฐานจริง สรุปสิ่งที่ทำได้ 1–2 ข้อ แล้วทิ้งคำถามชวนคุย'
const base = 'การ์ตูน Motion Graphic 2D แนวตั้ง 9:16 สีสด ตัวละครขยับตามจังหวะพูด ใช้ท่าทางและพร็อพเน้นคำสำคัญ สลับระยะภาพเพื่อเปลี่ยนจังหวะ ใส่ซับสั้นอ่านง่าย'
// Shared with motion_style.py. Keep the catalogue as plain JSON between these markers.
const motionArchive=/*LOOKS_START*/[
  {"name": "การ์ตูน 2D · ห้องสีมิ้นต์", "cover": "/toon-room.jpg", "text": "การ์ตูน 2D แนวตั้ง หุ่นกระดาษหน้าตรงเสื้อเหลืองกับชมพู ขายาว ผมเรียบ ตาเล็ก ฉากห้องนั่งเล่นมิ้นต์ โซฟา โคมติดผนัง ต้นไม้ ไม้อ่อน พื้นครีม สลับโต๊ะทำงาน กระดานสีขาวและฉากไล่สีเขียวเข้ม อุปกรณ์ใหญ่ลอยเหนือหัว สีอุ่นและเงาฟุ้ง ใช้ซับขาวขอบดำและป้ายสีชมพูบนการ์ดขาว"},
  {"name": "การ์ตูนกระดาษ · ตาม Ref", "cover": "/approved-paper.png", "text": "[PaperStage] การ์ตูนกระดาษแนวตั้ง 9:16 ให้ตัวละครผู้ใหญ่ลำตัวยาว แขนขาตรงเล็ก ข้อต่อกระดาษ หน้ากลมเอียงนิด สีผิวน้ำผึ้ง ตาคิ้วปากเส้นเล็ก เสื้อสีสดมีแถบคาดสีอ่อน ผมเป็นปื้นเข้ม ขอบบางและเงากระดาษนุ่ม ฉากหน้าตรงสีมิ้นต์ตัดไม้ส้ม โคมไฟคู่ พื้นครีม แสงกลางภาพขอบมืด เว้นพื้นที่ป้ายบน ไม่ใส่ตัวหนังสือในฉาก สลับห้องจริงกับช็อตอุปกรณ์เดี่ยวบนกระดาษกริดฟ้า และเวทีม่วงยิงสปอตไลต์ตอนเฉลยหลักฐาน จัดของให้สัมพันธ์มือและเคาน์เตอร์ ไม่บังหน้า เปิดด้วยพาดหัวสั้น ทุก beat ใส่ headline 2–5 คำเป็นชื่อฉาก ป้ายเขียวเข้มคำขาว คำเด้งสีเหลืองเอียงสั้น ซับขาวเน้นคำมิ้นต์ การ์ดหลักฐานกรมท่าวางด้านบน เปลี่ยนฉากตามเนื้อหาและตัดสลับมุมเมื่อเปลี่ยนวลี"},
  {"name": "การ์ตูนเล่าเรื่อง", "category": "ตัวละคร", "cover": "/previews/1.gif", "text": "ตัวละคร 2D เส้นหมึกกรมเข้ม รูปทรงกลม สีสดบนฉากพาสเทล เน้นการแสดงผ่านตาและคิ้ว ตัดใกล้เมื่อได้ยินประโยคสำคัญ"},
  {"name": "คำเด้งเต็มจอ", "category": "ตัวหนังสือ", "cover": "/previews/15.gif", "text": "[TypePop] คำสั้นขนาดใหญ่เด้งทีละวลี พื้นส้มแดงกับเส้นรัศมี ขาวสลับคำเน้นสีดำ ไม่มีคนในฉาก", "sampleGif": 65},
  {"name": "สารคดีธรรมชาติ", "category": "สารคดี", "cover": "/previews/23.gif", "text": "[Doc] เล่าด้วยสิ่งมีชีวิตและสภาพแวดล้อมที่ตรงกับเรื่อง ภาพกว้างโทนเขียวอมฟ้าลึก แสงทะลุเป็นชั้น วัตถุหลักเคลื่อนช้า ซูมเข้ารายละเอียด"},
  {"name": "มาสคอตสัตว์", "category": "ตัวละคร", "cover": "/previews/20.gif", "text": "[Mascot] สัตว์เป็นตัวเล่าเรื่อง เส้นขอบหนาแบบสติกเกอร์ สีพีชครีม สร้างหู หาง และหนวดตามชนิดสัตว์ ใช้ท่าทางและสีหน้าตลกแทนผู้ดำเนินรายการมนุษย์"},
  {"name": "แฟ้มปริศนา", "category": "เรื่องเล่า", "cover": "/previews/28.gif", "text": "[Doc] เปิดเรื่องด้วยเอกสารบนโต๊ะสีเข้ม ภาพวัตถุพยาน ป้ายประทับสีแดง และแว่นขยายขยับชี้รายละเอียด ตัดเข้าเบาะแสทีละชิ้น ห้ามแต่งข้อมูลคดี"},
  {"name": "คนก้างปลา", "category": "ตัวละคร", "cover": "/previews/2.gif", "text": "การ์ตูนเส้นหมึกดำ หัวกลมโตหน้าขาว แขนขาเส้นเดียว เสื้อแต้มเหลืองหรือเขียว ฉากขาว ใช้เส้นตกใจและท่าทางเกินจริงรับจังหวะมุก"},
  {"name": "ซิตคอม 2D", "category": "ตัวละคร", "cover": "/previews/3.gif", "text": "การ์ตูนซิตคอมตาโต สีม่วงตัดส้ม เล่นสีหน้าและอุปกรณ์ชิ้นใหญ่ ตัดจากภาพกว้างเข้าหน้าตัวเอกตอนเจอปัญหา"},
  {"name": "ป๊อปคอมิก", "category": "ตัวละคร", "cover": "/previews/5.gif", "text": "ภาพพิมพ์ป๊อปอาร์ต หมึกดำหนา สีแดงเหลืองสด ฮาล์ฟโทนและเส้นรัศมี ใช้ป้ายคำอุทานสั้นระเบิดตามมุก เน้นภาพใกล้"},
  {"name": "กระดาษตัด", "category": "เรื่องเล่า", "cover": "/previews/9.gif", "text": "[Doc] ชั้นกระดาษตัดขอบคม มีเงาซ้อนและผิวกระดาษ ใช้สีเขียวป่า ส้มอิฐ ครีม แยกฉากไกล กลาง และวัตถุเคลื่อนหน้า เล่าโดยใช้วัตถุตามเนื้อหา"},
  {"name": "พิกเซลผจญภัย", "category": "เรื่องเล่า", "cover": "/previews/10.gif", "text": "[Doc] พิกเซลอาร์ต 16 บิต เส้นขอบขั้นบันได สีม่วงกับเขียวมิ้นต์ ฉากมุมด้านข้างเหมือนเกม มีวัตถุเด่นขยับไปข้างหน้าเป็นจังหวะ"},
  {"name": "วาดบนกระดาน", "category": "สารคดี", "cover": "/previews/11.gif", "text": "[Doc] เส้นปากกามาร์กเกอร์สีดำบนกระดานขาว แทรกสีฟ้าและเหลือง ลำดับภาพจากสัญลักษณ์หลักไปสู่แผนภาพและลูกศรทีละส่วน"},
  {"name": "กราฟเล่าข้อมูล", "category": "สารคดี", "cover": "/previews/12.gif", "text": "[Doc] อินโฟกราฟิกเวกเตอร์ พื้นกรมท่า กราฟโดนัท แท่งสีมิ้นต์ ส้ม ตัวเลขเด่นกลางภาพ ใช้การ์ดและ count เฉพาะเมื่อบทให้ข้อมูลที่ยืนยันได้ ใช้ไอคอนแทนหากไม่มีตัวเลข"},
  {"name": "แชตโต้ตอบ", "category": "ตัวหนังสือ", "cover": "/previews/16.gif", "text": "[Chat] พื้นแชตน้ำเงินมืด เรียงบทสนทนาทีละข้อความในกล่องสลับด้าน ใช้คำพูดสั้นเป็นธรรมชาติ ไม่ต้องเห็นคนเต็มตัว", "sampleGif": 66},
  {"name": "บันทึกเมืองกลางคืน", "category": "เรื่องเล่า", "cover": "/previews/19.gif", "text": "[Doc] ภาพซิลูเอตหลายชั้น เมืองตอนค่ำ เงาดำอมม่วง แสงสะท้อนนีออนและฝนเป็นเส้นทแยง เล่าอารมณ์โดยเว้นที่ว่างรอบวัตถุหลัก"},
  {"name": "พาดหัวมินิมอล", "category": "ตัวหนังสือ", "cover": "/previews/21.gif", "text": "[TypeBold] ตัวพิมพ์หนาเต็มพื้นที่ สลับแถบเขียวมะนาวกับพื้นกรมท่า จัดชิดซ้าย เปิดทีละใจความสั้น ๆ ใช้เส้นกราฟิกง่าย ไม่มีคน", "sampleGif": 71},
  {"name": "สมุดบันทึก", "category": "ตัวหนังสือ", "cover": "/previews/22.gif", "text": "[TypeNote] พื้นสมุดกระดาษครีม เส้นบรรทัดจาง แต้มปากกาส้ม ดวงอาทิตย์หรือสัญลักษณ์เล็กด้านบน เน้นประโยคสะกิดใจทีละวลีด้วยตัวอักษรเข้ม ไม่มีคน", "sampleGif": 72},
  {"name": "อวกาศ", "category": "สารคดี", "cover": "/previews/24.gif", "text": "[Doc] ภาพวัตถุเด่นกลางจักรวาล มีเงาโค้งบนทรงกลม วงโคจรและจุดดาวหลายระยะ โทนม่วงดำ ทองแดงและครีม ซูมช้าแบบสารคดี"},
  {"name": "ย้อนเวลา", "category": "สารคดี", "cover": "/previews/25.gif", "text": "[Doc] สารคดีประวัติศาสตร์ โปสการ์ดขอบขาว เทปกระดาษและภาพสถานที่หรือสิ่งประดิษฐ์ตามยุค โทนหมึกซีเปีย ค่อยขยายเข้าไปในภาพ ห้ามสร้างปีหรือแหล่งอ้างอิงเอง"},
  {"name": "แผนที่เดินทาง", "category": "สารคดี", "cover": "/previews/26.gif", "text": "[Doc] เล่าเส้นทางด้วยแผนที่มุมบน เส้นกริดบาง พื้นน้ำกรมท่า แผ่นดินเขียว เส้นประเหลือง จุดหมุดแดง ตัดจากภาพรวมไปยังจุดหมายตามลำดับเรื่อง"},
  {"name": "ครัวเล่าเรื่อง", "category": "เรื่องเล่า", "cover": "/previews/27.gif", "text": "[Doc] ภาพอาหารวาดเส้นชัดมุมใกล้ ใช้สีแดงมะเขือเทศ เหลืองและครีม ชูวัตถุดิบและภาชนะกลางภาพ ไอน้ำโค้งลอย สลับภาพทั้งจานกับรายละเอียด"},
  {"name": "01 · การ์ตูนเล่าเรื่อง", "text": "การ์ตูนเวกเตอร์ เส้นคม สีมิ้นต์ส้ม สีหน้าเด่น", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 0},
  {"name": "02 · มุกคนก้างปลา", "text": "หัวกลมสีขาว แขนขาเส้นดำ วาดมือเรียบง่าย ฉากขาว", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 1},
  {"name": "03 · ซิตคอม 2D", "text": "การ์ตูนตลกสัดส่วนเกินจริง เน้นปฏิกิริยาและคิ้ว", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 2},
  {"name": "04 · เว็บตูน", "text": "ลายเส้นเว็บตูนเกาหลี ผมเงา สัดส่วนสมจริง ซูมดวงตา", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 3},
  {"name": "05 · ป๊อปคอมิก", "text": "คอมิกเส้นดำหนา จุดฮาล์ฟโทน ฉากแดงเหลือง เส้นรัศมี", "category": "ตัวละคร", "cover": "/previews/picks1.png", "panel": 4, "direction": "popArt", "sampleGif": 75},
  {"name": "06 · อนิเมะชีวิตประจำวัน", "text": "อนิเมะแสงอุ่นยามเย็น ฉากเมืองลงสีแบบภาพวาด เงาบนใบหน้า", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 5},
  {"name": "07 · ตัวละคร 3D", "text": "การ์ตูนจำลองมิติด้วยเงาไล่สี แสงขอบและสีหน้าชัด", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 6},
  {"name": "08 · ดินน้ำมัน", "text": "จำลองหุ่นดินปั้นทรงกลม ผิวด้านและเงานุ่ม", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 7},
  {"name": "09 · กระดาษตัด", "text": "กระดาษสีตัดขอบเรขาคณิต เงาซ้อนชั้น สีอุ่น", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 8},
  {"name": "10 · พิกเซลอาร์ต", "text": "พิกเซลเกมย้อนยุค 16 บิต ฉากม่วงและแสงจากหน้าจอ", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks1.png", "panel": 9},
  {"name": "11 · ไวต์บอร์ด", "text": "[Doc] ภาพวาดปากกาดำ พื้นสีขาว ลูกศรน้ำเงิน", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 10},
  {"name": "12 · อินโฟกราฟิก", "text": "[Doc] กราฟวงกลมกับไอคอนแบนสีสดบนพื้นกรม", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 11},
  {"name": "13 · ห้องจำลอง", "text": "[Doc] ไอโซเมตริกห้องจำลองเปิดผนัง มองจากด้านบน", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 12},
  {"name": "14 · ภาพตัดแปะ", "text": "คอลลาจขาวดำตัดขอบขาว ฉากเขียวนีออน กระดาษฉีก", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 13},
  {"name": "15 · คำเด้งตามเสียง", "text": "[TypePop] คำตัวใหญ่แน่นเฉียงบนพื้นส้มดำ", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 14},
  {"name": "16 · เล่าผ่านแชต", "text": "[Chat] กล่องข้อความสลับฝั่ง สีเขียวมิ้นต์ม่วง พื้นเข้ม", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 15},
  {"name": "17 · มังงะขาวดำ", "text": "ภาพหมึกมังงะ ขาวดำ สกรีนโทน แบ่งกรอบเอียง", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 16},
  {"name": "18 · การ์ตูนย้อนยุค", "text": "การ์ตูนย้อนยุค ตาทรงพาย แขนยางโค้ง ถุงมือขาว", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 17},
  {"name": "19 · เงานีออน", "text": "ภาพเงาซิลูเอตสีน้ำเงินเข้ม ขอบแสงชมพูไฟเมือง", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 18},
  {"name": "20 · มาสคอตสัตว์", "text": "[Mascot] คู่มาสคอตแมวกับคาปิบารา ตัดเส้นแบบสติกเกอร์", "category": "ชุดเดิม 20 แบบ", "cover": "/previews/picks2.png", "panel": 19},
  {"name": "จิ้งจอกใต้แสงดาว", "category": "ตัวละคร", "text": "[OpusPaperCritterRig] ฉากเคลื่อนไหววนซ้ำ จิ้งจอกใต้แสงดาว ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/76.gif", "sampleGif": 76},
  {"name": "ออฟฟิศวุ่น ๆ", "category": "ตัวละคร", "text": "[OpusFlatPersonDesk] ฉากเคลื่อนไหววนซ้ำ ออฟฟิศวุ่น ๆ ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/77.gif", "sampleGif": 77},
  {"name": "พ่อมดพิกเซล", "category": "ตัวละคร", "text": "[OpusPixelSpriteScene] ฉากเคลื่อนไหววนซ้ำ พ่อมดพิกเซล ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/78.gif", "sampleGif": 78},
  {"name": "หุ่นยนต์นักคิด", "category": "ตัวละคร", "text": "[OpusMascotThinking] ฉากเคลื่อนไหววนซ้ำ หุ่นยนต์นักคิด ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/79.gif", "sampleGif": 79},
  {"name": "ผู้ชายนักคิด", "category": "ตัวละคร", "text": "[OpusPersonThinking] ฉากเคลื่อนไหววนซ้ำ ผู้ชายนักคิด ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/96.gif", "sampleGif": 96},
  {"name": "เจ้ากล่องจอมสงสัย", "category": "ตัวละคร", "text": "[OpusBoxBot] ฉากเคลื่อนไหววนซ้ำ เจ้ากล่องจอมสงสัย ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/80.gif", "sampleGif": 80},
  {"name": "ไล่ล่าใต้จันทร์", "category": "ตัวละคร", "text": "[OpusSilhouetteRunner] ฉากเคลื่อนไหววนซ้ำ ไล่ล่าใต้จันทร์ ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/81.gif", "sampleGif": 81},
  {"name": "นิทานกระดาษ", "category": "ตัวละคร", "text": "[OpusPaperDiorama] ฉากเคลื่อนไหววนซ้ำ นิทานกระดาษ ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/82.gif", "sampleGif": 82},
  {"name": "ก้างปลาดวลเดือด", "category": "ตัวละคร", "text": "[OpusStickmanRig] ฉากเคลื่อนไหววนซ้ำ ก้างปลาดวลเดือด ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/83.gif", "sampleGif": 83},
  {"name": "เมืองของเล่น", "category": "เมืองและกราฟิก", "text": "[OpusToyTownTraffic] ฉากเคลื่อนไหววนซ้ำ เมืองของเล่น ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/84.gif", "sampleGif": 84},
  {"name": "ทางด่วนนีออน", "category": "เมืองและกราฟิก", "text": "[OpusOutrunGrid] ฉากเคลื่อนไหววนซ้ำ ทางด่วนนีออน ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/85.gif", "sampleGif": 85},
  {"name": "ฝนริมหน้าต่าง", "category": "เมืองและกราฟิก", "text": "[OpusCityRooftopsRainWindow] ฉากเคลื่อนไหววนซ้ำ ฝนริมหน้าต่าง ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/86.gif", "sampleGif": 86},
  {"name": "ป่าสนในหมอก", "category": "ธรรมชาติ", "text": "[OpusForestParallaxMist] ฉากเคลื่อนไหววนซ้ำ ป่าสนในหมอก ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/87.gif", "sampleGif": 87},
  {"name": "ฝูงปลาใต้ทะเล", "category": "ธรรมชาติ", "text": "[OpusFishSchool] ฉากเคลื่อนไหววนซ้ำ ฝูงปลาใต้ทะเล ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/88.gif", "sampleGif": 88},
  {"name": "กลีบดอกไม้", "category": "ธรรมชาติ", "text": "[OpusFallingPetals] ฉากเคลื่อนไหววนซ้ำ กลีบดอกไม้ ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/89.gif", "sampleGif": 89},
  {"name": "พลุเหนือเมือง", "category": "เมืองและกราฟิก", "text": "[OpusFireworks] ฉากเคลื่อนไหววนซ้ำ พลุเหนือเมือง ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/90.gif", "sampleGif": 90},
  {"name": "ทะลุมิติดาว", "category": "เมืองและกราฟิก", "text": "[OpusStarfieldWarp] ฉากเคลื่อนไหววนซ้ำ ทะลุมิติดาว ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/91.gif", "sampleGif": 91},
  {"name": "ทุ่งข้าวกลางคืน", "category": "ธรรมชาติ", "text": "[OpusGrassField] ฉากเคลื่อนไหววนซ้ำ ทุ่งข้าวกลางคืน ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/92.gif", "sampleGif": 92},
  {"name": "แผ่นเสียง", "category": "เมืองและกราฟิก", "text": "[OpusVinylSpinLabel] ฉากเคลื่อนไหววนซ้ำ แผ่นเสียง ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/93.gif", "sampleGif": 93},
  {"name": "หิ่งห้อยในทุ่ง", "category": "ธรรมชาติ", "text": "[OpusFireflyMeadowNight] ฉากเคลื่อนไหววนซ้ำ หิ่งห้อยในทุ่ง ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/94.gif", "sampleGif": 94},
  {"name": "เรือกระดาษ", "category": "ธรรมชาติ", "text": "[OpusPaperCutoutLayers] ฉากเคลื่อนไหววนซ้ำ เรือกระดาษ ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/95.gif", "sampleGif": 95},
  {"name":"สารคดีแผนที่","category":"เล่าเรื่องตามฉาก","text":"[MapDocumentary] แผนที่ดาวเทียม เดินทางตามเส้นทางจริง เปิดภาพสถานที่ในกรอบ หัวเรื่องส้มขาว ซับไทยและอังกฤษ","cover":"/previews/97.gif","sampleGif":97},
  {"name":"การ์ตูนย้อนเวลา","category":"เล่าเรื่องตามฉาก","text":"[TimeTravelToon] การ์ตูน 2D ย้อนเวลาด้วยหน้าปัดนาฬิกา สลับภาพคู่กับสีหน้าใกล้ ใช้พร็อพและจบมุกในฉาก","cover":"/previews/98.gif","sampleGif":98},
  {"name":"เรื่องเล่าตำนานพระ","category":"เล่าเรื่องตามฉาก","text":"[BuddhaLegend] เรื่องเล่าตำนานและที่มาของพระพุทธรูป ภาพวาด 2D ซ้อนชั้น สีสดมีแสงเงา ตัวละครขยับตามเหตุการณ์ กล้องตามเบาะแส เปิดปริศนาสั้นแล้วเฉลย","cover":"/previews/99.gif","sampleGif":99},
  {"name":"เรื่องเล่าธุรกิจทำเงิน","category":"เล่าเรื่องตามฉาก","text":"[BusinessStory] เรื่องเล่าธุรกิจใกล้ตัว เปิดด้วยธุรกิจและเม็ดเงินที่ตรวจสอบได้ ย้อนปัญหา วิธีแก้ และเฉลยจุดทำเงิน ภาพเวกเตอร์ 2D สีสด สลับคนทำงานกับภาพใกล้มือ สินค้าและบัญชี","cover":"/previews/100.gif","sampleGif":100},
  {"name": "สัตว์เลี้ยงคิดอะไรอยู่?", "category": "เล่าเรื่องตามฉาก", "text": "[PetStory] การ์ตูนเล่าเรื่อง 2D แนวตั้ง 9:16 ตามภาพเรฟ ตัวคนกับสัตว์ใช้ระดับรายละเอียดต่างกัน เจ้าของเป็นผู้ใหญ่หัวกลมโตหน้าขาวนวลไล่เงาม่วงอ่อน ผมสีน้ำตาลเป็นช่อ เสื้อแจ็กเก็ตส้มมีเสื้อสีอ่อนด้านใน แขนขาเส้นกรมบาง ใบหน้าใช้คิ้วและแก้มชมพูแสดงอารมณ์ สัตว์เป็นภาพประกอบการ์ตูนมีมิติและรายละเอียดตามชนิด ไม่เป็นก้อนกลมหรือไอคอนเหมือนกันทุกชนิด แมวมีลายขน หูสามเหลี่ยมด้านในชมพู หนวด อุ้งเท้าและหาง หมามีขนฟูเป็นปอย หูและขาทั้งสี่ตามสัดส่วน ตาโตมีม่านตาเข้มและจุดสะท้อน จมูกวาว ปากและแก้มอ่านอารมณ์ได้ กระต่ายเห็นใบหูยาว ขนและเท้าหลัง นกมีชั้นขนและปีก ปลาเห็นเกล็ดหรือระนาบสี ครีบบางและหางแผ่ไหว สีสด เส้นขอบกรมเข้มชัด เงาไล่ระดับนุ่ม มีแสงริมและเงาสัมผัสพื้น คงเอกลักษณ์สัตว์ทุกช็อต ฉากบ้านมีพื้นไม้เห็นรอยต่อ ผนังลายดอก โซฟาแดง หน้าต่าง แสงแดดและเงาวัตถุ หรือสวน สนามหญ้า บ่อน้ำ และสถานที่ตามเรื่อง มีฉากหน้า กลาง หลัง รายละเอียดฉากไม่ลดเหลือพื้นสีเรียบ สลับภาพคู่เจ้าของกับสัตว์ ภาพใกล้ตา อุ้งเท้า หู หาง และหลักฐาน ให้สัตว์เดิน ดม กระโดด นอน เกา เอียงคอ กระดิกหู หาง ปีกหรือครีบตรงบท เจ้าของมีท่าลงมือและปฏิกิริยารับมุก ไม่ใช้ภาพนิ่งซูมทั้งคลิป ซับไทยขาวหนาขอบดำช่วงล่าง ป้ายคำสั้นบนพื้นแดงหรือเหลืองขอบเข้มด้านบนเฉพาะจังหวะสำคัญ ไม่บังใบหน้า สัตว์หรือจุดเฉลย ไม่มีโลโก้ต้นฉบับ\nแนวเรื่อง: เรื่องเล่าสัตว์เลี้ยงกับเจ้าของในชีวิตประจำวัน ให้สัตว์เป็นตัวเอกและมีความต้องการชัด เช่น อยากอยู่ใกล้เจ้าของ หวงพื้นที่ เลือกที่นอน ซ่อนของ ตื่นเต้นกับเสียง หรือชอบสิ่งที่คนคาดไม่ถึง เลือกปัญหาเฉพาะหนึ่งอย่างจากการกระทำที่มองเห็น เจ้าของตีความผิดหรือทดลองแก้ผิดจุด แล้วค่อยพบเบาะแสที่เปลี่ยนความเข้าใจ ความน่าดูมาจากการลุ้นว่าสัตว์กำลังทำอะไร ความเอ็นดู และมุกที่เจ้าของเสียอาการ เปลี่ยนชนิดสัตว์ เหตุเริ่ม ความเข้าใจผิด วิธีลอง และภาพเฉลยทุกตอน ไม่วนซ้ำเหตุการณ์ตัวอย่าง ไม่ตีความพฤติกรรมหนึ่งอย่างเป็นข้อเท็จจริงของสัตว์ทุกตัว\nวิธีเล่า: เปิดสั้นจากพฤติกรรมหรือปัญหาที่เห็นได้ทันที ให้เห็นสัตว์ในช็อตแรก เช่น ทำไมมันรอหน้าห้องนี้ทุกคืน? ไม่เริ่มทักทายหรือเกริ่นความรู้ ให้เจ้าของเป็นตัวแทนคนดู ใช้คำว่า คุณ เมื่อเหมาะกับเรื่อง เจ้าของเดาจากสิ่งที่เห็นแล้วลงมือแก้หนึ่งวิธี แต่ผลขัดกับที่คิด เปิดเบาะแสใหม่ทีละชิ้นผ่านสายตา ท่าที รอยเท้า เสียง หรือพร็อพตามเหตุการณ์ ตัดสลับเจ้าของกับสัตว์ เก็บต้นเหตุจริงไว้จนถึงช่วงเฉลย จากนั้นให้เจ้าของลองปรับและเห็นผล ปิดด้วยมุกย้อนภาพแรกหรือปฏิกิริยาสัตว์หนึ่งจังหวะ ไม่อธิบายมุกซ้ำ ไม่บังคับถามคนดูทุกตอน ใช้ภาษาพูดสั้น หนึ่งประโยคหนึ่งข้อมูล รู้ว่าใครคิด ใครทำ เหตุหนึ่งนำไปสู่อีกเหตุ เรื่องแต่งระบุว่าเรื่องสมมติ ห้ามสร้างข้อเท็จจริงทางสัตวแพทย์หรือใช้มุกแทนคำวินิจฉัย", "cover": "/previews/101.gif", "sampleGif": 101},
  {"name": "ผัวเมียชวนคิดลึก", "category": "เล่าเรื่องตามฉาก", "text": "[FamilyDoubleMeaning] การ์ตูน 2D แนวตั้ง 9:16 คนผู้ใหญ่หัวกลมใหญ่สีขาวนวล ลำตัวสั้น แขนขาเส้นกรมเข้ม ผมรูปทรงเรียบ เสื้อผ้าชนบทไทยสีสด สัดส่วน สีผม และชุดคงที่ในตอน ใช้คิ้ว ตา ปาก เหลือบมอง ชะงัก และหน้าตายจ่ายมุก ฉากมีมิติและพื้นผิวกึ่งภาพวาด รายละเอียดบ้านจริง แสงอุ่นยามเย็น เงาทอดและพร็อพเก่า จุดตั้งต้นเป็นบ้านปูนชั้นเดียวสีฟ้าอ่อนริมคลองต่างจังหวัด ลานคอนกรีต เฉลียงกระเบื้องดินเผา ห้องนั่งเล่นพัดลมเก่า และครัวกึ่งเปิด ปรับสถานที่ให้ตรงเรื่องใหม่ ไม่คัดบ้านหรือเหตุการณ์ในคลิปต้นฉบับ ใช้ภาพคู่ตอนโต้ตอบ ตัดใกล้คนเข้าใจผิดหรือคนเพิ่งได้ข้อมูล ภาพมือกับของเมื่อลงมือ และภาพกว้างตอนเฉลยของจริง ความคิดให้เป็นภาพเปรียบที่ไม่โจ่งแจ้งและไม่ปะปนกับเหตุการณ์จริง ตัวละครเดิน หัน ชี้ ยื่น จับ ดันของและเปลี่ยนสีหน้าตามคำพูด กล้องขยับตามจุดสนใจ ไม่แพนภาพเดิมทั้งคลิป ใช้คัตตรง คัตตามสายตา และแมตช์การเคลื่อนไหว ค้างหน้าก่อนมุกสั้น ๆ ซับขาวหนาในแถบดำโปร่งบริเวณช่วงล่าง ไม่บังมือ วัตถุหรือคำเฉลย ไม่มีโลโก้คลิปต้นฉบับ\nแนวเรื่อง: เรื่องสมมติแนวตลกครอบครัวไทยต่างจังหวัดสำหรับผู้ใหญ่ มุกหลักคือคำพูดหรือเหตุการณ์ที่ฟังได้สองความหมาย คนดูผู้ใหญ่คิดไปอีกทาง แต่สิ่งที่เกิดจริงอาจเป็นงานบ้าน การขนของ งานช่าง การค้าขาย งานเกษตร หรือชีวิตคู่ เลือกกลไกมุกใหม่ในแต่ละตอน เช่น ได้ยินบทสนทนาไม่ครบ เข้าใจบริบทผิด อวดเร็วแล้วโดนย้อน คำขอธรรมดาที่ฟังชวนคิด หรือข้อความที่ส่งต่อจนผิดความหมาย ไม่บังคับใช้รหัสลับหรือเด็กส่งสารทุกครั้ง ไม่เปลี่ยนเพียงคำนามแล้วใช้พล็อตเดิม ตัวละครผู้ใหญ่มีเป้าหมายของตัวเอง ความขำต้องเกิดจากการโต้ตอบและสิ่งที่คนหนึ่งรู้ไม่เท่าอีกคน ไม่ใช่มุกเกษตรทั่วไป เด็กซน หรือบทสอนรวย\nวิธีเล่า: เปิดเข้าคำพูดหรือการกระทำชวนคิดทันที 1–2 วลี เช่น ใหญ่ไปพ่อ…เข้าข้างหน้าไม่ได้! ให้รู้ว่าใครพูดกับใครและกำลังอยากทำอะไรโดยไม่เกริ่นอธิบายมุก เล่าผ่านผู้บรรยายคนเดียวสลับคำพูดของผู้ใหญ่ ระบุคนพูดก่อนเปลี่ยนคน คุมมุมมองให้คนดูได้ข้อมูลเท่าคนที่กำลังเข้าใจผิด เพิ่มคำตอบหรือการกระทำที่ทำให้ความเข้าใจผิดดูมีเหตุผลขึ้นอีก 1–2 จังหวะ ไม่ยืดด้วยคำถามซ้ำ เก็บรายละเอียดที่เฉลยไว้จนท้ายช่วงหลัก แล้วเปิดให้เห็นว่าคำเดิมหมายถึงอะไรจริง ให้ตัวละครตอบกลับหรือใช้เหตุผลเดิมย้อนคนที่มั่นใจเร็วเกินไป ปิดด้วยสีหน้าและประโยคสั้น ไม่บรรยายว่าทำไมตลก ใช้ภาษาไทยบ้าน ๆ เป็นธรรมชาติ ใบหน้าจริงจังแต่ภาพขยายคำเปรียบอย่างขำ ๆ เรื่องใหม่ต้องเปลี่ยนทั้งสถานการณ์ กลไกเข้าใจผิด วิธีตอบโต้ และคำเฉลย มุกเป็นนัยระหว่างผู้ใหญ่ที่แต่งกายครบ ไม่บรรยายกิจกรรมทางเพศหรือชี้อวัยวะ เด็กถ้ามีมีบทบาทปกติและไม่อยู่ในภาพหรือบทสนทนาที่ชวนคิดทางเพศ", "cover": "/previews/102.gif", "sampleGif": 102}
]
/*LOOKS_END*/
// Rendered previews remain available to projects that already use them.
const previewFiles=/*MOTION_PREVIEWS*/{}
const sampleLooks=motionArchive.filter(row=>row.sampleGif).map(row=>({
  name:row.name,text:row.text,category:row.category||'ตัวละคร',opus:row.text.startsWith('[Opus'),
  cover:previewFiles[row.sampleGif]||'/previews/'+row.sampleGif+'.gif'
}))
// Curated built-ins for new channels. Keep older projects readable.
const releasedModes=new Set(['OpusBoxBot','MapDocumentary','TimeTravelToon','BuddhaLegend','BusinessStory','PetStory','FamilyDoubleMeaning'])
const lookMode=text=>/^\[([A-Za-z0-9]+)\]/.exec(text)?.[1]
const studioLooks=sampleLooks.filter(row=>releasedModes.has(lookMode(row.text)))
const defaultLook=studioLooks[0]
function hiddenLook(text){
  const mode=lookMode(text)
  return sampleLooks.find(row=>!studioLooks.includes(row)&&
    (row.text===text||(mode&&lookMode(row.text)===mode)))
}
const archivedLook=text=>motionArchive.some(row=>row.text===text&&!row.sampleGif)
const storyPresets={
  PetStory:{"theme": "เรื่องเล่าสัตว์เลี้ยงกับเจ้าของในชีวิตประจำวัน ให้สัตว์เป็นตัวเอกและมีความต้องการชัด เช่น อยากอยู่ใกล้เจ้าของ หวงพื้นที่ เลือกที่นอน ซ่อนของ ตื่นเต้นกับเสียง หรือชอบสิ่งที่คนคาดไม่ถึง เลือกปัญหาเฉพาะหนึ่งอย่างจากการกระทำที่มองเห็น เจ้าของตีความผิดหรือทดลองแก้ผิดจุด แล้วค่อยพบเบาะแสที่เปลี่ยนความเข้าใจ ความน่าดูมาจากการลุ้นว่าสัตว์กำลังทำอะไร ความเอ็นดู และมุกที่เจ้าของเสียอาการ เปลี่ยนชนิดสัตว์ เหตุเริ่ม ความเข้าใจผิด วิธีลอง และภาพเฉลยทุกตอน ไม่วนซ้ำเหตุการณ์ตัวอย่าง ไม่ตีความพฤติกรรมหนึ่งอย่างเป็นข้อเท็จจริงของสัตว์ทุกตัว", "style": "เปิดสั้นจากพฤติกรรมหรือปัญหาที่เห็นได้ทันที ให้เห็นสัตว์ในช็อตแรก เช่น ทำไมมันรอหน้าห้องนี้ทุกคืน? ไม่เริ่มทักทายหรือเกริ่นความรู้ ให้เจ้าของเป็นตัวแทนคนดู ใช้คำว่า คุณ เมื่อเหมาะกับเรื่อง เจ้าของเดาจากสิ่งที่เห็นแล้วลงมือแก้หนึ่งวิธี แต่ผลขัดกับที่คิด เปิดเบาะแสใหม่ทีละชิ้นผ่านสายตา ท่าที รอยเท้า เสียง หรือพร็อพตามเหตุการณ์ ตัดสลับเจ้าของกับสัตว์ เก็บต้นเหตุจริงไว้จนถึงช่วงเฉลย จากนั้นให้เจ้าของลองปรับและเห็นผล ปิดด้วยมุกย้อนภาพแรกหรือปฏิกิริยาสัตว์หนึ่งจังหวะ ไม่อธิบายมุกซ้ำ ไม่บังคับถามคนดูทุกตอน ใช้ภาษาพูดสั้น หนึ่งประโยคหนึ่งข้อมูล รู้ว่าใครคิด ใครทำ เหตุหนึ่งนำไปสู่อีกเหตุ เรื่องแต่งระบุว่าเรื่องสมมติ ห้ามสร้างข้อเท็จจริงทางสัตวแพทย์หรือใช้มุกแทนคำวินิจฉัย", "hint": "สัตว์เป็นตัวเอก · เจ้าของเดาผิด · เฉลยจากพฤติกรรม"},
  FamilyDoubleMeaning:{"theme": "เรื่องสมมติแนวตลกครอบครัวไทยต่างจังหวัดสำหรับผู้ใหญ่ มุกหลักคือคำพูดหรือเหตุการณ์ที่ฟังได้สองความหมาย คนดูผู้ใหญ่คิดไปอีกทาง แต่สิ่งที่เกิดจริงอาจเป็นงานบ้าน การขนของ งานช่าง การค้าขาย งานเกษตร หรือชีวิตคู่ เลือกกลไกมุกใหม่ในแต่ละตอน เช่น ได้ยินบทสนทนาไม่ครบ เข้าใจบริบทผิด อวดเร็วแล้วโดนย้อน คำขอธรรมดาที่ฟังชวนคิด หรือข้อความที่ส่งต่อจนผิดความหมาย ไม่บังคับใช้รหัสลับหรือเด็กส่งสารทุกครั้ง ไม่เปลี่ยนเพียงคำนามแล้วใช้พล็อตเดิม ตัวละครผู้ใหญ่มีเป้าหมายของตัวเอง ความขำต้องเกิดจากการโต้ตอบและสิ่งที่คนหนึ่งรู้ไม่เท่าอีกคน ไม่ใช่มุกเกษตรทั่วไป เด็กซน หรือบทสอนรวย", "style": "เปิดเข้าคำพูดหรือการกระทำชวนคิดทันที 1–2 วลี เช่น ใหญ่ไปพ่อ…เข้าข้างหน้าไม่ได้! ให้รู้ว่าใครพูดกับใครและกำลังอยากทำอะไรโดยไม่เกริ่นอธิบายมุก เล่าผ่านผู้บรรยายคนเดียวสลับคำพูดของผู้ใหญ่ ระบุคนพูดก่อนเปลี่ยนคน คุมมุมมองให้คนดูได้ข้อมูลเท่าคนที่กำลังเข้าใจผิด เพิ่มคำตอบหรือการกระทำที่ทำให้ความเข้าใจผิดดูมีเหตุผลขึ้นอีก 1–2 จังหวะ ไม่ยืดด้วยคำถามซ้ำ เก็บรายละเอียดที่เฉลยไว้จนท้ายช่วงหลัก แล้วเปิดให้เห็นว่าคำเดิมหมายถึงอะไรจริง ให้ตัวละครตอบกลับหรือใช้เหตุผลเดิมย้อนคนที่มั่นใจเร็วเกินไป ปิดด้วยสีหน้าและประโยคสั้น ไม่บรรยายว่าทำไมตลก ใช้ภาษาไทยบ้าน ๆ เป็นธรรมชาติ ใบหน้าจริงจังแต่ภาพขยายคำเปรียบอย่างขำ ๆ เรื่องใหม่ต้องเปลี่ยนทั้งสถานการณ์ กลไกเข้าใจผิด วิธีตอบโต้ และคำเฉลย มุกเป็นนัยระหว่างผู้ใหญ่ที่แต่งกายครบ ไม่บรรยายกิจกรรมทางเพศหรือชี้อวัยวะ เด็กถ้ามีมีบทบาทปกติและไม่อยู่ในภาพหรือบทสนทนาที่ชวนคิดทางเพศ", "hint": "ผู้ใหญ่คิดไกล · บทสนทนาพาเข้าใจผิด · เฉลยย้อนมุก"},
  BusinessStory:{theme:'ธุรกิจรายย่อยใกล้ตัว · ค้าขาย บริการ ของเหลือใช้ และวิธีทำเงินที่คนมองข้าม',style:'เปิดสั้นด้วยธุรกิจและเม็ดเงินที่ตรวจสอบได้ ย้อนจุดเริ่ม ปัญหา วิธีแก้ แล้วเฉลยจุดทำเงินและกลับมาตอบยอดตอนเปิด แยกยอดขายออกจากกำไร ระบุเรื่องจำลองให้ชัด ไม่แต่งรายได้หรือต้นทุน',hint:'ธุรกิจ + เม็ดเงิน · เฉลยจุดทำเงิน'},
  MapDocumentary:{theme:'เที่ยวไทยผ่านเส้นทางจริง · พาเดินทางระหว่างสถานที่สำคัญและเล่าเรื่องแต่ละจุด',style:'เปิดด้วยคำถาม พาเดินทางบนแผนที่ทีละจุด อธิบายสิ่งที่เห็นด้วยข้อเท็จจริง แล้วเฉลยด้วยภาพรวมเส้นทาง',hint:'เส้นทางจริง · ซับไทยและอังกฤษ'},
  TimeTravelToon:{theme:'เรื่องน่ารู้ในอดีต · ย้อนเวลาไปดูที่มาของสิ่งของในชีวิตประจำวัน',style:'เปิดด้วยเรื่องชวนสงสัย ย้อนเวลาด้วยนาฬิกา ให้ตัวละครโต้ตอบกัน ใช้ของประกอบเฉลยและจบด้วยมุกในฉาก',hint:'บทสนทนา · สลับฉากตามยุค'},
  BuddhaLegend:{theme:'ตำนานและที่มาของพระพุทธรูปสำคัญ · การค้นพบ การอัญเชิญ การปกป้อง และการบูรณะ แยกตำนานออกจากประวัติศาสตร์',style:'เปิดสั้นด้วยชื่อพระและปัญหา เช่น พระแก้วมรกต ทำไมไปไม่ถึงเชียงใหม่? เล่าผ่านการกระทำและเบาะแสใหม่ สลับความพยายามกับผลที่คาดไม่ถึง เฉลยแล้วกลับภาพเปิด ระบุว่าเป็นตำนานเมื่อเกี่ยวข้อง เคารพองค์พระและไม่เติมคำชวนติดตาม',hint:'ปริศนาองค์พระ · ภาพวาดซ้อนชั้น'}
}
const storyPreset=text=>{
  const mode=lookMode(text)
  return Object.hasOwn(storyPresets,mode)?storyPresets[mode]:undefined
}
const directedLook=row=>!!storyPreset(row.text)||row.text.startsWith('[OpusPersonThinking]')||row.text.startsWith('[OpusBoxBot]')
function lookNote(row){
  if(storyPreset(row.text))return '<small class="look-note">'+storyPreset(row.text).hint+'</small>'
  if(directedLook(row))return '<small class="look-note">เปลี่ยนฉาก มุมกล้อง และภาพแทรกตามบท</small>'
  return row.opus?'<small class="look-note">Opus Motion · สลับภาพต้นแบบกับภาพแทรกตามบท</small>':''
}
function lookPicture(row,large=false){
  if(!row.cover)return '<span class="motion-placeholder">Aa</span>'
  if(large&&!demo){
    const task=current?.tasks?.find(t=>t.hasMotionSample&&
      (t.settings?.template??t.config?.template??current.config.template)===row.text)
    if(task)return `<video class="large-look" autoplay muted playsinline loop controls
      poster="${esc(row.cover)}" aria-label="ผลงานของช่อง · ${esc(row.name)}"
      src="${clipUrl(current,task)}"></video>`
  }
  return `<img class="${large?'large-look':''}" loading="lazy" src="${esc(row.cover)}" alt="${large?esc(row.name):''}">`
}
const themePresets = [
  {name:'ชีวิตแมว',text:'เล่าพฤติกรรมแมวที่คนเลี้ยงพบในชีวิตประจำวัน เปิดด้วยข้อสงสัย ตอบด้วยหลักฐาน แล้วชวนแชร์ประสบการณ์'},
  {name:'เรื่องน่ารู้ใกล้ตัว',text:'หยิบเรื่องคุ้นเคยที่คนมักเข้าใจผิด มาเล่าผ่านเหตุการณ์สั้น ๆ พร้อมอธิบายคำตอบที่ตรวจสอบได้'},
  {name:'เรื่องเล่าออฟฟิศ',text:'เล่าเหตุการณ์สมมติในที่ทำงานผ่านตัวละครที่คนดูเข้าใจได้ มีมุกหรือจุดพลิก แล้วชวนคุย'},
  {name:'เรื่องราวอาหาร',text:'เล่าที่มาของอาหาร วัตถุดิบ หรือวิธีทำ ผ่านคำถามง่าย ๆ พร้อมเกร็ดที่นำไปใช้ได้'},
]
const localAudio=/*LOCAL_AUDIO*/{}
let voiceChoices=/*OFFLINE_VOICES*/[], pastBreakdowns=[]
const defaultVoices={m:'TX3LPaxmHKxFdv7VOQHJ',f:'cgSgspJ2msm6clMCkdW9'}
const selectedVoice=()=>defaultVoices[cfg.voice]||cfg.voice
let referenceHistory=[], historySelection={}, referenceFiles={}, motionDraft=null
// Structure controls the sequence of events. Tone controls how each line sounds.
const tones=[
  ['เพื่อนเล่าให้ฟัง','ใช้ภาษาพูดง่าย ๆ เป็นกันเอง เหมือนเพื่อนสนิทเล่าเหตุการณ์ให้ฟัง','แก เคยตั้งปลุกหกโมง แล้วลืมตาอีกทีเก้าโมงปะ'],
  ['ตรง ๆ ถึงใจ','พูดตรง ใช้คำธรรมดาที่คนพูดกันจริง ถามจี้จุด ไม่อ้อมค้อม ไม่ทำให้ใครอับอาย','ตื่นไม่ไหว หรือแค่ยังไม่อยากลุก?'],
  ['กวนหน้าตาย','วางมุกด้วยน้ำเสียงจริงจัง เว้นจังหวะให้ความขัดแย้งขำเอง ไม่อธิบายมุก','ผมตื่นตรงเวลาทุกวันครับ ตื่นมาปิดนาฬิกา'],
  ['เมาท์สนุก','คุยสนุกเหมือนเล่าเรื่องวงเพื่อน มีคำอุทานสั้น ๆ ใช้บทโต้ตอบไว','แล้วเดาสิ ใครตื่นก่อนฉัน? คนข้างห้องจ้ะ'],
  ['อบอุ่น เข้าใจ','น้ำเสียงอ่อนโยน เห็นใจ ใช้ถ้อยคำใกล้ตัว สังเกตรายละเอียดเล็ก ๆ โดยไม่เทศนา','วันนี้ขอนอนต่ออีกนิดนะ เมื่อคืนคงเหนื่อยมากเลย'],
  ['ประชดขำ ๆ','ใช้คำชมสวนกับสิ่งที่เกิดขึ้นจริง แซวพฤติกรรมของตัวเอง ไม่เหยียดคนอื่น','เก่งมาก ตั้งปลุกไว้ห้ารอบ ปิดได้ครบทั้งห้ารอบเลย'],
  ['ลุ้น ระทึก','ประโยคกระชับ เว้นช่วงก่อนจุดเปลี่ยน ใช้เสียงหรือสิ่งที่เห็นสร้างความสงสัย','หกโมงตรง เสียงปลุกดังขึ้น แต่มือถือผมปิดอยู่'],
  ['ขรึมแบบสารคดี','เล่าอย่างสุขุม ชัดเจน อธิบายสิ่งที่สังเกตได้ แยกข้อเท็จจริงกับข้อสันนิษฐาน','ทุกเช้าตอนหกโมง เสียงสั้น ๆ นี้ดังขึ้นในห้องเดิม'],
  ['ดราม่ากินใจ','ใช้ประโยคเรียบ เว้นจังหวะให้คำพูดและการกระทำสื่อความรู้สึก ไม่เร้าเกินจริง','เช้านี้ผมยังตื่นหกโมง ทั้งที่ไม่มีใครโทรมาปลุกแล้ว'],
  ['เร็ว กระชับ','ใช้ประโยคสั้น คำกริยาชัด ตัดคำเกริ่น คงเหตุและผลครบ ไม่เร่งสปีดไฟล์เสียง','หกโมง ปลุกดัง กดปิด รู้ตัวอีกที สายแล้ว']
].map(([name,brief,example])=>({name,value:name+' · '+brief,example}))

function toneEditor(value='',task=false){
  const index=tones.findIndex(row=>row.value===value)
  const custom=index<0&&(!!value||(!task&&cfg.toneTyping))
  return `<div class="tone-editor" data-tone-scope="${task?'task':'channel'}">
    <div class="line"><h2>${task?'':''}โทนการเล่า</h2>
      <button type="button" data-tone="custom" aria-pressed="${custom}">✎ พิมพ์เอง</button></div>
    <div class="tone-options" role="group" aria-label="โทนการเล่า">
      ${tones.map((row,i)=>`<button type="button" data-tone="${i}" aria-pressed="${index===i}">${esc(row.name)}</button>`).join('')}
    </div>
    <p class="tone-preview" aria-live="polite" ${custom?'hidden':''}>${index>=0?'“'+esc(tones[index].example)+'”':'ใช้โทนตามวิธีเล่าเดิม'}</p>
    <textarea rows="3" aria-label="เขียนโทนการเล่าเอง" maxlength="1200" ${custom?'':'hidden'} placeholder="เช่น เล่าตรงเหมือนคุยกับเพื่อน แซวตัวเองนิด ๆ ไม่เทศนา">${custom&&value?esc(value):esc(!task&&cfg.toneDraft||'')}</textarea>
  </div>`
}

function readTone(editor){
  const key=editor.querySelector('[aria-pressed=true]')?.dataset.tone
  return key==='custom'?editor.querySelector('textarea').value.trim():tones[key]?.value||''
}

function updateTone(editor){
  if(editor.dataset.toneScope==='channel'){
    cfg.tone=readTone(editor)
    cfg.toneDraft=editor.querySelector('textarea').value
    cfg.toneTyping=!editor.querySelector('textarea').hidden
    dirty=true
    rememberProgress()
  }
}

document.addEventListener('input',e=>{
  if(e.target.matches('.tone-editor textarea'))updateTone(e.target.closest('.tone-editor'))
})
document.addEventListener('click',e=>{
  const choice=e.target.closest('[data-tone]')
  if(!choice||choice.disabled||busy)return
  const editor=choice.closest('.tone-editor')
  const key=choice.dataset.tone
  for(const b of editor.querySelectorAll('[data-tone]'))b.setAttribute('aria-pressed',String(b===choice))
  const preview=editor.querySelector('.tone-preview'),box=editor.querySelector('textarea')
  box.hidden=key!=='custom'
  preview.hidden=!box.hidden
  if(box.hidden)preview.textContent='“'+tones[key].example+'”'
  else box.focus()
  updateTone(editor)
})

const blank = () => ({name:'',profile:'',method:'chrome',facebook_account:'',facebook_person:'',facebook_page:'',social_accounts:{},social_targets:{},
  tone:tones[0].value,theme:'',template:defaultLook.text,motionName:defaultLook.name,cutStyle:'brisk',voice:'m',platforms:['facebook'],low:45,high:60,days:[0,1,2,3,4,5,6],times:['09:00','18:00']})
const guideWorkspace=document.documentElement.hasAttribute('data-guide-workspace')
let hasGuideKey=false
const libraryKey=field=>(demo?'vdo-eng-post.demo-concept.':guideWorkspace?'vdo-eng-post.guide-concept.':'vdo-eng-post.concept.')+field
function templates(field){
  try{return JSON.parse(localStorage.getItem(libraryKey(field))||
    (!demo&&!guideWorkspace&&field==='theme'?localStorage.getItem('vdo-eng-post.templates'):null)||'[]')}
  catch{return []}
}
function conceptOptions(field){
  const defaults=field==='template'?[...studioLooks]:themePresets
  const imported=pastBreakdowns.filter(row=>row[field]).map(row=>({name:'คลิปเดิม · '+row.name,text:row[field]}))
  const saved=templates(field).map(item=>{
    const match=field==='theme'&&referenceHistory.find(r=>r.previousTheme&&r.previousTheme===item.text)
    return match?{...item,text:match.theme,cover:match.cover}:item
  })
  if(field==='template'){
    const rows=[...defaults,...saved].filter((row,i,all)=>!archivedLook(row.text)&&!hiddenLook(row.text)&&all.findIndex(r=>r.text===row.text)===i)
    if(cfg.template&&!archivedLook(cfg.template)&&!rows.some(r=>r.text===cfg.template)){
      const match=referenceHistory.find(r=>r.template===cfg.template||(cfg.template.startsWith('[Reference] ')&&r.id===cfg.motionReference))
      const hidden=hiddenLook(cfg.template)
      rows.push({name:hidden?.name||cfg.motionName||match?.name||'ของช่องนี้',text:cfg.template,
        cover:hidden?.cover||match?.cover,retired:!!hidden})
    }
    return rows
  }
  return [...defaults,...saved,...referenceHistory.filter(r=>r[field]&&!saved.some(t=>t.text===r[field])).map(r=>({name:r.name,text:r[field],cover:r.cover})),...imported]
}
const when = t => new Date(t*1000).toLocaleString('th-TH',{timeZone:'Asia/Bangkok',weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const num = n => Math.round(n).toLocaleString('en-US')
let facebookAccounts=[], socialAccounts=[], creditPreview, facebookPages=[], guideStep=0, list=[], current, cfg=blank(), step=0, demo=false,
  busy=false, dirty=false, keys={}, url={}, timer, range='all', platformFilter='', reportChannel='', historyLimit=20
let socialInventoryVersion=0
let taskEdits={},cpPane='',cpPreview=0
let cpAdvanced=false, changingRef=false
const ideaRequests=new Set()

function resumeKey(){
  return demo?'vdo-eng-post.demo-resume':guideWorkspace?'vdo-eng-post.guide-resume':'vdo-eng-post.resume'
}
function referenceLabel(value){
  if(typeof value!=='string')return ''
  const label=value.trim()
  if(!/^(?:https?:)?\/\//i.test(label))return label
  try{
    const link=new URL(label,'https://localhost')
    return link.origin+link.pathname
  }catch{return ''}
}
function resumeUrls(values){
  // Links that require query parameters must be pasted again after a reload.
  const entries=typeof values==='string'?{template:values}:values||{}
  return Object.fromEntries(Object.entries(entries).filter(([k,v])=>
    ['theme','template'].includes(k)&&typeof v==='string'&&!/[?#@]/.test(v)))
}
function readResume(){
  try{
    const saved=JSON.parse(sessionStorage.getItem(resumeKey()))
    if(demo)return Number.isInteger(saved?.step)&&saved.step>=0&&saved.step<labels.length?
      {step:saved.step,demoTasks:saved.demoTasks}:null
    if(saved?.pendingReference?.label)saved.pendingReference.label=referenceLabel(saved.pendingReference.label)
    // In the original navigation, Work was 5 and Results was 6.
    if(saved&&!saved.navVersion&&saved.step===5)saved.step=4
    if(saved?.step===6)saved.step=5
    return Number.isInteger(saved?.step)&&saved.step>=0&&saved.step<labels.length?saved:null
  }catch{return null}
}
function rememberProgress(){
  try{
    sessionStorage.setItem(resumeKey(),JSON.stringify(demo?{step,demoTasks:current?.tasks.map(t=>t.id)}:{
      id:current?.id??null, revision:current?.revision??null, step, navVersion:2, reportChannel,
      cpAdvanced,changingRef,
      settings:dirty?cfg:null, motionDraft, pendingReference:pendingReference?.job||pendingReference?.ready?pendingReference:null, historySelection, taskEdits, url:resumeUrls(url), range, platformFilter, guideStep,
    }))
  }catch{}
}
function restoreTaskEdits(channel){
  if(!channel||channel.active)return
  for(const task of channel.tasks){
    if(!channel.storyReview&&task.state==='queued'&&Object.hasOwn(taskEdits,task.id)){
      Object.assign(task,taskEdits[task.id])
    }
  }
}
const say = message => {
  if($('.work-popup[open]')){
    const box=$('.work-popup[open] [role="alert"]')
    if(box){box.textContent=message;box.scrollIntoView({block:'nearest'});return}
  }
  clearTimeout(timer);$('#toast').textContent=message;timer=setTimeout(()=>$('#toast').textContent='',5500)}
async function request(path,data) {
  if(demo)throw Error('โหมดตัวอย่างใช้ข้อมูลจำลองเท่านั้น')
  const form=data instanceof FormData
  let r
  for(let attempt=0;attempt<3;attempt++){
    try{
      r=await fetch('/'+path,data?{method:'POST',headers:form?{}:{'Content-Type':'application/json'},body:form?data:JSON.stringify(data)}:{})
      if(r.status<500||data||attempt===2)break
    }catch{
      if(data||attempt===2)throw Error('กำลังรอการเชื่อมต่อกับโปรแกรม')
    }
    await new Promise(resolve=>setTimeout(resolve,500*(attempt+1)))
  }
  const body=await r.json()
  if(!r.ok) throw Error(body.error||'ตรวจข้อมูลอีกครั้ง')
  return body
}
async function working(fn) {
  if(busy)return
  busy=true
  document.querySelectorAll('main button,main input,main textarea,main select').forEach(b=>b.disabled=true)
  say('กำลังดำเนินการ…')
  try { await fn() } catch(e){say(e.message)}
  finally {
    busy=false
    if($('#toast').textContent==='กำลังดำเนินการ…')$('#toast').textContent=''
    draw()
  }
}
function choose(c,tab,saved,fromDraft=false) {
  kieError=''
  cpAdvanced=!!saved?.cpAdvanced
  changingRef=!!saved?.changingRef
  cpPane=''
  motionFilter=betaLooksTab
  current=c?structuredClone(c):null
  cfg=c?{...blank(),tone:'',...structuredClone(c.config)}:blank()
  pendingReference=null;historySelection={};motionDraft=null;keys={};url={};referenceFiles={};taskEdits={};dirty=false;creditPreview=undefined;facebookPages=c?.pages??(demo&&c?demoPages():[]);guideStep=0
  if(c?.pilotLab&&!c.active){
    const draft=c.pilotLab.config
    // A preview may predate changes to the account or posting schedule.
    for(const key of ['theme','directionSource','channelIdea','ideaCardsVersion','selectedDirections','referenceIds','motionReference',
      'directions','themeMode','template','motionName','cutStyle','tone','narration','narrationName','voice','low','high','seriesNotes']){
      if(fromDraft&&['voice','low','high'].includes(key))continue
      if(Object.hasOwn(draft,key))cfg[key]=structuredClone(draft[key])
    }
  }
  const options=availableAccounts()
  const savedId=cfg.facebook_account||(cfg.shared?'existing':c&&cfg.facebook_person?'channel:'+c.id:'')
  const account=options.find(row=>row.id===savedId)||(!c&&demo&&tab>0&&options.length===1?options[0]:null)
  if(account)chooseFacebook(account,true)
  if(cfg.name==='ช่องใหม่'&&!cfg.customName)cfg.name=''
  step=tab??(c?.draftStep||(c?4:0))
  dirty=false
  if(saved){
    reportChannel=saved.reportChannel||''
    range=Object.hasOwn(periods,saved.range)?saved.range:'all'
    platformFilter=saved.platformFilter??''
    if(Number.isInteger(saved.guideStep)&&saved.guideStep>=0&&saved.guideStep<kieGuide.length){
      guideStep=saved.guideStep
    }
    if((current?.revision??null)===saved.revision&&!current?.active){
      url=resumeUrls(saved.url)
      motionDraft=saved.motionDraft??null
      pendingReference=saved.pendingReference??null
      historySelection=saved.historySelection??{}
      if(saved.settings){
        cfg={...cfg,...saved.settings}
        const restoredAccount=options.find(row=>row.id===cfg.facebook_account)
        facebookPages=restoredAccount?.pages??(c?.config.facebook_account===cfg.facebook_account?c?.pages??[]:[])
        dirty=true
      }
      taskEdits=saved.taskEdits??{}
      restoreTaskEdits(current)
    }
  }
  if(step===1)restoreSharedFacebook()
  if([oldBase,base].includes(cfg.template)){cfg.template=defaultLook.text;cfg.motionName=defaultLook.name}
  if(storyPreset(cfg.template)&&saved?.cpAdvanced===undefined)cpAdvanced=true
  if(!cfg.cutStyle||cfg.cutStyle==='classic')cfg.cutStyle='brisk'
  cfg.motionMode='pick'
  const corrected=referenceHistory.find(row=>row.previousTheme&&row.previousTheme===cfg.theme)
  if(corrected&&!current?.active){cfg.theme=corrected.theme;dirty=true}
  if(voiceChoices.length&&!voiceChoices.some(v=>v.id===selectedVoice())&&!current?.active){
    cfg.voice='f';dirty=true
  }
  migrateStory()
  draw()
}
const paths = [
  "M3 10L12 3L21 10V21H15V14H9V21H3Z",
  "M16 8a4 4 0 1 1-8 0a4 4 0 1 1 8 0M4 21a8 6 0 0 1 16 0",
  "M4 7H20L21 21H3ZM8 10V6a4 4 0 0 1 8 0v4",
  "M3 4H21V20H3ZM3 17L9 11L15 17L18 14L21 17M16 8h.1",
  "M4 5H20M12 5V20M8 20H16",
  "M3 10L20 4V18L3 14ZM6 15L8 21H11L10 16",
  "M3 7H7M11 7H21M3 17H13M17 17H21M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  "M6 3L21 12L6 21Z",
  "M4 20V12M12 20V4M20 20V8",
  "M4 12H20M13 5L20 12L13 19",
  "M20 20L15 15M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0",
  "M12 4V20M4 12H20",
  "M4 12L10 18L21 5",
  "M9 6L15 12L9 18",
  "M4 9V4H9M15 4H20V9M4 15V20H9M15 20H20V15M3 12H21",
  "M20 20L15 15M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0M7 10h6M10 7v6",
  "M3 6h2c5 0 9 12 14 12h2m-4-4 4 4-4 4M3 18h2c2 0 3.5-1.6 5-3.5M14 9.5C15.5 7.6 17 6 19 6h2m-4-4 4 4-4 4",
]
const ic = (i) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[i]}"/></svg>`
const btn = (label, action, cl = "", disabled = false) =>
  `<button type="button" class="${cl}" data-do="${esc(action)}" ${disabled ? "disabled" : ""}>${label}</button>`
const pair = (a, b) => `<div class="pair">${a}${b}</div>`
const line = (a) => `<div class="line">${a}</div>`
const stack = (a) => `<div class="stack">${a}</div>`
const box = (a) => `<div class="block">${a}</div>`
const grid = (a, cl = "grid") => `<div class="${cl}">${a}</div>`
const title = (a, b = "") => `<div><h2>${a}</h2><small>${b}</small></div>`
const chip = (a) => `<span class="tag">${a}</span>`

function hero() {
  const hints=['เชื่อมเพจและ KIE','วันและเวลาโพสต์','ธีมและเสียงพากย์','จัดคิวและติดตามคลิป','สรุปการโพสต์']
  const map = labels.slice(1).map((label,index)=>btn(
    `<span class="num">${String(index+1).padStart(2,"0")}</span><b>${label}</b><small>${hints[index]}</small>`,
    "go:"+(index+1))).join("")
  const looks=studioLooks.slice(0,3)
    .filter(Boolean).map(row=>`<figure><img src="${esc(row.cover)}" alt="${esc(row.name)}" width="180" height="320" decoding="async"><figcaption>${esc(row.name)}</figcaption></figure>`).join('')
  return `<section class="hero affiliate-intro home-intro" aria-label="Auto Motion Post">
    <div class="home-intro-main">
      <div class="hero-in">
        <span class="badge">Auto Motion Post</span>
        <h1>ทำคลิป Motion ด้วย AI<br><span class="home-accent">ปั้นเพจให้คนติดตาม</span></h1>
        <span class="home-tagline">จาก 1 คน สู่กองทัพ 100 เพจ</span>
        <p>เลือกแนวช่อง ให้ AI เขียนบท ทำคลิปพร้อมเสียงพากย์และซับ แล้วโพสต์ลง Facebook, TikTok และ YouTube ตามเวลาที่ตั้งไว้</p>
        <div class="home-benefits"><span>✓ ไม่ต้องออกกล้อง</span><span>✓ ไม่ต้องตัดต่อเอง</span></div>
        <div class="line">${btn("＋ เริ่มสร้างช่อง","new","hot")}</div>
      </div>
      <div class="home-motion-preview" aria-label="ตัวอย่างเทมเพลตโมชั่น">${looks}</div>
    </div>
    <div class="hero-steps">${map}</div>
  </section>`
}

function avatar(config) {
  const image=config.cover||''
  if(/^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/.test(image)){
    return `<img src="${image}" alt="">`
  }
  if(pagePicture(config))return '<img referrerpolicy="no-referrer" src="'+esc(config.picture)+'" alt="">'
  return '<span>'+esc(Array.from(config.name||'ช่องใหม่')[0])+'</span>'
}

function projectTile(channel) {
  const {id,config,active,draftStep,warning}=channel
  const text=warning||(draftStep?'ตั้งค่าต่อ · '+labels[draftStep]:active?'กำลังทำงาน':'รอเริ่มงาน')
  const head='<span class="page-avatar">'+avatar(config)+'</span>'+
    '<span class="job-copy"><b>'+esc(config.name)+'</b>'+
    '<small class="orange">'+esc(text)+'</small></span>'
  return `<article class="job-tile">
    <button class="job" data-channel="${id}">${head}</button>
    <button aria-label="จัดการ ${esc(config.name)}" class="job-menu" data-manage="${id}" aria-controls="manage-${id}" aria-expanded="false">⋯</button>
    <div class="stack channel-tools" id="manage-${id}" hidden>
      <button data-channel="${id}" data-open="1">แก้ไขช่อง</button>
      <button data-channel="${id}" data-open="4">ตรวจรายการ Task</button>
      <button data-channel="${id}" data-open="copy">ทำสำเนาการตั้งค่า</button>
      ${demo?'':`<button class="delete-channel" data-delete-channel="${id}">ลบช่อง</button>`}
    </div>
    <div class="routine-strip"><small>${config.times.length} คลิป/วัน · ${config.times.map(esc).join(' / ')}</small>
    <button data-channel="${id}" data-open="${active?'stop':draftStep||4}">${active?'หยุด':draftStep?'ตั้งค่าต่อ ›':'เปิด ›'}</button></div>
  </article>`
}

function home() {
  const channels=(demo?[current].filter(Boolean):list).filter(Boolean)
  return hero()+'<div class="pair channels-head">'+title('ช่องของฉัน',channels.length?'เลือกช่องเพื่อทำต่อจากขั้นเดิม':'ยังไม่มีช่อง')+
    line((demo?'':btn('ถังขยะ','channelTrash'))+btn('＋ สร้างช่องใหม่','addChannel','outline'))+'</div>'+
    grid(channels.map(channel=>projectTile(channel)).join(''),'work')
}

let kieError=''
// Keep the password field out of the DOM when using the saved key. Browsers
// can autofill newly rendered fields and fire input even after a successful check.
const canUseGuideKey=()=>!demo&&guideWorkspace&&hasGuideKey&&!current?.hasKey
const usingSavedKey=()=>!!(current?.hasKey||canUseGuideKey())&&keys.kie===undefined
const kieReady=()=>demo||!!(usingSavedKey()&&current?.kieVerified&&!kieError)
const checkKeyHint='ตรวจสอบ KIE API Key ที่หน้าบัญชีก่อนดำเนินการต่อ'
function updateKeyGate(){
  const nextButton=$('#foot [data-act="next"]')
  if(step!==1||!nextButton)return
  const verified=kieReady()
  nextButton.disabled=!verified||!cfg.platforms?.length||!!current?.active
  const note=$('#kie-status')
  note.className=verified?'green':'orange'
  note.textContent=kieError||(verified?'ตรวจสอบสำเร็จ · คงเหลือ '+num(creditPreview??current?.balance??0)+' เครดิต':
    usingSavedKey()?'กดตรวจสอบเพื่อใช้คีย์ที่บันทึกไว้ ไม่ต้องกรอกซ้ำ':'กรอกคีย์แล้วกดตรวจสอบก่อนกดถัดไป')
}
function header(){
  const library=demo?'':'<button data-act="videoLibrary">▤ คลังวิดีโอ</button>'
  if(step===5){
    $('#credit').innerHTML=library
    return
  }
  $('#credit').innerHTML=step===0?'':chip(esc(cfg.name||'สร้างช่องใหม่'))+library+
    chip(!kieReady()?'รอตรวจสอบ KIE':creditPreview!=null||current?.balance!=null?'KIE <b class="orange">'+num(creditPreview??current.balance)+' เครดิต</b>':'บันทึกคีย์ KIE แล้ว')
}
function draw(){
  if((step===2||step===3)&&!kieReady()){
    step=1
    say(checkKeyHint)
  }
  if(step!==4||queueView.channel!==current?.id)queueView={channel:current?.id}
  header()
  $('#page').dataset.view=['home','account','schedule','concept','tasks','report'][step]
  $('#banner').innerHTML=(demo?'<div class="notice row">โหมดตัวอย่าง · ใช้ข้อมูลจำลอง'+(offlineDemo?'':'<button data-act="exit">ออกจากตัวอย่าง</button>')+'</div>':'')+
    (step&&step!==5&&current?.warning? `<div class="notice" role="status">${esc(current.warning)}</div>`:
      step&&step!==5&&current?.creditLow?'<div class="notice" role="status">เครดิต KIE ใกล้หมด กรุณาตรวจยอดในหน้าบัญชี</div>':'')
  $('nav').innerHTML=labels.map((label,i)=>btn(ic([0,1,6,3,4,8][i])+label,'go:'+i,i===step?'active':i<step?'past':'')).join('')
  const activeTab=$('nav .active')
  activeTab.setAttribute('aria-current','step')
  const rail=$('nav')
  if(rail.scrollWidth>rail.clientWidth)rail.scrollLeft=activeTab.offsetLeft-rail.offsetLeft-(rail.clientWidth-activeTab.offsetWidth)/2
  $('#page').innerHTML=[home,account,schedule,concept,tasks,report][step]()
  if(step!==3||current?.active)cpPane=''
  if(step===3)conceptPanel()
  if(step===4&&!demo&&current&&$('#day-tasks .task-row'))showTaskVersions(current.id)
  $('#foot').hidden=step===0
  $('#foot').innerHTML=`<button data-tab="${step===4?3:step-1}">‹ ย้อนกลับ</button><small>ขั้นที่ ${step} จาก ${labels.length-1} · ${labels[step]}</small>${
    step===5?'<button class="hot" data-tab="0">กลับหน้าแรก</button>':
    step===3&&current?.tasks.length?'<button data-tab="4">ดู Task เดิม ›</button>':
    step<3?`<button class="hot" data-act="next">${step===1&&!current?'สร้างช่องและถัดไป ›':'ถัดไป ›'}</button>`:'<span></span>'}`
  updateKeyGate()
  if(current?.active&&step>0&&step<4){
    document.querySelectorAll('#page input,#page textarea,#page select,#page button,#foot [data-act=next]').forEach(b=>b.disabled=true)
    $('#page').insertAdjacentHTML('afterbegin','<div class="notice row">ช่องกำลังทำงาน<button data-act="stop">หยุดช่อง</button></div>')
  }
  updateReferenceStatus()
  if(step===2||step===3)cost()
  rememberProgress()
}
const next=(_text,note='')=>note?`<small class="foot-note">${note}</small>`:''
function input(k,label,hint,type='text',extra=''){
  return `<div class="field"><label for="${k}">${label}</label><input id="${k}" data-key="${k}" type="${type}" value="${esc(cfg[k]??keys[k])}" placeholder="${esc(hint)}" ${extra}></div>`
}
const kieGuide = [
  ["kie_g1_signup.jpg", "สมัคร / ล็อกอิน", 'เข้า <a class="link" href="https://kie.ai" target="_blank" rel="noopener">kie.ai</a> กด <b>Get Started</b> มุมขวาบน แล้วล็อกอินด้วย Google'],
  ["kie_g2_explore.jpg", "เข้าหน้าจัดการ", "กดปุ่ม <b>Explore AI API</b>"],
  ["kie_g3_billing.jpg", "ไปที่ Billing", "กดเมนู <b>Billing</b> ทางซ้าย"],
  ["kie_g4_topup.jpg", "เติมเครดิต", "เลือกแพ็กเครดิต แล้วใส่เลขบัตรจ่ายเงิน · เครดิตไม่มีวันหมดอายุ"],
  ["kie_g5a_apikeys.jpg", "ไปที่ API Keys", "เติมเงินเสร็จแล้ว กดเมนู <b>API Keys</b> ทางซ้าย"],
  ["kie_g5_newkey.jpg", "สร้าง API Key", "กดปุ่ม <b>Create New Key</b> มุมขวาบน"],
  ["kie_g6_name.jpg", "ตั้งชื่อ key", "พิมพ์ชื่ออะไรก็ได้ เช่น <b>Auto Motion Post</b>"],
  ["kie_g7_days.jpg", "เลือกอายุ key", "เลือก <b>30 days</b>"],
  ["kie_g8_anyip.jpg", "เลือก Allow any IP", "เลื่อนลงมา แล้วเลือก <b>Allow any IP</b>"],
  ["kie_g9_create.jpg", "กด Create", "กด <b>Create</b> มุมขวาล่าง แล้ว<b>คัดลอก key ทันที</b> (เห็นได้ครั้งเดียว)"],
  ["kie_g10_paste.jpg", "วางแล้วตรวจสอบ", "กลับมาวาง key ในช่องด้านบน แล้วกด <b>ตรวจสอบ</b>"],
];
function kieInstructions(){
  const [image,title,description]=kieGuide[guideStep]
  return `<div class="block kie-guide"><h3>วิธีขอ KIE API Key</h3><div class="grid guide-layout">
  <ol>${kieGuide.map(([,name],i)=>`<li><button class="${i===guideStep?'on':''}" data-guide="${i}" ${i===guideStep?'aria-current="step"':''}>${esc(name)}</button></li>`).join('')}</ol>
  <div class="guide-card"><small>ขั้นที่ ${guideStep+1} จาก ${kieGuide.length}</small><h3>${esc(title)}</h3><p>${description}</p>
  ${image?`<img src="${image}" alt="ตำแหน่งปุ่ม ${esc(title)} ในหน้า KIE">`:''}</div></div>
  <div class="pair"><button data-guide="${Math.max(guideStep-1,0)}" ${guideStep===0?'disabled':''}>‹ ก่อนหน้า</button><button data-guide="${Math.min(guideStep+1,kieGuide.length-1)}" ${guideStep===kieGuide.length-1?'disabled':''}>ถัดไป ›</button></div></div>`
}
const pagePicture = p => /^(?:https:\/\/(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)\/|\/page-avatar\/[a-f0-9]{20}\.jpg$)/i.test(p?.picture || "") ? p.picture : ""
document.addEventListener('input',event=>{
  if(event.target.id!=='page-search')return
  const query=event.target.value.trim().toLowerCase()
  const panel=$('.page-list')
  let matches=0
  for(const button of panel.querySelectorAll('button[data-do]')){
    const row=facebookPages[Number(button.dataset.do.slice(5))]
    const visible=row&&(row.name.toLowerCase().includes(query)||row.id.includes(query))
    button.hidden=!visible
    if(visible)matches++
  }
  panel.scrollTop=0
  $('#page-count').textContent=matches+' / '+facebookPages.length
})
const pageOption = (p, i) => {
  const selected = p.id === cfg.facebook_page
  const picture = pagePicture(p)
    ? `<img src="${esc(p.picture)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : ""
  return `<button type="button" class="${selected ? "on" : ""}" data-do="page:${i}" aria-pressed="${selected}"><span class="page-avatar" aria-hidden="true"><span>${esc(Array.from(p.name || "?")[0])}</span>${picture}</span><span class="page-name">${esc(p.name)}</span><span class="page-check orange" aria-hidden="true">${selected ? "✓" : ""}</span></button>`
}
$('#page').addEventListener("error", (event) => {
  if (event.target.matches?.(".page-avatar img")) event.target.hidden = true
  if (event.target.matches?.("#channelPreview img")) event.target.remove()
}, true)
function channelForm(row) {
  const cover = row?.cover
  return `<div class="channel-form" data-channel="${esc(current?.id || "")}">
    <span id="channelPreview">${avatar(cfg)}</span>
    <label class="field">ชื่อช่อง<input id="projectName" data-key="name" maxlength="80" autocomplete="off" placeholder="ตั้งชื่อช่องคอนเทนต์ของคุณ" value="${esc(row?.customName || row?.name || "")}"></label>
    <div class="cover-row" role="group" aria-label="ชื่อและรูปโปรไฟล์">
      <b>ชื่อและรูปโปรไฟล์</b>
      <label><input type="radio" name="coverType" value="page" ${cover?"":"checked"}> ใช้รูปจากบัญชีที่เลือก</label>
      <label><input type="radio" name="coverType" value="file" ${cover?"checked":""}> อัปโหลดภาพเอง</label>
      <input id="channelFile" aria-label="เลือกรูปโปรไฟล์ช่อง" type="file" accept="image/jpeg,image/png,image/webp" ${cover?"":"hidden"}>
    </div>
  </div>`
}

const sampleAccounts=[
  {id:'demo-1',person:'บัญชีตัวอย่าง 1',get pages(){return demoPages()}},
  {id:'demo-2',person:'บัญชีตัวอย่าง 2',pages:[{id:'2000',name:'มุมเล่าเรื่อง'}]},
]
const sampleSocialAccounts=[
  {id:'demo-tiktok',platform:'tiktok',name:'แมวเล่าเรื่อง',handle:'@catstories',targetId:'demo-tiktok-owner',status:'ready'},
  {id:'demo-youtube',platform:'youtube',name:'แมวเล่าเรื่อง Channel',targetId:'UCdemoCatStories',status:'ready'},
]
function availableAccounts(){
  return demo?sampleAccounts:facebookAccounts
}
const availableSocialAccounts=platform=>(demo?sampleSocialAccounts:socialAccounts).filter(row=>row.platform===platform)
function destinationError(){
  if(!cfg.platforms?.length)return 'เลือกอย่างน้อย 1 แพลตฟอร์มที่จะโพสต์'
  if(cfg.platforms.includes('facebook')&&(!cfg.facebook_person||!cfg.facebook_page))return 'เชื่อม Facebook และเลือกเพจก่อนถัดไป'
  for(const platform of cfg.platforms.filter(p=>p==='tiktok'||p==='youtube')){
    const row=availableSocialAccounts(platform).find(a=>a.id===cfg.social_accounts?.[platform])
    if(!row||!row.targetId||cfg.social_targets?.[platform]!==row.targetId)return 'เชื่อมและเลือกบัญชี '+names[platform]+' ก่อนถัดไป'
    if(row.status!=='ready')return 'ตรวจสอบการเข้าสู่ระบบ '+names[platform]+' อีกครั้ง'
  }
  return ''
}
function chooseSocial(platform,row){
  cfg.social_accounts={...cfg.social_accounts,[platform]:row?.id||''}
  cfg.social_targets={...cfg.social_targets,[platform]:row?.targetId||''}
  cfg.accounts={...cfg.accounts,[platform]:row?.name||row?.handle||''}
  if(row&&!cfg.name){cfg.name=(row.name||row.handle||names[platform]).slice(0,80);cfg.profile=cfg.name}
  dirty=true
}
function updateSocial(row){
  socialInventoryVersion++
  const rows=demo?sampleSocialAccounts:socialAccounts
  const index=rows.findIndex(item=>item.id===row.id)
  if(index<0)rows.push(row)
  else rows[index]=row
}
const socialStatusText=row=>row?.status==='ready'?'พร้อม':row?'ตรวจสอบการเข้าสู่ระบบ':'ยังไม่เชื่อมบัญชี'
function refreshSocialStatus(){
  if(step!==1)return
  for(const platform of ['tiktok','youtube']){
    const selected=availableSocialAccounts(platform).find(row=>row.id===cfg.social_accounts?.[platform])
    const node=$(`[data-social-status="${platform}"]`)
    if(node){node.textContent=socialStatusText(selected);node.className=selected?.status==='ready'?'green':'orange'}
    const option=$(`#social-${platform} option:checked`)
    if(option&&selected)option.textContent=selected.name||selected.handle||names[platform]
  }
  const note=$('#connectionStatus')
  if(note)note.textContent=destinationError()
  updateKeyGate()
}
function socialAccountCard(platform){
  const enabled=cfg.platforms.includes(platform)
  const rows=availableSocialAccounts(platform)
  const selected=rows.find(row=>row.id===cfg.social_accounts?.[platform])
  const status=socialStatusText(selected)
  return `<section class="social-account-card ${enabled?'selected':''}" aria-label="บัญชี ${names[platform]}">
    <div class="pair"><label class="platform-choice"><input type="checkbox" data-platform-choice="${platform}" ${enabled?'checked':''} ${current?.active?'disabled':''}><b>${names[platform]}</b></label>
      <span data-social-status="${platform}" role="status" class="${selected?.status==='ready'?'green':'orange'}">${status}</span></div>
    ${enabled?`<label for="social-${platform}">บัญชีที่ใช้กับช่องนี้</label><select id="social-${platform}" data-social-account="${platform}" ${current?.active?'disabled':''}>
      <option value="">เลือกบัญชี ${names[platform]}</option>${rows.map(row=>`<option value="${esc(row.id)}" ${selected?.id===row.id?'selected':''}>${esc(row.name||row.handle||names[platform])}</option>`).join('')}</select>
      ${selected?`<small>${esc(selected.handle||selected.targetId)}</small>`:''}
      <div class="line"><button data-social-connect="${platform}" ${current?.active?'disabled':''}>＋ เชื่อมบัญชี</button>
        ${selected?`<button data-social-verify="${platform}" ${current?.active?'disabled':''}>ตรวจบัญชี</button><button data-social-connect="${platform}" data-social-reconnect="${esc(selected.id)}" ${current?.active?'disabled':''}>เข้าสู่ระบบอีกครั้ง</button>`:''}</div>`:''}
  </section>`
}
async function socialAccountAction(platform,verify=false,account=''){
  const id=verify?cfg.social_accounts?.[platform]:account
  const oldTarget=id&&cfg.social_targets?.[platform]
  const row=demo?sampleSocialAccounts.find(a=>a.platform===platform):await request('action/'+(verify?'socialVerify':'socialConnect'),{platform,account:id||undefined})
  if(!row?.id||row.platform!==platform)throw Error('ยืนยันบัญชี '+names[platform]+' ไม่ได้')
  updateSocial(row)
  if(verify&&oldTarget&&row.targetId!==oldTarget)throw Error('บัญชีปลายทางเปลี่ยน กรุณาเลือกบัญชี '+names[platform]+' อีกครั้ง')
  chooseSocial(platform,row)
  say(row.status==='ready'?'เชื่อม '+names[platform]+' · '+row.name+' แล้ว':'ตรวจสอบการเข้าสู่ระบบ '+names[platform]+' อีกครั้ง')
}
let accountLoading='',accountLoadNote=''
async function loadAccountPages(account){
  if(!account||demo||accountLoading)return
  const selected=account.id
  if(step!==1||current?.active||cfg.facebook_account!==selected||!cfg.platforms.includes('facebook'))return
  accountLoading=selected;accountLoadNote='กำลังโหลดเพจทุกหน้าและตรวจรหัสเพจ อาจใช้เวลาสักครู่…'
  draw()
  try{
    const row=await request('action/accountPages',{account:selected})
    updateFacebook(row)
    if(cfg.facebook_account===selected){
      facebookPages=row.pages||[]
      cfg.facebook_person=row.person||cfg.facebook_person
      if(cfg.facebook_page&&!facebookPages.some(p=>p.id===cfg.facebook_page))selectPage(undefined)
      const selectedPage=facebookPages.find(p=>p.id===cfg.facebook_page)
      if(selectedPage)selectPage(selectedPage)
      accountLoadNote=row.warning||(facebookPages.length?'':'บัญชีเชื่อมอยู่ แต่ยังไม่พบเพจที่ดูแล กดโหลดเพจใหม่เพื่อตรวจอีกครั้ง')
    }
  }catch(e){if(cfg.facebook_account===selected)accountLoadNote=e.message}
  finally{
    accountLoading=''
    if(cfg.facebook_account!==selected){
      accountLoadNote=''
    }
    if(step===1)draw()
  }
}
function restoreSharedFacebook(){
  if(demo||current||cfg.facebook_account||cfg.facebook_page||cfg.facebook_person||cfg.shared===false||
      !cfg.platforms?.includes('facebook')||facebookAccounts.length!==1)return
  const row=facebookAccounts[0]
  if(row.id!=='existing'||!row.shared)return
  // Only display the existing connection. The user still chooses the destination page.
  cfg.facebook_account=row.id
  cfg.facebook_person=row.person
  cfg.shared=true
  facebookPages=row.pages||[]
  accountLoadNote=''
}
function chooseFacebook(account, preservePage=false){
  if(cfg.facebook_account!==account?.id)accountLoadNote=account?.warning||''
  const pageId=preservePage?cfg.facebook_page:''
  cfg.facebook_account=account?.id||''
  cfg.shared=account?.id==='existing'
  cfg.facebook_person=account?.person||''
  facebookPages=account?.pages?.length?account.pages:preservePage?facebookPages:[]
  const selected=facebookPages.find(p=>p.id===pageId)
  if(selected||!preservePage||!pageId)selectPage(selected)
}
function updateFacebook(row){
  const list=availableAccounts()
  const index=list.findIndex(item=>item.id===row.id)
  if(index<0)list.push(row)
  else list[index]=row
}
function account(){
  const selected=availableAccounts().find(row=>row.id===cfg.facebook_account)
  if(!demo&&!current?.active&&!accountLoading&&!accountLoadNote&&selected&&
      cfg.platforms.includes('facebook')&&(selected.needsRefresh||!facebookPages.length)){
    setTimeout(()=>loadAccountPages(selected),0)
  }
  const s={pages:facebookPages}
  const saved=usingSavedKey()
  const kie=`<div class="block"><h3>เชื่อมต่อ KIE สำหรับแกะ Ref และเสียงพากย์</h3><div class="line key-row">
  ${saved?'<div>บันทึก KIE API Key แล้ว</div>':input('kie','KIE API Key','วาง API Key ที่นี่','password','autocomplete="off"')}
  <button class="hot" data-act="checkKey">${saved&&kieReady()?'ตรวจสอบอีกครั้ง':'ตรวจสอบ'}</button></div>
  <p id="kie-status" role="status"></p>
  <div class="pair account-actions"><a href="https://kie.ai/billing" target="_blank" rel="noopener">💳 เติมเครดิต</a>${current?.hasKey||canUseGuideKey()?`<button data-act="changeKey">${saved?'เปลี่ยน API Key':'ยกเลิกการเปลี่ยนคีย์'}</button>`:''}</div></div>
`
  return (
    '<div class="pair account-heading">'+
      title(
        esc(cfg.name || "สร้างช่องใหม่"),
        "เลือกแพลตฟอร์มและบัญชีที่จะโพสต์ แล้วเชื่อม KIE สำหรับผลิตคลิป",
      ) + '</div>' +
    channelForm(cfg) +
    grid(
      stack(box(
        "<h3>บัญชีของฉัน</h3>" +
          pair(`<label class="platform-choice"><input type="checkbox" data-platform-choice="facebook" ${cfg.platforms.includes('facebook')?'checked':''} ${current?.active?'disabled':''}><b>Facebook</b></label>`,cfg.platforms.includes('facebook')?btn('＋ เชื่อมบัญชี','login:ads'):'')+
          (cfg.platforms.includes('facebook')?
          '<label for="facebookAccount">บัญชีที่ใช้กับช่องนี้</label>'+
          '<select id="facebookAccount"><option value="">เลือกบัญชี Facebook</option>'+
          availableAccounts().map(row=>`<option value="${esc(row.id)}" ${row.id===cfg.facebook_account?'selected':''}>${esc(row.person)}</option>`).join('')+
          '</select>'+(accountLoadNote?'<small role="status">'+esc(accountLoadNote)+'</small>':''):''),
      ) + socialAccountCard('tiktok')+socialAccountCard('youtube')+kie) +
        (cfg.platforms.includes('facebook')?box(
          pair("<h3>เลือก 1 เพจ · "+s.pages.length+"</h3>", line(btn("โหลดเพจใหม่","reloadPages","",!cfg.facebook_person||!!accountLoading)+btn("＋ สร้างเพจด้วย AI", "newPage"))) +
            (s.pages.length
              ? '<div class="pair"><input type="search" id="page-search" placeholder="ค้นหาชื่อหรือรหัสเพจ" aria-label="ค้นหาชื่อหรือรหัสเพจ"><small id="page-count" role="status"></small></div><div class="page-list" role="group" aria-label="เพจที่คุณดูแล">' + s.pages.map(pageOption).join("") + '</div>'
              : "<small>" +
                (cfg.facebook_person
                  ? "ยังไม่พบเพจที่คุณดูแล"
                  : "รอเชื่อม Facebook เพื่อดึงเพจที่ดูแล") +
                "</small>"),
        ):box('<h3>หนึ่งคลิป หลายปลายทาง</h3><p>เลือกเฉพาะ TikTok หรือ YouTube ได้ ใช้คลิปเดียวกันส่งไปยังบัญชีที่เลือกและตรวจผลแยกกัน</p><small>เข้าสู่ระบบใน Chrome ที่โปรแกรมเปิดให้ บัญชีที่เชื่อมไว้เลือกใช้กับช่องคอนเทนต์อื่นได้</small>')),
      "grid account-layout",
    ) + '<div id="connectionStatus" role="status">'+esc(destinationError())+'</div>' + kieInstructions()
  )
}

const demoPages=()=>['แมวเล่าเรื่อง','รู้ไว้ก่อนนอน','เที่ยววันหยุด','ครัวบ้านเรา'].map((name,i)=>({name,id:String(1000+i)}))
function selectPage(p){
  cfg.facebook_page=p?.id||''
  cfg.accounts={...cfg.accounts,facebook:p?.name||''}
  if(cfg.platforms.includes('facebook')){
    cfg.profile=p?.name||''
    cfg.picture=pagePicture(p)
    cfg.name=cfg.customName||cfg.profile.slice(0,80)
  }
  dirty=true
}
async function ensureChannel(){
  if(!current){
    const config={...cfg,name:cfg.name||'ช่องใหม่'}
    current=demo?{id:'sample',config,tasks:[],draftStep:1}:await request('action/draft',{config,step:1})
    if(!demo)list=[current,...list]
  }
}
async function accountAction(action){
  const isLogin=action==='facebookLogin'
  if(!isLogin&&action==='facebookPages'&&!current){
    return loadAccountPages(availableAccounts().find(a=>a.id===cfg.facebook_account))
  }
  if(!isLogin)await ensureChannel()
  const note=$('#connectionStatus')
  note.textContent=isLogin?'เข้าสู่ระบบใน Chrome ที่เปิดขึ้น แล้วรอให้โปรแกรมตรวจบัญชี':'กำลังโหลดเพจ…'
  const result=demo?(isLogin?
    {id:'demo-'+(sampleAccounts.length+1),person:'บัญชีตัวอย่าง '+(sampleAccounts.length+1),pages:demoPages()}:
    {id:cfg.facebook_account,person:cfg.facebook_person,pages:facebookPages}):
    await request('action/'+action,{id:current?.id,facebook_account:cfg.facebook_account})
  const row={...result,id:isLogin?result.id:cfg.facebook_account}
  updateFacebook(row)
  chooseFacebook(row,!isLogin)
  accountLoadNote=result.warning||(!facebookPages.length?'บันทึกบัญชีแล้ว · กดโหลดเพจใหม่เพื่อตรวจอีกครั้ง':'')
  say(accountLoadNote||('พบ '+facebookPages.length+' เพจ · เลือกเพจที่จะโพสต์'))
}
const dialog=$('#aff9 dialog')
function popup(name, body) {
  $("#popup").innerHTML =
    pair(`<h2 id="dialogTitle">${name}</h2>`, btn("ปิด", "close")) +
    body +
    '<div id="notice" class="orange" role="alert" hidden></div>'
  if (!dialog.open) dialog.showModal()
}

let pageDraft={}
function newPage(){
  const s=pageDraft
  const field=(label,key,hint='')=>`<label class="field">${label}<input maxlength="${key==='bio'?220:75}" data-field="${key}" value="${esc(s[key])}" placeholder="${hint}"></label>`

    popup(
      "สร้างเพจด้วย AI",
      field("แนวเพจ", "topic", "เช่น เรื่องน่ารู้ของแมว") +
        btn("ให้ Codex คิดชื่อและคำอธิบาย", "brand") +
        field("ชื่อเพจ", "newName") +
        field("หมวดหมู่ Facebook", "category", "เช่น ครีเอเตอร์ดิจิทัล") +
        field("คำอธิบาย", "bio") +
        "<small>Codex สร้างรูปโปรไฟล์และภาพปก 2 ภาพให้ตรวจก่อนสร้างเพจจริง</small>" +
        btn("สร้างภาพตัวอย่างด้วย Codex", "createPage", "hot"),
    )

}
dialog.oninput=e=>{if(e.target.dataset.field)pageDraft[e.target.dataset.field]=e.target.value.trim()}
dialog.oncancel=e=>{if(busy)e.preventDefault()}
dialog.onclick=async e=>{
  const cmd=e.target.closest('button')?.dataset.do
  if(!cmd||busy)return
  if(cmd==='close')return dialog.close()
  if(cmd==='back')return newPage()
  const s=pageDraft
  const notice=$('#notice')
  notice.hidden=false
  busy=true
  try{
    if(!demo){
      await ensureChannel()
    }
    if(cmd==='brand'){
      if(!s.topic)throw Error('กรอกแนวเพจก่อน')
      notice.textContent='กำลังคิดชื่อและคำอธิบาย…'
      const result=demo?{name:s.topic+' เล่าได้ทุกวัน',bio:'ชวนคุยเรื่อง'+s.topic+' ผ่านคลิปสั้นทุกวัน'}:await request('action/brand',{id:current.id,topic:s.topic})
      Object.assign(s,{newName:result.name,bio:result.bio,category:s.category||'ครีเอเตอร์ดิจิทัล'})
      return newPage()
    }
    if(cmd==='createPage'){
      if(!s.newName||!s.bio||!s.category)throw Error('กรอกข้อมูลเพจให้ครบ')
      if(facebookPages.some(p=>p.name.trim()===s.newName))throw Error('มีเพจชื่อนี้อยู่แล้ว')
      notice.textContent='Codex กำลังวาดรูปโปรไฟล์และภาพปก…'
      const images=demo?null:await request('action/pagePreview',{id:current.id,name:s.newName,bio:s.bio,category:s.category})
      return popup(demo?'ยืนยันสร้างเพจตัวอย่าง':'ยืนยันสร้างเพจจริง',
        box('<h3>'+esc(s.newName)+'</h3>'+esc(s.category)+'<p>'+esc(s.bio)+'</p>')+
        (images?'<div class="page-art"><img alt="ภาพปก" src="'+esc(images.cover)+'"><img alt="รูปโปรไฟล์" src="'+esc(images.profile)+'"></div>':'')+
        '<small>'+ (demo?'จำลองเท่านั้น ไม่มีการสร้างเพจจริง':'สร้างเพจพร้อมภาพที่เห็นในบัญชี '+esc(cfg.facebook_person))+'</small>'+
        line(btn('แก้ไข','back')+btn(demo?'สร้างเพจตัวอย่าง':'สร้างเพจพร้อมรูปโปรไฟล์และภาพปก','confirmPage','hot')))
    }
    if(cmd==='confirmPage'){
      notice.textContent='กำลังตั้งค่าเพจและอัปโหลดภาพ…'
      const created={id:String(Date.now()),name:s.newName}
      const data=demo?{created,pages:[created,...facebookPages]}:await request('action/makePage',{id:current.id,facebook_account:cfg.facebook_account,confirm:true,name:s.newName,bio:s.bio,category:s.category})
      Object.assign(current,data)
      cfg.facebook_person=data.person||cfg.facebook_person
      facebookPages=current.pages=data.pages
      updateFacebook({id:cfg.facebook_account,person:cfg.facebook_person,pages:facebookPages})
      selectPage(data.pages.find(p=>p.id===data.created.id))
      dialog.close()
      draw()
      say('เลือกเพจ '+s.newName+' แล้ว')
    }
  }catch(err){notice.textContent=err.message}
  finally{busy=false}
}
let pendingReference=null
async function startAnalysis(field,stored,refresh=false){
  if(pendingReference)return
  const pending={field,direct:field==='theme'&&!cpAdvanced}
  try{
      if(demo)throw Error('เปิดโปรแกรมจริงเพื่อแกะคลิป')
      const file=stored?null:referenceFiles[field]
      const reference=stored|| (historySelection[field]?referenceHistory[Number(historySelection[field])]:null)
      if(!url[field]&&!file&&!reference)throw Error('ใส่ลิงก์หรือเลือกไฟล์ก่อน')
      const data=new FormData()
      data.set('field',field==='theme'?'studio':field);data.set('id',current?.id||'');data.set('url',stored?'':url[field]||'')
      if(refresh)data.set('refresh','1')
      if(file)data.set('video',file)
      if(reference&&(stored||!url[field]&&!file))data.set('reference',reference.id)

    pending.label=referenceLabel(file?.name||url[field]||reference?.name).slice(0,75)
    pendingReference=pending
    if(field==='template'){workPopup.close();draw()}
    if(pending.direct)draw();else updateReferenceStatus()
    const result=await request('action/analyze',data)
    if(pendingReference!==pending)return
    if(field==='theme'&&result.analysis&&step===3&&(pending.direct||cpPane==='theme'&&cfg.directionSource==='clip')){
      pending.ready=result
      return applyStudioReference(pending)
    }
    if(result.job){
      Object.assign(pending,result)
      updateReferenceStatus();rememberProgress()
    }else finishReference(pending,result)
  }catch(error){
    if(pendingReference&&pendingReference!==pending)return
    pendingReference=null
    if(pending.direct)draw()
    else {updateReferenceStatus();rememberProgress()}
    say(error.message)
  }
}
async function applyStudioReference(pending){
  if(!hasRefChannel()){draw();return say('เก็บผลวิเคราะห์แล้ว ตั้งค่าบัญชีเพื่อทดลองสร้างคลิป')}
  return working(async()=>{
    const result=await request('action/refStart',{id:current.id,revision:current.revision,config:cfg,reference:pending.ready.reference})
    if(pendingReference!==pending)return
    pendingReference=null
    delete url.theme
    delete referenceFiles.theme
    changingRef=false;cpAdvanced=false
    delete historySelection.theme
    applyStudioUpdate(result)
    say(result.pilotLab.studio.speech?'แกะภาพ บท และจังหวะตัดต่อแล้ว':'ไม่มีบทถอดเสียง ใช้ภาพและซับที่มองเห็น')
  })
}
function applyStudioUpdate(result,index=0){
  const lab=result.pilotLab
  if(lab.id!==current.pilotLab?.id){
    Object.assign(cfg,lab.config,{pickedDeck:lab.id,pickedIndex:index,pilotEdits:{},editStyle:false,toneTyping:false})
  }
  applyPilotUpdate(result)
}
async function sendStudioMessage(){
  const item=chosenEpisode(),message=$('#studio-message').value.trim()
  if(!message){$('#cp-error').textContent='พิมพ์สิ่งที่อยากปรับก่อน';return}
  const button=$('[data-act="studioSend"]')
  button.disabled=true;button.textContent='กำลังตอบ…'
  busy=true
  try{
    const result=await request('action/refChat',{id:current.id,revision:current.revision,config:cfg,deck:currentLab().id,
      index:item.index,title:item.title,story:item.story,pilotNotes:item.notes,message})
    applyStudioUpdate(result,result.pilotLab.studio.index??item.index)
    cpPane='refChat'
    draw()
  }catch(error){
    button.disabled=false;button.textContent='ส่ง'
    if($('#cp-error'))$('#cp-error').textContent=error.message
    else say(error.message)
  }finally{busy=false}
}
function applyReference(field,result,sourceLabel){
      if(field==='template'){
        if(!result.cover||!result.text?.trim())throw Error('สร้างปกไม่ได้ ลองอัปโหลด MP4 อีกครั้ง')
        motionDraft={text:result.text,cover:result.cover,name:''}
        delete referenceFiles.template
        delete url.template
        dirty=true;return
      }
      if(field==='ideas'){
        if(cfg.directionSource==='idea'){
          cfg.priorNames=priorIdeaNames()
          cfg.ideaCardsVersion=3
        }
        const rows=[...(cfg.directions||[])]
        const names=new Set(rows.map(row=>row.name.trim().toLocaleLowerCase()))
        for(const row of result.directions){
          const name=row.name.trim().toLocaleLowerCase()
          if(!names.has(name)){rows.push(row);names.add(name)}
        }
        cfg.directions=rows
      }else{
        const row={...result,theme:result.text,name:sourceLabel,id:result.reference}
        referenceHistory=[row,...referenceHistory.filter(r=>r.theme!==row.theme&&(!row.id||row.id!==r.id))]
        historySelection.theme="0"
        useStory(row)
        delete url.theme
        delete referenceFiles.theme
        if(result.notice)say(result.notice)
      }
      if(!cfg.theme)cfg.themeMode='pick'
      dirty=true;return
}
function updateReferenceStatus(){
  const box=$('#reference-status')||$('#cp-reference')
  if(!box)return
  const pending=pendingReference
  box.hidden=!pending
  const results=$('#direction-results')
  if(results)results.hidden=pending?.field==='ideas'
  const analyzeButtons=document.querySelectorAll('#page [data-act="analyze"],#page [data-act="suggest"]')
  if(!current?.active)analyzeButtons.forEach(button=>button.disabled=!!pending)
  if(!pending){box.replaceChildren();return}
  const title=pending.field==='ideas'?'แนวทางช่อง':pending.field==='theme'?'ภาพ เสียง และลำดับฉาก':'Motion Graphic'
  const status=pending.field==='ideas'?(pending.ready?'แนวทางพร้อมแล้ว':'กำลังคิดคอนเซปต์…'):pending.ready?'แกะ'+title+'เสร็จแล้ว':'กำลังแกะ'+title+'…'
  box.innerHTML=`<div class="block line" role="status" style="flex-wrap:wrap">
    <strong style="flex:1;min-width:180px">${pending.ready?'':'<i class="spinner orange" aria-hidden="true"></i> '}${status}</strong>
    ${pending.ready?'<button class="hot" data-act="useReference">ใช้ผลลัพธ์</button>':pending.job?'<button data-act="copyReference">คัดลอกคำขอ</button>':''}
    <button data-act="cancelReference">${pending.ready?'ปิด':'เลิกรอ'}</button></div>`
}
function finishReference(pending,result){
  if(pendingReference!==pending)return
  if(pending.field==='ideas'&&!sameDirectionRequest(pending)){
    pendingReference=null;updateReferenceStatus();rememberProgress();return
  }
  if(pending.field==='ideas'&&step===3&&!busy&&!document.activeElement?.matches('input,textarea')){
    applyReference('ideas',result)
    if(!cpPane)cpPane='theme'
    pendingReference=null
    draw()
    return
  }
  pending.ready=result
  updateReferenceStatus()
  rememberProgress()
}
async function checkReference(){
  const pending=pendingReference
  if(!pending?.job||pending.ready||busy||step!==3)return
  try{
    const result=await request('action/referenceResult',{job:pending.job})
    if(!result.pending)finishReference(pending,result)
  }catch(error){
    if(pending!==pendingReference)return
    say(error.message)
    pendingReference=null;updateReferenceStatus();rememberProgress()
  }
}
setInterval(checkReference,3000)
const verifiedLooksTab='เทมเพลตทั้งหมด'
const betaLooksTab='แนะนำ'
const betaLook=row=>!!storyPreset(row.text)||/^\[(OpusBoxBot|OpusPersonThinking|OpusStickmanRig|TypeBold|OpusPaperDiorama)\]/.test(row.text)
let motionFilter=betaLooksTab
function motionLibrary({options=conceptOptions('template'),selected=options.findIndex(r=>r.text===cfg.template),filter=motionFilter,task=false}={}){
  const group=r=>studioLooks.includes(r)?r.category:'ของฉัน'
  const available=options.filter(row=>!row.retired)
  const opusTab='Opus Motion'
  const tabs=[verifiedLooksTab,...(available.some(row=>!studioLooks.includes(row))?['ของฉัน']:[])]
  if(!tabs.includes(filter))filter=verifiedLooksTab
  const matches=(row,tab)=>tab===betaLooksTab?betaLook(row):tab===verifiedLooksTab?studioLooks.includes(row):
    tab===opusTab?row.opus:group(row)===tab
  const visible=options.map((_,i)=>i).filter(i=>!options[i].retired&&matches(options[i],filter))
  const priority=i=>storyPreset(options[i].text)?2:Number(!!options[i].opus)
  visible.sort((a,b)=>priority(b)-priority(a))
  if(task&&visible.includes(selected))visible.unshift(...visible.splice(visible.indexOf(selected),1))
  return `<div class="motion-tools"><div class="motion-tabs">${tabs.map(tab=>`<button type="button" data-look-filter="${tab}" aria-pressed="${tab===filter}">${tab}<span class="look-count">${available.filter(row=>matches(row,tab)).length}</span></button>`).join('')}</div>
    ${task?'':'<button type="button" data-act="newMotion">＋ สร้างเทมเพลต</button>'}</div>
    <div class="motion-library">${visible.map(i=>{
      const row=options[i],on=i===selected
      return `<div class="look-tile">
        <button type="button" class="choice motion-card ${on?'on':''}" aria-pressed="${on}" data-motion-index="${i}">
        ${lookPicture(row)}
        <span>${esc(row.name)}${directedLook(row)?'<small class="look-source">เปลี่ยนฉากตามบท</small>':row.opus?'<small class="look-source">ภาพแทรกตามบท</small>':''}</span>${on?'<i aria-hidden="true">✓</i>':''}</button>
        <button type="button" data-look-zoom="${i}" aria-label="ขยาย ${esc(row.name)}">⤢ ขยาย</button></div>`
    }).join('')}</div>
    ${visible.length?'':'<p>เทมเพลตที่คุณสร้างจะอยู่ที่นี่</p>'}
    ${task?'':`<small class="motion-current">${selected<0?'เลือกเทมเพลตใหม่สำหรับงานถัดไป':'เลือกอยู่ · '+esc(options[selected].name)}</small>`}`
}
function chooseLook(index){
  const row=conceptOptions('template')[Number(index)]
  if(!row||row.retired||current?.active)return
  const preset=storyPreset(row.text),previous=storyPreset(cfg.template)
  cpAdvanced=true;changingRef=false
  if(preset){
    if((!cfg.theme?.trim()&&!cfg.selectedDirections?.length)||(previous&&cfg.theme===previous.theme)){
      cfg.theme=preset.theme;cfg.selectedDirections=[preset.theme];cfg.directionSource='manual'
    }
    if(!cfg.editStyle&&(!cfg.narration||cfg.narration===oldBase||cfg.narration===previous?.style)&&!currentLab()?.items?.length){
      cfg.narration=preset.style;cfg.narrationName=row.name
    }
  }
  cpPane=''
  cfg.template=row.text;cfg.motionName=row.name;cfg.motionMode='pick'
  dirty=true;rememberProgress()
  if(workPopup.open)workPopup.close()
  draw()
}
function motionEditor(editing){
  if(!editing)return '<div id="motion-picker">'+motionLibrary()+'</div>'
  if(motionDraft)return `<div class="motion-result">
    <img src="${esc(motionDraft.cover)}" alt="ปกจากคลิปอ้างอิง">
    <div class="stack">
      <label class="field">ชื่อเทมเพลต<input id="template-name" maxlength="80" placeholder="ตั้งชื่อเทมเพลต" value="${esc(motionDraft.name)}"></label>
      <div class="line"><button class="hot" data-act="saveMotion">บันทึกเทมเพลต</button>
      <button data-act="resetMotion">เปลี่ยนคลิป</button></div>
    </div></div>`
  return referencePicker('template')+`<div class="motion-source">
    <label class="field">URL คลิปอ้างอิง<input type="url" data-reference-url="template" value="${esc(url.template||'')}" placeholder="https://…"></label>
    <span>หรือ</span>
    <label class="motion-upload"><input type="file" data-reference-file="template" accept=".mp4,video/mp4"><span>${esc(referenceFiles.template?.name||'↑ อัปโหลด MP4 · สูงสุด 80 MB')}</span></label>
    <button class="hot" data-act="analyze" data-field="template">แกะ</button>
    <small>ใช้เครดิต KIE · GPT 6.3 Astra</small>
  </div>`
}
function ideaKey(c){
  return JSON.stringify([c.directionSource||'idea',c.channelIdea||'',c.theme,c.selectedDirections||[],(c.directions||[]).map(r=>[r.name,r.scope,r.angles]),c.narration,c.tone||''])
}
function clipKey(c){
  return JSON.stringify([ideaKey(c),c.template,c.motionReference||'',c.voice,c.cutStyle,c.low,c.high,c.seriesNotes||''])
}
function currentLab(){
  const lab=current?.pilotLab
  return lab&&ideaKey(lab.config)===ideaKey(cfg)?lab:null
}
function chosenEpisode(){
  const lab=currentLab()
  if(!lab)return null
  const pilot=current.pilot
  const index=cfg.pickedDeck===lab.id?cfg.pickedIndex:lab.studio?.index??(pilot?.deck===lab.id?pilot.index:0)
  const row=lab.items[index]
  if(!row)return null
  const last=pilot?.deck===lab.id&&pilot.index===index&&(pilot.ideaVersion||0)===(row.editVersion||0)?pilot:null
  const edit=cfg.pilotEdits?.[lab.id+'-'+index]
  const title=edit?.title??last?.title??row.title
  const story=edit?.story??last?.story??row.story
  const notes=edit?.notes??last?.pilotNotes??row.pilotNotes??''
  const match=last&&clipKey(cfg)===clipKey(lab.config)&&last.title===title&&last.story===story&&last.pilotNotes===notes
  return {...row,title,story,notes,index,match,last,ready:match&&last.state==='ready'}
}
function durationBounds(){
  const low=Number(cfg.low),high=Number(cfg.high)
  return Number.isInteger(low)&&Number.isInteger(high)&&low>=15&&high<=180&&low<=high?[low,high]:null
}
function durationHint(){
  const bounds=durationBounds()
  if(!bounds)return 'เลือกช่วง 15–180 วินาทีเป็นจำนวนเต็ม โดยสั้นสุดไม่เกินยาวสุด'
  const [low,high]=bounds
  return low===high?'ทุกคลิป '+low+' วินาที':'สุ่มแต่ละคลิป '+low+'–'+high+' วินาที · ใช้ครบช่วงก่อนสุ่มซ้ำ'
}
function voiceDurationFields(){
  const voice=selectedVoice()
  const voices=voiceChoices.length?voiceChoices:[{id:defaultVoices.m,name:'Liam'},{id:defaultVoices.f,name:'Jessica'}]
  return `        <div><label for="voice">เสียงพากย์ไทย</label><div class="line"><select id="voice" data-key="voice">${voices.map(v=>`<option value="${esc(v.id)}" ${v.id===voice?'selected':''}>${esc(v.name)}</option>`).join('')}</select>
        <button data-act="voicePreview" title="ฟังตัวอย่าง" aria-label="ฟังตัวอย่างเสียง">▷</button></div><small id="voice-note">${esc(voices.find(v=>v.id===voice)?.note||'')}</small></div>
        <div><small>ความยาว (วินาที)</small><div class="line">${['low','high'].map((k,i)=>`<input type="number" aria-label="${i?'ยาวสุด':'สั้นสุด'}" min="15" max="180" value="${esc(cfg[k])}" data-key="${k}">`).join('–')}</div><small id="duration-hint" aria-live="polite">${durationHint()}</small></div>`
}
function referenceStudio(){
  const studio=currentLab()?.studio
  return studio&&studio.reference===cfg.motionReference&&cfg.template?.startsWith('[Reference] ')?studio:null
}
function quickPresets(){
  if(current?.active||pendingReference||current?.pilot&&previewBusy(current.pilot))return ''
  const cards=studioLooks.map((row,i)=>row===defaultLook||storyPreset(row.text)?
    `<button type="button" data-motion-index="${i}">${lookPicture(row)}<span>${esc(row.name)}<small>${storyPreset(row.text)?.hint||'เลือกแนวทาง แล้วให้ตัวละครเล่าเรื่อง'}</small></span></button>`:'').join('')
  return `<div class="pair"><b>ใช้เทมเพลตได้ทันที</b><small>ไม่ต้องแกะ Ref</small></div><div class="cp-presets">${cards}</div>`
}
function refSourcePanel(){
  const s=referenceStudio()
  const locked=pendingReference||current?.pilot&&previewBusy(current.pilot)
  const controls=locked?'disabled':''
  if(s&&!changingRef){
    return `<div class="pair"><h2>คลิปต้นแบบ <span class="orange">Ref</span></h2>
      <button class="cp-link" data-act="changeRef" ${controls}>เปลี่ยนคลิป</button></div>
      <div class="cp-source-summary"><video controls playsinline preload="metadata" aria-label="วิดีโอต้นแบบ" src="/reference-video/${esc(s.reference)}#t=0.1"></video>
        <div><b>${esc(cfg.theme)}</b><p>${esc(s.summary)}</p>
        <small>${s.speech?'วิเคราะห์ภาพและบทถอดเสียง':'ไม่มีบทถอดเสียง · ใช้ภาพและซับที่มองเห็น'}</small>
        <small>${s.model==='gpt-6-3-astra'?'KIE · GPT 6.3 Astra':'ผลวิเคราะห์เดิม'}</small>
        <button class="cp-link" data-act="refreshRef" ${controls}>แกะใหม่ด้วย 6.3 Astra · ใช้เครดิต KIE</button></div></div>
      <button class="cp-link cp-analysis" data-pane="breakdown">▸　ดูผลวิเคราะห์และลำดับฉาก · ${s.shots.length} ช็อต</button>`
  }
  const saved=referenceHistory.find(r=>r.id===cfg.motionReference)
  return `<div class="pair"><h2>คลิปต้นแบบ <span class="orange">Ref</span></h2>
    ${s?'<button class="cp-link" data-act="keepRef">ใช้คลิปเดิม</button>':referenceHistory.some(r=>r.id)?'<button class="cp-link" data-pane="refLibrary">เลือกจากคลัง ›</button>':''}</div>
    <label class="cp-drop"><input type="file" data-reference-file="theme" accept="video/mp4,.mp4" ${controls}>
      <b>${esc(referenceFiles.theme?.name||'↑　ลากวิดีโอมาวาง หรือคลิกเพื่อเลือก')}</b><small>MP4 ไม่เกิน 80 MB</small></label>
    <label>หรือวางลิงก์คลิป<input type="url" data-reference-url="theme" value="${esc(url.theme||'')}" placeholder="Instagram, TikTok, Facebook หรือ YouTube" ${controls}></label>
    ${saved&&!s&&!referenceFiles.theme&&!url.theme?`<button class="cp-link" data-use-ref="${esc(saved.id)}">ใช้ต้นแบบเดิมของช่องนี้ ›</button>`:''}
    <button class="hot" data-act="analyze" data-field="theme" ${controls}>แกะคลิปต้นแบบ　→</button>`
}
function waitingForRef(){
  const result=pendingReference?.ready?.analysis
  const pending=pendingReference?.field==='theme'
  return `<div class="pair"><h2>คลิปทดลอง</h2><small class="cp-status">${result?'วิเคราะห์แล้ว':pending?'กำลังวิเคราะห์':'รอคลิปต้นแบบ'}</small></div>
    <div class="cp-media"><div class="cp-ref-empty">
    ${pending&&!result?'<i class="spinner orange"></i>':'<svg viewBox="0 0 48 56" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="7" y="2" width="34" height="52" rx="7"/><path d="M20 21l11 7-11 7z" fill="currentColor"/></svg>'}
    <b>${result?esc(result.episodes[0].title):pending?'กำลังอ่านภาพและถอดเสียง':'เรื่องใหม่ของคุณจะแสดงที่นี่'}</b>
    <small>${result?esc(result.episodes[0].story):pending?'ครั้งแรกอาจใช้เวลาสักครู่เพื่อดาวน์โหลดโมเดลถอดเสียง':'ระบบจะใช้วิธีเล่า ภาพ และจังหวะจาก Ref<br>แล้วเปลี่ยนเรื่องกับตัวละครให้เข้ากัน'}</small></div></div>
    <div class="cp-actions">${result&&!hasRefChannel()?'<button class="hot" data-tab="1">ตั้งค่าบัญชีเพื่อทดลองสร้าง ›</button>':'<button disabled>ปรับในแชท</button><button disabled class="hot">▷　ทดลองสร้างคลิป</button>'}</div>`
}
function hasRefChannel(){
  return current?.id&&!destinationError()
}
function channelMapGuide(){
  return cfg.directionSource==='manual' && cfg.template?.startsWith('[MapDocumentary]') &&
    !cfg.motionReference && !cfg.referenceIds?.length && current?.mapGuide?.theme===cfg.theme ? current?.mapGuide : null
}
function guideLabel(ref){
  return ref?'<small>Ref · '+esc(ref.name)+'<br>'+esc(ref.focus)+'</small>':''
}
function concept(){
  if(cpAdvanced)return classicConcept()
  return `<div class="pair cp-title"><h2>คอนเซปต์ช่อง</h2><small>คลิปทดลองเก็บในคลังเท่านั้น</small></div>
    <div id="cp-reference" hidden></div>
    <div class="cp-layout cp-ref-layout">
      <section class="block cp-settings">
        ${guideLabel(channelMapGuide())}
        ${quickPresets()}
        ${refSourcePanel()}
        <div class="cp-grid">${voiceDurationFields()}</div>
        <div class="pair cp-bottom"><small id="cost"></small><button class="cp-link" data-act="advancedConcept">ออกแบบเอง ›</button></div>
      </section>
      <section id="pilot-card" class="block">${pilotCard()}</section>
    </div><div id="cp-panel"></div>`
}
function classicConcept(){
  const selected=cfg.selectedDirections||[]
  const [name,...scope]=(selected[0]||'เลือกแนวทางช่อง').split(' · ')
  const card=directionRows().find(r=>directionValue(r)===selected[0])
  const tags=selected.length>1?selected.slice(1).map(v=>v.split(' · ')[0]):card?.angles?.split('|')||[]
  const look=conceptOptions('template').find(r=>r.text===cfg.template)
  const ref=channelMapGuide()
  const fromRef=k=>ref&&(!cfg[k]||cfg[k]===ref.previous?.[k])
  const tone=fromRef('tone')?'ตาม Ref':tones.find(t=>t.value===cfg.tone)?.name||(cfg.tone?'โทนที่เขียนเอง':'ตามวิธีเล่า')
  const style=fromRef('narration')?'ตาม Ref':cfg.editStyle?'เขียนเอง':styleOptions().find(r=>r[2]===cfg.narration)?.[0]||cfg.narrationName||'เลือกวิธีเล่า'
  const field=(label,pane,text)=>`<div><small>${label}</small><button class="cp-select" data-pane="${pane}"><span>${esc(text)}</span>⌄</button></div>`
  return `<div class="pair cp-title"><h2>คอนเซปต์ช่อง</h2><button data-act="advancedConcept">‹ กลับไปใส่ Ref</button></div>
  <div id="cp-reference" hidden></div>
  <div class="cp-layout">
    <section class="block cp-settings">
      <div class="pair"><b>แนวทางช่อง</b><button class="cp-link" data-pane="theme">เลือกแนวทาง ›</button></div>
      <button class="cp-topic" data-pane="theme"><b>${esc(name)}${selected.length>1?' · '+selected.length+' แนว':''}</b>
        <small>${esc(scope.join(' · ')||(selected.length?'แก้ไขหรือเพิ่มแนวทาง':'จากไอเดีย · จากคลิป · พิมพ์เอง'))}</small></button>
      ${tags.length?`<div class="cp-tags">${tags.slice(0,4).map(t=>`<span>${esc(t)}</span>`).join('')}${tags.length>4?`<span>+${tags.length-4}</span>`:''}</div>`:''}
      ${guideLabel(ref)}
      <div class="cp-grid">
        ${field('วิธีเล่าเรื่อง','style',style)}${field('โทนการเล่า','tone',tone)}
        <div><small>Motion Graphic</small><button class="cp-select" data-pane="motion">${look?.cover?lookPicture(look):''}<span>${esc(look?.name||'เลือกเทมเพลต')}</span>⌄</button></div>
        <div><small>จังหวะตัดต่อ</small><div class="cp-cuts">${[['calm','ช้า'],['brisk','กลาง'],['rapid','เร็ว']].map(([id,text])=>`<button class="${cfg.cutStyle===id?'on':''}" aria-pressed="${cfg.cutStyle===id}" data-cut="${id}">${text}</button>`).join('')}</div></div>
        ${voiceDurationFields()}
      </div>
      ${storyPreset(cfg.template)===storyPresets.MapDocumentary?'<small>ใช้ชื่อสถานที่สาธารณะและพิกัดเพื่อค้นภาพและเส้นทางจาก Wikimedia, Esri และ OSRM เมื่อสร้างคลิป</small>':''}
      <div class="pair cp-bottom"><div><b>คลิปทดลอง 1 ตอน</b><small id="cost"></small></div><button data-pane="notes">ตั้งค่าเพิ่มเติม${cfg.seriesNotes?' ✓':''}</button></div>
    </section>
    <section id="pilot-card" class="block">${pilotCard()}</section>
  </div><div id="cp-panel"></div>`
}
function clipUrl(channel,task){
  const version=task.clipVersion?'?v='+encodeURIComponent(task.clipVersion):''
  return '/clip/'+encodeURIComponent(channel.id)+'/'+encodeURIComponent(task.id)+version
}
function ideaStartCard(thinking){
  const look=conceptOptions('template').find(r=>r.text===cfg.template)
  const ready=!!cfg.theme
  const status=thinking?'กำลังคิดบท':ready?'รอคิดบท':'รอเลือกแนวทาง'
  return `<div class="pair"><h2>คอนเซปต์เรื่อง</h2><small class="cp-status cp-wait">${status}</small></div>
    <div class="cp-media cp-start" role="status">
      <div class="cp-stack" aria-hidden="true">${look?.cover?lookPicture(look):'<b>10</b>'}</div>
      <h3>${thinking?'กำลังคิดคอนเซปต์ 10 เรื่อง…':'คอนเซปต์ 10 เรื่อง'}</h3>
      <small>${thinking?'เมื่อพร้อมแล้วจะเปิดรายการให้เลือก':ready?'กดคิดบทเพื่อดูชื่อเรื่องและเรื่องย่อ แล้วเลือก 1 เรื่องมาทดลองสร้างคลิป':'เลือกแนวทางช่อง แล้วตั้งค่าวิธีเล่าและโทนก่อนกดคิดบท'}</small>
    </div>
    <div class="cp-actions">${thinking?'<button class="hot" disabled><i class="spinner"></i> กำลังคิดบท…</button>':
      ready?'<button class="hot" data-pilot="think">คิดบท</button>':'<button class="hot" data-pane="theme">เลือกแนวทางช่อง ›</button>'}</div>`
}
// Some embedded browsers play audio and controls but omit the video layer.
// Paint decoded frames into the page, keeping the native clock and controls.
function paintClip(event){
  const video=event.target
  if(!video.matches?.('.cp-media video, #monitor-view video, .library-card video, .task-poster video, .version-frame video, .version-player') ||
     !video.videoWidth || !video.isConnected)return
  if(video.previousElementSibling?.classList.contains('clip-frame'))return
  const frame=document.createElement('canvas')
  frame.className='clip-frame'
  frame.setAttribute('aria-hidden','true')
  const context=frame.getContext('2d',{alpha:false,willReadFrequently:true})
  if(!context)return
  const maxEdge=video.controls?1280:384
  const scale=Math.min(1,maxEdge/Math.max(video.videoWidth,video.videoHeight))
  frame.width=Math.round(video.videoWidth*scale)
  frame.height=Math.round(video.videoHeight*scale)
  const draw=()=>{
    if(video.isConnected && video.readyState>=2)
      context.drawImage(video,0,0,frame.width,frame.height)
  }
  let pending=false
  function update(){
    pending=false
    draw()
    schedule()
  }
  function schedule(){
    if(pending || !video.isConnected || video.paused || video.ended)return
    pending=true
    if(video.requestVideoFrameCallback)video.requestVideoFrameCallback(update)
    else requestAnimationFrame(update)
  }
  draw()
  video.before(frame)
  // The embedded player can fire loadeddata before the first frame is painted.
  video.requestVideoFrameCallback?.(draw)
  requestAnimationFrame(draw)
  video.addEventListener('canplay',draw,{once:true})
  video.addEventListener('playing',schedule)
  for(const name of ['pause','seeked','ended','loadeddata'])video.addEventListener(name,draw)
  schedule()
}
document.addEventListener('loadeddata',paintClip,true)

function pilotCard(){
  const item=chosenEpisode(),pilot=current?.pilot
  const loading=pilot&&previewBusy(pilot)
  const waiting=pilot?.preview==='waiting'
  const direct=!cpAdvanced
  if(direct&&!loading&&(changingRef||!referenceStudio()||!item))return waitingForRef()
  const thinking=ideaRequests.has(current?.id)
  if(!loading&&(thinking||!item))return ideaStartCard(thinking)
  const batch=currentLab()?.editor
  const title=batch?(batch.proposal?'ตรวจฉบับใหม่':'กำลังปรับทั้งชุด'):loading?(waiting?previewWaitLabel(pilot):'กำลังสร้าง'):previewFailed(item?.last)?'สร้างไม่สำเร็จ':item?.ready?`เก็บในคลังแล้ว · ${pilot.seconds} วิ.`:item?.last?.preview==='paused'?'หยุดแล้ว':item?'ร่างเรื่อง':'ยังไม่มีคลิป'
  const media=loading?`<div role="status">${waiting?'<span aria-hidden="true">◷</span>':'<i class="spinner orange"></i>'} ${esc(pilot.stopRequested?'กำลังหยุด':pilot.previewNote||pilot.renderRecovery?.note)}</div>`:
    item?.ready?`<video playsinline controls preload="metadata" aria-label="คลิปทดลองล่าสุด" src="${clipUrl(current,pilot)}"></video>`:
    `<div class="cp-text"><small>${esc(item.angle||item.direction.split(' · ')[0])}</small><h3>${esc(item.title)}</h3><p>${esc(item.story)}</p>
        ${item.last?.preview==='paused'?`<small class="orange">${esc(item.last.previewNote)}</small>`:''}</div>`
  return `<div class="pair"><h2>${direct?'คลิปทดลอง':'ตัวอย่าง Content'}</h2><small class="cp-status">${esc(title)}</small></div>
    ${item?`<button class="cp-picker" data-pilot="ideas" ${loading?'disabled':''}><span>ไอเดีย ${String(item.index+1).padStart(2,'0')} · ${esc(item.angle||item.title)}</span><b>${direct?'เปลี่ยนเรื่อง':'ดู '+currentLab().items.length+' เรื่อง'} ›</b></button>`:''}
    <div class="cp-media">${media}</div>
    ${item?.ready?`<b>${esc(item.title)}</b> <a class="orange" download="motion-${pilot.id}.mp4" href="${clipUrl(current,pilot)}">ดาวน์โหลด MP4</a>`:''}
    <div class="cp-actions">${batch?'':loading?`<button data-pilot="monitor">ดูการทำงาน</button><button data-pilot="stop" ${pilot.stopRequested?'disabled':''}>หยุดและแก้ไข</button>`:
       `${!direct?`<button data-pilot="refresh" ${currentLab().items.some(row=>row.editor)?'disabled':''}>คิดบทใหม่</button><button data-pane="edit">แก้ไข</button>`:''}
        ${item&&currentLab().studio&&cfg.template.startsWith('[Reference] ')?'<button data-pane="refChat">ปรับในแชท</button>':''}
        ${item?.ready?'<button class="hot" data-pilot="approve">'+(direct?'สร้าง Task →':'วางคิวเรื่องอื่น ›')+'</button>':`<button class="hot" data-pilot="create">${direct?'▷　ทดลองสร้างคลิป':'ทดลองสร้างต้นแบบ'}</button>`}`}</div>`
}
function refreshPilotCard(){
  const box=$('#pilot-card')
  if(!box||current?.active)return
  for(const button of document.querySelectorAll('[data-act="changeRef"],[data-act="refreshRef"]')){
    button.disabled=!!(busy||pendingReference||current?.pilot&&previewBusy(current.pilot))
  }
  box.innerHTML=pilotCard()
}
function ideaChatView(row,index){
  const edit=row.editor
  if(!edit)return `<button data-idea-chat="discuss" data-idea-index="${index}">ปรับ</button>`
  if(edit.proposal)return `<div class="cp-chat-result"><b>ฉบับใหม่พร้อมตรวจ</b><h3>${esc(edit.proposal.title)}</h3><p>${esc(edit.proposal.story)}</p><button class="hot" data-idea-chat="accept" data-idea-index="${index}">ใช้ฉบับนี้</button><button data-idea-chat="cancel" data-idea-index="${index}">ใช้เรื่องเดิม</button></div>`
  return `<div class="cp-chat-result"><small role="status">${edit.delivery==='sending'?'กำลังส่งเข้าแชท…':edit.delivery==='manual'?'ส่งเข้าแชทไม่สำเร็จ กดส่งอีกครั้ง':'ส่งเข้าแชทแล้ว คุยต่อในแชทนี้ได้เลย'}</small>${edit.delivery==='manual'?`<button data-idea-chat="discuss" data-idea-index="${index}">ส่งเข้าแชทอีกครั้ง</button>`:''}<button data-idea-chat="cancel" data-idea-index="${index}">ใช้เรื่องเดิม</button></div>`
}
function displayedIdeas(lab){
  const pilot=current.pilot
  return lab.items.map((row,n)=>{
    const last=pilot?.deck===lab.id&&pilot.index===n&&(pilot.ideaVersion||0)===(row.editVersion||0)?pilot:null
    const edit=cfg.pilotEdits?.[lab.id+'-'+n]||last
    return edit&&(edit.story!==row.story||edit.title!==row.title)?{...row,title:edit.title,story:edit.story,opening:''}:row
  })
}
function ideaBatchActions(lab){
  const edit=lab?.editor
  if(!edit){
    const lock=lab?.items.some(row=>row.editor)?'disabled':''
    return `${lab?.items.length===10?`<button data-idea-batch="discuss" ${lock}>ปรับทั้งหมด</button>`:''}<button data-pilot="refresh" ${lock}>คิดใหม่ 10 เรื่อง</button>`
  }
  const cancel='<button data-idea-batch="cancel">ใช้ชุดเดิม</button>'
  if(edit.proposal)return `<small role="status">ฉบับใหม่ · 10 เรื่อง</small>${cancel}<button class="hot" data-idea-batch="accept">ใช้ทั้ง 10 เรื่อง</button>`
  const retry=edit.delivery==='manual'
  const status=retry?'ส่งเข้าแชทไม่สำเร็จ':edit.delivery==='sending'?'กำลังส่ง 10 เรื่องเข้าแชท…':'ส่งทั้ง 10 เรื่องแล้ว คุยต่อในแชทได้เลย'
  return `<small role="status">${status}</small>${cancel}${retry?'<button data-idea-batch="discuss">ส่งอีกครั้ง</button>':''}`
}
async function editIdeaInChat(op,index){
  if(demo)return say('เปิดโปรแกรมจริงเพื่อคุยแก้เรื่อง')
  const lab=currentLab(),batch=index===undefined
  if(!lab||busy)return
  const rows=displayedIdeas(lab)
  const target=batch?lab:rows[index]
  if(!target)return
  const preview=batch?cpPreview:index
  const payload=batch?{scope:'all',items:rows.map(({title,story})=>({title,story}))}:{index,title:target.title,story:target.story}
  await working(async()=>{
    const result=await request('action/pilotStoryEdit',{id:current.id,revision:current.revision,deck:lab.id,op,...payload,
      job:target.editor?.job,config:{...cfg,method:'chrome'}})
    applyPilotUpdate(result)
    if(op==='accept'){
      cfg.pilotEdits??={}
      result.pilotLab.items.forEach((row,n)=>{
        if(batch||index===n)cfg.pilotEdits[lab.id+'-'+n]={title:row.title,story:row.story,notes:row.pilotNotes||''}
      })
    }
    cpPane='ideas';cpPreview=preview
    scheduleRefresh()
  })
}
function conceptPanel(){
  const host=$('#cp-panel')
  if(!host||!cpPane)return
  const item=chosenEpisode()
  const titles={theme:'แนวทางช่อง',motion:'Motion Graphic',tone:'โทนการเล่า',style:'วิธีเล่าเรื่อง',ideas:'เลือกจาก 10 เรื่อง',edit:'แก้ไขต้นแบบ',notes:'ตั้งค่าเพิ่มเติม'}
  const panel=cpPane
  let body=''
  if(panel==='refLibrary'){
    titles.refLibrary='เลือกคลิปต้นแบบจากคลัง'
    body='<div class="stack">'+referenceHistory.filter(r=>r.id).map(r=>`<button class="cp-topic" data-use-ref="${esc(r.id)}"><b>${esc(r.name||'คลิปต้นแบบ')}</b></button>`).join('')+'</div>'
  }
  if(panel==='breakdown'){
    titles.breakdown='ผลวิเคราะห์และลำดับฉาก'
    const s=referenceStudio()
    if(!s)return
    body=`<p>${esc(s.summary)}</p><b>วิธีเล่า</b><p>${esc(cfg.narration)}</p>
      <b>ภาพและการเคลื่อนไหว</b><p>${esc(cfg.template.replace('[Reference] ',''))}</p>
      <b>ลำดับฉาก</b><ol>${s.shots.map(v=>'<li>'+esc(v)+'</li>').join('')}</ol>`
  }
  if(panel==='refChat'&&item){
    titles.refChat='ปรับในแชท'
    const s=currentLab().studio
    body=`<h3>${esc(item.title)}</h3><p>${esc(item.story)}</p>
      <details><summary>ผลวิเคราะห์ต้นแบบ · ${s.shots.length} ช็อต</summary>
      <video controls playsinline preload="none" height="240" src="/reference-video/${esc(s.reference)}"></video>
      <p>${esc(s.summary)}</p>${s.speech?'':'<small>วิเคราะห์จากภาพและซับที่มองเห็น</small>'}
      <ol>${s.shots.map(shot=>'<li>'+esc(shot)+'</li>').join('')}</ol></details>
      ${item.notes?'<p>เฉพาะตอนนี้ · '+esc(item.notes)+'</p>':''}
      <div role="log">${s.messages.map(m=>`<div class="cp-chat-result"><b>${esc(m.user)}</b><p>${esc(m.reply)}</p></div>`).join('')}</div>
      <label>อยากปรับอะไร<textarea rows="3" id="studio-message" maxlength="2000" placeholder="เช่น ขอปรับฉากเปิดของตอนนี้ หรือเปลี่ยนโทนทุกตอน"></textarea></label>
      <button data-act="studioSend">ส่ง</button>`
  }
  if(panel==='theme')body=themeEditor()
  if(panel==='style')body=stylePanel()
  if(panel==='tone')body=toneEditor(cfg.tone)
  if(panel==='motion')body=motionEditor(false)
  if(panel==='notes')body=`<label>ใช้กับคลิปต้นแบบและตอนถัดไป<textarea rows="5" maxlength="1200" data-key="seriesNotes" placeholder="เช่น เปิดด้วยเหตุการณ์จริง ตัดสลับภาพสิ่งของทุกครั้งที่พูดถึง">${esc(cfg.seriesNotes)}</textarea></label>`
  if(panel==='edit'&&item)body=`<label>ชื่อเรื่อง<input id="cp-name" maxlength="120" value="${esc(item.title)}"></label><label>เรื่องย่อ<textarea id="cp-story" rows="5" maxlength="1200">${esc(item.story)}</textarea></label><label>แก้เฉพาะคลิปนี้<textarea id="cp-notes" rows="3" maxlength="1200" placeholder="เช่น เปลี่ยนฉากเปิดเป็นภาพนาฬิกา">${esc(item.notes)}</textarea></label>`
  if(panel==='ideas'&&item){
    const lab=currentLab()
    titles.ideas='เลือกจาก '+lab.items.length+' เรื่อง'
    const items=lab.editor?.proposal
      ?lab.items.map((row,n)=>({...row,...lab.editor.proposal[n],opening:''}))
      :displayedIdeas(lab)
    const i=cpPreview??item.index
    const row=items[i]||item
    body=`<div class="cp-ideas"><div>${items.map((r,n)=>`<button class="${i===n?'on':''}" aria-pressed="${i===n}" data-pick-idea="${n}"><b>${String(n+1).padStart(2,'0')}</b>${esc(r.title)}</button>`).join('')}</div>
      <article><small>${esc([row.direction.split(' · ')[0],row.angle].filter(Boolean).join(' · '))}</small><h3>${esc(row.title)}</h3>
      ${row.opening?['เปิดเรื่อง','จุดพลิก','ถามคนดู'].map((l,n)=>`<small>${l}</small><p>${esc([row.opening,row.turn,row.question][n])}</p>`).join(''):`<p>${esc(row.story)}</p>`}
      ${lab.editor?'':`${ideaChatView(row,i)}<button class="hot" data-pilot="select" ${row.editor?'disabled':''}>เลือกเป็นต้นแบบ</button>`}</article></div>`
  }
  const reference=pendingReference?.field==='template'&&panel==='motion'?'<div id="reference-status" hidden></div>':''
  host.innerHTML=`<dialog id="cp-dialog" class="work-popup" aria-label="${titles[panel]}"><div class="pair"><h2>${titles[panel]}</h2><button aria-label="ปิด" data-pane="">✕</button></div>
    ${reference}${body}<div class="cp-actions">${panel==='ideas'?ideaBatchActions(currentLab()):panel==='motion'?'':`<button class="hot" data-pilot="done">${panel==='edit'?'บันทึกข้อแก้':'เสร็จแล้ว'}</button>`}</div><small role="alert" class="orange" id="cp-error"></small></dialog>`
  const dialog=$('#cp-dialog')
  dialog.oncancel=()=>{cpPane='';draw()}
  dialog.onclick=e=>{const r=dialog.getBoundingClientRect();if(e.target===dialog&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)){cpPane='';draw()}}
  dialog.showModal()
  if(panel==='refChat')$('#studio-message')?.focus()
  if(panel==='ideas')dialog.querySelector('.on')?.scrollIntoView({block:'nearest'})
}
function showPane(name){
  cpPane=name
  if(!name)return draw()
  conceptPanel()
  updateReferenceStatus()
}
function applyPilotUpdate(result){
  list=[result,...list.filter(c=>c.id!==result.id)]
  current=result
  if(result.pilot&&previewBusy(result.pilot))scheduleRefresh()
  dirty=true
  cpPane=''
  rememberProgress()
}
async function pilotAction(action){
  const item=chosenEpisode()
  if(action==='monitor')return openMonitor(current.pilot.id)
  if(action==='done'){
    if(cpPane==='edit'&&item){
      const edit={title:$('#cp-name').value.trim(),story:$('#cp-story').value.trim(),notes:$('#cp-notes').value.trim()}
      if(!edit.title||!edit.story){$('#cp-error').textContent='กรอกชื่อและเรื่องย่อให้ครบ';return}
      cfg.pilotEdits??={}
      cfg.pilotEdits[currentLab().id+'-'+item.index]=edit
      dirty=true
    }
    return showPane('')
  }
  if(action==='select'&&item){
    cfg.pickedDeck=currentLab().id;cfg.pickedIndex=cpPreview??item.index
    dirty=true
    return showPane('')
  }
  if(action==='ideas'&&item){cpPreview=item.index;return showPane('ideas')}
  if(demo)return say('เปิดช่องในโปรแกรมจริงเพื่อคิดเรื่องและสร้างต้นแบบ')
  try{
    if(action!=='stop'){
      if(!cfg.theme){showPane('theme');return}
      validate()
    }
    if(!current?.id)throw Error('บันทึกช่องในหน้าบัญชีก่อน')
    const id=current.id,revision=current.revision
    const config={...cfg,method:'chrome'}
    const payload={id,revision,config}
    if(action==='think'||action==='refresh'){
      if(ideaRequests.has(id))return
      ideaRequests.add(id)
      cpPane='';draw()
      let result
      try{result=await request('action/pilotIdeas',payload)}
      finally{ideaRequests.delete(id)}
      if(current?.id!==id)return
      applyPilotUpdate(result)
      cfg.pilotEdits={}
      if(step===3){
        cpPreview=0
        if(currentLab())cpPane='ideas'
        draw()
      }
      return
    }
    if(action==='approve'){
      if(!item?.ready)return
      return working(async()=>{
        const result=await request('action/plan',{...payload,...keys,previewPlan:true,pilotId:current.pilot.id})
        applyPilotUpdate(result);choose(result,4);window.scrollTo(0,0)
      })
    }
    if(action==='stop'){
      return working(async()=>applyPilotUpdate(await request('action/stopPilot',{id,revision,pilotId:current.pilot.id})))
    }
    if(action==='create'&&item){
      await working(async()=>{
        const result=await request('action/createPilot',{...payload,...keys,deck:currentLab().id,index:item.index,title:item.title,story:item.story,notes:item.notes})
        applyPilotUpdate(result)
      })
    }
  }catch(e){if(step===3)refreshPilotCard();else draw();say(e.message)}
}
function voiceEstimate(seconds){
  return Math.ceil(Math.floor(seconds*11*105/100)*15/100)/10
}
function scheduleRow(title,items){
  return `<div class="schedule-row"><h3>${title}</h3><dl>${items.map(([label,value])=>
    `<div><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl></div>`
}
function scheduleTotals(){
  const daily=cfg.times.length
  const weekly=cfg.days.length*daily
  return {daily,weekly,monthly:Math.round(weekly*30/7)}
}
async function cost(){
  const hint=$('#duration-hint')
  if(hint)hint.textContent=durationHint()
  const node=$('#cost')
  if(!node)return
  try{
    const [a,b]=demo?[voiceEstimate(cfg.low),voiceEstimate(cfg.high)]:
      await request('estimate/'+cfg.low+'/'+cfg.high)
    const extra=cfg.directionSource==='clip'&&cfg.motionReference?' · คิดเรื่อง บท และภาพด้วย GPT 6.3 คิดเครดิตเพิ่มตามจริงที่ KIE':''
    if(step===3){node.textContent='เสียงพากย์ ≈ '+a.toFixed(1)+'–'+b.toFixed(1)+' เครดิต'+extra;return}
    const {weekly,monthly}=scheduleTotals()
    const range=(low,high)=>low===high?low:low+'–'+high
    const total=count=>range(num(a*count),num(b*count))
    const wallet=creditPreview??current?.balance
    const remaining=wallet!=null&&weekly?`<small class="schedule-balance"><span>คงเหลือ ${num(wallet)} เครดิต</span><span>ใช้ได้ประมาณ ${range(num(Math.floor(wallet*7/(b*weekly))),num(Math.floor(wallet*7/(a*weekly))))} วัน</span></small>`:''
    node.innerHTML=scheduleRow('เครดิตเสียงพากย์ KIE<small>'+(demo?'ตัวเลขตัวอย่าง':'โดยประมาณ')+'</small>',[
      ['ต่อคลิป',range(a.toFixed(1),b.toFixed(1))],['ต่อสัปดาห์',total(weekly)],['ใน 30 วัน',total(monthly)]
    ])+remaining+extra
  }catch{node.textContent='เลือกช่วง 15–180 วินาที หรือตรวจการเชื่อมต่อ'}
}
const clockPattern = /^(?:[01]\d|2[0-3]):[0-5]\d$/
const clockOptions = limit => Array.from({length:limit},(_,i)=>String(i).padStart(2,'0'))
const hours = clockOptions(24)
const minutes = clockOptions(60)

function timePicker(time, index){
  const [hour='', minute=''] = time.split(':')
  const part = (values, selected, key, label) =>
    `<select aria-label="เวลาโพสต์ ${index+1} ${label}" data-time-part="${key}">
      <option value="">${label}</option>
      ${values.map(value=>`<option value="${value}" ${value===selected?'selected':''}>${value}</option>`).join('')}
    </select>`
  return `<div><div class="line time-picker" data-time-slot="${index}">
    ${part(hours,hour,'hour','ชั่วโมง')}<span aria-hidden="true">:</span>${part(minutes,minute,'minute','นาที')}
    <span aria-hidden="true">น.</span>
  </div><small data-lead="${index}">${lead(time)}</small></div>`
}

function validSchedule(){
  return cfg.days.length && cfg.times.every(time=>clockPattern.test(time)) &&
    new Set(cfg.times).size===cfg.times.length
}

function scheduleChanged(){
  if(!current||current.draftStep||demo||current.active)return false
  return ['days','times'].some(k=>[...cfg[k]].sort().join(',')!==[...current.config[k]].sort().join(','))
}
function schedule(){
  const {daily,weekly,monthly}=scheduleTotals()
  return `<div class="block"><h2>เวลาทำงาน</h2><p>วนทุกสัปดาห์จนกดหยุด เครดิตไม่พอ หรือพบปัญหาที่ต้องตรวจสอบ</p>
  <div class="pair"><b>วันโพสต์</b><button aria-pressed="${cfg.days.length===7}" class="${cfg.days.length===7?'on':''}" data-act="daily">ทำงานทุกวัน</button></div><br>
  <div class="days">${days.map((d,i)=>`<button data-day="${i}" aria-pressed="${cfg.days.includes(i)}" class="day ${cfg.days.includes(i)?'on':''}">${d}</button>`).join('')}</div>
  <hr><div class="pair"><h3>จำนวนคลิปต่อวัน</h3><div class="line"><button data-act="less">−</button>${cfg.times.length}<button data-act="more">＋</button></div></div>
  <div class="label">เวลาโพสต์ · ประเทศไทย (24 ชั่วโมง)</div><div class="times">${cfg.times.map(timePicker).join('')}</div>
  <section class="schedule-summary" aria-label="สรุปตารางโพสต์" aria-live="polite">
    ${scheduleRow('จำนวนคลิป',[['ต่อวันที่โพสต์',daily],['ต่อสัปดาห์',weekly],['ใน 30 วัน (ประมาณ)',monthly]])}
    <div id="cost"></div>
  </section></div>
  ${current&&!current.draftStep&&!demo?'<div class="pair"><small>จัดเวลาใหม่ให้เรื่องและคลิปเดิม · งานส่วนเกินเก็บเป็นคิวสำรอง</small><button class="hot" data-act="saveSchedule" '+(scheduleChanged()?'':'hidden')+'>บันทึกและดู Task ›</button></div>':''}`
}
function lead(t){
  if(!clockPattern.test(t))return 'เลือกเวลาโพสต์'
  const [h,m]=t.split(':').map(Number)
  return 'เริ่มผลิต '+String((h+22)%24).padStart(2,'0')+':'+String(m).padStart(2,'0')+(h<2?' วันก่อนหน้า':'')
}
const monitor=$('#clip-monitor')
const productionSteps=['ตรวจเครดิตเสียงพากย์','เขียนบทและวางฉาก','วาดตัวละครและฉาก','สร้างเสียงพากย์','ใส่ซับและเรนเดอร์คลิป']
const publishing=t=>t.state==='sending'||t.state==='pending'
const postFinished=t=>['posted','partial','failed','unknown'].includes(t.state)
function deliveryKind(task,row){
  if(['queued','uploading','submitting','processing','scheduled'].includes(row?.state))return 'waiting'
  if(row?.state==='posted'||row?.ok&&!row?.state||!row&&task.state==='posted')return 'ok'
  return !row&&publishing(task)?'waiting':'check'
}
function deliveryRow(channel,task,platform){
  const row=task.results?.[platform]
  const native=channel.config.method==='chrome'&&(task.nativePublishing||!!row?.state)
  const kind=deliveryKind(task,row)
  const state=row?.state||(row?.ok?'posted':row?'failed':task.state==='ready'?'queued':task.state)
  const text=deliveryStates[state]||states[state]||'รอส่ง'
  const canRetry=native&&row?.retryable===true&&!['posted','processing','scheduled','unknown'].includes(state)
  const canCheck=native&&['unknown','processing'].includes(state)
  const canResolve=native&&row?.state==='unknown'&&!row.postId
  return `<div class="delivery-row ${kind}" data-delivery-platform="${esc(platform)}"><div><b>${esc(names[platform]||platform)}</b>
    <span role="status">${esc(text)}</span>${row?.reason?`<small>${esc(row.reason)}</small>`:''}</div>
    <div class="delivery-actions">${/^https:\/\//i.test(row?.url)?`<a target="_blank" rel="noopener" href="${esc(row.url)}">เปิดโพสต์ ↗</a>`:''}
      ${canCheck?`<button data-check-post="${esc(task.id)}" data-owner="${esc(channel.id)}" data-target-platform="${esc(platform)}">ตรวจผลอีกครั้ง</button>`:''}
      ${canResolve?`<button data-found-post="${esc(task.id)}" data-owner="${esc(channel.id)}" data-target-platform="${esc(platform)}">พบโพสต์แล้ว</button><button data-resolve-post="${esc(task.id)}" data-owner="${esc(channel.id)}" data-target-platform="${esc(platform)}">ตรวจเองแล้ว ไม่พบโพสต์</button>`:''}
      ${state==='needs_login'?`<button data-channel="${esc(channel.id)}" data-open="1">เชื่อมบัญชีใหม่</button>`:''}
      ${canRetry?`<button data-retry="${esc(task.id)}" data-owner="${esc(channel.id)}" data-target-platform="${esc(platform)}">ส่งใหม่เฉพาะ ${esc(names[platform]||platform)}</button>`:''}</div></div>`
}
function deliveryRows(channel,task){
  if(!task.hasClip&&!Object.keys(task.results||{}).length&&!publishing(task)&&!postFinished(task))return ''
  return `<section class="task-deliveries" aria-label="ผลการส่งแต่ละแพลตฟอร์ม">${(task.platforms||channel.config.platforms).map(p=>deliveryRow(channel,task,p)).join('')}</section>`
}
const destinationNames=config=>(config.platforms||[]).map(p=>(names[p]||p)+(config.accounts?.[p]?' · '+config.accounts[p]:'')).join(' / ')
const taskStepCount=productionSteps.length+1
const spinner='<i class="spinner" aria-hidden="true"></i>'
function publishStep(channel,t){
  const posted=t.state==='posted'
  const active=publishing(t)
  const destinations=(t.platforms||channel.config.platforms).map(p=>names[p]||p).join(' / ')
  const label=active||postFinished(t)?clipStatus(t):t.state==='ready'?'รอโพสต์':'รอคลิปพร้อม'
  const style=posted?'finished':active?'in-progress':postFinished(t)?'needs-check':''
  return `<li class="publish-step ${style}" ${active?'aria-current="step"':''}>
    <span>${posted?'✓':active?spinner:postFinished(t)?'!':taskStepCount}</span>
    <div><b>โพสต์ลง ${esc(destinations)}</b><small>${label}${t.state==='unknown'&&!t.safeRetry?' · ตรวจปลายทางก่อนส่งซ้ำ':''}</small></div></li>`
}
function productionStep(phase){
  if(/เรนเดอร์|ตรวจภาพจากคลิปจริง/.test(phase))return 4
  if(/สร้างเสียงพากย์|รับเสียง|งานเสียง/.test(phase))return 3
  if(/วาดตัวละคร|วาดฉาก|ตรวจตัวละคร|ตรวจภาพแผนที่|เตรียมภาพ|เตรียมฉาก/.test(phase))return 2
  if(/เขียนบท|บทและแผนฉาก|แผนฉากอัตโนมัติ/.test(phase))return 1
  return /ตรวจเครดิต/.test(phase)?0:-1
}
function productionState(t){
  const failed=previewFailed(t),waiting=t.preview==='waiting'
  const manual=previewBusy(t)||t.preview==='paused'||failed
  const note=(manual?t.previewNote:t.note)||t.renderRecovery?.note||t.pausedAt||''
  const phase=t.pausedAt||(waiting&&t.renderRecovery?.phase)||note
  const done=!!t.hasClip&&!failed
  const paused=!done&&(failed||t.preview==='paused'||['failed','missed','cancelled','unknown'].includes(t.state))
  const stage=done?productionSteps.length:t.preview==='waiting'&&t.renderRecovery?.stage==='plan'?1:productionStep(phase)
  const status=t.stopRequested?'กำลังหยุดหลังจบขั้นนี้':failed?'สร้างไม่สำเร็จ':done?clipStatus(t):waiting?previewWaitLabel(t):paused?'หยุดชั่วคราว':stage>=0?'กำลัง'+productionSteps[stage]:clipStatus(t)
  return {stage,done,paused,failed,waiting,note,status}
}
function showPanel(name){
  for(const b of monitor.querySelectorAll('[data-panel]'))b.setAttribute('aria-pressed',String(b.dataset.panel===name))
  $('#monitor-steps').hidden=name!=='steps'
  $('#monitor-files').hidden=name!=='files'
}
const editStages=['เครดิต','บทและฉาก','ภาพตัวละครและฉาก','เสียงพากย์','ซับและวิดีโอ']
let monitorData=null,monitorKey='',monitorLoading=false
async function fetchOutputs(){
  if(!monitor.open||monitorLoading)return
  const url='/outputs/'+monitor.dataset.channel+'/'+monitor.dataset.task
  monitorLoading=true
  try{
    const data=await request(url.slice(1))
    if(monitor.open&&url==='/outputs/'+monitor.dataset.channel+'/'+monitor.dataset.task){
      monitorData=data
      updateMonitor(current)
    }
  }catch{
    if(monitor.open&&!monitorData&&url==='/outputs/'+monitor.dataset.channel+'/'+monitor.dataset.task)
      $('#monitor-view .step-result:not(.step-0)')?.replaceChildren('กำลังเชื่อมต่อไฟล์งานอีกครั้ง')
  }
  finally{monitorLoading=false}
}
function outputPane(channel,t,index){
  const data=monitorData
  const base='/outputs/'+channel.id+'/'+t.id+'/'
  if(index===0)return `<h3>เครดิตเสียงพากย์</h3><p>${t.seconds} วินาที · ประมาณ ${(t.seconds*.15).toFixed(1)} เครดิต</p><small>${channel.balance==null?'':'ยอดล่าสุด '+num(channel.balance)+' เครดิต KIE'}</small>`
  if(!data)return 'กำลังอ่านไฟล์…'
  if(index===1)return data.script.map((row,i)=>`<article><b>${i+1}. ${esc(row.title||'บทพากย์')}</b><p>${esc(row.text)}</p>${row.sub?'<small>ซับ · '+esc(row.sub)+'</small>':''}</article>`).join('')||'กำลังเตรียมบท'
  if(index===2)return data.images.map(path=>`<img loading="lazy" alt="${esc(path)}" src="${base+esc(path)}">`).join('')||'ยังไม่มีภาพที่สร้างเสร็จ'
  if(index===3)return data.audio.map((path,i)=>`<article><b>เสียงที่ ${i+1}</b><audio controls preload="none" src="${base+esc(path)}"></audio></article>`).join('')||'ยังไม่มีเสียงที่สร้างเสร็จ'
  return ''
}
function editNotice(t){
  if(t.editor?.delivery==='sending')return 'กำลังส่งเรื่องเข้าแชต…'
  if(t.editor?.proposal)return 'ฉบับใหม่พร้อมแล้ว · ตรวจในหน้า Task'
  if(t.editor?.delivery==='manual')return 'พิมพ์บอกชื่อเรื่องและจุดที่อยากแก้ในแชตนี้ได้เลย'
  return 'ส่งเรื่องเข้าคิวแชตแล้ว · คุยต่อในแชตนี้ได้เลย'
}
function monitorControls(channel,t,stage,index){
  const active=previewBusy(t)||t.state==='making'
  const selected=index<0?Math.min(4,stage):index
  const focus=selected>0&&selected<5?editStages[selected]:'เรื่อง'
  const controls=$('#monitor-actions')
  if(controls.dataset.busy)return
  const signature=JSON.stringify([channel.id,t.id,selected,active,channel.active,t.stopRequested,t.editor,t.state,index])
  if(controls.dataset.signature===signature)return
  controls.dataset.signature=signature
  controls.innerHTML=`<button data-issue>แจ้งปัญหา</button>${t.safeRetry?'<button data-repeat>ลองโพสต์ใหม่</button>':""}${index>=0?'<button data-live>‹ กลับไปดูสถานะ</button>':''}
    <span class="grow"></span>${t.stopRequested?'รอจบขั้นที่ส่งไปแล้ว':t.editor?esc(editNotice(t)):
    !demo&&(active||(!channel.active&&['ready','queued'].includes(t.state)))?
      `<button data-revise="${focus}" class="hot" title="${active&&channel.active?'หยุดช่องและแก้ไข':'แก้ไข'}${focus}">${active?'หยุดและแก้ไข':'แก้ไข'}</button>`:''}`
}
function updateMonitor(channel){
  const isPilot=channel?.pilot?.id===monitor.dataset.task
  const t=isPilot?{...channel.pilot,hasClip:channel.pilot.state==='ready'}:channel?.tasks.find(row=>row.id===monitor.dataset.task)
  if(!t||channel.id!==monitor.dataset.channel){monitor.close();return}
  const state=productionState(t)
  const {done,paused,failed,waiting,note,status}=state
  const stage=waiting&&state.stage<0&&monitorData?.audio.length?3:state.stage
  const index=Number(monitor.dataset.selected??-1)
  if(isPilot){
    const buttons=$('#monitor-actions')
    buttons.dataset.signature=''
    buttons.innerHTML=index>=0?'<button data-live>‹ กลับไปดูสถานะ</button>':''
  }else monitorControls(channel,t,stage,index)
  const total=isPilot?productionSteps.length:taskStepCount
  const count=!isPilot&&t.state==='posted'?total:Math.max(stage,0)
  $('#monitor-title').textContent=t.title
  const timing=isPilot?'ต้นแบบ · ไม่เข้าคิวโพสต์':t.state==='posted'&&t.resultAt?'ยืนยันโพสต์ '+when(t.resultAt):t.sentAt?'เริ่มส่ง '+when(t.sentAt):publishing(t)?'กำลังเริ่มส่ง':'กำหนดโพสต์ '+when(t.at)
  $('#monitor-meta').textContent=[channel.config.name,timing,t.seconds+' วินาที',t.spent||'เสียงพากย์ ≈ '+voiceEstimate(t.seconds).toFixed(1)+' เครดิต KIE'].join(' · ')
  const displayedStatus=isPilot&&done?'✓ เก็บต้นแบบในคลังแล้ว':status
  if($('#monitor-state').textContent!==displayedStatus)$('#monitor-state').textContent=displayedStatus
  $('#monitor-state').classList.toggle('posted',!isPilot&&t.state==='posted')
  $('#monitor-count').textContent='เสร็จ '+count+' / '+total+' ขั้นตอน'
  $('#monitor-bar').max=total
  $('#monitor-bar').value=count
  const steps=$('#monitor-steps')
  const postRow=isPilot?'':publishStep(channel,t)
  const signature=JSON.stringify([stage,paused,failed,waiting,status,index,t.preview,postRow,!!monitorData?.script.length,!!monitorData?.images.length,!!monitorData?.audio.length])
  if(steps.dataset.signature!==signature)steps.innerHTML=productionSteps.map((name,i)=>{
    const now=i===stage,ok=i<stage
    const enabled=ok||now||(i===1&&monitorData?.script.length)||(i===2&&monitorData?.images.length)||(i===3&&monitorData?.audio.length)
    return `<li class="${ok?'finished':now?(failed?'needs-check':'in-progress'):''}" ${now?'aria-current="step"':''}><button data-output="${i}" aria-pressed="${index===i}" ${enabled?'':'disabled'}><span>${ok?'✓':i+1}</span><div><b>${name}</b><small>${ok?'เสร็จแล้ว':now?(failed?'สร้างไม่สำเร็จ':waiting?previewWaitLabel(t):paused?'หยุดชั่วคราว':'กำลังทำงาน'):'รอดำเนินการ'}</small></div></button></li>`
  }).join('')+postRow
  steps.dataset.signature=signature
  const url=clipUrl(channel,t)
  const view=$('#monitor-view')
  if(index>=0&&index<4){
    const key=JSON.stringify([url,index,index===0?channel.balance:index===1?monitorData?.script:index===2?monitorData?.images:monitorData?.audio])
    if(key!==monitorKey){
      const scroll=view.firstElementChild?.scrollTop||0
      view.innerHTML=`<div class="step-result step-${index}">${outputPane(channel,t,index)}</div>`
      view.firstElementChild.scrollTop=scroll
      monitorKey=key
    }
  }else if(done){
    monitorKey=''
    if(view.querySelector('video')?.getAttribute('src')!==url)view.innerHTML=`<video controls playsinline preload="metadata" aria-label="คลิปที่สร้างเสร็จ" src="${url}"></video>`
  }else{
    monitorKey=''
    view.innerHTML=`<div class="monitor-empty"><div class="monitor-icon">${waiting?'◷':stage>=0&&!paused?'<i class="spinner"></i>':'▷'}</div><b>${esc(status)}</b><small>${esc(note||'วิดีโอจะแสดงที่นี่เมื่อสร้างเสร็จ')}</small></div>`
  }
  const files=$('#monitor-files')
  if(files.dataset.source!==url+done){
    files.dataset.source=url+done
    files.innerHTML=`${done?`<a href="${url}" download="clip.mp4">↓ ดาวน์โหลดคลิป MP4</a>`:'<small>ยังไม่มีไฟล์วิดีโอ</small>'}<button type="button" data-summary>↓ ดาวน์โหลดเรื่องย่อ TXT</button>`
  }
}
function openMonitor(id){
  monitorData=null;monitorKey='';monitor.dataset.selected=-1
  monitor.dataset.task=id
  monitor.dataset.channel=current.id
  showPanel('steps')
  updateMonitor(current)
  monitor.showModal()
  scheduleRefresh()
  fetchOutputs()
  monitor.scrollTop=0
}
function outsideMonitor(e){
  const r=monitor.getBoundingClientRect()
  return e.target===monitor&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)
}
let outsideStart=false
monitor.addEventListener('pointerdown',e=>{outsideStart=outsideMonitor(e)})
monitor.addEventListener('click',async e=>{
  e.stopPropagation()
  if(outsideStart&&outsideMonitor(e)){monitor.close();return}

  const b=e.target.closest('button')
  if(!b)return
  if(b.hasAttribute('data-close-monitor'))monitor.close()
  if(b.dataset.output!==undefined||b.hasAttribute('data-live')){
    monitor.dataset.selected=b.dataset.output??-1
    monitorKey=''
    updateMonitor(current)
    fetchOutputs()
  }
  if(b.dataset.revise){
    const t=current.pilot?.id===monitor.dataset.task?current.pilot:current.tasks.find(row=>row.id===monitor.dataset.task)
    const channel=current.id
    const controls=$('#monitor-actions')
    delete controls.dataset.signature
    controls.dataset.busy='1'
    controls.textContent=b.dataset.revise?'กำลังส่งเรื่องเข้าแชต…':'กำลังหยุด…'
    try{
      let result=current
      if(previewBusy(t)||t.state==='making')result=await request('action/stopPreview',{id:channel,task:t.id,revision:result.revision,editStep:b.dataset.revise})
      else result=await request('action/storyEdit',{id:channel,task:t.id,revision:result.revision,op:'discuss',step:b.dataset.revise})
      if(current?.id===channel){current=result;list=[result,...list.filter(c=>c.id!==channel)];draw()}
    }catch(error){
      delete controls.dataset.busy
      if(monitor.open){updateMonitor(current);$('#monitor-state').textContent=error.message}
      return
    }
    delete controls.dataset.busy
    if(monitor.open)updateMonitor(current)
  }
  if(b.dataset.panel)showPanel(b.dataset.panel)
  if(b.hasAttribute('data-summary')){
    const t=current.pilot?.id===monitor.dataset.task?current.pilot:current.tasks.find(row=>row.id===monitor.dataset.task)
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([t.title,'\n\n',t.story],{type:'text/plain;charset=utf-8'}))
    link.download=t.title.slice(0,60)+'.txt'
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),1000)
  }
})
monitor.addEventListener('close',()=>{$('#monitor-view').replaceChildren()})
const monitorButton=t=>`<button type="button" class="monitor-btn" data-monitor="${esc(t.id)}" aria-haspopup="dialog">☷ ดูการทำงาน</button>`
const previewBusy=t=>['pending','working','waiting'].includes(t.preview)
const previewFailed=t=>t?.previewError===true
const previewWaitLabel=t=>t.renderRecovery?'รอแชทแก้ไข':'รอผลจากแชท'
const drafting=t=>['draft','resize'].includes(t.editor?.mode)
function clipStatus(t){
  if(t.state==='sending'&&t.publishStage==='verify')return states.pending
  if(publishing(t))return states[t.state]
  if(previewFailed(t))return 'สร้างไม่สำเร็จ'
  if(postFinished(t))return states[t.state]
  if(t.preview==='paused')return 'หยุดแล้ว'
  if(t.preview==='waiting')return previewWaitLabel(t)
  if(drafting(t))return 'กำลังเขียนเรื่อง…'
  if(t.postAfterRender&&previewBusy(t))return 'กำลังสร้างเพื่อโพสต์ทันที'
  if(t.state==='ready')return '✓ มีคลิปแล้ว · รอโพสต์'
  if(t.preview==='pending')return 'รอคิวสร้าง'
  if(previewBusy(t))return 'กำลังสร้าง'
  if(t.hasPrevious&&t.state==='queued')return 'รอสร้างฉบับใหม่'
  return states[t.state]
}
const shortSteps=['ตรวจเครดิต','เขียนบท','วาดภาพ','พากย์เสียง','เรนเดอร์']
function taskBadge(t){
  if(publishing(t))return `<span role="status" class="stage-badge">${spinner}${clipStatus(t)}</span>`
  if(previewFailed(t))return `<span role="status" class="post-check" title="${esc(t.previewNote||t.note||'')}">สร้างไม่สำเร็จ</span>`
  if(postFinished(t))return `<span role="status" class="${t.state==='posted'?'film-ready':'post-check'}">${t.state==='posted'?'✓ โพสต์แล้ว':states[t.state]}</span>`
  if(t.editor?.mode==='discuss')return `<span role="status" class="editing-badge">${t.editor.proposal?'ฉบับใหม่พร้อมตรวจ':'กำลังแก้เรื่อง'}</span>`
  const active=previewBusy(t)||t.state==='making'
  const {stage,status}=productionState(t)
  const running=active&&!t.stopRequested&&t.preview!=='pending'&&t.preview!=='waiting'
  const numbered=running&&stage>=0&&stage<productionSteps.length
  const label=numbered?shortSteps[stage]:active?status:clipStatus(t)
  const style=active?'stage-badge':drafting(t)?'story-pending':t.state==='ready'?'film-ready':''
  return `<span role="status" class="${style}" title="${esc(status)}">
    ${running||drafting(t)?spinner:''}${numbered?`<b>${stage+1}/${taskStepCount}</b> · `:''}${esc(label)}</span>`
}
function taskPoster(t){
  if(!t.hasClip)return ''
  return `<button type="button" class="task-poster" data-monitor="${esc(t.id)}" aria-haspopup="dialog" aria-label="เล่นคลิป ${esc(t.title)}">
    <video muted playsinline preload="metadata" aria-hidden="true" src="${clipUrl(current,t)}#t=0.2"></video>
    <span aria-hidden="true">▶</span>
  </button>`
}
async function showTaskVersions(channel){
  const slots=[...document.querySelectorAll('#page [data-versions]')]
  if(!slots.length)return
  const groups=await request('task-versions/'+channel).catch(()=>null)
  if(!groups||!slots[0].isConnected)return
  const stamp=new Intl.DateTimeFormat('th-TH',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:'Asia/Bangkok'})
  for(const slot of slots){
    const clips=groups[slot.dataset.versions]
    if(!clips?.length)continue
    slot.innerHTML=clips.map((clip,i)=>{
      const label='เวอร์ชัน '+(clips.length-i)
      const date=stamp.format(clip.modified*1000)
      return `<button type="button" class="version-card ${clip.current?'in-use':''}" data-version="${esc(clip.id)}" aria-haspopup="dialog" aria-label="ดู${label} ${date}${clip.current?' ใช้อยู่':''}">
        <span class="version-frame"><video muted playsinline preload="metadata" aria-hidden="true" src="/videos/${encodeURIComponent(clip.id)}#t=0.2"></video><i aria-hidden="true">▶</i></span>
        <span><b>${label}</b><small>${date}</small><span class="version-info">${clip.current?'<strong>✓ ใช้อยู่</strong>':''}<span class="runtime"></span></span></span>
      </button>`
    }).join('')
    for(const video of slot.querySelectorAll('video')){
      video.onloadedmetadata=()=>{
        if(!Number.isFinite(video.duration))return
        const seconds=Math.floor(video.duration)
        video.closest('button').querySelector('.runtime').textContent=Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')
      }
    }
    slot.hidden=false
    const previous=slot.nextElementSibling
    if(previous?.matches('.task-video'))previous.hidden=true
  }
}
function previewVersion(button){
  const src='/videos/'+encodeURIComponent(button.dataset.version)
  workModal(button.getAttribute('aria-label'),`<div class="version-screen"><video class="version-player" controls playsinline autoplay src="${src}"></video></div>`)
  const player=workPopup.querySelector('.version-player')
  player.onerror=()=>say('คลิปนี้เปิดไม่ได้ กรุณาตรวจไฟล์ในคลังวิดีโอ')
}
function storyEditor(t,ready){
  const edit=t.editor, proposal=edit.proposal
  const action=(op,label,hot=false)=>`<button type="button" class="${hot?'hot':''}" data-story="${op}" data-id="${esc(t.id)}">${label}</button>`
  const sending=edit.delivery==='sending'
  return `<section class="story-editor ${proposal?'has-proposal':''}" aria-label="แก้ไขเรื่อง">
    <div class="story-editor-head"><span class="editor-symbol" aria-hidden="true">${proposal?'✓':'✎'}</span><div><b>${proposal?'บทใหม่พร้อมตรวจ':'คุยแก้เรื่องในแชต'}</b><small>${proposal?'อ่านบทด้านล่าง แล้วเลือกใช้ฉบับนี้':sending?'กำลังส่งเรื่องเข้าแชต…':'บอกจุดที่อยากแก้ในแชตนี้ได้เลย'}</small></div>${sending&&!proposal?'<i class="spinner" aria-hidden="true"></i>':''}</div>
    ${proposal?`<div class="editor-draft"><h4>${esc(proposal.title)}</h4><p class="synopsis">${esc(proposal.story)}</p></div>
    ${proposal.changes?`<details class="editor-changes"><summary>สิ่งที่ปรับ</summary><p>${esc(proposal.changes)}</p></details>`:''}`:''}
    <div class="editor-footer"><small>${ready?'คลิปเดิมยังอยู่ · ใช้บทใหม่แล้วสร้างคลิปอีกครั้ง':'ฉบับที่เลือกจะใช้สร้างคลิป'}</small><div class="editor-actions">${action('cancel','ใช้เรื่องเดิม')}${proposal?action('accept','ใช้บทนี้',true):''}</div></div>
  </section>`
}
function storyVersions(t){
  const versions=t.storyVersions||[]
  const adapted=t.adaptedScript
  const currentDraft=adapted&&['title','story','seconds'].every(k=>adapted[k]===t[k])?adapted.text:''
  return (currentDraft?`<details class="story-summary"><summary>อ่านบทพากย์ · ${t.seconds} วินาที</summary><p class="synopsis">${esc(currentDraft)}</p></details>`:'')+
    (versions.length?`<details class="story-summary"><summary>บทก่อนแก้ไข · ${versions.length} ฉบับ</summary>${versions.slice().reverse().map((v,i)=>`<section class="editor-draft"><b>ฉบับ ${versions.length-i} · ${v.seconds} วินาที</b><h4>${esc(v.title)}</h4><p class="synopsis">${esc(v.adaptedScript?.text||(v.script?.length?v.script.map(p=>p.text).join('\n\n'):v.story))}</p></section>`).join('')}</details>`:'')
}
function storyCard(t){
  const edit=t.editor
  const removable=['queued','ready'].includes(t.state)&&!previewBusy(t)&&!t.stopRequested&&!t.postAfterRender
  const remove=removable?`<button type="button" data-delete-task="${esc(t.id)}" aria-haspopup="dialog">
    <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/></svg>ลบ Task</button>`:''
  const action=(op,label,hot=false)=>`<button class="${hot?'hot':''}" data-story="${op}" data-id="${esc(t.id)}">${label}</button>`
  if(drafting(t)&&edit.failed)return `<h3>${esc(t.title)}</h3><p>ยังไม่ได้บท ตรวจประวัติ KIE ก่อนลองใหม่</p><div class="clip-actions">${action('retryDraft','ลองใหม่ผ่าน KIE')}${remove}</div>`
  if(drafting(t))return `<h3>${esc(t.title)}</h3>${t.editor.mode==='resize'?`<p role="status"><i class="spinner" aria-hidden="true"></i> กำลังปรับบทจาก ${t.editor.originalSeconds} เป็น ${t.seconds} วินาที</p>`:''}${storyVersions(t)}<div class="clip-actions">${remove}</div>`
  const proposal=edit?.proposal
  const ready=t.state==='ready'
  let buttons=''
  if(!demo&&!current.active&&(ready||t.state==='queued')){
    if(edit)buttons=''
    else if(previewBusy(t))buttons=`${t.postAfterRender?'<small class="orange">โพสต์ทันทีเมื่อเสร็จ</small>':''}${t.preview!=='working'?`<button data-trial="stopPreview" data-id="${t.id}">ยกเลิกคิว</button>`:''}`
    else buttons=action('discuss','แก้ไข')+(ready?'':`<button class="hot" data-trial="previewClip" data-id="${t.id}">▶ สร้างคลิป</button>`)
  }

  if(!demo&&!current.active&&!edit&&!previewBusy(t)&&['queued','ready'].includes(t.state))buttons+=`<button data-task-settings="${t.id}">⚙ ตั้งค่า</button><button data-task-library="${t.id}">▤ เลือกจากคลัง</button>${ready&&!edit?`<button class="hot" data-post-now="${t.id}">โพสต์เลย</button>`:''}`
  if(!demo&&(previewBusy(t)||t.preview==='paused'||t.hasClip||['making','sending','pending'].includes(t.state)))buttons=(edit&&t.hasClip?`<button type="button" class="monitor-btn" data-monitor="${esc(t.id)}" aria-haspopup="dialog">▷ ดูคลิปเดิม</button>`:monitorButton(t))+buttons
  return `<h3>${esc(t.title)}</h3><details class="story-summary"><summary>${edit?'อ่านเรื่องเดิม':'อ่านเรื่องย่อ'}</summary><p class="synopsis">${esc(t.story)}</p><b>แคปชันและแฮชแท็ก</b><p class="synopsis">${esc(t.postText||t.caption||t.title)}</p></details>
    ${edit?.mode==='discuss'?storyEditor(t,ready):''}
    ${storyVersions(t)}${deliveryRows(current,t)}
    ${buttons||remove?`<div class="clip-actions">${buttons}${remove}</div>`:''}
    ${t.preview==='paused'?`<small>${esc(t.previewNote)}</small>`:''}
    <div class="task-versions" role="group" aria-label="คลิปของงานนี้" data-versions="${esc(t.id)}" hidden></div>
    ${t.hasPrevious&&!t.hasClip?`<details class="task-video"><summary>▷ ดูคลิปก่อนแก้ไข</summary><video class="task-film" controls playsinline preload="metadata" aria-label="คลิปก่อนแก้ไข" src="/clip/${current.id}/${t.id}?previous=true"></video></details>`:''}`
}
let queueView={}
const dayOf=seconds=>Math.floor((seconds+7*3600)/86400)
const todayInThailand=()=>dayOf(Date.now()/1000)
const queueDate=day=>new Date(day*86400000).toISOString().slice(0,10)
function queueDashboard(q){
  const day=86400, zone=7*3600
  const format=(t,options)=>new Date(t*1000).toLocaleString('th-TH',{timeZone:'Asia/Bangkok',...options})
  const today=todayInThailand()
  const first=q.find(t=>dayOf(t.at)>=today)
  const initial=first?dayOf(first.at):today
  if(queueView.today!==today||queueView.initial!==initial){
    queueView={channel:current.id,today,start:initial,initial}
  }
  const start=queueView.start
  const visible=q.filter(t=>dayOf(t.at)>=start&&dayOf(t.at)<start+7)
  const before=q.filter(t=>dayOf(t.at)<start).at(-1)
  const after=q.find(t=>dayOf(t.at)>=start+7)
  const shortDate=t=>format(t,{day:'numeric',month:'short'})
  const nav=`<span class="qb-nav">
    ${before?`<button data-week="${dayOf(before.at)-6}" data-queue-day="${dayOf(before.at)}">‹ ${shortDate(before.at)}</button>`:''}
    ${queueView.day!=null||start!==initial?`<button data-week="${initial}" aria-controls="day-tasks">ดูทั้งหมด (${q.length})</button>`:''}
    ${today<start||today>=start+7?`<button data-week="${today}" data-queue-day="${today}">วันนี้</button>`:''}
    ${after?`<button data-week="${dayOf(after.at)}" data-queue-day="${dayOf(after.at)}">ดูงาน ${shortDate(after.at)} ›</button>`:''}
  </span>`
  const dates=Array.from({length:7},(_,i)=>(start+i)*day-zone)
  const range=dates.map(t=>format(t,{day:'numeric',month:'short'}))
  const time=t=>format(t,{hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
  const open=q.filter(t=>!postFinished(t))
  const working=open.filter(t=>previewBusy(t)||t.state==='making')
  const posting=q.filter(publishing)
  const drafts=q.filter(drafting)
  const ready=q.filter(t=>t.state==='ready')
  const editing=q.some(t=>t.editor&&!drafting(t))
  const inView=t=>queueView.day==null||dayOf(t.at)===queueView.day
  const sending=posting.filter(inView),making=working.filter(inView),writing=drafts.filter(inView)
  const producing=making.find(t=>t.preview==='working'||t.state==='making')||making[0]
  const focus=sending.find(t=>t.state==='sending')||sending[0]||producing||writing[0]||open.find(inView)||q.find(inView)
  const next=queueView.day==null?null:q.find(t=>dayOf(t.at)>queueView.day)
  const reason=drafts.length?'รอเขียนเรื่องเสร็จก่อนรัน':editing?'สรุปในแชตหรือเลือก “ใช้เรื่องเดิม” ก่อนรัน':working.some(t=>t.stopRequested)?'กำลังหยุดคลิป':''
  const headline=sending.length?clipStatus(focus):producing?clipStatus(producing):writing.length?'กำลังเขียนเรื่อง':focus?clipStatus(focus):
    queueView.day==null?'ไม่มีงานในช่วงนี้':`${range[queueView.day-start]} ยังไม่มีงาน`
  const count=sending.length?sending.filter(t=>t.state===focus.state).length:making.length||writing.length
  const detail=sending.length?focus.title:producing?productionState(producing).status:writing.length?'กำลังเตรียมเรื่องย่อ':
    !focus&&next?`งานถัดไป ${when(next.at)} น.`:!q.length&&!current.active?'เลือกวันเพื่อเพิ่มคลิปจากคลัง':queueView.day==null?'':focus?.title||''
  const waiting=working.filter(t=>t.preview==='waiting')
  const metrics=[['รอสร้าง',open.length-working.length-ready.length-posting.length],['กำลังสร้าง',working.length-waiting.length],['พร้อมโพสต์',ready.length]]
  if(waiting.length)metrics.push(['รอแชทแก้ไข',waiting.length])
  const posted=q.filter(t=>t.state==='posted').length
  if(posted)metrics.push(['โพสต์แล้ว',posted])
  for(const state of ['sending','pending']){
    const n=posting.filter(t=>clipStatus(t)===states[state]).length
    if(n)metrics.push([states[state],n])
  }
  return `<section class="queue-board" aria-label="ภาพรวมคิว 7 วัน">
    <div class="qb-top"><div class="qb-feature">
      <div class="qb-heading"><h2>คิว 7 วัน</h2><small>${range[0]} – ${range[6]} ${format(dates[6],{year:'numeric'}).replace('พ.ศ. ','')}</small>
      <span class="qb-mode ${current.active?'running':''}">${current.active?'ระบบอัตโนมัติทำงานอยู่':'ระบบอัตโนมัติพักอยู่'}</span></div>
      <div class="qb-live"><div class="qb-ring">
        <svg viewBox="0 0 140 140" aria-hidden="true"><circle cx="70" cy="70" r="60" stroke="currentColor" stroke-dasharray="4.05 2.233" stroke-width="8" fill="none"/></svg>
        <b>${open.length}</b><small>คิวล่วงหน้า / ${current.config.days.length*current.config.times.length}</small>
      </div><div class="qb-info" role="status">
        <h3>${esc(headline)}${count?` <span class="orange">${count} คลิป</span>`:''}</h3>
        ${focus&&(publishing(focus)||postFinished(focus))?`<p>${esc((focus.platforms||current.config.platforms).map(p=>names[p]||p).join(' / '))}${focus.sentAt?' · เริ่มส่ง '+time(focus.sentAt)+' น.':''}</p>`:focus?`<p>รอบถัดไป · ${format(focus.at,{weekday:'long',day:'numeric',month:'short'})} เวลา ${time(focus.at)} น.</p>`:''}
        <small>${count?(focus?.preview==='waiting'?'<span aria-hidden="true">◷ </span>':'<i class="spinner orange" aria-hidden="true"></i>'):''}${esc(detail)}</small>
      </div></div>
    </div><div class="qb-side">
      ${metrics.map(([name,n])=>`<div class="qb-key">${name}<b>${n}</b></div>`).join('')}
      ${current.reserveCount?`<small>คิวสำรอง ${current.reserveCount} งาน · เติมเมื่อมีที่ว่าง</small>`:''}
      <button class="hot" ${reason&&!current.active?'disabled':''} data-act="${current.active?'stop':'run'}">${current.active?'Ⅱ พักอัตโนมัติ':'▷　รันอัตโนมัติ'}</button>
      ${reason&&!current.active?`<small>${reason}</small>`:''}
    </div></div>
    <div class="qb-calendar"><div class="pair"><h3>ตารางโพสต์ 7 วัน</h3><small>กดวันที่เพื่อกรอง Task · เวลาไทย</small>${nav}</div>
      <div class="qb-week">${dates.map((date,i)=>{
        const slots=visible.filter(t=>dayOf(t.at)===start+i)
        const selected=queueView.day===start+i
        const isToday=start+i===today
        return `<button type="button" class="qb-day ${slots.length?'scheduled':''}" data-queue-day="${start+i}" ${isToday?'aria-current="date"':''}
          aria-pressed="${selected}" aria-controls="day-tasks" aria-label="${isToday?'วันนี้ ':''}${range[i]} · ${slots.length} งาน">
          <span class="pair"><small>${isToday?'วันนี้':format(date,{weekday:'narrow'})}</small><b>${format(date,{day:'numeric'})}</b></span>
          <span class="qb-times">${slots.map(t=>`<span class="${t.state==='posted'?'posted':''}" title="${esc(t.title)}">${t.state==='posted'?'✓ ':''}${time(t.at)} น.</span>`).join('')||'<span>—</span>'}</span></button>`
      }).join('')}</div>
    </div></section>`
}
function visibleTask(t,today){
  if(!postFinished(t))return ['queued','ready','making','pending','sending'].includes(t.state)
  if(t.state!=='posted'&&!t.sentAt&&!t.resultAt)return false
  // An early post keeps its original slot through the scheduled day in Bangkok.
  return dayOf(Math.max(t.at,t.resultAt||t.sentAt||0))>=today
}
function postInfo(t){
  if(!postFinished(t))return ''
  const link=Object.values(t.results||{}).find(r=>r.ok&&/^https:\/\//i.test(r.url))?.url
  const at=t.resultAt||t.sentAt
  const text=t.state==='posted'?'ยืนยันโพสต์':t.recovery?.status==='sent'?'ส่งเรื่องให้แชตตรวจแล้ว':'ตรวจผลก่อนส่งซ้ำ'
  return `<div class="post-info">${text}${at?' · '+when(at)+' น.':''}${link?` <a href="${esc(link)}" target="_blank" rel="noopener">เปิดโพสต์ ↗</a>`:''}</div>`
}
function tasks(){
  if(!current&&!demo&&list.length)return '<div class="pair channels-head"><h2>เลือกช่องเพื่อดู Task</h2></div>'+grid(list.map(channel=>projectTile(channel)).join(''),'work')
  if(!current||current.draftStep)return '<div class="block"><h2>เตรียมคิวแรก</h2><p>เลือกเรื่องและทดลองสร้างต้นแบบในหน้าคอนเซปต์</p><button data-tab="3">ไปหน้าคอนเซปต์ ›</button></div>'
  const cfg=current.config
  const today=todayInThailand()
  const q=current.tasks.filter(t=>visibleTask(t,today)).sort((a,b)=>a.at-b.at)
  const board=queueDashboard(q)
  const selected=queueView.day==null?q:q.filter(t=>dayOf(t.at)===queueView.day)
  const done=selected.filter(t=>t.state==='posted').length
  const check=selected.filter(t=>postFinished(t)&&t.state!=='posted').length
  const summary=[selected.length-done-check?('ในคิว '+(selected.length-done-check)):'',done?'โพสต์แล้ว '+done:'',check?'ตรวจสอบ '+check:''].filter(Boolean).join(' · ')
  const date=queueView.day==null?'':new Date(queueView.day*86400000).toLocaleDateString('th-TH',{timeZone:'UTC',day:'numeric',month:'short'})
  if(!selected.length){
    return board+`<div id="day-tasks" class="block pair"><b>${date?date+' · ':''}ยังไม่มี Task</b>
      ${(queueView.day!=null&&queueView.day<queueView.today)||demo?'':current.active?'<small>พักอัตโนมัติก่อนเพิ่มคลิป</small>':'<button class="hot" data-act="videoLibrary">＋ เพิ่มจากคลัง</button>'}</div>`
  }
  return `${board}<div id="day-tasks" class="block">
  <div class="pair"><h3>Task ${date||'ทั้งหมด'} · ${summary}</h3><small class="orange">${esc(cfg.profile)} · ${cfg.platforms.map(p=>names[p]+' '+esc(cfg.accounts?.[p]||'')).join(' / ')}${cfg.platforms.includes('facebook')&&cfg.facebook_page?' · ID '+esc(cfg.facebook_page):''}</small></div>
  <small>${current.balance==null?'ตรวจเครดิตก่อน Run':'เครดิตล่าสุด '+num(current.balance)+' KIE'} · ${cfg.times.map(esc).join(' / ')} น. · ถ้าเหลือไม่ถึง 2 ชม. งานที่ยังไม่เริ่มสร้างจะเลื่อนไปรอบถัดไป</small>
  <div class="task-list">${selected.map(t=>`<div class="task task-row${t.state==='posted'?' posted':''}"><div class="task-time"><b>${when(t.at)}</b><small class="task-duration">${t.seconds} วินาที</small>${taskPoster(t)}</div><div class="task-body"><div class="pair"><b>${when(t.at)} · ${t.seconds} วิ</b><small>เสียงพากย์ ≈ ${voiceEstimate(t.seconds).toFixed(1)} เครดิต KIE</small>${taskBadge(t)}</div>${postInfo(t)}${t.state==='queued'&&!previewBusy(t)?`<small>สร้างอัตโนมัติ ${when(t.at-7200)}</small>`:''}
  ${t.direction?`<small class="orange">${esc([t.direction.split(' · ')[0],t.angle].filter(Boolean).join(' · '))}</small>`:''}
  ${storyCard(t)}</div></div>`).join('')}</div></div>
  `
}
const periods={all:'ทั้งหมด',month:'เดือนนี้',today:'วันนี้'}
function reportDay(seconds){
  return new Date((seconds+7*3600)*1000).toISOString().slice(0,10)
}
function report(){
  const available=demo?[current].filter(Boolean):list
  if(!available.some(c=>c.id===reportChannel))reportChannel=''
  const channels=available.filter(c=>!reportChannel||c.id===reportChannel)
  const today=reportDay(Date.now()/1000)
  $('#page').dataset.day=today
  const prefix=range==='today'?today:range==='month'?today.slice(0,7):''
  const rows=[]
  const breakdown=[]
  const totals={ok:0,waiting:0,check:0}
  for(const c of channels){
    const counts={ok:0,waiting:0,check:0}
    for(const task of c.tasks){
      if(['queued','making','ready','cancelled'].includes(task.state))continue
      const platforms=task.platforms.filter(p=>!platformFilter||p===platformFilter)
      if(!platforms.length)continue
      const time=task.resultAt||task.sentAt||task.at
      if(prefix&&!reportDay(time).startsWith(prefix))continue
      const results=platforms.map(p=>{
        const result=task.results?.[p]
        const kind=deliveryKind(task,result)
        counts[kind]++
        totals[kind]++
        return {platform:p,kind,result}
      })
      const kind=results.some(r=>r.kind==='check')?'check':results.some(r=>r.kind==='waiting')?'waiting':'ok'
      rows.push({task,channel:c,time,results,kind})
    }
    breakdown.push({c,...counts,total:counts.ok+counts.waiting+counts.check})
  }
  rows.sort((a,b)=>b.time-a.time)
  breakdown.sort((a,b)=>b.total-a.total)
  const total=totals.ok+totals.waiting+totals.check
  const percent=n=>total?100*n/total:0
  const max=Math.max(1,...breakdown.map(row=>row.total))
  const label={ok:'โพสต์แล้ว',waiting:'รอยืนยัน',check:'ต้องตรวจสอบ'}
  const filters=Object.entries(periods).map(([key,name])=>
    `<button data-range="${key}" aria-pressed="${range===key}">${name}</button>`).join('')
  const stats=Object.keys(label).map(key=>`<div class="rb-stat ${key}"><small>${label[key]}</small><b>${num(totals[key])}</b></div>`).join('')
  const bars=breakdown.map(({c,ok,waiting,check,total})=>`
    <div class="rb-channel">
      <button class="rb-name" data-channel="${esc(c.id)}" data-open="${c.draftStep||4}" title="เปิด ${esc(c.config.name)}">
        <span class="page-avatar">${avatar(c.config)}</span><span>${esc(c.config.name)}</span>
      </button>
      <div class="rb-track" aria-hidden="true"><i style="width:${100*ok/max}%"></i><i style="width:${100*waiting/max}%"></i><i style="width:${100*check/max}%"></i></div>
      <span class="rb-numbers" aria-label="สำเร็จ รอยืนยัน ต้องตรวจสอบ"><b>${num(ok)}</b><b>${num(waiting)}</b><b>${num(check)}</b></span>
    </div>`).join('')
  const history=rows.slice(0,historyLimit).map(({task:t,channel:c,results,time,kind})=>`
    <details class="rb-item" data-history-id="${esc(t.id)}">
      <summary><div><b>${esc(t.title||'คลิป')}</b><small>${esc(c.config.name)} · ${t.resultAt||t.sentAt?'':'ตามกำหนด '}${new Date(time*1000).toLocaleString('th-TH',{timeZone:'Asia/Bangkok',day:'numeric',month:'short',year:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})}</small></div>
      <span class="rb-state ${kind}">${kind==='check'&&t.state==='missed'?'เลยเวลาโพสต์':label[kind]}</span></summary>
      <div class="rb-detail">
      ${results.map(({platform:p})=>deliveryRow(c,t,p)).join('')}
      ${t.spent?`<small>${esc(t.spent)}</small>`:''}
      ${t.note&&kind==='check'?`<small>${esc(t.note)}</small>`:''}
      ${t.facebookPostId&&kind==='check'?`<small>รหัสโพสต์ Facebook สำหรับตรวจสอบ · ${esc(t.facebookPostId)}</small>`:''}
      ${t.hasClip?`<a href="/clip/${esc(c.id)}/${esc(t.id)}" target="_blank" rel="noopener">ดูคลิป ↗</a>`:''}
      ${c.config.method!=='chrome'&&t.retryable&&kind==='check'?`<button data-retry="${esc(t.id)}" data-owner="${esc(c.id)}">ส่งซ้ำทุกปลายทางที่ล้มเหลว</button>`:''}
      </div></details>`).join('')
  return `<section class="results-board">
    <div class="rb-heading"><h2>ผลลัพธ์</h2>
      <div class="rb-period" role="group" aria-label="ช่วงเวลา">${filters}</div>
    </div>
    <div class="rb-filters">
      <select aria-label="ช่อง" id="report-channel"><option value="">ทุกช่อง</option>${available.map(c=>`<option value="${esc(c.id)}" ${reportChannel===c.id?'selected':''}>${esc(c.config.name)}</option>`).join('')}</select>
      <select id="report-platform" aria-label="แพลตฟอร์ม"><option value="">ทุกแพลตฟอร์ม</option>${Object.entries(names).map(([p,n])=>`<option value="${p}" ${platformFilter===p?'selected':''}>${n}</option>`).join('')}</select>
      <small>เวลาไทย</small>
    </div>
    <div class="rb-summary" aria-live="polite">
      <div class="rb-total"><div class="rb-ring" role="img" aria-label="อัตราโพสต์สำเร็จ ${total?Math.round(percent(totals.ok))+'%':'ยังไม่มีข้อมูล'}" style="--success:${percent(totals.ok)}%;--pending:${percent(totals.ok+totals.waiting)}%;--rest:${total?'#ff8778':'#393d43'}"><b>${total?Math.round(percent(totals.ok))+'%':'—'}</b></div>
      <div><small>โพสต์ทั้งหมด</small><b>${num(total)}</b></div></div>${stats}
    </div>
    ${breakdown.length?`<section class="rb-box"><div class="pair"><h3>ผลรายช่อง</h3><small>สำเร็จ　 รอยืนยัน　 ตรวจสอบ</small></div>${bars}</section>`:''}
    <section class="rb-box"><div class="pair"><h3>ประวัติการโพสต์</h3><small>${num(rows.length)} คลิป</small></div>
    ${history||'<div class="rb-empty">ยังไม่มีผลการโพสต์ในช่วงนี้</div>'}
    ${rows.length>historyLimit?'<button data-act="moreHistory">ดูเพิ่มเติม</button>':''}</section>
  </section>`
}
function validate(){
  if(!cfg.name||destinationError()||!kieReady()){
    step=1;throw Error(destinationError()||'กรอกชื่อช่องและตรวจสอบ KIE API Key')
  }
  if(pendingReference?.field==='ideas')throw Error('รอแนวทางใหม่แล้วเลือกก่อนสร้าง Task')
  if(cfg.toneTyping&&!cfg.tone?.trim())throw Error('กรอกโทนการเล่าหรือเลือกจากตัวอย่าง')
  if(!cfg.narration?.trim())throw Error('เลือกวิธีเล่าหรือเขียนวิธีเล่าก่อน')
  if(cfg.directionSource==='manual'&&cfg.manualDirection?.trim())throw Error('กดเพิ่มแนวทางเพื่อใช้ข้อความที่พิมพ์ไว้')
  if(!cfg.theme)throw Error('เลือกแนวทางช่องหรือพิมพ์เองก่อนสร้าง Task')
  if(archivedLook(cfg.template)){
    step=3;throw Error('เลือก Motion Graphic สำหรับงานใหม่ก่อน')
  }
  if(!cfg.template||!durationBounds()){
    step=3;throw Error('กรอกธีม โครงเรื่อง และความยาว 15–180 วินาที')
  }
  if(!validSchedule())throw Error('เลือกวันและเวลาที่ไม่ซ้ำกัน')
}
let demoDurationBag={low:null,high:null,remaining:[],last:null}
function nextDemoSeconds(){
  const bounds=durationBounds()
  if(!bounds)throw Error('เลือกช่วงความยาว 15–180 วินาทีเป็นจำนวนเต็ม')
  const [low,high]=bounds
  if(demoDurationBag.low!==low||demoDurationBag.high!==high){
    demoDurationBag={low,high,remaining:[],last:demoDurationBag.last}
  }
  if(low===high){demoDurationBag.last=low;return low}
  if(!demoDurationBag.remaining.length){
    const pool=Array.from({length:high-low+1},(_,i)=>low+i)
    for(let i=pool.length-1;i>0;i--){
      const j=Math.floor(Math.random()*(i+1))
      ;[pool[i],pool[j]]=[pool[j],pool[i]]
    }
    if(pool[0]===demoDurationBag.last){
      const j=1+Math.floor(Math.random()*(pool.length-1))
      ;[pool[0],pool[j]]=[pool[j],pool[0]]
    }
    demoDurationBag.remaining=pool
  }
  const seconds=demoDurationBag.remaining.shift()
  demoDurationBag.last=seconds
  return seconds
}
function refreshDemoDurations(){
  if(!demo||!current||!durationBounds())return
  current.config={...current.config,low:cfg.low,high:cfg.high}
  for(const task of current.tasks.filter(t=>t.state==='queued'))task.seconds=nextDemoSeconds()
}
function sample(){
  const now=Date.now()/1000
  const future=[]
  const day=new Date((now+7*3600)*1000)
  day.setUTCHours(0,0,0,0)
  for(let i=0;i<22&&future.length<2;i++){
    if(cfg.days.includes((day.getUTCDay()+6)%7)){
      for(const clock of [...cfg.times].sort()){
        const [h,m]=clock.split(':').map(Number)
        const at=day.getTime()/1000+(h-7)*3600+m*60
        if(at>=now+7200)future.push(at)
      }
    }
    day.setUTCDate(day.getUTCDate()+1)
  }
  const tasks=['ทำไมแมวชอบกล่องมากกว่าบ้านแพง ๆ','เสียงกรนที่ไม่ใช่เสียงหลับ','แมวจำชื่อเราได้ไหม','ทำไมแมวชอบนั่งทับคีย์บอร์ด'].map((title,i)=>({
    id:'sample'+i,at:i<2?now+(i-1.5)*21600:future[i-2],title,story:'เริ่มจากเจ้าของที่สงสัยพฤติกรรมของแมว พาไปหาคำตอบ แล้วถามว่าบ้านคุณเป็นเหมือนกันไหม',
    seconds:nextDemoSeconds(),profile:cfg.profile,platforms:cfg.platforms,state:i<2?'posted':'queued',
    results:i<2?Object.fromEntries(cfg.platforms.map(p=>[p,{ok:true}])):{}
  }))
  const selected=cfg.selectedDirections||[]
  if(selected.length){
    const cards=directionRows()
    tasks.slice(2).forEach((task,i)=>{
      const direction=selected[i%selected.length]
      const card=cards.find(row=>directionValue(row)===direction)
      task.direction=direction
      const angles=card?.angles?.split('|')
      if(angles)task.angle=angles[Math.floor(i/selected.length)%angles.length]
      task.title=(task.angle&&'ตัวอย่างมุมเล่า · '+task.angle)||(i>=selected.length&&card?.second)||card?.example||card?.name||direction
      task.story=card?.scope||direction
    })
  }
  return {id:'sample',pages:facebookPages.length?facebookPages:demoPages(),config:structuredClone(cfg),tasks,balance:8400,active:false}
}
function toggle(arr,value){
  if(arr.includes(value))arr.splice(arr.indexOf(value),1)
  else arr.push(value)
}
$('#page').oninput=e=>{
  const platform=e.target.dataset.platformChoice
  if(platform){
    if(current?.active)return
    toggle(cfg.platforms,platform)
    dirty=true;draw();$(`[data-platform-choice="${platform}"]`)?.focus({preventScroll:true});rememberProgress();return
  }
  if(e.target.dataset.socialAccount){
    const platform=e.target.dataset.socialAccount
    chooseSocial(platform,availableSocialAccounts(platform).find(row=>row.id===e.target.value))
    draw();$(`#social-${platform}`)?.focus({preventScroll:true});rememberProgress();return
  }
  if(e.target.id==='facebookAccount'){
    chooseFacebook(availableAccounts().find(row=>row.id===e.target.value))
    return draw()
  }
  const el=e.target,d=el.dataset
  if(el.name==='coverType'){
    if(el.value==='page'){cfg.cover='';dirty=true;draw()}
    else $('#channelFile').hidden=false
    return
  }
  if(el.id==='channelFile'){
    const file=el.files[0]
    if(!file)return
    if(file.size>512000||!['image/jpeg','image/png','image/webp'].includes(file.type))return say('ใช้ภาพ JPG, PNG หรือ WebP ขนาดไม่เกิน 500 KB')
    const reader=new FileReader()
    const target=cfg
    reader.onload=()=>{if(target===cfg){cfg.cover=reader.result;dirty=true;draw()}}
    reader.readAsDataURL(file)
    return
  }
  if(d.combine){
    const ids=new Set(cfg.referenceIds||[])
    if(el.checked&&ids.size>=5){el.checked=false;return say('เลือกได้ไม่เกิน 5 คลิป')}
    if(el.checked)ids.add(d.combine);else ids.delete(d.combine)
    cfg.referenceIds=[...ids];cancelSuggestion();dirty=true;rememberProgress()
    el.closest('details').querySelector('summary').textContent='เพิ่มเติม · '+ids.size+'/5'
    updateClipActions()
    return
  }
  if(d.history){
    historySelection[d.history]=el.value
    if(el.value!==''){delete url[d.history];delete referenceFiles[d.history]}
    const row=referenceHistory[Number(el.value)]
    if(d.history==='theme'){cancelSuggestion();cfg.referenceIds=el.value!==''&&row?.id?[row.id]:[]}
    if(el.value!==''&&row?.[d.history]){
      if(d.history==='theme'){useStory(row);cfg.referenceIds=row.id?[row.id]:[]}
      else{motionFilter='ของฉัน';cfg.template=row.template;cfg.motionName=row.name;cfg.motionMode='pick';workPopup.close()}
      dirty=true
    }
    draw()
    return
  }
  if(d.conceptSelect&&el.value!==''){
    const field=d.conceptSelect
    cfg[field]=conceptOptions(field)[Number(el.value)].text
    dirty=true;draw();return
  }
  if(el.id==='template-name'&&motionDraft){motionDraft.name=el.value;rememberProgress();return}
  if(d.referenceUrl){
    url[d.referenceUrl]=el.value.trim()
    delete historySelection[d.referenceUrl]
    if(url[d.referenceUrl]){
      delete referenceFiles[d.referenceUrl]
      const upload=$('[data-reference-file="'+d.referenceUrl+'"]')
      upload.value=''
      upload.nextElementSibling.textContent=upload.closest('.cp-drop')?'↑　ลากวิดีโอมาวาง หรือคลิกเพื่อเลือก':'↑ อัปโหลด MP4 · สูงสุด 80 MB'
    }
    if(d.referenceUrl==='theme')updateClipActions()
    rememberProgress();return
  }
  if(d.referenceFile){
    const file=el.files[0]
    if(!file)return
    if(['template','theme'].includes(d.referenceFile)){
      if(file.size>80*1024*1024){el.value='';return say('เลือกไฟล์ MP4 ไม่เกิน 80 MB')}
      url[d.referenceFile]=$('[data-reference-url="'+d.referenceFile+'"]').value=''
      el.nextElementSibling.textContent=file.name
    }
    delete historySelection[d.referenceFile]
    referenceFiles[d.referenceFile]=file
    if(d.referenceFile==='theme')updateClipActions()
    rememberProgress();return
  }
  if(el.id==='report-channel'){reportChannel=el.value;historyLimit=20;draw();return}
  if(el.id==='report-platform'){platformFilter=el.value;historyLimit=20;draw();return}
  if(d.edit){
    const task=current.tasks.find(t=>t.id===d.id)
    if(task?.state==='queued'&&!current.active){
      task[d.edit]=el.value
      taskEdits[task.id]={...taskEdits[task.id],[d.edit]:el.value}
      rememberProgress()
    }
    return
  }
  if(d.timePart){
    const slot=el.closest('[data-time-slot]')
    const index=Number(slot.dataset.timeSlot)
    const hour=slot.querySelector('[data-time-part="hour"]').value
    const minute=slot.querySelector('[data-time-part="minute"]').value
    cfg.times[index]=hour||minute?`${hour}:${minute}`:''
    const saveSchedule=$('[data-act="saveSchedule"]')
    if(saveSchedule)saveSchedule.hidden=!scheduleChanged()
    $(`[data-lead="${index}"]`).textContent=lead(cfg.times[index])
  }
  if(d.key){
    if(d.key==='name')cfg.customName=el.value.trim()
    if(['kie','social'].includes(d.key)){
      keys[d.key]=el.value.trim()
      if(d.key==='kie'){kieError='';creditPreview=undefined;updateKeyGate();header()}
      return
    }
    if(d.key==='channelIdea'&&el.value.trim()!==(cfg.channelIdea||'')){
      cancelSuggestion()
      cfg.priorNames=priorIdeaNames()
      cfg.directions=[];cfg.selectedDirections=[];cfg.theme=''
      $('#direction-results')?.replaceChildren()
      $('.direction-count').textContent='เลือกแล้ว 0 แนว'
    }
    cfg[d.key]=el.type==='number'?Number(el.value):el.value.trim()
    if(d.key==='low'||d.key==='high')refreshDemoDurations()
    if(d.key==='narration')cfg.customNarration=cfg.narration
    if(d.key==='voice'){

      $('#voice-player')?.pause();$('#voice-player')?.remove()
      $('#voice-note').textContent=voiceChoices.find(item=>item.id===selectedVoice())?.note||''
    }
    if(el.type==='number')cost()
    if(step===3&&!cpPane)refreshPilotCard()
  }
  if(d.key==='name')$('#channelPreview').innerHTML=avatar(cfg)
  if(d.key||d.timePart){dirty=true;rememberProgress()}
}
document.body.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b||busy||(b.closest('dialog')&&b.closest('dialog')!==workPopup&&!b.closest('#cp-dialog')))return
  const d=b.dataset
  if(d.queueDay!==undefined||d.week!==undefined){
    const day=d.queueDay===undefined?undefined:Number(d.queueDay)
    const scroll=b.closest('.qb-calendar').querySelector('.qb-week').scrollLeft
    if(d.week!==undefined)queueView.start=Number(d.week)
    queueView.day=queueView.day===day?undefined:day
    draw()
    const week=$('.qb-week')
    if(d.week===undefined)week.scrollLeft=scroll
    const focus=day==null?week.querySelector('button:enabled'):week.querySelector(`[data-queue-day="${day}"]`)
    focus?.focus({preventScroll:true})
    if(queueView.day!=null)($('#day-tasks .task-row')||$('#day-tasks')).scrollIntoView({block:'nearest'})
    else if(d.week!==undefined)focus?.scrollIntoView({block:'nearest',inline:'nearest'})
    return
  }
  if(d.pane!==undefined)return showPane(d.pane)
  if(d.ideaBatch)return editIdeaInChat(d.ideaBatch)
  if(d.ideaChat)return editIdeaInChat(d.ideaChat,Number(d.ideaIndex))
  if(d.pilot)return pilotAction(d.pilot)
  if(d.pickIdea!==undefined){cpPreview=Number(d.pickIdea);return conceptPanel()}
  if(d.deleteTask||d.confirmTaskDelete||d.tone!==undefined)return
  if(d.act==='videoLibrary'||d.act==='newMotion'||['taskLookPicker','lookZoom','cut','motionSource','savePrompt','taskSettings','taskLibrary','useVideo','confirmVideo','saveTask','postNow','workClose'].some(k=>k in d))return
  if(d.version)return previewVersion(b)
  if(d.socialConnect)return working(()=>socialAccountAction(d.socialConnect,false,d.socialReconnect))
  if(d.socialVerify)return working(()=>socialAccountAction(d.socialVerify,true))
  if(d.do?.startsWith('page:')){
    selectPage(facebookPages[Number(d.do.slice(5))])
    return draw()
  }
  const action={'login:ads':'facebookLogin',reloadPages:'facebookPages'}[d.do]
  if(action)return working(()=>accountAction(action))
  if(d.do==='newPage'){
    if(!cfg.facebook_person)return say('เข้าสู่ระบบ Facebook ก่อนสร้างเพจ')
    pageDraft={}
    return newPage()
  }
  if(d.manage){
    const menu=$('#manage-'+d.manage)
    menu.hidden=!menu.hidden
    b.setAttribute('aria-expanded',String(!menu.hidden))
    return
  }
  if(d.deleteChannel||d.do==='channelTrash'||d.confirmDelete||d.restoreChannel){
    return manageChannel(b)
  }
  const a=({new:'add',addChannel:'add',examples:'demo'})[d.do]||d.act
  if(a==='advancedConcept'){cpAdvanced=!cpAdvanced;changingRef=false;return draw()}
  if(a==='changeRef'){changingRef=true;return draw()}
  if(a==='refreshRef'&&referenceStudio()){
    if(confirm('แกะใหม่จะใช้เครดิต KIE และเริ่มชุดเรื่องใหม่ ค่าที่ปรับในแชทจะถูกแทนที่ ต้องการแกะใหม่หรือไม่?'))
      return startAnalysis('theme',{id:referenceStudio().reference,name:cfg.theme},true)
    return
  }
  if(a==='keepRef'){changingRef=false;delete referenceFiles.theme;delete url.theme;return draw()}
  if(d.useRef){
    const row=referenceHistory.find(r=>r.id===d.useRef)
    cpPane=''
    if(row)return startAnalysis('theme',row)
    return draw()
  }
  if(d.monitor){
    openMonitor(d.monitor)
    if(b.classList.contains('task-poster'))$('#monitor-view video')?.play().catch(()=>{})
    return
  }
  if(d.trial){
    const channel=current.id
    b.disabled=true
    b.textContent=d.trial==='previewClip'?'เข้าคิว…':'กำลังยกเลิก…'
    try{
      const result=await request('action/'+d.trial,{id:channel,revision:current.revision,task:d.id})
      if(current?.id===channel&&step===4){
        const t=current.tasks.find(row=>row.id===d.id)
        const updated=result.tasks.find(row=>row.id===d.id)
        if(t&&updated){Object.assign(t,updated);draw()}
      }
    }catch(err){say(err.message);draw()}
    return
  }
  if(d.story)return working(async()=>{
    const task=current.tasks.find(t=>t.id===d.id)
    const result=await request('action/storyEdit',{id:current.id,revision:current.revision,task:d.id,job:task.editor?.job,op:d.story})
    list=[result,...list.filter(c=>c.id!==result.id)]
    current=result
    taskEdits={}
    rememberProgress()
  })
  if(d.do?.startsWith('go:'))d.tab=d.do.slice(3)
  if(a==='exit'&&!offlineDemo){location.assign(location.pathname);return}
  if(a==='clearCover'){cfg.cover='';dirty=true;draw();return}
  if(a==='changeKey'){
    if(usingSavedKey())keys.kie=''
    else delete keys.kie
    kieError='';creditPreview=undefined
    draw();return $('#kie')?.focus()
  }
  if(d.guide!==undefined){guideStep=Number(d.guide);draw();return}
  if(a==='sameDirection'){
    const row=analyzedChannelReference()
    if(!row)return say('เลือกคลิปและแกะเนื้อเรื่องก่อน')
    const topic=row.theme.split('\n')[0].replace(/^หัวข้อช่อง · /,'').trim()
    const values=[...new Set([...(cfg.selectedDirections||[]),topic])]
    setDirections(values)
    cpPane=''
    return draw()
  }
  if(a==='suggest')return suggest()
  if(d.source){switchDirectionSource(d.source);dirty=true;return draw()}
  if(a==='editStyle'||a==='adaptStyle'){
    if(a==='editStyle')cfg.narration=cfg.customNarration||''
    cfg.editStyle=true;cfg.narrationName=cfg.customStyleName||''
    dirty=true;draw();return $('[data-key=narration]').focus()
  }
  if(d.styleIndex!==undefined){
    if(cfg.editStyle){cfg.customNarration=cfg.narration;cfg.customStyleName=cfg.narrationName}
    const [name,,style]=styleOptions()[Number(d.styleIndex)]
    cfg.narration=style;cfg.narrationName=name;cfg.editStyle=false;dirty=true;return draw()
  }
  if(a==='saveStyle'){
    if(!cfg.narration?.trim()||!cfg.narrationName?.trim())return say('ใส่ชื่อและวิธีเล่าก่อนบันทึก')
    const rows=templates('narration')
    if(rows.some(r=>r.name===cfg.narrationName&&r.text!==cfg.narration))return say('ชื่อนี้มีแล้ว ลองตั้งชื่อใหม่')
    try{localStorage.setItem(libraryKey('narration'),JSON.stringify([{name:cfg.narrationName,text:cfg.narration},...rows.filter(r=>r.name!==cfg.narrationName)]))}
    catch{return say('บันทึกวิธีเล่าไม่ได้')}
    cfg.editStyle=false;cfg.customNarration='';cfg.customStyleName='';dirty=true;return draw()
  }
  if(a==='addManual'||d.manual!==undefined){
    const value=a==='addManual'?cfg.manualDirection?.trim():templates('theme').filter(t=>t.manual)[Number(d.manual)].text
    if(!value)return say('พิมพ์แนวทางก่อน')
    const values=cfg.selectedDirections||[]
    if(values.includes(value))return say('เลือกแนวนี้ไว้แล้ว')
    if(a==='addManual'){
      try{const rows=templates('theme');if(!rows.some(r=>r.text===value))localStorage.setItem(libraryKey('theme'),JSON.stringify([{manual:true,text:value,name:value.slice(0,50)},...rows]))}
      catch{say('บันทึกในคลังไม่ได้ แต่เพิ่มในช่องแล้ว')}
      cfg.manualDirection=''
    }
    return setDirections([...values,value])
  }
  if(a==='allDirections')return setDirections(directionRows().map(directionValue))
  if(a==='clearDirections')return setDirections([])
  if(d.direction!==undefined){
    const value=directionValue(directionRows()[Number(d.direction)])
    const selected=[...(cfg.selectedDirections||[])]
    toggle(selected,value)
    return setDirections(selected)
  }
  if(d.lookFilter){
    motionFilter=d.lookFilter
    $('#motion-picker').innerHTML=motionLibrary()
    return
  }
  if(d.motionIndex!==undefined)return chooseLook(d.motionIndex)
  if(a==='copyReference'){
    const message=pendingReference.message
    navigator.clipboard.writeText(message).then(()=>say('คัดลอกแล้ว วางในแชต Codex เดิมได้เลย')).catch(()=>window.prompt('คัดลอกข้อความนี้',message))
    return
  }
  if(a==='useReference'&&pendingReference?.ready){
    if(pendingReference.ready.analysis)return applyStudioReference(pendingReference)
    if(pendingReference.field==='ideas'&&!sameDirectionRequest(pendingReference)){
      pendingReference=null;updateReferenceStatus();rememberProgress();return
    }
    const {field,ready,label}=pendingReference
    applyReference(field,ready,label)
    if(field==='template')openMotion()
    else {cpPane='theme';if(!cfg.theme)cfg.themeMode='pick'}
    pendingReference=null;draw();return
  }
  if(a==='cancelReference'){pendingReference=null;draw();return}
  if(a==='resetMotion'){motionDraft=null;openMotion();return draw()}
  if(a==='saveMotion'&&motionDraft){
    const name=motionDraft.name.trim()
    if(!name)return say('ตั้งชื่อเทมเพลตก่อนบันทึก')
    if(conceptOptions('template').some(t=>t.name===name))return say('มีชื่อนี้แล้ว กรุณาตั้งชื่อใหม่')
    const saved=[{...motionDraft,name},...templates('template')]
    try{localStorage.setItem(libraryKey('template'),JSON.stringify(saved))}
    catch{return say('พื้นที่เก็บเทมเพลตในเบราว์เซอร์ไม่พอ')}
    motionFilter='ของฉัน';cfg.template=motionDraft.text;cfg.motionName=name;cfg.motionMode='pick'
    motionDraft=null;dirty=true;workPopup.close();draw();say('บันทึกและเลือกเทมเพลตแล้ว');return
  }
  if(d.foundPost){
    const channel=demo?current:list.find(c=>c.id===d.owner)
    const task=channel?.tasks.find(t=>t.id===d.foundPost)
    const row=task?.results?.[d.targetPlatform]
    if(row?.state!=='unknown'||row.postId)return say('งานนี้ต้องใช้การตรวจผลจากปลายทาง')
    const snapshot=task.config||channel.config
    const account=snapshot.accounts?.[d.targetPlatform]||snapshot.social_targets?.[d.targetPlatform]||snapshot.facebook_page||names[d.targetPlatform]
    workModal('ยืนยันโพสต์ที่พบ',`<p>คลิป “${esc(task.title)}” · ${esc(names[d.targetPlatform])} · บัญชี ${esc(account)}</p>
      <label for="found-post-url">ลิงก์เต็มของโพสต์ที่เผยแพร่แล้ว</label><input id="found-post-url" type="url" required maxlength="2000" pattern="https://.*" placeholder="https://…" autocomplete="off">
      <label class="line"><input id="found-post-confirm" type="checkbox">ฉันตรวจแล้วว่าเป็นคลิปนี้บนบัญชีที่เลือก และเผยแพร่ให้มองเห็นได้แล้ว ไม่ใช่ฉบับร่าง งานกำลังประมวลผล หรืองานรอตรวจ</label>
      <small>บันทึกเป็นการยืนยันจากผู้ใช้พร้อมลิงก์ คำสั่งนี้ไม่อัปโหลดหรือโพสต์คลิป</small>
      <div class="line"><button data-work-close>ยกเลิก</button><button class="hot" data-save-found-post="${esc(task.id)}" data-owner="${esc(channel.id)}" data-target-platform="${esc(d.targetPlatform)}">ยืนยันพบโพสต์</button></div>`)
    $('#found-post-url').focus()
    return
  }
  if(d.saveFoundPost){
    const input=$('#found-post-url')
    if(!input?.reportValidity())return
    if(!$('#found-post-confirm').checked)return say('ยืนยันว่าเป็นคลิปนี้บนบัญชีที่เลือกและเผยแพร่แล้วก่อนบันทึก')
    return working(async()=>{
      const channel=demo?current:list.find(c=>c.id===d.owner)
      const task=channel?.tasks.find(t=>t.id===d.saveFoundPost)
      const row=task?.results?.[d.targetPlatform]
      if(row?.state!=='unknown'||row.postId)throw Error('งานนี้ต้องใช้การตรวจผลจากปลายทาง')
      const url=input.value.trim()
      let result
      if(demo){
        task.results[d.targetPlatform]={...row,ok:true,state:'posted',url,reason:'ผู้ใช้ยืนยันโพสต์พร้อมลิงก์',confirmedBy:'operator',retryable:false}
        task.state=task.platforms.every(p=>task.results[p]?.ok)?'posted':'partial'
        result=channel
      }else result=await request('action/resolvePost',{id:d.owner,task:d.saveFoundPost,platform:d.targetPlatform,confirm:true,outcome:'found',url})
      list=list.map(c=>c.id===result.id?result:c)
      if(current?.id===result.id)current=result
      workPopup.close()
      say('บันทึกการยืนยันจากผู้ใช้พร้อมลิงก์แล้ว · ไม่ได้ส่งคลิปใหม่')
      scheduleRefresh()
    })
  }
  if(d.resolvePost){
    const platform=names[d.targetPlatform]||d.targetPlatform
    if(!window.confirm('ตรวจรายการ Posts หรือ YouTube Studio ของ '+platform+' รวมถึงงานกำลังประมวลผล งานรอตรวจ และฉบับร่างแล้ว ไม่พบคลิปนี้ใช่ไหม? การไม่พบในหน้าโปรไฟล์สาธารณะอย่างเดียวยังยืนยันไม่ได้\n\nการยืนยันจะปลดล็อกให้ลองส่งใหม่ได้ภายหลัง คำสั่งนี้ยังไม่โพสต์คลิป'))return
  }
  if(d.retry||d.checkPost||d.resolvePost)return working(async()=>{
    const channel=demo?current:list.find(c=>c.id===d.owner)
    const task=channel?.tasks.find(t=>t.id===(d.retry||d.checkPost||d.resolvePost))
    if(!task)throw Error('ไม่พบงานนี้ กรุณาเปิด Task อีกครั้ง')
    let result
    if(demo){
      const row=task.results[d.targetPlatform]
      if(d.retry&&row?.retryable!==true)throw Error('งานนี้ต้องตรวจผลก่อนส่งใหม่')
      if(d.resolvePost&&(row?.state!=='unknown'||row.postId))throw Error('งานนี้ต้องใช้การตรวจผลจากปลายทาง')
      task.results[d.targetPlatform]=d.resolvePost?{...row,ok:false,state:'failed',reason:'ผลจำลอง · ตรวจเองแล้วไม่พบโพสต์',retryable:true}:
        {...row,ok:true,state:'posted',reason:'ผลจำลอง · โพสต์แล้ว',retryable:false}
      task.state=task.platforms.every(p=>task.results[p]?.ok)?'posted':'partial'
      result=channel
    }else result=await request('action/'+(d.resolvePost?'resolvePost':d.checkPost?'checkPost':'retry'),{
      id:d.owner,task:d.retry||d.checkPost||d.resolvePost,platform:d.targetPlatform,
      ...(d.resolvePost?{confirm:true,outcome:'not_found'}:{})})
    list=list.map(c=>c.id===result.id?result:c)
    if(current?.id===result.id)current=result
    say(result.warning||(d.resolvePost?'บันทึกผลตรวจแล้ว · ยังไม่ได้ส่งคลิปใหม่':d.checkPost?'ตรวจผลการโพสต์แล้ว':'ส่งคำขอโพสต์ซ้ำแล้ว'))
    scheduleRefresh()
  })
  if(a==='demo'){location.assign('?demo=1');return}
  if(a==='add'){
    choose(null,1)
    return
  }
  if(d.channel){
    const channel=demo?current:list.find(c=>c.id===d.channel)
    if(d.open==='copy'){
      const copy=structuredClone(channel.config)
      choose(null,1)
      cfg={...copy,name:copy.name+' (สำเนา)',profile:'',shared:false,facebook_account:'',facebook_page:'',facebook_person:'',social_accounts:{},social_targets:{},picture:'',accounts:{}}
      draw()
      return
    }
    if(d.open==='stop')return working(async()=>{
      const stopped=demo?{...channel,active:false}:await request('action/stop',{id:channel.id})
      list=list.map(c=>c.id===stopped.id?stopped:c)
      choose(stopped,0)
    })
    return choose(channel,d.open?Number(d.open):channel.draftStep||4)
  }
  if(a==='saveSchedule'||(step===2&&scheduleChanged()&&(a==='next'||d.tab==='4'||d.tab==='3'))){
    if(!validSchedule())return say('เลือกวันและเวลาที่ไม่ซ้ำกัน')
    return working(async()=>{
      const result=await request('action/schedule',{id:current.id,revision:current.revision,days:cfg.days,times:cfg.times})
      list=list.map(c=>c.id===result.id?result:c)
      current=structuredClone(result)
      queueView={}
      step=a==='next'||d.tab==='3'?3:4
      window.scrollTo(0,0)
    })
  }
  if(d.tab==='1'&&!step&&!current&&!pendingReference)return choose(null,1)
  if(d.tab!==undefined){
    if(d.tab==='4'&&!current&&!demo&&list.length===1)return choose(list[0],list[0].draftStep||4)
    if(d.tab==='5'&&step!==5){reportChannel='';platformFilter='';range='all';historyLimit=20}
    step=Number(d.tab);draw();window.scrollTo(0,0);return}
  if(d.range){range=d.range;historyLimit=20;draw();document.querySelector('[data-range][aria-pressed=true]').focus({preventScroll:true});return}
  if(a==='moreHistory'){historyLimit+=20;draw();return}
  if(a==='analyze')return startAnalysis(d.field)
  if(a==='studioSend')return sendStudioMessage()
  if(a==='voicePreview'){
    const id=selectedVoice()
    let audio=$('#voice-player')
    if(!audio){
      audio=document.createElement('audio')
      audio.id='voice-player';audio.controls=true
      audio.setAttribute('aria-label','ตัวอย่างเสียงพากย์')
      $('#voice-note').after(audio)
    }
    if(audio.dataset.id!==id){
      audio.dataset.id=id
      audio.src=localAudio[id]||'/voice-preview/'+encodeURIComponent(id)
    }
    audio.currentTime=0
    audio.play().catch(()=>{if(audio.isConnected)audio.controls=true})
    return
  }
  if(['next','run','stop','checkKey'].includes(a))return working(async()=>{
    if(a==='run'&&!demo){
      b.textContent='กำลังตรวจเครดิตและบัญชีปลายทาง…'
      b.setAttribute('aria-busy','true')
      clearTimeout(timer)
      $('#toast').textContent=''
    }
    if(a==='checkKey'){
      const saved=usingSavedKey()
      const candidate=saved?undefined:$('#kie').value.trim()
      if(!demo&&!saved&&!candidate)throw Error('กรอก KIE API Key ก่อนตรวจสอบ')
      $('#kie-status').textContent='กำลังตรวจสอบกับ KIE…'
      try{
        const data=demo?{balance:8400}:await request('action/checkKey',{id:current?.id,kie:candidate,useGuideKey:saved&&canUseGuideKey()||undefined,config:current?undefined:cfg})
        if(!demo){
          if(!data.channel?.kieVerified||!data.channel.hasKey)throw Error('กรุณาเปิดโปรแกรมรุ่นล่าสุดแล้วตรวจสอบอีกครั้ง')
          current=data.channel
          list=[current,...list.filter(c=>c.id!==current.id)]
        }
        kieError=''
        delete keys.kie
        creditPreview=data.balance
        say('เชื่อมต่อ KIE สำเร็จ · '+num(data.balance)+' เครดิต')
      }catch(error){
        kieError=error.message
        if(saved&&current)current.kieVerified=false
        throw error
      }
      return
    }
    if(a==='next'&&step<3){
      if(!kieReady())throw Error(checkKeyHint)
      if(step===1&&!cfg.name)cfg.name=cfg.profile.slice(0,80)
      if(step===1&&!cfg.name.trim())throw Error('กรอกชื่อช่อง')
      if(step===1&&destinationError())throw Error(destinationError())
      if(step===2&&!validSchedule())throw Error('เลือกวันและเวลาที่ไม่ซ้ำกัน')
      if(!demo&&(!current||current.draftStep)){
        const result=await request('action/draft',{id:current?.id,config:cfg,step:step+1,...keys})
        list=[result,...list.filter(c=>c.id!==result.id)]
        const carried=pendingReference?.direct&&pendingReference.ready?pendingReference:null
        choose(result,step+1,null,true)
        if(carried){
          pendingReference=carried
          if(step===3)setTimeout(()=>{if(pendingReference===carried&&step===3)applyStudioReference(carried)},0)
        }
      }else step++
      return
    }
    if(a==='next')return
    if(demo){current.active=a==='run';step=4;return}
    const payload={id:current?.id,revision:current?.revision}
    if(a==='run')payload.tasks=current.tasks.filter(t=>t.state==='queued').map(({id,title,story})=>({id,title,story}))
    const result=await request('action/'+a,payload)
    list=[result,...list.filter(c=>c.id!==result.id)]
    choose(result,4)
  })
  if(d.platform)toggle(cfg.platforms,d.platform)
  if(d.day!==undefined)toggle(cfg.days,Number(d.day))
  if(a==='daily')cfg.days=[0,1,2,3,4,5,6]
  if(a==='more'&&cfg.times.length<24)cfg.times.push('')
  if(a==='less'&&cfg.times.length>1)cfg.times.pop()
  if(a==='pickMotion'){
    cfg.motionMode='pick'
  }
  if(a==='customMotion')cfg.motionMode='custom'
  dirty=true;draw()
})
async function refresh(first=false){
  if(window.motionAccountReady && !await window.motionAccountReady){if(first)choose(null,0);return}
  if(busy||demo)return
  const before=current
  try{
    const data=await request('state')
    if(first||!watchingPost()){
      const inventoryVersion=socialInventoryVersion
      const [accounts,library,social]=await Promise.all([
        request('facebook-accounts').catch(()=>facebookAccounts),
        request('concept-library').catch(()=>null),
        request('social-accounts').catch(()=>socialAccounts),
      ])
      if(inventoryVersion===socialInventoryVersion)socialAccounts=social
      facebookAccounts=accounts.map(row=>{
        const known=facebookAccounts.find(a=>a.id===row.id)
        return known?.pages?.length&&!row.pages?.length?{...row,pages:known.pages}:row
      })
      if(library){
        hasGuideKey=guideWorkspace&&library.hasGuideKey===true
        voiceChoices=library.voices;pastBreakdowns=library.breakdowns
        referenceHistory=(library.references||[]).map(r=>({...r,name:referenceLabel(r.name),url:referenceLabel(r.url)}))
      }
    }
    if(busy||demo||current!==before||workPopup.open||$('.channel-tools:not([hidden])'))return
    const reportChanged=step===5&&JSON.stringify(list)!==JSON.stringify(data)
    list=data
    if(first){
      const saved=readResume()
      const channel=saved?.id?list.find(c=>c.id===saved.id):null
      if(saved&&(!saved.id||channel))return choose(channel,saved.step,saved)
      return choose(null,0)
    }
    const picker=step===1&&$('#facebookAccount')
    if(picker&&!accountLoading){
      const selected=facebookAccounts.find(row=>row.id===cfg.facebook_account)
      for(const option of picker.options){
        const row=facebookAccounts.find(item=>item.id===option.value)
        if(row?.person&&option.textContent!==row.person)option.textContent=row.person
      }
      if(selected?.person)cfg.facebook_person=selected.person
      if(selected?.cached&&!selected.needsRefresh&&JSON.stringify(selected.pages)!==JSON.stringify(facebookPages)){
        facebookPages=selected.pages
        accountLoadNote=''
        draw()
      }else if(facebookAccounts.some(row=>!Array.from(picker.options).some(o=>o.value===row.id))){
        restoreSharedFacebook()
        draw()
      }
    }
    const updated=list.find(c=>c.id===current?.id)
    if(updated&&step===3&&!dirty&&!cpPane&&!monitor.open&&updated.revision!==current.revision&&
       updated.pilotLab&&!updated.active&&(!$('#pilot-card video')||$('#pilot-card video').paused)){
      return choose(updated,3)
    }
    if(updated&&step===3&&updated.revision===current.revision&&JSON.stringify(updated.pilotLab)!==JSON.stringify(current.pilotLab)){
      current.pilotLab=updated.pilotLab
      if(cpPane==='ideas')conceptPanel()
      else refreshPilotCard()
    }
    if(updated&&step===3&&updated.revision===current.revision&&JSON.stringify(updated.pilot)!==JSON.stringify(current.pilot)){
      const replacing=updated.pilot?.clipVersion&&updated.pilot.id===current.pilot?.id&&updated.pilot.clipVersion!==current.pilot.clipVersion
      if(replacing&&$('#pilot-card video')?.paused===false)return
      current.pilot=updated.pilot;current.balance=updated.balance
      refreshPilotCard()
      if(replacing&&$('#pilot-card video'))say('อัปเดตคลิปทดลองและคลังวิดีโอแล้ว')
    }
    if(monitor.open){updateMonitor(updated);fetchOutputs()}
    const player=Array.from(document.querySelectorAll('#page video')).find(v=>!v.paused)
    const updateShown=step<4||!player||player.paused
    if(updated&&(!dirty||step>=4)&&updateShown&&JSON.stringify(updated)!==JSON.stringify(current)){
      if(updated.active!==current.active||updated.warning!==current.warning)say(updated.warning||'อัปเดตสถานะช่องแล้ว')
      if(current.revision!==updated.revision||updated.active)taskEdits={}
      current=updated
      restoreTaskEdits(current)
      if(step===4)draw()
    }
    if(step===4&&current&&!current.draftStep&&updateShown&&queueView.today!==todayInThailand())draw()
    if(step===5&&(reportChanged||$('#page').dataset.day!==reportDay(Date.now()/1000))){
      const opened=new Set(Array.from(document.querySelectorAll('.rb-item[open]'),el=>el.dataset.historyId))
      draw()
      document.querySelectorAll('.rb-item').forEach(el=>el.open=opened.has(el.dataset.historyId))
    }else if(step===0)draw()
    else {header();refreshSocialStatus()}
  }catch{$('#banner').textContent='โปรแกรมออฟไลน์'}
}
function startDemo(tab,resume=false){
  demo=true
  facebookPages=demoPages()
  cfg={...blank(),name:'แมวเล่าเรื่อง',theme:'เล่าความลับของแมวแบบขำ ๆ',profile:'แมวเล่าเรื่อง',
    platforms:[...postingPlatforms],social_accounts:{tiktok:'demo-tiktok',youtube:'demo-youtube'},
    social_targets:{tiktok:'demo-tiktok-owner',youtube:'UCdemoCatStories'},
    facebook_account:'demo-1',facebook_page:'1000',facebook_person:'บัญชีตัวอย่าง 1',accounts:{facebook:'แมวเล่าเรื่อง',tiktok:'แมวเล่าเรื่อง',youtube:'แมวเล่าเรื่อง Channel'}}
  const saved=resume?readResume():null
  const channel=sample()
  if(Array.isArray(saved?.demoTasks))channel.tasks=channel.tasks.filter(t=>saved.demoTasks.includes(t.id))
  choose(channel,saved?.step??tab,saved)
}
if(offlineDemo||new URLSearchParams(location.search).get('demo')==='1')startDemo(0,true)
else refresh(true)
let refreshTimer
function watchingPost(){
  return step===4&&current?.tasks.some(t=>publishing(t)||
    (current.active&&t.state==='ready'&&t.at<=Date.now()/1000+15))
}
function scheduleRefresh(){
  clearTimeout(refreshTimer)
  const editing=monitor.open||watchingPost()||step===3&&(current?.pilotLab?.editor||current?.pilotLab?.items.some(row=>row.editor))||[2,3].includes(step)&&current?.pilot&&previewBusy(current.pilot)||step===4&&current?.tasks.some(t=>t.state==='making'||previewBusy(t)||(t.editor&&!t.editor.proposal))
  refreshTimer=setTimeout(async()=>{try{await refresh()}finally{scheduleRefresh()}},editing?2000:10000)
}
scheduleRefresh()

function referencePicker(field){
  return `<label class="field">เลือกจากคลิปที่เคยแกะ<select data-history="${field}"><option value="">เลือกคลิปเดิม…</option>
  ${referenceHistory.map((row,i)=>`<option value="${i}" ${historySelection[field]===String(i)?'selected':''}>${esc(row.name)} · ${row[field]?'มีผลแกะแล้ว':'แกะเพิ่มเติมจากต้นฉบับ'}</option>`).join('')}</select></label>
  ${referenceHistory.length?'':'<small>ยังไม่มีคลิปในคลัง</small>'}`
}
function priorIdeaNames(){
  return [...new Set([...(cfg.directions||[]).map(r=>r.name),...(cfg.priorNames||[])])]
}
function cancelSuggestion(){
  if(pendingReference?.field!=='ideas')return
  pendingReference=null
  updateReferenceStatus()
}
function sameDirectionRequest(pending){
  return pending.mode===cfg.directionSource&&(pending.mode==='idea'
    ?pending.idea===cfg.channelIdea
    :pending.clips===JSON.stringify(cfg.referenceIds||[]))
}
function switchDirectionSource(source){
  if(source===cfg.directionSource)return
  cancelSuggestion()
  const drafts=cfg.directionDrafts??={}
  drafts[cfg.directionSource]={directions:cfg.directions,selectedDirections:cfg.selectedDirections,theme:cfg.theme}
  Object.assign(cfg,drafts[source]||{directions:[],selectedDirections:[],theme:''})
  cfg.directionSource=source
}
async function suggest(){
  if(pendingReference)return say('มีงานวิเคราะห์ที่รออยู่')
  if(demo)return say('เปิดโปรแกรมจริงเพื่อเสนอแนวใหม่')
  const idea=cfg.directionSource==='clip'?'':cfg.channelIdea?.trim()
  if(!idea&&cfg.directionSource!=='clip')return say('พิมพ์ไอเดียช่องก่อน')
  if(!idea&&!analyzedChannelReference())return say('แกะคลิปก่อนเพื่อใช้แนวทางที่ได้')
  const pending={field:'ideas',version:3,idea:cfg.channelIdea,mode:cfg.directionSource,clips:JSON.stringify(cfg.referenceIds||[])}
  pendingReference=pending;updateReferenceStatus()
  try{
    const result=await request('action/directions',idea
      ?{idea,tone:cfg.tone,previous:priorIdeaNames(),more:!!cfg.directions?.length}
      :{id:current?.id,references:cfg.referenceIds||[],previous:priorIdeaNames(),context:[cfg.theme,...(cfg.directions||[]).map(r=>r.name)].join(' / ')})
    if(pending!==pendingReference)return
    if(result.job){Object.assign(pending,result);updateReferenceStatus();rememberProgress()}
    else finishReference(pending,result)
  }catch(e){if(pending===pendingReference){pendingReference=null;updateReferenceStatus();rememberProgress();say(e.message)}}
}
function editorialRows(){
  const rows=referenceHistory.filter(r=>r.theme)
  const saved=templates('theme').filter(t=>!t.manual&&!rows.some(r=>r.theme===t.text||r.previousTheme===t.text))
  return [...rows,...saved.map(t=>({...t,theme:t.text})),...pastBreakdowns.filter(r=>r.theme)]
}
function storyParts(row){
  const [topic,style]=row.theme.split('\n\nวิธีเล่า\n')
  return {name:row.narrationName||'วิธีเล่าจากคลิป',style:row.narration||style||oldBase,
    choices:row.directions||[{name:row.name||'จากคลิป',scope:topic.split('\n')[0].replace('หัวข้อช่อง · ',''),example:''}]}
}
function useStory(row){
  const data=storyParts(row)
  if(!cfg.narration){cfg.narration=data.style;cfg.narrationName=data.name}
  switchDirectionSource('clip')
  cfg.directions=data.choices
  cfg.referenceIds=row.id?[row.id]:[]
  cfg.directionSource='clip'
}
function directionText(row){return [row.name,row.scope].filter(Boolean).join(' · ')}
function directionValue(row){return row.value||directionText(row)}
function directionRows(){
  const rows=[...(cfg.directions||[])]
  const pinned=(cfg.selectedDirections||[]).filter(value=>!rows.some(r=>directionValue(r)===value))
  return [...pinned.map(value=>{const [name,...scope]=value.split(' · ');return {name,scope:scope.join(' · '),value}}),...rows]
}
function setDirections(values){
  cfg.selectedDirections=values
  cfg.theme=values.join('\n')
  cfg.themeMode='pick'
  dirty=true;draw()
}
function migrateStory(){
  if(current?.active)return
  const match=referenceHistory.find(r=>r.theme&&r.theme===cfg.theme&&r.theme.includes('\n\nวิธีเล่า\n'))
  if(match&&!cfg.narration){
    useStory(match)
    cfg.theme=''
    dirty=true
  }
  const latest=referenceHistory.find(row=>cfg.referenceIds?.includes(row.id)&&row.directions?.length>cfg.directions?.length&&cfg.directions.every((r,i)=>r.name===row.directions[i]?.name))
  if(latest&&(!cfg.directionSource||cfg.directionSource==='clip'))cfg.directions=latest.directions

  if(cfg.theme&&!cfg.selectedDirections?.length)cfg.selectedDirections=[cfg.theme]
  if(!cfg.directionSource)cfg.directionSource=cfg.referenceIds?.length?'clip':'idea'
  if(pendingReference?.field==='ideas'&&pendingReference.mode==='idea'&&pendingReference.version!==3)pendingReference=null
  if(cfg.directionSource==='idea'&&cfg.channelIdea&&cfg.directions?.length&&cfg.ideaCardsVersion!==3&&!cfg.selectedDirections?.length){
    cfg.priorNames=priorIdeaNames()
    cfg.directions=[]
    dirty=true
  }
  if(!cfg.narration&&!cfg.editStyle){cfg.narration=oldBase;cfg.narrationName='ถาม → หักมุม → เฉลย'}
}
function storytelling(){
  return [
    ['หักมุม','ถาม → พลิก → เฉลย',oldBase,'M3 6h5c5 0 4 12 9 12h4m-4-4 4 4-4 4M3 18h4l3-4m4-5 3-3h4m-4-4 4 4-4 4'],
    ['แก้ปัญหา','ปัญหา → เหตุผล → ทางออก','เริ่มจากปัญหาที่คนดูเคยเจอ เล่าสาเหตุด้วยตัวอย่างง่าย ๆ จบด้วยทางเลือกที่ทำได้จริง แล้วชวนคุย','M9 18h6m-5 4h4M9 15C-3 1 27 1 15 15Z'],
    ['ไขข้อสงสัย','ตั้งคำถาม → สืบหาคำตอบ','เปิดด้วยคำถามที่คนดูน่าจะสงสัย ให้คนดูลองเดา แล้วไล่เบาะแสจากสิ่งที่เห็นไปสู่คำตอบ ปิดด้วยประโยคที่ตอบคำถามแรกตรง ๆ','M17 17l5 5M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0'],
    ['จริงหรือมั่ว','ความเชื่อ → หลักฐาน','หยิบความเชื่อหนึ่งเรื่อง ให้คนดูตัดสินจริงหรือมั่วก่อน เปิดหลักฐานที่ตรวจสอบได้ บอกข้อจำกัด แล้วสรุปว่าอะไรจริง อะไรยังไม่รู้ ห้ามแต่งแหล่งที่มา','M12 3v18M3 7l3 3 4-5m5 9 6 6m0-6-6 6'],
    ['นับถอยหลัง','อันดับ 3 → 2 → 1','เปิดด้วยเกณฑ์จัดอันดับ เล่าจากอันดับสามไปหนึ่ง เพิ่มความน่าสนใจทีละข้อและเฉลยข้อเด่นท้ายคลิป ถ้าไม่มีสถิติให้ระบุว่าเป็นรายการคัดเลือก','M3 4h2v5M3 14h3l-3 5h4M11 6h10M11 16h10'],
    ['เล่าเป็นฉาก','ตัวละคร → เหตุการณ์ → ผล','พาคนดูเข้าเหตุการณ์ผ่านตัวละครหนึ่งคน ให้มีเป้าหมาย อุปสรรค และการตัดสินใจที่เปลี่ยนผลลัพธ์ ปิดด้วยสิ่งที่เรียนรู้ ระบุให้ชัดถ้าเป็นเรื่องสมมติ','M3 5h18v14H3zM10 9l5 3-5 3z'],
    ['เทียบสองฝั่ง','แบบ A ↔ แบบ B','เปิดด้วยตัวเลือกสองแบบที่ตัดสินใจยาก เปรียบเทียบด้วยเกณฑ์เดียวกันทีละข้อ ใช้ตัวอย่างสั้น ๆ แล้วสรุปว่าใครเหมาะกับแต่ละแบบ','M3 5h7v14H3zM14 5h7v14h-7z'],
    ['ลองให้ดู','คาดเดา → ลอง → ผลลัพธ์','เริ่มจากสิ่งที่ตัวละครคาดว่าจะเกิด จำลองสถานการณ์ให้เห็นผลทีละขั้น ย้อนดูสิ่งที่ผิดคาด ระบุว่าเป็นการจำลองและห้ามอ้างว่าทดลองจริงถ้าไม่มีหลักฐาน','M9 3h6m-5 0v7L3 21h18l-7-11V3M7 15h10'],
    ['บทสนทนา','คนสงสัย ↔ คนตอบ','ใช้สองตัวละครโต้ตอบกันสั้น ๆ คนหนึ่งถามแทนคนดู อีกคนอธิบายด้วยตัวอย่าง มีคำถามแย้งหนึ่งจังหวะ ปิดด้วยมุกที่ย้อนกลับไปยังคำถามแรก','M3 3h14v11H8l-5 4zM20 8h1v13l-5-4h-4'],
    ['ย้อนเวลา','เปิดตอนจบ → ย้อนหาที่มา','เปิดด้วยผลลัพธ์ชวนสงสัย ย้อนกลับไปหาจุดเริ่มต้น ไล่เหตุที่นำไปสู่ผลลัพธ์ แล้วกลับมาภาพเปิดพร้อมคำตอบที่ทำให้เข้าใจความหมายใหม่','M3 11a9 9 0 1 1 3 8M3 4v7h7m2-4v6l4 2']
  ]
}
function styleOptions(){
  return [...storytelling(),...templates('narration').map(t=>[t.name,'บันทึกไว้',t.text]),
    ...editorialRows().filter(r=>r.narration||r.theme.includes('\n\nวิธีเล่า\n')).map(r=>[storyParts(r).name,'จากคลิป',storyParts(r).style,null,r.cover])]
}
function stylePanel(){
  const rows=styleOptions()
  const selected=rows.findIndex(row=>row[2]===cfg.narration)
  const editing=cfg.editStyle||selected<0
  return `<section class="block story-ui">
    <div class="line"><h2>รูปแบบการเล่า</h2><button class="${editing?'on':''}" data-act="editStyle">✎ เขียนเอง</button></div>
    <div class="story-styles">${rows.map(([name,hint,style,path,cover],i)=>`<button class="choice ${selected===i&&!editing?'on':''}" aria-pressed="${selected===i&&!editing}" data-style-index="${i}">
      ${cover?`<img alt="" src="${esc(cover)}">`:path?`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" aria-hidden="true"><path d="${path}"/></svg>`:'✎'}
      <span>${esc(name)}<small>${hint}</small></span></button>`).join('')}</div>
    ${editing?`<textarea rows="4" data-key="narration" maxlength="12000" aria-label="วิธีเล่าของฉัน" placeholder="เช่น เล่าเหมือนเพื่อนคุยกัน เปิดด้วยมุกสั้น ๆ แล้วค่อยเฉลย">${esc(cfg.narration)}</textarea>
    <div class="line concept-save"><input data-key="narrationName" maxlength="80" aria-label="ชื่อวิธีเล่า" placeholder="ตั้งชื่อไว้ใช้ซ้ำ" value="${esc(cfg.narrationName)}"><button data-act="saveStyle">บันทึกวิธีเล่า</button></div>`:`<details><summary>วิธีเล่าที่เลือก</summary><p style="white-space:pre-wrap">${esc(cfg.narration)}</p><button data-act="adaptStyle">ปรับจากแบบนี้</button></details>`}
    </section>`
}
function analyzedChannelReference(){
  if(url.theme||referenceFiles.theme)return null
  return referenceHistory.find(r=>r.id&&cfg.referenceIds?.includes(r.id)&&r.theme)
}
function updateClipActions(){
  const ready=!!analyzedChannelReference()
  const result=$('[data-reference-result]')
  if(result)result.hidden=!ready
  const use=$('[data-act="sameDirection"]')
  if(use)use.disabled=!ready
}
function channelSource(){
  const mode=cfg.directionSource||'idea'
  const clips=editorialRows().filter(r=>r.id)
  const ids=cfg.referenceIds||[]
  const analyzed=analyzedChannelReference()
  const topic=analyzed?.theme.split('\n\nวิธีเล่า\n')[0].split('\n')[0].replace(/^หัวข้อช่อง · /,'').trim()
  const manual=templates('theme').filter(t=>t.manual)
  return `<div class="source-tabs">${[['idea','✦ AI คิดให้'],['clip','▷ จากคลิป'],['manual','✎ พิมพ์เอง']].map(([key,label])=>`<button class="${mode===key?'on':''}" aria-pressed="${mode===key}" data-source="${key}">${label}</button>`).join('')}</div>
    ${mode==='idea'?`<div class="idea-entry"><input data-key="channelIdea" aria-label="ไอเดียช่อง" maxlength="1200" placeholder="เช่น โมเมนต์เดตที่ต่างคนต่างเขิน ถ้าเป็นคุณจะพูดอะไร" value="${esc(cfg.channelIdea)}"><button class="hot" data-act="suggest">เสนอ 10 แนวทาง</button></div>`:
      mode==='manual'?`<div class="idea-entry"><textarea data-key="manualDirection" rows="2" maxlength="1000" aria-label="แนวทางของฉัน" placeholder="พิมพ์แนวทางที่ต้องการใช้ เช่น ไขความเชื่อเรื่องความสัมพันธ์">${esc(cfg.manualDirection)}</textarea><button class="hot" data-act="addManual">＋ เพิ่มแนวทาง</button></div>
      ${manual.map((t,i)=>`<button data-manual="${i}">${esc(t.name)}</button>`).join('')}`:
      `${referenceHistory.length?`<div class="reference-choice-row">${referencePicker('theme')}</div>`:''}
      <div class="motion-source">
      <label class="field">URL คลิป<input type="url" data-reference-url="theme" value="${esc(url.theme||'')}" placeholder="https://…"></label><span>หรือ</span>
      <label class="motion-upload"><input type="file" data-reference-file="theme" accept=".mp4,video/mp4"><span>${esc(referenceFiles.theme?.name||'↑ อัปโหลด MP4 · 80 MB')}</span></label>
      <button class="hot" data-act="analyze" data-field="theme">แกะคลิป</button><small>ใช้เครดิต KIE · GPT 6.3 Astra</small></div>
      <div class="reference-result" data-reference-result ${analyzed?'':'hidden'}><div><small>แนวทางที่แกะได้</small><strong>${esc(topic)}</strong></div><div class="reference-result-buttons"><button class="hot" data-act="sameDirection">ใช้แนวนี้</button><button data-act="suggest">เสนออีก 10 แนวทาง</button></div></div>
      ${clips.length?`<details><summary>เพิ่มเติม · ${ids.length}/5</summary>${clips.map(r=>`<label class="line"><input type="checkbox" data-combine="${esc(r.id)}" ${ids.includes(r.id)?'checked':''}>${esc(r.name)}</label>`).join('')}<button data-act="suggest">เสนอแนวจากคลิปที่เลือก</button></details>`:''}`}
    ${pendingReference?.field==='template'?'':'<div id="reference-status" hidden></div>'}`
}
function themeEditor(){
  const choices=directionRows()
  const selected=cfg.selectedDirections||[]
  return `<section class="block story-ui">
    <h2>เลือกแนวทาง <small class="direction-count" aria-live="polite">${selected.length} แนวที่เลือก</small></h2>
    ${channelSource()}
    ${cfg.directionSource==='idea'&&cfg.channelIdea&&cfg.ideaCardsVersion!==3&&selected.length?'<small>ชุดเดิมเป็นหัวข้อตอน กด “เสนอ 10 แนวทาง” เพื่อขยายแนวช่อง งานเดิมจะยังอยู่ใน Task</small>':''}
    <div id="direction-results">${choices.length?`    <div class="line direction-actions"><span></span><div><button data-act="allDirections">เลือกทั้งหมด</button> ${selected.length?'<button data-act="clearDirections">ล้างที่เลือก</button>':''}</div></div>
    <div class="direction-grid">${choices.map((r,i)=>`<button class="choice direction ${selected.includes(directionValue(r))?'on':''}" data-direction="${i}" aria-pressed="${!!(selected.includes(directionValue(r)))}">
      <strong><b aria-hidden="true">${selected.indexOf(directionValue(r))+1||''}</b> ${esc(r.name)}</strong>
      <small>${esc(r.scope)}</small>${r.angles?`<span class="channel-angles">${r.angles.split('|').map(a=>`<em>${esc(a)}</em>`).join('')}</span>`:r.example?`<span>${esc(r.example)}</span>`:''}</button>`).join('')}</div>

`:''}${choices.length&&cfg.directionSource!=='manual'?'<div class="direction-more"><button data-act="suggest">＋ เสนออีก 10 แนวทาง</button></div>':''}</div>
    </section>`
}

const workPopup=document.createElement('dialog')
workPopup.className='work-popup'
workPopup.oninput=e=>{
  if(e.target.matches('[data-reference-url],[data-reference-file],[data-history],#template-name'))$('#page').oninput(e)
}
workPopup.addEventListener('close',()=>{workPopup.querySelectorAll('video').forEach(v=>v.pause())})
document.querySelector('#aff9').append(workPopup)
function workModal(title,body){workPopup.innerHTML='<div class="pair"><h2>'+esc(title)+'</h2><button data-work-close aria-label="ปิดหน้าต่าง">✕</button></div>'+body+'<p role="alert" class="orange"></p>';if(!workPopup.open)workPopup.showModal()}
const taskLookPopup=document.createElement('dialog')
taskLookPopup.className='work-popup task-look-popup'
taskLookPopup.setAttribute('aria-labelledby','task-look-preview-title')
document.querySelector('#aff9').append(taskLookPopup)
function taskLookLabel(row){
  return `<span class="task-look-thumb">${lookPicture(row)}</span><span>${esc(row.name)}</span>
    <span class="task-look-action">เลือกเทมเพลต ›</span>`
}
function openTaskLooks(filter=verifiedLooksTab){
  const picker=workPopup.querySelector('#task-look')
  if(!picker)return
  const options=workPopup.looks,selected=Number(picker.value)
  taskLookPopup.innerHTML=`<div class="pair"><h2 id="task-look-preview-title">เลือก Motion Graphic</h2>
    <button type="button" data-close-look-preview aria-label="ปิดตัวเลือกเทมเพลต">✕</button></div>
    <div class="task-look-grid">${motionLibrary({options,selected,filter,task:true})}</div>
    <div class="task-look-detail" hidden></div>`
  if(!taskLookPopup.open)taskLookPopup.showModal()
  else taskLookPopup.querySelector('[data-look-filter][aria-pressed=true]').focus()
  taskLookPopup.scrollTop=0
}
taskLookPopup.addEventListener('click',e=>{
  // Scope gallery actions to the open Task, including zoom and category changes.
  e.stopPropagation()
  const r=taskLookPopup.getBoundingClientRect()
  if(e.target===taskLookPopup&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))return taskLookPopup.close()
  const d=e.target.closest('button')?.dataset
  if(!d)return
  if('closeLookPreview' in d)return taskLookPopup.close()
  if(d.lookFilter)return openTaskLooks(d.lookFilter)
  const grid=taskLookPopup.querySelector('.task-look-grid')
  const detail=taskLookPopup.querySelector('.task-look-detail')
  if('backToLooks' in d){
    grid.hidden=false
    detail.hidden=true
    detail.replaceChildren()
    taskLookPopup.scrollTop=grid.savedScroll
    grid.zoomButton.focus({preventScroll:true})
    return
  }
  const index=Number(d.motionIndex??d.lookZoom)
  const row=workPopup.looks[index]
  if(!row||row.retired)return
  if('lookZoom' in d){
    grid.savedScroll=taskLookPopup.scrollTop
    grid.zoomButton=e.target.closest('button')
    grid.hidden=true
    detail.innerHTML=`<h3>${esc(row.name)}</h3>${row.cover?lookPicture(row,true):''}${lookNote(row)}
      <div class="line"><button type="button" data-back-to-looks>‹ กลับ</button>
      <button type="button" class="hot" data-motion-index="${index}">เลือกเทมเพลตนี้</button></div>
      <details ${row.cover?'':'open'}><summary>แนวทางภาพ</summary><p class="synopsis">${esc(row.text)}</p></details>`
    detail.hidden=false
    detail.querySelector('[data-back-to-looks]').focus()
    taskLookPopup.scrollTop=0
    return
  }
  const picker=workPopup.querySelector('#task-look')
  picker.value=index
  picker.innerHTML=taskLookLabel(row)
  taskLookPopup.close()
})
taskLookPopup.addEventListener('close',()=>{if(!taskLookPopup.open)taskLookPopup.replaceChildren()})
workPopup.addEventListener('close',()=>{if(taskLookPopup.open)taskLookPopup.close()})
workPopup.addEventListener('click',e=>{if(e.target.closest('#task-look'))openTaskLooks()})
async function manageChannel(button){
  const d=button.dataset
  if(demo)return
  if(d.deleteChannel){
    const channel=list.find(c=>c.id===d.deleteChannel)
    if(!channel)return
    if(channel.active)return say('กดหยุดช่องก่อนลบ')
    workModal('ลบช่อง “'+channel.config.name+'” หรือไม่?',`
      <p>ช่องและรายการ Task จะย้ายไปถังขยะ กู้คืนได้จากหน้าแรก</p>
      <small>คลิปในคลัง บัญชีที่เชื่อมไว้ และเพจ Facebook จะยังอยู่</small>
      <div class="line"><button data-work-close>ยกเลิก</button>
        <button class="delete-channel" data-confirm-delete="${channel.id}" data-revision="${channel.revision}">ลบช่อง</button></div>`)
    return
  }
  button.disabled=true
  try{
    if(d.do==='channelTrash'){
      const rows=await request('deleted-channels')
      workModal('ถังขยะ',rows.length?rows.map(row=>`<div class="pair trash-row">
        <div><b>${esc(row.name)}</b><small>ลบเมื่อ ${when(row.deletedAt)}</small></div>
        <button data-restore-channel="${row.id}" data-revision="${row.revision}">กู้คืน</button></div>`).join(''):'<p>ไม่มีช่องในถังขยะ</p>')
      return
    }
    const id=d.confirmDelete||d.restoreChannel
    const result=await request('action/'+(d.confirmDelete?'deleteChannel':'restoreChannel'),{id,revision:Number(d.revision)})
    list=list.filter(c=>c.id!==id)
    if(d.restoreChannel)list.unshift(result)
    workPopup.close()
    if(current?.id===id||!list.length)choose(null,0)
    else draw()
    say(d.confirmDelete?'ย้ายช่องไปถังขยะแล้ว':'กู้คืนช่องแล้ว')
  }catch(error){say(error.message)}
  finally{button.disabled=false}
}
workPopup.addEventListener('click',e=>{const r=workPopup.getBoundingClientRect();if(e.target===workPopup&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))workPopup.close();if(e.target.closest('[data-work-close]'))workPopup.close()})
function openMotion(){
   workModal('สร้างเทมเพลต',`<div class="line"><button data-motion-source="clip">จากคลิป</button><button data-motion-source="prompt">เขียน Prompt</button></div><div id="new-motion-body">${motionEditor(true)}</div>`)
}
async function libraryPopup(task){
 if(demo)return
 const rows=await request('videos')
 workModal('คลังวิดีโอ',rows.length?'<div class="video-library-grid">'+rows.map(r=>`<section class="block library-card"><b title="${esc(r.title)}">${esc(r.title)}</b><small>${esc(r.channelName)}</small><video controls playsinline preload="metadata" src="/videos/${encodeURIComponent(r.id)}?v=${encodeURIComponent(r.modified)}#t=0.2"></video><button data-use-video="${r.id}" data-dest="${task||''}">${task?'ใช้ใน Task นี้':'เพิ่มเข้า Task'}</button></section>`).join('')+'</div>':'<p>ยังไม่มีคลิปที่สร้างเสร็จ</p>')
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b)return
 const d=b.dataset
 try{
 if(d.act==='videoLibrary'||d.taskLibrary!==undefined)return await libraryPopup(d.taskLibrary)
 if(d.lookZoom!==undefined){
   const i=Number(d.lookZoom),row=conceptOptions('template')[i]
   if(row)workModal(row.name,(row.cover?lookPicture(row,true):`<p>${esc(row.text)}</p>`)+lookNote(row)+
     `<div class="look-apply"><button class="hot" data-apply-look="${i}">เลือกเทมเพลตนี้</button></div>`)
   return
 }
 if(d.applyLook!==undefined)return chooseLook(d.applyLook)

 if(d.cut){cfg.cutStyle=d.cut;dirty=true;rememberProgress();return draw()}
 if(d.act==='newMotion')return openMotion()
 if(d.motionSource){
   document.querySelector('#new-motion-body').innerHTML=d.motionSource==='clip'?motionEditor(true):'<label>ชื่อเทมเพลต<input id="prompt-motion-name"></label><label>Prompt<textarea id="prompt-motion-text" rows="8"></textarea></label><button data-save-prompt>บันทึกเทมเพลต</button>'
   return
 }
 if(b.hasAttribute('data-save-prompt')){
   const name=document.querySelector('#prompt-motion-name').value.trim(),text=document.querySelector('#prompt-motion-text').value.trim()
   if(!name||!text)return say('กรอกชื่อและ Prompt ก่อนบันทึก')
   if(name.length>80||text.length>12000)return say('ชื่อไม่เกิน 80 ตัวอักษร และ Prompt ไม่เกิน 12,000 ตัวอักษร')
   if(conceptOptions('template').some(r=>r.name===name||r.text===text))return say('มีชื่อหรือ Prompt นี้แล้ว')
   localStorage.setItem(libraryKey('template'),JSON.stringify([{name,text},...templates('template')]))
   motionFilter='ของฉัน';cfg.template=text;cfg.motionName=name;cfg.motionMode='pick';dirty=true;workPopup.close();draw();return
 }
 if(d.deleteTask){
   const t=current.tasks.find(t=>t.id===d.deleteTask)
   if(!t)return
   workModal('ลบ Task นี้ออกจากคิว?',`
     <b>${esc(t.title)}</b><p>${when(t.at)} น. · ${esc(current.config.name)}</p>
     <small>ระบบจะเติมเรื่องอื่นแทนในรอบเดิมถ้ายังทัน คลิปที่สร้างไว้ยังอยู่ในคลัง</small>
     <div class="line"><button data-work-close>ยกเลิก</button>
       <button class="danger" data-confirm-task-delete="${esc(t.id)}" data-channel="${esc(current.id)}" data-revision="${current.revision}">ลบ Task</button></div>`)
   return
 }
 if(d.confirmTaskDelete){
   if(b.disabled||current?.id!==d.channel)return
   b.disabled=true
   const task=d.confirmTaskDelete
   if(demo)current.tasks=current.tasks.filter(t=>t.id!==task)
   else {
     const updated=await request('action/deleteTask',{id:d.channel,revision:Number(d.revision),task})
     list=list.map(c=>c.id===updated.id?updated:c)
     if(current?.id!==updated.id)return
     current=structuredClone(updated)
   }
   delete taskEdits[task]
   restoreTaskEdits(current)
   if(b.isConnected)workPopup.close()
   draw()
   say('ลบแล้ว · ระบบเติมเรื่องแทนในคิว')
   return
 }
 if(d.taskSettings){
   const t=current.tasks.find(t=>t.id===d.taskSettings),c={...current.config,...(t.config?{tone:'',...t.config}:{}),...t.settings}
   const looks=conceptOptions('template')
   if(!looks.some(r=>r.text===c.template)){
     const hidden=hiddenLook(c.template)
     looks.push({name:hidden?.name||c.motionName||'ของ Task นี้',text:c.template,
       cover:hidden?.cover,retired:!!hidden||archivedLook(c.template)})
   }
   const localTime=new Date((t.at+25200)*1000).toISOString()
   const options=voiceChoices.map(v=>({...v,id:v.id===(defaultVoices[c.voice]||c.voice)?c.voice:v.id}))
   const selected=looks.findIndex(row=>row.text===c.template)
   workModal('ตั้งค่าเฉพาะ Task',`<h3>${esc(t.title)}</h3><p>${esc(t.story)}</p>
   <div class="task-look-field"><label for="task-look">Motion Graphic</label>
     <button type="button" id="task-look" value="${selected}" data-task-look-picker aria-haspopup="dialog">${taskLookLabel(looks[selected])}</button>
   </div><label>การตัดต่อ<select id="task-cut">${[...(c.cutStyle==='classic'?[['classic','เดิม']]:[]),['calm','ช้า'],['brisk','กลาง'],['rapid','เร็ว']].map(([k,n])=>`<option value="${k}" ${k===c.cutStyle?'selected':''}>${n}</option>`).join('')}</select></label><label>วิธีเล่า<textarea id="task-narration">${esc(c.narration||'')}</textarea></label>${toneEditor(c.tone,true)}<label>เสียง<select id="task-voice">${options.map(v=>`<option value="${v.id}" ${v.id===c.voice?'selected':''}>${esc(v.name)}</option>`).join('')}</select></label><label>ความยาว (วินาที)<input type="number" min="15" max="180" id="task-seconds" value="${t.seconds}"></label><label>แคปชันและแฮชแท็ก<textarea id="post-text" rows="4" maxlength="1500">${esc(t.postText||t.caption||t.title)}</textarea></label>
   <fieldset class="publish-choice"><legend>การเผยแพร่</legend><div><label><input type="radio" name="task-publish" value="schedule" checked><span>◷ ตั้งเวลา</span></label><label><input type="radio" name="task-publish" value="now"><span>▶ โพสต์เลย</span></label></div></fieldset><input type="hidden" id="publish-mode" value="schedule">
   <label id="schedule-fields">เวลาโพสต์ · ประเทศไทย<input id="task-date" type="date" value="${localTime.slice(0,10)}"><input id="task-at" aria-label="เวลา 24 ชั่วโมง" maxlength="5" placeholder="HH:mm" value="${localTime.slice(11,16)}"><small>ถ้าต้องสร้างคลิปใหม่ ให้เผื่อเวลาอย่างน้อย 2 ชั่วโมง</small></label><small>เปลี่ยนความยาวแล้ว AI จะปรับบทให้ · เก็บบทและคลิปเดิมไว้</small><button class="hot" data-save-task="${t.id}">บันทึก</button>`)
   workPopup.looks=looks
   const updatePublish=()=>{
     const now=$('#publish-mode').value==='now'
     $('#schedule-fields').hidden=now
     const resizing=Number($('#task-seconds').value)!==t.seconds
     workPopup.querySelector('[data-save-task]').textContent=now?(resizing?'ปรับบท สร้าง แล้วโพสต์เลย':t.hasClip?'โพสต์เลย':'สร้างแล้วโพสต์เลย'):'บันทึก'
   }
   workPopup.querySelectorAll('[name=task-publish]').forEach(input=>input.onchange=()=>{
     $('#publish-mode').value=input.value;updatePublish()
   })
   $('#task-seconds').oninput=updatePublish
   return
 }
 if(d.useVideo){
   if(!current||current.active)return say('เลือกช่องที่พักอยู่ก่อนเพิ่มคลิป')
   const choices=current.tasks.filter(t=>(!d.dest||t.id===d.dest)&&['queued','ready'].includes(t.state)&&!t.editor&&!previewBusy(t))
   if(current.draftStep)return say('ตั้งค่าช่องให้เสร็จก่อนเพิ่ม Task')
   if(d.dest&&!choices.length)return say('ยังใช้คลิปกับ Task นี้ไม่ได้')
   workModal('เพิ่มคลิปเข้า Task',`<label>${esc(current.config.name)}<select id="video-slot">
     ${d.dest?'':'<option value="">＋ เพิ่ม Task ใหม่</option>'}
     ${choices.map(t=>`<option value="${t.id}">${when(t.at)} · ${esc(t.title)}</option>`).join('')}
   </select></label>
   <label id="video-time">เวลาโพสต์ · ประเทศไทย<input type="date" id="video-date"><input id="video-at" aria-label="เวลา 24 ชั่วโมง" maxlength="5" placeholder="HH:mm"></label>
   <small id="video-replace">แทนที่เรื่องและคลิปใน Task ที่เลือก ใช้เวลาและปลายทางเดิม</small>
   <button class="hot" data-confirm-video="${d.useVideo}" data-channel="${current.id}" data-revision="${current.revision}">ยืนยันใช้คลิป</button>`)
   const slot=$('#video-slot')
   if(!d.dest&&step===4&&queueView.day>=todayInThailand()){
     const date=queueDate(queueView.day)
     $('#video-date').value=date
     $('#video-at').value=[...current.config.times].sort().find(time=>{
       const at=Date.parse(date+'T'+time+':00+07:00')/1000
       return at>Date.now()/1000&&!current.tasks.some(t=>t.at===at)
     })||''
   }
   slot.onchange=()=>{
     $('#video-time').hidden=!!slot.value
     $('#video-replace').hidden=!slot.value
     workPopup.querySelector('[data-confirm-video]').textContent=slot.value?'ยืนยันใช้คลิป':'เพิ่ม Task'
   }
   slot.onchange()
   return
 }
 let result
 if(d.confirmVideo){
   if(b.disabled||current?.id!==d.channel)return
   const task=$('#video-slot').value
   const date=$('#video-date').value,time=$('#video-at').value
   if(!task&&(!date||!/^([01][0-9]|2[0-3]):[0-5][0-9]$/.test(time)))return say('ระบุวันที่และเวลา 00:00 ถึง 23:59')
   b.disabled=true
   result=await request('action/useVideo',{id:d.channel,revision:Number(d.revision),video:d.confirmVideo,
     ...(task?{task}:{createTask:true,at:Date.parse(date+'T'+time+':00+07:00')/1000})})
 }
 if(d.saveTask){
   const row=workPopup.looks[Number($('#task-look').value)]
   const now=$('#publish-mode').value==='now'
   if(!current.tasks.find(t=>t.id===d.saveTask)?.postText)return say('กำลังรออัปเดตหลังงานปัจจุบันเสร็จ กรุณารีเฟรชอีกครั้ง')
   const editor=workPopup.querySelector('.tone-editor'),tone=readTone(editor)
   if(!editor.querySelector('textarea').hidden&&!tone)return say('กรอกโทนการเล่าหรือเลือกจากตัวอย่าง')
   const postText=$('#post-text').value.trim()
   if(!postText)return say('กรอกแคปชันก่อน')
   if(!now&&(!$('#task-date').value||!/^([01][0-9]|2[0-3]):[0-5][0-9]$/.test($('#task-at').value)))return say('ระบุวันที่และเวลา 00:00 ถึง 23:59')
   if(now&&!window.confirm('โพสต์ไปยัง '+destinationNames(current.config)+' ทันทีเมื่อคลิปพร้อม? หากต้องสร้างใหม่จะใช้เครดิตเสียงพากย์'))return
   b.disabled=true
   result=await request('action/taskSettings',{id:current.id,revision:current.revision,task:d.saveTask,postText,publishAfterResize:now,settings:{tone,template:row.text,motionName:row.name,cutStyle:document.querySelector('#task-cut').value,narration:document.querySelector('#task-narration').value,voice:document.querySelector('#task-voice').value},seconds:Number(document.querySelector('#task-seconds').value),at:now?undefined:Date.parse($('#task-date').value+'T'+$('#task-at').value+':00+07:00')/1000})
   if(now&&!result.tasks.find(t=>t.id===d.saveTask)?.editor){
     b.innerHTML=spinner+'กำลังเตรียมโพสต์'
     try{result=await request('action/postNow',{id:result.id,revision:result.revision,task:d.saveTask,create:true})}
     catch(error){workPopup.close();choose(result,4);say(error.message);return}
   }
 }
 if(d.postNow){
   const task=current.tasks.find(t=>t.id===d.postNow)
   const destination=destinationNames(current.config)
   if(!window.confirm('โพสต์ “'+task.title+'” ไปยัง '+destination+' ตอนนี้?'))return
   b.disabled=true
   b.innerHTML=spinner+'กำลังเตรียมโพสต์'
   try{result=await request('action/postNow',{id:current.id,revision:current.revision,task:d.postNow})}
   finally{b.textContent='โพสต์เลย'}
 }
 if(result){workPopup.close();list=[result,...list.filter(c=>c.id!==result.id)];choose(result,4);scheduleRefresh()}
 }catch(err){b.disabled=false;say(err.message)}
})



document.addEventListener('toggle',e=>{if(e.target.matches('details')&&!e.target.open)e.target.querySelectorAll('video,audio').forEach(v=>v.pause())},true)

// A newer Auto Motion Post: offer to close and reopen (launch.py installs it first). The app usually
// stays open for days (it starts with Windows), so waiting for the next open could take a long time.
const UPDATE_POLL_MS=30*60*1000
async function showUpdate(){
  if(demo)return
  let info
  try{info=await request('api/update')}catch{return}
  let bar=document.querySelector('#update-bar')
  if(bar?.dataset.restarting)return
  if(!info.latest){bar?.remove();return}
  if(!bar){
    bar=document.createElement('div')
    bar.id='update-bar'
    bar.setAttribute('role','status')
    bar.style.cssText='position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:9999;display:flex;gap:12px;align-items:center;padding:10px 14px;border-radius:12px;background:#1d2230;color:#fff;box-shadow:0 6px 24px #0008;font-size:14px'
    document.body.append(bar)
  }
  bar.innerHTML=`<span>มี Auto Motion Post เวอร์ชั่นใหม่ ${esc(info.latest)} (ตอนนี้ ${esc(info.current)})</span>`+
    `<button type="button" id="update-now" ${info.busy?'disabled title="มีคลิปกำลังทำอยู่ รอให้เสร็จก่อน"':''}>${info.busy?'รอคลิปที่กำลังทำเสร็จก่อน':'ปิดแล้วเปิดใหม่เพื่ออัปเดต'}</button>`
  bar.querySelector('#update-now').onclick=async e=>{
    e.target.disabled=true
    try{
      await request('api/update/restart',{})
      bar.dataset.restarting='1'
      bar.innerHTML='<span>กำลังอัปเดต… หน้านี้จะเปิดใหม่เองเมื่อเสร็จ (อาจใช้เวลาไม่กี่นาที) ปิดแท็บนี้ได้เลย</span>'
    }catch(error){e.target.disabled=false;say(error.message)}
  }
}
setTimeout(showUpdate,90*1000)
setInterval(showUpdate,UPDATE_POLL_MS)
