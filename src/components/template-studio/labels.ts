import type { StudioSubmission } from '@/lib/api';

export const STATUS: Record<StudioSubmission['status'], { label: string; tone: string }> = {
  draft: { label: 'ร่าง', tone: 'border-border bg-muted text-muted-foreground' },
  wait: { label: 'ยังไม่ขึ้น', tone: 'border-[#FFB300]/50 bg-[#FFB300]/15 text-[#FFB300]' },
  fix: { label: 'ยังไม่ขึ้น', tone: 'border-red-500/50 bg-red-500/15 text-red-400' },
  live: { label: 'ลูกค้าใช้อยู่', tone: 'border-emerald-500/50 bg-emerald-500/15 text-emerald-400' },
};

export const KIND_LABEL = { single: 'ภาพเดี่ยว', album: 'ชุด 4 ภาพ', video: 'วิดีโอ' } as const;

/** ลำดับภาพในชุด 4 ภาพ ตรงกับช่องในภาพที่ต่อ และฉากที่โปรแกรมสร้าง */
export const ALBUM_SLOTS = [
  { title: 'ภาพปก', hint: 'ภาพหลักของโพสต์ ใช้ส่วนบนของภาพนี้เป็นแบบ' },
  { title: 'ภาพใกล้', hint: 'ซูมเห็นรายละเอียดสินค้า' },
  { title: 'กำลังใช้', hint: 'คนกำลังใช้สินค้าจริง' },
  { title: 'ภาพกว้าง', hint: 'เห็นสินค้าในฉากทั้งหมด' },
];

/** ตรงกับ DEFAULT_SCENES / DEFAULT_CAPTION ใน server/src/services/templateCatalog/studio.ts */
export const DEFAULT_SCENES = [
  'Macro detail of a visible feature or texture of the product.',
  'Realistic use of the product in context, from a different angle than a front view.',
  'Wide lifestyle shot showing the same product within the whole setting.',
];
export const DEFAULT_CAPTION = 'เปิดด้วยประโยชน์ที่เห็นภาพง่ายหนึ่งข้อ ตามด้วยข้อมูลจริงของสินค้า แล้วชวนดูรายละเอียด';

export const LIMITS = { name: 80, imagePrompt: 2000, scene: 600, captionGuide: 600, note: 500 };

export function errorText(err: unknown) {
  const e = err as { message?: string; status?: number };
  if (e?.status === 409) return e.message || 'งานนี้ถูกแก้จากที่อื่นแล้ว เปิดดูใหม่ก่อน';
  return e?.message && !/^HTTP \d+$/.test(e.message) ? e.message : 'ทำไม่สำเร็จ ลองใหม่อีกครั้ง';
}
