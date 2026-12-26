import type { Db } from './desktopAppAccess.js';
import { isComingSoon, loadMvStudioEnrollment, mvstudioEdition, shapeMvStudioProduct, type MvStudioUserRow } from './mvstudioAccess.js';

const SLUG = 'vdo-eng-post';
export const thaimartKey = process.env.AFFILIATE_LINK_POST_WIN_KEY?.trim()
  || 'affiliate-link-post/windows/0.1.4.zip';
export const shopeeKey = process.env.SHOPEE_AFFILIATE_AUTO_WIN_KEY?.trim()
  || 'shopee-affiliate-auto/windows/latest.zip';
type PostProgram = typeof SLUG | 'affiliate-link-post' | 'shopee-affiliate-auto';

async function viewer(db: Db, userId?: number, slug: PostProgram = SLUG) {
  if (!userId) return null;
  const result = await db.query('SELECT id, email, is_admin, is_super_admin FROM users WHERE id = $1', [userId]);
  const user = result.rows[0] as MvStudioUserRow | undefined;
  return user ? { id: user.id, edition: await mvstudioEdition(db, user, slug) } : null;
}

export async function motionProduct(db: Db, userId?: number, slug: PostProgram = SLUG) {
  if (isComingSoon(slug)) return null;
  const result = await db.query(
    `SELECT id, slug, name, price, discount_price, is_free, auto_approve_slip
       FROM courses WHERE slug = $1 AND content_type = 'program' AND is_active
         AND NOT is_free AND COALESCE(discount_price, price) > 0`, [slug]);
  const item = result.rows[0];
  if (!item) return null;
  const account = await viewer(db, userId, slug);
  return shapeMvStudioProduct(item, account && {
    edition: account.edition,
    enrollment: await loadMvStudioEnrollment(db, account.id, item.id),
  });
}

export async function motionDownload(db: Db, userId: number, key: string,
  sign: (key: string, ttl: number) => Promise<string>, size: (key: string) => Promise<number | null>,
  slug: PostProgram = SLUG) {
  if ((await viewer(db, userId, slug))?.edition !== 'full') {
    return { status: 403, body: { error: 'บัญชีนี้ยังไม่มีสิทธิ์ดาวน์โหลด' } };
  }
  if (!(await size(key))) return { status: 404, body: { error: 'ยังไม่มีไฟล์ติดตั้งให้ดาวน์โหลด' } };
  return { status: 200, body: { url: await sign(key, 600) } };
}

/** Update feed (GET /api/programs/<slug>/version): the same paid access as the download. */
export async function motionCanUpdate(db: Db, userId: number, slug: PostProgram = SLUG) {
  return (await viewer(db, userId, slug))?.edition === 'full';
}
