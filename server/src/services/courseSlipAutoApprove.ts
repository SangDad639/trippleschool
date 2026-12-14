// อนุมัติการซื้อคอร์สอัตโนมัติด้วยการตรวจสลิปกับ Thunder — opt-in ต่อคอร์ส (courses.auto_approve_slip · migration 080)
//
//   กติกาเดียวกับสมาชิก (routes/subscription.ts POST /v2/verify-and-approve):
//     - Thunder อ่านสลิปได้ และไม่ใช่สลิปซ้ำ (isDuplicate)
//     - บัญชีผู้รับตรงกับ PAYMENT_BANK_ACCOUNT (คั่นด้วย , ได้หลายบัญชี · เทียบเฉพาะเลขบัญชี)
//     - ยอดในสลิป ≥ ยอดที่ต้องจ่ายจริง (paid_amount หลังส่วนลดโค้ด · โปรแกรม content_type 'program' บวก VAT 7%)
//       — paid_amount เก็บราคาก่อน VAT เสมอ (ฐานค่าคอม) · โอนเกินไม่เป็นไร โอนขาดไม่ผ่าน
//     - สลิปอายุไม่เกิน 24 ชม.
//     - transRef ไม่เคยถูกใช้ (ตาราง verified_slips UNIQUE(trans_ref) — ใช้ร่วมกับสมาชิก สลิปใบเดียวใช้ได้ครั้งเดียวทั้งระบบ)
//   ผ่านครบ → course_enrollments เป็น approved ทันที (approved_by = NULL = ระบบอนุมัติ) แล้ว route เรียก
//   settleAffiliateOnApprove ตัวเดียวกับที่แอดมินกดอนุมัติ (routes/enrollments.ts) — ไม่มีโค้ดค่าคอมซ้ำที่นี่
//   ไม่ผ่านข้อไหน / Thunder ล่ม / DB ล้ม → คงเป็น pending ให้แอดมินตรวจตามเดิม (ไม่โยน error ออกไปให้ผู้ซื้อ)
//
//   decideCourseSlip เป็นฟังก์ชันบริสุทธิ์ · tryAutoApproveCourseSlip รับ db + ตัวตรวจสลิปผ่าน deps
//   → ทดสอบแบบ offline ได้ (routes/__tests__/mvstudio.test.ts)
import type { ThunderVerifyData } from '../utils/thunderApi.js';

/** ยอมให้คลาดได้ ฿0.01 (กันทศนิยม float) — เท่ากับ subscription.ts */
export const AMOUNT_TOLERANCE = 0.01;
/** สลิปเก่ากว่านี้ไม่อนุมัติอัตโนมัติ — เท่ากับ subscription.ts */
export const SLIP_MAX_AGE_MS = 24 * 60 * 60 * 1000;
/** กันเผาโควตา Thunder: ต่อบัญชี 10 ครั้ง / 10 นาที (เท่าสมาชิก) — เกินแล้วไม่ตรวจ แค่รอแอดมิน */
export const VERIFY_WINDOW_MS = 10 * 60 * 1000;
export const VERIFY_MAX_PER_WINDOW = 10;
/** VAT ที่บวกตอนจ่าย — เฉพาะสินค้าประเภทโปรแกรม (ราคาที่ตั้งไว้เป็นราคาก่อน VAT) · เท่ากับ src/lib/pricing.ts */
export const VAT_RATE = 7;

/** ราคานี้ต้องบวก VAT ตอนจ่ายไหม — โปรแกรม (content_type 'program') ใช่ · คอร์สเดิมไม่ใช่ */
export function chargesVat(course: { content_type?: string | null }): boolean {
  return course.content_type === 'program';
}

/** ยอดรวม VAT ปัดเป็นสตางค์ — 990 → 1059.3 */
export function withVat(amount: number, rate = VAT_RATE): number {
  return Math.round(amount * (100 + rate)) / 100;
}

export interface TxClient {
  query(text: string, values?: unknown[]): Promise<{ rows: any[]; rowCount?: number | null }>;
  release(): void;
}

/** pg.Pool เข้าได้ — ต้องใช้ transaction (จด transRef + อนุมัติ ต้องสำเร็จพร้อมกัน) */
export interface TxPool {
  connect(): Promise<TxClient>;
}

/** ผลตรวจจาก Thunder ที่ใช้ตัดสิน — ok:false = เรียก Thunder ไม่สำเร็จ (ล่ม/อ่านสลิปไม่ได้/ไม่ได้ตั้งค่า) */
export type SlipCheck =
  | { ok: true; data: Pick<ThunderVerifyData, 'isDuplicate' | 'matchedAccount' | 'amountInSlip'> & {
      rawSlip: { transRef: string; date: string };
    } }
  | { ok: false; code: string };

export type CourseSlipDecision =
  | { approve: true; transRef: string; amount: number }
  | { approve: false; reason: string };

/** บัญชีรับเงินที่ยอมรับ — PAYMENT_BANK_ACCOUNT ตัวเดียวกับสมาชิก (ค่าเริ่มต้นเหมือน subscription.ts) */
export function expectedReceiverAccounts(env: NodeJS.ProcessEnv = process.env): string[] {
  return (env.PAYMENT_BANK_ACCOUNT || '2313088165')
    .split(',')
    .map((a) => a.replace(/\D/g, ''))
    .filter(Boolean);
}

/** ควรลองตรวจอัตโนมัติไหม — คอร์สที่ไม่ได้ติ๊ก / คอร์สฟรี / ไม่มีสลิป / ยอด 0 = flow เดิม ไม่แตะ Thunder */
export function shouldTryAutoApprove(input: {
  autoApproveSlip: boolean | null | undefined;
  isFree: boolean | null | undefined;
  hasSlip: boolean;
  expectedAmount: number;
}): boolean {
  return (
    input.autoApproveSlip === true &&
    input.isFree !== true &&
    input.hasSlip &&
    Number.isFinite(input.expectedAmount) &&
    input.expectedAmount > 0
  );
}

/** ตัดสินจากผล Thunder — ฟังก์ชันบริสุทธิ์ (ยังไม่เช็ค transRef ซ้ำใน DB · ทำใน transaction ตอนอนุมัติ) */
export function decideCourseSlip(input: {
  expectedAmount: number;
  expectedAccounts: string[];
  check: SlipCheck;
  now: Date;
}): CourseSlipDecision {
  const { check } = input;
  if (!check.ok) return { approve: false, reason: `THUNDER_ERROR:${check.code}` };
  const data = check.data;
  if (data.isDuplicate) return { approve: false, reason: 'DUPLICATE_SLIP' };
  if (!data.matchedAccount) return { approve: false, reason: 'INVALID_ACCOUNT' };
  const matched = (data.matchedAccount.bankNumber || '').replace(/\D/g, '');
  if (!matched || !input.expectedAccounts.includes(matched)) return { approve: false, reason: 'INVALID_ACCOUNT' };
  const amount = Number(data.amountInSlip);
  if (!Number.isFinite(amount) || amount + AMOUNT_TOLERANCE < input.expectedAmount) {
    return { approve: false, reason: 'INVALID_AMOUNT' };
  }
  const slipAt = new Date(data.rawSlip?.date).getTime();
  if (!Number.isFinite(slipAt) || input.now.getTime() - slipAt > SLIP_MAX_AGE_MS) {
    return { approve: false, reason: 'EXPIRED_SLIP' };
  }
  const transRef = typeof data.rawSlip?.transRef === 'string' ? data.rawSlip.transRef.trim() : '';
  if (!transRef) return { approve: false, reason: 'NO_TRANS_REF' };
  return { approve: true, transRef, amount };
}

// ---- throttle (in-memory ต่อ process แบบเดียวกับ middleware/rateLimit.ts) ----------------------
const attempts = new Map<number, { count: number; resetAt: number }>();

/** true = ยังตรวจได้ (นับครั้งนี้แล้ว) · false = เกินโควตา → ข้าม Thunder ไปรอแอดมิน */
export function takeVerifySlot(userId: number, nowMs: number = Date.now()): boolean {
  const bucket = attempts.get(userId);
  if (!bucket || nowMs >= bucket.resetAt) {
    attempts.set(userId, { count: 1, resetAt: nowMs + VERIFY_WINDOW_MS });
    if (attempts.size > 5000) {
      for (const [k, b] of attempts) if (nowMs >= b.resetAt) attempts.delete(k);
    }
    return true;
  }
  if (bucket.count >= VERIFY_MAX_PER_WINDOW) return false;
  bucket.count++;
  return true;
}

/** ล้าง throttle — สำหรับเทสต์ */
export function resetVerifySlots(): void {
  attempts.clear();
}

export interface AutoApproveDeps {
  /** prod: utils/thunderApi verifySlipImage — โยน error เมื่อ Thunder ล้ม */
  verify: (image: Buffer, mimeType: string) => Promise<ThunderVerifyData>;
  now?: () => Date;
  expectedAccounts?: string[];
}

export interface PendingEnrollment {
  id: number;
  user_id: number;
  course_id: number;
  paid_amount: number | string | null;
}

export type AutoApproveResult =
  | { approved: true; enrollment: any }
  | { approved: false; reason: string };

/**
 * ลองอนุมัติ enrollment ที่เพิ่งเป็น pending — คืน approved:false (พร้อมเหตุผลไว้ log) ทุกกรณีที่ไม่ผ่าน
 * ไม่โยน error: ผู้ซื้อส่งสลิปสำเร็จแล้วเสมอ อย่างแย่สุดคือรอแอดมินเหมือนเดิม
 */
export async function tryAutoApproveCourseSlip(
  pool: TxPool,
  args: {
    enrollment: PendingEnrollment;
    course: { auto_approve_slip?: boolean | null; is_free?: boolean | null; content_type?: string | null };
    slip?: { buffer: Buffer; mimetype: string } | null;
  },
  deps: AutoApproveDeps
): Promise<AutoApproveResult> {
  const { enrollment, course, slip } = args;
  const paid = Number(enrollment.paid_amount);
  const expectedAmount = chargesVat(course) ? withVat(paid) : paid;
  if (!shouldTryAutoApprove({
    autoApproveSlip: course.auto_approve_slip,
    isFree: course.is_free,
    hasSlip: !!slip,
    expectedAmount,
  })) {
    return { approved: false, reason: 'NOT_ELIGIBLE' };
  }
  if (!takeVerifySlot(Number(enrollment.user_id))) return { approved: false, reason: 'RATE_LIMITED' };

  let check: SlipCheck;
  try {
    const data = await deps.verify(slip!.buffer, slip!.mimetype);
    check = { ok: true, data };
  } catch (error) {
    const code = (error as { code?: unknown })?.code;
    check = { ok: false, code: typeof code === 'string' ? code : 'UNKNOWN' };
  }
  const decision = decideCourseSlip({
    expectedAmount,
    expectedAccounts: deps.expectedAccounts ?? expectedReceiverAccounts(),
    check,
    now: deps.now ? deps.now() : new Date(),
  });
  if (!decision.approve) return { approved: false, reason: decision.reason };

  let client: TxClient | null = null;
  try {
    client = await pool.connect();
    await client.query('BEGIN');
    // จด transRef ก่อน (UNIQUE) — สลิปที่เคยใช้ (สมาชิก/คอร์สอื่น/ส่งซ้อนกัน 2 ครั้ง) ชน 23505 แล้วถอยทั้งหมด
    try {
      await client.query(
        `INSERT INTO verified_slips (trans_ref, user_id, plan_slug, amount, source)
         VALUES ($1, $2, $3, $4, 'course')`,
        [decision.transRef, enrollment.user_id, `course_${enrollment.course_id}`, decision.amount]
      );
    } catch (error) {
      await client.query('ROLLBACK');
      if ((error as { code?: string })?.code === '23505') return { approved: false, reason: 'DUPLICATE_SLIP' };
      throw error;
    }
    // เฉพาะแถวที่ยัง pending — แอดมินอนุมัติ/ปฏิเสธไปก่อนแล้วไม่ทับ
    const updated = await client.query(
      `UPDATE course_enrollments
          SET status = 'approved', approved_by = NULL, approved_at = CURRENT_TIMESTAMP,
              rejection_reason = NULL, updated_at = CURRENT_TIMESTAMP
        WHERE id = $1 AND status = 'pending'
        RETURNING *`,
      [enrollment.id]
    );
    if (updated.rows.length === 0) {
      await client.query('ROLLBACK');
      return { approved: false, reason: 'NOT_PENDING' };
    }
    await client.query('COMMIT');
    return { approved: true, enrollment: updated.rows[0] };
  } catch (error) {
    if (client) {
      try { await client.query('ROLLBACK'); } catch { /* ถอยไม่ได้ก็ปล่อย — แถวยัง pending */ }
    }
    console.error(`[CourseAutoApprove] enrollment=${enrollment.id} DB error — คงเป็น pending:`, error);
    return { approved: false, reason: 'DB_ERROR' };
  } finally {
    client?.release();
  }
}
