// Course enrollments — PER-COURSE PURCHASE + admin approval.
//   - User buys ONE course: uploads a payment slip → row status='pending'.
//   - Admin approves → status='approved' → that course unlocks (per-course access).
//   - 080: คอร์สที่ติ๊ก auto_approve_slip → ตรวจสลิปกับ Thunder แล้ว approved ทันทีเมื่อผ่าน
//     (ตอบ {status:'approved', auto_approved:true, ...}) · ไม่ผ่าน = pending รอแอดมินเหมือนเดิม
//   - Progress (completed_lessons / progress_percent) tracked on the same row.
//   - Slips stored in S3; served via a public proxy (/api/enrollments/slips/*).
//   - Mounted at /api/enrollments.
import { Router, Request, Response, NextFunction } from 'express';
import multer from 'multer';
import pool from '../db.js';
import { authenticate, authenticateQueryOrHeader, AuthRequest } from '../middleware/auth.js';
import { uploadFile, getFile, getFileSize, streamToResponse } from '../utils/s3.js';
import { shopeeInstallerKey, thaimartZipKey } from './programs.js';
import { createAffiliateCommission } from '../services/stripeService.js';
import { checkCheckoutCode, bindReferrerIfEmpty, applyRefDiscount } from '../services/refcode.js';
import { cancelCommissionsBySource, restorePaidCommission } from '../services/affiliateRules.js';
import { healEnrollment, validLessonIds } from '../services/lessonRefs.js';
import { notProgramSql } from '../services/programProducts.js';
import { tryAutoApproveCourseSlip } from '../services/courseSlipAutoApprove.js';
import { isDbId, listApprovableProducts, parseCourseIds, saveProducts } from '../services/adminProductApproval.js';
import { isComingSoon } from '../services/mvstudioAccess.js';
import { getMembership } from '../services/membership.js';
import { verifySlipImage } from '../utils/thunderApi.js';

const router = Router();

/**
 * ผูก referrer จากโค้ดที่บันทึกไว้บน enrollment — เรียกตอน admin อนุมัติเท่านั้น
 * (จ่ายเงินจริงแล้ว) mirror pattern ฝั่ง subscription ที่ bind หลัง verify สลิปผ่าน
 */
async function bindReferrerFromEnrollment(enrollment: { user_id: number; refcode?: string | null; referrer_user_id?: number | null; admin_code_id?: number | null }): Promise<void> {
  // 069: โค้ดส่วนลดของแอดมิน = ไม่ผูก referrer (สตริงใน refcode เป็นโค้ดแอดมิน ไม่ใช่ของสมาชิก)
  if (enrollment.admin_code_id != null) return;
  if (!enrollment.refcode && enrollment.referrer_user_id == null) return;
  try {
    // 067: ใช้ id ที่ snapshot ไว้ตอน submit ก่อน — เจ้าของเปลี่ยนโค้ดระหว่างรออนุมัติ / คนอื่นมาจับจองโค้ดเก่า ไม่กระทบว่าเงินไปหาใคร
    let ownerId: number | null = enrollment.referrer_user_id != null ? Number(enrollment.referrer_user_id) : null;
    if (!ownerId && enrollment.refcode) {
      // แถวเก่าก่อน 067 ไม่มี id → resolve จากสตริงโค้ดแบบเดิม
      const r = await pool.query(`SELECT id FROM users WHERE LOWER(refcode) = $1 LIMIT 1`, [String(enrollment.refcode).toLowerCase()]);
      ownerId = r.rows[0]?.id ? Number(r.rows[0].id) : null;
    }
    if (ownerId && ownerId !== Number(enrollment.user_id)) {
      await bindReferrerIfEmpty(enrollment.user_id, ownerId);
    }
  } catch (e) {
    console.error('[Affiliate] bind referrer on approve failed:', e);
  }
}

/** Best-effort affiliate commission on course purchase (base = price actually paid). */
async function createCourseCommission(enrollment: { id: number; user_id: number; course_id: number; paid_amount?: number | string | null }): Promise<void> {
  try {
    // ฐานค่าคอม = ราคาที่จ่ายจริงตอน checkout (หลังส่วนลดโค้ด) ถ้ามีบันทึกไว้;
    // แถวเก่าก่อน migration 044 ไม่มี paid_amount → fallback ราคาคอร์ส ณ ตอนอนุมัติ
    let paid: number;
    if (enrollment.paid_amount != null) {
      paid = Number(enrollment.paid_amount);
    } else {
      const cr = await pool.query(`SELECT price, discount_price FROM courses WHERE id = $1`, [enrollment.course_id]);
      const c = cr.rows[0];
      if (!c) return;
      paid = (c.discount_price != null ? c.discount_price : c.price) || 0;
    }
    if (paid <= 0) return; // free course → no commission
    // Unique-per-enrollment id (idempotent on re-approve). planSlug omitted → referrer tier %.
    await createAffiliateCommission(enrollment.user_id, `course_${enrollment.id}`, Math.round(paid * 100), 'THB');
  } catch (e) {
    // approve สำเร็จไปแล้ว — ค่าคอมที่หายต้องไล่เจอจาก log นี้ (ไม่มี retry อัตโนมัติ)
    console.error(`[Affiliate][ALERT] course commission FAILED enrollment=${enrollment.id} user=${enrollment.user_id}:`, e);
  }
}

/**
 * ตอน admin อนุมัติ: ผูก referrer + สร้างค่าคอม — ยกเว้นออเดอร์ที่ใช้โค้ดส่วนลดของแอดมิน (069)
 * ต้องข้ามชัดเจน เพราะ createAffiliateCommission อ่าน users.referrer_id (ไม่ใช่โค้ดบนออเดอร์)
 * → ผู้ซื้อที่มี referrer อยู่แล้วจะยังเกิดคอมถ้าไม่ข้าม (กติกา: โค้ดแอดมิน = ไม่รับเงิน affiliate)
 */
async function settleAffiliateOnApprove(row: { id: number; user_id: number; course_id: number; paid_amount?: number | string | null; refcode?: string | null; referrer_user_id?: number | null; admin_code_id?: number | null }): Promise<void> {
  if (row.admin_code_id != null) {
    console.log(`[Affiliate] enrollment #${row.id} ใช้โค้ดแอดมิน #${row.admin_code_id} → ไม่ผูก referrer / ไม่สร้างค่าคอม`);
    return;
  }
  await bindReferrerFromEnrollment(row);
  try {
    await restorePaidCommission(`course_${row.id}`);
  } catch (e) {
    console.error(`[Affiliate][ALERT] restore paid commission FAILED enrollment=${row.id}:`, e);
  }
  await createCourseCommission(row);
}

/**
 * 080: คอร์สที่ติ๊ก auto_approve_slip → ตรวจสลิปกับ Thunder ทันทีหลังบันทึก pending (services/courseSlipAutoApprove.ts)
 * ผ่าน → approved + settleAffiliateOnApprove ตัวเดียวกับแอดมินกดอนุมัติ แล้วคืน body ที่ส่งให้ผู้ซื้อ
 * ไม่ผ่าน/ไม่เข้าเงื่อนไข → null = route ตอบ pending แบบเดิม (แอดมินตรวจเอง)
 */
async function autoApproveIfEnabled(
  course: { auto_approve_slip?: boolean | null; is_free?: boolean | null; content_type?: string | null },
  enrollment: { id: number; user_id: number; course_id: number; paid_amount: number | string | null; slip_url: string | null } | undefined,
  file: Express.Multer.File | undefined
): Promise<Record<string, unknown> | null> {
  if (course.auto_approve_slip !== true || !enrollment || !file) return null;
  let slipAmount: number | undefined;
  const result = await tryAutoApproveCourseSlip(
    pool,
    { enrollment, course, slip: { buffer: file.buffer, mimetype: file.mimetype } },
    { verify: async (buffer, mime) => {
      const data = await verifySlipImage(buffer, mime);
      slipAmount = Number(data.amountInSlip);
      return data;
    } }
  );
  if (!result.approved) {
    // Only the amount mismatch path has passed the duplicate and receiver
    // checks. Store evidence for reporting; the admin still decides access.
    if (course.content_type === 'program' && enrollment.slip_url && result.reason === 'INVALID_AMOUNT'
      && slipAmount != null && Number.isFinite(slipAmount) && slipAmount > 0) {
      try {
        await pool.query(
          `INSERT INTO program_sale_receipts (enrollment_id, slip_url, amount, source)
           VALUES ($1, $2, $3, 'thunder') ON CONFLICT DO NOTHING`,
          [enrollment.id, enrollment.slip_url, slipAmount]
        );
      } catch (err) {
        console.error('[ProgramSales] failed to record slip amount for enrollment', enrollment.id, err);
      }
    }
    console.log(`[CourseAutoApprove] enrollment #${enrollment.id} → pending (${result.reason})`);
    return null;
  }
  await settleAffiliateOnApprove(result.enrollment);
  console.log(`[CourseAutoApprove] enrollment #${enrollment.id} approved อัตโนมัติ (Thunder)`);
  return {
    message: 'ตรวจสลิปผ่านแล้ว — ปลดล็อกคอร์สเรียบร้อย',
    status: 'approved',
    auto_approved: true,
    paid_amount: result.enrollment.paid_amount,
    enrollment: result.enrollment,
  };
}

const SLIP_MAX_BYTES = 5 * 1024 * 1024;
const slipUpload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: SLIP_MAX_BYTES },
  fileFilter: (_req, file, cb) => {
    if (file.mimetype.startsWith('image/')) cb(null, true);
    else cb(new Error('Only image files allowed'));
  },
});

/**
 * Wraps slipUpload.single('slip') so multer errors return a clean 4xx instead of
 * bubbling to Express's default handler (which yields an HTML 500). Oversize →
 * 413, wrong type / other upload errors → 400, all with Thai messages.
 */
function uploadSlip(req: Request, res: Response, next: NextFunction) {
  slipUpload.single('slip')(req, res, (err: unknown) => {
    if (!err) return next();
    if (err instanceof multer.MulterError) {
      if (err.code === 'LIMIT_FILE_SIZE') {
        return res.status(413).json({ error: 'ไฟล์สลิปใหญ่เกินไป (สูงสุด 5MB)' });
      }
      return res.status(400).json({ error: `อัปโหลดไฟล์ไม่สำเร็จ (${err.code})` });
    }
    const msg = err instanceof Error && err.message === 'Only image files allowed'
      ? 'อัปโหลดได้เฉพาะไฟล์รูปภาพ (เช่น jpg, png)'
      : 'อัปโหลดไฟล์ไม่สำเร็จ';
    return res.status(400).json({ error: msg });
  });
}

// ============ Slip proxy — แอดมิน หรือเจ้าของคำสั่งซื้อเท่านั้น ============
// เดิมเปิดสาธารณะ + ไม่ตรวจ prefix → ใช้ดึง key อื่นในบัคเก็ตได้ (สำเนาบัตร ปชช. ฯลฯ)
// FE โหลดผ่าน fetch + Authorization header แล้วแปลงเป็น blob (api.getProtectedFileBlobUrl)
router.get('/slips/*', authenticateQueryOrHeader, async (req: AuthRequest, res: Response) => {
  try {
    const key = (req.params as any)[0] as string;
    if (typeof key !== 'string' || !key.startsWith('course-slip/') || key.includes('..')) {
      return res.status(404).json({ error: 'Not found' });
    }
    if (!req.isAdmin) {
      const own = await pool.query(
        `SELECT 1 FROM course_enrollments WHERE user_id = $1 AND slip_url = $2 LIMIT 1`,
        [req.userId, `/api/enrollments/slips/${key}`]
      );
      if (own.rows.length === 0) return res.status(403).json({ error: 'Forbidden' });
    }
    const obj = await getFile(key);
    if (obj.ContentType) res.setHeader('Content-Type', obj.ContentType);
    res.setHeader('Cache-Control', 'private, no-store');
    streamToResponse(obj.Body, res);
  } catch (error) {
    res.status(404).json({ error: 'Not found' });
  }
});

/** โปรแกรมที่รับเงินได้เมื่อมีไฟล์ติดตั้งให้ดาวน์โหลดแล้วเท่านั้น และต้องแนบสลิปทุกครั้ง */
const INSTALLER_REQUIRED = new Map([
  ['affiliate-link-post', { name: 'Thaimart', key: thaimartZipKey }],
  ['shopee-affiliate-auto', { name: 'Shopee Affiliate Auto', key: shopeeInstallerKey }],
]);

// ============ User: buy a course (upload payment slip) ============
router.post('/:courseId/enroll', authenticate, uploadSlip, async (req: AuthRequest, res: Response) => {
  try {
    const { courseId } = req.params;
    const userId = req.userId!;

    const courseResult = await pool.query(`SELECT id, slug, price, discount_price, is_free, auto_approve_slip, content_type FROM courses WHERE id = $1 AND is_active = true`, [courseId]);
    if (courseResult.rows.length === 0) return res.status(404).json({ error: 'Course not found' });
    const courseRow = courseResult.rows[0];
    if (isComingSoon(courseRow.slug)) return res.status(404).json({ error: 'โปรแกรมนี้ยังไม่เปิดขาย' });
    const installer = INSTALLER_REQUIRED.get(courseRow.slug);
    if (installer) {
      const key = await installer.key();
      if (courseRow.content_type !== 'program' || courseRow.is_free || !(Number(courseRow.discount_price ?? courseRow.price) > 0)
          || !key || !(await getFileSize(key))) {
        return res.status(503).json({ error: `ไฟล์ติดตั้ง ${installer.name} ยังไม่พร้อม กรุณาเก็บสลิปไว้แล้วลองใหม่` });
      }
      if (!req.file) return res.status(400).json({ error: 'กรุณาแนบสลิปการโอนเงิน' });
    }
    // คอร์สฟรี (flag is_free): ลงทะเบียน = เก็บ progress เท่านั้น — ไม่มีเงิน ไม่มีโค้ด ไม่มีฐานค่าคอม
    // (flag ไม่ผูกราคา — คอร์ส is_free ที่ตั้งราคาไว้ก็ต้องไม่บันทึก paid_amount เต็มราคา)
    const isFreeEnroll = courseRow.is_free === true;
    const baseAmount = isFreeEnroll
      ? 0
      : Number(courseRow.discount_price != null ? courseRow.discount_price : courseRow.price) || 0;

    // โค้ดผู้แนะนำ (optional): valid → ราคาลด % + เก็บโค้ดลง enrollment
    // ⚠️ ไม่ผูก referrer ตรงนี้ — ผูกตอน admin อนุมัติเท่านั้น (จ่ายเงินจริงแล้ว)
    // ไม่งั้นยิง API เปล่าๆ ด้วยโค้ดก็ล็อก referrer ถาวรได้โดยไม่มีเงินเข้า
    const rawRef = String(req.body?.refcode || '').trim();
    let paidAmount = baseAmount;
    let appliedRef: string | null = null;
    // 067: snapshot "เจ้าของโค้ด" เป็น id ลงออเดอร์ด้วย — โค้ดเป็นแค่สตริงที่เจ้าของเปลี่ยนได้ทีหลัง
    let appliedReferrerId: number | null = null;
    // 069: โค้ดส่วนลดของแอดมิน → เก็บ admin_code_id (funnel) แทน referrer
    let appliedAdminCodeId: number | null = null;
    if (rawRef && baseAmount > 0) {
      const chk = await checkCheckoutCode(rawRef, userId);
      if (!chk.valid) {
        const msg = chk.reason === 'OWN_CODE' ? 'ใช้โค้ดของตัวเองไม่ได้'
          : chk.reason === 'CODE_INACTIVE' ? 'โค้ดนี้ปิดใช้งานแล้ว'
          : 'โค้ดผู้แนะนำไม่ถูกต้อง';
        return res.status(400).json({ error: msg, errorCode: 'INVALID_REFCODE' });
      }
      paidAmount = applyRefDiscount(baseAmount, chk.discountPercent);
      appliedRef = rawRef.toLowerCase();
      appliedReferrerId = chk.referrerId;
      appliedAdminCodeId = chk.adminCodeId;
    }

    let slipUrl: string | null = null;
    if (req.file) {
      const ext = (req.file.originalname.split('.').pop() || 'jpg').toLowerCase().replace(/[^a-z0-9]/g, '') || 'jpg';
      const rand = Math.random().toString(36).slice(2, 10);
      const key = `course-slip/${Date.now()}-${rand}.${ext}`;
      await uploadFile(req.file.buffer, key, req.file.mimetype, { contentDisposition: 'inline' });
      slipUrl = `/api/enrollments/slips/${key}`;
    }

    const existing = await pool.query(`SELECT * FROM course_enrollments WHERE user_id = $1 AND course_id = $2`, [userId, courseId]);
    if (existing.rows.length > 0) {
      const row = existing.rows[0];
      if (row.status === 'approved') return res.status(400).json({ error: 'คุณซื้อคอร์สนี้แล้ว' });
      // โค้ดแรกชนะ: คำสั่งซื้อที่เคยใช้โค้ด A แล้ว ห้ามสลับเป็นโค้ด B ตอน resubmit
      // (กันบันทึก 🎟️ ใน admin ชี้คนละคนกับ referrer ที่จะได้ค่าคอมจริง)
      if (appliedRef && row.refcode && row.refcode !== appliedRef) {
        // 067: เทียบ "เจ้าของ" ไม่ใช่สตริง — ผู้แนะนำเปลี่ยนโค้ดไปแล้ว ผู้ซื้อกรอกโค้ดใหม่ของคนเดิมแทนได้
        // (แถวเก่าก่อน 067 ไม่มี referrer_user_id → ตกลงมาเทียบสตริงแบบเดิม = ล็อก)
        const sameOwner = (row.referrer_user_id != null && appliedReferrerId != null
          && Number(row.referrer_user_id) === Number(appliedReferrerId))
          // 069: โค้ดแอดมินตัวเดิม (id เดียวกัน) ก็ถือว่าเจ้าของเดียวกัน
          || (row.admin_code_id != null && appliedAdminCodeId != null
          && Number(row.admin_code_id) === Number(appliedAdminCodeId));
        if (!sameOwner) {
          return res.status(400).json({
            error: `คำสั่งซื้อนี้ใช้โค้ด ${row.refcode} ไปแล้ว เปลี่ยนโค้ดไม่ได้ — ลบโค้ดใหม่ออกแล้วส่งอีกครั้ง`,
            errorCode: 'REFCODE_LOCKED',
          });
        }
      }
      // pending or rejected → (re)submit slip, back to pending
      // ราคา/โค้ด: อัปเดตเฉพาะเมื่อรอบนี้กรอกโค้ด (ไม่กรอก = คงของเดิม เผื่อโอนตามยอดลดไปแล้ว)
      const resubmitted = await pool.query(
        `UPDATE course_enrollments SET status='pending', rejection_reason=NULL, slip_url=COALESCE($2, slip_url),
           paid_amount=COALESCE($3, paid_amount, $5), refcode=COALESCE($4, refcode),
           referrer_user_id=COALESCE($6, referrer_user_id), admin_code_id=COALESCE($7, admin_code_id),
           updated_at=CURRENT_TIMESTAMP WHERE id=$1 RETURNING *`,
        [row.id, slipUrl, appliedRef ? paidAmount : null, appliedRef, baseAmount, appliedReferrerId, appliedAdminCodeId]
      );
      const auto = await autoApproveIfEnabled(courseRow, resubmitted.rows[0], req.file);
      if (auto) return res.json(auto);
      return res.json({ message: 'ส่งคำขอแล้ว รอการอนุมัติ', status: 'pending', paid_amount: appliedRef ? paidAmount : (row.paid_amount ?? baseAmount) });
    }

    const result = await pool.query(
      `INSERT INTO course_enrollments (user_id, course_id, status, slip_url, paid_amount, refcode, referrer_user_id, admin_code_id)
       VALUES ($1, $2, 'pending', $3, $4, $5, $6, $7) RETURNING *`,
      [userId, courseId, slipUrl, paidAmount, appliedRef, appliedReferrerId, appliedAdminCodeId]
    );
    const auto = await autoApproveIfEnabled(courseRow, result.rows[0], req.file);
    if (auto) return res.json(auto);
    res.json({ message: 'ส่งคำขอแล้ว รอการอนุมัติ', status: 'pending', enrollment: result.rows[0] });
  } catch (error) {
    console.error('Error enrolling in course:', error);
    res.status(500).json({ error: 'Failed to enroll in course' });
  }
});

// ============ User: my courses (all statuses) ============
router.get('/mine', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    const userId = req.userId;
    const { status } = req.query;
    let query = `
      SELECT e.*, c.name as course_name, c.slug as course_slug, c.thumbnail_url,
             c.instructor_name, c.difficulty, c.total_lessons, c.duration_hours,
             -- ปกคอร์ส = ภาพวิดีโอล่าสุด (หรือปกที่แอดมินตั้งเอง) → ส่ง cover_rev ไปให้ FE bust แคชได้ทันทีเหมือนหน้าอื่น
             GREATEST((SELECT GREATEST(MAX(l.created_at), MAX(l.updated_at)) FROM lessons l
               WHERE l.course_id = c.id AND l.is_active = true), c.cover_set_at) AS cover_rev,
             -- 074: ที่คั่นหน้ายังใช้ได้ไหม (บทยังอยู่ เปิดอยู่ คอร์สเดียวกัน) — ไม่ได้ → ซ่อมก่อนส่ง
             -- ไม่งั้นการ์ด "คอร์สของฉัน"/"เรียนต่อของฉัน" พาไป /learn/<id ที่ถูกลบ> แล้วเจอ "ไม่พบบทเรียน"
             ll.id AS valid_last_lesson_id
      FROM course_enrollments e
      JOIN courses c ON e.course_id = c.id
      LEFT JOIN lessons ll ON ll.id = e.last_lesson_id AND ll.course_id = e.course_id AND ll.is_active = true
      WHERE e.user_id = $1
        -- 081: สินค้าโปรแกรม (MV Studio ตัวเต็ม) ไม่ใช่คอร์ส — ไม่โผล่ใน "คอร์สของฉัน" / "เรียนต่อ"
        AND ${notProgramSql('c')}
    `;
    const params: any[] = [userId];
    if (status) { query += ` AND e.status = $2`; params.push(status); }
    query += ` ORDER BY e.updated_at DESC`;
    const result = await pool.query(query, params);
    const rows: any[] = [];
    for (const { valid_last_lesson_id, ...row } of result.rows) {
      const stale = valid_last_lesson_id == null &&
        (row.last_lesson_id != null || row.last_lesson_order != null || (Array.isArray(row.completed_lessons) && row.completed_lessons.length > 0));
      if (!stale) { rows.push(row); continue; }
      try {
        rows.push(await healEnrollment(pool, row));
      } catch (e) {
        // ซ่อมไม่ได้ก็อย่าส่ง id เน่าออกไป — null = FE พาไปหน้าคอร์ส (ปุ่ม "เริ่มเรียน") แทนจอตัน
        console.error('[Enrollments] heal last_lesson failed:', e);
        rows.push({ ...row, last_lesson_id: null });
      }
    }
    res.json(rows);
  } catch (error) {
    console.error('Error fetching enrollments:', error);
    res.status(500).json({ error: 'Failed to fetch enrollments' });
  }
});

// ============ User: enrollment status for a course ============
router.get('/status/:courseId', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    const { courseId } = req.params;
    const userId = req.userId;
    const result = await pool.query(`SELECT * FROM course_enrollments WHERE user_id = $1 AND course_id = $2`, [userId, courseId]);
    if (result.rows.length === 0) return res.json({ enrolled: false, status: null });
    res.json({ enrolled: true, ...result.rows[0] });
  } catch (error) {
    console.error('Error fetching enrollment status:', error);
    res.status(500).json({ error: 'Failed to fetch enrollment status' });
  }
});

// ============ User: update learning progress (must own the course) ============
router.put('/:id/progress', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    const { id } = req.params;
    const userId = req.userId!;
    const { completed_lesson_id, last_lesson_id } = req.body;
    // 074: รับเฉพาะ id ที่เป็นจำนวนเต็มบวก (ไม่ส่ง/ว่าง = ไม่แตะค่าเดิม) — undefined = รูปแบบผิด
    const toId = (v: unknown): number | null | undefined => {
      if (v === undefined || v === null || v === '') return null;
      const n = Number(v);
      return Number.isInteger(n) && n > 0 ? n : undefined;
    };
    const lastId = toId(last_lesson_id);
    const doneId = toId(completed_lesson_id);
    if (lastId === undefined || doneId === undefined) return res.status(400).json({ error: 'รหัสบทเรียนไม่ถูกต้อง' });

    const enrollmentResult = await pool.query(`
      SELECT e.*, c.total_lessons FROM course_enrollments e
      JOIN courses c ON e.course_id = c.id
      WHERE e.id = $1 AND e.user_id = $2 AND (e.status = 'approved' OR $3 = true)
    `, [id, userId, req.isAdmin === true]);
    if (enrollmentResult.rows.length === 0) return res.status(403).json({ error: 'ยังไม่ได้เป็นเจ้าของคอร์สนี้' });
    const enrollment = enrollmentResult.rows[0];
    // 074: บทต้องมีจริง เปิดอยู่ และอยู่ในคอร์สนี้ — กันที่คั่นหน้าค้าง/ข้ามคอร์สถูกเขียนกลับเข้ามา
    const wanted = [...new Set([lastId, doneId].filter((n): n is number => n != null))];
    if (wanted.length > 0) {
      const valid = await validLessonIds(pool, Number(enrollment.course_id), wanted);
      if (!wanted.every((n) => valid.has(n))) {
        return res.status(400).json({ error: 'ไม่พบบทเรียนนี้ในคอร์ส (อาจถูกลบหรือปิดไปแล้ว)' });
      }
    }
    const completedLessons: number[] = (enrollment.completed_lessons || []).map(Number);
    if (doneId != null && !completedLessons.includes(doneId)) completedLessons.push(doneId);
    const totalLessons = Math.max(Number(enrollment.total_lessons) || 0, 1);
    // ไม่เกิน 100 — บทถูกลบหลังเรียนจบไปแล้ว จำนวนที่จบอาจมากกว่าจำนวนบทปัจจุบัน
    const progressPercent = Math.min(100, Math.round((completedLessons.length / totalLessons) * 100));
    const result = await pool.query(`
      UPDATE course_enrollments SET
        completed_lessons = $1,
        last_lesson_id = COALESCE($2, last_lesson_id),
        -- 074: จำ "ลำดับบท" ไว้ด้วย — บทถูกลบ/แทนที่เมื่อไหร่ยังรู้ว่าค้างอยู่บทที่เท่าไหร่
        last_lesson_order = COALESCE((SELECT lesson_order FROM lessons WHERE id = $2), last_lesson_order),
        progress_percent = $3,
        updated_at = CURRENT_TIMESTAMP
      WHERE id = $4 RETURNING *
    `, [completedLessons, lastId, progressPercent, id]);
    res.json(result.rows[0]);
  } catch (error) {
    console.error('Error updating progress:', error);
    res.status(500).json({ error: 'Failed to update progress' });
  }
});

// =====================  ADMIN ENROLLMENT (purchase approval)  =====================

router.get('/admin/all', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const { status, course_id, search, limit = 50, offset = 0 } = req.query;
    let where = ` WHERE 1=1`;
    const params: any[] = [];
    let i = 1;
    if (status) { where += ` AND e.status = $${i}`; params.push(status); i++; }
    if (course_id) { where += ` AND e.course_id = $${i}`; params.push(course_id); i++; }
    if (search) { where += ` AND u.email ILIKE $${i}`; params.push(`%${search}%`); i++; }
    // count query JOINs users too so the u.email search filter is valid + count matches
    const countResult = await pool.query(`SELECT COUNT(*)::int AS total FROM course_enrollments e JOIN users u ON e.user_id = u.id${where}`, params);
    const result = await pool.query(`
      SELECT e.*, u.email as user_email, c.name as course_name, c.slug as course_slug, c.price, c.discount_price,
             approver.email as approved_by_email,
             -- 067: เจ้าของโค้ดที่ใช้ (id snapshot) — แสดงได้แม้เจ้าของเปลี่ยนโค้ดไปแล้ว
             ru.email as referrer_email,
             -- 069: โค้ดส่วนลดของแอดมิน (funnel)
             ac.code as admin_code, ac.label as admin_code_label
      FROM course_enrollments e
      JOIN users u ON e.user_id = u.id
      JOIN courses c ON e.course_id = c.id
      LEFT JOIN users approver ON e.approved_by = approver.id
      LEFT JOIN users ru ON e.referrer_user_id = ru.id
      LEFT JOIN admin_codes ac ON e.admin_code_id = ac.id
      ${where}
      ORDER BY e.updated_at DESC LIMIT $${i} OFFSET $${i + 1}
    `, [...params, limit, offset]);
    res.json({ enrollments: result.rows, total: countResult.rows[0].total, limit: parseInt(limit as string), offset: parseInt(offset as string) });
  } catch (error) {
    console.error('Error fetching admin enrollments:', error);
    res.status(500).json({ error: 'Failed to fetch enrollments' });
  }
});

router.get('/admin/stats', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const result = await pool.query(`
      SELECT
        COUNT(*) FILTER (WHERE status = 'pending')  AS pending_count,
        COUNT(*) FILTER (WHERE status = 'approved') AS approved_count,
        COUNT(*) FILTER (WHERE status = 'rejected') AS rejected_count,
        COUNT(*) AS total_count
      FROM course_enrollments
    `);
    res.json(result.rows[0]);
  } catch (error) {
    console.error('Error fetching enrollment stats:', error);
    res.status(500).json({ error: 'Failed to fetch stats' });
  }
});

router.put('/admin/:id/approve', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const { id } = req.params;
    const result = await pool.query(`
      UPDATE course_enrollments SET status='approved', approved_by=$1, approved_at=CURRENT_TIMESTAMP, rejection_reason=NULL, updated_at=CURRENT_TIMESTAMP
      WHERE id=$2 AND status='pending' RETURNING *
    `, [req.userId, id]);
    if (result.rows.length === 0) return res.status(404).json({ error: 'Enrollment not found or already processed' });
    await settleAffiliateOnApprove(result.rows[0]);
    res.json({ message: 'Enrollment approved', enrollment: result.rows[0] });
  } catch (error) {
    console.error('Error approving enrollment:', error);
    res.status(500).json({ error: 'Failed to approve enrollment' });
  }
});

router.put('/admin/:id/reject', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const { id } = req.params;
    const { reason } = req.body;
    const result = await pool.query(`
      UPDATE course_enrollments SET status='rejected', rejection_reason=$1, updated_at=CURRENT_TIMESTAMP
      WHERE id=$2 AND status='pending' RETURNING *
    `, [reason || null, id]);
    if (result.rows.length === 0) return res.status(404).json({ error: 'Enrollment not found or already processed' });
    res.json({ message: 'Enrollment rejected', enrollment: result.rows[0] });
  } catch (error) {
    console.error('Error rejecting enrollment:', error);
    res.status(500).json({ error: 'Failed to reject enrollment' });
  }
});

router.put('/admin/:id/revoke', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const { id } = req.params;
    const { reason } = req.body;
    const result = await pool.query(`
      UPDATE course_enrollments SET status='rejected', rejection_reason=$1, updated_at=CURRENT_TIMESTAMP
      WHERE id=$2 AND status='approved' RETURNING *
    `, [reason || 'ถูกเพิกถอนสิทธิ์โดยแอดมิน', id]);
    if (result.rows.length === 0) return res.status(404).json({ error: 'Enrollment not found or not approved' });
    // R8: เพิกถอนสิทธิ์ = ยกเลิกค่าคอมของคำสั่งซื้อนี้ (pending → cancelled · จ่ายแล้ว → clawback)
    let commissionsCancelled: Awaited<ReturnType<typeof cancelCommissionsBySource>> = [];
    try {
      commissionsCancelled = await cancelCommissionsBySource(
        `course_${result.rows[0].id}`, `revoke enrollment: ${reason || 'ถูกเพิกถอนสิทธิ์โดยแอดมิน'}`, req.userId ?? null);
    } catch (e) {
      console.error(`[Affiliate][ALERT] cancel commission FAILED for course enrollment #${id}:`, e);
    }
    res.json({ message: 'Enrollment revoked', enrollment: result.rows[0], commissions_cancelled: commissionsCancelled });
  } catch (error) {
    console.error('Error revoking enrollment:', error);
    res.status(500).json({ error: 'Failed to revoke enrollment' });
  }
});

router.post('/admin/bulk-approve', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const { enrollment_ids } = req.body;
    if (!Array.isArray(enrollment_ids) || enrollment_ids.length === 0) {
      return res.status(400).json({ error: 'enrollment_ids must be a non-empty array' });
    }
    const result = await pool.query(`
      UPDATE course_enrollments SET status='approved', approved_by=$1, approved_at=CURRENT_TIMESTAMP, rejection_reason=NULL, updated_at=CURRENT_TIMESTAMP
      WHERE id = ANY($2) AND status='pending' RETURNING id, user_id, course_id, paid_amount, refcode, referrer_user_id, admin_code_id
    `, [req.userId, enrollment_ids]);
    for (const row of result.rows) {
      await settleAffiliateOnApprove(row);
    }
    res.json({ message: `${result.rowCount} enrollments approved`, approved_ids: result.rows.map(r => r.id) });
  } catch (error) {
    console.error('Error bulk approving enrollments:', error);
    res.status(500).json({ error: 'Failed to approve enrollments' });
  }
});

// ============ Admin: เปิด / แก้สิทธิ์รายคอร์ส รายโปรแกรมให้ลูกค้าคนหนึ่ง (services/adminProductApproval.ts) ============
router.get('/admin/users/:userId/products', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const userId = Number(req.params.userId);
    if (!isDbId(userId)) return res.status(400).json({ error: 'รหัสลูกค้าไม่ถูกต้อง' });
    // สถานะสมาชิกไว้เตือนแอดมินว่าลูกค้าเข้าได้อยู่แล้ว — ตัวเดียวกับที่ใช้ตัดสินสิทธิ์จริง
    const [products, { active, isYearly }] = await Promise.all([listApprovableProducts(pool, userId), getMembership(userId)]);
    res.json({ products, membership: { active, isYearly } });
  } catch (error) {
    console.error('Error listing products for user:', error);
    res.status(500).json({ error: 'โหลดรายการไม่สำเร็จ' });
  }
});

const SAVE_PRODUCTS_ERRORS = {
  USER_NOT_FOUND: { status: 404, error: 'ไม่พบลูกค้าคนนี้' },
  NOT_SELLABLE: { status: 400, error: 'มีรายการที่ปิดขายไปแล้ว เลือกใหม่อีกครั้ง' },
  NOT_CANCELLABLE: { status: 400, error: 'มีรายการที่ลูกค้าซื้อเองผ่านเว็บ ต้องเพิกถอนที่หน้าอนุมัติสมัครเรียน' },
} as const;

// course_ids = รายการที่อนุมัติ · cancel_ids = รายการที่เคยอนุมัติผิด (ส่งอย่างใดอย่างหนึ่งหรือทั้งคู่)
router.post('/admin/users/:userId/products', authenticate, async (req: AuthRequest, res: Response) => {
  try {
    if (!req.isAdmin) return res.status(403).json({ error: 'Admin access required' });
    const userId = Number(req.params.userId);
    const parseIds = (raw: unknown) => (raw === undefined || (Array.isArray(raw) && raw.length === 0) ? [] : parseCourseIds(raw));
    const courseIds = parseIds(req.body?.course_ids);
    const cancelIds = parseIds(req.body?.cancel_ids);
    if (!isDbId(userId) || !courseIds || !cancelIds || courseIds.length + cancelIds.length === 0
        || cancelIds.some((id) => courseIds.includes(id))) {
      return res.status(400).json({ error: 'เลือกรายการที่จะอนุมัติหรือยกเลิกก่อน' });
    }
    const isMember = cancelIds.length > 0 && (await getMembership(userId)).active;
    const result = await saveProducts(pool, { userId, courseIds, cancelIds, isMember, adminId: req.userId! });
    if (!result.ok) {
      const { status, error } = SAVE_PRODUCTS_ERRORS[result.reason];
      return res.status(status).json({ error, errorCode: result.reason });
    }
    const approved = result.approved.map(({ name, amount, enrollment }) => ({ course_id: Number(enrollment.course_id), name, amount }));
    console.log(`[Enrollments][AUDIT] approve products user=${userId} approved=[${approved.map((p) => `${p.course_id}:฿${p.amount}`).join(', ')}] skipped=[${result.skipped.join(', ')}] cancelled=[${result.cancelled.map((p) => `${p.course_id}:฿${p.amount}→${p.became}`).join(', ')}] by admin ${req.userId} (${req.userEmail})`);
    for (const { enrollment } of result.approved) await settleAffiliateOnApprove(enrollment);
    res.json({ approved, skipped: result.skipped, cancelled: result.cancelled });
  } catch (error) {
    console.error('Error saving products for user:', error);
    res.status(500).json({ error: 'บันทึกไม่สำเร็จ ลองใหม่อีกครั้ง' });
  }
});

export default router;
