// สิทธิ์ใช้ MV Studio (โปรแกรม desktop · ตัวติดตั้งสาธารณะตัวเดียว = รุ่นฟรี) ของบัญชี Triple School
//
//   กติกา ธ.ค. 2026
//     ฟรี  : (แอปรุ่น 1.x เท่านั้น) บัญชี school ทุกคนล็อกอินเข้าแอปได้ · อัปเดตผ่าน GET /api/mvstudio/version/app
//            ตั้งแต่รุ่น 2.x แอปใช้ได้เฉพาะ full: คนที่ไม่มีสิทธิ์ไม่ได้ไฟล์รุ่น 2.x (isPaidOnlyRelease) จึงใช้ 1.x ต่อได้
//     full : (ก) ซื้อคอร์ส MV Studio (ขายเป็น "คอร์ส" 990 บาท · slug จาก MVSTUDIO_COURSE_SLUG ไม่ตั้ง = 'mv-studio')
//                = มีแถว course_enrollments ของคอร์สนั้นที่ status 'approved'
//            (ข) สมาชิกรายปีที่ยัง active (รายเดือนไม่ได้) — ตัดสินด้วย services/membership.getMembership().isYearly
//                ตัวเดียวกับสิทธิ์ดาวน์โหลด Ebook: วันหมดจาก users.subscription_expires_at + ชนิดแผนจาก
//                subscriptions.plan_type (ทุกทางที่ให้สิทธิ์สมาชิกเขียนแถวนี้: ตรวจสลิปอัตโนมัติ / แอดมินต่ออายุ /
//                แอดมินเปลี่ยนแผน) · หมดปีแล้ว = กลับเป็น free เอง
//            (ค) เป็นแอดมิน
//            → แอปโหลด "pro pack" เองผ่าน GET /api/mvstudio/version/pro (คนที่ยังไม่ซื้อได้ 403 NOT_PURCHASED)
//   ⚠️ ไม่นับแถว source='subscription' — แถวนั้น routes/courses.ts สร้างให้สมาชิกอัตโนมัติแค่ "เปิดหน้าคอร์ส"
//      และไม่ถูกถอนเมื่อสมาชิกหมด → ถ้านับ สมาชิกที่เคยเปิดหน้าคอร์สจะได้รุ่น full ถาวรโดยไม่ได้จ่าย 990
//   ตาราง desktop_app_access (migration 078) app_key 'mvstudio' เก็บเครื่องที่ถือเซสชัน (services/desktopAppAccess.ts)
//
//   ฟังก์ชันที่รับ `db` ทดสอบได้โดยไม่ต่อ DB (routes/__tests__/mvstudio.test.ts ยัด DB ปลอม)
import type { Pool } from 'pg';
import type { Db } from './desktopAppAccess.js';
import { getMembership } from './membership.js';

export const MVSTUDIO_APP_KEY = 'mvstudio';
/** app_key ของ channel อัปเดต (desktop_app_versions + S3 prefix) */
export const MVSTUDIO_APP_CHANNEL = { app: 'mvstudio', manifestPrefix: 'mvstudio/app' } as const;
export const MVSTUDIO_PRO_CHANNEL = { app: 'mvstudio-pro', manifestPrefix: 'mvstudio/pro' } as const;
export const DEFAULT_MVSTUDIO_COURSE_SLUG = 'mv-studio';
/** หน้าโปรแกรมบนเว็บ (ซื้อ / ดูสถานะ / ดาวน์โหลด) — ตรงกับ BUY_URL ในแอป (programs/mv-studio/start.py) */
export const MVSTUDIO_PAGE_URL = 'https://www.triple-school.com/programs/mv-studio';
/** ตั้งแต่รุ่นหลักนี้ แอปใช้ได้เฉพาะบัญชีที่มีสิทธิ์ (ไม่มีรุ่นฟรี) → ไฟล์รุ่นนี้ขึ้นไปแจกเฉพาะบัญชีนั้น */
export const MVSTUDIO_PAID_ONLY_MAJOR = 2;

/** รุ่นที่ปล่อยอยู่ใช้ได้เฉพาะบัญชีที่มีสิทธิ์ไหม — อ่านเลขรุ่นไม่ได้ = ถือว่าเป็นรุ่นเดิม */
export function isPaidOnlyRelease(latest: unknown): boolean {
  const major = /^v?(\d+)(?:\.|$)/i.exec(String(latest ?? '').trim())?.[1];
  return major !== undefined && Number(major) >= MVSTUDIO_PAID_ONLY_MAJOR;
}

export type MvStudioEdition = 'free' | 'full';

export interface MvStudioUserRow {
  id: number;
  email: string;
  is_admin: boolean | null;
  is_super_admin: boolean | null;
}

/** คอลัมน์ที่ route ต้องใช้ — อ่าน is_guide_admin ผ่าน to_jsonb แบบเดียวกับ routes/auth.ts (คอลัมน์อาจยังไม่มี) */
export const MVSTUDIO_USER_COLUMNS = `
  id, email, password_hash, is_admin, is_approved,
  COALESCE(is_super_admin, false) AS is_super_admin,
  COALESCE((to_jsonb(users.*) ->> 'is_guide_admin')::boolean, false) AS is_guide_admin`;

/** slug ของคอร์สที่ปลดล็อกรุ่น full — อ่านทุกครั้ง (เปลี่ยน env แล้วไม่ต้อง restart โค้ดส่วนนี้) */
export function mvstudioCourseSlug(env: NodeJS.ProcessEnv = process.env): string {
  const slug = (env.MVSTUDIO_COURSE_SLUG || '').trim();
  return slug || DEFAULT_MVSTUDIO_COURSE_SLUG;
}

export function isAdminRow(row: Pick<MvStudioUserRow, 'is_admin' | 'is_super_admin'>): boolean {
  return row.is_admin === true || row.is_super_admin === true;
}

/**
 * ซื้อคอร์สแล้วจริง (อนุมัติแล้ว ไม่ใช่สิทธิ์สมาชิกอัตโนมัติ) — ไม่สนว่าคอร์สยังเปิดขายอยู่ไหม
 * (ปิดคอร์สทีหลัง คนที่ซื้อไปแล้วต้องไม่เสียรุ่น full)
 */
export async function hasPurchasedMvStudio(db: Db, userId: number, slug: string = mvstudioCourseSlug()): Promise<boolean> {
  const r = await db.query(
    `SELECT 1 FROM course_enrollments e
       JOIN courses c ON c.id = e.course_id
      WHERE e.user_id = $1 AND c.slug = $2 AND e.status = 'approved'
        AND COALESCE(e.source, 'purchase') <> 'subscription'
      LIMIT 1`,
    [userId, slug]
  );
  return r.rows.length > 0;
}

/** สมาชิกรายปีที่ยังไม่หมด — รายเดือน / หมดอายุ / ไม่มีแถว subscriptions = false */
export async function isActiveYearlyMember(db: Db, userId: number): Promise<boolean> {
  const membership = await getMembership(userId, db as unknown as Pool);
  return membership.active && membership.isYearly;
}

/**
 * โปรแกรมที่ทำเสร็จแล้วแต่ยังไม่เปิดขาย: แอดมินใช้ได้คนเดียว (ลองล็อกอิน ดาวน์โหลด อัปเดต คลัง Template)
 * สมาชิกรายปีและคนที่มีแถวซื้อยังได้ 'free' · ซื้อไม่ได้แม้แถว courses ถูกเปิดขายโดยพลาด
 * เปิดขาย = ลบ slug ออกจากรายการนี้ + สร้างแถว courses (แบบ migration 088)
 */
export const COMING_SOON_PROGRAMS: readonly string[] = ['shopee-affiliate-auto'];

export function isComingSoon(slug: string | null | undefined): boolean {
  return !!slug && COMING_SOON_PROGRAMS.includes(slug);
}

/** กติกาเดียวใช้ทั้ง /auth/* (user.edition), ดาวน์โหลด, /version และสิทธิ์อ่านคลัง Template */
export async function mvstudioEdition(db: Db, row: MvStudioUserRow, slug = mvstudioCourseSlug()): Promise<MvStudioEdition> {
  if (isAdminRow(row)) return 'full';
  if (isComingSoon(slug)) return 'free';
  if (await hasPurchasedMvStudio(db, row.id, slug)) return 'full';
  return (await isActiveYearlyMember(db, row.id)) ? 'full' : 'free';
}

/** รูปที่แอปอ่าน — {id, email, edition} เท่านั้น (สัญญากับ client: programs/mv-studio) */
export function shapeMvStudioUser(row: MvStudioUserRow, edition: MvStudioEdition) {
  return { id: row.id, email: row.email, edition };
}

export async function buildMvStudioUser(db: Db, row: MvStudioUserRow) {
  return shapeMvStudioUser(row, await mvstudioEdition(db, row));
}

// ---- สินค้า "MV Studio ตัวเต็ม" สำหรับการ์ดซื้อในหน้า /programs/mv-studio (GET /api/mvstudio/product) ----------
//   แถว courses slug = MVSTUDIO_COURSE_SLUG (content_type 'program' · migration 081) — ซื้อผ่าน
//   POST /api/enrollments/:courseId/enroll ตัวเดียวกับคอร์ส (สลิป + Thunder auto-approve + ค่าคอม)

export interface MvStudioProductRow {
  id: number;
  slug: string;
  name: string;
  price: number | string | null;
  discount_price: number | string | null;
  is_free: boolean | null;
  auto_approve_slip: boolean | null;
}

/** แถวสินค้าที่เปิดขายอยู่ — null = ยังไม่ได้สร้าง/ปิดขาย */
export async function loadMvStudioProduct(db: Db, slug: string = mvstudioCourseSlug()): Promise<MvStudioProductRow | null> {
  const r = await db.query(
    `SELECT id, slug, name, price, discount_price, is_free, auto_approve_slip
       FROM courses WHERE slug = $1 AND is_active = true`,
    [slug]
  );
  return (r.rows[0] as MvStudioProductRow | undefined) ?? null;
}

/** คำสั่งซื้อของบัญชีนี้ (ถ้ามี) — การ์ดใช้บอกสถานะ "รอตรวจสลิป" / "ถูกปฏิเสธ" และ prefill โค้ด/ยอดเดิมตอนส่งใหม่ */
export async function loadMvStudioEnrollment(db: Db, userId: number, courseId: number) {
  const r = await db.query(
    `SELECT status, paid_amount, refcode, rejection_reason
       FROM course_enrollments WHERE user_id = $1 AND course_id = $2`,
    [userId, courseId]
  );
  const row = r.rows[0];
  if (!row) return null;
  return {
    status: String(row.status),
    paid_amount: row.paid_amount != null ? Number(row.paid_amount) : null,
    refcode: (row.refcode as string | null) ?? null,
    rejection_reason: (row.rejection_reason as string | null) ?? null,
  };
}

const num = (v: number | string | null): number | null => (v == null ? null : Number(v));

/** body ของ /product — ไม่ล็อกอิน: owned=false, edition=null, enrollment=null */
export function shapeMvStudioProduct(
  product: MvStudioProductRow,
  viewer: { edition: MvStudioEdition; enrollment: Awaited<ReturnType<typeof loadMvStudioEnrollment>> } | null
) {
  return {
    courseId: product.id,
    slug: product.slug,
    name: product.name,
    price: num(product.price) ?? 0,
    discountPrice: num(product.discount_price),
    isFree: product.is_free === true,
    autoApprove: product.auto_approve_slip === true,
    loggedIn: viewer != null,
    owned: viewer?.edition === 'full',
    edition: viewer?.edition ?? null,
    enrollment: viewer?.enrollment ?? null,
  };
}
