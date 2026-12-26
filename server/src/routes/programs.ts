/**
 * Program tutorial clips (/programs/:slug). Mounted at /api/programs.
 *
 * The programs themselves (name, features, download buttons) stay hardcoded in
 * src/components/programs/programsData.ts; only the clips are admin-managed, so
 * a new clip goes live without a frontend deploy. Rows are keyed by slug.
 *
 * Reading is public — the detail page is open to visitors who are not logged in.
 * Writing is admin-only.
 */
import { Router, Response } from 'express';
import type { PoolClient } from 'pg';
import pool from '../db.js';
import { authenticate, optionalAuth, requireAdmin, AuthRequest } from '../middleware/auth.js';
import { motionCanUpdate, motionDownload, motionProduct, shopeeKey, thaimartKey } from '../services/autoMotionPost.js';
import { getFileSize, getObjectBuffer, getSignedFileUrl } from '../utils/s3.js';
import { MOTION_MANIFEST, SHOPEE_MANIFEST, THAIMART_MANIFEST, readMotionManifest } from './mvstudioFeedback.js';
import { desktopVersionHandler } from './desktopVersion.js';
import { isComingSoon } from '../services/mvstudioAccess.js';
import { isProgramSlug, parseVideoId, readProgramVideoBody, PROGRAM_VIDEOS_MAX } from '../utils/programVideos.js';
import motionAuth, { shopeeAuth, thaimartAuth } from './motionAuth.js';

const router = Router();
router.use('/vdo-eng-post/auth', motionAuth);
router.use('/affiliate-link-post/auth', thaimartAuth);
router.use('/shopee-affiliate-auto/auth', shopeeAuth);
const motionKey = process.env.VDO_ENG_POST_WIN_KEY?.trim() || 'vdo-eng-post/windows/latest.zip';
// In-app updates, like MV Studio: publish.py puts a build in vdo-eng-post/staging/, the owner presses
// 🚀 ปล่อยอัพเดท in the email (routes/mvstudioFeedback.ts), and the released manifest (program_live_release)
// is what the app reads here and what the website's download button serves. Telemetry app_key 'vdo-eng-post'.
const readMotion = (key: string) => readMotionManifest(pool, getObjectBuffer, key);
const feedDeps = { readObject: readMotion, signUrl: getSignedFileUrl, db: pool };
const motionFeed = desktopVersionHandler({ app: 'vdo-eng-post' }, feedDeps);
// Thaimart 0.1.5+ asks the same way (updater.py); telemetry app_key 'affiliate-link-post'.
const thaimartFeed = desktopVersionHandler({ app: 'affiliate-link-post' }, feedDeps);
// Not on sale yet (COMING_SOON_PROGRAMS in services/mvstudioAccess.ts): /product is 404, /download and /version admins only.
const shopeeFeed = desktopVersionHandler({ app: 'shopee-affiliate-auto' }, feedDeps);

/** A key the released manifest names, when it is this program's own file of that kind. */
async function releasedKey(app: string, manifestKey: string, pick: (manifest: any) => unknown, extension: string): Promise<string | null> {
  const raw = await readMotion(manifestKey);
  try {
    const key = raw && pick(JSON.parse(raw.toString('utf8')));
    if (typeof key === 'string' && key.startsWith(`${app}/`) && key.endsWith(extension)) return key;
  } catch { /* legacy or broken manifest: fall back */ }
  return null;
}
/** The released zip of a program; before its first release, the zip uploaded by hand (fallback). */
const releasedZipKey = async (app: string, manifestKey: string, fallback: string): Promise<string> =>
  await releasedKey(app, manifestKey, (m) => m?.key, '.zip') ?? fallback;
const motionZipKey = () => releasedZipKey('vdo-eng-post', MOTION_MANIFEST, motionKey);
/** What a new Thaimart buyer downloads: the released build, else AFFILIATE_LINK_POST_WIN_KEY. */
export const thaimartZipKey = () => releasedZipKey('affiliate-link-post', THAIMART_MANIFEST, thaimartKey);
/** A new Shopee customer downloads the installer (manifest.setup), else the released zip, else SHOPEE_AFFILIATE_AUTO_WIN_KEY.
 *  updater.py keeps taking the zip: /version reads the manifest's own `key`. */
export const shopeeInstallerKey = async () => await releasedKey('shopee-affiliate-auto', SHOPEE_MANIFEST, (m) => m?.setup?.key, '.exe')
  ?? releasedZipKey('shopee-affiliate-auto', SHOPEE_MANIFEST, shopeeKey);

const postProducts = [
  { slug: 'vdo-eng-post', name: 'Auto Motion Post', zipKey: motionZipKey },
  { slug: 'affiliate-link-post', name: 'Thaimart Affiliate Auto', zipKey: thaimartZipKey },
  { slug: 'shopee-affiliate-auto', name: 'Shopee Affiliate Auto', zipKey: shopeeInstallerKey },
] as const;

for (const { slug, name, zipKey } of postProducts) {
  router.get(`/${slug}/product`, optionalAuth, async (req: AuthRequest, res: Response) => {
    res.set('Cache-Control', 'no-store');
    try {
      const item = await motionProduct(pool, req.userId, slug);
      if (!item) return res.status(404).json({ error: `ยังไม่เปิดขาย ${name}` });
      return res.json({ ...item, downloadReady: !!(await getFileSize(await zipKey())) });
    } catch (err) {
      console.error('[programs]', name, 'product failed', err);
      return res.status(500).json({ error: 'โหลดข้อมูลโปรแกรมไม่สำเร็จ' });
    }
  });

  router.get(`/${slug}/download`, authenticate, async (req: AuthRequest, res: Response) => {
    res.set('Cache-Control', 'no-store');
    try {
      const result = await motionDownload(pool, req.userId!, await zipKey(), getSignedFileUrl, getFileSize, slug);
      return res.status(result.status).json(result.body);
    } catch (err) {
      console.error('[programs]', name, 'download failed', err);
      return res.status(500).json({ error: 'สร้างลิงก์ดาวน์โหลดไม่สำเร็จ' });
    }
  });
}

const updateFeeds = [
  { slug: 'vdo-eng-post', name: 'Auto Motion Post', feed: motionFeed },
  { slug: 'affiliate-link-post', name: 'Thaimart Affiliate Auto', feed: thaimartFeed },
  { slug: 'shopee-affiliate-auto', name: 'Shopee Affiliate Auto', feed: shopeeFeed },
] as const;

for (const { slug, name, feed } of updateFeeds) {
  router.get(`/${slug}/version`, authenticate, async (req: AuthRequest, res: Response) => {
    try {
      if (!(await motionCanUpdate(pool, req.userId!, slug))) {
        res.set('Cache-Control', 'no-store');
        return res.status(403).json({ error: `บัญชีนี้ยังไม่มีสิทธิ์อัปเดต ${name}`, code: 'NOT_PURCHASED' });
      }
      return await feed(req, res);
    } catch (err) {
      console.error('[programs]', name, 'version failed', err);
      return res.status(500).json({ error: 'ตรวจรุ่นใหม่ไม่สำเร็จ' });
    }
  });
}

/** links = manual buttons under the clip: [{ label, url }] (migration 076) */
const VIDEO_COLUMNS = `id, program_slug, title, url, links, is_active, display_order`;

/** Public — active clips for one program, in display order. A program not on sale yet shows its clips to admins only. */
router.get('/:slug/videos', optionalAuth, async (req: AuthRequest, res: Response) => {
  const { slug } = req.params;
  if (!isProgramSlug(slug)) return res.status(400).json({ error: 'Invalid program' });
  if (isComingSoon(slug) && !req.isAdmin) return res.json([]);

  try {
    const result = await pool.query(
      `SELECT ${VIDEO_COLUMNS} FROM program_videos
        WHERE program_slug = $1 AND is_active = true
        ORDER BY display_order ASC, id ASC`,
      [slug]
    );
    res.json(result.rows);
  } catch (err: any) {
    console.error('[programs] list videos failed:', err?.message);
    res.status(500).json({ error: 'Failed to load program videos' });
  }
});

/** Admin — every clip of one program, hidden ones included. */
router.get('/:slug/videos/admin', authenticate, requireAdmin, async (req: AuthRequest, res: Response) => {
  const { slug } = req.params;
  if (!isProgramSlug(slug)) return res.status(400).json({ error: 'Invalid program' });

  try {
    const result = await pool.query(
      `SELECT ${VIDEO_COLUMNS}, created_at, updated_at FROM program_videos
        WHERE program_slug = $1
        ORDER BY display_order ASC, id ASC`,
      [slug]
    );
    res.json(result.rows);
  } catch (err: any) {
    console.error('[programs] admin list videos failed:', err?.message);
    res.status(500).json({ error: 'Failed to load program videos' });
  }
});

router.post('/:slug/videos', authenticate, requireAdmin, async (req: AuthRequest, res: Response) => {
  const { slug } = req.params;
  if (!isProgramSlug(slug)) return res.status(400).json({ error: 'Invalid program' });

  const { error, values } = readProgramVideoBody(req.body);
  if (error || !values) return res.status(400).json({ error });

  let client: PoolClient | undefined;
  try {
    client = await pool.connect();
    await client.query('BEGIN');
    // Serialise creates per program: without it, two saves at once both pass the
    // cap check and land on the same display_order.
    await client.query('SELECT pg_advisory_xact_lock(hashtext($1))', [`program_videos:${slug}`]);
    const stats = await client.query(
      `SELECT COUNT(*)::int AS count, COALESCE(MAX(display_order), -1) + 1 AS next
         FROM program_videos WHERE program_slug = $1`,
      [slug]
    );
    if (stats.rows[0].count >= PROGRAM_VIDEOS_MAX) {
      await client.query('ROLLBACK');
      return res.status(400).json({ error: `ใส่คลิปได้สูงสุด ${PROGRAM_VIDEOS_MAX} คลิปต่อโปรแกรม` });
    }

    // New clips land at the end of the list.
    const result = await client.query(
      `INSERT INTO program_videos (program_slug, title, url, is_active, display_order, links)
       VALUES ($1, $2, $3, $4, $5, $6::jsonb)
       RETURNING ${VIDEO_COLUMNS}`,
      [slug, values.title, values.url, values.is_active, stats.rows[0].next, JSON.stringify(values.links ?? [])]
    );
    await client.query('COMMIT');
    console.log(`[AUDIT] program video ${result.rows[0].id} created for ${slug} by user ${req.userId}`);
    res.status(201).json(result.rows[0]);
  } catch (err: any) {
    await client?.query('ROLLBACK').catch(() => undefined);
    console.error('[programs] create video failed:', err?.message);
    res.status(500).json({ error: 'Failed to create program video' });
  } finally {
    client?.release();
  }
});

router.put('/videos/:id', authenticate, requireAdmin, async (req: AuthRequest, res: Response) => {
  const id = parseVideoId(req.params.id);
  if (id === null) return res.status(400).json({ error: 'Invalid id' });

  const { error, values } = readProgramVideoBody(req.body);
  if (error || !values) return res.status(400).json({ error });

  try {
    const result = await pool.query(
      `UPDATE program_videos
          SET title = $1, url = $2, is_active = $3, updated_at = NOW(),
              -- no links in the body (older admin page / other caller) → keep the stored ones
              links = COALESCE($5::jsonb, links)
        WHERE id = $4
        RETURNING ${VIDEO_COLUMNS}`,
      [values.title, values.url, values.is_active, id, values.links ? JSON.stringify(values.links) : null]
    );
    if (result.rowCount === 0) return res.status(404).json({ error: 'Video not found' });
    res.json(result.rows[0]);
  } catch (err: any) {
    console.error('[programs] update video failed:', err?.message);
    res.status(500).json({ error: 'Failed to update program video' });
  }
});

router.delete('/videos/:id', authenticate, requireAdmin, async (req: AuthRequest, res: Response) => {
  const id = parseVideoId(req.params.id);
  if (id === null) return res.status(400).json({ error: 'Invalid id' });

  try {
    const result = await pool.query('DELETE FROM program_videos WHERE id = $1', [id]);
    if (result.rowCount === 0) return res.status(404).json({ error: 'Video not found' });
    console.log(`[AUDIT] program video ${id} deleted by user ${req.userId}`);
    res.json({ ok: true });
  } catch (err: any) {
    console.error('[programs] delete video failed:', err?.message);
    res.status(500).json({ error: 'Failed to delete program video' });
  }
});

/**
 * Admin — persist a new clip order for one program. Takes the full id list in
 * display order; positions are rewritten from the array index. Scoped to the
 * slug so a stray id from another program is never touched.
 */
router.post('/:slug/videos/reorder', authenticate, requireAdmin, async (req: AuthRequest, res: Response) => {
  const { slug } = req.params;
  if (!isProgramSlug(slug)) return res.status(400).json({ error: 'Invalid program' });

  const rawIds: unknown[] = Array.isArray(req.body?.ids) ? req.body.ids : [];
  if (rawIds.length === 0) return res.status(400).json({ error: 'ต้องส่งลำดับ id มาด้วย' });
  // One bad id rejects the whole list — dropping it would silently shift every position after it.
  const ids = rawIds.map(parseVideoId);
  if (ids.some((id) => id === null)) return res.status(400).json({ error: 'ลำดับ id ไม่ถูกต้อง' });

  let client: PoolClient | undefined;
  try {
    // connect() inside try: a rejected connect in an async Express 4 handler is
    // an unhandled rejection, which kills the whole API process.
    client = await pool.connect();
    await client.query('BEGIN');
    for (let i = 0; i < ids.length; i++) {
      await client.query(
        'UPDATE program_videos SET display_order = $1, updated_at = NOW() WHERE id = $2 AND program_slug = $3',
        [i, ids[i], slug]
      );
    }
    await client.query('COMMIT');
    res.json({ ok: true });
  } catch (err: any) {
    // ROLLBACK can fail on a dead connection too — it must not throw out of the handler.
    await client?.query('ROLLBACK').catch(() => undefined);
    console.error('[programs] reorder failed:', err?.message);
    res.status(500).json({ error: 'Failed to reorder program videos' });
  } finally {
    client?.release();
  }
});

export default router;
