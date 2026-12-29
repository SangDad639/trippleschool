// Shopee Affiliate Auto on the server: sign-in, coming-soon rules, download, update feed, release, feedback, catalog.
// Real routers and real SQL on PGlite. db.ts gets a dead address and its pool is pointed at PGlite; S3 and email are fakes.
// Run: npx tsx --test src/routes/__tests__/shopeeAuto.test.ts   (needs ffmpeg: ffmpeg-static or FFMPEG_PATH)
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'fs';
import { tmpdir } from 'os';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';
import { randomUUID } from 'crypto';
import type { AddressInfo } from 'net';
import type { Request, Response } from 'express';

process.env.JWT_SECRET = 'test-secret';
process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';
Object.assign(process.env, { S3_ENDPOINT: 'https://s3.invalid', S3_BUCKET: 'b', S3_ACCESS_KEY: 'k', S3_SECRET_KEY: 's' });
delete process.env.TEMPLATE_CENTER_OFF_PROGRAMS;

const express = (await import('express')).default;
const jwt = (await import('jsonwebtoken')).default;
const bcrypt = (await import('bcryptjs')).default;
const pool = (await import('../../db.js')).default;
const s3 = await import('../../utils/s3.js');
const { sandboxDb } = await import('../../services/templateCatalog/__tests__/harness.js');
const { default: programsRouter } = await import('../programs.js');
const { SHOPEE_PROGRAM } = await import('../motionAuth.js');
const { motionAuthHandlers } = await import('../motionAuthHandlers.js');
const { default: enrollmentsRouter } = await import('../enrollments.js');
const { mvstudioFeedbackHandlers } = await import('../mvstudioFeedback.js');
const { COMING_SOON_PROGRAMS } = await import('../../services/mvstudioAccess.js');
const { listApprovableProducts } = await import('../../services/adminProductApproval.js');
const { templateCatalogRouters } = await import('../templateCatalog.js');
const { productionTemplateCatalogDeps } = await import('../../services/templateCatalog/wiring.js');
const { diskBlobStore } = await import('../../services/templateCatalog/assets.js');
const { validateDraft } = await import('../../services/templateCatalog/schema.js');

const here = dirname(fileURLToPath(import.meta.url));
const sqlFile = (name: string) => readFileSync(join(here, '..', '..', 'migrations', 'sql', name), 'utf-8');
const TOOLS = join(here, '..', '..', '..', '..', 'tools', 'template-center');
const LIBRARY = join(TOOLS, 'library', 'shopee');
const json = (file: string) => JSON.parse(readFileSync(file, 'utf-8'));

const SHOPEE = 'shopee-affiliate-auto';
const DEVICE = 'a'.repeat(64);
const FEEDBACK_KEY = 'admin-key-0123456789';
const PASSWORD = '442285';
const PEOPLE = { admin: 'admin@test.local', yearly: 'yearly@test.local', buyer: 'buyer@test.local', free: 'free@test.local' };
type Person = keyof typeof PEOPLE;

let tmp = '';
let sb: Awaited<ReturnType<typeof sandboxDb>>;
let server: import('http').Server;
let base = '';
let courseId = 0;
const ids = {} as Record<Person, number>;
const tokens = {} as Record<Person, string>;
const objects = new Map<string, Buffer>();
const mails: { subject: string; html: string }[] = [];

// Only the columns these routes read; the feature tables come from the real migrations.
const SCHOOL_TABLES = `
ALTER TABLE users ADD COLUMN is_approved BOOLEAN DEFAULT true, ADD COLUMN google_id TEXT, ADD COLUMN subscription_expires_at TIMESTAMP;
CREATE TABLE subscriptions (user_id INTEGER, plan_type TEXT, updated_at TIMESTAMP DEFAULT NOW());
CREATE TABLE subscription_plans (slug TEXT, days INTEGER);
CREATE TABLE admin_codes (id SERIAL PRIMARY KEY, label TEXT);
CREATE TABLE courses (id SERIAL PRIMARY KEY, slug VARCHAR(100) UNIQUE NOT NULL, name TEXT, content_type TEXT, price NUMERIC,
  discount_price NUMERIC, is_free BOOLEAN DEFAULT false, is_active BOOLEAN DEFAULT true, auto_approve_slip BOOLEAN DEFAULT true,
  display_order INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT NOW());
CREATE TABLE course_enrollments (id SERIAL PRIMARY KEY, user_id INTEGER, course_id INTEGER, status TEXT, source TEXT, paid_amount NUMERIC,
  refcode TEXT, rejection_reason TEXT, slip_url TEXT, admin_code_id INTEGER, referrer_user_id INTEGER,
  approved_by INTEGER REFERENCES users(id), UNIQUE (user_id, course_id));
DROP TABLE desktop_app_access;`;

before(async () => {
  tmp = mkdtempSync(join(tmpdir(), 'shopee-test-'));
  sb = await sandboxDb();
  await sb.pg.exec(SCHOOL_TABLES);
  for (const file of ['075_program_videos', '076_program_video_links', '077_desktop_app_versions', '078_desktop_app_access', '082_mvstudio_feedback', '084_auto_motion_feedback',
    '086_program_sale_receipts', '092_shopee_affiliate_feedback']) await sb.pg.exec(sqlFile(`${file}.sql`));
  Object.assign(pool, {
    query: (text: string, values?: unknown[]) => sb.db.query(text, values),
    connect: async () => { throw new Error('not in this test'); },
  });
  const client = s3.getS3Client();
  Object.assign(client, { send: async (command: { constructor: { name: string }; input: { Key: string; Body?: Buffer } }) => {
    if (command.constructor.name === 'PutObjectCommand') { objects.set(command.input.Key, command.input.Body!); return {}; }
    const body = objects.get(command.input.Key);
    if (!body) throw Object.assign(new Error('missing'), { name: 'NoSuchKey' });
    return { ContentLength: body.length, Body: { transformToByteArray: async () => body } };
  } });

  const passwordHash = bcrypt.hashSync(PASSWORD, 4);
  for (const who of Object.keys(PEOPLE) as Person[]) ids[who] = await sb.addUser(PEOPLE[who], { admin: who === 'admin', passwordHash });
  await sb.db.query(`UPDATE users SET subscription_expires_at = '2099-01-01' WHERE id = $1`, [ids.yearly]);
  await sb.db.query(`INSERT INTO subscriptions (user_id, plan_type) VALUES ($1, 'yearly')`, [ids.yearly]);
  // The mistake the coming-soon rule must survive: an active, priced row and an approved purchase of it.
  await sb.pg.exec(sqlFile('093_shopee_affiliate_program.sql'));
  courseId = (await sb.db.query('UPDATE courses SET is_active = true WHERE slug = $1 RETURNING id', [SHOPEE])).rows[0].id;
  await sb.db.query(`INSERT INTO courses (slug, name, content_type, price) VALUES ('affiliate-link-post', 'Thaimart Affiliate Auto', 'program', 990)`);
  await sb.db.query(`INSERT INTO course_enrollments (user_id, course_id, status, source) VALUES ($1, $2, 'approved', 'purchase')`, [ids.buyer, courseId]);

  const app = express();
  app.use(express.json({ limit: '5mb' }));
  app.use('/api/programs', programsRouter);
  app.use('/api/enrollments', enrollmentsRouter);
  const catalog = templateCatalogRouters({
    ...productionTemplateCatalogDeps(pool, { TEMPLATE_CENTER_PUBLISHERS: PEOPLE.admin } as NodeJS.ProcessEnv),
    db: sb.db, store: diskBlobStore(join(tmp, 'blobs')),
  });
  app.use('/api/admin/template-center', catalog.admin);
  app.use('/api/template-center/v1', catalog.catalog);
  server = app.listen(0);
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

after(async () => {
  server?.close();
  await sb?.close();
  rmSync(tmp, { recursive: true, force: true });
});

async function call(method: string, path: string, token?: string, body?: unknown, headers: Record<string, string> = {}) {
  const res = await fetch(base + path, {
    method, body: body ? JSON.stringify(body) : undefined,
    headers: { 'X-Device-Id': DEVICE, ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers },
  });
  return { status: res.status, body: await res.json().catch(() => null) as any };
}
const program = (path: string, who?: Person) => call('GET', `/api/programs/${SHOPEE}${path}`, who && tokens[who]);
const appToken = (who: Person, app: string) => jwt.sign({ userId: ids[who], email: PEOPLE[who], app }, 'test-secret');

test('sign-in: every school account gets a Shopee session, only an admin gets edition full while coming soon', async () => {
  for (const who of Object.keys(PEOPLE) as Person[]) {
    const r = await call('POST', `/api/programs/${SHOPEE}/auth/login`, undefined, { email: PEOPLE[who], password: PASSWORD, device_id: DEVICE });
    assert.equal(r.status, 200, `${who}: ${JSON.stringify(r.body)}`);
    assert.equal(r.body.user.edition, who === 'admin' ? 'full' : 'free', who);
    assert.equal((jwt.decode(r.body.token) as { app: string }).app, SHOPEE);
    tokens[who] = r.body.token;
  }
  const refreshed = await call('POST', `/api/programs/${SHOPEE}/auth/refresh`, tokens.admin);
  assert.equal(refreshed.body.user.edition, 'full');
  assert.equal((await call('POST', `/api/programs/${SHOPEE}/auth/refresh`, tokens.yearly)).body.user.edition, 'free');
  assert.equal((await call('GET', `/api/programs/${SHOPEE}/auth/me`, tokens.admin, undefined, { 'X-Device-Id': 'b'.repeat(64) })).body.code, 'DEVICE_CHANGED');
  assert.equal((await call('GET', `/api/programs/${SHOPEE}/auth/me`, tokens.admin, undefined, { 'X-Device-Id': 'short' })).body.code, 'DEVICE_REQUIRED');
  for (const app of ['affiliate-link-post', 'vdo-eng-post', 'mvstudio']) {
    assert.equal((await call('GET', `/api/programs/${SHOPEE}/auth/me`, appToken('admin', app))).body.code, 'TOKEN_APP_MISMATCH', app);
  }
  assert.equal((await call('GET', '/api/programs/affiliate-link-post/auth/me', tokens.admin)).body.code, 'TOKEN_APP_MISMATCH');
  // The rule is Shopee's own: the same yearly account still has Thaimart.
  const thaimart = await call('POST', '/api/programs/affiliate-link-post/auth/login', undefined, { email: PEOPLE.yearly, password: PASSWORD, device_id: DEVICE });
  assert.equal(thaimart.body.user.edition, 'full');
});

test('not on sale: no product card and no order, even with an active courses row', async () => {
  for (const who of [undefined, 'free', 'admin'] as const) {
    const card = await program('/product', who);
    assert.equal(card.status, 404);
    assert.equal(card.body.error, 'ยังไม่เปิดขาย Shopee Affiliate Auto');
  }
  const order = await call('POST', `/api/enrollments/${courseId}/enroll`, tokens.free, {});
  assert.equal(order.status, 404);
  assert.equal(order.body.error, 'โปรแกรมนี้ยังไม่เปิดขาย');
  assert.equal((await sb.db.query('SELECT 1 FROM course_enrollments WHERE user_id = $1', [ids.free])).rows.length, 0);
  const listed = (await listApprovableProducts(sb.db, ids.free)).map((p) => p.name);
  assert.deepEqual(listed, ['Thaimart Affiliate Auto'], 'admins cannot record a sale of it either');
});

const feedback = () => mvstudioFeedbackHandlers(sb.db, {
  putObject: async (buf, key) => { objects.set(key, buf); },
  readObject: async (key) => objects.get(key) ?? null,
  fileSize: async (key) => objects.get(key)?.length ?? null,
  signUrl: async (key) => key,
  sendMail: async (m) => { mails.push(m); },
  config: () => ({ to: 'owner@test.local', publicApi: 'https://api.test', secret: 'fb', adminKey: FEEDBACK_KEY }),
});
async function run(handler: (req: Request, res: Response) => unknown, req: Record<string, unknown>) {
  const out = { status: 200, body: undefined as any };
  const res = { status(c: number) { out.status = c; return res; }, json(b: unknown) { out.body = b; return res; }, send(b: unknown) { out.body = b; return res; }, set: () => res };
  await handler({ headers: { 'x-feedback-key': FEEDBACK_KEY }, query: {}, params: {}, ...req } as never, res as unknown as Response);
  return out;
}

test('Google sign-in: an existing school account receives a Shopee token with the same entitlement', async () => {
  const { google } = motionAuthHandlers(sb.db, {
    program: SHOPEE_PROGRAM,
    verifyGoogle: async () => ({ email: PEOPLE.yearly, googleId: 'fixture-google-id' }),
  });
  const result = await run(google, { body: { credential: 'fixture-id-token', device_id: DEVICE } });
  assert.equal(result.status, 200);
  assert.deepEqual(result.body.user, { id: ids.yearly, email: PEOPLE.yearly, edition: 'free' });
  const session = await call('POST', `/api/programs/${SHOPEE}/auth/refresh`, result.body.token);
  assert.equal(session.status, 200);
  assert.equal(session.body.user.edition, 'free');
  const foreign = await call('POST', '/api/programs/affiliate-link-post/auth/refresh', result.body.token);
  assert.equal(foreign.status, 401);
});

test('feedback: the payload Thaimart\'s widget sends (no product) and an explicit product both land in the Shopee queue', async () => {
  const h = feedback();
  const from = { userId: ids.admin, userEmail: PEOPLE.admin };
  const widget = { requestId: randomUUID(), kind: 'bug', title: '[Shopee Affiliate Auto] เปิดไม่ได้', app: { version: '0.1.0', agent: 'Shopee Affiliate Auto' } };
  assert.equal((await run(h.create, { ...from, body: widget })).status, 200);
  assert.match(mails.at(-1)!.subject, /^\[Shopee Affiliate Auto\] .*: เปิดไม่ได้$/);
  assert.equal((await run(h.create, { ...from, body: { requestId: randomUUID(), kind: 'idea', title: 'ขอเพิ่ม', product: SHOPEE } })).status, 200);
  // Unchanged: Thaimart's own reports still go to the MV Studio queue.
  assert.equal((await run(h.create, { ...from, body: { ...widget, requestId: randomUUID(), title: 'x', app: { agent: 'Thaimart Affiliate Auto' } } })).status, 200);
  const products = (await sb.db.query('SELECT product FROM mvstudio_feedback ORDER BY id')).rows.map((r) => r.product);
  assert.deepEqual(products, [SHOPEE, SHOPEE, 'mvstudio']);
  assert.equal((await run(h.mine, { ...from, query: { product: SHOPEE } })).body.length, 2);
  await run(h.setStatus, { params: { id: '1' }, body: { status: 'approved' } });
  assert.equal((await run(h.queue, { query: { product: SHOPEE } })).body.length, 1);
  assert.equal((await run(h.queue, {})).body.length, 0, '/mv-studio-fixes sees MV Studio only');
  await run(h.setStatus, { params: { id: '1' }, body: { status: 'fixed', version: '0.1.1' } });
  await assert.rejects(sb.db.query(`UPDATE mvstudio_feedback SET product = 'other' WHERE id = 1`), /product_check/);
});

test('release: staged build, email, confirm; then only an admin gets the update and the download', async () => {
  assert.deepEqual((await program('/version', 'admin')).body, { latest: null });
  assert.equal((await program('/download', 'admin')).status, 404, 'no file yet');
  const version = '0.1.1';
  const sha256 = 'c'.repeat(64);
  const key = `${SHOPEE}/${version}/${sha256}/${SHOPEE}-${version}.zip`;
  const setup = {
    sha256: 'd'.repeat(64),
    name: `ShopeeAffiliateAuto-Setup-${version}.exe`,
    size: 5,
  };
  const setupKey = `${SHOPEE}/${version}/${setup.sha256}/${setup.name}`;
  objects.set(key, Buffer.from('zipzipzip'));
  objects.set(setupKey, Buffer.from('setup'));
  objects.set(`${SHOPEE}/staging/manifest.json`, Buffer.from(JSON.stringify({
    latest: version, key, sha256, size: 9, setup: { ...setup, key: setupKey },
  })));
  const h = feedback();
  assert.equal((await run(h.releaseRequest, { headers: {}, body: { version, product: SHOPEE } })).status, 403);
  const asked = await run(h.releaseRequest, { body: { version, product: SHOPEE } });
  assert.deepEqual(asked.body, { ok: true, items: 1 });
  assert.equal(mails.at(-1)!.subject, `[Shopee Affiliate Auto] แก้แล้ว · พร้อมปล่อยรุ่น ${version}`);
  assert.deepEqual((await program('/version', 'admin')).body, { latest: null }, 'staged is not released');
  const link = new URL(mails.at(-1)!.html.match(/href="([^"]+)"/)![1].replaceAll('&amp;', '&'));
  const body = Object.fromEntries(link.searchParams);
  assert.equal((await run(h.release, { body: { ...body, p: 'affiliate-link-post' } })).status, 403);
  assert.equal((await run(h.release, { body })).status, 200);
  assert.equal((await run(h.release, { body })).status, 409);
  assert.equal((await sb.db.query('SELECT status FROM mvstudio_feedback WHERE id = 1')).rows[0].status, 'released');

  const update = await program('/version', 'admin');
  assert.equal(update.body.latest, version);
  assert.equal(update.body.sha256, sha256);
  assert.match(update.body.url, new RegExp(`/${key}\\?`));
  const download = await program('/download', 'admin');
  assert.equal(download.status, 200);
  assert.ok(new URL(download.body.url).pathname.endsWith(`/${setupKey}`));
  for (const who of ['yearly', 'buyer', 'free'] as const) {
    assert.equal((await program('/version', who)).body.code, 'NOT_PURCHASED', who);
    assert.equal((await program('/download', who)).status, 403, who);
  }
  assert.equal((await program('/version')).status, 401);
  assert.equal((await program('/download')).status, 401);
});

test('library/shopee: 8 valid Shopee-only drafts, one per bundled clip style, not publishable without a cleared preview', () => {
  const entries = json(join(LIBRARY, 'library.json')) as { key: string; name: string; legacyId: string }[];
  assert.deepEqual(entries.map((e) => e.legacyId),
    ['authentic', 'review', 'feature-demo', 'ugc-quick-review', 'showroom-host', 'minimal', 'warehouse', 'product-curation']);
  for (const e of entries) {
    const draft = json(join(LIBRARY, `${e.key}.draft.json`));
    assert.deepEqual(validateDraft(draft), [], e.key);
    assert.deepEqual([draft.name, draft.targets], [e.name, [SHOPEE]]);
    assert.deepEqual(validateDraft(draft, { forPublish: true }).map((i) => i.code), ['PREVIEW_REQUIRED', 'PREVIEW_NOT_CLEARED'], e.key);
  }
});

test('catalog: a published clip style reaches a signed-in Shopee device whole, and no other app\'s token', async () => {
  const web = jwt.sign({ userId: ids.admin, email: PEOPLE.admin, isAdmin: true }, 'test-secret');
  const admin = (path: string, body: unknown) => call('POST', '/api/admin/template-center' + path, web, body);
  const form = new FormData();
  form.append('image', new Blob([new Uint8Array(readFileSync(join(TOOLS, 'fixtures', 'second-reference.jpg')))]), 'x.jpg');
  const image = await (await fetch(`${base}/api/admin/template-center/assets`, { method: 'POST', headers: { Authorization: `Bearer ${web}` }, body: form })).json() as any;
  const draft = { ...json(join(LIBRARY, 'review.draft.json')), previewAssetId: image.preview.assetId, previewCleared: true };
  const saved = await admin('/drafts', { requestId: randomUUID(), draft, legacy: [{ program: SHOPEE, legacyId: 'review' }] });
  assert.equal(saved.status, 201, JSON.stringify(saved.body));
  const published = await admin(`/${saved.body.templateId}/publish`, { revision: 1, digest: saved.body.digest, expectedLiveRevision: null, requestId: randomUUID() });
  assert.equal(published.status, 200, JSON.stringify(published.body));

  const path = `/api/template-center/v1/catalog/${SHOPEE}`;
  const got = await call('GET', path, tokens.admin);
  assert.equal(got.status, 200);
  const [item] = got.body.items;
  assert.equal(got.body.items.length, 1);
  assert.deepEqual(item.payload, draft.variants[SHOPEE]);
  assert.deepEqual(Object.keys(item.payload).sort(), ['captionGuide', 'hook', 'motion', 'presenter', 'scene', 'scriptGuide', 'videoPrompt']);
  assert.deepEqual([item.name, item.legacyIds, item.preview.kind], ['ถือสินค้า', ['review'], 'reference']);
  const asset = got.body.assets.find((a: any) => a.assetId === item.preview.assetId);
  const preview = await fetch(base + asset.path, { headers: { Authorization: `Bearer ${tokens.admin}`, 'X-Device-Id': DEVICE } });
  assert.deepEqual([preview.status, preview.headers.get('content-type')], [200, 'image/jpeg']);

  for (const app of ['affiliate-link-post', 'vdo-eng-post', 'mvstudio']) {
    assert.equal((await call('GET', path, appToken('admin', app))).body.code, 'TOKEN_APP_MISMATCH', app);
  }
  assert.equal((await call('GET', '/api/template-center/v1/catalog/affiliate-link-post', tokens.admin)).body.code, 'TOKEN_APP_MISMATCH');
  assert.equal((await call('GET', path, tokens.admin, undefined, { 'X-Device-Id': 'b'.repeat(64) })).body.code, 'DEVICE_CHANGED');
  for (const who of ['yearly', 'buyer', 'free'] as const) {
    assert.equal((await call('GET', path, tokens[who])).body.code, 'NOT_ENTITLED', who);
  }
  assert.equal((await call('GET', path)).status, 401);
});

// ---------------------------------------------------------------- the session, the desktop contract, launch day

const DESKTOP_VERSION = '0.2.0';
/** The headers updater.py sends with its version check. */
const updaterHeaders = { 'X-App-Version': DESKTOP_VERSION, 'X-App-Platform': 'win-x64' };

test('an expired or foreign token opens nothing: sign-in, update, download and catalog all answer 401', async () => {
  const claims = { userId: ids.admin, email: PEOPLE.admin, isAdmin: true, app: SHOPEE };
  const expired = jwt.sign({ ...claims, exp: Math.floor(Date.now() / 1000) - 1 }, 'test-secret');
  const forged = jwt.sign(claims, 'another-secret');
  for (const [name, token] of [['expired', expired], ['forged', forged]] as const) {
    for (const [method, path] of [['GET', `/api/programs/${SHOPEE}/auth/me`], ['POST', `/api/programs/${SHOPEE}/auth/refresh`],
      ['GET', `/api/programs/${SHOPEE}/version`], ['GET', `/api/programs/${SHOPEE}/download`],
      ['GET', `/api/template-center/v1/catalog/${SHOPEE}`]] as const) {
      assert.equal((await call(method, path, token)).status, 401, `${name} ${path}`);
    }
  }
  const { iat, exp } = jwt.decode(tokens.admin) as { iat: number; exp: number };
  assert.equal(exp - iat, 7 * 24 * 60 * 60, 'a saved session lasts 7 days; /refresh gives a new one');
});

test('one computer at a time: a sign-in elsewhere ends the old session, signing out frees only its own computer', async () => {
  const other = 'd'.repeat(64);
  const me = (device: string) => call('GET', `/api/programs/${SHOPEE}/auth/me`, tokens.free, undefined, { 'X-Device-Id': device });
  const logout = (device: string) => call('POST', `/api/programs/${SHOPEE}/auth/logout`, tokens.free, {}, { 'X-Device-Id': device });
  const second = await call('POST', `/api/programs/${SHOPEE}/auth/login`, undefined,
    { email: PEOPLE.free, password: PASSWORD, device_id: other }, { 'X-Device-Id': other });
  assert.equal(second.status, 200);
  assert.equal((await me(DEVICE)).body.code, 'DEVICE_CHANGED');
  assert.equal((await logout(DEVICE)).status, 200);
  assert.equal((await me(other)).status, 200, 'the old computer cannot sign the new one out');
  assert.equal((await logout(other)).status, 200);
  assert.equal((await me(other)).body.code, 'DEVICE_REQUIRED', 'signed out: sign in again');
  const copied = await call('POST', `/api/programs/${SHOPEE}/auth/login`, undefined,
    { email: PEOPLE.free, password: PASSWORD, device_id: DEVICE }, { 'X-Device-Id': other });
  assert.equal(copied.body.code, 'DEVICE_REQUIRED', 'header and body must name the same computer');
});

test('clips of a program not on sale yet are shown to admins only', async () => {
  for (const slug of [SHOPEE, 'affiliate-link-post']) {
    await sb.db.query(`INSERT INTO program_videos (program_slug, title, url) VALUES ($1, 'วิธีติดตั้ง', 'https://youtu.be/x')`, [slug]);
  }
  assert.deepEqual((await program('/videos')).body, []);
  assert.deepEqual((await program('/videos', 'free')).body, []);
  assert.equal((await program('/videos', 'admin')).body.length, 1);
  assert.equal((await call('GET', '/api/programs/affiliate-link-post/videos')).body.length, 1, 'other programs stay public');
});

test('a catalog read grant (tc grant) gives the clip styles only, never the program', async () => {
  const web = jwt.sign({ userId: ids.admin, email: PEOPLE.admin, isAdmin: true }, 'test-secret');
  const catalog = `/api/template-center/v1/catalog/${SHOPEE}`;
  const grant = (granted: boolean) => call('POST', '/api/admin/template-center/read-grants', web, { userId: ids.yearly, program: SHOPEE, granted });
  assert.equal((await grant(true)).status, 200);
  assert.equal((await call('GET', catalog, tokens.yearly)).status, 200);
  assert.equal((await program('/version', 'yearly')).status, 403);
  assert.equal((await program('/download', 'yearly')).status, 403);
  assert.equal((await call('POST', `/api/programs/${SHOPEE}/auth/refresh`, tokens.yearly)).body.user.edition, 'free');
  await grant(false);
  assert.equal((await call('GET', catalog, tokens.yearly)).body.code, 'NOT_ENTITLED');
});

test('desktop contract: sign-in, update, feedback and catalog answers have the shape the program reads', async () => {
  // desktop_auth.py: {token: str, user: {id: int, email: str, edition: free|full}}
  const session = (await call('POST', `/api/programs/${SHOPEE}/auth/refresh`, tokens.admin)).body;
  assert.equal(typeof session.token, 'string');
  assert.deepEqual(session.user, { id: ids.admin, email: PEOPLE.admin, edition: 'full' });

  // updater.py check()/download(): latest str, url https://, sha256 64 hex. publish.py: <slug>/<version>/<sha256>/<slug>-<version>.zip
  const update = await call('GET', `/api/programs/${SHOPEE}/version`, tokens.admin, undefined, updaterHeaders);
  assert.equal(update.status, 200);
  const { latest, url, sha256, size } = update.body;
  assert.match(latest, /^\d+\.\d+\.\d+$/);
  assert.match(sha256, /^[0-9a-f]{64}$/);
  assert.equal(size, 9);
  assert.ok(url.startsWith('https://'));
  assert.ok(new URL(url).pathname.endsWith(`/${SHOPEE}/${latest}/${sha256}/${SHOPEE}-${latest}.zip`));
  const noMac = await call('GET', `/api/programs/${SHOPEE}/version`, tokens.admin, undefined, { ...updaterHeaders, 'X-App-Platform': 'mac-arm64' });
  assert.deepEqual(noMac.body, { latest: null }, 'the Windows zip never goes to another platform');
  const seen = (await sb.db.query('SELECT version, platform, device_id FROM desktop_app_versions WHERE user_id = $1 AND app_key = $2', [ids.admin, SHOPEE])).rows;
  assert.deepEqual(seen.map((r) => [r.version, r.device_id]), [[DESKTOP_VERSION, DEVICE]]);

  // feedback_service.py: the answer's id is an int > 0; "my reports" (asked without a product) is a list
  const h = feedback();
  const from = { userId: ids.admin, userEmail: PEOPLE.admin };
  const report = { requestId: randomUUID(), kind: 'bug', title: '[Shopee Affiliate Auto] คลิปไม่ขึ้น', summary: 'กดสร้างแล้วเงียบ',
    app: { agent: 'Shopee Affiliate Auto', version: DESKTOP_VERSION, os: 'Windows 11' } };
  const sent = await run(h.create, { ...from, body: report });
  assert.ok(Number.isInteger(sent.body.id) && sent.body.id > 0);
  assert.equal((await run(h.create, { ...from, body: report })).body.id, sent.body.id, 'a retry is not a second report');
  const mine = (await run(h.mine, from)).body;
  assert.ok(Array.isArray(mine) && mine.some((r: { id: number }) => r.id === sent.body.id));

  // template_catalog/client.py: ?schema=2 with If-None-Match, 304 when nothing changed
  const path = `${base}/api/template-center/v1/catalog/${SHOPEE}?schema=2`;
  const headers = { Authorization: `Bearer ${tokens.admin}`, 'X-Device-Id': DEVICE, Accept: 'application/json' };
  const first = await fetch(path, { headers });
  const etag = first.headers.get('etag');
  assert.equal(first.status, 200);
  assert.ok(etag);
  assert.equal((await fetch(path, { headers: { ...headers, 'If-None-Match': etag! } })).status, 304);
});

/** Launch day in miniature: the slug leaves COMING_SOON_PROGRAMS, then comes back whatever happens. */
async function whileLaunched(body: () => Promise<void>) {
  const list = COMING_SOON_PROGRAMS as string[];
  const before = list.splice(0, list.length);
  try { await body(); } finally { list.push(...before); }
}
async function enroll(who: Person, slip?: Buffer) {
  const form = new FormData();
  if (slip) form.append('slip', new Blob([new Uint8Array(slip)], { type: 'image/png' }), 'slip.png');
  const res = await fetch(`${base}/api/enrollments/${courseId}/enroll`, { method: 'POST', headers: { Authorization: `Bearer ${tokens[who]}` }, body: form });
  return { status: res.status, body: await res.json() as any };
}

async function signInForLaunch(who: Person) {
  const result = await call('POST', `/api/programs/${SHOPEE}/auth/login`, undefined,
    { email: PEOPLE[who], password: PASSWORD, device_id: DEVICE });
  assert.equal(result.status, 200);
  tokens[who] = result.body.token;
  return result.body.user.edition;
}

async function refreshEdition(who: Person) {
  const refreshed = await call('POST', `/api/programs/${SHOPEE}/auth/refresh`, tokens[who]);
  assert.equal(refreshed.status, 200);
  return refreshed.body.user.edition;
}

test('launch: Thaimart alone and expired yearly access do not unlock Shopee, a separate purchase still does', async () => {
  await whileLaunched(async () => {
    const thaimart = (await sb.db.query("SELECT id FROM courses WHERE slug = 'affiliate-link-post'")).rows[0].id;
    try {
      await sb.db.query("INSERT INTO course_enrollments (user_id, course_id, status, source) VALUES ($1, $2, 'approved', 'purchase')", [ids.free, thaimart]);
      assert.equal(await signInForLaunch('free'), 'free');
      assert.equal((await program('/product', 'free')).body.owned, false);
      assert.equal((await program('/download', 'free')).status, 403);

      assert.equal(await signInForLaunch('yearly'), 'full');
      await sb.db.query("UPDATE users SET subscription_expires_at = NOW() - INTERVAL '1 day' WHERE id = $1", [ids.yearly]);
      assert.equal(await refreshEdition('yearly'), 'free');
      assert.equal((await program('/download', 'yearly')).status, 403);
      await sb.db.query("INSERT INTO course_enrollments (user_id, course_id, status, source) VALUES ($1, $2, 'approved', 'purchase')", [ids.yearly, courseId]);
      assert.equal(await refreshEdition('yearly'), 'full');
      assert.equal((await program('/download', 'yearly')).status, 200);
    } finally {
      await sb.db.query("UPDATE users SET subscription_expires_at = '2099-01-01' WHERE id = $1", [ids.yearly]);
      await sb.db.query('DELETE FROM course_enrollments WHERE (user_id = $1 AND course_id = $2) OR (user_id = $3 AND course_id = $4)', [ids.free, thaimart, ids.yearly, courseId]);
    }
  });
});

test('launch rehearsal: buyers and yearly members get the program, a free account must buy, no installer means no sale', async () => {
  await sb.db.query('UPDATE courses SET auto_approve_slip = false WHERE id = $1', [courseId]);
  await whileLaunched(async () => {
    assert.equal(await signInForLaunch('free'), 'free');
    const card = await program('/product', 'free');
    assert.equal(card.status, 200);
    assert.deepEqual([card.body.courseId, card.body.owned, card.body.downloadReady], [courseId, false, true]);
    assert.deepEqual([card.body.price, card.body.discountPrice, card.body.isFree], [990, null, false]);
    for (const who of ['admin', 'yearly', 'buyer'] as const) {
      assert.equal((await program('/download', who)).status, 200, who);
      assert.equal((await program('/version', who)).body.latest, '0.1.1', who);
    }
    assert.equal((await program('/download', 'free')).status, 403);
    assert.equal((await program('/version', 'free')).body.code, 'NOT_PURCHASED');

    const slip = Buffer.from('slip');
    assert.equal((await enroll('free')).body.error, 'กรุณาแนบสลิปการโอนเงิน');
    const installer = [...objects].find(([key]) => key.endsWith('.exe'))!;
    objects.delete(installer[0]);
    assert.equal((await program('/product', 'free')).body.downloadReady, false);
    const early = await enroll('free', slip);
    assert.deepEqual([early.status, early.body.error], [503, 'ไฟล์ติดตั้ง Shopee Affiliate Auto ยังไม่พร้อม กรุณาเก็บสลิปไว้แล้วลองใหม่']);
    objects.set(...installer);

    const order = await enroll('free', slip);
    assert.deepEqual([order.status, order.body.status], [200, 'pending']);
    assert.equal(await refreshEdition('free'), 'free');
    assert.equal((await program('/download', 'free')).status, 403, 'a slip waiting for review opens nothing');
    await sb.db.query(`UPDATE course_enrollments SET status = 'approved' WHERE user_id = $1 AND course_id = $2`, [ids.free, courseId]);
    assert.equal(await refreshEdition('free'), 'full');
    assert.equal((await program('/download', 'free')).status, 200);
  });
  // Back to coming soon: even that paid row opens nothing.
  assert.equal((await program('/download', 'free')).status, 403);
  assert.deepEqual([...COMING_SOON_PROGRAMS], [SHOPEE]);
});

test('installer: a new customer downloads the .exe the manifest names, the updater still gets the zip', async () => {
  const version = '0.1.2';
  const at = (sha: string, name: string) => `${SHOPEE}/${version}/${sha}/${name}`;
  const zip = { latest: version, key: at('e'.repeat(64), `${SHOPEE}-${version}.zip`), sha256: 'e'.repeat(64), size: 3 };
  const name = `ShopeeAffiliateAuto-Setup-${version}.exe`;
  const setup = { key: at('f'.repeat(64), name), sha256: 'f'.repeat(64), size: 5, name };
  objects.set(zip.key, Buffer.from('zip'));
  const h = feedback();
  const ask = (staged: unknown) => {
    objects.set(`${SHOPEE}/staging/manifest.json`, Buffer.from(JSON.stringify(staged)));
    return run(h.releaseRequest, { body: { version, product: SHOPEE } });
  };
  assert.equal((await ask(zip)).status, 409, 'a zip-only release cannot supply new buyers');
  assert.equal((await ask({ ...zip, setup })).status, 409, 'the installer is not uploaded yet');
  objects.set(setup.key, Buffer.from('setup'));
  // Uploaded whole under a matching key, so only the name or the sha256 rule can refuse these.
  const uploaded = (sha256: string, file: string) => {
    objects.set(at(sha256, file), Buffer.from('setup'));
    return { key: at(sha256, file), sha256, size: 5, name: file };
  };
  const refused = [null, { ...setup, size: 6 }, { ...setup, key: at('0'.repeat(64), name) },
    uploaded('f'.repeat(64), '../x.exe'), uploaded('f'.repeat(64), 'setup.zip'), uploaded('not-a-sha', name)];
  for (const bad of refused) {
    assert.equal((await ask({ ...zip, setup: bad })).status, 409, JSON.stringify(bad));
  }
  assert.equal((await ask({ ...zip, setup })).status, 200);
  const link = new URL(mails.at(-1)!.html.match(/href="([^"]+)"/)![1].replaceAll('&amp;', '&'));
  assert.equal((await run(h.release, { body: Object.fromEntries(link.searchParams) })).status, 200);

  const update = (await program('/version', 'admin')).body;
  assert.ok(new URL(update.url).pathname.endsWith(`/${zip.key}`));
  assert.deepEqual([update.sha256, 'setup' in update], [zip.sha256, false]);
  const download = (await program('/download', 'admin')).body;
  assert.ok(new URL(download.url).pathname.endsWith(`/${setup.key}`));
  assert.equal((await program('/download', 'free')).status, 403);
});

test('website and server agree: a program the server keeps off sale is shown as Coming Soon on the website', () => {
  const source = readFileSync(join(here, '..', '..', '..', '..', 'src', 'components', 'programs', 'programsData.ts'), 'utf-8');
  const entries = source.split(/\n\s+slug: '/).slice(1);
  for (const slug of COMING_SOON_PROGRAMS) {
    const entry = entries.find((text) => text.startsWith(`${slug}'`));
    assert.ok(entry, `${slug} is missing from programsData.ts`);
    assert.match(entry, /\n\s+comingSoon: true,/, `${slug} must say Coming Soon until it leaves COMING_SOON_PROGRAMS`);
  }
});
