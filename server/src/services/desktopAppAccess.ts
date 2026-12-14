// การผูกเซสชันโปรแกรม desktop กับเครื่อง — ใช้ร่วมกันทุกโปรแกรมที่ล็อกอินด้วยบัญชี Triple School
//   (Triple Idol: services/tripleidolAccess.ts · MV Studio: services/mvstudioAccess.ts)
//   ตาราง desktop_app_access (migration 078) แถวละ (user_id, app_key) — หนึ่งบัญชีถือเซสชันได้หนึ่งเครื่องต่อโปรแกรม
//   ล็อกอินเครื่องใหม่ = เครื่องล่าสุดชนะ · เครื่องเก่าได้ 401 DEVICE_CHANGED ที่ /me รอบถัดไป
//
//   ไฟล์นี้ไม่มี side effect ตอน import (ไม่แตะ db/auth จริง) — ฟังก์ชันรับ `db` เพื่อให้เทสต์ยัด DB ปลอมได้
import jwt from 'jsonwebtoken';
import type { Request } from 'express';

/** พอสำหรับ route/service — pg.Pool/PoolClient เข้าได้ และเทสต์เขียน DB ปลอมได้โดยไม่ต้องเลียน overload ของ pg */
export interface Db {
  query(text: string, values?: unknown[]): Promise<{ rows: any[] }>;
}

/** device_id ยาวสุดที่รับ (คอลัมน์ VARCHAR(64)) */
export const DEVICE_ID_MAX = 64;

export interface DesktopTokenUser {
  id: number;
  email: string;
  is_admin: boolean | null;
  is_super_admin: boolean | null;
  is_guide_admin?: boolean | null;
}

/**
 * token ของแอป desktop — claims ชุดเดียวกับ routes/auth.ts (middleware/auth.ts อ่าน) + app ไว้ดูใน log
 * ว่า token นี้ออกให้โปรแกรมไหน · อายุ 7 วันเท่าเว็บ (แอปต่ออายุเองผ่าน /auth/refresh)
 */
export function signDesktopToken(user: DesktopTokenUser, app: string, secret: string): string {
  return jwt.sign(
    {
      userId: user.id,
      email: user.email,
      isAdmin: user.is_admin === true,
      isSuperAdmin: !!user.is_super_admin,
      isGuideAdmin: !!user.is_guide_admin,
      app,
    },
    secret,
    { expiresIn: '7d' }
  );
}

/** header X-Device-Id ของคำขอ — ยาวเกินคอลัมน์ = ถือว่าไม่ได้ส่ง */
export function deviceIdHeader(req: Request): string | undefined {
  const raw = req.headers['x-device-id'];
  const value = Array.isArray(raw) ? raw[0] : raw;
  return value && value.length <= DEVICE_ID_MAX ? value : undefined;
}

/** เครื่องที่ถามมาไม่ใช่เครื่องที่ถือเซสชัน — เฉพาะเมื่อรู้ทั้งสองฝั่ง (คำขอที่ไม่ส่ง header ไม่ถูกเตะ) */
export function deviceMismatch(bound: string | null | undefined, presented: string | undefined): boolean {
  return !!bound && !!presented && bound !== presented;
}

/** เครื่องที่ถือเซสชันของโปรแกรมนี้อยู่ — null เมื่อยังไม่เคยล็อกอิน/ออกจากระบบแล้ว */
export async function loadBoundDevice(db: Db, appKey: string, userId: number): Promise<string | null> {
  const r = await db.query(
    `SELECT device_id FROM desktop_app_access WHERE user_id = $1 AND app_key = $2`,
    [userId, appKey]
  );
  return (r.rows[0]?.device_id as string | null | undefined) ?? null;
}

/**
 * ล็อกอินสำเร็จ: จดเครื่องที่ถือเซสชัน (เครื่องล่าสุดชนะ — เครื่องเก่าจะได้ DEVICE_CHANGED ที่ /me รอบถัดไป)
 * ไม่ส่ง device_id มา (เช่น ยิงจาก curl) = ไม่แตะการผูกเครื่องเดิม
 * ลำดับพารามิเตอร์ SQL = [userId, appKey, deviceId] (เทสต์ของ Triple Idol ตรวจลำดับนี้)
 */
export async function bindDesktopDevice(
  db: Db,
  appKey: string,
  userId: number,
  deviceId: string | null
): Promise<void> {
  const dev = deviceId && deviceId.length <= DEVICE_ID_MAX ? deviceId : null;
  await db.query(
    `INSERT INTO desktop_app_access (user_id, app_key, device_id, device_bound_at, last_login_at)
     VALUES ($1, $2, $3, CASE WHEN $3::varchar IS NULL THEN NULL ELSE NOW() END, NOW())
     ON CONFLICT (user_id, app_key) DO UPDATE SET
       device_id       = COALESCE(EXCLUDED.device_id, desktop_app_access.device_id),
       device_bound_at = CASE WHEN EXCLUDED.device_id IS NULL
                              THEN desktop_app_access.device_bound_at ELSE NOW() END,
       last_login_at   = NOW(),
       updated_at      = NOW()`,
    [userId, appKey, dev]
  );
}

/** ออกจากระบบ: ปล่อยเครื่องเฉพาะเมื่อเป็นเครื่องที่ถืออยู่ (หรือไม่บอกเครื่อง) — เครื่องอื่นสั่ง logout แทนกันไม่ได้ */
export async function releaseDesktopDevice(
  db: Db,
  appKey: string,
  userId: number,
  deviceId: string | undefined
): Promise<void> {
  await db.query(
    `UPDATE desktop_app_access
        SET device_id = NULL, device_bound_at = NULL, updated_at = NOW()
      WHERE user_id = $1 AND app_key = $2
        AND ($3::varchar IS NULL OR device_id IS NULL OR device_id = $3)`,
    [userId, appKey, deviceId ?? null]
  );
}
