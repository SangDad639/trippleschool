// Offline unit tests for services/adminProductApproval.ts + เส้น /admin/users/:userId/products ใน routes/enrollments.ts
// (DB ปลอม — ไม่ต่อ Postgres/เน็ต)
// Run: npm run test:enrollments   (tsx --test src/routes/__tests__/adminProductApproval.test.ts)
import { after, before, test } from 'node:test';
import assert from 'node:assert/strict';
import type { AddressInfo } from 'node:net';
import express from 'express';
import jwt from 'jsonwebtoken';

// ตั้งก่อน import — middleware/auth.ts ต้องมี JWT_SECRET และ db.ts ห้ามแตะ server/.env ซึ่งชี้ DB production
process.env.JWT_SECRET = 'test-secret';
process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';

const { saveProducts, listApprovableProducts, parseCourseIds, MAX_PRODUCTS_PER_APPROVAL } =
  await import('../../services/adminProductApproval.js');
const { default: pool } = await import('../../db.js');
const { default: enrollmentsRouter } = await import('../enrollments.js');

const CUSTOMER = 42;
const ADMIN = 7;
const MOTION = { id: 203, name: 'Auto Motion Post', content_type: 'program', price: 990 };
const CLAUDE = { id: 11, name: 'Claude AI', content_type: 'course', price: 990 };
const TIP = { id: 12, name: 'Tip สั้น', content_type: 'tip', price: 99 };

interface Call { sql: string; values: unknown[] }

/** DB ปลอม: `rows` = แถว enrollment ที่ upsert คืนต่อคอร์ส (null = มีสิทธิ์ซื้ออยู่แล้ว → 0 แถว) */
function fakePool(options: {
  sellable?: Array<typeof MOTION>;
  rows?: Record<number, Record<string, unknown> | null>;
  receiptAmount?: string;
  userExists?: boolean;
  failReceipt?: boolean;
  /** แถวที่มีอยู่ของรายการที่ขอยกเลิก + ค่าคอมที่ถูกยกเลิกตามไป */
  existing?: Array<Record<string, unknown>>;
  /** ยังมีค่าคอมถือเลขคำสั่งซื้อนี้อยู่หลังยกเลิก (จ่ายแล้ว / ตั้งใจยกเลิก) */
  keptCommission?: boolean;
  commissions?: Array<{ id: number; referrer_id: number; status: 'cancelled' | 'clawback'; net_amount: number }>;
} = {}) {
  const calls: Call[] = [];
  let released = 0;
  const client = {
    async query(sql: string, values: unknown[] = []) {
      calls.push({ sql: sql.trim(), values });
      if (/FROM course_enrollments e/.test(sql)) {
        assert.match(sql, /ORDER BY e\.course_id\s+FOR UPDATE OF e$/);
        return { rows: (options.existing ?? []).filter((e) => (values[1] as number[]).includes(e.course_id as number)) };
      }
      if (/SELECT 1 FROM affiliate_commissions/.test(sql)) return { rows: options.keptCommission ? [{}] : [] };
      if (/UPDATE affiliate_commissions\s+SET status/.test(sql)) return { rows: options.commissions ?? [] };
      if (/FROM users/.test(sql)) return { rows: options.userExists === false ? [] : [{ id: values[0] }] };
      if (/FROM courses/.test(sql)) {
        assert.match(sql, /ORDER BY c\.id$/); // ลำดับล็อกแถวต้องคงที่ — กัน deadlock ระหว่างแอดมินสองคน
        return { rows: (options.sellable ?? [CLAUDE, TIP, MOTION]).filter((c) => (values[0] as number[]).includes(c.id)) };
      }
      if (/INSERT INTO course_enrollments/.test(sql)) {
        const [userId, courseId, amount, adminId] = values as number[];
        const existing = options.rows?.[courseId];
        if (existing === null) return { rows: [] };
        return { rows: [{
          id: 5000 + courseId, user_id: userId, course_id: courseId, status: 'approved', source: 'purchase',
          paid_amount: String(amount), slip_url: null, refcode: null, referrer_user_id: null, admin_code_id: null,
          approved_by: adminId, ...existing,
        }] };
      }
      if (/INSERT INTO program_sale_receipts/.test(sql)) {
        if (options.failReceipt) throw new Error('db down');
        return { rows: [{ amount: options.receiptAmount ?? String(values[2]) }] };
      }
      return { rows: [] };
    },
    release() { released++; },
  };
  return {
    connect: async () => client,
    calls,
    writes: () => calls.filter((c) => /^(INSERT|UPDATE|DELETE)/.test(c.sql)),
    last: () => calls[calls.length - 1].sql,
    released: () => released,
  };
}

const approve = (db: ReturnType<typeof fakePool>, courseIds: number[]) =>
  saveProducts(db, { userId: CUSTOMER, courseIds, cancelIds: [], isMember: false, adminId: ADMIN });

// ---- saveProducts: อนุมัติ ------------------------------------------------------------------------------

test('ขายใหม่: คอร์สบันทึกราคาปัจจุบัน · โปรแกรมบันทึกราคาก่อน VAT แล้วจดยอดรวม VAT ลงใบรับเงิน', async () => {
  const db = fakePool();
  const result = await approve(db, [MOTION.id, CLAUDE.id]);
  assert.ok(result.ok);
  const enrollments = db.writes().filter((c) => /course_enrollments/.test(c.sql));
  assert.deepEqual(enrollments.map((c) => c.values), [
    [CUSTOMER, CLAUDE.id, 990, ADMIN],
    [CUSTOMER, MOTION.id, 990, ADMIN],
  ]);
  const receipts = db.writes().filter((c) => /program_sale_receipts/.test(c.sql));
  assert.equal(receipts.length, 1); // เฉพาะโปรแกรม
  assert.deepEqual(receipts[0].values, [5000 + MOTION.id, '', 1059.3]);
  assert.match(receipts[0].sql, /'admin_review'/);
  assert.deepEqual(result.skipped, []);
  assert.deepEqual(result.approved.map((p) => [p.name, p.amount]), [[CLAUDE.name, 990], [MOTION.name, 1059.3]]);
  assert.equal(db.calls[0].sql, 'BEGIN');
  assert.equal(db.last(), 'COMMIT');
  assert.equal(db.released(), 1);
});

test('มีคำสั่งซื้อเดิม (รอตรวจ/ถูกปฏิเสธ): ใช้ยอดและสลิปของคำสั่งซื้อนั้น ไม่ใช่ราคาปัจจุบัน', async () => {
  const db = fakePool({ rows: { [MOTION.id]: { paid_amount: '891.00', slip_url: '/api/enrollments/slips/course-slip/a.jpg', refcode: 'friend' } } });
  const result = await approve(db, [MOTION.id]);
  assert.ok(result.ok);
  assert.equal(result.approved[0].amount, 953.37);
  assert.equal(result.approved[0].enrollment.refcode, 'friend');
  const receipt = db.writes().find((c) => /program_sale_receipts/.test(c.sql))!;
  assert.deepEqual(receipt.values, [5000 + MOTION.id, '/api/enrollments/slips/course-slip/a.jpg', 953.37]);
  const upsert = db.writes().find((c) => /course_enrollments/.test(c.sql))!.sql;
  assert.match(upsert, /paid_amount\s*=\s*COALESCE\(NULLIF\(course_enrollments\.paid_amount, 0\), EXCLUDED\.paid_amount\)/);
  // โค้ดส่วนลด/ผู้แนะนำ/สลิปของคำสั่งซื้อเดิมต้องไม่ถูกแตะ — ค่าคอมตัดสินจากสามช่องนี้
  assert.doesNotMatch(upsert, /refcode|referrer_user_id|admin_code_id|slip_url/);
});

test('ใบรับเงินที่ Thunder อ่านไว้แล้วชนะ — ยอดที่คืน = ยอดที่รายงานรายได้จะแสดง', async () => {
  const db = fakePool({ receiptAmount: '845.30', rows: { [MOTION.id]: { slip_url: '/api/enrollments/slips/course-slip/b.jpg' } } });
  const result = await approve(db, [MOTION.id]);
  assert.ok(result.ok);
  assert.equal(result.approved[0].amount, 845.3);
  assert.match(db.writes().find((c) => /program_sale_receipts/.test(c.sql))!.sql,
    /ON CONFLICT \(enrollment_id, slip_url\) DO UPDATE SET amount = program_sale_receipts\.amount/);
});

test('ซื้อไปแล้ว: ข้าม ไม่บันทึกยอดซ้ำ ไม่จดใบรับเงิน — รายการอื่นในชุดเดียวกันยังผ่าน', async () => {
  const db = fakePool({ rows: { [MOTION.id]: null } });
  const result = await approve(db, [MOTION.id, CLAUDE.id]);
  assert.ok(result.ok);
  assert.deepEqual(result.skipped, [MOTION.id]);
  assert.deepEqual(result.approved.map((p) => p.enrollment.course_id), [CLAUDE.id]);
  assert.equal(db.writes().filter((c) => /program_sale_receipts/.test(c.sql)).length, 0);
  assert.equal(db.last(), 'COMMIT');
});

test('เงื่อนไข upsert: ทับเฉพาะแถวที่ยังไม่อนุมัติ หรือสิทธิ์ที่ได้จากสมาชิก → กลายเป็นยอดขาย', async () => {
  const db = fakePool();
  await approve(db, [CLAUDE.id]);
  const upsert = db.writes()[0].sql;
  assert.match(upsert, /ON CONFLICT \(user_id, course_id\) DO UPDATE/);
  assert.match(upsert, /WHERE course_enrollments\.status IS DISTINCT FROM 'approved' OR course_enrollments\.source = 'subscription'/);
  assert.match(upsert, /source\s*=\s*'purchase'/);
  assert.match(upsert, /rejection_reason\s*=\s*NULL/);
});

test('มีรายการที่ไม่ได้เปิดขายปนมา → ไม่เขียนอะไรเลยทั้งชุด', async () => {
  const db = fakePool({ sellable: [CLAUDE] });
  const result = await approve(db, [CLAUDE.id, 999]);
  assert.deepEqual(result, { ok: false, reason: 'NOT_SELLABLE' });
  assert.equal(db.writes().length, 0);
  assert.equal(db.last(), 'ROLLBACK');
  assert.equal(db.released(), 1);
  const check = db.calls.find((c) => /FROM courses/.test(c.sql))!.sql;
  assert.match(check, /c\.is_active = true AND c\.is_free = false AND COALESCE\(c\.discount_price, c\.price\) > 0/);
});

test('ไม่มีลูกค้าคนนี้ → ไม่เขียนอะไรเลย', async () => {
  const db = fakePool({ userExists: false });
  assert.deepEqual(await approve(db, [CLAUDE.id]), { ok: false, reason: 'USER_NOT_FOUND' });
  assert.equal(db.writes().length, 0);
  assert.equal(db.last(), 'ROLLBACK');
});

test('ล้มกลางทาง → ROLLBACK ทั้งชุด คืน connection แล้วโยน error ต่อ', async () => {
  const db = fakePool({ failReceipt: true });
  await assert.rejects(approve(db, [CLAUDE.id, MOTION.id]), /db down/);
  assert.equal(db.last(), 'ROLLBACK');
  assert.ok(!db.calls.some((c) => c.sql === 'COMMIT'));
  assert.equal(db.released(), 1);
});

// ---- saveProducts: ยกเลิกรายการที่เลือกผิด --------------------------------------------------------------

const SLIP = '/api/enrollments/slips/course-slip/z.jpg';
/** แถวที่แอดมินอนุมัติผ่านป๊อปอัป ลูกค้าไม่เคยสั่งซื้อและยังไม่เริ่มเรียน */
const approvedRow = (product: typeof MOTION, extra: Record<string, unknown> = {}) => ({
  id: 5000 + product.id, course_id: product.id, name: product.name, content_type: product.content_type,
  status: 'approved', source: 'purchase', approved_by: ADMIN, paid_amount: '990.00', receipt_amount: null,
  slip_url: null, refcode: null, started: false, ...extra,
});
const save = (db: ReturnType<typeof fakePool>, courseIds: number[], cancelIds: number[], isMember = false) =>
  saveProducts(db, { userId: CUSTOMER, courseIds, cancelIds, isMember, adminId: ADMIN });

test('สลับตัวผิดเป็นตัวถูกในครั้งเดียว: ลบตัวผิด เปิดตัวถูก ใน transaction เดียว', async () => {
  const db = fakePool({ existing: [approvedRow(MOTION, { receipt_amount: '1059.30' })] });
  const result = await save(db, [CLAUDE.id], [MOTION.id]);
  assert.ok(result.ok);
  assert.deepEqual(result.cancelled, [{ course_id: MOTION.id, name: MOTION.name, amount: 1059.3, became: 'removed', clawback: 0 }]);
  assert.deepEqual(result.approved.map((p) => p.name), [CLAUDE.name]);
  assert.deepEqual(db.calls.filter((c) => /^(BEGIN|COMMIT|ROLLBACK)$/.test(c.sql)).map((c) => c.sql), ['BEGIN', 'COMMIT']);
  assert.deepEqual(db.writes().find((c) => /^DELETE FROM course_enrollments/.test(c.sql))!.values, [5000 + MOTION.id]);
  // ล็อกลูกค้าก่อนแตะแถวอื่น — แอดมินสองคนแก้คนเดียวกันสวนทางกันต้องไม่ deadlock
  assert.match(db.calls[1].sql, /FROM users WHERE id = \$1 FOR NO KEY UPDATE/);
});

test('ยกเลิกแล้วกลับไปเป็นอะไร: ตามที่ลูกค้าเคยมีก่อนอนุมัติ', async () => {
  const cases: Array<[Record<string, unknown>, boolean, string]> = [
    [approvedRow(CLAUDE, { slip_url: SLIP }), false, 'pending'],
    [approvedRow(CLAUDE, { refcode: 'friend' }), false, 'pending'],
    [approvedRow(CLAUDE, { slip_url: SLIP }), true, 'pending'],
    [approvedRow(CLAUDE, { started: true }), true, 'member'],
    [approvedRow(TIP), true, 'removed'], // เหลือแถวไว้ = หมดสมาชิกแล้วยังดูได้ฟรี
    [approvedRow(MOTION, { started: true }), true, 'rejected'], // โปรแกรมไม่มีสิทธิ์จากแถวสมาชิก
    [approvedRow(CLAUDE), false, 'removed'],
    [approvedRow(CLAUDE, { started: true }), false, 'rejected'], // ห้ามลบความคืบหน้าการเรียน
  ];
  for (const [row, isMember, became] of cases) {
    const db = fakePool({ existing: [row] });
    const result = await save(db, [], [row.course_id as number], isMember);
    assert.ok(result.ok);
    assert.equal(result.cancelled[0].became, became);
    const write = db.writes().find((c) => /course_enrollments/.test(c.sql))!;
    assert.match(write.sql, became === 'removed' ? /^DELETE/ : /^UPDATE/, became);
    if (became === 'removed') continue;
    assert.match(write.sql, /approved_by = NULL/);
    // ใบรับเงินที่แอดมินจดต้องหายด้วย แต่ยอดที่อ่านจากสลิปจริงต้องอยู่
    assert.match(db.writes().find((c) => /^DELETE FROM program_sale_receipts/.test(c.sql))!.sql, /source = 'admin_review'/);
  }
});

test('ค่าคอมของรายการที่ยกเลิก: ยกเลิกใน transaction เดียวกัน และปลดเลขออเดอร์ให้อนุมัติใหม่แล้วเกิดค่าคอมได้', async () => {
  const db = fakePool({
    existing: [approvedRow(CLAUDE, { slip_url: SLIP })],
    commissions: [
      { id: 8, referrer_id: 3, status: 'cancelled', net_amount: 10 },
      { id: 9, referrer_id: 3, status: 'clawback', net_amount: 144.05 },
    ],
  });
  const result = await save(db, [], [CLAUDE.id]);
  assert.ok(result.ok);
  assert.equal(result.cancelled[0].clawback, 144.05); // จ่ายคนแนะนำไปแล้ว → แอดมินต้องรู้
  const [cancel, release] = db.writes().filter((c) => /affiliate_commissions/.test(c.sql));
  assert.deepEqual(cancel.values.slice(0, 2), [`course_${5000 + CLAUDE.id}`, ADMIN]);
  assert.match(release.sql, /SET stripe_invoice_id = stripe_invoice_id \|\| '_void_' \|\| id/);
  // ปลดเฉพาะแถวที่เพิ่งยกเลิกและยังไม่จ่าย — จ่ายแล้วต้องคงเลขไว้กันจ่ายซ้ำ
  assert.deepEqual(release.values, [[8]]);
  assert.equal(db.last(), 'COMMIT');
});

test('ค่าคอมจ่ายไปแล้วหรือตั้งใจยกเลิก: ห้ามลบแถว — อนุมัติใหม่ต้องได้เลขเดิม ไม่เกิดค่าคอมซ้ำ', async () => {
  const db = fakePool({ existing: [approvedRow(MOTION)], keptCommission: true });
  const result = await save(db, [], [MOTION.id]);
  assert.ok(result.ok);
  assert.equal(result.cancelled[0].became, 'rejected');
  assert.ok(!db.writes().some((c) => /^DELETE FROM course_enrollments/.test(c.sql)));
});

test('อนุมัติใหม่: ค่าคอมที่จ่ายแล้วกลับเป็นจ่ายแล้ว เฉพาะแถวที่ยกเลิกเพราะอนุมัติผิด', async () => {
  const outside = usePool(fakePool());
  await call(`/${CUSTOMER}/products`, { method: 'POST', auth: token(true), body: { course_ids: [CLAUDE.id] } });
  const restore = outside.find((c) => /SET status = 'transferred'/.test(c.sql))!;
  assert.match(restore.sql, /status = 'clawback' AND cancel_reason = \$2/);
  assert.deepEqual(restore.values, [`course_${5000 + CLAUDE.id}`, 'แอดมินแก้สิทธิ์ที่อนุมัติผิด']);
});

test('รายการที่ลูกค้าซื้อเองผ่านเว็บ ยกเลิกจากป๊อปอัปไม่ได้ → ไม่เขียนอะไรเลยทั้งชุด', async () => {
  const db = fakePool({ existing: [approvedRow(MOTION, { approved_by: null, slip_url: SLIP })] });
  assert.deepEqual(await save(db, [CLAUDE.id], [MOTION.id]), { ok: false, reason: 'NOT_CANCELLABLE' });
  assert.equal(db.writes().length, 0);
  assert.equal(db.last(), 'ROLLBACK');
});

test('กดยกเลิกซ้ำ / แอดมินอีกคนยกเลิกไปแล้ว → ไม่เขียนซ้ำ', async () => {
  for (const existing of [[], [approvedRow(CLAUDE, { status: 'pending' })], [approvedRow(CLAUDE, { source: 'subscription', approved_by: null })]]) {
    const db = fakePool({ existing });
    const result = await save(db, [], [CLAUDE.id]);
    assert.ok(result.ok);
    assert.deepEqual(result.cancelled, []);
    assert.equal(db.writes().length, 0);
  }
});

test('เปิดตัวถูกไม่สำเร็จ → ตัวผิดต้องไม่ถูกยกเลิก', async () => {
  const closed = fakePool({ sellable: [], existing: [approvedRow(MOTION)] });
  assert.deepEqual(await save(closed, [CLAUDE.id], [MOTION.id]), { ok: false, reason: 'NOT_SELLABLE' });
  assert.equal(closed.last(), 'ROLLBACK');
  const down = fakePool({ failReceipt: true, existing: [approvedRow(CLAUDE)] });
  await assert.rejects(save(down, [MOTION.id], [CLAUDE.id]), /db down/);
  assert.equal(down.last(), 'ROLLBACK');
  assert.ok(!down.calls.some((c) => c.sql === 'COMMIT'));
});

// ---- listApprovableProducts -------------------------------------------------------------------------

test('รายการในป๊อปอัป: สถานะ + ยอดที่จะบันทึก (โปรแกรมรวม VAT · มีคำสั่งซื้อเดิมใช้ยอดเดิม)', async () => {
  const base = { status: null, source: null, paid_amount: null, slip_url: null, refcode: null, code_owner: null, receipt_amount: null, approved_by: null };
  const slip = '/api/enrollments/slips/course-slip/c.jpg';
  const rows = [
    { ...base, ...MOTION },
    { ...base, ...CLAUDE },
    { ...base, ...MOTION, id: 1, status: 'pending', source: 'purchase', paid_amount: '891.00', slip_url: slip, refcode: 'friend', code_owner: 'friend@test.local' },
    { ...base, ...MOTION, id: 2, status: 'pending', source: 'purchase', paid_amount: '990.00', slip_url: slip, receipt_amount: '845.30' },
    { ...base, ...CLAUDE, id: 3, status: 'rejected', source: 'purchase', paid_amount: '500.00', slip_url: slip },
    { ...base, ...CLAUDE, id: 4, status: 'approved', source: 'subscription' },
    { ...base, ...MOTION, id: 5, status: 'approved', source: 'subscription' }, // โปรแกรมไม่นับสิทธิ์จากสมาชิก
    { ...base, ...TIP, id: 6, status: 'approved', source: 'purchase', paid_amount: '99.00' },
    { ...base, ...CLAUDE, id: 7, status: 'pending', source: 'purchase', paid_amount: '0' }, // เคยลงตอนเป็นคอร์สฟรี
    { ...base, ...TIP, id: 8, status: 'approved', source: 'purchase', paid_amount: '99.00', approved_by: ADMIN },
    { ...base, ...TIP, id: 9, status: 'rejected', source: 'purchase', paid_amount: '99.00', approved_by: ADMIN },
  ];
  const calls: Call[] = [];
  const products = await listApprovableProducts(
    { query: async (sql, values = []) => { calls.push({ sql, values }); return { rows }; } }, CUSTOMER);
  assert.deepEqual(calls[0].values, [CUSTOMER]);
  assert.match(calls[0].sql, /e\.course_id = c\.id AND e\.user_id = \$1/);
  assert.match(calls[0].sql, /c\.is_active = true AND c\.is_free = false/);
  assert.deepEqual(products.map((p) => [p.id, p.state, p.amount]), [
    [MOTION.id, 'none', 1059.3],
    [CLAUDE.id, 'none', 990],
    [1, 'pending', 953.37],
    [2, 'pending', 845.3],
    [3, 'rejected', 500],
    [4, 'member', 990],
    [5, 'none', 1059.3],
    [6, 'owned', 99],
    [7, 'pending', 990],
    [8, 'owned', 99],
    [9, 'rejected', 99],
  ]);
  // ยกเลิกได้เฉพาะที่แอดมินอนุมัติ — ลูกค้าจ่ายเองแล้วระบบตรวจสลิปผ่าน (approved_by ว่าง) ต้องล็อก
  assert.deepEqual(products.filter((p) => p.can_cancel).map((p) => p.id), [8]);
  assert.equal(products[2].slip_url, slip);
  // แอดมินต้องเห็นว่าราคาลดเพราะโค้ดไหน และอนุมัติแล้วใครได้ค่าคอม (เหมือนหน้าอนุมัติสมัครเรียน)
  assert.deepEqual([products[2].refcode, products[2].code_owner], ['friend', 'friend@test.local']);
  assert.match(calls[0].sql, /WHEN e\.admin_code_id IS NULL THEN ru\.email/); // โค้ดแอดมิน = ไม่มีคนแนะนำ
  assert.deepEqual(Object.keys(products[0]).sort(), ['amount', 'can_cancel', 'code_owner', 'content_type', 'id', 'name', 'refcode', 'slip_url', 'state']);
});

// ---- parseCourseIds ---------------------------------------------------------------------------------

test('parseCourseIds: รับเฉพาะจำนวนเต็มบวก ตัดตัวซ้ำ มีเพดาน', () => {
  assert.deepEqual(parseCourseIds([203, 11, 203]), [203, 11]);
  for (const bad of [undefined, null, '203', {}, [], [0], [-1], [1.5], ['203'], [null], [2 ** 31]]) {
    assert.equal(parseCourseIds(bad), null, JSON.stringify(bad));
  }
  const many = Array.from({ length: MAX_PRODUCTS_PER_APPROVAL + 1 }, (_, i) => i + 1);
  assert.equal(parseCourseIds(many), null);
  assert.equal(parseCourseIds(many.slice(1))?.length, MAX_PRODUCTS_PER_APPROVAL);
});

// ---- เส้น API (ตัวจริงใน routes/enrollments.ts · สลับ pool เป็นตัวปลอม) ----------------------------------

let server: ReturnType<ReturnType<typeof express>['listen']>;
let base = '';
before(async () => {
  const app = express().use(express.json()).use('/api/enrollments', enrollmentsRouter);
  server = app.listen(0, '127.0.0.1');
  await new Promise((resolve) => server.once('listening', resolve));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}/api/enrollments/admin/users`;
});
after(() => { server.close(); server.closeAllConnections(); });

const token = (isAdmin: boolean) =>
  jwt.sign({ userId: isAdmin ? ADMIN : CUSTOMER, email: 'a@test.local', isAdmin }, 'test-secret');

function usePool(db: ReturnType<typeof fakePool>, referrerOf: (userId: number) => number | null = () => null) {
  const outside: Call[] = [];
  Object.assign(pool, {
    connect: db.connect,
    query: async (sql: string, values: unknown[] = []) => {
      outside.push({ sql, values });
      if (/SELECT referrer_id FROM users/.test(sql)) return { rows: [{ referrer_id: referrerOf(values[0] as number) }] };
      return { rows: [] };
    },
  });
  return outside;
}

async function call(path: string, init: { method?: string; auth?: string; body?: unknown } = {}) {
  const res = await fetch(`${base}${path}`, {
    method: init.method ?? 'GET',
    headers: { 'Content-Type': 'application/json', ...(init.auth ? { Authorization: `Bearer ${init.auth}` } : {}) },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
  return { status: res.status, body: await res.json() as any };
}

test('API: ไม่ล็อกอิน 401 · ลูกค้าเปิดสิทธิ์ให้ตัวเองไม่ได้ 403 — ไม่แตะ DB', async () => {
  const db = fakePool();
  const outside = usePool(db);
  for (const method of ['GET', 'POST']) {
    const body = method === 'POST' ? { course_ids: [MOTION.id] } : undefined;
    assert.equal((await call(`/${CUSTOMER}/products`, { method, body })).status, 401);
    assert.equal((await call(`/${CUSTOMER}/products`, { method, body, auth: token(false) })).status, 403);
  }
  assert.equal(db.calls.length + outside.length, 0);
});

test('API: ข้อมูลผิดรูปแบบ 400 · รายการไม่ได้เปิดขาย 400 · ไม่มีลูกค้า 404', async () => {
  const auth = token(true);
  const db = fakePool({ sellable: [] });
  usePool(db);
  assert.equal((await call('/abc/products', { auth })).status, 400);
  assert.equal((await call('/0/products', { method: 'POST', auth, body: { course_ids: [1] } })).status, 400);
  assert.equal((await call(`/${CUSTOMER}/products`, { method: 'POST', auth, body: {} })).status, 400);
  assert.equal((await call(`/${CUSTOMER}/products`, { method: 'POST', auth, body: { course_ids: ['1'] } })).status, 400);
  assert.equal(db.calls.length, 0);
  assert.equal((await call(`/${CUSTOMER}/products`, { method: 'POST', auth, body: { course_ids: [1] } })).status, 400);
  usePool(fakePool({ userExists: false }));
  assert.equal((await call(`/${CUSTOMER}/products`, { method: 'POST', auth, body: { course_ids: [CLAUDE.id] } })).status, 404);
});

test('API: รายการมาพร้อมสถานะสมาชิกที่ใช้ตัดสินสิทธิ์จริง (แผนรายปีที่แอดมินสร้างเองก็นับเป็นรายปี)', async () => {
  usePool(fakePool());
  const nextMonth = new Date(Date.now() + 30 * 864e5).toISOString();
  const stub = pool.query;
  Object.assign(pool, { query: async (sql: string, values?: unknown[]) => /FROM users u/.test(sql)
    ? { rows: [{ subscription_expires_at: nextMonth, plan_type: 'premium', plan_days: 365 }] }
    : (stub as (s: string, v?: unknown[]) => Promise<{ rows: any[] }>)(sql, values) });
  const res = await call(`/${CUSTOMER}/products`, { auth: token(true) });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { products: [], membership: { active: true, isYearly: true } });
});

test('API: อนุมัติแล้วคิดค่าคอมเฉพาะรายการที่เพิ่งขาย และตอบยอดที่บันทึก', async () => {
  const db = fakePool({ rows: { [TIP.id]: null } });
  const outside = usePool(db);
  const res = await call(`/${CUSTOMER}/products`, {
    method: 'POST', auth: token(true), body: { course_ids: [MOTION.id, TIP.id] },
  });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {
    approved: [{ course_id: MOTION.id, name: MOTION.name, amount: 1059.3 }],
    skipped: [TIP.id],
    cancelled: [],
  });
  assert.equal(outside.filter((c) => /SELECT referrer_id FROM users/.test(c.sql)).length, 1);
  assert.equal(db.writes()[0].values[3], ADMIN); // ผู้อนุมัติ = แอดมินใน token ไม่ใช่ค่าจาก body
});

test('API: คำสั่งซื้อที่ใช้โค้ดส่วนลดของแอดมิน → ไม่เกิดค่าคอม (กติกาเดิม)', async () => {
  const outside = usePool(fakePool({ rows: { [CLAUDE.id]: { admin_code_id: 3 } } }), () => 99);
  const res = await call(`/${CUSTOMER}/products`, { method: 'POST', auth: token(true), body: { course_ids: [CLAUDE.id] } });
  assert.equal(res.status, 200);
  assert.ok(!outside.some((c) => /referrer_id|affiliate_commissions/.test(c.sql)));
});

test('API: cancel_ids — ผิดรูปแบบ/ซ้ำสองฝั่ง 400 · ลูกค้าซื้อเอง 400 · ยกเลิกอย่างเดียวได้', async () => {
  const auth = token(true);
  const db = fakePool({ existing: [approvedRow(MOTION, { receipt_amount: '1059.30' })] });
  usePool(db);
  const send = (body: unknown) => call(`/${CUSTOMER}/products`, { method: 'POST', auth, body });
  for (const body of [{ course_ids: [], cancel_ids: [] }, { cancel_ids: ['203'] }, { course_ids: 'x', cancel_ids: [1] }, { course_ids: [MOTION.id], cancel_ids: [MOTION.id] }]) {
    assert.equal((await send(body)).status, 400, JSON.stringify(body));
  }
  assert.equal(db.calls.length, 0);
  const res = await send({ cancel_ids: [MOTION.id] });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {
    approved: [], skipped: [],
    cancelled: [{ course_id: MOTION.id, name: MOTION.name, amount: 1059.3, became: 'removed', clawback: 0 }],
  });
  usePool(fakePool({ existing: [approvedRow(MOTION, { approved_by: null })] }));
  const locked = await send({ cancel_ids: [MOTION.id] });
  assert.deepEqual([locked.status, locked.body.errorCode], [400, 'NOT_CANCELLABLE']);
  assert.equal((await call(`/${CUSTOMER}/products`, { method: 'POST', auth: token(false), body: { cancel_ids: [MOTION.id] } })).status, 403);
});
