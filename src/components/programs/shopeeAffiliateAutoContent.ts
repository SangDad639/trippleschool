// ข้อความและตัวอย่างของหน้า /programs/shopee-affiliate-auto
// เขียนเฉพาะสิ่งที่โปรแกรมทำได้จริง (programs/shopee-affiliate-auto) ห้ามใส่ราคา รีวิว หรือตัวเลขรายได้
// ภาพเดียวกับ preview ใน catalog.json ของโปรแกรม ใช้ไฟล์ที่มีอยู่ใน public ร่วมกัน
export const previewImage = (id: string) => `/programs/affiliate-link-post/templates/${id}.jpg`;

export const samples = [
  { image: 'c0aee3000030', product: 'เครื่องพ่นไอน้ำ', channel: 'Shopee Video', seconds: 10,
    line: 'อยากได้ไฟหัวเตียงที่มีไอน้ำลอยเบา ๆ ลองดูรุ่นนี้ค่ะ เปิดไฟแล้วแสงนวลกำลังดี', link: 'ปักตะกร้าสินค้า' },
  { image: 'c0aee1000004', product: 'เหยือกเป็ด', channel: 'Facebook Reels', seconds: 20,
    line: 'เหยือกทรงเป็ดใบนี้ รินน้ำออกจากปากเป็ดได้เลย วางบนโต๊ะอาหารแล้วใครเห็นก็ต้องยิ้ม', link: 'ลิงก์ในคอมเมนต์แรก' },
  { image: 'c0aee3000090', product: 'แก้วดอกไม้', channel: 'YouTube Shorts', seconds: 30,
    line: 'แก้วกาแฟทรงดอกไม้ใบนี้มาพร้อมจานรองรูปใบไม้ แค่วางคู่กันก็เหมือนมีดอกไม้บนโต๊ะ', link: 'ลิงก์ในคำอธิบาย' },
] as const;

export const MAX_CLIPS_PER_DAY = 30;

export interface SampleProduct { name: string; price: number; rate: number; rating: number; inStock: boolean }
export const sampleProducts: readonly SampleProduct[] = [
  { name: 'โคมไฟตั้งโต๊ะ', price: 259, rate: 12, rating: 4.9, inStock: true },
  { name: 'ชั้นวางหนังสือไม้', price: 690, rate: 8, rating: 4.8, inStock: true },
  { name: 'แก้วเก็บความเย็น', price: 189, rate: 15, rating: 4.3, inStock: true },
  { name: 'กล่องจัดสายไฟ', price: 129, rate: 10, rating: 4.7, inStock: false },
  { name: 'ที่คั่นหนังสือโลหะ', price: 59, rate: 4, rating: 4.9, inStock: true },
];
export interface SampleRules { rate: number; rating: number; inStockOnly: boolean }

/** เหตุผลที่ตัวอย่างไม่ผ่านกฎ — ว่าง = ผ่าน */
export function rejectReason(product: SampleProduct, rules: SampleRules): string {
  if (product.rate < rules.rate) return `ค่าคอม ${product.rate}%`;
  if (product.rating < rules.rating) return `คะแนน ${product.rating}`;
  if (rules.inStockOnly && !product.inStock) return 'ของหมด';
  return '';
}

/** แนวคลิปที่มากับโปรแกรม (catalog.json + CLIP_STYLES ใน creative_plan.py) */
export const clipStyles = [
  { image: 'c0aee3000020', name: 'ใช้งานจริง', scene: 'บ้านหรือที่ทำงาน แสงธรรมชาติ', presenter: 'คนกำลังใช้สินค้าและเล่าให้กล้องฟัง' },
  { image: 'c0aee1000004', name: 'ถือสินค้า', scene: 'มุมห้องเรียบร้อย ฉากหลังเบลอ', presenter: 'ถือสินค้าใกล้กล้องแล้วพูดกับกล้องตรง ๆ' },
  { image: 'c0aee3000030', name: 'เดโมสินค้า', scene: 'โต๊ะทำงานสว่าง เห็นสินค้าชัด', presenter: 'มือสาธิตทีละขั้น มีเสียงบรรยาย' },
  { image: 'c0aee3000090', name: 'รีวิวตัดไว', scene: 'ถ่ายเซลฟีในห้องตัวเอง', presenter: 'เล่าเร็ว ๆ แบบเพื่อนบอกเพื่อน' },
  { image: 'c0aee3000060', name: 'พิธีกรหน้าร้าน', scene: 'หน้าร้านหรือโชว์รูม', presenter: 'พิธีกรแนะนำสินค้า' },
  { image: 'c0aee3000050', name: 'มินิมอล', scene: 'ฉากสีเรียบ สินค้าอยู่กลางภาพ', presenter: 'ไม่มีคนในภาพ ใช้เสียงบรรยาย' },
  { image: 'c0aee3000070', name: 'โกดัง', scene: 'โกดังกับกล่องพัสดุเรียงเป็นแถว', presenter: 'คนขายหยิบสินค้าจากชั้นมาแนะนำ' },
  { image: 'c0aee3000080', name: 'คัดของน่าซื้อ', scene: 'โต๊ะที่วางของหลายชิ้น', presenter: 'หยิบชิ้นนี้ขึ้นมาเล่าว่าน่าใช้ตรงไหน' },
] as const;

export const destinations = [
  { name: 'Facebook Reels', how: 'ลงเพจที่คุณดูแล', link: 'เลือกวางลิงก์ในคำอธิบายหรือคอมเมนต์แรก' },
  { name: 'YouTube Shorts', how: 'ลงช่องที่คุณเลือก', link: 'วางลิงก์ให้ได้ แต่ลิงก์ใน Shorts กดไม่ได้ คนดูต้องคัดลอกไปเปิดเอง' },
  { name: 'Shopee Video', how: 'ลงผ่านแอป Shopee ในมือถือ Android ของคุณ', link: 'ปักสินค้าชิ้นนั้นไว้กับคลิป' },
] as const;

export const trialModes = [
  { name: 'ดูสินค้าและลิงก์', result: 'ได้รายการสินค้าที่ผ่านกฎและลิงก์ Affiliate ยังไม่สร้างคลิป' },
  { name: 'ทดลองทำคลิป', result: 'ได้คลิปกับแคปชันมาเปิดดู ยังไม่โพสต์' },
  { name: 'เริ่มตามตาราง', result: 'ทำคลิปและโพสต์ตามเวลาที่ตั้งไว้' },
] as const;

export const requirements = [
  'คอมพิวเตอร์ Windows ที่มี Google Chrome และเปิดทิ้งไว้ระหว่างทำงาน',
  'Codex CLI ที่เข้าสู่ระบบแล้ว ใช้คัดสินค้าให้ตรงคำค้นและเขียนบท',
  'บัญชี Shopee Affiliate และบัญชี Meta AI ของคุณ',
  'บัญชี Facebook ที่ดูแลเพจ หรือช่อง YouTube ตามที่จะลง',
  'มือถือ Android กับสาย USB เฉพาะคนที่จะลง Shopee Video',
] as const;

export const faq = [
  ['ซื้อแล้วติดตั้งและเข้าโปรแกรมอย่างไร', 'ลงชื่อเข้าใช้ Triple School ด้วยบัญชีที่ซื้อหรือมีสมาชิกรายปี ดาวน์โหลดไฟล์ .exe สำหรับ Windows แล้วเปิดเพื่อติดตั้ง ใช้บัญชีเดิมเข้าผ่านอีเมลหรือ Google ในโปรแกรม หากเพิ่งชำระเงินให้กดตรวจสิทธิ์อีกครั้ง'],
  ['ไม่มีมือถือ Android ใช้ได้ไหม', 'ใช้ได้ถ้าลงแค่ Facebook Reels กับ YouTube Shorts มือถือ Android จำเป็นเฉพาะ Shopee Video เพราะโปรแกรมลงคลิปผ่านแอป Shopee ในเครื่องของคุณ'],
  ['คลิปทำขึ้นมาจากอะไร', 'โปรแกรมเขียนบทจากข้อมูลสินค้า แล้วสร้างคลิปแนวตั้งด้วยบัญชี Meta AI ของคุณ จำนวนคลิปที่ทำได้จึงขึ้นกับโควตาของบัญชีนั้น ภาพจาก AI อาจไม่ตรงกับสินค้าจริงทุกจุด ควรเปิดดูก่อนโพสต์'],
  ['ปิดคอมแล้วยังโพสต์ตามเวลาไหม', 'ไม่โพสต์ โปรแกรมทำงานบนเครื่องของคุณ ต้องเปิดเครื่องและเปิดโปรแกรมไว้ตามเวลาที่ตั้ง'],
  ['ใช้แล้วจะได้ค่าคอมเท่าไร', 'เราไม่รับประกันยอดวิว ยอดขาย หรือค่าคอม โปรแกรมช่วยหาสินค้า ทำคลิป และโพสต์ ผลที่ได้ขึ้นกับสินค้า ช่องทาง และเงื่อนไขของแต่ละแพลตฟอร์ม'],
] as const;
/** แสดงเฉพาะตอน comingSoon */
export const notOnSaleFaq = ['เปิดขายเมื่อไร', 'ยังไม่มีกำหนดวัน เมื่อเปิดแล้วจะซื้อและดาวน์โหลดได้จากหน้านี้ สมาชิกรายปีใช้ได้เมื่อเปิดตัวโดยไม่ต้องซื้อเพิ่ม'] as const;
