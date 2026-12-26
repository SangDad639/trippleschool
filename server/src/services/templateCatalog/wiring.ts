/**
 * ต่อคลัง Template กลางเข้ากับของจริงของ server (pg Pool + S3 เดิม + สิทธิ์ edition เดิม)
 * index.ts เรียก productionTemplateCatalogDeps(pool) — เทสต์และระบบทดสอบไม่ใช้ไฟล์นี้
 */
import type { Pool, PoolClient } from 'pg';
import { getObjectBuffer, uploadFile } from '../../utils/s3.js';
import { mvstudioEdition } from '../mvstudioAccess.js';
import { ffmpegPreview, type BlobStore } from './assets.js';
import { parseOffPrograms } from './catalog.js';
import type { TxDb } from './service.js';
import type { TemplateCatalogDeps } from '../../routes/templateCatalog.js';

export function pgTxDb(pool: Pool): TxDb {
  return {
    query: (text, values) => pool.query(text, values as unknown[]),
    async tx(fn) {
      // connect() อยู่ใน try: connect ที่ล้มใน handler async ของ Express 4 จะล้มทั้ง process
      let client: PoolClient | undefined;
      try {
        client = await pool.connect();
        await client.query('BEGIN');
        const out = await fn({ query: (text, values) => client!.query(text, values as unknown[]) });
        await client.query('COMMIT');
        return out;
      } catch (err) {
        await client?.query('ROLLBACK').catch(() => undefined);
        throw err;
      } finally {
        client?.release();
      }
    },
  };
}

export const s3BlobStore: BlobStore = {
  put: (key, body, mime) => uploadFile(body, key, mime, { contentDisposition: 'inline' }),
  get: (key) => getObjectBuffer(key),
};

export function productionTemplateCatalogDeps(pool: Pool, env: NodeJS.ProcessEnv = process.env): TemplateCatalogDeps {
  return {
    db: pgTxDb(pool),
    store: s3BlobStore,
    transcode: ffmpegPreview,
    entitled: async (db, user, program) => (await mvstudioEdition(db, user, program)) === 'full',
    offPrograms: () => parseOffPrograms(env.TEMPLATE_CENTER_OFF_PROGRAMS),
    // ต้องตั้งก่อนเผยแพร่ได้ เช่น TEMPLATE_CENTER_PUBLISHERS=owner@example.com (ว่าง = ร่างได้อย่างเดียว)
    publishers: () => (env.TEMPLATE_CENTER_PUBLISHERS ?? '').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean),
  };
}
