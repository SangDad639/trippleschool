// กติกา affiliate ทางการ (docs/AFFILIATE-SYSTEM.md §1) — helper ที่ route หลายตัวใช้ร่วมกัน
//   R3 เจ้าของโค้ดต้องเป็นสมาชิกที่ยังไม่หมดอายุ ณ เวลาที่ผู้ซื้อชำระเงิน/ถูกอนุมัติ
//   R7 ค่าคอมเฉพาะ "สมัครครั้งแรก" = บัญชีไม่เคยมี subscription มาก่อนเลย (ต่ออายุไม่ได้คอม)
//   R8 ยกเลิก/คืนเงิน → pending ยกเลิก (cancelled), จ่ายแล้วบันทึกเป็นยอดหักคืน (clawback) ให้แอดมินตามเอง
import type { Pool, PoolClient } from 'pg';
import pool from '../db.js';

type Db = Pool | PoolClient;

/** สมาชิกที่ยังไม่หมดอายุ ณ ตอนนี้ */
export async function isActiveMember(userId: number, db: Db = pool): Promise<boolean> {
  const r = await db.query(
    `SELECT 1 FROM users WHERE id = $1 AND subscription_expires_at > NOW()`,
    [userId]
  );
  return r.rows.length > 0;
}

/**
 * บัญชีนี้เคยมี subscription มาก่อนไหม (ใช้ตัดสิน R7) — ต้องเรียก "ก่อน" บันทึกการชำระรอบปัจจุบัน
 * นับทั้ง subscription_expires_at ที่เคยถูกตั้ง (แม้หมดอายุแล้ว) และประวัติต่ออายุทุกช่องทาง
 */
export async function hasSubscriptionHistory(userId: number, db: Db = pool): Promise<boolean> {
  const r = await db.query(
    `SELECT 1 FROM users u
      WHERE u.id = $1
        AND (u.subscription_expires_at IS NOT NULL
             OR EXISTS (SELECT 1 FROM subscription_extension_logs l WHERE l.user_id = u.id))`,
    [userId]
  );
  return r.rows.length > 0;
}

export interface CancelledCommission {
  id: number;
  referrer_id: number;
  status: 'cancelled' | 'clawback';
  net_amount: number;
}

// pending → cancelled (ยังไม่จ่าย ตัดทิ้งได้เลย) · transferred → clawback (จ่ายไปแล้ว บันทึกยอดติดลบไว้ให้แอดมินตาม)
const CANCEL_SQL = `
  UPDATE affiliate_commissions
     SET status = CASE WHEN status = 'pending' THEN 'cancelled' ELSE 'clawback' END,
         cancelled_at = NOW(), cancelled_by = $2, cancel_reason = $3
   WHERE %WHERE% AND status IN ('pending', 'transferred')
   RETURNING id, referrer_id, status, COALESCE(net_amount, amount)::float AS net_amount`;

/** ยกเลิกค่าคอมทุกแถวของคำสั่งซื้อเดียว (key = stripe_invoice_id เช่น course_12 / sub_45) */
export async function cancelCommissionsBySource(
  sourceKey: string, reason: string, adminId: number | null, db: Db = pool
): Promise<CancelledCommission[]> {
  const r = await db.query(CANCEL_SQL.replace('%WHERE%', 'stripe_invoice_id = $1'), [sourceKey, adminId, reason]);
  for (const row of r.rows) {
    console.log(`[Affiliate][AUDIT] commission #${row.id} → ${row.status} (source=${sourceKey}, by admin ${adminId ?? '-'}): ${reason}`);
  }
  return r.rows;
}

/** เหตุผลที่บันทึกเมื่อแอดมินแก้สิทธิ์ที่อนุมัติผิด (services/adminProductApproval.ts) */
export const APPROVAL_UNDONE_REASON = 'แอดมินแก้สิทธิ์ที่อนุมัติผิด';

/**
 * ยกเลิกค่าคอมเพราะอนุมัติผิด โดยคำสั่งซื้อเดิมยังอนุมัติใหม่แล้วเกิดค่าคอมได้ (หนึ่งเลขคำสั่งซื้อมีค่าคอมได้แถวเดียว)
 *   - ยังไม่จ่าย → ปลดเลขคำสั่งซื้อออก (course_12 → course_12_void_<id>) อนุมัติใหม่ = คิดค่าคอมใหม่
 *   - จ่ายแล้ว (clawback) → คงเลขไว้ อนุมัติใหม่ = restorePaidCommission ไม่จ่ายซ้ำ
 * แถวที่แอดมินยกเลิกเองก่อนหน้านี้ไม่ถูกแตะ — ตั้งใจตัดสิทธิ์ไปแล้วต้องไม่เกิดใหม่
 */
export async function undoCommissions(sourceKey: string, adminId: number, db: Db): Promise<CancelledCommission[]> {
  const undone = await cancelCommissionsBySource(sourceKey, APPROVAL_UNDONE_REASON, adminId, db);
  const unpaid = undone.filter((c) => c.status === 'cancelled').map((c) => c.id);
  if (unpaid.length > 0) {
    await db.query(
      `UPDATE affiliate_commissions SET stripe_invoice_id = stripe_invoice_id || '_void_' || id WHERE id = ANY($1)`,
      [unpaid]
    );
  }
  return undone;
}

/** คำสั่งซื้อที่เคยแก้เพราะอนุมัติผิดถูกอนุมัติใหม่ และค่าคอมโอนไปแล้ว → กลับเป็น "จ่ายแล้ว" ไม่ต้องตามคืน */
export async function restorePaidCommission(sourceKey: string, db: Pick<Pool, 'query'> = pool): Promise<void> {
  await db.query(
    `UPDATE affiliate_commissions SET status = 'transferred', cancelled_at = NULL, cancelled_by = NULL, cancel_reason = NULL
      WHERE stripe_invoice_id = $1 AND status = 'clawback' AND cancel_reason = $2`,
    [sourceKey, APPROVAL_UNDONE_REASON]
  );
}

/** ยกเลิกค่าคอมรายแถว (แอดมินกดเอง) — คืน null ถ้าไม่พบหรือถูกยกเลิกไปแล้ว */
export async function cancelCommissionById(
  id: number, reason: string, adminId: number | null, db: Db = pool
): Promise<CancelledCommission | null> {
  const r = await db.query(CANCEL_SQL.replace('%WHERE%', 'id = $1'), [id, adminId, reason]);
  const row = r.rows[0] ?? null;
  if (row) console.log(`[Affiliate][AUDIT] commission #${row.id} → ${row.status} (by admin ${adminId ?? '-'}): ${reason}`);
  return row;
}
