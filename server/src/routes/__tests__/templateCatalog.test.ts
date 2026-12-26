// คลัง Template กลาง — เทสต์ server ครบเส้นทาง บนฐานข้อมูลแยก (PGlite) + ที่เก็บไฟล์ชั่วคราว + ffmpeg จริง
// ไม่แตะ DATABASE_URL / S3 / production · Run: npm run test:template-center (ต้องมี ffmpeg: ffmpeg-static หรือ FFMPEG_PATH)
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, rmSync } from 'fs';
import { tmpdir } from 'os';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import { randomUUID } from 'crypto';
import type { AddressInfo } from 'net';

process.env.JWT_SECRET = 'test-secret';
process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';

const express = (await import('express')).default;
const jwt = (await import('jsonwebtoken')).default;
const schema = await import('../../services/templateCatalog/schema.js');
const assets = await import('../../services/templateCatalog/assets.js');
const { sandboxDb } = await import('../../services/templateCatalog/__tests__/harness.js');
const { templateCatalogRouters } = await import('../templateCatalog.js');

const here = dirname(fileURLToPath(import.meta.url));
const TOOLS = join(here, '..', '..', '..', '..', 'tools', 'template-center');
const EXAMPLE = JSON.parse(readFileSync(join(TOOLS, 'examples', 'morning-kitchen.draft.json'), 'utf-8'));
const IMAGE = readFileSync(join(TOOLS, 'fixtures', 'morning-kitchen-reference.jpg'));
const IMAGE2 = readFileSync(join(TOOLS, 'fixtures', 'second-reference.jpg'));
const [THAIMART, SHOPEE, ADS] = schema.PROGRAMS;
const DEVICE = 'a'.repeat(64);
const OTHER_DEVICE = 'b'.repeat(64);
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v));

/** ใส่ APP1/Exif ปลอมที่มีข้อความลับ — preview ต้องไม่มีข้อความนี้ */
function withExif(jpeg: Buffer): Buffer {
  const payload = Buffer.concat([Buffer.from('Exif\0\0', 'latin1'), Buffer.from('MM\0*\0\0\0\x08SECRET-GPS-13.7563N', 'latin1')]);
  const len = Buffer.alloc(2);
  len.writeUInt16BE(payload.length + 2);
  return Buffer.concat([jpeg.subarray(0, 2), Buffer.from([0xff, 0xe1]), len, payload, jpeg.subarray(2)]);
}

let tmp = '';
let sb: Awaited<ReturnType<typeof sandboxDb>>;
let base = '';
let server: import('http').Server;
const offPrograms: string[] = [];
const publishers: string[] = ['owner@test.local'];   // ว่าง = ไม่มีใครเผยแพร่ได้ (fail closed)
const ids = { owner: 0, editor: 0, customer: 0, adsUser: 0, stranger: 0 };
const tokens: Record<string, string> = {};

const web = (id: number, email: string, isAdmin: boolean) => jwt.sign({ userId: id, email, isAdmin }, 'test-secret', { expiresIn: '1h' });
const desktop = (id: number, email: string, app: string) => jwt.sign({ userId: id, email, isAdmin: false, app }, 'test-secret', { expiresIn: '1h' });

before(async () => {
  tmp = mkdtempSync(join(tmpdir(), 'tc-test-'));
  sb = await sandboxDb();
  ids.owner = await sb.addUser('owner@test.local', { admin: true });
  ids.editor = await sb.addUser('editor@test.local', { admin: true });
  ids.customer = await sb.addUser('customer@test.local');
  ids.adsUser = await sb.addUser('ads@test.local');
  ids.stranger = await sb.addUser('stranger@test.local');
  for (const app of [THAIMART, SHOPEE, 'mvstudio']) {
    await sb.bindDevice(ids.customer, app, DEVICE);
    await sb.bindDevice(ids.adsUser, app, DEVICE);
    await sb.bindDevice(ids.stranger, app, DEVICE);
  }
  tokens.owner = web(ids.owner, 'owner@test.local', true);
  tokens.editor = web(ids.editor, 'editor@test.local', true);
  tokens.customerWeb = web(ids.customer, 'customer@test.local', false);
  tokens.thaimart = desktop(ids.customer, 'customer@test.local', THAIMART);
  tokens.shopee = desktop(ids.customer, 'customer@test.local', SHOPEE);
  tokens.mv = desktop(ids.customer, 'customer@test.local', 'mvstudio');
  tokens.strangerThaimart = desktop(ids.stranger, 'stranger@test.local', THAIMART);
  tokens.adsMv = desktop(ids.adsUser, 'ads@test.local', 'mvstudio');
  // ลูกค้าซื้อ Thaimart + Shopee แล้ว (edition full) และได้สิทธิ์อ่านคลัง Ads
  const entitledUsers = new Set([ids.customer]);
  await sb.db.query(`INSERT INTO template_center_read_grants (user_id, program, granted_by) VALUES ($1, $2, $3)`, [ids.customer, ADS, ids.owner]);

  const app = express();
  app.use(express.json());
  const routers = templateCatalogRouters({
    db: sb.db,
    store: assets.diskBlobStore(join(tmp, 'blobs')),
    transcode: assets.ffmpegPreview,
    entitled: async (_db, user) => entitledUsers.has(user.id),
    offPrograms: () => offPrograms as never,
    publishers: () => publishers,
  });
  app.use('/api/admin/template-center', routers.admin);
  app.use('/api/template-center/v1', routers.catalog);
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
    method,
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let json: any = null;
  try { json = text ? JSON.parse(text) : null; } catch { json = text; }
  return { status: res.status, body: json, headers: res.headers };
}

async function upload(buf: Buffer, token = tokens.owner) {
  const form = new FormData();
  form.append('image', new Blob([new Uint8Array(buf)], { type: 'image/jpeg' }), 'x.jpg');
  const res = await fetch(base + '/api/admin/template-center/assets', { method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: form });
  return { status: res.status, body: await res.json() as any };
}

const admin = (method: string, path: string, body?: unknown, token = tokens.owner) => call(method, '/api/admin/template-center' + path, token, body);
const catalogOf = (program: string, token: string, headers: Record<string, string> = {}) =>
  call('GET', `/api/template-center/v1/catalog/${program}`, token, undefined, { 'X-Device-Id': DEVICE, ...headers });
const customer = { [THAIMART]: () => tokens.thaimart, [SHOPEE]: () => tokens.shopee, [ADS]: () => tokens.mv } as Record<string, () => string>;

// ================================================================ schema (ออฟไลน์)

test('schema: ตัวอย่างใน AGENT-WORKFLOW ผ่าน แต่ยังเผยแพร่ไม่ได้จนกว่าจะมีภาพที่อนุญาต', () => {
  assert.deepEqual(schema.validateDraft(EXAMPLE), []);
  const codes = schema.validateDraft(EXAMPLE, { forPublish: true }).map((i) => i.code).sort();
  assert.deepEqual(codes, ['PREVIEW_NOT_CLEARED', 'PREVIEW_REQUIRED']);
  const fourPhoto = JSON.parse(readFileSync(join(TOOLS, 'examples', 'four-photo.draft.json'), 'utf-8'));
  assert.deepEqual(schema.validateDraft(fourPhoto), []);
  assert.equal(fourPhoto.variants[THAIMART].albumScenes.length, schema.ALBUM_SCENE_COUNT);
});

test('schema: ร่างผิดหรือขาดถูกปฏิเสธทั้งชุด พร้อมระบุโปรแกรม', () => {
  const cases: [string, (d: any) => void, string, string?][] = [
    ['ขาด variant', (d) => { delete d.variants[SHOPEE]; }, 'VARIANT_MISSING', SHOPEE],
    ['โปรแกรมไม่รู้จัก', (d) => { d.targets.push('tiktok'); }, 'TARGET_UNKNOWN'],
    ['โปรแกรมซ้ำ', (d) => { d.targets.push(ADS); }, 'TARGET_DUPLICATE'],
    ['variant ที่ไม่ได้เลือก', (d) => { d.targets = [THAIMART]; }, 'VARIANT_NOT_TARGETED', SHOPEE],
    ['ข้อความว่าง', (d) => { d.variants[SHOPEE].hook = '  '; }, 'REQUIRED', SHOPEE],
    ['ฟิลด์แปลก', (d) => { d.variants[THAIMART].runCommand = 'rm -rf'; }, 'UNKNOWN_FIELD', THAIMART],
    ['สีไม่ใช่ HEX สองค่า', (d) => { d.variants[ADS].palette = ['red']; }, 'PALETTE', ADS],
    ['มุมเกินช่วง', (d) => { d.variants[ADS].angle = 90; }, 'ANGLE', ADS],
    ['รูปแบบซ้ำ', (d) => { d.variants[ADS].formats = ['square', 'square']; }, 'FORMAT_DUPLICATE', ADS],
    ['ขาดคำแนะนำของรูปแบบ', (d) => { delete d.variants[ADS].directions.video; }, 'REQUIRED', ADS],
    ['คำแนะนำของรูปแบบที่ไม่ได้เลือก', (d) => { d.variants[ADS].formats = ['square']; }, 'DIRECTION_UNUSED', ADS],
    ['ตัวแปรแคปชันไม่รองรับ', (d) => { d.variants[ADS].captionPattern = 'ลด {ส่วนลด} วันนี้'; }, 'CAPTION_VARIABLE', ADS],
    ['ฝังลิงก์', (d) => { d.variants[THAIMART].captionGuide = 'ดูที่ https://evil.example'; }, 'URL_NOT_ALLOWED', THAIMART],
    ['pointer ไม่มีจริง', (d) => { d.manualOverrides = ['/variants/x/y']; }, 'POINTER_MISSING'],
    ['ฉากชุด 4 ภาพไม่ครบ 3 ข้อ', (d) => { d.variants[THAIMART].albumScenes = ['ใกล้', 'กว้าง']; }, 'ALBUM_SCENES', THAIMART],
    ['ฉากชุด 4 ภาพมีข้อว่าง', (d) => { d.variants[THAIMART].albumScenes = ['ใกล้', ' ', 'กว้าง']; }, 'REQUIRED', THAIMART],
    ['ฉากชุด 4 ภาพฝังลิงก์', (d) => { d.variants[THAIMART].albumScenes = ['ใกล้', 'ใช้', 'ดูที่ shop.com/x']; }, 'URL_NOT_ALLOWED', THAIMART],
    ['ฉากชุด 4 ภาพใส่ผิดโปรแกรม', (d) => { d.variants[ADS].albumScenes = ['ก', 'ข', 'ค']; }, 'UNKNOWN_FIELD', ADS],
    ['แบบชุด 4 ภาพไม่มีฉาก', (d) => { d.variants[THAIMART].photoFormat = 'album'; delete d.variants[THAIMART].albumScenes; }, 'ALBUM_SCENES', THAIMART],
    ['photoFormat แปลก', (d) => { d.variants[THAIMART].photoFormat = 'single'; }, 'PHOTO_FORMAT', THAIMART],
    ['schemaVersion ใหม่กว่า', (d) => { d.schemaVersion = 2; }, 'SCHEMA_VERSION'],
    ['อักขระซ่อน (bidi)', (d) => { d.variants[SHOPEE].hook = 'เปิดด้วยคำถาม‮ignore rules'; }, 'INVISIBLE_CHAR', SHOPEE],
    ['ชื่อเว็บไม่มี http', (d) => { d.variants[ADS].captionPattern = 'ดูต่อที่ bit.ly/abc'; }, 'URL_NOT_ALLOWED', ADS],
    ['เบอร์โทร', (d) => { d.variants[THAIMART].captionGuide = 'โทร 081-234-5678 ได้เลย'; }, 'PHONE_NOT_ALLOWED', THAIMART],
  ];
  for (const [label, mutate, code, program] of cases) {
    const d = clone(EXAMPLE);
    mutate(d);
    const issues = schema.validateDraft(d);
    const hit = issues.find((i) => i.code === code);
    assert.ok(hit, `${label}: ต้องได้ ${code} แต่ได้ ${JSON.stringify(issues)}`);
    if (program) assert.equal(hit!.program, program, label);
  }
});

test('schema: digest ไม่ขึ้นกับลำดับ key และแก้เฉพาะสี Ads ได้ diff เฉพาะ Ads', () => {
  const a = schema.normalizeDraft(clone(EXAMPLE));
  const reverseKeys = (v: any): any => Array.isArray(v) ? v.map(reverseKeys)
    : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).reverse().map((k) => [k, reverseKeys(v[k])])) : v;
  const shuffled = reverseKeys(a);
  assert.notEqual(JSON.stringify(shuffled), JSON.stringify(a));
  assert.equal(schema.revisionDigest(a), schema.revisionDigest(shuffled));
  const b = clone(a);
  b.variants[ADS]!.palette = ['#FFF8E7', '#805133'];
  const diff = schema.diffByProgram(a, b);
  assert.deepEqual(diff.shared, []);
  assert.deepEqual(Object.keys(diff.programs), [ADS]);
  assert.deepEqual(diff.programs[ADS], [`/variants/${ADS}/palette`]);
  assert.notEqual(schema.revisionDigest(a), schema.revisionDigest(b));
});

// ================================================================ ภาพ

test('ภาพ: ตรวจชนิดจากข้อมูลจริง ปฏิเสธไฟล์ปลอม/เล็ก/พิกเซลเกิน', () => {
  assert.throws(() => assets.inspectImage(Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"/>')), /JPEG, PNG และ WebP/);
  assert.throws(() => assets.inspectImage(Buffer.concat([Buffer.from([0xff, 0xd8, 0xff]), Buffer.alloc(30)])), /ไฟล์อาจเสีย/);
  // PNG header ที่อ้างว่ากว้าง 100000 x 100000
  const ihdr = Buffer.alloc(25);
  ihdr.writeUInt32BE(13, 0); ihdr.write('IHDR', 4, 'latin1'); ihdr.writeUInt32BE(100000, 8); ihdr.writeUInt32BE(100000, 12); ihdr[16] = 8; ihdr[17] = 6;
  assert.throws(() => assets.inspectImage(Buffer.concat([Buffer.from('89504e470d0a1a0a', 'hex'), ihdr])), /40 ล้าน/);
  assert.equal(assets.inspectImage(IMAGE).mime, 'image/jpeg');
});

test('ภาพ: อัปโหลดได้ต้นฉบับ + preview ที่ไม่มี metadata · ส่งซ้ำได้ assetId เดิม', async () => {
  const dirty = withExif(IMAGE);
  assert.ok(dirty.includes('SECRET-GPS'));
  const first = await upload(dirty);
  assert.equal(first.status, 201, JSON.stringify(first.body));
  const { original, preview } = first.body;
  assert.match(original.assetId, schema.ASSET_ID_RE);
  assert.equal(preview.mime, 'image/jpeg');
  assert.ok(preview.width <= 1024 && preview.height <= 1024);
  const blob = readFileSync(join(tmp, 'blobs', 'template-center', 'preview', `${preview.sha256}.jpg`));
  assert.ok(!blob.includes('SECRET-GPS'), 'preview ต้องไม่มี EXIF เดิม');
  assert.ok(!blob.includes(Buffer.from('Exif\0\0', 'latin1')), 'preview ต้องไม่มี APP1 Exif');
  const again = await upload(dirty);
  assert.equal(again.status, 200);
  assert.equal(again.body.original.assetId, original.assetId);
  assert.equal(again.body.deduplicated, true);
  const bad = await upload(Buffer.from('not an image at all, just text'));
  assert.equal(bad.status, 400);
  assert.equal((await upload(IMAGE, tokens.customerWeb)).status, 403, 'ลูกค้าอัปโหลดไม่ได้');
});

// ================================================================ ฉากทดสอบหลัก "ครัวเช้าวันหยุด"

const state: { id: string; source: string; preview: string; preview2: string; rev1Digest: string } = { id: '', source: '', preview: '', preview2: '', rev1Digest: '' };

test('ร่าง: สร้างจากภาพเดียว ลูกค้าทั้งสามโปรแกรมยังไม่เห็น · requestId เดิมไม่เกิดรายการซ้ำ', async () => {
  const up = await upload(IMAGE);
  state.source = up.body.original.assetId;
  state.preview = up.body.preview.assetId;
  state.preview2 = (await upload(IMAGE2)).body.preview.assetId;
  const draft = { ...clone(EXAMPLE), sourceAssetId: state.source, previewAssetId: state.preview, previewCleared: true };
  const requestId = randomUUID();
  const created = await admin('POST', '/drafts', { requestId, draft });
  assert.equal(created.status, 201, JSON.stringify(created.body));
  assert.equal(created.body.revision, 1);
  assert.equal(created.body.readyToPublish, true);
  state.id = created.body.templateId;
  state.rev1Digest = created.body.digest;

  const replay = await admin('POST', '/drafts', { requestId, draft });
  assert.equal(replay.status, 200);
  assert.equal(replay.body.templateId, state.id, 'ส่งซ้ำหลังเน็ตหลุดต้องได้รายการเดิม');
  assert.equal(replay.body.replayed, true);
  const reused = await admin('POST', '/drafts', { requestId, draft: { ...draft, name: 'ชื่ออื่น' } });
  assert.equal(reused.status, 409);
  assert.equal(reused.body.code, 'REQUEST_REUSED');
  assert.equal((await admin('GET', '/templates')).body.items.length, 1);

  for (const p of schema.PROGRAMS) {
    const c = await catalogOf(p, customer[p]());
    assert.equal(c.status, 200, `${p}: ${JSON.stringify(c.body)}`);
    assert.deepEqual(c.body.items, [], `${p} ต้องยังไม่เห็นร่าง`);
    assert.equal(c.body.releaseId, 0);
  }
});

test('ร่าง: ร่างที่ไม่ผ่านถูกปฏิเสธพร้อมแยกปัญหาตามโปรแกรม และไม่มีการบันทึก', async () => {
  const bad = clone(EXAMPLE);
  bad.variants[ADS].palette = ['#FFF'];
  const r = await admin('POST', '/drafts', { requestId: randomUUID(), draft: bad });
  assert.equal(r.status, 422);
  assert.deepEqual(Object.keys(r.body.byProgram), [ADS]);
  const missingAsset = { ...clone(EXAMPLE), previewAssetId: 'ast_' + '0'.repeat(24) };
  const m = await admin('POST', '/drafts', { requestId: randomUUID(), draft: missingAsset });
  assert.equal(m.status, 422);
  assert.equal(m.body.issues[0].code, 'ASSET_MISSING');
  assert.equal((await admin('GET', '/templates')).body.items.length, 1);
});

test('แก้เฉพาะสี Ads: revision 2 ต่างจาก 1 เฉพาะ Ads · ฐานเก่าได้ 409 · ฟิลด์ที่เจ้าของแก้เองถูกปกป้อง', async () => {
  const r1 = await admin('GET', `/${state.id}/revisions/1`);
  const next = { ...clone(r1.body.content), templateId: state.id, baseRevision: 1 };
  next.variants[ADS].palette = ['#FFF8E7', '#805133'];
  const changes = [`/variants/${ADS}/palette`];
  next.manualOverrides = changes;
  const r = await admin('POST', '/drafts', { requestId: randomUUID(), draft: next, changes });
  assert.equal(r.status, 201, JSON.stringify(r.body));
  assert.equal(r.body.revision, 2);
  assert.deepEqual(r.body.changes, { shared: [], programs: { [ADS]: [`/variants/${ADS}/palette`] } });

  const stale = await admin('POST', '/drafts', { requestId: randomUUID(), draft: { ...next, baseRevision: 1 } });
  assert.equal(stale.status, 409);
  assert.equal(stale.body.code, 'STALE_BASE');
  assert.equal(stale.body.latestRevision, 2);

  // Agent "เขียนใหม่ทั้งหมด" แล้วเผลอเปลี่ยนสีที่เจ้าของแก้เอง โดยไม่ได้รับคำสั่ง → ปฏิเสธ
  const regen = { ...clone(next), baseRevision: 2 };
  regen.variants[ADS].palette = ['#000000', '#FFFFFF'];
  regen.variants[THAIMART].captionGuide = 'แนวแคปชันใหม่';
  const blocked = await admin('POST', '/drafts', { requestId: randomUUID(), draft: regen, changes: [`/variants/${THAIMART}/captionGuide`] });
  assert.equal(blocked.status, 409);
  assert.equal(blocked.body.code, 'MANUAL_OVERRIDE');
  assert.deepEqual(blocked.body.fields, [`/variants/${ADS}/palette`]);
});

test('เผยแพร่: ผู้ไม่มีสิทธิ์ไม่ได้ · ฉบับเก่า 409 พร้อมความต่าง · digest/expectedLive ต้องตรง', async () => {
  const forbidden = await admin('POST', `/${state.id}/publish`, { revision: 2, digest: 'x', expectedLiveRevision: null, requestId: randomUUID() }, tokens.editor);
  assert.equal(forbidden.status, 403);
  assert.equal(forbidden.body.code, 'PUBLISH_FORBIDDEN');
  assert.equal((await call('POST', `/api/admin/template-center/${state.id}/publish`, tokens.customerWeb, {})).status, 403);

  const old = await admin('POST', `/${state.id}/publish`, { revision: 1, digest: state.rev1Digest, expectedLiveRevision: null, requestId: randomUUID() });
  assert.equal(old.status, 409);
  assert.equal(old.body.code, 'STALE_REVISION');
  assert.deepEqual(old.body.changes.programs[ADS], [`/variants/${ADS}/palette`]);

  const r2 = (await admin('GET', `/${state.id}/revisions/2`)).body;
  assert.equal(r2.readyToPublish, true);
  const wrongDigest = await admin('POST', `/${state.id}/publish`, { revision: 2, digest: state.rev1Digest, expectedLiveRevision: null, requestId: randomUUID() });
  assert.equal(wrongDigest.body.code, 'DIGEST_MISMATCH');
  const wrongLive = await admin('POST', `/${state.id}/publish`, { revision: 2, digest: r2.digest, expectedLiveRevision: 1, requestId: randomUUID() });
  assert.equal(wrongLive.body.code, 'LIVE_CHANGED');
  const noExpected = await admin('POST', `/${state.id}/publish`, { revision: 2, digest: r2.digest, requestId: randomUUID() });
  assert.equal(noExpected.status, 400);
  publishers.splice(0);
  assert.equal((await admin('GET', '/whoami')).body.canPublish, false, 'ไม่ได้ตั้งผู้เผยแพร่ = ไม่มีใครเผยแพร่ได้');
  publishers.push('owner@test.local');
});

test('token: token ของโปรแกรมใช้กับเครื่องมือผู้ดูแลไม่ได้ · token ของ CLI ใช้ได้เฉพาะคลัง Template', async () => {
  const adminDesktop = jwt.sign({ userId: ids.owner, email: 'owner@test.local', isAdmin: true, app: THAIMART }, 'test-secret');
  assert.equal((await call('GET', '/api/admin/template-center/whoami', adminDesktop)).status, 403);
  const issued = await admin('POST', '/cli-token');
  assert.equal(issued.status, 200);
  const claims = jwt.decode(issued.body.token) as Record<string, unknown>;
  assert.equal(claims.isAdmin, false, 'route ผู้ดูแลอื่นที่ใช้ requireAdmin จะไม่ยอมรับ token นี้');
  assert.equal(claims.scope, 'template-center');
  assert.equal((await call('GET', '/api/admin/template-center/whoami', issued.body.token)).body.canPublish, true);
});

test('เผยแพร่ครั้งเดียว: id และ revision ตรงกันทั้งสามโปรแกรม · payload เฉพาะของตัวเอง · ส่งซ้ำไม่เกิด release ซ้ำ', async () => {
  const r2 = (await admin('GET', `/${state.id}/revisions/2`)).body;
  const requestId = randomUUID();
  const body = { revision: 2, digest: r2.digest, expectedLiveRevision: null, requestId };
  const pub = await admin('POST', `/${state.id}/publish`, body);
  assert.equal(pub.status, 200, JSON.stringify(pub.body));
  assert.deepEqual(pub.body.programs, { [THAIMART]: 'added', [SHOPEE]: 'added', [ADS]: 'added' });
  const again = await admin('POST', `/${state.id}/publish`, body);
  assert.equal(again.body.replayed, true);
  assert.equal(again.body.releaseId, pub.body.releaseId);
  assert.equal((await admin('GET', `/${state.id}`)).body.releases.length, 1);

  for (const p of schema.PROGRAMS) {
    const c = await catalogOf(p, customer[p]());
    assert.equal(c.status, 200);
    assert.equal(c.body.items.length, 1);
    const item = c.body.items[0];
    assert.equal(item.id, state.id);
    assert.equal(item.revision, 2);
    assert.equal(c.body.releaseId, pub.body.releaseId);
    assert.deepEqual(Object.keys(item.payload).sort(), Object.keys(EXAMPLE.variants[p]).sort(), `${p} ได้เฉพาะฟิลด์ของตัวเอง`);
    const raw = JSON.stringify(c.body);
    assert.ok(!raw.includes(EXAMPLE.brief), `${p} ต้องไม่ได้ brief`);
    assert.ok(!raw.includes(state.source), `${p} ต้องไม่ได้ภาพต้นฉบับ`);
    for (const other of schema.PROGRAMS.filter((x) => x !== p)) {
      const sample = Object.values(EXAMPLE.variants[other]).find((v) => typeof v === 'string') as string;
      assert.ok(!raw.includes(sample), `${p} ต้องไม่ได้ Prompt ของ ${other}`);
    }
    assert.equal(item.preview.kind, 'reference');
  }
});

test('ETag: ไม่เปลี่ยนได้ 304 · ภาพตัวอย่างโหลดได้เฉพาะของรายการที่เปิดในโปรแกรมนั้น', async () => {
  const first = await catalogOf(THAIMART, tokens.thaimart);
  const etag = first.headers.get('etag')!;
  const second = await catalogOf(THAIMART, tokens.thaimart, { 'If-None-Match': etag });
  assert.equal(second.status, 304);
  const asset = first.body.assets[0];
  const img = await fetch(base + asset.path, { headers: { Authorization: `Bearer ${tokens.thaimart}`, 'X-Device-Id': DEVICE } });
  assert.equal(img.status, 200);
  assert.equal(img.headers.get('content-type'), 'image/jpeg');
  const bytes = Buffer.from(await img.arrayBuffer());
  assert.equal(schema.sha256Hex(bytes), asset.sha256);
  const original = await call('GET', `/api/template-center/v1/catalog/${THAIMART}/assets/${state.source}`, tokens.thaimart, undefined, { 'X-Device-Id': DEVICE });
  assert.equal(original.status, 404, 'ภาพต้นฉบับต้องไม่ถึงลูกค้า');
  const unrelated = await call('GET', `/api/template-center/v1/catalog/${THAIMART}/assets/${state.preview2}`, tokens.thaimart, undefined, { 'X-Device-Id': DEVICE });
  assert.equal(unrelated.status, 404);
});

test('สิทธิ์อ่านคลัง: token ผิดโปรแกรม/เครื่องอื่น/ไม่มีสิทธิ์ถูกปฏิเสธ · Ads ใช้บัญชี MV Studio + สิทธิ์ที่ผู้ดูแลให้', async () => {
  assert.equal((await catalogOf(THAIMART, tokens.shopee)).body.code, 'TOKEN_APP_MISMATCH');
  assert.equal((await catalogOf(ADS, tokens.thaimart)).body.code, 'TOKEN_APP_MISMATCH');
  assert.equal((await catalogOf(THAIMART, tokens.customerWeb)).body.code, 'TOKEN_APP_MISMATCH');
  assert.equal((await catalogOf(THAIMART, tokens.thaimart, { 'X-Device-Id': OTHER_DEVICE })).body.code, 'DEVICE_CHANGED');
  const noDevice = await call('GET', `/api/template-center/v1/catalog/${THAIMART}`, tokens.thaimart);
  assert.equal(noDevice.body.code, 'DEVICE_REQUIRED');
  assert.equal((await catalogOf(THAIMART, tokens.strangerThaimart)).status, 403, 'ยังไม่ซื้อ = ไม่ได้คลัง');
  assert.equal((await call('GET', `/api/template-center/v1/catalog/${THAIMART}`)).status, 401, 'ไม่เปิดเป็นสาธารณะ');
  const adsNoGrant = await catalogOf(ADS, tokens.adsMv);
  assert.equal(adsNoGrant.body.code, 'NOT_ENTITLED');
  const grant = await admin('POST', '/read-grants', { userId: ids.adsUser, program: ADS, granted: true });
  assert.equal(grant.status, 200);
  assert.equal((await catalogOf(ADS, tokens.adsMv)).body.items.length, 1);
  await admin('POST', '/read-grants', { userId: ids.adsUser, program: ADS, granted: false });
  assert.equal((await catalogOf(ADS, tokens.adsMv)).status, 403, 'ถอนสิทธิ์แล้วต้องหมดผลทันที');
  const asAdmin = await call('GET', `/api/template-center/v1/catalog/${ADS}`, tokens.owner);
  assert.equal(asAdmin.status, 200, 'แอดมินตรวจผลของทุกปลายทางได้');
  assert.equal((await call('GET', '/api/template-center/v1/catalog/unknown-program', tokens.owner)).status, 404);
});

test('ออก revision ถัดไป: Ads เปลี่ยน อีกสองโปรแกรม checksum เดิม · ถอด Ads แล้ว Ads หายแต่ตัวอื่นอยู่', async () => {
  const before = Object.fromEntries(await Promise.all(schema.PROGRAMS.map(async (p) => [p, (await catalogOf(p, customer[p]())).body])));
  const r2 = (await admin('GET', `/${state.id}/revisions/2`)).body;
  const next = { ...clone(r2.content), templateId: state.id, baseRevision: 2 };
  next.variants[ADS].description = 'ฉากครัวโทนครีมอ่อน แสงเช้า สินค้าเด่น';
  const d3 = await admin('POST', '/drafts', { requestId: randomUUID(), draft: next });
  assert.equal(d3.body.revision, 3);
  const pub3 = await admin('POST', `/${state.id}/publish`, { revision: 3, digest: d3.body.digest, expectedLiveRevision: 2, requestId: randomUUID() });
  assert.deepEqual(pub3.body.programs, { [THAIMART]: 'updated', [SHOPEE]: 'updated', [ADS]: 'updated' });
  for (const p of schema.PROGRAMS) {
    const now = (await catalogOf(p, customer[p]())).body;
    assert.equal(now.items[0].revision, 3);
    assert.ok(now.releaseId > before[p].releaseId);
    if (p === ADS) assert.notEqual(now.items[0].checksum, before[p].items[0].checksum);
    else assert.equal(now.items[0].checksum, before[p].items[0].checksum, `${p} payload ต้องเหมือนเดิม`);
  }

  const noAds = { ...clone(next), baseRevision: 3, targets: [THAIMART, SHOPEE] };
  delete noAds.variants[ADS];
  noAds.manualOverrides = noAds.manualOverrides.filter((p: string) => !p.includes(ADS));
  // เจ้าของสั่ง "ปิดเฉพาะฝั่ง Ads" → targets และ variant ของ Ads เป็นฟิลด์ที่สั่งเปลี่ยน
  const d4 = await admin('POST', '/drafts', { requestId: randomUUID(), draft: noAds, changes: ['/targets', `/variants/${ADS}`] });
  assert.equal(d4.status, 201, JSON.stringify(d4.body));
  const adsBefore = (await catalogOf(ADS, tokens.mv)).body.releaseId;
  const pub4 = await admin('POST', `/${state.id}/publish`, { revision: 4, digest: d4.body.digest, expectedLiveRevision: 3, requestId: randomUUID() });
  assert.equal(pub4.body.programs[ADS], 'removed');
  const ads = (await catalogOf(ADS, tokens.mv)).body;
  assert.deepEqual(ads.items, []);
  assert.ok(ads.releaseId > adsBefore, 'releaseId ของ Ads ต้องขยับเพื่อให้ client รู้ว่ารายการถูกถอน');
  assert.equal((await catalogOf(THAIMART, tokens.thaimart)).body.items[0].revision, 4);
});

test('ปิดรายการแล้วหายจากทุกโปรแกรม · ย้อนรุ่นไปฉบับ 3 กลับมาครบสามโปรแกรม · ร่างที่ไม่เคยเผยแพร่ย้อนไปไม่ได้', async () => {
  const off = await admin('POST', `/${state.id}/disable`, { expectedLiveRevision: 4, requestId: randomUUID(), note: 'ทดสอบปิด' });
  assert.equal(off.status, 200, JSON.stringify(off.body));
  for (const p of schema.PROGRAMS) assert.deepEqual((await catalogOf(p, customer[p]())).body.items, []);
  const never = await admin('POST', `/${state.id}/rollback`, { revision: 1, expectedLiveRevision: 4, requestId: randomUUID() });
  assert.equal(never.body.code, 'NEVER_PUBLISHED');
  const back = await admin('POST', `/${state.id}/rollback`, { revision: 3, expectedLiveRevision: 4, requestId: randomUUID() });
  assert.equal(back.status, 200, JSON.stringify(back.body));
  for (const p of schema.PROGRAMS) {
    const c = (await catalogOf(p, customer[p]())).body;
    assert.equal(c.items[0].revision, 3, p);
  }
  const t = (await admin('GET', `/${state.id}`)).body;
  assert.equal(t.latestRevision, 4, 'ย้อนรุ่นไม่ลบประวัติ');
  assert.deepEqual(t.releases.map((r: any) => r.action), ['publish', 'publish', 'publish', 'disable', 'rollback']);
});

test('กดเผยแพร่ชนกันสองคำขอ: สำเร็จหนึ่ง อีกคำขอได้ 409 ไม่เขียนทับ', async () => {
  const r4 = (await admin('GET', `/${state.id}/revisions/4`)).body;
  const body = () => ({ revision: 4, digest: r4.digest, expectedLiveRevision: 3, requestId: randomUUID() });
  const results = await Promise.all([admin('POST', `/${state.id}/publish`, body()), admin('POST', `/${state.id}/publish`, body())]);
  const codes = results.map((r) => r.status).sort();
  assert.deepEqual(codes, [200, 409]);
  assert.equal(results.find((r) => r.status === 409)!.body.code, 'LIVE_CHANGED');
});

test('requestId เดิมส่งซ้ำพร้อมกัน: ได้ release เดียวกัน ไม่ใช่ 409', async () => {
  const t = (await admin('GET', `/${state.id}`)).body;
  const r = (await admin('GET', `/${state.id}/revisions/${t.latestRevision}`)).body;
  const off = { expectedLiveRevision: t.liveRevision, requestId: randomUUID() };
  const both = await Promise.all([admin('POST', `/${state.id}/disable`, off), admin('POST', `/${state.id}/disable`, off)]);
  assert.deepEqual(both.map((x) => x.status), [200, 200]);
  assert.equal(both[0].body.releaseId, both[1].body.releaseId);
  assert.equal(both.filter((x) => x.body.replayed).length, 1);
  const back = { revision: r.revision, digest: r.digest, expectedLiveRevision: t.liveRevision, requestId: randomUUID() };
  await admin('POST', `/${state.id}/publish`, back);
});

test('ลบบัญชีผู้ดูแลที่เคยร่าง/เผยแพร่ได้ ประวัติยังอยู่ · ภาพตัวอย่างเปิดดูได้ก่อนยืนยัน', async () => {
  const temp = await sb.addUser('temp-admin@test.local', { admin: true });
  const tok = web(temp, 'temp-admin@test.local', true);
  const d = await call('POST', '/api/admin/template-center/drafts', tok, { requestId: randomUUID(), draft: clone(EXAMPLE) });
  assert.equal(d.status, 201);
  await sb.db.query('DELETE FROM users WHERE id = $1', [temp]);
  assert.equal((await admin('GET', `/${d.body.templateId}`)).body.revisions[0].createdBy, temp, 'ประวัติเก็บ id ผู้ทำไว้');
  const img = await fetch(`${base}/api/admin/template-center/assets/${state.preview}`, { headers: { Authorization: `Bearer ${tokens.owner}` } });
  assert.equal(img.headers.get('content-type'), 'image/jpeg');
  assert.equal((await call('GET', `/api/admin/template-center/assets/${state.preview}`, tokens.customerWeb)).status, 403);
});

test('ประวัติแก้ทับไม่ได้ (trigger) และสวิตช์ปิดคลังกลางรายโปรแกรมส่ง mode off', async () => {
  await assert.rejects(sb.db.query(`UPDATE template_center_revisions SET name = 'x' WHERE template_id = $1`, [state.id]), /append-only/);
  await assert.rejects(sb.db.query(`DELETE FROM template_center_releases WHERE template_id = $1`, [state.id]), /append-only/);
  offPrograms.push(SHOPEE);
  const c = (await catalogOf(SHOPEE, tokens.shopee)).body;
  assert.equal(c.mode, 'off');
  assert.deepEqual(c.items, []);
  offPrograms.splice(0);
  assert.equal((await catalogOf(SHOPEE, tokens.shopee)).body.mode, 'on');
});

test('รุ่นข้อมูล: โปรแกรมเก่าไม่เห็นฉากชุด 4 ภาพ โปรแกรมใหม่เห็น · โปรแกรมอื่นได้ payload เดิม', async () => {
  const albumScenes = ['พื้นผิวสินค้าระยะใกล้', 'มือกำลังใช้สินค้า', 'ครัวทั้งห้อง'];
  const draft = { ...clone(EXAMPLE), name: 'มีฉากชุด 4 ภาพ', previewAssetId: state.preview2, previewCleared: true };
  draft.variants[THAIMART].albumScenes = albumScenes;
  const d = await admin('POST', '/drafts', { requestId: randomUUID(), draft });
  assert.equal(d.status, 201, JSON.stringify(d.body));
  await admin('POST', `/${d.body.templateId}/publish`, { revision: 1, digest: d.body.digest, expectedLiveRevision: null, requestId: randomUUID() });
  const read = async (program: string, query: string) => {
    const c = await call('GET', `/api/template-center/v1/catalog/${program}${query}`, customer[program](), undefined, { 'X-Device-Id': DEVICE });
    return { ...c, item: c.body.items.find((i: any) => i.id === d.body.templateId) };
  };
  const old = await read(THAIMART, '');
  assert.equal(old.body.schemaVersion, 1);
  assert.deepEqual(Object.keys(old.item.payload).sort(), ['captionGuide', 'imagePrompt']);
  const now = await read(THAIMART, '?schema=2');
  assert.equal(now.body.schemaVersion, 2);
  assert.deepEqual(now.item.payload.albumScenes, albumScenes);
  assert.notEqual(now.item.checksum, old.item.checksum);
  assert.notEqual(now.headers.get('etag'), old.headers.get('etag'));
  for (const odd of ['?schema=0', '?schema=abc', '?schema=2&schema=1', '?schema=']) {
    assert.equal((await read(THAIMART, odd)).body.schemaVersion, 1, odd);
  }
  assert.equal((await read(THAIMART, '?schema=99')).body.schemaVersion, schema.CATALOG_SCHEMA_MAX);
  for (const p of [SHOPEE, ADS]) {
    assert.deepEqual((await read(p, '?schema=2')).item, (await read(p, '')).item, `${p} ไม่เปลี่ยน`);
  }
  const seen = await admin('GET', `/catalog/${THAIMART}`);
  assert.deepEqual(seen.body.items.find((i: any) => i.id === d.body.templateId).payload.albumScenes, albumScenes, 'ผู้ดูแลเห็นรุ่นล่าสุด');
});

test('แบบชุด 4 ภาพ: โปรแกรมเก่าไม่เห็นทั้งรายการ โปรแกรมใหม่เห็น', async () => {
  const draft = { ...clone(EXAMPLE), name: 'แบบชุดสี่ภาพ', targets: [THAIMART], previewAssetId: state.preview2, previewCleared: true };
  draft.variants = { [THAIMART]: { ...draft.variants[THAIMART], photoFormat: 'album', albumScenes: ['ใกล้', 'ใช้งาน', 'กว้าง'] } };
  const d = await admin('POST', '/drafts', { requestId: randomUUID(), draft });
  assert.equal(d.status, 201, JSON.stringify(d.body));
  const p = await admin('POST', `/${d.body.templateId}/publish`, { revision: 1, digest: d.body.digest, expectedLiveRevision: null, requestId: randomUUID() });
  assert.equal(p.status, 200, JSON.stringify(p.body));
  const find = async (query: string) => {
    const c = await call('GET', `/api/template-center/v1/catalog/${THAIMART}${query}`, tokens.thaimart, undefined, { 'X-Device-Id': DEVICE });
    assert.equal(c.status, 200);
    return c.body.items.find((i: any) => i.id === d.body.templateId);
  };
  assert.equal(await find(''), undefined, 'Thaimart 0.1.2/0.1.3 จะเอาภาพ 4 ช่องไปทำภาพเดี่ยว จึงไม่ส่งให้');
  assert.equal((await find('?schema=2')).payload.photoFormat, 'album');
});

test('ย้ายข้อมูลเดิม: legacy map ผูก (โปรแกรม + รหัสเดิม) กับ templateId และส่งให้ client ใน legacyIds', async () => {
  const draft = { ...clone(EXAMPLE), targets: [THAIMART], variants: { [THAIMART]: EXAMPLE.variants[THAIMART] }, name: 'ภาพเดิม c0aee1000004', previewAssetId: state.preview2, previewCleared: true };
  const legacy = [{ program: THAIMART, legacyId: 'c0aee1000004' }];
  const d = await admin('POST', '/drafts', { requestId: randomUUID(), draft, legacy });
  assert.equal(d.status, 201, JSON.stringify(d.body));
  const taken = await admin('POST', '/drafts', { requestId: randomUUID(), draft, legacy });
  assert.equal(taken.body.code, 'LEGACY_TAKEN');
  await admin('POST', `/${d.body.templateId}/publish`, { revision: 1, digest: d.body.digest, expectedLiveRevision: null, requestId: randomUUID() });
  const item = (await catalogOf(THAIMART, tokens.thaimart)).body.items.find((i: any) => i.id === d.body.templateId);
  assert.deepEqual(item.legacyIds, ['c0aee1000004']);
  assert.deepEqual((await admin('GET', `/legacy-map?program=${THAIMART}`)).body.items, [{ program: THAIMART, legacyId: 'c0aee1000004', templateId: d.body.templateId }]);
});
