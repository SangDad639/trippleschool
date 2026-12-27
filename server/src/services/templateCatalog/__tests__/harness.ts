/**
 * ฐานข้อมูลแยกสำหรับทดสอบคลัง Template — PGlite (PostgreSQL จริงแบบ WASM ในหน่วยความจำ)
 * ไม่ต่อ DATABASE_URL ใด ๆ · สร้างเฉพาะตารางที่คลังอ้าง (users, desktop_app_access) แล้วรัน migration 089 จริง
 */
import { readFileSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';
import { PGlite } from '@electric-sql/pglite';
import type { Db, TxDb } from '../service.js';

const here = dirname(fileURLToPath(import.meta.url));
const SQL = join(here, '..', '..', '..', 'migrations', 'sql');
export const MIGRATION = join(SQL, '089_template_center.sql');
/** คลังกลาง + หน้าเพิ่มเทมเพลต ตามลำดับเดียวกับ production */
export const MIGRATIONS = [MIGRATION, join(SQL, '090_template_submissions.sql'), join(SQL, '091_template_video.sql')];

const BASE_SCHEMA = `
CREATE TABLE users (
  id SERIAL PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT,
  is_admin BOOLEAN DEFAULT false,
  is_super_admin BOOLEAN DEFAULT false
);
CREATE TABLE desktop_app_access (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  app_key VARCHAR(48) NOT NULL,
  device_id VARCHAR(64),
  PRIMARY KEY (user_id, app_key)
);
`;

export interface SandboxDb {
  db: TxDb;
  pg: PGlite;
  addUser(email: string, opts?: { admin?: boolean; passwordHash?: string }): Promise<number>;
  bindDevice(userId: number, app: string, deviceId: string): Promise<void>;
  close(): Promise<void>;
}

export async function sandboxDb(dataDir?: string): Promise<SandboxDb> {
  const pg = dataDir ? new PGlite(dataDir) : new PGlite();
  const fresh = !(await pg.query(`SELECT to_regclass('public.users') AS t`)).rows.some((r: any) => r.t);
  if (fresh) {
    await pg.exec(BASE_SCHEMA);
    for (const file of MIGRATIONS) await pg.exec(readFileSync(file, 'utf-8'));
  }
  const asDb = (q: { query: PGlite['query'] }): Db => ({
    query: async (text, values) => {
      const r = await q.query(text, values as any[]);
      return { rows: r.rows as any[] };
    },
  });
  const db: TxDb = {
    ...asDb(pg),
    tx: (fn) => pg.transaction((t) => fn(asDb(t))),
  };
  return {
    db,
    pg,
    async addUser(email, opts = {}) {
      const r = await pg.query<{ id: number }>(
        `INSERT INTO users (email, is_admin, password_hash) VALUES ($1, $2, $3)
         ON CONFLICT (email) DO UPDATE SET is_admin = EXCLUDED.is_admin RETURNING id`,
        [email, !!opts.admin, opts.passwordHash ?? null]);
      return r.rows[0].id;
    },
    async bindDevice(userId, app, deviceId) {
      await pg.query(
        `INSERT INTO desktop_app_access (user_id, app_key, device_id) VALUES ($1, $2, $3)
         ON CONFLICT (user_id, app_key) DO UPDATE SET device_id = EXCLUDED.device_id`, [userId, app, deviceId]);
    },
    close: () => pg.close(),
  };
}
