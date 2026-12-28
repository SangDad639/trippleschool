import express, { Request, Response } from 'express';
import bcrypt from 'bcryptjs';
import { body, validationResult } from 'express-validator';
import pool from '../db.js';
import { authenticate, AuthRequest, JWT_SECRET, optionalAuth } from '../middleware/auth.js';
import { rateLimit } from '../middleware/rateLimit.js';
import { getFileSize, getObjectBuffer, getSignedFileUrl } from '../utils/s3.js';
import {
  artifactKeyOf,
  desktopVersionHandler,
  manifestKeyFor,
  parseManifest,
  type DesktopVersionDeps,
} from './desktopVersion.js';
import feedbackRouter, { readLiveManifest } from './mvstudioFeedback.js';

/** ลิงก์ presign ของปุ่มดาวน์โหลด — สั้น เพราะ redirect ทันทีที่กด */
const DOWNLOAD_URL_TTL_S = 10 * 60;
import {
  bindDesktopDevice,
  deviceIdHeader,
  deviceMismatch,
  loadBoundDevice,
  releaseDesktopDevice,
  signDesktopToken,
  type Db,
} from '../services/desktopAppAccess.js';
import {
  MVSTUDIO_APP_CHANNEL,
  MVSTUDIO_APP_KEY,
  MVSTUDIO_PAGE_URL,
  MVSTUDIO_PRO_CHANNEL,
  MVSTUDIO_USER_COLUMNS,
  buildMvStudioUser,
  isPaidOnlyRelease,
  loadMvStudioEnrollment,
  loadMvStudioProduct,
  shapeMvStudioProduct,
  mvstudioEdition,
  type MvStudioUserRow,
} from '../services/mvstudioAccess.js';
import {
  ensureGoogleUser,
  verifyGoogleIdToken,
  type GoogleIdentity,
  type VerifyGoogle,
} from '../services/desktopGoogleAuth.js';

// MV Studio (โปรแกรม desktop · programs/mv-studio) — mount ที่ /api/mvstudio
//   ล็อกอินในแอปด้วยบัญชี Triple School (ตาราง users) · สิทธิ์ (edition full) = ซื้อคอร์ส MV Studio / รายปี / แอดมิน
//   (services/mvstudioAccess.ts) → แอปโหลด pro pack เองจาก /version/pro
//   รุ่น 1.x: ตัวติดตั้งสาธารณะ ทุกบัญชีใช้ได้ · รุ่น 2.x: ไฟล์แอปแจกเฉพาะบัญชีที่มีสิทธิ์ (isPaidOnlyRelease)
//   เซสชันผูกกับเครื่อง (desktop_app_access app_key 'mvstudio' · หนึ่งเครื่องต่อบัญชี เครื่องล่าสุดชนะ)
//
//   POST /auth/login   {email, password, device_id}  → {token, user}   · user = {id, email, edition: 'free'|'full'}
//   POST /auth/google  {credential, device_id}       → {token, user}   · credential = Google ID token จาก desktop OAuth
//                                                      (PKCE + loopback · OAuth client เดียวกับ Triple Idol) · ยังไม่มีบัญชี → สร้างให้
//   GET  /auth/me      Bearer + X-Device-Id          → {user}          · 401 DEVICE_CHANGED เมื่อเครื่องอื่นล็อกอินทับ
//   POST /auth/refresh Bearer + X-Device-Id          → {token, user}   · ต่ออายุ token ที่ยังไม่หมด
//   POST /auth/logout  Bearer + X-Device-Id          → {ok: true}      · ปล่อยเครื่อง
//   GET  /version/app  Bearer                        → feed อัปเดตตัวแอป · S3 mvstudio/app/manifest.json
//                                                      · รุ่นที่ปล่อยเป็น 2.x แต่บัญชีไม่มีสิทธิ์ → 403 NOT_PURCHASED
//   GET  /version/pro  Bearer                        → feed pro pack · S3 mvstudio/pro/manifest.json
//                                                      · ยังไม่ซื้อ → 403 NOT_PURCHASED
//   GET  /product      (ล็อกอินหรือไม่ก็ได้)          → ราคา/สถานะซื้อ MV Studio + downloadReady ให้หน้า /programs/mv-studio
//   GET  /download     ลิงก์เดิม                     → redirect ไปหน้าขาย
//   GET  /download-url Bearer (เว็บ)                 → {url, latest, size} ลิงก์อายุ 10 นาที · ไม่มีสิทธิ์ → 403
//   รูปแบบ manifest / การ presign ดู routes/desktopVersion.ts
//
//   ไม่มี register/forgot ที่นี่ — สมัครที่เว็บ school (/register) หรือกดปุ่ม Google ในแอป
//   บัญชีที่สมัครด้วย Google ไม่มีรหัสผ่าน → login ตอบ 401 GOOGLE_ONLY ให้แอปชี้ไปปุ่ม Google
//   (หรือให้ไปตั้งรหัสผ่านที่หน้าโปรไฟล์เว็บ · POST /api/auth/password)

const RELEASE_CHECK_MS = 60_000;
const USER_BY_EMAIL = `SELECT ${MVSTUDIO_USER_COLUMNS} FROM users WHERE email = $1`;
const USER_BY_ID = `SELECT ${MVSTUDIO_USER_COLUMNS} FROM users WHERE id = $1`;

type UserRow = MvStudioUserRow & {
  password_hash: string | null;
  is_approved: boolean | null;
  is_guide_admin: boolean | null;
};

export function signMvStudioToken(user: UserRow): string {
  // claims ชุดเดียวกับเว็บ (middleware/auth.ts อ่าน) + app: 'mvstudio' — อายุ 7 วันเท่า Triple Idol
  return signDesktopToken(user, MVSTUDIO_APP_KEY, JWT_SECRET);
}

export interface MvStudioDeps {
  /** S3 + telemetry ของ feed อัปเดต (prod: utils/s3 + pool) — เทสต์ยัดของปลอม */
  version: DesktopVersionDeps;
  /** ตัวตรวจ Google ID token (prod: verifyGoogleIdToken) — ไม่ส่ง = ของจริง */
  verifyGoogle?: VerifyGoogle;
  /** ขนาดไฟล์บน S3 (prod: utils/s3 getFileSize) — null = ไฟล์ไม่มี · ไม่ส่ง = ไม่ตรวจ */
  fileSize?: (key: string) => Promise<number | null>;
}

/** handler ทั้งชุด รับ db (+ S3 ของ feed อัปเดต) เพื่อให้เทสต์ยัดของปลอมได้ — router ด้านล่างใช้ของจริง */
export function mvstudioHandlers(db: Db, deps: MvStudioDeps) {
  const verifyGoogle = deps.verifyGoogle ?? verifyGoogleIdToken;

  async function login(req: Request, res: Response) {
    try {
      const errors = validationResult(req);
      if (!errors.isEmpty()) {
        return res.status(400).json({ error: 'กรอกอีเมลและรหัสผ่านให้ถูกต้อง', code: 'INVALID_INPUT' });
      }
      const { email, password } = req.body as { email: string; password: string };
      const deviceId = typeof req.body?.device_id === 'string' ? req.body.device_id : null;

      const found = await db.query(USER_BY_EMAIL, [email]);
      const user = found.rows[0] as UserRow | undefined;
      if (!user) {
        return res.status(401).json({ error: 'อีเมลหรือรหัสผ่านไม่ถูกต้อง', code: 'INVALID_CREDENTIALS' });
      }
      if (!user.password_hash) {
        return res.status(401).json({
          error: "บัญชีนี้สมัครด้วย Google — กดปุ่ม 'เข้าสู่ระบบด้วย Google' หรือ ตั้งรหัสผ่านที่หน้าโปรไฟล์ในเว็บ Triple School",
          code: 'GOOGLE_ONLY',
        });
      }
      const ok = await bcrypt.compare(password, user.password_hash);
      if (!ok) {
        return res.status(401).json({ error: 'อีเมลหรือรหัสผ่านไม่ถูกต้อง', code: 'INVALID_CREDENTIALS' });
      }
      // เว็บ school auto-approve ตอนล็อกอินเหมือนกัน (routes/auth.ts) — ทำให้เท่ากัน
      if (!user.is_approved) {
        await db.query('UPDATE users SET is_approved = true WHERE id = $1', [user.id]);
        user.is_approved = true;
      }
      await bindDesktopDevice(db, MVSTUDIO_APP_KEY, user.id, deviceId);
      return res.json({ token: signMvStudioToken(user), user: await buildMvStudioUser(db, user) });
    } catch (error) {
      console.error('[mvstudio] login error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  /** ปุ่ม Google ในแอป: แอปทำ desktop OAuth (PKCE + loopback) เองแล้วส่ง ID token มาที่นี่ (เหมือน Triple Idol) */
  async function google(req: Request, res: Response) {
    try {
      const credential = typeof req.body?.credential === 'string' ? req.body.credential.trim() : '';
      const deviceId = typeof req.body?.device_id === 'string' ? req.body.device_id : null;
      if (!credential || credential.length > 8192) {
        return res.status(400).json({ error: 'ไม่พบข้อมูลจาก Google', code: 'INVALID_INPUT' });
      }
      let identity: GoogleIdentity;
      try {
        identity = await verifyGoogle(credential);
      } catch (error) {
        console.warn('[mvstudio] google token rejected:', (error as Error)?.message);
        return res.status(401).json({
          error: 'ยืนยันตัวตนกับ Google ไม่สำเร็จ กรุณาลองใหม่',
          code: 'GOOGLE_INVALID',
        });
      }
      const id = await ensureGoogleUser(db, identity.email, identity.googleId);
      const found = await db.query(USER_BY_ID, [id]);
      const user = found.rows[0] as UserRow | undefined;
      if (!user) {
        return res.status(500).json({ error: 'Server error' });
      }
      await bindDesktopDevice(db, MVSTUDIO_APP_KEY, user.id, deviceId);
      return res.json({ token: signMvStudioToken(user), user: await buildMvStudioUser(db, user) });
    } catch (error) {
      console.error('[mvstudio] google error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  /** โหลดบัญชีของ token — คืน null เมื่อตอบ error ไปแล้ว */
  async function loadUser(req: AuthRequest, res: Response): Promise<UserRow | null> {
    const found = await db.query(USER_BY_ID, [req.userId]);
    const user = found.rows[0] as UserRow | undefined;
    if (!user) {
      res.status(401).json({ error: 'ไม่พบบัญชีนี้แล้ว', code: 'UNAUTHORIZED' });
      return null;
    }
    return user;
  }

  /** โหลดบัญชี + ตรวจว่าเครื่องนี้ยังถือเซสชันอยู่ — คืน null เมื่อตอบ error ไปแล้ว */
  async function currentUser(req: AuthRequest, res: Response): Promise<UserRow | null> {
    const user = await loadUser(req, res);
    if (!user) return null;
    const bound = await loadBoundDevice(db, MVSTUDIO_APP_KEY, user.id);
    if (deviceMismatch(bound, deviceIdHeader(req))) {
      res.status(401).json({ error: 'บัญชีนี้ถูกใช้งานบนเครื่องอื่น', code: 'DEVICE_CHANGED' });
      return null;
    }
    return user;
  }

  async function me(req: AuthRequest, res: Response) {
    try {
      const user = await currentUser(req, res);
      if (!user) return;
      return res.json({ user: await buildMvStudioUser(db, user) });
    } catch (error) {
      console.error('[mvstudio] me error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function refresh(req: AuthRequest, res: Response) {
    try {
      const user = await currentUser(req, res);
      if (!user) return;
      return res.json({ token: signMvStudioToken(user), user: await buildMvStudioUser(db, user) });
    } catch (error) {
      console.error('[mvstudio] refresh error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function logout(req: AuthRequest, res: Response) {
    try {
      await releaseDesktopDevice(db, MVSTUDIO_APP_KEY, req.userId as number, deviceIdHeader(req));
      return res.json({ ok: true });
    } catch (error) {
      console.error('[mvstudio] logout error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  /** รุ่นที่ปล่อยอยู่ในช่อง app พร้อมไฟล์ — null = ยังไม่มีรุ่น หรือไฟล์บน S3 หาย */
  async function liveApp(): Promise<{ latest: string; key: string; size: number | null } | null> {
    const parsed = parseManifest(await deps.version.readObject(manifestKeyFor(MVSTUDIO_APP_CHANNEL.manifestPrefix, 'win-x64')));
    const key = parsed.kind === 'ok' ? artifactKeyOf(parsed.manifest) : null;
    if (parsed.kind !== 'ok' || !key || !parsed.manifest.latest || !isPaidOnlyRelease(parsed.manifest.latest)) return null;
    const size = deps.fileSize ? await deps.fileSize(key) : (parsed.manifest.size ?? null);
    return deps.fileSize && !size ? null : { latest: parsed.manifest.latest, key, size };
  }

  /** อ่านไม่ได้ก็ห้ามทำให้หน้าขายล่ม */
  async function checkRelease(): Promise<boolean> {
    try {
      return (await liveApp()) !== null;
    } catch (error) {
      console.error('[mvstudio] release check error:', error);
      return false;
    }
  }

  /** ปุ่มดาวน์โหลดบนเว็บพร้อมใช้ไหม — หน้านี้เปิดได้โดยไม่ล็อกอิน จึงถาม S3 ไม่เกินนาทีละครั้ง */
  let release: { until: number; ready: Promise<boolean> } | null = null;
  function downloadReady(): Promise<boolean> {
    if (!release || Date.now() >= release.until) release = { until: Date.now() + RELEASE_CHECK_MS, ready: checkRelease() };
    return release.ready;
  }

  /**
   * หน้า /programs/mv-studio — ราคา + สถานะของคนที่ดูอยู่ (ไม่ล็อกอินก็เรียกได้) + ไฟล์ติดตั้งพร้อมหรือยัง
   * owned ใช้กติกาเดียวกับแอป (mvstudioEdition: แอดมิน / ซื้อแล้ว / สมาชิกรายปี) · token ตาย/บัญชีหาย = มองเป็นคนไม่ล็อกอิน
   */
  async function product(req: AuthRequest, res: Response) {
    try {
      const item = await loadMvStudioProduct(db);
      if (!item) {
        return res.status(404).json({ error: 'ยังไม่เปิดขาย MV Studio ตัวเต็ม', code: 'NOT_CONFIGURED' });
      }
      let viewer: Parameters<typeof shapeMvStudioProduct>[1] = null;
      if (req.userId) {
        const found = await db.query(USER_BY_ID, [req.userId]);
        const user = found.rows[0] as UserRow | undefined;
        if (user) {
          viewer = {
            edition: await mvstudioEdition(db, user),
            enrollment: await loadMvStudioEnrollment(db, user.id, item.id),
          };
        }
      }
      res.set('Cache-Control', 'no-store');
      return res.json({ ...shapeMvStudioProduct(item, viewer), downloadReady: await downloadReady() });
    } catch (error) {
      console.error('[mvstudio] product error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  /** ข้อความเดียวกันทุกที่ที่ปฏิเสธเพราะไม่มีสิทธิ์ (แอป 1.x และ 2.x ถือว่า "ไม่มีอัปเดต") */
  function refuseNotPurchased(res: Response) {
    res.set('Cache-Control', 'no-store');
    return res.status(403).json({
      error: 'บัญชีนี้ยังไม่มีสิทธิ์ใช้ MV Studio — ซื้อ MV Studio หรือสมัครสมาชิกรายปีที่เว็บ Triple School',
      code: 'NOT_PURCHASED',
    });
  }

  /** A paid account can upgrade the app first. The Pro pack must match the installed app generation. */
  async function serveVersion(req: AuthRequest, res: Response, channel: typeof MVSTUDIO_APP_CHANNEL | typeof MVSTUDIO_PRO_CHANNEL) {
    try {
      const user = await loadUser(req, res);
      if (!user) return;
      const installedPaid = isPaidOnlyRelease(req.headers['x-app-version']);
      const isProPack = channel === MVSTUDIO_PRO_CHANNEL;
      const requiresAccess = installedPaid || isProPack;
      if (requiresAccess && (await mvstudioEdition(db, user)) !== 'full') {
        return refuseNotPurchased(res);
      }
      const platform = String(req.headers['x-app-platform'] ?? '');
      const raw = await deps.version.readObject(manifestKeyFor(channel.manifestPrefix, platform));
      const parsed = parseManifest(raw);
      const releasePaid = parsed.kind === 'ok' && isPaidOnlyRelease(parsed.manifest.latest);
      if (releasePaid && !requiresAccess && (await mvstudioEdition(db, user)) !== 'full') {
        return refuseNotPurchased(res);
      }
      const compatible = parsed.kind !== 'ok' || installedPaid === releasePaid || (releasePaid && !isProPack);
      return desktopVersionHandler(channel, { ...deps.version, readObject: async () => compatible ? raw : null })(req, res);
    } catch (error) {
      console.error(`[mvstudio] ${channel.app} version error:`, error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  const versionApp = (req: AuthRequest, res: Response) => serveVersion(req, res, MVSTUDIO_APP_CHANNEL);
  const versionPro = (req: AuthRequest, res: Response) => serveVersion(req, res, MVSTUDIO_PRO_CHANNEL);

  function download(_req: Request, res: Response) {
    res.set('Cache-Control', 'no-store');
    return res.redirect(302, MVSTUDIO_PAGE_URL);
  }

  /** ปุ่มดาวน์โหลดในหน้าโปรแกรม: บัญชีที่มีสิทธิ์เท่านั้น → ลิงก์ไฟล์ติดตั้งรุ่นล่าสุดอายุ 10 นาที */
  async function downloadUrl(req: AuthRequest, res: Response) {
    try {
      const user = await loadUser(req, res);
      if (!user) return;
      if ((await mvstudioEdition(db, user)) !== 'full') return refuseNotPurchased(res);
      const live = await liveApp();
      if (!live) {
        return res.status(404).json({ error: 'ไฟล์ติดตั้งยังไม่พร้อม — ลองใหม่ภายหลัง', code: 'NO_RELEASE' });
      }
      res.set('Cache-Control', 'no-store');
      return res.json({ url: await deps.version.signUrl(live.key, DOWNLOAD_URL_TTL_S), latest: live.latest, size: live.size });
    } catch (error) {
      console.error('[mvstudio] download-url error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  return { login, google, me, refresh, logout, versionApp, versionPro, product, download, downloadUrl };
}

const router = express.Router();
const handlers = mvstudioHandlers(pool, {
  version: { readObject: (key) => readLiveManifest(pool, getObjectBuffer, key), signUrl: getSignedFileUrl, db: pool },
  fileSize: getFileSize,
});

// กันเดารหัสผ่าน: นับต่อ "อีเมล + IP" แบบเดียวกับ routes/tripleidol.ts (req.ip บน Railway อาจเป็น IP ของ proxy)
const loginLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  max: 20,
  keyBy: (req) => `mvstudio:${String(req.body?.email ?? '').trim().toLowerCase()}|${req.ip ?? ''}`,
  message: 'ลองเข้าสู่ระบบถี่เกินไป กรุณารอสักครู่แล้วลองใหม่',
});

// ปุ่ม Google ไม่มีอีเมลให้คีย์ (มีแต่ ID token) → นับต่อ IP แต่หลวมกว่า เพราะ token ปลอมเดาไม่ได้อยู่แล้ว
const googleLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  max: 60,
  message: 'ลองเข้าสู่ระบบถี่เกินไป กรุณารอสักครู่แล้วลองใหม่',
});

router.post(
  '/auth/login',
  loginLimiter,
  [
    body('email').isEmail().normalizeEmail({ gmail_remove_dots: false }),
    body('password').notEmpty(),
  ],
  handlers.login
);
router.post('/auth/google', googleLimiter, handlers.google);
router.get('/auth/me', authenticate, handlers.me);
router.post('/auth/refresh', authenticate, handlers.refresh);
router.post('/auth/logout', authenticate, handlers.logout);
router.get('/version/app', authenticate, handlers.versionApp);
// หน้าเว็บ /programs/mv-studio: ราคา + สถานะซื้อของคนที่ดูอยู่ (ไม่ล็อกอินก็ได้)
router.get('/product', optionalAuth, handlers.product);
router.get('/version/pro', authenticate, handlers.versionPro);
// ลิงก์ดาวน์โหลด — จำกัดต่อ IP กันยิงรัว (ไฟล์วิ่งตรงจาก S3 ไม่ผ่าน backend)
const downloadLimiter = rateLimit({ windowMs: 15 * 60 * 1000, max: 30, message: 'ดาวน์โหลดถี่เกินไป กรุณารอสักครู่' });
router.get('/download', downloadLimiter, handlers.download);
// ปุ่มดาวน์โหลดของคนที่มีสิทธิ์: นับต่อบัญชี — req.ip อาจเป็น IP ของ proxy ที่ทุกคนใช้ร่วมกัน (ไม่ได้ตั้ง trust proxy)
const downloadUrlLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  max: 30,
  keyBy: (req) => (req.userId ? `mvstudio-download:${req.userId}` : undefined),
  message: 'ดาวน์โหลดถี่เกินไป กรุณารอสักครู่',
});
router.get('/download-url', authenticate, downloadUrlLimiter, handlers.downloadUrl);
// ปุ่ม 💬 แจ้งปัญหา / เสนอความคิดเห็นในแอป — routes/mvstudioFeedback.ts
router.use('/feedback', feedbackRouter);

export default router;
