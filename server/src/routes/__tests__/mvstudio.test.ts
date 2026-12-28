// Offline unit tests for routes/mvstudio.ts + services/mvstudioAccess.ts + services/courseSlipAutoApprove.ts
// (DB ปลอม · S3 ปลอม · Thunder ปลอม — ไม่ต่อ Postgres/เน็ต)
// Run: npm run test:mvstudio   (tsx --test src/routes/__tests__/mvstudio.test.ts)
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import bcrypt from 'bcryptjs';
import jwt from 'jsonwebtoken';
import type { Request, Response } from 'express';
import type { AuthRequest } from '../../middleware/auth.js';

// middleware/auth.ts ออกจาก process ถ้าไม่มี JWT_SECRET · db.ts สร้าง Pool จาก DATABASE_URL (ไม่ต่อจนกว่าจะ query)
// ตั้งก่อน import เพื่อให้เทสต์ไม่แตะ server/.env ซึ่งชี้ DB production
process.env.JWT_SECRET = 'test-secret';
process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';
delete process.env.MVSTUDIO_COURSE_SLUG;

const { mvstudioHandlers } = await import('../mvstudio.js');
const { motionAuthHandlers } = await import('../motionAuthHandlers.js');
const { motionProduct, motionDownload, motionCanUpdate, thaimartKey } = await import('../../services/autoMotionPost.js');
const {
  DEFAULT_MVSTUDIO_COURSE_SLUG,
  mvstudioCourseSlug,
  mvstudioEdition,
  shapeMvStudioUser,
} = await import('../../services/mvstudioAccess.js');
const {
  decideCourseSlip,
  expectedReceiverAccounts,
  resetVerifySlots,
  shouldTryAutoApprove,
  takeVerifySlot,
  tryAutoApproveCourseSlip,
  VERIFY_MAX_PER_WINDOW,
  withVat,
} = await import('../../services/courseSlipAutoApprove.js');

const HASH = bcrypt.hashSync('442285', 4);

interface Enrollment { user_id: number; slug: string; status: string; source?: string | null }

interface Membership { expires: string | null; plan_type: string | null; plan_days: number | null }

interface State {
  user?: Record<string, unknown>;
  device?: string | null;
  enrollments?: Enrollment[];
  /** แถวที่ services/membership.getMembership อ่าน (users.subscription_expires_at + subscriptions.plan_type) */
  membership?: Membership;
  /** แถว courses ของสินค้า MV Studio ตัวเต็ม (GET /product) */
  product?: Record<string, unknown> | null;
  /** คำสั่งซื้อของบัญชีนี้ (GET /product) */
  order?: Record<string, unknown> | null;
}

function fakeDb(state: State) {
  const calls: Array<{ sql: string; params: unknown[] }> = [];
  const db = {
    async query(sql: string, params: unknown[] = []) {
      calls.push({ sql, params });
      if (sql.includes('FROM users WHERE email')) {
        return { rows: state.user && state.user.email === params[0] ? [{ ...state.user }] : [] };
      }
      if (sql.includes('FROM users WHERE id')) {
        return { rows: state.user && state.user.id === params[0] ? [{ ...state.user }] : [] };
      }
      if (sql.includes('FROM desktop_app_access')) {
        return { rows: state.device === undefined ? [] : [{ device_id: state.device }] };
      }
      if (sql.includes('FROM course_enrollments e')) {
        // เลียน WHERE ของ hasPurchasedMvStudio: บัญชีนี้ + คอร์ส slug นี้ + approved + ไม่ใช่สิทธิ์สมาชิกอัตโนมัติ
        const hit = (state.enrollments ?? []).some((e) =>
          e.user_id === params[0] && e.slug === params[1] && e.status === 'approved'
          && (e.source ?? 'purchase') !== 'subscription');
        return { rows: hit ? [{ '?column?': 1 }] : [] };
      }
      if (sql.includes('FROM courses WHERE slug')) {
        return { rows: state.product && state.product.slug === params[0] ? [{ ...state.product }] : [] };
      }
      if (sql.includes('FROM course_enrollments WHERE user_id')) {
        return { rows: state.order ? [{ ...state.order }] : [] };
      }
      if (sql.includes('FROM users u')) {
        // services/membership.getMembership
        const m = state.membership;
        return { rows: [{ subscription_expires_at: m?.expires ?? null, plan_type: m?.plan_type ?? null, plan_days: m?.plan_days ?? null }] };
      }
      // services/desktopGoogleAuth.ensureGoogleUser (SELECT id FROM users WHERE email ตกเคสแรกด้านบนอยู่แล้ว)
      if (/^\s*UPDATE users SET google_id/.test(sql)) return { rows: [] };
      if (sql.includes('FROM system_settings') || sql.includes('FROM affiliate_tiers') || sql.includes('FROM affiliate_settings')) {
        return { rows: [] };
      }
      if (/^\s*INSERT INTO users/.test(sql)) {
        state.user = { ...user(), id: 99, email: params[0], password_hash: null };
        return { rows: [{ id: 99 }] };
      }
      if (/^\s*INSERT INTO desktop_app_access/.test(sql)) return { rows: [] };
      if (/^\s*UPDATE desktop_app_access/.test(sql)) return { rows: [] };
      if (/^\s*UPDATE users SET is_approved/.test(sql)) return { rows: [] };
      throw new Error('unexpected sql: ' + sql.slice(0, 60));
    },
  };
  return { db, calls };
}

function user(over: Record<string, unknown> = {}) {
  return {
    id: 42, email: 'aet@example.com', password_hash: HASH, is_admin: false, is_super_admin: false,
    is_guide_admin: false, is_approved: true, ...over,
  };
}

function versionDeps() {
  const reads: string[] = [];
  const deps = {
    readObject: async (key: string) => {
      reads.push(key);
      return Buffer.from(JSON.stringify({ latest: '1.2.0', exeKey: `${key.replace('/manifest.json', '')}/1.2.0/pack.zip` }));
    },
    signUrl: async (key: string) => `https://signed.example/${key}`,
    db: null,
  };
  return { deps, reads };
}

const GOOGLE_OK = async (credential: string) => {
  if (credential !== 'good-id-token') throw new Error('bad token');
  return { email: 'aet@example.com', googleId: 'sub-1' };
};

test('Auto Motion Post uses its own product, order and paid download access', async () => {
  const slug = 'vdo-eng-post';
  const state: State = {
    user: user(),
    product: { id: 74, name: 'Auto Motion Post', slug, price: 990, is_free: false },
    enrollments: [{ user_id: 42, slug: 'mv-studio', status: 'approved' }],
    order: { status: 'pending', paid_amount: 990 },
  };
  const { db } = fakeDb(state);
  const guest = await motionProduct(db);
  assert.equal(guest?.owned, false);
  assert.equal(guest?.enrollment, null);
  const item = await motionProduct(db, 42);
  assert.equal(item?.courseId, 74);
  assert.equal(item?.enrollment?.status, 'pending');
  assert.equal(item?.owned, false);
  assert.equal(withVat(item!.price), 1059.30);
  let signed = 0;
  const download = (size: number | null = 80) => motionDownload(db, 42, 'private.zip', async (key, ttl) => {
    signed++;
    assert.equal(ttl, 600);
    return 'signed/' + key;
  }, async () => size);
  assert.equal((await download()).status, 403);
  state.membership = { expires: '2099-01-01', plan_type: 'monthly', plan_days: 30 };
  assert.equal((await download()).status, 403);
  state.membership = { expires: '2099-01-01', plan_type: 'yearly', plan_days: 365 };
  assert.equal((await motionProduct(db, 42))?.owned, true);
  assert.equal((await download(null)).status, 404);
  assert.equal(signed, 0);
  assert.equal((await download()).status, 200);
  state.membership.expires = '2020-01-01';
  assert.equal((await download()).status, 403);
  state.enrollments = [{ user_id: 42, slug, status: 'approved' }];
  assert.deepEqual(await download(), { status: 200, body: { url: 'signed/private.zip' } });
  assert.equal(signed, 2);
});

function handlers(state: State) {
  const { db, calls } = fakeDb(state);
  const v = versionDeps();
  return { h: mvstudioHandlers(db, { version: v.deps, verifyGoogle: GOOGLE_OK }), calls, reads: v.reads };
}

const FUTURE = new Date(Date.now() + 200 * 86400000).toISOString();
const PAST = new Date(Date.now() - 86400000).toISOString();

function req(body: Record<string, unknown> = {}, headers: Record<string, string> = {}, userId?: number) {
  return { body, headers, userId } as unknown as Request & AuthRequest;
}

function res() {
  const state = { statusCode: 200, body: undefined as unknown, headers: {} as Record<string, string> };
  const r = {
    status(code: number) { state.statusCode = code; return r; },
    json(value: unknown) { state.body = value; return r; },
    set(name: string, value: string) { state.headers[name] = value; return r; },
  };
  return { state, res: r as unknown as Response };
}

const SLUG = DEFAULT_MVSTUDIO_COURSE_SLUG;

// ---- edition rules ---------------------------------------------------------------------------

test('mvstudioCourseSlug: ค่าเริ่มต้น mv-studio · ตั้ง env แล้วใช้ค่านั้น (ตัดช่องว่าง)', () => {
  assert.equal(mvstudioCourseSlug({}), 'mv-studio');
  assert.equal(mvstudioCourseSlug({ MVSTUDIO_COURSE_SLUG: '  mv-pro ' }), 'mv-pro');
  assert.equal(mvstudioCourseSlug({ MVSTUDIO_COURSE_SLUG: '' }), 'mv-studio');
});

test('edition: แอดมิน / super admin = full โดยไม่ต้องซื้อ', async () => {
  const { db, calls } = fakeDb({ enrollments: [] });
  assert.equal(await mvstudioEdition(db, user({ is_admin: true })), 'full');
  assert.equal(await mvstudioEdition(db, user({ is_super_admin: true })), 'full');
  assert.equal(calls.length, 0, 'แอดมินไม่ต้องถาม DB');
});

test('edition: ซื้อคอร์ส MV Studio แล้ว (approved) = full', async () => {
  const { db, calls } = fakeDb({ enrollments: [{ user_id: 42, slug: SLUG, status: 'approved' }] });
  assert.equal(await mvstudioEdition(db, user()), 'full');
  assert.deepEqual(calls[0].params, [42, SLUG]);
  assert.match(calls[0].sql, /e\.status = 'approved'/);
  assert.match(calls[0].sql, /<> 'subscription'/);
});

test('edition: ยัง pending / rejected = free', async () => {
  for (const status of ['pending', 'rejected']) {
    const { db } = fakeDb({ enrollments: [{ user_id: 42, slug: SLUG, status }] });
    assert.equal(await mvstudioEdition(db, user()), 'free', status);
  }
});

test('edition: ซื้อคอร์สอื่น / บัญชีอื่นซื้อ / ไม่มีอะไรเลย = free', async () => {
  const other = fakeDb({ enrollments: [{ user_id: 42, slug: 'some-other-course', status: 'approved' }] });
  assert.equal(await mvstudioEdition(other.db, user()), 'free');
  const someoneElse = fakeDb({ enrollments: [{ user_id: 7, slug: SLUG, status: 'approved' }] });
  assert.equal(await mvstudioEdition(someoneElse.db, user()), 'free');
  const none = fakeDb({});
  assert.equal(await mvstudioEdition(none.db, user()), 'free');
});

test('edition: แถวสิทธิ์สมาชิกอัตโนมัติ (source=subscription) ไม่นับเป็นการซื้อ', async () => {
  const { db } = fakeDb({ enrollments: [{ user_id: 42, slug: SLUG, status: 'approved', source: 'subscription' }] });
  assert.equal(await mvstudioEdition(db, user()), 'free');
});

test('edition: สมาชิกรายเดือนที่ยัง active = free (รายเดือนไม่ได้รุ่นเต็ม)', async () => {
  const { db } = fakeDb({ membership: { expires: FUTURE, plan_type: 'monthly', plan_days: 30 } });
  assert.equal(await mvstudioEdition(db, user()), 'free');
});

test('edition: สมาชิกรายปีที่ยัง active = full · แผนที่แอดมินสร้างเองยาว ≥ 365 วันก็นับ', async () => {
  const yearly = fakeDb({ membership: { expires: FUTURE, plan_type: 'yearly', plan_days: 365 } });
  assert.equal(await mvstudioEdition(yearly.db, user()), 'full');
  const custom = fakeDb({ membership: { expires: FUTURE, plan_type: 'promo-400d', plan_days: 400 } });
  assert.equal(await mvstudioEdition(custom.db, user()), 'full');
});

test('edition: สมาชิกรายปีที่หมดอายุแล้ว = free (กลับเป็นรุ่นฟรีเอง)', async () => {
  const { db } = fakeDb({ membership: { expires: PAST, plan_type: 'yearly', plan_days: 365 } });
  assert.equal(await mvstudioEdition(db, user()), 'free');
});

test('edition: ยัง active แต่ไม่มีแถว subscriptions (ไม่รู้แผน) = free', async () => {
  const { db } = fakeDb({ membership: { expires: FUTURE, plan_type: null, plan_days: null } });
  assert.equal(await mvstudioEdition(db, user()), 'free');
});

test('edition: ซื้อคอร์สแล้ว = full แม้เป็นสมาชิกรายเดือนหรือสมาชิกหมดแล้ว', async () => {
  const enrollments = [{ user_id: 42, slug: SLUG, status: 'approved' }];
  for (const membership of [
    { expires: FUTURE, plan_type: 'monthly', plan_days: 30 },
    { expires: PAST, plan_type: 'yearly', plan_days: 365 },
  ]) {
    const { db } = fakeDb({ enrollments, membership });
    assert.equal(await mvstudioEdition(db, user()), 'full');
  }
});

test('version/pro: สมาชิกรายปี active → ผ่าน · รายเดือน → 403 NOT_PURCHASED', async () => {
  const yearly = handlers({ user: user(), membership: { expires: FUTURE, plan_type: 'yearly', plan_days: 365 } });
  const ok = res();
  await yearly.h.versionPro(req({}, {}, 42), ok.res);
  assert.equal(ok.state.statusCode, 200);
  assert.deepEqual(yearly.reads, ['mvstudio/pro/manifest.json']);

  const monthly = handlers({ user: user(), membership: { expires: FUTURE, plan_type: 'monthly', plan_days: 30 } });
  const no = res();
  await monthly.h.versionPro(req({}, {}, 42), no.res);
  assert.equal(no.state.statusCode, 403);
  assert.equal((no.state.body as { code: string }).code, 'NOT_PURCHASED');
  assert.deepEqual(monthly.reads, []);
});

test('shapeMvStudioUser: ส่งแค่ {id, email, edition} ตามสัญญากับแอป', () => {
  assert.deepEqual(shapeMvStudioUser(user(), 'full'), { id: 42, email: 'aet@example.com', edition: 'full' });
});

// ---- login / device binding ------------------------------------------------------------------

test('login: รหัสผิด / ไม่มีบัญชี → 401 INVALID_CREDENTIALS', async () => {
  const { h } = handlers({ user: user() });
  for (const body of [{ email: 'aet@example.com', password: 'nope' }, { email: 'ghost@example.com', password: '442285' }]) {
    const r = res();
    await h.login(req(body), r.res);
    assert.equal(r.state.statusCode, 401);
    assert.equal((r.state.body as { code: string }).code, 'INVALID_CREDENTIALS');
  }
});

test('login: บัญชี Google (ไม่มี password_hash) → 401 GOOGLE_ONLY', async () => {
  const { h } = handlers({ user: user({ password_hash: null }) });
  const r = res();
  await h.login(req({ email: 'aet@example.com', password: 'x' }), r.res);
  assert.equal(r.state.statusCode, 401);
  assert.equal((r.state.body as { code: string }).code, 'GOOGLE_ONLY');
});

test('login: ข้อความ GOOGLE_ONLY ชี้ไปปุ่ม Google หรือตั้งรหัสที่หน้าโปรไฟล์', async () => {
  const { h } = handlers({ user: user({ password_hash: null }) });
  const r = res();
  await h.login(req({ email: 'aet@example.com', password: 'x' }), r.res);
  const msg = (r.state.body as { error: string }).error;
  assert.match(msg, /เข้าสู่ระบบด้วย Google/);
  assert.match(msg, /โปรไฟล์/);
});

test('google: token ปลอม → 401 GOOGLE_INVALID · ไม่ส่ง credential → 400 · ไม่สร้างบัญชี', async () => {
  const { h, calls } = handlers({ user: user() });
  const orig = console.warn;
  console.warn = () => {};
  try {
    const bad = res();
    await h.google(req({ credential: 'forged', device_id: 'dev-1' }), bad.res);
    assert.equal(bad.state.statusCode, 401);
    assert.equal((bad.state.body as { code: string }).code, 'GOOGLE_INVALID');
  } finally {
    console.warn = orig;
  }
  const none = res();
  await h.google(req({ device_id: 'dev-1' }), none.res);
  assert.equal(none.state.statusCode, 400);
  assert.equal(calls.filter((c) => /INSERT INTO users/.test(c.sql)).length, 0);
});

test('google: บัญชีมีอยู่แล้ว → ล็อกอินเข้าบัญชีนั้น ผูก google_id + ผูกเครื่อง mvstudio + edition ตามสิทธิ์', async () => {
  const { h, calls } = handlers({ user: user(), enrollments: [{ user_id: 42, slug: SLUG, status: 'approved' }] });
  const r = res();
  await h.google(req({ credential: 'good-id-token', device_id: 'dev-G' }), r.res);
  assert.equal(r.state.statusCode, 200);
  const body = r.state.body as { token: string; user: unknown };
  const claims = jwt.verify(body.token, 'test-secret') as { userId: number; app: string };
  assert.equal(claims.userId, 42);
  assert.equal(claims.app, 'mvstudio');
  assert.deepEqual(body.user, { id: 42, email: 'aet@example.com', edition: 'full' });
  assert.ok(calls.some((c) => /UPDATE users SET google_id/.test(c.sql) && c.params[0] === 'sub-1' && c.params[1] === 42));
  assert.ok(!calls.some((c) => /INSERT INTO users/.test(c.sql)), 'ไม่สร้างซ้ำ');
  const bind = calls.find((c) => /INSERT INTO desktop_app_access/.test(c.sql));
  assert.deepEqual(bind!.params, [42, 'mvstudio', 'dev-G']);
});

test('google: ยังไม่มีบัญชี → สร้างให้ (ไม่มีรหัสผ่าน) แล้วล็อกอินเป็นรุ่นฟรี', async () => {
  const { h, calls } = handlers({ user: undefined });
  const r = res();
  await h.google(req({ credential: 'good-id-token', device_id: 'dev-G' }), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.deepEqual((r.state.body as { user: unknown }).user, { id: 99, email: 'aet@example.com', edition: 'free' });
  const ins = calls.find((c) => /INSERT INTO users/.test(c.sql));
  assert.ok(ins);
  assert.match(ins!.sql, /NULL, \$2/, 'บัญชี Google ไม่มีรหัสผ่าน');
});

test('login: สำเร็จ → token ที่ middleware ตรวจได้ (app mvstudio) + ผูกเครื่อง app_key mvstudio + user free', async () => {
  const { h, calls } = handlers({ user: user(), enrollments: [] });
  const r = res();
  await h.login(req({ email: 'aet@example.com', password: '442285', device_id: 'dev-1' }), r.res);
  assert.equal(r.state.statusCode, 200);
  const body = r.state.body as { token: string; user: unknown };
  const claims = jwt.verify(body.token, 'test-secret') as { userId: number; email: string; isAdmin: boolean; app: string; exp: number; iat: number };
  assert.equal(claims.userId, 42);
  assert.equal(claims.email, 'aet@example.com');
  assert.equal(claims.isAdmin, false);
  assert.equal(claims.app, 'mvstudio');
  assert.equal(claims.exp - claims.iat, 7 * 86400, 'อายุ token เท่า Triple Idol (7 วัน)');
  assert.deepEqual(body.user, { id: 42, email: 'aet@example.com', edition: 'free' });
  const bind = calls.find((c) => /INSERT INTO desktop_app_access/.test(c.sql));
  assert.ok(bind, 'login ต้องจดเครื่องที่ถือเซสชัน');
  assert.deepEqual(bind!.params, [42, 'mvstudio', 'dev-1']);
});

test('login: ซื้อคอร์สแล้ว → edition full ตั้งแต่ล็อกอิน', async () => {
  const { h } = handlers({ user: user(), enrollments: [{ user_id: 42, slug: SLUG, status: 'approved' }] });
  const r = res();
  await h.login(req({ email: 'aet@example.com', password: '442285', device_id: 'dev-1' }), r.res);
  assert.equal((r.state.body as { user: { edition: string } }).user.edition, 'full');
});

test('login: บัญชีที่ยังไม่ approve ถูก approve ให้เหมือนเว็บ', async () => {
  const { h, calls } = handlers({ user: user({ is_approved: false }) });
  const r = res();
  await h.login(req({ email: 'aet@example.com', password: '442285' }), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.ok(calls.some((c) => /UPDATE users SET is_approved/.test(c.sql)));
});

test('me: เครื่องอื่นล็อกอินทับ → 401 DEVICE_CHANGED · เครื่องเดิม/ไม่บอกเครื่อง → ผ่าน', async () => {
  const { h } = handlers({ user: user(), device: 'dev-1' });
  const kicked = res();
  await h.me(req({}, { 'x-device-id': 'dev-2' }, 42), kicked.res);
  assert.equal(kicked.state.statusCode, 401);
  assert.equal((kicked.state.body as { code: string }).code, 'DEVICE_CHANGED');

  const same = res();
  await h.me(req({}, { 'x-device-id': 'dev-1' }, 42), same.res);
  assert.equal(same.state.statusCode, 200);
  assert.deepEqual((same.state.body as { user: unknown }).user, { id: 42, email: 'aet@example.com', edition: 'free' });

  const blind = res();
  await h.me(req({}, {}, 42), blind.res);
  assert.equal(blind.state.statusCode, 200);
});

test('me: บัญชีถูกลบไปแล้ว → 401 UNAUTHORIZED', async () => {
  const { h } = handlers({ user: undefined });
  const r = res();
  await h.me(req({}, {}, 42), r.res);
  assert.equal(r.state.statusCode, 401);
  assert.equal((r.state.body as { code: string }).code, 'UNAUTHORIZED');
});

test('refresh: ออก token ใหม่ให้เครื่องที่ถือเซสชัน · เครื่องอื่นได้ DEVICE_CHANGED', async () => {
  const { h } = handlers({ user: user(), device: 'dev-1' });
  const ok = res();
  await h.refresh(req({}, { 'x-device-id': 'dev-1' }, 42), ok.res);
  assert.equal(ok.state.statusCode, 200);
  const body = ok.state.body as { token: string; user: { edition: string } };
  assert.equal((jwt.verify(body.token, 'test-secret') as { app: string }).app, 'mvstudio');
  assert.equal(body.user.edition, 'free');

  const no = res();
  await h.refresh(req({}, { 'x-device-id': 'dev-9' }, 42), no.res);
  assert.equal(no.state.statusCode, 401);
  assert.equal((no.state.body as { code: string }).code, 'DEVICE_CHANGED');
});

test('logout: ปล่อยเครื่องของ app_key mvstudio ด้วย device ที่ส่งมา → {ok:true}', async () => {
  const { h, calls } = handlers({ user: user() });
  const r = res();
  await h.logout(req({}, { 'x-device-id': 'dev-1' }, 42), r.res);
  assert.deepEqual(r.state.body, { ok: true });
  const rel = calls.find((c) => /UPDATE desktop_app_access/.test(c.sql));
  assert.deepEqual(rel!.params, [42, 'mvstudio', 'dev-1']);
});

// ---- version feeds ---------------------------------------------------------------------------

test('version/app: รุ่น 1.x บัญชีไหนก็ได้ → อ่าน mvstudio/app/manifest.json ครั้งเดียว (รุ่น 2.x ดู mvstudioRelease.test.ts)', async () => {
  const { h, reads } = handlers({ user: user() });
  const r = res();
  await h.versionApp(req({}, {}, 42), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.deepEqual(reads, ['mvstudio/app/manifest.json']);
  assert.equal((r.state.body as { latest: string }).latest, '1.2.0');
});

test('version/pro: ยังไม่ซื้อ → 403 NOT_PURCHASED และไม่แตะ S3', async () => {
  const { h, reads } = handlers({ user: user(), enrollments: [{ user_id: 42, slug: SLUG, status: 'pending' }] });
  const r = res();
  await h.versionPro(req({}, {}, 42), r.res);
  assert.equal(r.state.statusCode, 403);
  assert.equal((r.state.body as { code: string }).code, 'NOT_PURCHASED');
  assert.deepEqual(reads, []);
});

test('version/pro: ซื้อแล้ว / แอดมิน → อ่าน mvstudio/pro/manifest.json แล้ว presign', async () => {
  for (const state of [
    { user: user(), enrollments: [{ user_id: 42, slug: SLUG, status: 'approved' }] },
    { user: user({ is_admin: true }), enrollments: [] },
  ]) {
    const { h, reads } = handlers(state);
    const r = res();
    await h.versionPro(req({}, {}, 42), r.res);
    assert.equal(r.state.statusCode, 200);
    assert.deepEqual(reads, ['mvstudio/pro/manifest.json']);
    assert.equal((r.state.body as { url: string }).url, 'https://signed.example/mvstudio/pro/1.2.0/pack.zip');
  }
});

test('ทุก handler ตอบ 500 แทนที่จะพัง เมื่อ DB ล้ม', async () => {
  const db = { async query() { throw new Error('db down'); } };
  const h = mvstudioHandlers(db, { version: versionDeps().deps, verifyGoogle: GOOGLE_OK });
  const orig = console.error;
  console.error = () => {};
  try {
    for (const run of [
      (r: Response) => h.login(req({ email: 'aet@example.com', password: 'x' }), r),
      (r: Response) => h.google(req({ credential: 'good-id-token' }), r),
      (r: Response) => h.me(req({}, {}, 42), r),
      (r: Response) => h.refresh(req({}, {}, 42), r),
      (r: Response) => h.logout(req({}, {}, 42), r),
      (r: Response) => h.versionPro(req({}, {}, 42), r),
    ]) {
      const r = res();
      await run(r.res);
      assert.equal(r.state.statusCode, 500);
    }
  } finally {
    console.error = orig;
  }
});

// ---- course slip auto-approve ----------------------------------------------------------------

const NOW = new Date('2026-12-14T10:00:00.000Z');
const ACCOUNTS = ['2313088165'];

function slip(over: Record<string, unknown> = {}, raw: Record<string, unknown> = {}) {
  return {
    isDuplicate: false,
    matchedAccount: {
      bank: { nameTh: '', nameEn: '', code: '', shortCode: '' },
      nameTh: '', nameEn: '', type: 'JURISTIC' as const, bankNumber: '231-3-08816-5',
    },
    amountInSlip: 990,
    rawSlip: { transRef: 'TX-1', date: '2026-12-14T09:30:00.000Z', ...raw },
    ...over,
  };
}

function decide(check: Parameters<typeof decideCourseSlip>[0]['check'], expectedAmount = 990) {
  return decideCourseSlip({ expectedAmount, expectedAccounts: ACCOUNTS, check, now: NOW });
}

test('expectedReceiverAccounts: PAYMENT_BANK_ACCOUNT คั่น , ได้ ตัดขีด · ไม่ตั้ง = บัญชีเดียวกับสมาชิก', () => {
  assert.deepEqual(expectedReceiverAccounts({ PAYMENT_BANK_ACCOUNT: '123-4-56789-0, 999' }), ['1234567890', '999']);
  assert.deepEqual(expectedReceiverAccounts({}), ['2313088165']);
});

test('shouldTryAutoApprove: flag ปิด / คอร์สฟรี / ไม่มีสลิป / ยอด 0 → ไม่ลอง (flow เดิม)', () => {
  const base = { autoApproveSlip: true, isFree: false, hasSlip: true, expectedAmount: 990 };
  assert.equal(shouldTryAutoApprove(base), true);
  assert.equal(shouldTryAutoApprove({ ...base, autoApproveSlip: false }), false);
  assert.equal(shouldTryAutoApprove({ ...base, autoApproveSlip: null }), false);
  assert.equal(shouldTryAutoApprove({ ...base, isFree: true }), false);
  assert.equal(shouldTryAutoApprove({ ...base, hasSlip: false }), false);
  assert.equal(shouldTryAutoApprove({ ...base, expectedAmount: 0 }), false);
  assert.equal(shouldTryAutoApprove({ ...base, expectedAmount: NaN }), false);
});

test('decideCourseSlip: สลิปดี → อนุมัติ (ยอดพอดี หรือโอนเกิน)', () => {
  assert.deepEqual(decide({ ok: true, data: slip() }), { approve: true, transRef: 'TX-1', amount: 990 });
  assert.equal(decide({ ok: true, data: slip({ amountInSlip: 1000 }) }).approve, true);
  // ยอดหลังส่วนลดโค้ด (paid_amount) คือยอดที่ต้องเทียบ
  assert.equal(decide({ ok: true, data: slip({ amountInSlip: 891 }) }, 891).approve, true);
});

test('decideCourseSlip: ยอดขาด / บัญชีผู้รับผิด / ไม่รู้ผู้รับ / สลิปซ้ำ / Thunder ล่ม / สลิปเก่า → ไม่อนุมัติ', () => {
  const reason = (d: ReturnType<typeof decide>) => (d.approve ? 'APPROVED' : d.reason);
  assert.equal(reason(decide({ ok: true, data: slip({ amountInSlip: 989 }) })), 'INVALID_AMOUNT');
  assert.equal(reason(decide({ ok: true, data: slip({ amountInSlip: 891 }) }, 990)), 'INVALID_AMOUNT');
  assert.equal(reason(decide({ ok: true, data: slip({ matchedAccount: { ...slip().matchedAccount, bankNumber: '111-1-11111-1' } }) })), 'INVALID_ACCOUNT');
  assert.equal(reason(decide({ ok: true, data: slip({ matchedAccount: null }) })), 'INVALID_ACCOUNT');
  assert.equal(reason(decide({ ok: true, data: slip({ isDuplicate: true }) })), 'DUPLICATE_SLIP');
  assert.equal(reason(decide({ ok: false, code: 'TIMEOUT' })), 'THUNDER_ERROR:TIMEOUT');
  assert.equal(reason(decide({ ok: true, data: slip({}, { date: '2026-12-12T09:00:00.000Z' }) })), 'EXPIRED_SLIP');
  assert.equal(reason(decide({ ok: true, data: slip({}, { transRef: '' }) })), 'NO_TRANS_REF');
});

interface PoolState { dupRef?: boolean; notPending?: boolean; failUpdate?: boolean }

function fakePool(state: PoolState = {}) {
  const calls: string[] = [];
  const params: unknown[][] = [];
  let released = 0;
  const client = {
    async query(sql: string, values: unknown[] = []) {
      calls.push(sql.trim().split(/\s+/).slice(0, 3).join(' '));
      params.push(values);
      if (/^\s*INSERT INTO verified_slips/.test(sql)) {
        if (state.dupRef) throw Object.assign(new Error('duplicate key'), { code: '23505' });
        return { rows: [] };
      }
      if (/^\s*UPDATE course_enrollments/.test(sql)) {
        if (state.failUpdate) throw new Error('db down');
        return { rows: state.notPending ? [] : [{ id: 5, user_id: 42, course_id: 9, status: 'approved', paid_amount: '990.00' }] };
      }
      return { rows: [] };
    },
    release() { released++; },
  };
  return { pool: { connect: async () => client }, calls, params, releasedCount: () => released };
}

const ENROLLMENT = { id: 5, user_id: 42, course_id: 9, paid_amount: '990.00' };
const COURSE_ON = { auto_approve_slip: true, is_free: false };
const IMAGE = { buffer: Buffer.from('img'), mimetype: 'image/jpeg' };

function verifyWith(data: ReturnType<typeof slip> | Error) {
  let called = 0;
  return {
    verify: async () => { called++; if (data instanceof Error) throw data; return data as any; },
    calls: () => called,
  };
}

beforeEach(() => resetVerifySlots());

test('tryAutoApproveCourseSlip: flag ปิด → pending ไม่เรียก Thunder ไม่แตะ DB', async () => {
  const p = fakePool();
  const v = verifyWith(slip());
  const r = await tryAutoApproveCourseSlip(p.pool, { enrollment: ENROLLMENT, course: { auto_approve_slip: false }, slip: IMAGE },
    { verify: v.verify, now: () => NOW, expectedAccounts: ACCOUNTS });
  assert.deepEqual(r, { approved: false, reason: 'NOT_ELIGIBLE' });
  assert.equal(v.calls(), 0);
  assert.equal(p.calls.length, 0);
});

test('tryAutoApproveCourseSlip: สลิปดี → จด transRef + approved ใน transaction เดียว', async () => {
  const p = fakePool();
  const r = await tryAutoApproveCourseSlip(p.pool, { enrollment: ENROLLMENT, course: COURSE_ON, slip: IMAGE },
    { verify: verifyWith(slip()).verify, now: () => NOW, expectedAccounts: ACCOUNTS });
  assert.equal(r.approved, true);
  assert.equal((r as { enrollment: { status: string } }).enrollment.status, 'approved');
  assert.deepEqual(p.calls, ['BEGIN', 'INSERT INTO verified_slips', 'UPDATE course_enrollments SET', 'COMMIT']);
  assert.deepEqual(p.params[1], ['TX-1', 42, 'course_9', 990]);
  assert.equal(p.releasedCount(), 1);
});

test('withVat: 990 → 1059.3 (ปัดสตางค์)', () => {
  assert.equal(withVat(990), 1059.3);
  assert.equal(withVat(891), 953.37);
});

test('tryAutoApproveCourseSlip: โปรแกรม (content_type program) ต้องโอนรวม VAT 7%', async () => {
  const program = { ...COURSE_ON, content_type: 'program' };
  const short = await tryAutoApproveCourseSlip(fakePool().pool, { enrollment: ENROLLMENT, course: program, slip: IMAGE },
    { verify: verifyWith(slip({ amountInSlip: 990 })).verify, now: () => NOW, expectedAccounts: ACCOUNTS });
  assert.deepEqual(short, { approved: false, reason: 'INVALID_AMOUNT' });
  const p = fakePool();
  const ok = await tryAutoApproveCourseSlip(p.pool, { enrollment: ENROLLMENT, course: program, slip: IMAGE },
    { verify: verifyWith(slip({ amountInSlip: 1059.3 })).verify, now: () => NOW, expectedAccounts: ACCOUNTS });
  assert.equal(ok.approved, true);
  assert.deepEqual(p.params[1], ['TX-1', 42, 'course_9', 1059.3]);
});

test('tryAutoApproveCourseSlip: transRef เคยใช้แล้ว (UNIQUE ชน) → pending ไม่อนุมัติ', async () => {
  const p = fakePool({ dupRef: true });
  const r = await tryAutoApproveCourseSlip(p.pool, { enrollment: ENROLLMENT, course: COURSE_ON, slip: IMAGE },
    { verify: verifyWith(slip()).verify, now: () => NOW, expectedAccounts: ACCOUNTS });
  assert.deepEqual(r, { approved: false, reason: 'DUPLICATE_SLIP' });
  assert.ok(!p.calls.some((c) => c.startsWith('UPDATE course_enrollments')));
  assert.ok(p.calls.includes('ROLLBACK'));
  assert.equal(p.releasedCount(), 1);
});

test('tryAutoApproveCourseSlip: ยอดผิด / บัญชีผิด / Thunder ล่ม → pending ไม่แตะ DB', async () => {
  const cases: Array<[ReturnType<typeof slip> | Error, string]> = [
    [slip({ amountInSlip: 500 }), 'INVALID_AMOUNT'],
    [slip({ matchedAccount: { ...slip().matchedAccount, bankNumber: '000' } }), 'INVALID_ACCOUNT'],
    [Object.assign(new Error('down'), { code: 'NETWORK_ERROR' }), 'THUNDER_ERROR:NETWORK_ERROR'],
    [new Error('weird'), 'THUNDER_ERROR:UNKNOWN'],
  ];
  for (const [data, reason] of cases) {
    const p = fakePool();
    const r = await tryAutoApproveCourseSlip(p.pool, { enrollment: ENROLLMENT, course: COURSE_ON, slip: IMAGE },
      { verify: verifyWith(data).verify, now: () => NOW, expectedAccounts: ACCOUNTS });
    assert.deepEqual(r, { approved: false, reason });
    assert.equal(p.calls.length, 0, reason);
  }
});

test('tryAutoApproveCourseSlip: แอดมินจัดการแถวไปก่อนแล้ว (ไม่ pending) → ถอย ไม่จด transRef ค้าง', async () => {
  const p = fakePool({ notPending: true });
  const r = await tryAutoApproveCourseSlip(p.pool, { enrollment: ENROLLMENT, course: COURSE_ON, slip: IMAGE },
    { verify: verifyWith(slip()).verify, now: () => NOW, expectedAccounts: ACCOUNTS });
  assert.deepEqual(r, { approved: false, reason: 'NOT_PENDING' });
  assert.equal(p.calls.at(-1), 'ROLLBACK');
});

test('tryAutoApproveCourseSlip: DB ล้มกลางทาง → pending (ไม่โยน error ใส่ผู้ซื้อ)', async () => {
  const p = fakePool({ failUpdate: true });
  const orig = console.error;
  console.error = () => {};
  try {
    const r = await tryAutoApproveCourseSlip(p.pool, { enrollment: ENROLLMENT, course: COURSE_ON, slip: IMAGE },
      { verify: verifyWith(slip()).verify, now: () => NOW, expectedAccounts: ACCOUNTS });
    assert.deepEqual(r, { approved: false, reason: 'DB_ERROR' });
  } finally {
    console.error = orig;
  }
  assert.ok(p.calls.includes('ROLLBACK'));
  assert.equal(p.releasedCount(), 1);
});

test('takeVerifySlot: เกิน 10 ครั้ง/10 นาที ต่อบัญชี → ข้าม Thunder · บัญชีอื่นไม่โดน · หมดรอบแล้วกลับมาได้', () => {
  const t0 = 1_000_000;
  for (let i = 0; i < VERIFY_MAX_PER_WINDOW; i++) assert.equal(takeVerifySlot(42, t0), true);
  assert.equal(takeVerifySlot(42, t0), false);
  assert.equal(takeVerifySlot(43, t0), true);
  assert.equal(takeVerifySlot(42, t0 + 10 * 60 * 1000), true);
});

// ---- GET /product (การ์ดซื้อตัวเต็มในหน้า /programs/mv-studio) -------------------------------------

const PRODUCT = {
  id: 9, slug: SLUG, name: 'MV Studio ตัวเต็ม', price: '1290.00', discount_price: '990.00', is_free: false, auto_approve_slip: true,
};

test('product: ไม่ล็อกอิน → ราคา + autoApprove · owned false · edition/enrollment null', async () => {
  const { h, calls } = handlers({ product: PRODUCT });
  const r = res();
  await h.product(req(), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.deepEqual(r.state.body, {
    courseId: 9, slug: SLUG, name: 'MV Studio ตัวเต็ม', price: 1290, discountPrice: 990, isFree: false,
    autoApprove: true, loggedIn: false, owned: false, edition: null, enrollment: null, downloadReady: false,
  });
  assert.equal(r.state.headers['Cache-Control'], 'no-store');
  assert.ok(!calls.some((c) => /FROM users/.test(c.sql)), 'ไม่ล็อกอินไม่ต้องอ่านบัญชี');
});

test('product: ล็อกอิน + มีสลิปรอตรวจ → owned false พร้อมสถานะ pending และยอดเดิม', async () => {
  const { h } = handlers({
    user: user(), product: PRODUCT,
    order: { status: 'pending', paid_amount: '891.00', refcode: 'abc', rejection_reason: null },
  });
  const r = res();
  await h.product(req({}, {}, 42), r.res);
  const body = r.state.body as { owned: boolean; edition: string; loggedIn: boolean; enrollment: unknown };
  assert.equal(body.loggedIn, true);
  assert.equal(body.owned, false);
  assert.equal(body.edition, 'free');
  assert.deepEqual(body.enrollment, { status: 'pending', paid_amount: 891, refcode: 'abc', rejection_reason: null });
});

test('product: ซื้อแล้ว / สมาชิกรายปี / แอดมิน → owned true (กติกาเดียวกับแอป)', async () => {
  for (const state of [
    { user: user(), product: PRODUCT, enrollments: [{ user_id: 42, slug: SLUG, status: 'approved' }] },
    { user: user(), product: PRODUCT, membership: { expires: FUTURE, plan_type: 'yearly', plan_days: 365 } },
    { user: user({ is_admin: true }), product: PRODUCT },
  ]) {
    const { h } = handlers(state);
    const r = res();
    await h.product(req({}, {}, 42), r.res);
    const body = r.state.body as { owned: boolean; edition: string };
    assert.equal(body.owned, true);
    assert.equal(body.edition, 'full');
  }
});

test('product: สมาชิกรายเดือน → owned false', async () => {
  const { h } = handlers({ user: user(), product: PRODUCT, membership: { expires: FUTURE, plan_type: 'monthly', plan_days: 30 } });
  const r = res();
  await h.product(req({}, {}, 42), r.res);
  assert.equal((r.state.body as { owned: boolean }).owned, false);
});

test('product: ยังไม่มีแถวสินค้า/ปิดขาย → 404 NOT_CONFIGURED', async () => {
  const { h } = handlers({ product: null });
  const r = res();
  await h.product(req(), r.res);
  assert.equal(r.state.statusCode, 404);
  assert.equal((r.state.body as { code: string }).code, 'NOT_CONFIGURED');
});

test('product: token ของบัญชีที่ถูกลบไปแล้ว → ตอบแบบคนไม่ล็อกอิน (ไม่ 401)', async () => {
  const { h } = handlers({ user: undefined, product: PRODUCT });
  const r = res();
  await h.product(req({}, {}, 42), r.res);
  assert.equal(r.state.statusCode, 200);
  assert.equal((r.state.body as { loggedIn: boolean }).loggedIn, false);
});

// ---- สินค้าโปรแกรม (content_type 'program' · migration 081) ---------------------------------------

test('programProducts: SQL กรองโปรแกรมออก · แถวโปรแกรมเปิดเป็นคอร์สได้ 404 พร้อม program_slug', async () => {
  const { notProgramSql, isProgramRow, programNotCourseBody, programPageSlugFor } = await import('../../services/programProducts.js');
  assert.equal(notProgramSql('c'), "c.content_type <> 'program'");
  assert.equal(isProgramRow({ content_type: 'program' }), true);
  assert.equal(isProgramRow({ content_type: 'course' }), false);
  assert.equal(isProgramRow(null), false);
  assert.deepEqual(programNotCourseBody(SLUG), { error: 'รายการนี้เป็นโปรแกรม ไม่ใช่คอร์ส', code: 'PROGRAM_PRODUCT', program_slug: 'mv-studio' });
  // slug คอร์สถูกตั้งผ่าน env เป็นค่าอื่น → ยังพาไปหน้า mv-studio
  assert.equal(programPageSlugFor('mvs-full', { MVSTUDIO_COURSE_SLUG: 'mvs-full' }), 'mv-studio');
  assert.equal(programPageSlugFor('other-program', {}), 'other-program');
});

// ---- /download (ลิงก์เดิม) -----------------------------------------------------------------

test('download: ลิงก์เดิมพาไปหน้าขายโดยไม่อ่านหรือเซ็นลิงก์ไฟล์', async () => {
  const { h, reads } = handlers({ user: user() });
  let redirected: [number, string] | null = null;
  const r = res();
  (r.res as unknown as { redirect: (c: number, u: string) => void }).redirect = (c, u) => { redirected = [c, u]; };
  await h.download(req(), r.res);
  assert.deepEqual(reads, []);
  assert.deepEqual(redirected, [302, 'https://www.triple-school.com/programs/mv-studio']);
});

test('download: ยังไม่มีรุ่นก็เปิดหน้าขายได้', async () => {
  const { db } = fakeDb({ user: user() });
  const h = mvstudioHandlers(db, {
    version: { readObject: async () => null, signUrl: async (k: string) => k, db: null },
    verifyGoogle: GOOGLE_OK,
  });
  const r = res();
  let redirected: [number, string] | null = null;
  Object.assign(r.res, { redirect: (c: number, u: string) => { redirected = [c, u]; } });
  await h.download(req(), r.res);
  assert.deepEqual(redirected, [302, 'https://www.triple-school.com/programs/mv-studio']);
});
test('Auto Motion Post desktop auth uses its own entitlement and device binding', async () => {
  const state: State = {
    user: user(), device: 'motion-device',
    enrollments: [{user_id:42,slug:'mv-studio',status:'approved'}],
  };
  const {db,calls}=fakeDb(state);
  const h=motionAuthHandlers(db);
  const login=res();
  await h.login(req({email:'aet@example.com',password:'442285',device_id:'motion-device'}),login.res);
  const initial=login.state.body as {token:string,user:{edition:string}};
  assert.equal(initial.user.edition,'free');
  assert.equal((jwt.verify(initial.token,'test-secret') as {app:string}).app,'vdo-eng-post');
  assert.ok(calls.some(c=>c.sql.includes('INSERT INTO desktop_app_access')&&c.params[1]==='vdo-eng-post'));
  state.enrollments=[{user_id:42,slug:'vdo-eng-post',status:'approved'}];
  const entitled=res();await h.me(req({}, {'x-device-id':'motion-device'},42),entitled.res);
  assert.equal((entitled.state.body as {user:{edition:string}}).user.edition,'full');
  state.enrollments=[];
  state.membership={expires:FUTURE,plan_type:'yearly',plan_days:365};
  const yearly=res();await h.refresh(req({}, {'x-device-id':'motion-device'},42),yearly.res);
  assert.equal((yearly.state.body as {user:{edition:string}}).user.edition,'full');
  state.membership.expires=PAST;
  const expired=res();await h.me(req({}, {'x-device-id':'motion-device'},42),expired.res);
  assert.equal((expired.state.body as {user:{edition:string}}).user.edition,'free');
  const changed=res();await h.me(req({}, {'x-device-id':'another-device'},42),changed.res);
  assert.equal(changed.state.statusCode,401);
  state.device=null;
  const loggedOut=res();await h.me(req({}, {'x-device-id':'motion-device'},42),loggedOut.res);
  assert.equal(loggedOut.state.statusCode,401);
});
test('Thaimart Affiliate Auto signs in with its own app key, product and device, apart from Auto Motion Post', async () => {
  const {THAIMART_PROGRAM,requireProgramToken}=await import('../motionAuth.js');
  const state: State = {user: user(), device: 'thaimart-device', enrollments: [{user_id:42,slug:'vdo-eng-post',status:'approved'}]};
  const {db,calls}=fakeDb(state);
  const h=motionAuthHandlers(db,{program:THAIMART_PROGRAM,verifyGoogle:GOOGLE_OK});
  const login=res();
  await h.login(req({email:'aet@example.com',password:'442285',device_id:'thaimart-device'}),login.res);
  const body=login.state.body as {token:string,user:{edition:string}};
  assert.equal(body.user.edition,'free');
  assert.equal((jwt.verify(body.token,'test-secret') as {app:string}).app,'affiliate-link-post');
  assert.ok(calls.some(c=>c.sql.includes('INSERT INTO desktop_app_access')&&c.params[1]==='affiliate-link-post'));
  state.enrollments=[{user_id:42,slug:'affiliate-link-post',status:'approved'}];
  const bought=res();await h.me(req({}, {'x-device-id':'thaimart-device'},42),bought.res);
  assert.equal((bought.state.body as {user:{edition:string}}).user.edition,'full');
  const google=res();
  await h.google(req({credential:'good-id-token', device_id:'thaimart-device'}),google.res);
  assert.equal((google.state.body as {user:{edition:string}}).user.edition,'full');
  const guard=requireProgramToken('affiliate-link-post','Thaimart Affiliate Auto');
  for(const [app,ok] of [['affiliate-link-post',true],['vdo-eng-post',false],['mvstudio',false]] as const){
    const r=res();let passed=false;
    guard(req({}, {authorization:'Bearer '+jwt.sign({userId:42,app},'test-secret')}),r.res,()=>{passed=true;});
    assert.equal(passed,ok);
  }
});
test('Auto Motion Post login and logout leave the MV Studio device session unchanged', async () => {
  const state: State = {user:user(), enrollments:[{user_id:42,slug:'vdo-eng-post',status:'approved'}]};
  const {db}=fakeDb(state);
  const devices=new Map<string,string|null>([['mvstudio','mv-device'],['vdo-eng-post','old-motion-device']]);
  const query=db.query.bind(db);
  db.query=async(sql:string,params:unknown[]=[])=>{
    const key=String(params[1]);
    if(sql.includes('FROM desktop_app_access'))return {rows:[{device_id:devices.get(key)??null}]};
    if(sql.trimStart().startsWith('INSERT INTO desktop_app_access')){devices.set(key,String(params[2]));return {rows:[]};}
    if(sql.trimStart().startsWith('UPDATE desktop_app_access')){
      if(params[2]==null||devices.get(key)==null||devices.get(key)===params[2])devices.set(key,null);
      return {rows:[]};
    }
    return query(sql,params);
  };
  const motion=motionAuthHandlers(db,{verifyGoogle:GOOGLE_OK});
  const mv=mvstudioHandlers(db,{version:versionDeps().deps});
  const login=res();
  await motion.login(req({email:'aet@example.com',password:'442285',device_id:'new-motion-device'}),login.res);
  assert.equal(devices.get('vdo-eng-post'),'new-motion-device');
  assert.equal(devices.get('mvstudio'),'mv-device');
  const before=res();await mv.me(req({}, {'x-device-id':'mv-device'},42),before.res);
  assert.equal(before.state.statusCode,200);
  assert.equal((before.state.body as {user:{edition:string}}).user.edition,'free');
  const google=res();await motion.google(req({credential:'good-id-token',device_id:'google-motion-device'}),google.res);
  assert.equal(google.state.statusCode,200);
  assert.equal(devices.get('mvstudio'),'mv-device');
  assert.equal(devices.get('vdo-eng-post'),'google-motion-device');
  assert.equal((jwt.verify((google.state.body as {token:string}).token,'test-secret') as {app:string}).app,'vdo-eng-post');
  const out=res();await motion.logout(req({}, {'x-device-id':'google-motion-device'},42),out.res);
  assert.equal(devices.get('vdo-eng-post'),null);
  assert.equal(devices.get('mvstudio'),'mv-device');
  const after=res();await mv.me(req({}, {'x-device-id':'mv-device'},42),after.res);
  assert.equal(after.state.statusCode,200);
});
test('Rejected Google credentials cannot bind an Auto Motion Post device', async()=>{
  const {db,calls}=fakeDb({user:user()});
  const motion=motionAuthHandlers(db,{verifyGoogle:async()=>{throw Error('invalid')}});
  const r=res();
  const warn=console.warn;console.warn=()=>{};
  try{await motion.google(req({credential:'invalid-google',device_id:'motion-device'}),r.res);}
  finally{console.warn=warn;}
  assert.equal(r.state.statusCode,401);
  assert.equal(calls.filter(c=>c.sql.includes('desktop_app_access')).length,0);
});
test('MV Studio and website tokens cannot authorize Auto Motion Post account endpoints', async()=>{
  const {requireMotionToken}=await import('../motionAuth.js');
  for(const app of ['mvstudio','website',undefined]){
    const token=jwt.sign({userId:42,...(app?{app}:{})},'test-secret');
    const r=res();let passed=false;
    requireMotionToken(req({}, {authorization:'Bearer '+token}),r.res,()=>{passed=true;});
    assert.equal(passed,false);
    assert.equal(r.state.statusCode,401);
  }
  const token=jwt.sign({userId:42,app:'vdo-eng-post'},'test-secret');
  const r=res();let passed=false;
  requireMotionToken(req({}, {authorization:'Bearer '+token}),r.res,()=>{passed=true;});
  assert.equal(passed,true);
});
test('Auto Motion Post desktop and download enforce the same package matrix', async()=>{
  const cases: Array<{name:string;member?:Membership;enrollments?:Enrollment[];admin?:Record<string,unknown>;full:boolean}>=[
    {name:'no purchase or membership',full:false},
    {name:'active monthly',member:{expires:FUTURE,plan_type:'monthly',plan_days:30},full:false},
    {name:'active yearly',member:{expires:FUTURE,plan_type:'yearly',plan_days:365},full:true},
    {name:'custom yearly plan',member:{expires:FUTURE,plan_type:'school-annual',plan_days:365},full:true},
    {name:'custom shorter plan',member:{expires:FUTURE,plan_type:'school-half-year',plan_days:180},full:false},
    {name:'expired yearly',member:{expires:PAST,plan_type:'yearly',plan_days:365},full:false},
    {name:'approved Auto Motion Post purchase',enrollments:[{user_id:42,slug:'vdo-eng-post',status:'approved'}],full:true},
    {name:'purchase remains after membership expires',member:{expires:PAST,plan_type:'yearly',plan_days:365},enrollments:[{user_id:42,slug:'vdo-eng-post',status:'approved'}],full:true},
    {name:'pending purchase',enrollments:[{user_id:42,slug:'vdo-eng-post',status:'pending'}],full:false},
    {name:'rejected purchase',enrollments:[{user_id:42,slug:'vdo-eng-post',status:'rejected'}],full:false},
    {name:'expired subscription enrollment alone',enrollments:[{user_id:42,slug:'vdo-eng-post',status:'approved',source:'subscription'}],full:false},
    {name:'MV Studio purchase only',enrollments:[{user_id:42,slug:'mv-studio',status:'approved'}],full:false},
    {name:'administrator',admin:{is_admin:true},full:true},
    {name:'super administrator',admin:{is_super_admin:true},full:true},
  ];
  for(const item of cases){
    const {db}=fakeDb({user:user(item.admin),device:'auto-device',membership:item.member,enrollments:item.enrollments});
    const h=motionAuthHandlers(db);
    const r=res();await h.me(req({}, {'x-device-id':'auto-device'},42),r.res);
    assert.equal(r.state.statusCode,200,item.name);
    assert.equal((r.state.body as {user:{edition:string}}).user.edition,item.full?'full':'free',item.name);
    const download=await motionDownload(db,42,'private.zip',async()=> 'signed-example',async()=>123);
    assert.equal(download.status,item.full?200:403,item.name);
    assert.equal(await motionCanUpdate(db,42),item.full,item.name+' (update feed)');
  }
});

test('Thaimart sales use the discounted price and only Thaimart or active annual access', async () => {
  const slug = 'affiliate-link-post';
  const state: State = { user: user(), product: { id: 75, slug, name: 'Thaimart Affiliate Auto',
    price: '2000', discount_price: '990', is_free: false, auto_approve_slip: true } };
  const { db } = fakeDb(state);
  const guest = await motionProduct(db, undefined, slug);
  assert.equal(guest?.autoApprove, true);
  assert.equal(guest?.price, 2000);
  assert.equal(withVat(guest!.discountPrice!), 1059.30);
  assert.equal(guest?.owned, false);
  let signed = 0;
  const download = (size: number | null = 10) => motionDownload(db, 42, thaimartKey,
    async (key, ttl) => { signed++; assert.equal(ttl, 600); return 'signed/' + key; }, async () => size, slug);
  state.enrollments = ['mv-studio','vdo-eng-post'].map(slug => ({ user_id:42, slug, status:'approved' }));
  assert.equal((await download()).status, 403);
  state.membership = {expires:'2099-01-01',plan_type:'monthly',plan_days:30};
  assert.equal((await download()).status, 403);
  state.membership = {expires:'2099-01-01',plan_type:'yearly',plan_days:365};
  assert.equal((await motionProduct(db,42,slug))?.owned, true);
  assert.equal((await download(null)).status, 404);
  assert.equal(signed,0);
  assert.equal((await download()).status,200);
  state.membership.expires='2020-01-01';
  state.enrollments=[{user_id:42,slug,status:'pending'}];
  assert.equal((await download()).status,403);
  state.enrollments[0].status='approved';
  assert.equal((await motionProduct(db,42,slug))?.owned,true);
  assert.deepEqual((await download()).body,{url:'signed/'+thaimartKey});
  assert.equal((await motionDownload(db,42,'other.zip',async key=>key,async()=>10)).status,403);
  assert.equal(await motionCanUpdate(db,42,slug),true,'Thaimart buyer gets Thaimart updates');
  assert.equal(await motionCanUpdate(db,42),false,'but not Auto Motion Post updates');
  state.enrollments[0].status='pending';
  assert.equal(await motionCanUpdate(db,42,slug),false,'pending purchase gets no update');
  state.product=null;
  assert.equal(await motionProduct(db,42,slug), null);
});
