// แอดมินเปิดสิทธิ์คอร์ส / Tip / โปรแกรมที่ขายแยก ให้ลูกค้าทีละรายการ
//   (/admin ▸ Users ▸ ⋮ ▸ อนุมัติคอร์ส / โปรแกรม → routes/enrollments.ts /admin/users/:userId/products)
//
//   ทุกครั้งที่อนุมัติ = ยอดขาย (source 'purchase') เพราะลูกค้าจ่ายมาแล้วนอกเว็บ จึงไม่ต้องมีสลิป
//     - ลูกค้าเคยส่งคำสั่งซื้อไว้ (รอตรวจ/ถูกปฏิเสธ/ถูกเพิกถอน) → ใช้ยอดและโค้ดของคำสั่งซื้อนั้น (ราคาหลังส่วนลดที่บอกลูกค้าไป)
//     - ไม่เคย → ราคาปัจจุบัน
//     - ดูได้เพราะเป็นสมาชิก (source 'subscription') → เปลี่ยนเป็นสิทธิ์ซื้อถาวร
//     - ซื้อแล้ว → ข้าม ไม่บันทึกยอดซ้ำ (กดซ้ำ / แอดมินสองคนกดพร้อมกัน / FE ยิงซ้ำตอนเน็ตหลุด)
//   paid_amount เก็บราคาก่อน VAT เหมือนตอนลูกค้าซื้อเอง (ฐานค่าคอม) · โปรแกรมจ่ายจริงรวม VAT
//     → จดยอดรวมลง program_sale_receipts ด้วย ไม่งั้นรายงานรายได้ขึ้น "ยังไม่ทราบยอด"
//
//   ไฟล์นี้ไม่แตะ db.ts ตอน import (รับ db/pool จากคนเรียก) → ทดสอบแบบ offline ได้
import { chargesVat, withVat, type TxPool } from './courseSlipAutoApprove.js';
import type { Db } from './desktopAppAccess.js';
import { COMING_SOON_PROGRAMS } from './mvstudioAccess.js';
import { isProgramRow } from './programProducts.js';

/** กันยิงชุดใหญ่เกินใน transaction เดียว — มากกว่าจำนวนรายการที่เปิดขายทั้งเว็บ */
export const MAX_PRODUCTS_PER_APPROVAL = 200;
const PG_INT_MAX = 2_147_483_647;

/** ราคาขายปัจจุบัน + เงื่อนไข "เปิดขายอยู่" — ตรงกับตอนลูกค้าซื้อเอง (POST /:courseId/enroll) */
const PRICE_SQL = 'COALESCE(c.discount_price, c.price)';
const SELLABLE_SQL = `c.is_active = true AND c.is_free = false AND ${PRICE_SQL} > 0
  AND c.slug <> ALL('{${COMING_SOON_PROGRAMS.join(',')}}'::text[])`;

/**
 * owned = ซื้อแล้ว · member = ดูได้จากสมาชิก (อนุมัติเพื่อเปลี่ยนเป็นสิทธิ์ถาวรได้) ·
 * pending = ส่งคำสั่งซื้อไว้รอตรวจ · rejected = เคยถูกปฏิเสธ/เพิกถอน · none = ยังไม่มีอะไร
 */
export type ProductState = 'owned' | 'member' | 'pending' | 'rejected' | 'none';

export interface ApprovableProduct {
  id: number;
  name: string;
  content_type: string;
  state: ProductState;
  /** ยอดขายที่จะบันทึกถ้าอนุมัติตอนนี้ (โปรแกรมรวม VAT แล้ว) */
  amount: number;
  slip_url: string | null;
  /** โค้ดส่วนลดในคำสั่งซื้อ และเจ้าของ: อีเมลคนแนะนำที่จะได้ค่าคอม หรือชื่อโค้ดของแอดมิน (ไม่มีค่าคอม) */
  refcode: string | null;
  code_owner: string | null;
}

export type ApproveProductsResult =
  | { ok: false; reason: 'USER_NOT_FOUND' | 'NOT_SELLABLE' }
  | { ok: true; approved: Array<{ name: string; amount: number; enrollment: any }>; skipped: number[] };

export function isDbId(value: unknown): value is number {
  return Number.isInteger(value) && (value as number) > 0 && (value as number) <= PG_INT_MAX;
}

/** course_ids จาก body — ผิดรูปแบบ/ว่าง/เกินเพดาน = null · ตัดตัวซ้ำ */
export function parseCourseIds(raw: unknown): number[] | null {
  if (!Array.isArray(raw) || raw.length === 0 || raw.length > MAX_PRODUCTS_PER_APPROVAL) return null;
  return raw.every(isDbId) ? [...new Set(raw)] : null;
}

/** ยอดที่ลูกค้าจ่ายจริงจากราคาก่อน VAT */
const payable = (product: { content_type?: string | null }, amount: number) =>
  chargesVat(product) ? withVat(amount) : amount;

function productState(row: { status: string | null; source: string | null; content_type: string }): ProductState {
  if (row.status === 'pending' || row.status === 'rejected') return row.status;
  if (row.status !== 'approved') return 'none';
  if (row.source !== 'subscription') return 'owned';
  // โปรแกรมไม่นับแถวที่สร้างให้สมาชิกอัตโนมัติ (services/mvstudioAccess.ts hasPurchasedMvStudio)
  return isProgramRow(row) ? 'none' : 'member';
}

/** ทุกรายการที่เปิดขาย พร้อมสถานะของลูกค้าคนนี้และยอดที่จะบันทึก */
export async function listApprovableProducts(db: Db, userId: number): Promise<ApprovableProduct[]> {
  const { rows } = await db.query(
    `SELECT c.id, c.name, c.content_type, ${PRICE_SQL} AS price,
            e.status, e.source, e.paid_amount, e.slip_url, r.amount AS receipt_amount, e.refcode,
            CASE WHEN e.admin_code_id IS NULL THEN ru.email ELSE COALESCE(NULLIF(ac.label, ''), 'โค้ดแอดมิน') END AS code_owner
       FROM courses c
       LEFT JOIN course_enrollments e ON e.course_id = c.id AND e.user_id = $1
       LEFT JOIN program_sale_receipts r ON r.enrollment_id = e.id AND r.slip_url = COALESCE(e.slip_url, '')
       LEFT JOIN users ru ON ru.id = e.referrer_user_id
       LEFT JOIN admin_codes ac ON ac.id = e.admin_code_id
      WHERE ${SELLABLE_SQL}
      ORDER BY c.display_order, c.created_at DESC`,
    [userId]
  );
  return rows.map((row) => ({
    id: Number(row.id),
    name: row.name,
    content_type: row.content_type,
    state: productState(row),
    amount: Number(row.receipt_amount) || payable(row, Number(row.paid_amount) || Number(row.price)),
    slip_url: row.slip_url,
    refcode: row.refcode,
    code_owner: row.code_owner,
  }));
}

/** อนุมัติทั้งชุดใน transaction เดียว — มีรายการที่ไม่ได้เปิดขายปนมา = ไม่เขียนอะไรเลย · ค่าคอมเป็นหน้าที่ของ route */
export async function approveProducts(
  pool: TxPool,
  { userId, courseIds, adminId }: { userId: number; courseIds: number[]; adminId: number }
): Promise<ApproveProductsResult> {
  const client = await pool.connect();
  try {
    await client.query('BEGIN');
    const user = await client.query('SELECT id FROM users WHERE id = $1', [userId]);
    // เรียงตาม id: แอดมินสองคนอนุมัติชุดที่ทับกันพร้อมกันจะล็อกแถวลำดับเดียวกัน ไม่ deadlock
    const products = await client.query(
      `SELECT c.id, c.name, c.content_type, ${PRICE_SQL} AS price
         FROM courses c WHERE c.id = ANY($1) AND ${SELLABLE_SQL} ORDER BY c.id`,
      [courseIds]
    );
    const reason = user.rows.length === 0 ? 'USER_NOT_FOUND' as const
      : products.rows.length !== courseIds.length ? 'NOT_SELLABLE' as const : null;
    if (reason) {
      await client.query('ROLLBACK');
      return { ok: false, reason };
    }

    const approved: Array<{ name: string; amount: number; enrollment: any }> = [];
    const skipped: number[] = [];
    for (const product of products.rows) {
      const upsert = await client.query(
        `INSERT INTO course_enrollments (user_id, course_id, status, source, paid_amount, approved_by, approved_at)
         VALUES ($1, $2, 'approved', 'purchase', $3, $4, CURRENT_TIMESTAMP)
         ON CONFLICT (user_id, course_id) DO UPDATE
            SET status = 'approved', source = 'purchase',
                paid_amount = COALESCE(NULLIF(course_enrollments.paid_amount, 0), EXCLUDED.paid_amount),
                approved_by = EXCLUDED.approved_by, approved_at = CURRENT_TIMESTAMP,
                rejection_reason = NULL, updated_at = CURRENT_TIMESTAMP
          WHERE course_enrollments.status IS DISTINCT FROM 'approved' OR course_enrollments.source = 'subscription'
         RETURNING *`,
        [userId, product.id, Number(product.price), adminId]
      );
      const enrollment = upsert.rows[0];
      if (!enrollment) {
        skipped.push(Number(product.id));
        continue;
      }
      let amount = payable(product, Number(enrollment.paid_amount));
      if (isProgramRow(product)) {
        // มีใบรับเงินของสลิปนี้อยู่แล้ว (Thunder อ่านยอดไว้) → คงยอดเดิม · DO UPDATE ค่าเดิมเพื่อให้ RETURNING คืนแถวนั้น
        const receipt = await client.query(
          `INSERT INTO program_sale_receipts (enrollment_id, slip_url, amount, source)
           VALUES ($1, $2, $3, 'admin_review')
           ON CONFLICT (enrollment_id, slip_url) DO UPDATE SET amount = program_sale_receipts.amount
           RETURNING amount`,
          [enrollment.id, enrollment.slip_url ?? '', amount]
        );
        amount = Number(receipt.rows[0].amount);
      }
      approved.push({ name: product.name, amount, enrollment });
    }
    await client.query('COMMIT');
    return { ok: true, approved, skipped };
  } catch (error) {
    try { await client.query('ROLLBACK'); } catch { /* connection หลุด — Postgres ถอยให้เองอยู่แล้ว */ }
    throw error;
  } finally {
    client.release();
  }
}
