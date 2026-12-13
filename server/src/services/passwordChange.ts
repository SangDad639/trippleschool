// ตั้ง / เปลี่ยนรหัสผ่านของบัญชีตัวเอง — POST /api/auth/password (routes/auth.ts) · หน้าโปรไฟล์เว็บ (src/pages/Profile.tsx)
//   บัญชีที่ยังไม่มีรหัสผ่าน (สมัครด้วย Google)  → ตั้งได้ด้วย {new_password} อย่างเดียว
//   บัญชีที่มีรหัสผ่านแล้ว                       → ต้องส่ง {current_password, new_password} และรหัสเดิมต้องถูก
//   ความยาว 8 ตัวขึ้นไป ไม่เกิน 72 ไบต์ (bcrypt ตัดส่วนเกิน 72 ไบต์ทิ้งเงียบ ๆ — ยาวกว่านั้นต้องปฏิเสธ)
//   hash ด้วย bcrypt cost 10 เท่าตอนสมัคร (routes/auth.ts /register)
//
//   ไม่ import db/auth จริง — รับ `db` + ตัว hash/compare ผ่าน deps เพื่อทดสอบแบบ offline (routes/__tests__/password.test.ts)
import bcrypt from 'bcryptjs';
/** pg.Pool เข้าได้ — เทสต์เขียน DB ปลอมได้โดยไม่ต้องเลียน overload ของ pg */
export interface Db {
  query(text: string, values?: unknown[]): Promise<{ rows: any[] }>;
}

export const PASSWORD_MIN_LENGTH = 8;
export const PASSWORD_MAX_BYTES = 72;
/** เท่ากับ bcrypt.hash(password, 10) ตอนสมัคร */
export const PASSWORD_BCRYPT_COST = 10;

export type PasswordChangeResult =
  | { ok: true; mode: 'set' | 'change' }
  | { ok: false; status: number; error: string; code: string };

export interface PasswordDeps {
  hash: (plain: string, cost: number) => Promise<string>;
  compare: (plain: string, hash: string) => Promise<boolean>;
}

const realDeps: PasswordDeps = {
  hash: (plain, cost) => bcrypt.hash(plain, cost),
  compare: (plain, hash) => bcrypt.compare(plain, hash),
};

function fail(status: number, code: string, error: string): PasswordChangeResult {
  return { ok: false, status, code, error };
}

/** ตรวจรูปแบบรหัสใหม่ — null = ผ่าน */
export function newPasswordProblem(value: unknown): PasswordChangeResult | null {
  if (typeof value !== 'string' || value.length === 0) {
    return fail(400, 'INVALID_INPUT', 'กรุณากรอกรหัสผ่านใหม่');
  }
  if (value.length < PASSWORD_MIN_LENGTH) {
    return fail(400, 'PASSWORD_TOO_SHORT', `รหัสผ่านต้องยาวอย่างน้อย ${PASSWORD_MIN_LENGTH} ตัวอักษร`);
  }
  if (Buffer.byteLength(value, 'utf8') > PASSWORD_MAX_BYTES) {
    return fail(400, 'PASSWORD_TOO_LONG', 'รหัสผ่านยาวเกินไป (ไม่เกิน 72 ตัวอักษรภาษาอังกฤษ)');
  }
  if (value.trim() !== value) {
    return fail(400, 'PASSWORD_WHITESPACE', 'รหัสผ่านต้องไม่ขึ้นต้นหรือลงท้ายด้วยช่องว่าง');
  }
  return null;
}

/**
 * ตั้ง/เปลี่ยนรหัสผ่านของ userId — คืนผลพร้อม status/ข้อความไทยให้ route ส่งต่อ
 * รหัสเดิมผิดตอบ 400 (ไม่ใช่ 401) เพื่อให้เว็บไม่ตีความว่า token หมดแล้วเด้งออกจากระบบ
 */
export async function changeOwnPassword(
  db: Db,
  userId: number,
  body: { current_password?: unknown; new_password?: unknown },
  deps: PasswordDeps = realDeps
): Promise<PasswordChangeResult> {
  const found = await db.query('SELECT password_hash FROM users WHERE id = $1', [userId]);
  if (!found.rows[0]) return fail(404, 'NOT_FOUND', 'ไม่พบบัญชีนี้');
  const currentHash: string | null = found.rows[0].password_hash ?? null;

  const problem = newPasswordProblem(body.new_password);
  if (problem) return problem;
  const next = body.new_password as string;

  if (currentHash) {
    const current = typeof body.current_password === 'string' ? body.current_password : '';
    if (!current) return fail(400, 'CURRENT_PASSWORD_REQUIRED', 'กรุณากรอกรหัสผ่านปัจจุบัน');
    if (!(await deps.compare(current, currentHash))) {
      return fail(400, 'WRONG_CURRENT_PASSWORD', 'รหัสผ่านปัจจุบันไม่ถูกต้อง');
    }
    if (current === next) return fail(400, 'SAME_PASSWORD', 'รหัสผ่านใหม่ต้องไม่ซ้ำกับรหัสผ่านเดิม');
  }

  const hash = await deps.hash(next, PASSWORD_BCRYPT_COST);
  // เขียนทับเฉพาะเมื่อ hash ในตารางยังเป็นค่าที่เพิ่งตรวจ — กันสองคำขอซ้อนกัน (เช่น ตั้งรหัสจากสองแท็บ)
  const updated = await db.query(
    `UPDATE users SET password_hash = $1 WHERE id = $2 AND password_hash IS NOT DISTINCT FROM $3 RETURNING id`,
    [hash, userId, currentHash]
  );
  if (updated.rows.length === 0) {
    return fail(409, 'CONFLICT', 'รหัสผ่านถูกเปลี่ยนไปแล้วจากที่อื่น กรุณาโหลดหน้าใหม่แล้วลองอีกครั้ง');
  }
  return { ok: true, mode: currentHash ? 'change' : 'set' };
}
