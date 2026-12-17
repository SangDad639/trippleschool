// เนื้อหาหน้าขาย MV Studio (/programs/mv-studio) — แก้ข้อความที่นี่ที่เดียว ราคาไม่อยู่ที่นี่ (มาจาก GET /api/mvstudio/product)
// โครง: ปัญหา → ขยี้ → ทางแก้ (skill thai-ads-script) · ความจริงสินค้า = D:\Github\Ads\mv-studio\ledger.md
// · insight + ลิงก์ = D:\Github\Ads\mv-studio\insights.md · ห้าม: ลิปซิงก์, 9:16, 1080p, ซับไทย, "อัตโนมัติ 100%",
//   "ฟรี" ลอยๆ, สิทธิ์เชิงพาณิชย์ของเพลง · ค่าใช้จ่ายบอกแค่ "เริ่มต้นราว 150 บาท/MV" ไม่แจกแจง

export const MVS = {
  orange: '#ff9a1f',
  hero: '/programs/mv-studio-hero.jpg',
  demoVideo: '/programs/mv-studio-demo.mp4',
  demoPoster: '/programs/mv-studio-demo-poster.jpg',
  kpopVideo: '/programs/mv-studio-kpop.mp4',
  kpopPoster: '/programs/mv-studio-kpop-poster.jpg',
  finalBg: '/programs/mv-studio-frame5.jpg',
};

export const HERO = {
  eyebrow: 'MV Studio · โปรแกรมทำ MV ด้วย AI',
  title: 'โปรแกรมทำ MV ด้วย AI',
  titleAccent: 'เหมือนมีผู้กำกับระดับโลก เป็นผู้ช่วย',
  sub: 'ใส่ MV ต้นแบบที่ชอบ → AI วางเรื่อง มุมกล้อง แสงให้ทั้งเพลง → คุณกดผ่านทีละขั้น ได้ MV ตัดต่อ ใส่ซับเสร็จ',
  facts: ['Windows และ Mac', 'ค่า AI (เพลง ภาพ วิดีโอ) เริ่มต้นราว 150 บาท/MV*', 'ใส่ MV ต้นแบบได้ในตัวเต็ม'],
};

/** จุดเด่นบนหัว — "ไม่ถึง 10 คลิก" เจ้าของสั่งใส่เป็นคำเปรียบ (นับจริง ≈ 11 ครั้ง) */
export const CLICK_LINE = 'กดไม่ถึง 10 คลิก ได้ MV เต็มเพลง';
export const HIGHLIGHTS = ['ไม่ต้องตัดต่อเองสักคลิป', 'งานแบบ MV ศิลปินระดับโลก'];

/** ปัญหา — insight ของเจ้าของเอง (คนทำ MV ด้วย AI) · หัวสั้น บรรทัดเดียว */
export const PROBLEMS_TITLE = 'ทำ MV ด้วย AI เอง ทำไมออกมาดูสมัครเล่น?';
export const PROBLEMS = [
  { title: 'มุมกล้องจืด', text: 'ทุกช็อตหน้าตรง ระยะเดิม ดูแล้วไม่มีอารมณ์' },
  { title: 'แสงแบน', text: 'ภาพสว่างเท่ากันหมด ไม่มีมิติแบบหนัง' },
  { title: 'กล้องนิ่ง หรือขยับมั่ว', text: 'ไม่รู้ว่าช็อตไหนควรเคลื่อนกล้องแบบไหน' },
  { title: 'เรื่องไม่ปะติดปะต่อ', text: 'ต่อคลิปแล้วไม่เป็นเรื่อง หน้านักแสดงยังเปลี่ยนไปมา' },
  { title: 'ต้องตัดต่อเอง ทั้งหมด', text: 'นั่งเรียงคลิปให้ลงเพลง ใส่ซับเองทีละบรรทัด' },
];

/** ขยี้ — แถบเดียว จบที่คำตอบ (ตัวเลขจ้างงานจากประกาศจ้างงานจริง · insights.md แถว G) */
export const OLD_WAYS: { label: string; value: string; note: string; answer?: boolean }[] = [
  { label: 'จ้างทำ MV', value: '10,000–18,000 บาท', note: 'รอ 1–2 สัปดาห์' },
  { label: 'ทำเอง', value: 'ใช้ถึง 6 โปรแกรม', note: 'แล้วยังออกมาไม่สวย' },
  { label: 'MV Studio', value: 'โปรแกรมเดียว', note: 'ค่า AI เริ่มต้นราว 150 บาท/MV*', answer: true },
];
export const OLD_WAYS_SOURCE = 'ราคาและระยะเวลาจ้างทำ MV: ตัวอย่างจากประกาศจ้างงาน';

/** ทางแก้ — "ผู้กำกับ AI ของคุณ" · full = ฟีเจอร์ตัวเต็ม (ยึด ledger: แกะ MV ต้นแบบ/มุมกล้อง/เกรดสี = ตัวเต็ม) */
export const SOLUTION_HEAD = {
  eyebrow: 'ผู้กำกับ AI ของคุณ',
  title: 'เหมือนมีผู้กำกับและทีมกองถ่ายระดับโลกมาเป็นผู้ช่วย',
};
export const SOLUTIONS: { title: string; text: string; full?: boolean }[] = [
  { title: 'ใส่ MV ต้นแบบที่ชอบ', text: 'ใช้เป็นแนวทางสไตล์ — MV ของคุณเป็นงานใหม่ทั้งเรื่อง', full: true },
  { title: 'AI แกะเรื่อง มุมกล้อง แสง การเคลื่อนกล้อง', text: 'แล้ววางให้ทั้งเพลงแบบมืออาชีพ ไม่ต้องคิดมุมกล้องเอง', full: true },
  { title: 'กำหนดตัวละครของคุณ แล้วกดผ่านทีละขั้น', text: 'ใช้หน้านักแสดงชุดเดียวกันทุกคลิป · AI ถามก่อนใช้เกินงบ' },
  { title: 'ได้ MV เต็มเพลง', text: 'ตัดต่อ ใส่ซับ (อังกฤษ) ให้เสร็จ ไม่ต้องตัดต่อเอง · ตัวเต็มเกรดสีโทนหนัง' },
];
export const SOLUTION_NOTE = 'ลองฟรีก่อน: ตัวฟรีให้ AI แต่งเพลง วางเรื่อง และทำ MV พร้อมซับได้เลย';

export const KPOP_CAPTION = 'ใหม่ล่าสุด · MV เพลงเกาหลี 3 นาที ทำด้วย MV Studio ตัวเต็ม ใช้ MV ต้นแบบเป็นแนวทางสไตล์ · เพลง นักเต้น ฉาก สร้างด้วย AI ทั้งหมด';
/** คลิปสอนใช้บน YouTube (ช่อง Triple Next) */
export const TUTORIALS = [
  { id: 'T6RVdE5jNVE', title: 'สอนใช้ MV Studio ทีละขั้น · เพลงก็แต่งให้ MV ก็ทำให้' },
  { id: 'muZYH9jtgC8', title: 'ทำ MV เพลงลูกทุ่ง ทีละขั้น · ไม่ต้องตัดต่อ' },
];
export const DEMO_CAPTION = 'MV เต็มเพลง 3 นาที ทำด้วยขั้นตอนเดียวกับตัวเต็ม ก่อนจะมีหน้าโปรแกรม · เพลง นักแสดง ฉาก สร้างด้วย AI ทั้งหมด ไม่มีการถ่ายจริง';

export const GALLERY = [1, 2, 3, 4, 5, 6].map((n) => ({
  src: `/programs/mv-studio-frame${n}.jpg`,
  alt: `ภาพจาก MV ที่ทำด้วย MV Studio (${n})`,
}));

export const STEPS = [
  { title: 'เลือกแนว เล่าเรื่องเพลง', text: 'AI แต่งเพลงมาหลายเวอร์ชัน ฟังแล้วเลือก', img: '/programs/mv-studio-song.png' },
  { title: 'ได้นักแสดงกับฉาก', text: 'ใส่รูปหน้าเอง หรือให้ AI ออกแบบ', img: '/programs/mv-studio-style.png' },
  { title: 'ได้ MV พร้อมซับ', text: 'เลือกตรวจทีละท่อนได้', img: '/programs/mv-studio-result.jpg' },
];

/** ตารางเทียบ: true มี · false ไม่มี · ข้อความ = มีแบบนี้ (ยึด ledger — ไม่มีลิปซิงก์) */
export const COMPARE: { label: string; free: boolean | string; full: boolean | string }[] = [
  { label: 'AI แต่งเพลงใหม่', free: true, full: true },
  { label: 'ใช้หน้านักแสดงชุดเดียวกันทุกคลิป', free: true, full: true },
  { label: 'ซับเนื้อเพลง (อังกฤษ)', free: true, full: true },
  { label: 'การตัดต่อ', free: '1 ช็อตต่อบรรทัดเพลง', full: 'ตัดช็อตลงจังหวะกลอง' },
  { label: 'ฉาก', free: '1 ภาพต่อฉาก', full: '4 มุม ต่อเนื่องกัน' },
  { label: 'สั่งมุมกล้อง เลนส์ แสง ทีละช็อต', free: false, full: true },
  { label: 'ใช้เพลงของคุณเอง', free: false, full: true },
  { label: 'แต่งเพลงใหม่แนวคล้ายเพลงต้นแบบ', free: false, full: true },
  { label: 'แกะ MV ต้นแบบทีละช็อต', free: false, full: true },
  { label: 'ของประกอบฉากใช้รูปต้นแบบชุดเดียวกันทุกคลิป', free: false, full: true },
  { label: 'เกรดสีโทนหนัง', free: false, full: true },
];

export const FREE_PLAN = ['AI แต่งเพลงใหม่', 'ใช้หน้านักแสดงชุดเดียวกันทุกคลิป', 'ซับเนื้อเพลง (อังกฤษ)'];
export const FULL_PLAN = ['ทุกอย่างในตัวฟรี', 'ใช้เพลงของคุณเอง', 'ตัดลงจังหวะ + สั่งมุมกล้องทีละช็อต', 'ฉาก 4 มุม + เกรดสีโทนหนัง', 'อัปเดตเวอร์ชันใหม่ฟรี'];
export const YEARLY_PLAN = ['ได้ตัวเต็มรวมอยู่แล้ว', 'พร้อมทุกคอร์สใน Triple School'];

/** นอกจากค่าโปรแกรม — บอกสั้นๆ ติดราคา (ผู้ใช้สั่ง: ไม่แจกแจง) */
export const RUNNING_COSTS = [
  'ค่า AI (เพลง ภาพ วิดีโอ) เริ่มต้นราว 150 บาท/MV* — จ่ายตรง เราไม่บวกเพิ่ม',
  'ใช้คู่กับ AI ผู้ช่วยที่ติดตั้งในเครื่องคุณ เช่น Claude, ChatGPT (Codex), Gemini, Copilot',
];


export const REQUIREMENTS = [
  'คอม Windows 10/11 หรือ Mac + อินเทอร์เน็ต',
  'AI ผู้ช่วยที่ติดตั้งในเครื่อง เช่น Claude Code, Codex (ChatGPT), Antigravity (Gemini) หรือ Copilot',
  'บัญชี KIE.ai + เติมเครดิตค่า AI',
  'บัญชี Triple School (สมัครฟรี)',
];

export const FAQ: { q: string; a: string }[] = [
  { q: 'มีค่าใช้จ่ายอะไรบ้าง?', a: 'ค่า AI (เพลง ภาพ วิดีโอ) เริ่มต้นราว 150 บาท/MV ส่วนโปรแกรมใช้ตัวฟรี หรือปลดล็อกตัวเต็มครั้งเดียว' },
  { q: 'ต้องเขียนโค้ดไหม?', a: 'ไม่ต้อง แค่กดเลือกบนหน้าจอ AI ทำที่เหลือให้' },
  { q: 'คอมต้องแรงไหม?', a: 'ไม่ต้อง AI สร้างให้ทางออนไลน์ ไม่ต้องใช้เครื่องแรง' },
  { q: 'ใช้ AI ตัวไหน?', a: 'AI ผู้ช่วยที่ติดตั้งในเครื่องคุณ เช่น Claude Code, Codex (ChatGPT), Antigravity (Gemini) หรือ Copilot' },
  { q: 'ใช้ Mac ได้ไหม?', a: 'ได้ ใช้ได้ทั้ง Windows 10/11 และ macOS' },
  { q: 'ทำเพลงไทยได้ไหม?', a: 'ได้ แต่งเนื้อไทย อังกฤษ หรือญี่ปุ่นได้ (ซับตอนนี้เป็นภาษาอังกฤษ)' },
  { q: 'ใช้เพลงของตัวเองได้ไหม?', a: 'ได้ในตัวเต็ม ส่วนตัวฟรีใช้เพลงที่ AI แต่งให้' },
  { q: 'ผลไม่ถูกใจทำยังไง?', a: 'ตั้งให้หยุดตรวจก่อนได้ ไม่ชอบส่วนไหนสั่งทำใหม่เฉพาะส่วนนั้น' },
  { q: 'สมาชิก Triple School ได้ตัวเต็มไหม?', a: 'สมาชิกรายปีได้เลย รายเดือนยังไม่รวม' },
  { q: 'เอาไปหารายได้ได้ไหม?', a: 'ขึ้นกับเงื่อนไขของผู้ให้บริการ AI แต่ละราย (เช่น Suno) ควรเช็กก่อนนำไปหารายได้' },
];

export const FINAL = {
  title: 'เพลงที่คุณตั้งใจทำ ควรมี MV ที่กล้าโพสต์',
  sub: 'เริ่มจากตัวฟรีวันนี้ ถูกใจแล้วค่อยปลดล็อกตัวเต็ม',
};

export const DISCLAIMER =
  '*เริ่มต้นคิดจาก MV 1 นาที 480P รวมเพลง ภาพ และวิดีโอ · ผลลัพธ์ขึ้นกับเพลงและ AI ที่ใช้ · Claude, ChatGPT/Codex, Gemini/Antigravity, Copilot, Suno และ KIE.ai เป็นเครื่องหมายการค้าของเจ้าของแต่ละราย — MV Studio ไม่มีความเกี่ยวข้องหรือได้รับการรับรองจากบริษัทเหล่านี้';
