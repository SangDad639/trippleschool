// Offline unit tests: ใครโหลด/อัปเดต MV Studio ได้ เมื่อรุ่นที่ปล่อยอยู่ใช้ได้เฉพาะบัญชีที่มีสิทธิ์ (2.x)
// และเมื่อยังเป็นรุ่นเดิม (1.x) ที่ทุกบัญชีใช้ได้ · DB ปลอม · S3 ปลอม
// Run: npm run test:mvstudio
import { test } from 'node:test';
import assert from 'node:assert/strict';
import type { Request, Response } from 'express';
import type { AuthRequest } from '../../middleware/auth.js';

process.env.JWT_SECRET = 'test-secret';
process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';
delete process.env.MVSTUDIO_COURSE_SLUG;

const { mvstudioHandlers } = await import('../mvstudio.js');
const { default: mvstudioRouter } = await import('../mvstudio.js');
const { MVSTUDIO_PAGE_URL, isPaidOnlyRelease } = await import('../../services/mvstudioAccess.js');

type Access = 'none' | 'course' | 'admin';

interface World {
  access?: Access;
  /** รุ่นที่ปล่อยอยู่ในช่อง app — null = ยังไม่มีรุ่น */
  latest?: string | null;
  /** ขนาดไฟล์บน S3 — null = manifest มีแต่ไฟล์หาย */
  fileSize?: number | null;
  manifestError?: boolean;
  onRead?: () => void;
}

function setup({ access = 'none', latest = '2.0.0', fileSize = 5, manifestError = false, onRead }: World = {}) {
  const user = { id: 7, email: 'a@example.com', is_admin: access === 'admin', is_super_admin: false };
  const db = {
    async query(sql: string) {
      if (sql.includes('FROM users WHERE id')) return { rows: [user] };
      if (sql.includes('FROM course_enrollments e')) return { rows: access === 'course' ? [{ ok: 1 }] : [] };
      if (sql.includes('FROM users u')) {
        return { rows: [{ subscription_expires_at: null, plan_type: null, plan_days: null }] };
      }
      if (sql.includes('FROM courses WHERE slug')) {
        return { rows: [{ id: 9, slug: 'mv-studio', name: 'MV Studio', price: 2000, discount_price: 990, is_free: false, auto_approve_slip: true }] };
      }
      if (sql.includes('FROM course_enrollments WHERE user_id')) return { rows: [] };
      throw new Error('unexpected sql: ' + sql.slice(0, 60));
    },
  };
  const h = mvstudioHandlers(db, {
    version: {
      readObject: async () => {
        onRead?.();
        if (manifestError) throw new Error('s3 down');
        return latest ? Buffer.from(JSON.stringify({ latest, key: `mvstudio/app/${latest}/app.zip`, size: 5 })) : null;
      },
      signUrl: async (key: string, ttl: number) => `https://signed.example/${key}?ttl=${ttl}`,
      db: null,
    },
    fileSize: async () => fileSize,
  });
  return h;
}

const req = (userId?: number, installed = '1.1.22') =>
  ({ body: {}, headers: { 'x-app-version': installed }, userId }) as unknown as Request & AuthRequest;

function res() {
  const state = { statusCode: 200, body: undefined as any, headers: {} as Record<string, string>, redirect: null as [number, string] | null };
  const r = {
    status(code: number) { state.statusCode = code; return r; },
    json(value: unknown) { state.body = value; return r; },
    set(name: string, value: string) { state.headers[name] = value; return r; },
    redirect(code: number, url: string) { state.redirect = [code, url]; return r; },
  };
  return { state, res: r as unknown as Response };
}

// ---- อัปเดตตัวแอป (GET /version/app) ---------------------------------------------------------

test('version/app: รุ่นที่ปล่อยเป็น 2.x แต่บัญชีไม่มีสิทธิ์ → 403 NOT_PURCHASED (แอป 1.x ถือว่าไม่มีอัปเดต)', async () => {
  const r = res();
  await setup({ latest: '2.0.0' }).versionApp(req(7), r.res);
  assert.equal(r.state.statusCode, 403);
  assert.equal(r.state.body.code, 'NOT_PURCHASED');
  assert.equal(r.state.body.url, undefined);
});

test('version/app: รุ่น 2.x + มีสิทธิ์ → ได้ลิงก์อัปเดต', async () => {
  for (const access of ['course', 'admin'] as const) {
    const r = res();
    await setup({ access, latest: '2.0.0' }).versionApp(req(7, '2.0.0'), r.res);
    assert.equal(r.state.statusCode, 200);
    assert.equal(r.state.body.latest, '2.0.0');
    assert.match(r.state.body.url, /^https:\/\/signed\.example\/mvstudio\/app\/2\.0\.0\//);
  }
});

test('an entitled 1.x install can update the app before downloading the 2.x Pro pack', async () => {
  const handlers = setup({ access: 'course', latest: '2.0.0' });
  const app = res();
  await handlers.versionApp(req(7), app.res);
  assert.equal(app.state.statusCode, 200);
  assert.equal(app.state.body.latest, '2.0.0');
  assert.ok(app.state.body.url);

  const pro = res();
  await handlers.versionPro(req(7), pro.res);
  assert.equal(pro.state.statusCode, 200);
  assert.deepEqual(pro.state.body, { latest: null });
  assert.equal(pro.state.headers['Cache-Control'], 'no-store');
});

test('version/pro: an entitled 2.x install can fetch the matching Pro pack', async () => {
  const r = res();
  await setup({ access: 'course' }).versionPro(req(7, '2.0.0'), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.equal(r.state.body.latest, '2.0.0');
  assert.ok(r.state.body.url);
});

test('version/app: ยังปล่อยรุ่น 1.x อยู่ → บัญชีไหนก็อัปเดตได้เหมือนเดิม', async () => {
  const r = res();
  await setup({ latest: '1.1.27' }).versionApp(req(7), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.equal(r.state.body.latest, '1.1.27');
});

// ---- ลิงก์ดาวน์โหลดสาธารณะเดิม (GET /download) -----------------------------------------------

test('download: รุ่น 2.x → ลิงก์เก่าพาไปหน้าโปรแกรม ไม่แจกไฟล์', async () => {
  const r = res();
  await setup({ latest: '2.0.0' }).download(req(), r.res);
  assert.deepEqual(r.state.redirect, [302, MVSTUDIO_PAGE_URL]);
});

test('download: ลิงก์เก่าพาไปหน้าขายแม้ระบบชี้กลับไปที่ 1.x', async () => {
  const r = res();
  await setup({ latest: '1.1.27' }).download(req(), r.res);
  assert.deepEqual(r.state.redirect, [302, MVSTUDIO_PAGE_URL]);
});

// ---- ปุ่มดาวน์โหลดในเว็บ (GET /download-url) --------------------------------------------------

test('download-url: ไม่มีสิทธิ์ → 403 NOT_PURCHASED ไม่มีลิงก์', async () => {
  const r = res();
  await setup().downloadUrl(req(7), r.res);
  assert.equal(r.state.statusCode, 403);
  assert.equal(r.state.body.code, 'NOT_PURCHASED');
  assert.equal(r.state.body.url, undefined);
});

test('download-url: มีสิทธิ์ → ลิงก์อายุสั้นของรุ่นล่าสุด', async () => {
  const r = res();
  await setup({ access: 'course' }).downloadUrl(req(7), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.equal(r.state.body.latest, '2.0.0');
  assert.equal(r.state.body.url, 'https://signed.example/mvstudio/app/2.0.0/app.zip?ttl=600');
  assert.equal(r.state.headers['Cache-Control'], 'no-store');
});

test('download-url: ยังไม่มีรุ่น หรือไฟล์หาย → 404 NO_RELEASE', async () => {
  for (const world of [{ latest: null }, { latest: '1.1.27' }, { fileSize: null }]) {
    const r = res();
    await setup({ access: 'admin', ...world }).downloadUrl(req(7), r.res);
    assert.equal(r.state.statusCode, 404);
    assert.equal(r.state.body.code, 'NO_RELEASE');
  }
});

// ---- การ์ดซื้อ (GET /product) ------------------------------------------------------------------

test('product: บอกว่าไฟล์ติดตั้งพร้อมหรือยัง · อ่านไม่ได้ก็ยังตอบราคา', async () => {
  const ready = async (world: World) => {
    const r = res();
    await setup(world).product(req(), r.res);
    assert.equal(r.state.statusCode, 200);
    assert.equal(r.state.body.price, 2000);
    return r.state.body.downloadReady;
  };
  assert.equal(await ready({}), true);
  assert.equal(await ready({ latest: null }), false);
  assert.equal(await ready({ latest: '1.1.27' }), false);
  assert.equal(await ready({ fileSize: null }), false);
  const orig = console.error;
  console.error = () => {};
  try {
    assert.equal(await ready({ manifestError: true }), false);
  } finally {
    console.error = orig;
  }
});

test('product: หน้าสาธารณะไม่ถาม S3 ทุกครั้งที่มีคนเปิด · ครบ 1 นาทีถามใหม่', async () => {
  let reads = 0;
  const h = setup({ onRead: () => { reads += 1; } });
  const now = Date.now;
  let clock = now();
  Date.now = () => clock;
  try {
    await Promise.all([1, 2, 3].map(() => h.product(req(), res().res)));
    assert.equal(reads, 1);
    clock += 61_000;
    const r = res();
    await h.product(req(), r.res);
    assert.equal(reads, 2);
    assert.equal(r.state.body.downloadReady, true);
  } finally {
    Date.now = now;
  }
});

// ---- เลขรุ่น + ตัวจำกัดการกดดาวน์โหลด ---------------------------------------------------------

test('เลขรุ่น: 2 ขึ้นไปเป็นรุ่นเฉพาะผู้มีสิทธิ์ แม้เขียนไม่เต็มรูปแบบ', () => {
  for (const paid of ['2.0.0', 'v2.0.0', '2', '2.1', '10.0.0', ' 2.0.0 ']) assert.equal(isPaidOnlyRelease(paid), true, paid);
  for (const open of ['1.1.26', '1', 'v1.9.9', '', null, undefined, 'beta']) assert.equal(isPaidOnlyRelease(open), false, String(open));
});

test('download-url: นับต่อบัญชีหลังตรวจล็อกอิน ไม่ใช่ต่อ IP ที่ทุกคนใช้ร่วมกัน', () => {
  type Layer = { route?: { path: string; stack: { handle: (...args: unknown[]) => unknown; name: string }[] } };
  const layer = (mvstudioRouter as unknown as { stack: Layer[] }).stack.find((l) => l.route?.path === '/download-url');
  const [first, limiter] = layer!.route!.stack;
  assert.equal(first.name, 'authenticate');
  const press = (userId: number) => {
    const r = res();
    const headers = { setHeader: () => {} };
    let passed = false;
    limiter.handle({ userId, ip: '10.0.0.1', headers: {} }, Object.assign(r.res, headers), () => { passed = true; });
    return passed;
  };
  for (let i = 0; i < 30; i++) assert.equal(press(1), true);
  assert.equal(press(1), false, 'คนเดิมกดเกินกำหนด');
  assert.equal(press(2), true, 'คนอื่นบน IP เดียวกันยังโหลดได้');
});
