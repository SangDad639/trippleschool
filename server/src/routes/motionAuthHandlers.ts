// Desktop account handlers copied from MV Studio. Each desktop program (Auto Motion Post, Thaimart / Shopee Affiliate Auto)
// passes its own app key and product, so one program's token never opens another.
import type { Request, Response } from 'express';
import bcrypt from 'bcryptjs';
import { validationResult } from 'express-validator';
import { JWT_SECRET, type AuthRequest } from '../middleware/auth.js';
import { bindDesktopDevice, deviceIdHeader, deviceMismatch, loadBoundDevice, releaseDesktopDevice, signDesktopToken, type Db } from '../services/desktopAppAccess.js';
import { MVSTUDIO_USER_COLUMNS, mvstudioEdition, type MvStudioUserRow } from '../services/mvstudioAccess.js';
import { ensureGoogleUser, verifyGoogleIdToken, type GoogleIdentity, type VerifyGoogle } from '../services/desktopGoogleAuth.js';

type UserRow = MvStudioUserRow & { password_hash: string | null; is_approved: boolean | null; is_guide_admin: boolean | null };
const USER_BY_EMAIL = `SELECT ${MVSTUDIO_USER_COLUMNS} FROM users WHERE email = $1`;
const USER_BY_ID = `SELECT ${MVSTUDIO_USER_COLUMNS} FROM users WHERE id = $1`;
export const MOTION_APP_KEY = 'vdo-eng-post';
export const MOTION_PRODUCT_SLUG = 'vdo-eng-post';

export interface DesktopProgram { appKey: string; productSlug: string; logTag: string }
export const MOTION_PROGRAM: DesktopProgram = { appKey: MOTION_APP_KEY, productSlug: MOTION_PRODUCT_SLUG, logTag: 'auto-motion-post' };

export function motionAuthHandlers(db: Db, deps: {verifyGoogle?: VerifyGoogle; program?: DesktopProgram} = {}) {
  const program = deps.program ?? MOTION_PROGRAM;
  const appKey = program.appKey;
  const verifyGoogle = deps.verifyGoogle ?? verifyGoogleIdToken;
  const buildUser = async (user: UserRow) => ({ id: user.id, email: user.email, edition: await mvstudioEdition(db, user, program.productSlug) });
  const signUser = (user: UserRow) => signDesktopToken(user, appKey, JWT_SECRET);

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
      await bindDesktopDevice(db, appKey, user.id, deviceId);
      return res.json({ token: signUser(user), user: await buildUser(user) });
    } catch (error) {
      console.error(`[${program.logTag}] login error:`, error);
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
        console.warn(`[${program.logTag}] google token rejected:`, (error as Error)?.message);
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
      await bindDesktopDevice(db, appKey, user.id, deviceId);
      return res.json({ token: signUser(user), user: await buildUser(user) });
    } catch (error) {
      console.error(`[${program.logTag}] google error:`, error);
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
    const bound = await loadBoundDevice(db, appKey, user.id);
    if ((!bound || !deviceIdHeader(req))) {
      res.status(401).json({ error: 'เข้าสู่ระบบบนเครื่องนี้ใหม่อีกครั้ง', code: 'DEVICE_REQUIRED' });
      return null;
    }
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
      return res.json({ user: await buildUser(user) });
    } catch (error) {
      console.error(`[${program.logTag}] me error:`, error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function refresh(req: AuthRequest, res: Response) {
    try {
      const user = await currentUser(req, res);
      if (!user) return;
      return res.json({ token: signUser(user), user: await buildUser(user) });
    } catch (error) {
      console.error(`[${program.logTag}] refresh error:`, error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function logout(req: AuthRequest, res: Response) {
    try {
      await releaseDesktopDevice(db, appKey, req.userId as number, deviceIdHeader(req));
      return res.json({ ok: true });
    } catch (error) {
      console.error(`[${program.logTag}] logout error:`, error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  return {login, google, me, refresh, logout};
}
