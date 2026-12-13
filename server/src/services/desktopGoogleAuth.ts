// ปุ่ม "เข้าสู่ระบบด้วย Google" ของโปรแกรม desktop — ใช้ร่วมกัน (Triple Idol · MV Studio)
//   แอปทำ desktop OAuth (PKCE + loopback) เองด้วย OAuth client ชนิด Desktop ตัวเดียวกัน แล้วส่ง Google ID token มา
//   ที่ POST /api/<app>/auth/google → verifyGoogleIdToken ตรวจกับ Google → ensureGoogleUser หา/สร้างบัญชี school
//
//   ไม่มี side effect ตอน import นอกจากสร้าง OAuth2Client (ไม่ต่อเน็ตจนกว่าจะ verify) — route รับผ่าน deps
//   เพื่อให้เทสต์ยัดตัวตรวจปลอมได้ (routes/__tests__/tripleidol.test.ts, mvstudio.test.ts)
import crypto from 'crypto';
import { OAuth2Client } from 'google-auth-library';
import type { Db } from './desktopAppAccess.js';

// OAuth client ชนิด Desktop ของแอป desktop (ใช้ร่วมกับ Triple Music) — client id เป็นค่าสาธารณะ จึงใส่เป็น
// fallback ได้ · GOOGLE_DESKTOP_CLIENT_ID บน Railway (ถ้าตั้ง) ยังถูกรับด้วย แบบเดียวกับ routes/auth.ts
export const DESKTOP_GOOGLE_CLIENT_ID =
  '1033381804439-p9nk559r3b38p73rk5sjda24msnb3919.apps.googleusercontent.com';
const googleClient = new OAuth2Client();

export interface GoogleIdentity {
  email: string;
  googleId: string;
}

/** ตัวตรวจ ID token — route รับเป็น dependency (เทสต์ส่งของปลอม) */
export type VerifyGoogle = (credential: string) => Promise<GoogleIdentity>;

/** ตรวจ Google ID token กับ Google แล้วคืนอีเมล + sub · โยน error เมื่อ token ปลอม/หมดอายุ/คนละ client */
export async function verifyGoogleIdToken(credential: string): Promise<GoogleIdentity> {
  const audience = [
    process.env.GOOGLE_CLIENT_ID,
    process.env.GOOGLE_DESKTOP_CLIENT_ID,
    DESKTOP_GOOGLE_CLIENT_ID,
  ].filter(Boolean) as string[];
  const ticket = await googleClient.verifyIdToken({ idToken: credential, audience });
  const payload = ticket.getPayload();
  if (!payload?.email || !payload.sub || payload.email_verified === false) {
    throw new Error('google token without a verified email');
  }
  return { email: payload.email.toLowerCase(), googleId: payload.sub };
}

/**
 * บัญชีจาก Google ID token: อีเมลมีอยู่แล้ว → ผูก google_id (ถ้ายังไม่มี) + approve · ยังไม่มี → สร้างบัญชีแบบเดียวกับ
 * POST /api/auth/google ของเว็บ (routes/auth.ts: เครดิตเริ่มต้นจาก system_settings, commission จาก tier แรก,
 * refcode สุ่ม 8 ตัว, ไม่มีรหัสผ่าน) — คืน users.id
 */
export async function ensureGoogleUser(db: Db, email: string, googleId: string): Promise<number> {
  const found = await db.query('SELECT id FROM users WHERE email = $1', [email]);
  if (found.rows[0]) {
    await db.query(
      'UPDATE users SET google_id = COALESCE(google_id, $1), is_approved = true WHERE id = $2',
      [googleId, found.rows[0].id]
    );
    return Number(found.rows[0].id);
  }
  const settings = await db.query(
    `SELECT setting_value FROM system_settings WHERE setting_key = 'default_credits'`
  );
  const parsed = settings.rows[0] ? parseInt(settings.rows[0].setting_value, 10) : 100;
  const credits = Number.isFinite(parsed) ? parsed : 100;
  const tier = await db.query(
    `SELECT commission_percent FROM affiliate_tiers WHERE is_active = true ORDER BY display_order ASC, id ASC LIMIT 1`
  );
  let commission: number;
  if (tier.rows[0]?.commission_percent != null) {
    commission = parseFloat(tier.rows[0].commission_percent);
  } else {
    const legacy = await db.query(`SELECT tier1_percent FROM affiliate_settings WHERE id = 1`);
    commission = parseFloat(legacy.rows[0]?.tier1_percent) || 20;
  }
  const refcode = crypto.randomUUID().slice(0, 8).toLowerCase();
  const inserted = await db.query(
    `INSERT INTO users (email, password_hash, google_id, credits, is_approved, refcode, referrer_id,
                        commission_rate, commission_percent)
     VALUES ($1, NULL, $2, $3, true, $4, NULL, $5, $5)
     RETURNING id`,
    [email, googleId, credits, refcode, commission]
  );
  return Number(inserted.rows[0].id);
}
