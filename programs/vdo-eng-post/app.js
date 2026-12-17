const $ = s => document.querySelector(s)
const offlineDemo=location.protocol==='file:'
const esc = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const names = {facebook:'Facebook',instagram:'Instagram',tiktok:'TikTok',youtube:'YouTube'}
const icons = {facebook:'f',instagram:'◎',tiktok:'♪',youtube:'▶'}
const labels = ['หน้าแรก','บัญชี','เวลาทำงาน','คอนเซปต์','Task','ผลลัพธ์']
const states = {queued:'รอผลิต',making:'กำลังผลิต',ready:'พร้อมโพสต์',sending:'กำลังส่ง',pending:'รอผล',posted:'โพสต์ครบ',failed:'ไม่สำเร็จ',partial:'สำเร็จบางส่วน',missed:'เลยเวลา',unknown:'รอตรวจสอบ',cancelled:'เปลี่ยนแผน'}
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
  {"name": "เรือกระดาษ", "category": "ธรรมชาติ", "text": "[OpusPaperCutoutLayers] ฉากเคลื่อนไหววนซ้ำ เรือกระดาษ ใช้ภาพสำเร็จรูป เน้นข้อความตามเสียงพากย์ทีละวลี ไม่เปลี่ยนเนื้อเรื่องตามภาพ", "cover": "/previews/95.gif", "sampleGif": 95}
]/*LOOKS_END*/
// Only publish presets with an approved recording from the production renderer.
// Original reference art is still used by existing tasks when drawing new assets.
const previewFiles=/*MOTION_PREVIEWS*/{}
const studioLooks=motionArchive.filter(row=>row.sampleGif).map(row=>({
  name:row.name,text:row.text,category:row.category||'ตัวละคร',opus:row.text.startsWith('[Opus'),
  cover:previewFiles[row.sampleGif]||'/previews/'+row.sampleGif+'.gif'
}))
const defaultLook=studioLooks.find(row=>row.text.startsWith('[OpusPersonThinking]'))||studioLooks[0]
const archivedLook=text=>motionArchive.some(row=>row.text===text&&!row.sampleGif)
const directedLook=row=>row.text.startsWith('[OpusPersonThinking]')
function lookNote(row){
  if(directedLook(row))return '<small class="look-note">เปลี่ยนฉาก มุมกล้อง และภาพแทรกตามบท</small>'
  return row.opus?'<small class="look-note">Opus Motion · ฉากวน 6 วินาที · ข้อความเปลี่ยนตามเสียงพากย์</small>':''
}
function lookPicture(row,large=false){
  if(!row.cover)return '<span class="motion-placeholder">Aa</span>'
  if(large&&!demo){
    const task=current?.tasks?.find(t=>t.hasMotionSample&&
      (t.settings?.template??t.config?.template??current.config.template)===row.text)
    if(task)return `<video class="large-look" autoplay muted playsinline loop controls
      poster="${esc(row.cover)}" aria-label="ผลงานของช่อง · ${esc(row.name)}"
      src="/clip/${encodeURIComponent(current.id)}/${encodeURIComponent(task.id)}"></video>`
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
    <div class="line"><h2>${task?'':'⑤ '}โทนการเล่า</h2>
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

const blank = () => ({name:'',profile:'',method:'chrome',facebook_account:'',facebook_person:'',facebook_page:'',
  tone:tones[0].value,theme:'',template:defaultLook.text,motionName:defaultLook.name,cutStyle:'brisk',voice:'m',platforms:['facebook'],low:45,high:60,days:[0,1,2,3,4,5,6],times:['09:00','18:00']})
const libraryKey=field=>'vdo-eng-post.concept.'+field
function templates(field){
  try{return JSON.parse(localStorage.getItem(libraryKey(field))||
    (field==='theme'?localStorage.getItem('vdo-eng-post.templates'):null)||'[]')}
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
    const rows=[...defaults,...saved].filter((row,i,all)=>!archivedLook(row.text)&&all.findIndex(r=>r.text===row.text)===i)
    if(cfg.template&&!archivedLook(cfg.template)&&!rows.some(r=>r.text===cfg.template)){
      const match=referenceHistory.find(r=>r.template===cfg.template)
      rows.push({name:cfg.motionName||match?.name||'ของช่องนี้',text:cfg.template,cover:match?.cover})
    }
    return rows
  }
  return [...defaults,...saved,...referenceHistory.filter(r=>r[field]&&!saved.some(t=>t.text===r[field])).map(r=>({name:r.name,text:r[field],cover:r.cover})),...imported]
}
const when = t => new Date(t*1000).toLocaleString('th-TH',{timeZone:'Asia/Bangkok',weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const num = n => Math.round(n).toLocaleString('en-US')
let facebookAccounts=[], creditPreview, facebookPages=[], guideStep=0, list=[], current, cfg=blank(), step=0, demo=false,
  busy=false, dirty=false, keys={}, url={}, timer, range='all', platformFilter='', reportChannel='', historyLimit=20
let taskEdits={}

function resumeKey(){
  return demo?'vdo-eng-post.demo-resume':'vdo-eng-post.resume'
}
function readResume(){
  try{
    const saved=JSON.parse(sessionStorage.getItem(resumeKey()))
    // In the original navigation, Work was 5 and Results was 6.
    if(saved&&!saved.navVersion&&saved.step===5)saved.step=4
    if(saved?.step===6)saved.step=5
    return Number.isInteger(saved?.step)&&saved.step>=0&&saved.step<labels.length?saved:null
  }catch{return null}
}
function rememberProgress(){
  try{
    sessionStorage.setItem(resumeKey(),JSON.stringify({
      id:current?.id??null, revision:current?.revision??null, step, navVersion:2, reportChannel,
      demoTasks:demo?current?.tasks.map(t=>t.id):undefined,
      settings:dirty?cfg:null, motionDraft, pendingReference:pendingReference?.job||pendingReference?.ready?pendingReference:null, historySelection, taskEdits, url, range, platformFilter, guideStep,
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
    const box=$('.work-popup [role="alert"]')
    if(box){box.textContent=message;box.scrollIntoView({block:'nearest'});return}
  }
  clearTimeout(timer);$('#toast').textContent=message;timer=setTimeout(()=>$('#toast').textContent='',5500)}
async function request(path,data) {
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
function choose(c,tab,saved) {
  motionFilter=verifiedLooksTab
  current=c?structuredClone(c):null
  cfg=c?{...blank(),tone:'',...structuredClone(c.config)}:blank()
  pendingReference=null;historySelection={};motionDraft=null;keys={};url={};referenceFiles={};taskEdits={};dirty=false;creditPreview=undefined;facebookPages=c?.pages??(demo&&c?demoPages():[]);guideStep=0
  const options=availableAccounts()
  const savedId=cfg.facebook_account||(cfg.shared?'existing':c&&cfg.facebook_person?'channel:'+c.id:'')
  const account=options.find(row=>row.id===savedId)||(!c&&tab>0&&options.length===1?options[0]:null)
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
      url=typeof saved.url==='object'&&saved.url?saved.url:{template:saved.url||''}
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
  if([oldBase,base].includes(cfg.template)){cfg.template=defaultLook.text;cfg.motionName=defaultLook.name}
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
  return `<section class="hero affiliate-intro" aria-label="VDO ENG Post">
    <div class="hero-bg"><img class="visible fallback" src="hero.svg" alt=""></div>
    <div class="hero-in">
      <span class="badge">ใหม่ · VDO ENG Post</span>
      <h1>ตั้งค่าครั้งเดียว<br>โพสต์<span class="orange">คลิป</span>ได้ทุกวัน</h1>
      <p>กำหนดธีมและเวลาโพสต์ ให้ AI คิดเรื่อง พากย์เสียง และทำคลิปล่วงหน้า 2 ชั่วโมง แล้วลง Reels ให้เพจของคุณ</p>
      <div class="line">${btn("→ เริ่มสร้างช่อง","new","hot")}${btn("▶ ดูตัวอย่าง","examples","glass")}</div>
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

function header(){
  if(step===5){
    $('#credit').innerHTML='<button data-act="videoLibrary">▤ คลังวิดีโอ</button>'
    return
  }
  $('#credit').innerHTML=step===0?'':chip(esc(cfg.name||'สร้างช่องใหม่'))+'<button data-act="videoLibrary">▤ คลังวิดีโอ</button>'+
    chip(creditPreview!=null||current?.balance!=null?'KIE <b class="orange">'+num(creditPreview??current.balance)+' เครดิต</b>':current?.hasKey?'บันทึกคีย์ KIE แล้ว':'ยังไม่เชื่อมต่อ KIE')
}
function draw(){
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
  if(step===4&&!demo&&current)showTaskVersions(current.id)
  $('#foot').hidden=step===0
  $('#foot').innerHTML=`<button data-tab="${step===4?3:step-1}">‹ ย้อนกลับ</button><small>ขั้นที่ ${step} จาก ${labels.length-1} · ${labels[step]}</small>${
    step===5?'<button class="hot" data-tab="0">กลับหน้าแรก</button>':step<4?`<button class="hot" data-act="next" ${step===3&&cfg.motionMode==='custom'?'disabled':''}>${step===1&&!current?'สร้างช่องและถัดไป ›':step===3?(current?.tasks.length?(!dirty?'กลับไปที่ Task ›':'เพิ่มรายการ Task ›'):'สร้างรายการ Task ›'):'ถัดไป ›'}</button>`:'<span></span>'}`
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
  ["kie_g6_name.jpg", "ตั้งชื่อ key", "พิมพ์ชื่ออะไรก็ได้ เช่น <b>VDO ENG Post</b>"],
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
    <label class="field">ชื่อช่อง<input id="projectName" data-key="name" maxlength="80" autocomplete="off" placeholder="เว้นว่างเพื่อใช้ชื่อเพจ" value="${esc(row?.customName || row?.name || "")}"></label>
    <div class="cover-row" role="group" aria-label="ชื่อและรูปโปรไฟล์">
      <b>ชื่อและรูปโปรไฟล์</b>
      <label><input type="radio" name="coverType" value="page" ${cover?"":"checked"}> ดึงข้อมูลเพจ</label>
      <label><input type="radio" name="coverType" value="file" ${cover?"checked":""}> อัปโหลดภาพเอง</label>
      <input id="channelFile" aria-label="เลือกรูปโปรไฟล์ช่อง" type="file" accept="image/jpeg,image/png,image/webp" ${cover?"":"hidden"}>
    </div>
  </div>`
}

const sampleAccounts=[
  {id:'demo-1',person:'บัญชีตัวอย่าง 1',get pages(){return demoPages()}},
  {id:'demo-2',person:'บัญชีตัวอย่าง 2',pages:[{id:'2000',name:'มุมเล่าเรื่อง'}]},
]
function availableAccounts(){
  return demo?sampleAccounts:facebookAccounts
}
let accountLoading='',accountLoadNote='',verifiedAccounts=new Set()
async function loadAccountPages(account){
  if(!account||demo||accountLoading)return
  const selected=account.id
  accountLoading=selected;accountLoadNote='กำลังโหลดเพจจากบัญชีที่เชื่อมไว้…'
  draw()
  try{
    const row=await request('action/accountPages',{account:selected})
    updateFacebook(row)
    verifiedAccounts.add(selected)
    if(cfg.facebook_account===selected){
      facebookPages=row.pages||[]
      cfg.facebook_person=row.person||cfg.facebook_person
      if(cfg.facebook_page&&!facebookPages.some(p=>p.id===cfg.facebook_page))selectPage(undefined)
      chooseFacebook(row,true)
      accountLoadNote=facebookPages.length?'':'บัญชีเชื่อมอยู่ แต่ยังไม่พบเพจที่ดูแล กดโหลดเพจใหม่เพื่อตรวจอีกครั้ง'
    }
  }catch(e){if(cfg.facebook_account===selected)accountLoadNote=e.message}
  finally{
    accountLoading=''
    if(cfg.facebook_account!==selected){
      accountLoadNote=''
      const next=availableAccounts().find(a=>a.id===cfg.facebook_account)
      if(next&&!next.pages?.length)setTimeout(()=>loadAccountPages(next),0)
    }
    if(step===1)draw()
  }
}
function chooseFacebook(account, preservePage=false){
  if(cfg.facebook_account!==account?.id)accountLoadNote=''
  const pageId=preservePage?cfg.facebook_page:''
  cfg.facebook_account=account?.id||''
  cfg.shared=account?.id==='existing'
  cfg.facebook_person=account?.person||''
  facebookPages=account?.pages?.length?account.pages:preservePage?facebookPages:[]
  const selected=facebookPages.find(p=>p.id===pageId)
  if(selected||!preservePage||!pageId)selectPage(selected)
  if(account&&(!facebookPages.length||account.cached&&!verifiedAccounts.has(account.id))&&!accountLoading&&!accountLoadNote&&!demo)setTimeout(()=>loadAccountPages(account),0)
}
function updateFacebook(row){
  const list=availableAccounts()
  const index=list.findIndex(item=>item.id===row.id)
  if(index<0)list.push(row)
  else list[index]=row
}
function account(){
  const s={pages:facebookPages}
  const status=creditPreview??current?.balance
  const kie=`<div class="block"><h3>เชื่อมต่อ KIE สำหรับเสียงพากย์</h3><div class="line key-row">
  ${input('kie','KIE API Key',current?.hasKey?'บันทึกแล้ว':'วาง API Key ที่นี่','password','autocomplete="off"')}<button class="hot" data-act="checkKey">ตรวจสอบ</button></div>
  ${status!=null?`<p class="green">เชื่อมต่อสำเร็จ · เครดิตคงเหลือ ${num(status)} เครดิต</p>`:''}
  <div class="pair account-actions"><a href="https://kie.ai/billing" target="_blank" rel="noopener">💳 เติมเครดิต</a><button data-act="changeKey">เปลี่ยน API Key</button></div></div>
`
  return (
    '<div class="pair account-heading">'+
      title(
        esc(cfg.name || "สร้างช่องใหม่"),
        "เลือกเพจ Facebook และเชื่อม KIE สำหรับช่องนี้",
      ) + '</div>' +
    channelForm(cfg) +
    grid(
      stack(box(
        "<h3>บัญชีของฉัน</h3>" +
          pair('<b>Facebook</b>',btn('＋ เชื่อมบัญชี','login:ads'))+
          '<label for="facebookAccount">บัญชีที่ใช้กับช่องนี้</label>'+
          '<select id="facebookAccount"><option value="">เลือกบัญชี Facebook</option>'+
          availableAccounts().map(row=>`<option value="${esc(row.id)}" ${row.id===cfg.facebook_account?'selected':''}>${esc(row.person)}</option>`).join('')+
          '</select>'+(accountLoadNote?'<small role="status">'+esc(accountLoadNote)+'</small>':''),
      ) + kie) +
        box(
          pair("<h3>เลือก 1 เพจ · "+s.pages.length+"</h3>", line(btn("โหลดเพจใหม่","reloadPages","",!cfg.facebook_person)+btn("＋ สร้างเพจด้วย AI", "newPage"))) +
            (s.pages.length
              ? '<div class="page-list" role="group" aria-label="เพจที่คุณดูแล">' + s.pages.map(pageOption).join("") + '</div>'
              : "<small>" +
                (cfg.facebook_person
                  ? "ยังไม่พบเพจที่คุณดูแล"
                  : "รอเชื่อม Facebook เพื่อดึงเพจที่ดูแล") +
                "</small>"),
        ),
      "grid account-layout",
    ) + '<div id="connectionStatus" role="status"></div>' + kieInstructions()
  )
}

const demoPages=()=>['แมวเล่าเรื่อง','รู้ไว้ก่อนนอน','เที่ยววันหยุด','ครัวบ้านเรา'].map((name,i)=>({name,id:String(1000+i)}))
function selectPage(p){
  cfg.facebook_page=p?.id||''
  cfg.profile=p?.name||''
  cfg.accounts=p?{facebook:p.name}:{}
  cfg.picture=pagePicture(p)
  cfg.name=cfg.customName||cfg.profile.slice(0,80)
  dirty=true
}
async function ensureChannel(){
  if(!current){
    const config={...cfg,name:cfg.name||'ช่องใหม่'}
    current=demo?{id:'sample',config,tasks:[],draftStep:1}:await request('action/draft',{config,step:1,...keys})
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
  say('พบ '+facebookPages.length+' เพจ · เลือกเพจที่จะโพสต์')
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
async function startAnalysis(field){
  if(pendingReference)return
  const pending={field}
  try{
      if(demo)throw Error('เปิดโปรแกรมจริงเพื่อแกะคลิป')
      const file=referenceFiles[field]
      const reference=historySelection[field]?referenceHistory[Number(historySelection[field])]:null
      if(!url[field]&&!file&&!reference)throw Error('ใส่ลิงก์หรือเลือกไฟล์ก่อน')
      const data=new FormData()
      data.set('field',field);data.set('id',current?.id||'');data.set('url',url[field]||'')
      if(file)data.set('video',file)
      if(reference&&!url[field]&&!file)data.set('reference',reference.id)

    pending.label=file?.name||url[field]?.slice(0,75)||reference?.name
    pendingReference=pending
    if(field==='template'){workPopup.close();draw()}
    updateReferenceStatus()
    const result=await request('action/analyze',data)
    if(pendingReference!==pending)return
    if(result.job){
      Object.assign(pending,result)
      updateReferenceStatus();rememberProgress()
    }else finishReference(pending,result)
  }catch(error){
    if(pendingReference&&pendingReference!==pending)return
    pendingReference=null;updateReferenceStatus();rememberProgress();say(error.message)
  }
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
          cfg.selectedDirections=[]
          cfg.theme=''
        }
        cfg.directions=result.directions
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
  const box=$('#reference-status')
  if(!box)return
  const pending=pendingReference
  box.hidden=!pending
  const results=$('#direction-results')
  if(results)results.hidden=pending?.field==='ideas'
  const analyzeButtons=document.querySelectorAll('#page [data-act="analyze"],#page [data-act="suggest"]')
  if(!current?.active)analyzeButtons.forEach(button=>button.disabled=!!pending)
  if(!pending){box.replaceChildren();return}
  const title=pending.field==='ideas'?'แนวทางช่อง':pending.field==='theme'?'เนื้อเรื่อง':'Motion Graphic'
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
const verifiedLooksTab='ทดสอบแล้ว'
let motionFilter=verifiedLooksTab
function motionLibrary({options=conceptOptions('template'),selected=options.findIndex(r=>r.text===cfg.template),filter=motionFilter,task=false}={}){
  const group=r=>studioLooks.includes(r)?r.category:'ของฉัน'
  const available=options.filter(row=>!row.retired)
  const opusTab='Opus Motion'
  const tabs=[verifiedLooksTab,...(available.some(r=>r.opus)?[opusTab]:[]),...new Set(available.map(group))]
  if(!tabs.includes(filter))filter=verifiedLooksTab
  const matches=(row,tab)=>tab===verifiedLooksTab?studioLooks.includes(row):
    tab===opusTab?row.opus:group(row)===tab
  const visible=options.map((_,i)=>i).filter(i=>!options[i].retired&&matches(options[i],filter))
  visible.sort((a,b)=>Number(!!options[b].opus)-Number(!!options[a].opus))
  if(task&&visible.includes(selected))visible.unshift(...visible.splice(visible.indexOf(selected),1))
  return `<div class="motion-tools"><div class="motion-tabs">${tabs.map(tab=>`<button type="button" data-look-filter="${tab}" aria-pressed="${tab===filter}">${tab}<span class="look-count">${available.filter(row=>matches(row,tab)).length}</span></button>`).join('')}</div>
    ${task?'':'<button type="button" data-act="newMotion">＋ สร้างเทมเพลต</button>'}</div>
    <div class="motion-library">${visible.map(i=>{
      const row=options[i],on=i===selected
      return `<div class="look-tile">
        <button type="button" class="choice motion-card ${on?'on':''}" aria-pressed="${on}" data-motion-index="${i}">
        ${lookPicture(row)}
        <span>${esc(row.name)}${directedLook(row)?'<small class="look-source">เปลี่ยนฉากตามบท</small>':row.opus?'<small class="look-source">Opus Motion · วน 6 วิ</small>':''}</span>${on?'<i aria-hidden="true">✓</i>':''}</button>
        <button type="button" data-look-zoom="${i}" aria-label="ขยาย ${esc(row.name)}">⤢ ขยาย</button></div>`
    }).join('')}</div>
    ${visible.length?'':'<p>เทมเพลตที่คุณสร้างจะอยู่ที่นี่</p>'}
    ${task?'':`<small class="motion-current">${selected<0?'เลือกเทมเพลตใหม่สำหรับงานถัดไป':'เลือกอยู่ · '+esc(options[selected].name)}</small>`}`
}
function chooseLook(index){
  const row=conceptOptions('template')[Number(index)]
  if(!row||current?.active)return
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
  </div>`
}
function concept(){
  const voice=selectedVoice()
  const catalog=voiceChoices.length?voiceChoices:[
    {id:defaultVoices.m,name:'Liam',note:'พูดชัด กระฉับกระเฉง'},
    {id:defaultVoices.f,name:'Jessica',note:'เล่าเรื่องได้หลายอารมณ์'},
  ]
  const choice=catalog.find(item=>item.id===voice)
  const editing=cfg.motionMode==='custom'
  return `<div class="stack concept-editor">
    ${pendingReference?.field==='template'?'<div id="reference-status" hidden></div>':''}
    <section class="block"><h2>① Motion Graphic</h2>

      ${motionEditor(false)}
    </section>
    <section class="block"><h2>② สไตล์การตัดต่อ</h2><div class="grid">
    ${[['calm','ช้า','4–5'],['brisk','กลาง','2–3'],['rapid','เร็ว','1–2']].map(([id,n,t])=>`<button class="choice ${cfg.cutStyle===id?'on':''}" data-cut="${id}"><b>${n}</b><small>${t} วินาที / ช็อต</small></button>`).join('')}</div></section>
    ${themeEditor()}
    <section class="block">${toneEditor(cfg.tone)}</section>
    <section class="block"><h2>⑥ เสียงพากย์และความยาว</h2>
      <div class="grid">
        <div><label for="voice">เสียงพากย์ไทย</label>
          <div class="line"><select id="voice" data-key="voice">${catalog.map(item=>`<option value="${esc(item.id)}" ${item.id===voice?'selected':''}>${esc(item.name)}</option>`).join('')}</select>
          <button data-act="voicePreview" title="ฟังจากไฟล์ในเครื่อง · ไม่ใช้เครดิต">ฟังตัวอย่าง</button></div>
          <small id="voice-note">${esc(choice?.note||'')}</small>
        </div>
        <div class="grid">${input('low','สั้นสุด (วินาที)','','number','min="15" max="180"')}${input('high','ยาวสุด (วินาที)','','number','min="15" max="180"')}</div>
      </div>
    </section>
  </div>`
}
async function cost(){
  const node=$('#cost')
  if(!node)return
  try{
    const [a,b]=offlineDemo?[cfg.low*0.15,cfg.high*0.15]:
      await request('estimate/'+cfg.low+'/'+cfg.high)
    const n=cfg.days.length*cfg.times.length
    const month=Math.round(n*30/7)
    const wallet=creditPreview??current?.balance
    const remaining=wallet!=null&&n?`<br>เครดิตคงเหลือ ${num(wallet)} · ประมาณ ${Math.floor(wallet/(b*n/7))}–${Math.floor(wallet/(a*n/7))} วันตามตาราง`:''
    node.innerHTML=`<span class="orange">${offlineDemo?'ตัวเลขตัวอย่าง':'ประมาณ'} ${a.toFixed(1)}–${b.toFixed(1)} เครดิต KIE / คลิป · ${num(a*month)}–${num(b*month)} / 30 วัน</span>${remaining}<br>เครดิตสำหรับเสียงพากย์ เท่านั้น · คิดเรื่อง เขียนบทและวาดฉากผ่าน Codex`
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

function schedule(){
  return `<div class="block"><h2>เวลาทำงาน</h2><p>วนทุกสัปดาห์จนกดหยุด เครดิตไม่พอ หรือพบปัญหาที่ต้องตรวจสอบ</p>
  <div class="pair"><b>วันโพสต์</b><button aria-pressed="${cfg.days.length===7}" class="${cfg.days.length===7?'on':''}" data-act="daily">ทำงานทุกวัน</button></div><br>
  <div class="days">${days.map((d,i)=>`<button data-day="${i}" aria-pressed="${cfg.days.includes(i)}" class="day ${cfg.days.includes(i)?'on':''}">${d}</button>`).join('')}</div>
  <hr><div class="pair"><h3>จำนวนคลิปต่อวัน</h3><div class="line"><button data-act="less">−</button>${cfg.times.length}<button data-act="more">＋</button></div></div>
  <div class="label">เวลาโพสต์ · ประเทศไทย (24 ชั่วโมง)</div><div class="times">${cfg.times.map(timePicker).join('')}</div>
  <hr><h3>${cfg.times.length} คลิป / วัน · ${cfg.days.length*cfg.times.length} คลิป / สัปดาห์ · ${Math.round(cfg.days.length*cfg.times.length*30/7)} คลิป / 30 วันโดยประมาณ</h3><p id="cost"></p>
  <small>เริ่มผลิตก่อนโพสต์ 2 ชั่วโมง · รอบแรกเลือกเวลาที่ยังเหลืออย่างน้อย 2 ชั่วโมง</small></div>
  ${next('สร้าง Task ด้วย AI','เพิ่มงานต่อท้ายคิว · เก็บงานเดิมและค่าที่ตั้งไว้ครบ')}`
}
function lead(t){
  if(!clockPattern.test(t))return 'เลือกเวลาโพสต์'
  const [h,m]=t.split(':').map(Number)
  return 'เริ่มผลิต '+String((h+22)%24).padStart(2,'0')+':'+String(m).padStart(2,'0')+(h<2?' วันก่อนหน้า':'')
}
const monitor=$('#clip-monitor')
const productionSteps=['ตรวจเครดิตเสียงพากย์','เขียนบทและวางฉาก','วาดตัวละครและฉาก','สร้างเสียงพากย์','ใส่ซับและเรนเดอร์คลิป']
function productionState(t){
  const manual=previewBusy(t)||t.preview==='paused'
  const note=t.pausedAt||(manual?t.previewNote:t.note)||''
  const done=!!t.hasClip
  const paused=!done&&(t.preview==='paused'||['failed','missed','cancelled','unknown'].includes(t.state))
  const stage=done?5:/เรนเดอร์/.test(note)?4:/สร้างเสียงพากย์/.test(note)?3:/วาดตัวละคร/.test(note)?2:/เขียนบท/.test(note)?1:/ตรวจเครดิต/.test(note)?0:-1
  const status=t.stopRequested?'กำลังหยุดหลังจบขั้นนี้':done?clipStatus(t):paused?'หยุดชั่วคราว':t.preview==='waiting'?'รอผลจากแชต':stage>=0?'กำลัง'+productionSteps[stage]:clipStatus(t)
  return {stage,done,paused,note,status}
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
  }catch{if(monitor.open)$('#monitor-state').textContent='กำลังเชื่อมต่อไฟล์งานอีกครั้ง'}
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
  controls.innerHTML=`${index>=0?'<button data-live>‹ กลับไปดูสถานะ</button>':''}
    <span class="grow"></span>${t.stopRequested?'รอจบขั้นที่ส่งไปแล้ว':t.editor?esc(editNotice(t)):
    !demo&&(active||(!channel.active&&['ready','queued'].includes(t.state)))?
      `<button data-revise="${focus}" class="hot" title="${active&&channel.active?'หยุดช่องและแก้ไข':'แก้ไข'}${focus}">${active?'หยุดและแก้ไข':'แก้ไข'}</button>`:''}`
}
function updateMonitor(channel){
  const t=channel?.tasks.find(row=>row.id===monitor.dataset.task)
  if(!t||channel.id!==monitor.dataset.channel){monitor.close();return}
  const {stage,done,paused,note,status}=productionState(t)
  const index=Number(monitor.dataset.selected??-1)
  monitorControls(channel,t,stage,index)
  const count=Math.max(stage,0)
  $('#monitor-title').textContent=t.title
  $('#monitor-meta').textContent=[channel.config.name,when(t.at),t.seconds+' วินาที',t.spent||'เสียงพากย์ ≈ '+(Math.round(t.seconds*1.5)/10).toFixed(1)+' เครดิต KIE'].join(' · ')
  if($('#monitor-state').textContent!==status)$('#monitor-state').textContent=status
  $('#monitor-count').textContent='เสร็จ '+count+' / 5 ขั้นตอน'
  $('#monitor-bar').value=count
  const steps=$('#monitor-steps')
  const signature=JSON.stringify([stage,paused,index,t.preview,!!monitorData?.script.length,!!monitorData?.images.length,!!monitorData?.audio.length])
  if(steps.dataset.signature!==signature)steps.innerHTML=productionSteps.map((name,i)=>{
    const now=i===stage,ok=i<stage
    const enabled=ok||now||(i===1&&monitorData?.script.length)||(i===2&&monitorData?.images.length)||(i===3&&monitorData?.audio.length)
    return `<li class="${ok?'finished':now?'in-progress':''}" ${now?'aria-current="step"':''}><button data-output="${i}" aria-pressed="${index===i}" ${enabled?'':'disabled'}><span>${ok?'✓':i+1}</span><div><b>${name}</b><small>${ok?'เสร็จแล้ว':now?(paused?'หยุดชั่วคราว':t.preview==='waiting'?'รอผลจากแชต':'กำลังทำงาน'):'รอดำเนินการ'}</small></div></button></li>`
  }).join('')
  steps.dataset.signature=signature
  const url='/clip/'+channel.id+'/'+t.id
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
    if(!view.querySelector('video'))view.innerHTML=`<video controls playsinline preload="metadata" aria-label="คลิปที่สร้างเสร็จ" src="${url}"></video>`
  }else{
    monitorKey=''
    view.innerHTML=`<div class="monitor-empty"><div class="monitor-icon">${stage>=0&&!paused?'<i class="spinner"></i>':'▷'}</div><b>${esc(status)}</b><small>${esc(paused?note:'วิดีโอจะแสดงที่นี่เมื่อสร้างเสร็จ')}</small></div>`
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
    const t=current.tasks.find(row=>row.id===monitor.dataset.task)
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
    const t=current.tasks.find(row=>row.id===monitor.dataset.task)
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
const drafting=t=>['draft','resize'].includes(t.editor?.mode)
function clipStatus(t){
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
  if(t.editor?.mode==='discuss')return `<span role="status" class="editing-badge">${t.editor.proposal?'ฉบับใหม่พร้อมตรวจ':'กำลังแก้เรื่อง'}</span>`
  const active=previewBusy(t)||t.state==='making'
  const {stage,status}=productionState(t)
  const running=active&&!t.stopRequested&&t.preview!=='pending'&&t.preview!=='waiting'
  const numbered=running&&stage>=0&&stage<productionSteps.length
  const label=numbered?shortSteps[stage]:active?status:clipStatus(t)
  const style=active?'stage-badge':drafting(t)?'story-pending':t.state==='ready'?'film-ready':''
  return `<span role="status" class="${style}" title="${esc(status)}">
    ${running||drafting(t)?'<i class="spinner" aria-hidden="true"></i>':''}${numbered?`<b>${stage+1}/${productionSteps.length}</b> · `:''}${esc(label)}</span>`
}
function taskPoster(t){
  if(!t.hasClip)return ''
  return `<button type="button" class="task-poster" data-monitor="${esc(t.id)}" aria-haspopup="dialog" aria-label="เล่นคลิป ${esc(t.title)}">
    <video muted playsinline preload="metadata" aria-hidden="true" src="/clip/${current.id}/${t.id}#t=0.2"></video>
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
  workModal(button.getAttribute('aria-label'),`<video class="version-player" controls playsinline autoplay src="${src}"></video>`)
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
    ${storyVersions(t)}
    ${buttons||remove?`<div class="clip-actions">${buttons}${remove}</div>`:''}
    ${t.preview==='paused'?`<small>${esc(t.previewNote)}</small>`:''}
    <div class="task-versions" role="group" aria-label="คลิปของงานนี้" data-versions="${esc(t.id)}" hidden></div>
    ${t.hasPrevious&&!t.hasClip?`<details class="task-video"><summary>▷ ดูคลิปก่อนแก้ไข</summary><video class="task-film" controls playsinline preload="metadata" aria-label="คลิปก่อนแก้ไข" src="/clip/${current.id}/${t.id}?previous=true"></video></details>`:''}`
}
function queueDashboard(q){
  const day=86400, zone=7*3600
  const dayOf=t=>Math.floor((t+zone)/day)
  const format=(t,options)=>new Date(t*1000).toLocaleString('th-TH',{timeZone:'Asia/Bangkok',...options})
  const today=dayOf(Date.now()/1000)
  const future=q.filter(t=>dayOf(t.at)>=today)
  const first=future[0]?dayOf(future[0].at):today
  const last=future.length?dayOf(future.at(-1).at):today
  const start=Math.max(today,Math.min(first,last-6))
  const dates=Array.from({length:7},(_,i)=>(start+i)*day-zone)
  const range=dates.map(t=>format(t,{day:'numeric',month:'short'}))
  const time=t=>format(t,{hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
  const working=q.filter(t=>previewBusy(t)||t.state==='making')
  const posting=q.filter(t=>['sending','pending'].includes(t.state))
  const drafts=q.filter(drafting)
  const ready=q.filter(t=>t.state==='ready')
  const editing=q.some(t=>t.editor&&!drafting(t))
  const producing=working.find(t=>t.preview==='working'||t.state==='making')||working[0]
  const focus=posting[0]||producing||drafts[0]||future[0]||q[0]
  const reason=drafts.length?'รอเขียนเรื่องเสร็จก่อนรัน':editing?'สรุปในแชตหรือเลือก “ใช้เรื่องเดิม” ก่อนรัน':working.some(t=>t.stopRequested)?'กำลังหยุดคลิป':''
  const headline=posting.length?'กำลังส่งโพสต์':producing?'กำลังสร้าง':drafts.length?'กำลังเขียนเรื่อง':focus?clipStatus(focus):'ยังไม่มีงาน'
  const count=posting.length||working.length||drafts.length||0
  const detail=posting.length?'รอการยืนยันจากแพลตฟอร์ม':producing?productionState(producing).status:drafts.length?'กำลังเตรียมเรื่องย่อ':focus?.title||'สร้างรายการ Task จากหน้าคอนเซปต์'
  const metrics=[['รอสร้าง',q.length-working.length-ready.length-posting.length],['กำลังสร้าง',working.length],['พร้อมโพสต์',ready.length]]
  if(posting.length)metrics.push(['กำลังส่ง',posting.length])
  return `<section class="queue-board" aria-label="ภาพรวมคิว 7 วัน">
    <div class="qb-top"><div class="qb-feature">
      <div class="qb-heading"><h2>คิว 7 วัน</h2><small>${range[0]} – ${range[6]} ${format(dates[6],{year:'numeric'}).replace('พ.ศ. ','')}</small>
      <span class="qb-mode ${current.active?'running':''}">${current.active?'ระบบอัตโนมัติทำงานอยู่':'ระบบอัตโนมัติพักอยู่'}</span></div>
      <div class="qb-live"><div class="qb-ring">
        <svg viewBox="0 0 140 140" aria-hidden="true"><circle cx="70" cy="70" r="60" stroke="currentColor" stroke-dasharray="4.05 2.233" stroke-width="8" fill="none"/></svg>
        <b>${q.length}</b><small>งานในคิว</small>
      </div><div class="qb-info" role="status">
        <h3>${esc(headline)}${count?` <span class="orange">${count} คลิป</span>`:''}</h3>
        ${focus?`<p>กำหนดโพสต์${format(focus.at,{weekday:'long',day:'numeric',month:'short'})} เวลา ${time(focus.at)} น.</p>`:''}
        <small>${count?'<i class="spinner orange" aria-hidden="true"></i>':''}${esc(detail)}</small>
      </div></div>
    </div><div class="qb-side">
      ${metrics.map(([name,n])=>`<div class="qb-key">${name}<b>${n}</b></div>`).join('')}
      <button class="hot" ${reason&&!current.active?'disabled':''} data-act="${current.active?'stop':'run'}">${current.active?'Ⅱ พักอัตโนมัติ':'▷　รันอัตโนมัติ'}</button>
      ${reason&&!current.active?`<small>${reason}</small>`:''}
    </div></div>
    <div class="qb-calendar"><div class="pair"><h3>ตารางโพสต์ 7 วัน</h3><small>เวลาไทย · 24 ชั่วโมง</small></div>
      <div class="qb-week">${dates.map((date,i)=>{
        const slots=future.filter(t=>dayOf(t.at)===start+i)
        return `<div class="qb-day ${slots.length?'scheduled':''}"><div class="pair"><small>${format(date,{weekday:'narrow'})}</small><b>${format(date,{day:'numeric'})}</b></div>
          <div class="qb-times">${slots.map(t=>`<span title="${esc(t.title)}">${time(t.at)} น.</span>`).join('')||'<span>—</span>'}</div></div>`
      }).join('')}</div>
    </div></section>`
}
function tasks(){
  if(!current&&!demo&&list.length)return '<div class="pair channels-head"><h2>เลือกช่องเพื่อดู Task</h2></div>'+grid(list.map(channel=>projectTile(channel)).join(''),'work')
  if(!current||current.draftStep)return '<div class="block"><h2>เตรียมคิวแรก</h2><p>ตั้งค่าช่อง แล้วกดสร้างรายการ Task ในหน้าคอนเซปต์</p><button data-tab="3">ไปหน้าคอนเซปต์ ›</button></div>'
  const cfg=current.config
  const q=current.tasks.filter(t=>['queued','ready','making','pending','sending'].includes(t.state)).sort((a,b)=>a.at-b.at)
  return `${queueDashboard(q)}<div class="block">
  <div class="orange">${esc(cfg.profile)} · ${cfg.platforms.map(p=>names[p]+' '+esc(cfg.accounts?.[p]||'')).join(' / ')}</div>
  <small>${current.balance==null?'ตรวจเครดิตก่อน Run':'เครดิตล่าสุด '+num(current.balance)+' KIE'} · ${cfg.times.map(esc).join(' / ')} น. · ถ้าเหลือไม่ถึง 2 ชม. งานที่ยังไม่เริ่มสร้างจะเลื่อนไปรอบถัดไป</small>
  <div class="task-list">${q.map(t=>`<div class="task task-row"><div class="task-time"><b>${when(t.at)}</b><small class="task-duration">${t.seconds} วินาที</small>${taskPoster(t)}</div><div class="task-body"><div class="pair"><b>${when(t.at)} · ${t.seconds} วิ</b><small>เสียงพากย์ ≈ ${(Math.round(t.seconds*1.5)/10).toFixed(1)} เครดิต KIE</small>${taskBadge(t)}</div>${t.state==='queued'&&!previewBusy(t)?`<small>สร้างอัตโนมัติ ${when(t.at-7200)}</small>`:''}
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
        const kind=result?.ok?'ok':!result&&['sending','pending'].includes(task.state)?'waiting':'check'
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
  const label={ok:'โพสต์สำเร็จ',waiting:'รอยืนยัน',check:'ต้องตรวจสอบ'}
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
      ${results.map(({platform:p,result:r,kind:k})=>`<p>${esc(names[p]||p)} · ${esc(r?.reason||(!r&&states[t.state])||label[k])} ${/^https:\/\//i.test(r?.url)?`<a target="_blank" rel="noopener" href="${esc(r.url)}">เปิดโพสต์ ↗</a>`:''}</p>`).join('')}
      ${t.spent?`<small>${esc(t.spent)}</small>`:''}
      ${t.note&&kind==='check'?`<small>${esc(t.note)}</small>`:''}
      ${t.hasClip?`<a href="/clip/${esc(c.id)}/${esc(t.id)}" target="_blank" rel="noopener">ดูคลิป ↗</a>`:''}
      ${t.retryable&&kind==='check'?`<button data-retry="${esc(t.id)}" data-owner="${esc(c.id)}">ส่งซ้ำทุกปลายทางที่ล้มเหลว</button>`:''}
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
  if(!cfg.name||(!demo&&(!cfg.facebook_page||!cfg.facebook_person||!(keys.kie||current?.hasKey)))){
    step=1;throw Error('กรอกชื่อช่อง เชื่อม Facebook เลือกเพจ และใส่ KIE API Key')
  }
  if(pendingReference?.field==='ideas')throw Error('รอแนวทางใหม่แล้วเลือกก่อนสร้าง Task')
  if(cfg.toneTyping&&!cfg.tone?.trim())throw Error('กรอกโทนการเล่าหรือเลือกจากตัวอย่าง')
  if(!cfg.narration?.trim())throw Error('เลือกวิธีเล่าหรือเขียนวิธีเล่าก่อน')
  if(cfg.directionSource==='manual'&&cfg.manualDirection?.trim())throw Error('กดเพิ่มแนวทางเพื่อใช้ข้อความที่พิมพ์ไว้')
  if(!cfg.theme)throw Error('เลือกแนวทางช่องหรือพิมพ์เองก่อนสร้าง Task')
  if(archivedLook(cfg.template)){
    step=3;throw Error('เลือก Motion Graphic สำหรับงานใหม่ก่อน')
  }
  if(!cfg.template||cfg.low<15||cfg.high>180||cfg.low>cfg.high){
    step=3;throw Error('กรอกธีม โครงเรื่อง และความยาว 15–180 วินาที')
  }
  if(!validSchedule())throw Error('เลือกวันและเวลาที่ไม่ซ้ำกัน')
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
    seconds:cfg.low,profile:cfg.profile,platforms:cfg.platforms,state:i<2?'posted':'queued',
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
    el.closest('details').querySelector('summary').textContent='รวมคลิปอ้างอิง · '+ids.size+'/5'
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
      upload.nextElementSibling.textContent='↑ อัปโหลด MP4 · สูงสุด 80 MB'
    }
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
    referenceFiles[d.referenceFile]=file;rememberProgress();return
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
    $(`[data-lead="${index}"]`).textContent=lead(cfg.times[index])
  }
  if(d.key){
    if(d.key==='name')cfg.customName=el.value.trim()
    if(['kie','social'].includes(d.key)){keys[d.key]=el.value.trim();return}
    if(d.key==='channelIdea'&&el.value.trim()!==(cfg.channelIdea||'')){
      cancelSuggestion()
      cfg.priorNames=priorIdeaNames()
      cfg.directions=[];cfg.selectedDirections=[];cfg.theme=''
      $('#direction-results')?.replaceChildren()
      $('.direction-count').textContent='เลือกแล้ว 0/10'
    }
    cfg[d.key]=el.type==='number'?Number(el.value):el.value.trim()
    if(d.key==='narration')cfg.customNarration=cfg.narration
    if(d.key==='voice'){

      $('#voice-player')?.pause();$('#voice-player')?.remove()
      $('#voice-note').textContent=voiceChoices.find(item=>item.id===selectedVoice())?.note||''
    }
    if(el.type==='number')cost()
  }
  if(d.key==='name')$('#channelPreview').innerHTML=avatar(cfg)
  if(d.key||d.timePart){dirty=true;rememberProgress()}
}
document.body.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b||busy||(b.closest('dialog')&&b.closest('dialog')!==workPopup))return
  const d=b.dataset
  if(d.deleteTask||d.confirmTaskDelete||d.tone!==undefined)return
  if(d.act==='videoLibrary'||d.act==='newMotion'||['taskLookPicker','lookZoom','cut','motionSource','savePrompt','taskSettings','taskLibrary','useVideo','confirmVideo','saveTask','postNow','workClose'].some(k=>k in d))return
  if(d.version)return previewVersion(b)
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
  if(b.id==='help')return $('#support').showModal()
  if(a==='exit'){demo=false;return choose()}
  if(a==='clearCover'){cfg.cover='';dirty=true;draw();return}
  if(a==='changeKey')return $('#kie').focus()
  if(d.guide!==undefined){guideStep=Number(d.guide);draw();return}
  if(a==='sameDirection'){
    const row=referenceHistory.find(r=>r.id&&cfg.referenceIds?.includes(r.id)&&r.theme)
    if(!row)return say('เลือกคลิปและแกะเนื้อเรื่องก่อน')
    const topic=row.theme.split('\n')[0].replace(/^หัวข้อช่อง · /,'').trim()
    const values=[...new Set([...(cfg.selectedDirections||[]),topic])]
    if(values.length>10)return say('เลือกได้สูงสุด 10 แนว')
    return setDirections(values)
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
    if(values.length>=10||[...values,value].join('\n').length>12000)return say('เลือกได้ไม่เกิน 10 แนว รวม 12,000 ตัวอักษร')
    if(a==='addManual'){
      try{const rows=templates('theme');if(!rows.some(r=>r.text===value))localStorage.setItem(libraryKey('theme'),JSON.stringify([{manual:true,text:value,name:value.slice(0,50)},...rows]))}
      catch{say('บันทึกในคลังไม่ได้ แต่เพิ่มในช่องแล้ว')}
      cfg.manualDirection=''
    }
    return setDirections([...values,value])
  }
  if(a==='allDirections')return setDirections(directionRows().map(directionValue).slice(0,10))
  if(a==='clearDirections')return setDirections([])
  if(d.direction!==undefined){
    const value=directionValue(directionRows()[Number(d.direction)])
    const selected=[...(cfg.selectedDirections||[])]
    if(!selected.includes(value)&&selected.length>=10)return say('เลือกได้สูงสุด 10 แนว กดแนวที่เลือกไว้เพื่อเอาออก')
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
    if(pendingReference.field==='ideas'&&!sameDirectionRequest(pendingReference)){
      pendingReference=null;updateReferenceStatus();rememberProgress();return
    }
    const {field,ready,label}=pendingReference
    applyReference(field,ready,label)
    if(field==='template')openMotion()
    else if(!cfg.theme)cfg.themeMode='pick'
    pendingReference=null;draw();return
  }
  if(a==='cancelReference'){pendingReference=null;updateReferenceStatus();rememberProgress();return}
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
  if(d.retry)return working(async()=>{
    const result=await request('action/retry',{id:d.owner,task:d.retry})
    list=list.map(c=>c.id===result.id?result:c)
    if(current?.id===result.id)current=result
    say(result.warning||'ส่งคำขอโพสต์ซ้ำแล้ว')
  })
  if(a==='demo')return startDemo(1)
  if(a==='add'){
    choose(null,1)
    return
  }
  if(d.channel){
    const channel=demo?current:list.find(c=>c.id===d.channel)
    if(d.open==='copy'){
      const copy=structuredClone(channel.config)
      choose(null,1)
      cfg={...copy,name:copy.name+' (สำเนา)',profile:'',shared:false,facebook_account:'',facebook_page:'',facebook_person:'',picture:'',accounts:{}}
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
  if(d.tab==='1'&&!step&&!current)return choose(null,1)
  if(d.tab!==undefined){
    if(d.tab==='4'&&!current&&!demo&&list.length===1)return choose(list[0],list[0].draftStep||4)
    if(d.tab==='5'&&step!==5){reportChannel='';platformFilter='';range='all';historyLimit=20}
    step=Number(d.tab);draw();window.scrollTo(0,0);return}
  if(d.range){range=d.range;historyLimit=20;draw();document.querySelector('[data-range][aria-pressed=true]').focus({preventScroll:true});return}
  if(a==='moreHistory'){historyLimit+=20;draw();return}
  if(a==='analyze')return startAnalysis(d.field)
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
      b.textContent='กำลังตรวจเครดิตและเพจ Facebook…'
      b.setAttribute('aria-busy','true')
      clearTimeout(timer)
      $('#toast').textContent=''
    }
    if(a==='next'&&step===3&&!demo){
      const existing=current?.tasks.filter(t=>['queued','ready','making','sending','pending'].includes(t.state))||[]
      if(existing.length&&!dirty){step=4;window.scrollTo(0,0);return}
      validate()
      step=4
      draw()
      $('#page').innerHTML='<section class="block" role="status"><i class="spinner orange" aria-hidden="true"></i>กำลังจัดรายการตามแนวทางและเวลาโพสต์…</section>'
      window.scrollTo(0,0)
    }
    if(a==='checkKey'){
      const data=demo?{balance:8400}:await request('action/checkKey',{id:current?.id,kie:keys.kie})
      creditPreview=data.balance
      say('เชื่อมต่อ KIE สำเร็จ · '+num(data.balance)+' เครดิต')
      return
    }
    if(a==='next'&&step<3){
      if(step===1&&!cfg.name)cfg.name=cfg.profile.slice(0,80)
      if(step===1&&!cfg.name.trim())throw Error('กรอกชื่อช่อง')
      if(step===1&&!demo&&(!cfg.facebook_page||!cfg.facebook_person||!(keys.kie||current?.hasKey)))
        throw Error('เลือกเพจ Facebook และกรอก KIE API Key ก่อนถัดไป')
      if(step===2&&!validSchedule())throw Error('เลือกวันและเวลาที่ไม่ซ้ำกัน')
      if(!demo&&(!current||current.draftStep)){
        const result=await request('action/draft',{id:current?.id,config:cfg,step:step+1,...keys})
        list=[result,...list.filter(c=>c.id!==result.id)]
        choose(result,step+1)
      }else step++
      return
    }
    if(a==='next'&&step!==4)validate()
    if(demo){
      if(a==='next')choose(sample(),4)
      else {current.active=a==='run';step=4}
      return
    }
    const payload={id:current?.id,revision:current?.revision}
    if(a==='next')Object.assign(payload,{previewPlan:true,config:{...cfg,method:'chrome',platforms:['facebook']},...keys})
    if(a==='run')payload.tasks=current.tasks.filter(t=>t.state==='queued').map(({id,title,story})=>({id,title,story}))
    let result
    try{result=await request('action/'+(a==='next'?'plan':a),payload)}
    catch(error){if(a==='next'&&step===4)step=3;throw error}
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
$('#close').onclick=()=>$('#support').close()
$('#feedback').onsubmit=async e=>{
  e.preventDefault()
  try{
    const kind=$('#feedback input:checked').value==='bug'?'แจ้งปัญหา':'เสนอความคิดเห็น'
    const text=kind+' · VDO ENG Post · '+labels[step]+' · '+(current?.id||'new')+'\n'+$('#feedback textarea').value
    if(offlineDemo){
      const link=document.createElement('a')
      link.href=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}))
      link.download='VDO-ENG-report.txt'
      link.textContent='ดาวน์โหลดไฟล์แจ้งปัญหา ↓'
      $('#receipt').replaceChildren(link)
      return
    }
    const {file}=await request('action/feedback',{text})
    $('#receipt').innerHTML=`<a href="/feedback/${file}" download>ดาวน์โหลดไฟล์แจ้งปัญหา ↓</a>`
  }catch(err){$('#receipt').textContent=err.message}
}
async function refresh(first=false){
  if(busy||demo)return
  try{
    const data=await request('state')
    {
      const [accounts,library]=await Promise.all([
        request('facebook-accounts').catch(()=>facebookAccounts),
        request('concept-library').catch(()=>null),
      ])
      facebookAccounts=accounts.map(row=>{
        const known=facebookAccounts.find(a=>a.id===row.id)
        return known?.pages?.length&&!row.pages?.length?{...row,pages:known.pages}:row
      })
      if(library){voiceChoices=library.voices;pastBreakdowns=library.breakdowns;referenceHistory=library.references||[]}
    }
    if(busy||demo||workPopup.open||$('.channel-tools:not([hidden])'))return
    const reportChanged=step===5&&JSON.stringify(list)!==JSON.stringify(data)
    list=data
    if(first){
      const saved=readResume()
      const channel=saved?.id?list.find(c=>c.id===saved.id):null
      if(saved&&(!saved.id||channel))return choose(channel,saved.step,saved)
      return choose(null,0)
    }
    const updated=list.find(c=>c.id===current?.id)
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
    if(step===5&&(reportChanged||$('#page').dataset.day!==reportDay(Date.now()/1000))){
      const opened=new Set(Array.from(document.querySelectorAll('.rb-item[open]'),el=>el.dataset.historyId))
      draw()
      document.querySelectorAll('.rb-item').forEach(el=>el.open=opened.has(el.dataset.historyId))
    }else if(step===0)draw()
    else header()
  }catch{$('#banner').textContent='โปรแกรมออฟไลน์'}
}
function startDemo(tab,resume=false){
  demo=true
  facebookPages=demoPages()
  cfg={...blank(),name:'แมวเล่าเรื่อง',theme:'เล่าความลับของแมวแบบขำ ๆ',profile:'แมวเล่าเรื่อง',
    facebook_account:'demo-1',facebook_page:'1000',facebook_person:'บัญชีตัวอย่าง 1',accounts:{facebook:'แมวเล่าเรื่อง'}}
  const saved=resume?readResume():null
  const channel=sample()
  if(Array.isArray(saved?.demoTasks))channel.tasks=channel.tasks.filter(t=>saved.demoTasks.includes(t.id))
  choose(channel,saved?.step??tab,saved)
}
if(offlineDemo)startDemo(0,true)
else if(new URLSearchParams(location.search).get('demo')==='1'){
  request('concept-library').then(library=>{
    voiceChoices=library.voices;pastBreakdowns=library.breakdowns;referenceHistory=library.references||[]
  }).catch(()=>{}).finally(()=>startDemo(0,true))
}else refresh(true)
function scheduleRefresh(){
  const editing=monitor.open||step===4&&current?.tasks.some(t=>t.state==='making'||previewBusy(t)||(t.editor&&!t.editor.proposal))
  setTimeout(async()=>{try{await refresh()}finally{scheduleRefresh()}},editing?2000:10000)
}
scheduleRefresh()

function referencePicker(field){
  return `<label class="field">เลือกจากคลิปที่เคยแกะ<select data-history="${field}"><option value="">เลือกคลิปเดิม…</option>
  ${referenceHistory.map((row,i)=>`<option value="${i}" ${historySelection[field]===String(i)?'selected':''}>${esc(row.name)} · ${row[field]?'มีผลแกะแล้ว':'แกะเพิ่มเติมจากต้นฉบับ'}</option>`).join('')}</select></label>
  ${referenceHistory.length?'':'<small>ยังไม่มีคลิปในคลัง</small>'}`
}
function priorIdeaNames(){
  return [...new Set([...(cfg.directions||[]).map(r=>r.name),...(cfg.priorNames||[])])].slice(0,30)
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
  if(offlineDemo)return say('เปิดโปรแกรมจริงเพื่อเสนอแนวใหม่')
  const idea=cfg.directionSource==='clip'?'':cfg.channelIdea?.trim()
  if(!idea&&cfg.directionSource!=='clip')return say('พิมพ์ไอเดียช่องก่อน')
  if(!idea&&!cfg.referenceIds?.length)return say('เลือกคลิปก่อน')
  const pending={field:'ideas',version:3,idea:cfg.channelIdea,mode:cfg.directionSource,clips:JSON.stringify(cfg.referenceIds||[])}
  pendingReference=pending;updateReferenceStatus()
  try{
    const result=await request('action/directions',idea
      ?{idea,tone:cfg.tone,previous:priorIdeaNames()}
      :{references:cfg.referenceIds||[],context:[cfg.theme,...(cfg.directions||[]).map(r=>r.name)].join(' / ')})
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
  if(values.join('\n').length>12000)return say('แนวทางรวมกันยาวเกิน 12,000 ตัวอักษร')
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
    <div class="line"><h2>③ วิธีเล่าเรื่อง</h2><button class="${editing?'on':''}" data-act="editStyle">✎ เขียนเอง</button></div>
    <div class="story-styles">${rows.map(([name,hint,style,path,cover],i)=>`<button class="choice ${selected===i&&!editing?'on':''}" aria-pressed="${selected===i&&!editing}" data-style-index="${i}">
      ${cover?`<img alt="" src="${esc(cover)}">`:path?`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" aria-hidden="true"><path d="${path}"/></svg>`:'✎'}
      <span>${esc(name)}<small>${hint}</small></span></button>`).join('')}</div>
    ${editing?`<textarea rows="4" data-key="narration" maxlength="12000" aria-label="วิธีเล่าของฉัน" placeholder="เช่น เล่าเหมือนเพื่อนคุยกัน เปิดด้วยมุกสั้น ๆ แล้วค่อยเฉลย">${esc(cfg.narration)}</textarea>
    <div class="line concept-save"><input data-key="narrationName" maxlength="80" aria-label="ชื่อวิธีเล่า" placeholder="ตั้งชื่อไว้ใช้ซ้ำ" value="${esc(cfg.narrationName)}"><button data-act="saveStyle">บันทึกวิธีเล่า</button></div>`:`<details><summary>วิธีเล่าที่เลือก</summary><p style="white-space:pre-wrap">${esc(cfg.narration)}</p><button data-act="adaptStyle">ปรับจากแบบนี้</button></details>`}
    </section>`
}
function channelSource(){
  const mode=cfg.directionSource||'idea'
  const clips=editorialRows().filter(r=>r.id)
  const ids=cfg.referenceIds||[]
  const manual=templates('theme').filter(t=>t.manual)
  return `<div class="source-tabs">${[['idea','✦ จากไอเดีย'],['clip','▷ จากคลิป'],['manual','✎ พิมพ์เอง']].map(([key,label])=>`<button class="${mode===key?'on':''}" aria-pressed="${mode===key}" data-source="${key}">${label}</button>`).join('')}</div>
    ${mode==='idea'?`<div class="idea-entry"><input data-key="channelIdea" aria-label="ไอเดียช่อง" maxlength="1200" placeholder="เช่น โมเมนต์เดตที่ต่างคนต่างเขิน ถ้าเป็นคุณจะพูดอะไร" value="${esc(cfg.channelIdea)}"><button class="hot" data-act="suggest">เสนอ 10 คอนเซปต์</button></div>`:
      mode==='manual'?`<div class="idea-entry"><textarea data-key="manualDirection" rows="2" maxlength="1000" aria-label="แนวทางของฉัน" placeholder="พิมพ์แนวทางที่ต้องการใช้ เช่น ไขความเชื่อเรื่องความสัมพันธ์">${esc(cfg.manualDirection)}</textarea><button class="hot" data-act="addManual">＋ เพิ่มแนวทาง</button></div>
      ${manual.map((t,i)=>`<button data-manual="${i}">${esc(t.name)}</button>`).join('')}`:
      `${referenceHistory.length?referencePicker('theme'):''}<div class="line"><button data-act="sameDirection">ใช้แนวเดียวกับคลิป</button><button data-act="suggest">แตกเป็น 10 แนวทาง</button></div>
      <div class="motion-source">
      <label class="field">URL คลิป<input type="url" data-reference-url="theme" value="${esc(url.theme||'')}" placeholder="https://…"></label><span>หรือ</span>
      <label class="motion-upload"><input type="file" data-reference-file="theme" accept=".mp4,video/mp4"><span>${esc(referenceFiles.theme?.name||'↑ อัปโหลด MP4 · 80 MB')}</span></label>
      <button class="hot" data-act="analyze" data-field="theme">แกะคลิป</button></div>
      ${clips.length?`<details><summary>รวมคลิปอ้างอิง · ${ids.length}/5</summary>${clips.map(r=>`<label class="line"><input type="checkbox" data-combine="${esc(r.id)}" ${ids.includes(r.id)?'checked':''}>${esc(r.name)}</label>`).join('')}<button data-act="suggest">เสนอแนวจากคลิปที่เลือก</button></details>`:''}`}
    ${pendingReference?.field==='template'?'':'<div id="reference-status" hidden></div>'}`
}
function themeEditor(){
  const choices=directionRows()
  const selected=cfg.selectedDirections||[]
  return `${stylePanel()}
    <section class="block story-ui">
    <h2>④ คอนเซปต์ช่อง <small class="direction-count" aria-live="polite">เลือกแล้ว ${selected.length}/10</small></h2>
    ${channelSource()}
    ${cfg.directionSource==='idea'&&cfg.channelIdea&&cfg.ideaCardsVersion!==3&&selected.length?'<small>ชุดเดิมเป็นหัวข้อตอน กด “เสนอ 10 คอนเซปต์” เพื่อขยายแนวช่อง งานเดิมจะยังอยู่ใน Task</small>':''}
    <div id="direction-results">${choices.length?`    <div class="line direction-actions"><span></span><div><button data-act="allDirections">${choices.length>10?'เลือก 10 แนวแรก':'เลือกทั้งหมด'}</button> ${selected.length?'<button data-act="clearDirections">ล้างที่เลือก</button>':''}</div></div>
    <div class="direction-grid">${choices.map((r,i)=>`<button class="choice direction ${selected.includes(directionValue(r))?'on':''}" data-direction="${i}" aria-pressed="${!!(selected.includes(directionValue(r)))}">
      <strong><b aria-hidden="true">${selected.indexOf(directionValue(r))+1||''}</b> ${esc(r.name)}</strong>
      <small>${esc(r.scope)}</small>${r.angles?`<span class="channel-angles">${r.angles.split('|').map(a=>`<em>${esc(a)}</em>`).join('')}</span>`:r.example?`<span>${esc(r.example)}</span>`:''}</button>`).join('')}</div>

`:''}</div>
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
  if(!row)return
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
 const rows=await request('videos')
 workModal('คลังวิดีโอ',rows.length?'<div class="video-library-grid">'+rows.map(r=>`<section class="block library-card"><b title="${esc(r.title)}">${esc(r.title)}</b><small>${esc(r.channelName)}</small><video controls preload="none" src="/videos/${r.id}"></video><button data-use-video="${r.id}" data-dest="${task||''}">ใช้ใน Task</button></section>`).join('')+'</div>':'<p>ยังไม่มีคลิปที่สร้างเสร็จ</p>')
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
     <small>ข้ามเวลาโพสต์นี้ คลิปที่สร้างไว้จะยังอยู่ในคลัง${current.active?' ระบบจะเติมงานใหม่ต่อท้ายคิว':''}</small>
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
   say('ลบ Task ออกจากคิวแล้ว')
   return
 }
 if(d.taskSettings){
   const t=current.tasks.find(t=>t.id===d.taskSettings),c={...current.config,...(t.config?{tone:'',...t.config}:{}),...t.settings}
   const looks=conceptOptions('template')
   if(!looks.some(r=>r.text===c.template))looks.push({name:c.motionName||'ของ Task นี้',text:c.template,retired:archivedLook(c.template)})
   const localTime=new Date((t.at+25200)*1000).toISOString()
   const options=voiceChoices.map(v=>({...v,id:v.id===(defaultVoices[c.voice]||c.voice)?c.voice:v.id}))
   const selected=looks.findIndex(row=>row.text===c.template)
   workModal('ตั้งค่าเฉพาะ Task',`<h3>${esc(t.title)}</h3><p>${esc(t.story)}</p>
   <div class="task-look-field"><label for="task-look">Motion Graphic</label>
     <button type="button" id="task-look" value="${selected}" data-task-look-picker aria-haspopup="dialog">${taskLookLabel(looks[selected])}</button>
   </div><label>การตัดต่อ<select id="task-cut">${[...(c.cutStyle==='classic'?[['classic','เดิม']]:[]),['calm','ช้า'],['brisk','กลาง'],['rapid','เร็ว']].map(([k,n])=>`<option value="${k}" ${k===c.cutStyle?'selected':''}>${n}</option>`).join('')}</select></label><label>วิธีเล่า<textarea id="task-narration">${esc(c.narration||'')}</textarea></label>${toneEditor(c.tone,true)}<label>เสียง<select id="task-voice">${options.map(v=>`<option value="${v.id}" ${v.id===c.voice?'selected':''}>${esc(v.name)}</option>`).join('')}</select></label><label>ความยาว (วินาที)<input type="number" min="15" max="180" id="task-seconds" value="${t.seconds}"></label><label>แคปชันและแฮชแท็ก<textarea id="post-text" rows="4" maxlength="1500">${esc(t.postText||t.caption||t.title)}</textarea></label>
   <fieldset class="publish-choice"><legend>การเผยแพร่</legend><div><label><input type="radio" name="task-publish" value="schedule" checked><span>◷ ตั้งเวลา</span></label><label><input type="radio" name="task-publish" value="now"><span>▶ โพสต์เลย</span></label></div></fieldset><input type="hidden" id="publish-mode" value="schedule">
   <label id="schedule-fields">เวลาโพสต์ · ประเทศไทย<input id="task-date" type="date" value="${localTime.slice(0,10)}"><input id="task-at" aria-label="เวลา 24 ชั่วโมง" maxlength="5" placeholder="HH:mm" value="${localTime.slice(11,16)}"></label><small>เปลี่ยนความยาวแล้ว AI จะปรับบทให้ · เก็บบทและคลิปเดิมไว้</small><button class="hot" data-save-task="${t.id}">บันทึก</button>`)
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
   if(!choices.length)return say('ยังไม่มี Task ที่ใช้คลิปนี้ได้')
   workModal('เลือก Task',`<select id="video-slot">${choices.map(t=>`<option value="${t.id}" ${d.dest===t.id?'selected':''}>${when(t.at)} · ${esc(t.title)}</option>`).join('')}</select><small>ใช้ชื่อและแคปชันจากคลิปที่เลือก เก็บเวลาและปลายทางของ Task นี้</small><button class="hot" data-confirm-video="${d.useVideo}">ยืนยันใช้คลิป</button>`)
   return
 }
 let result
 if(d.confirmVideo)result=await request('action/useVideo',{id:current.id,revision:current.revision,task:document.querySelector('#video-slot').value,video:d.confirmVideo})
 if(d.saveTask){
   const row=workPopup.looks[Number($('#task-look').value)]
   const now=$('#publish-mode').value==='now'
   if(!current.tasks.find(t=>t.id===d.saveTask)?.postText)return say('กำลังรออัปเดตหลังงานปัจจุบันเสร็จ กรุณารีเฟรชอีกครั้ง')
   const editor=workPopup.querySelector('.tone-editor'),tone=readTone(editor)
   if(!editor.querySelector('textarea').hidden&&!tone)return say('กรอกโทนการเล่าหรือเลือกจากตัวอย่าง')
   const postText=$('#post-text').value.trim()
   if(!postText)return say('กรอกแคปชันก่อน')
   if(!now&&(!$('#task-date').value||!/^([01][0-9]|2[0-3]):[0-5][0-9]$/.test($('#task-at').value)))return say('ระบุวันที่และเวลา 00:00 ถึง 23:59')
   if(now&&!window.confirm('โพสต์ไปยัง '+(current.config.accounts?.facebook||current.config.profile||current.config.name)+' ทันทีเมื่อคลิปพร้อม? หากต้องสร้างใหม่จะใช้เครดิตเสียงพากย์'))return
   b.disabled=true
   result=await request('action/taskSettings',{id:current.id,revision:current.revision,task:d.saveTask,postText,publishAfterResize:now,settings:{tone,template:row.text,motionName:row.name,cutStyle:document.querySelector('#task-cut').value,narration:document.querySelector('#task-narration').value,voice:document.querySelector('#task-voice').value},seconds:Number(document.querySelector('#task-seconds').value),at:now?undefined:Date.parse($('#task-date').value+'T'+$('#task-at').value+':00+07:00')/1000})
   if(now&&!result.tasks.find(t=>t.id===d.saveTask)?.editor){
     try{result=await request('action/postNow',{id:result.id,revision:result.revision,task:d.saveTask,create:true})}
     catch(error){workPopup.close();choose(result,4);say(error.message);return}
   }
 }
 if(d.postNow){
   const task=current.tasks.find(t=>t.id===d.postNow)
   const destination=current.config.accounts?.facebook||current.config.profile||current.config.name
   if(!window.confirm('โพสต์ “'+task.title+'” ไปยัง '+destination+' ตอนนี้?'))return
   b.disabled=true
   result=await request('action/postNow',{id:current.id,revision:current.revision,task:d.postNow})
 }
 if(result){workPopup.close();list=[result,...list.filter(c=>c.id!==result.id)];choose(result,4)}
 }catch(err){b.disabled=false;say(err.message)}
})



document.addEventListener('toggle',e=>{if(e.target.matches('details')&&!e.target.open)e.target.querySelectorAll('video,audio').forEach(v=>v.pause())},true)
