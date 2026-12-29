// หน้าเพิ่มเทมเพลต Thaimart — เทสต์ครบเส้นทางบนฐานข้อมูลแยก (PGlite) + ที่เก็บไฟล์ชั่วคราว + ffmpeg จริง
// ไม่แตะ DATABASE_URL / S3 / production · Run: npm run test:template-studio
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, openAsBlob, rmSync } from 'fs';
import { tmpdir } from 'os';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import type { AddressInfo } from 'net';

process.env.JWT_SECRET = 'test-secret';
process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';

const express = (await import('express')).default;
const jwt = (await import('jsonwebtoken')).default;
const { sandboxDb } = await import('../../services/templateCatalog/__tests__/harness.js');
const { diskBlobStore, ffmpegPreview } = await import('../../services/templateCatalog/assets.js');
const { buildCatalog } = await import('../../services/templateCatalog/catalog.js');
const { DEFAULT_SCENES, DEFAULT_CAPTION, draftOf } = await import('../../services/templateCatalog/studio.js');
const { saveDraft, publish } = await import('../../services/templateCatalog/service.js');
const { randomUUID } = await import('crypto');
const { templateStudioRouter } = await import('../templateStudio.js');

const here = dirname(fileURLToPath(import.meta.url));
const FIXTURES = join(here, '..', '..', '..', '..', 'tools', 'template-center', 'fixtures');
const IMAGE = readFileSync(join(FIXTURES, 'morning-kitchen-reference.jpg'));
const IMAGE2 = readFileSync(join(FIXTURES, 'second-reference.jpg'));
const THAIMART = 'affiliate-link-post';

let tmp = '';
let base = '';
let server: import('http').Server;
let sb: Awaited<ReturnType<typeof sandboxDb>>;
const mails: { name: string; by: string }[] = [];
let mailFails = false;
const ids = { owner: 0, admin: 0, friend: 0, other: 0, stranger: 0 };
const tokens: Record<string, string> = {};
const sign = (id: number, email: string, extra: Record<string, unknown> = {}) =>
  jwt.sign({ userId: id, email, isAdmin: false, ...extra }, 'test-secret', { expiresIn: '1h' });

before(async () => {
  tmp = mkdtempSync(join(tmpdir(), 'tc-studio-'));
  sb = await sandboxDb();
  ids.owner = await sb.addUser('owner@test.local', { admin: true });
  ids.admin = await sb.addUser('admin@test.local', { admin: true });
  ids.friend = await sb.addUser('friend@test.local');
  ids.other = await sb.addUser('other@test.local');
  ids.stranger = await sb.addUser('stranger@test.local');
  tokens.owner = sign(ids.owner, 'owner@test.local', { isAdmin: true });
  tokens.admin = sign(ids.admin, 'admin@test.local', { isAdmin: true });
  tokens.friend = sign(ids.friend, 'friend@test.local');
  tokens.other = sign(ids.other, 'other@test.local');
  tokens.stranger = sign(ids.stranger, 'stranger@test.local');
  tokens.friendDesktop = sign(ids.friend, 'friend@test.local', { app: THAIMART });
  tokens.ownerCli = sign(ids.owner, 'owner@test.local', { scope: 'template-center' });
  const app = express();
  app.use(express.json());
  app.use('/api/template-center/studio', templateStudioRouter({
    db: sb.db,
    store: diskBlobStore(join(tmp, 'blobs')),
    transcode: ffmpegPreview,
    publishers: () => ['owner@test.local'],
    notifyOwner: async (item) => {
      if (mailFails) throw new Error('mail down');
      mails.push(item);
    },
  }));
  server = app.listen(0, '127.0.0.1');
  await new Promise((r) => server.once('listening', r));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}/api/template-center/studio`;
});

after(async () => {
  server?.close();
  await sb?.close();
  rmSync(tmp, { recursive: true, force: true });
});

async function call(method: string, path: string, who: string, body?: unknown) {
  const res = await fetch(base + path, {
    method,
    headers: { Authorization: `Bearer ${tokens[who]}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const type = res.headers.get('content-type') ?? '';
  return { status: res.status, body: type.includes('json') ? await res.json() : Buffer.from(await res.arrayBuffer()) } as { status: number; body: any };
}

async function uploadAs(who: string, image: Buffer) {
  const form = new FormData();
  form.append('image', new Blob([new Uint8Array(image)], { type: 'image/jpeg' }), 'x.jpg');
  const res = await fetch(base + '/images', { method: 'POST', headers: { Authorization: `Bearer ${tokens[who]}` }, body: form });
  return { status: res.status, body: await res.json() as any };
}

const album = (img: { sourceAssetId: string; previewAssetId: string }, extra: Record<string, unknown> = {}) => ({
  name: 'โฮมคาเฟ่\u200B วันคริสต์มาส', kind: 'album', ...img, rightsConfirmed: true,
  imagePrompt: 'ผู้หญิงไทยนั่งที่โต๊ะไม้ ถือสินค้าอ้างอิง ต้นคริสต์มาสด้านหลัง แสงอุ่น',
  scenes: ['ภาพใกล้ เห็นพื้นผิวสินค้า', '', 'ภาพกว้างทั้งโต๊ะ'], captionGuide: '', ...extra,
});

const state = { img: { sourceAssetId: '', previewAssetId: '' }, id: 0, version: 0, templateId: '', friendSingle: '', friendSingleImg: { sourceAssetId: '', previewAssetId: '' } };

test('สิทธิ์: คนทั่วไป token โปรแกรม และ token ของ CLI เข้าไม่ได้ · แอดมินอื่นเข้าได้แต่ไม่ใช่เจ้าของ', async () => {
  for (const who of ['stranger', 'friend', 'friendDesktop', 'ownerCli']) {
    assert.equal((await call('GET', '/', who)).status, 403, who);
  }
  assert.equal((await fetch(base + '/')).status, 401);
  assert.equal((await call('GET', '/', 'owner')).body.role, 'owner');
  assert.equal((await call('GET', '/', 'admin')).body.role, 'editor');
  assert.equal((await call('GET', '/editors', 'admin')).status, 403);
});

test('ให้สิทธิ์: เจ้าของให้ได้เฉพาะบัญชีที่มีอยู่ · คนที่ได้สิทธิ์ให้คนอื่นต่อไม่ได้', async () => {
  const missing = await call('POST', '/editors', 'owner', { email: 'nobody@test.local' });
  assert.equal((missing.status), 404);
  assert.match(missing.body.error, /ล็อกอิน/);
  assert.equal((await call('POST', '/editors', 'owner', { email: ' Friend@Test.local ' })).status, 200);
  assert.equal((await call('POST', '/editors', 'owner', { email: 'other@test.local' })).status, 200);
  assert.deepEqual((await call('GET', '/editors', 'owner')).body.editors.map((e: any) => e.email), ['friend@test.local', 'other@test.local']);
  assert.equal((await call('GET', '/', 'friend')).body.role, 'editor');
  assert.equal((await call('POST', '/editors', 'friend', { email: 'stranger@test.local' })).status, 403);
});

test('ภาพ: อัปโหลดได้ เปิดดูได้เฉพาะคนอัปและเจ้าของ', async () => {
  const up = await uploadAs('friend', IMAGE);
  assert.equal(up.status, 201);
  state.img = up.body;
  const own = await call('GET', `/images/${up.body.previewAssetId}`, 'friend');
  assert.equal(own.status, 200);
  assert.ok(own.body.length > 1000);
  assert.equal((await call('GET', `/images/${up.body.previewAssetId}`, 'other')).status, 404);
  assert.equal((await call('GET', `/images/${up.body.previewAssetId}`, 'owner')).status, 200);
});

test('ส่งงาน: ร่างไม่ครบเก็บได้ · ส่งต้องครบ · ใช้ภาพของคนอื่นไม่ได้', async () => {
  const draft = await call('POST', '/submissions', 'friend', { name: '', kind: 'single' });
  assert.equal(draft.status, 201);
  assert.equal(draft.body.item.status, 'draft');
  const incomplete = await call('POST', '/submissions', 'friend', { ...album(state.img), imagePrompt: ' ', submit: true });
  assert.equal(incomplete.status, 422);
  assert.match(incomplete.body.error, /Prompt สร้างภาพ/);
  const noRights = await call('POST', '/submissions', 'friend', { ...album(state.img), rightsConfirmed: false, submit: true });
  assert.match(noRights.body.error, /สิทธิ์/);
  const withLink = await call('POST', '/submissions', 'friend', { ...album(state.img), captionGuide: 'ดูที่ shop.com/x', submit: true });
  assert.equal(withLink.status, 422);
  assert.match(withLink.body.error, /แนวแคปชัน: ห้ามใส่ลิงก์/);
  const stolen = await call('POST', '/submissions', 'other', album(state.img));
  assert.equal(stolen.status, 422);
  assert.equal((await call('DELETE', `/submissions/${draft.body.item.id}?version=1`, 'friend')).status, 200);
});

test('เก็บร่างแล้วกด "เพิ่มเลย": ขึ้นให้ลูกค้าทันที ไม่มีคิวรออนุมัติ · แจ้งเจ้าของทางอีเมล', async () => {
  const draft = await call('POST', '/submissions', 'friend', album(state.img));
  assert.equal(draft.status, 201);
  assert.equal(draft.body.item.status, 'draft');
  assert.equal(draft.body.item.name, 'โฮมคาเฟ่ วันคริสต์มาส', 'อักขระที่มองไม่เห็นถูกตัดออก');
  assert.equal(draft.body.notified, false);
  assert.equal((await call('GET', '/', 'other')).body.submissions.length, 0, 'คนอื่นไม่เห็นร่าง');
  assert.equal((await call('GET', '/', 'owner')).body.submissions.length, 0, 'เจ้าของก็ไม่เห็นร่างของคนอื่น');
  const live = await call('PUT', `/submissions/${draft.body.item.id}`, 'friend', { ...album(state.img), version: draft.body.item.version, submit: true });
  assert.equal(live.status, 200, JSON.stringify(live.body));
  assert.equal(live.body.item.status, 'live');
  assert.equal(live.body.notified, true);
  assert.deepEqual(mails.at(-1), { name: 'โฮมคาเฟ่ วันคริสต์มาส', by: 'friend@test.local' });
  Object.assign(state, { id: live.body.item.id, version: live.body.item.version, templateId: live.body.item.templateId });
  assert.equal((await call('PUT', `/submissions/${state.id}`, 'friend', { ...album(state.img), version: state.version })).status, 409, 'ขึ้นแล้วแก้ไม่ได้');
  assert.equal((await call('DELETE', `/submissions/${state.id}?version=${state.version}`, 'friend')).status, 409, 'ขึ้นแล้วลบไม่ได้');
  assert.equal((await call('POST', `/submissions/${state.id}/approve`, 'owner', { version: state.version })).status, 404, 'ไม่มีขั้นอนุมัติแล้ว');
});

test('ขึ้นแล้วโปรแกรม Thaimart รุ่นใหม่เห็น · ช่องที่เว้นว่างใช้ค่ามาตรฐาน · รุ่นเก่าไม่เห็นชุด 4 ภาพ', async () => {
  assert.equal((await sb.db.query(`SELECT COUNT(*)::int AS n FROM template_center_templates`)).rows[0].n, 1);
  const deps = { offPrograms: () => [] };
  const item = ((await buildCatalog(sb.db, deps, THAIMART, 2)).body as any).items.find((x: any) => x.id === state.templateId);
  assert.ok(item, 'โปรแกรมรุ่นใหม่ได้แบบนี้');
  assert.equal(item.payload.photoFormat, 'album');
  assert.deepEqual(item.payload.albumScenes, ['ภาพใกล้ เห็นพื้นผิวสินค้า', DEFAULT_SCENES[1], 'ภาพกว้างทั้งโต๊ะ']);
  assert.equal(item.payload.captionGuide, DEFAULT_CAPTION);
  const old = (await buildCatalog(sb.db, deps, THAIMART, 1)).body as any;
  assert.equal(old.items.some((x: any) => x.id === state.templateId), false);
  const list = (await call('GET', '/', 'friend')).body;
  assert.equal(list.submissions.length, 0);
  assert.deepEqual(list.templates.map((t: any) => [t.templateId, t.kind, t.mine]), [[state.templateId, 'album', true]]);
  assert.equal((await call('GET', `/images/${list.templates[0].previewAssetId}`, 'other')).status, 200, 'แบบที่ลูกค้าเห็นแล้ว ทีมเปิดดูได้');
});

test('เพิ่มไม่ผ่านการตรวจ: ไม่มีอะไรค้าง · อีเมลส่งไม่ได้ เทมเพลตยังขึ้น', async () => {
  const count = async () => (await sb.db.query(`SELECT COUNT(*)::int AS n FROM template_center_submissions`)).rows[0].n;
  const before = await count();
  const bad = await call('POST', '/submissions', 'friend', { ...album(state.img), name: 'มีลิงก์', captionGuide: 'ดูที่ shop.com/x', submit: true });
  assert.equal(bad.status, 422);
  assert.equal(await count(), before);
  mailFails = true;
  const up = await uploadAs('friend', IMAGE2);
  const ok = await call('POST', '/submissions', 'friend', { ...album(up.body), name: 'ขึ้นแม้อีเมลล่ม', submit: true });
  mailFails = false;
  assert.equal(ok.status, 201);
  assert.equal(ok.body.item.status, 'live');
  assert.equal(ok.body.notified, false);
  Object.assign(state, { friendSingle: ok.body.item.templateId, friendSingleImg: up.body });
});

test('แก้เทมเพลตที่ขึ้นแล้ว: id เดิม ฉบับใหม่ขึ้นทันที · แก้ได้เฉพาะของตัวเอง · เปลี่ยนแบบโพสต์ไม่ได้', async () => {
  const id = state.friendSingle;
  const cur = await call('GET', `/templates/${id}`, 'friend');
  assert.equal(cur.status, 200, JSON.stringify(cur.body));
  assert.equal(cur.body.liveRevision, 1);
  assert.equal(cur.body.name, 'ขึ้นแม้อีเมลล่ม');
  assert.equal((await call('GET', `/templates/${id}`, 'other')).status, 404, 'คนอื่นแก้ของเพื่อนไม่ได้');
  const edit = { ...cur.body, rightsConfirmed: true, name: 'แก้ชื่อแล้ว', imagePrompt: 'วางสินค้าอ้างอิงบนโต๊ะหินอ่อน หัวข้อตัวหนาสีขาวด้านบน' };
  assert.equal((await call('PUT', `/templates/${id}`, 'friend', { ...edit, kind: 'single' })).status, 422, 'เดิมเป็นชุด 4 ภาพ');
  const ok = await call('PUT', `/templates/${id}`, 'friend', edit);
  assert.equal(ok.status, 200, JSON.stringify(ok.body));
  assert.equal(ok.body.liveRevision, 2);
  assert.equal((await call('PUT', `/templates/${id}`, 'friend', edit)).status, 409, 'แก้จากฉบับเก่าไม่ได้');
  const item = ((await buildCatalog(sb.db, { offPrograms: () => [] }, THAIMART, 2)).body as any).items.find((x: any) => x.id === id);
  assert.equal(item.name, 'แก้ชื่อแล้ว');
  assert.equal(item.payload.imagePrompt, edit.imagePrompt);
  const stolen = { ...edit, liveRevision: 2, previewAssetId: state.img.previewAssetId, sourceAssetId: state.img.sourceAssetId };
  assert.equal((await call('PUT', `/templates/${id}`, 'owner', stolen)).status, 422, 'ภาพที่ไม่ได้อัปเองใช้ไม่ได้ แม้เป็นเจ้าของ');
  const byOwner = await call('PUT', `/templates/${id}`, 'owner', { ...edit, liveRevision: 2, name: 'เจ้าของแก้' });
  assert.equal(byOwner.body.liveRevision, 3);
});

test('ภาพเดี่ยวจากเจ้าของ: ขึ้นทันทีไม่แจ้งตัวเอง · ฉากชุด 4 ภาพไม่ติดไป · งานค้างจากคิวเดิมกดเพิ่มได้', async () => {
  const up = await uploadAs('owner', IMAGE2);
  const before = mails.length;
  const sent = await call('POST', '/submissions', 'owner', { ...album(up.body), kind: 'single', name: 'มุมกาแฟ', submit: true });
  assert.equal(sent.body.item.status, 'live');
  assert.equal(sent.body.notified, false);
  assert.equal(mails.length, before);
  const item = ((await buildCatalog(sb.db, { offPrograms: () => [] }, THAIMART, 1)).body as any).items.find((x: any) => x.id === sent.body.item.templateId);
  assert.ok(item, 'ภาพเดี่ยวรุ่นเก่าก็เห็น');
  assert.equal(item.payload.albumScenes, undefined);
  // แถวที่ค้างสถานะ wait จากรุ่นที่มีคิวอนุมัติ (มีอยู่จริงบน production 1 แถว)
  const stuck = (await sb.db.query(
    `INSERT INTO template_center_submissions (name, kind, source_asset_id, preview_asset_id, image_prompt, rights_confirmed, status, draft_request_id, publish_request_id, created_by)
     VALUES ('ค้างคิว', 'single', $1, $2, 'วางสินค้าอ้างอิงบนโต๊ะ', true, 'wait', $3, $4, $5) RETURNING id, version`,
    [up.body.sourceAssetId, up.body.previewAssetId, randomUUID(), randomUUID(), ids.owner])).rows[0];
  assert.equal((await call('GET', '/', 'owner')).body.submissions.find((s: any) => s.id === stuck.id)?.status, 'wait');
  const done = await call('PUT', `/submissions/${stuck.id}`, 'owner', { ...album(up.body), kind: 'single', name: 'ค้างคิว', version: stuck.version, submit: true });
  assert.equal(done.body.item.status, 'live');
});

test('ปิดใช้แล้วลูกค้าไม่เห็น เปิดกลับได้ · คนที่ไม่ใช่เจ้าของสั่งไม่ได้ · ถอนสิทธิ์แล้วเข้าไม่ได้ทันที', async () => {
  assert.equal((await call('POST', `/templates/${state.templateId}/enabled`, 'friend', { enabled: false, liveRevision: 1 })).status, 403);
  assert.equal((await call('POST', `/templates/${state.templateId}/enabled`, 'owner', { enabled: false, liveRevision: 1 })).status, 200);
  const seen = async () => ((await buildCatalog(sb.db, { offPrograms: () => [] }, THAIMART, 2)).body as any).items.some((x: any) => x.id === state.templateId);
  assert.equal(await seen(), false);
  assert.equal((await call('GET', '/', 'friend')).body.templates.some((t: any) => t.templateId === state.templateId), false);
  assert.equal((await call('GET', '/', 'owner')).body.templates.find((t: any) => t.templateId === state.templateId)?.enabled, false);
  assert.equal((await call('POST', `/templates/${state.templateId}/enabled`, 'owner', { enabled: true, liveRevision: 1 })).status, 200);
  assert.equal(await seen(), true);
  // แบบที่ใช้ร่วมกับโปรแกรมอื่น (สร้างจาก tc) ปิดจากหน้านี้ไม่ได้ · ทีมไม่เห็นอีเมลคนส่ง
  const img = (await sb.db.query(`SELECT source_asset_id, preview_asset_id FROM template_center_submissions WHERE id = $1`, [state.id])).rows[0];
  const draft = draftOf({ name: 'ใช้ร่วม', kind: 'single', sourceAssetId: img.source_asset_id, previewAssetId: img.preview_asset_id,
    imagePrompt: 'วางสินค้าอ้างอิงบนโต๊ะ', scenes: ['', '', ''], captionGuide: '', rightsConfirmed: true }, 7) as any;
  draft.targets = [THAIMART, 'shopee-to-facebook-ads-affiliate'];
  draft.variants['shopee-to-facebook-ads-affiliate'] = {
    description: 'โต๊ะไม้แสงเช้า', captionPattern: 'เปิดด้วยประโยชน์หนึ่งข้อ', palette: ['#FFF1D6', '#805133'], angle: 0,
    formats: ['square'], directions: { square: 'สินค้าอยู่กลางภาพ' },
  };
  const actor = { userId: ids.owner, canPublish: true };
  const saved = await saveDraft(sb.db, actor, { requestId: randomUUID(), draft }) as any;
  await publish(sb.db, actor, saved.templateId, { requestId: randomUUID(), revision: saved.revision, digest: saved.digest, expectedLiveRevision: null });
  const shared = await call('POST', `/templates/${saved.templateId}/enabled`, 'owner', { enabled: false, liveRevision: 1 });
  assert.equal(shared.status, 409);
  assert.equal((await call('GET', '/', 'owner')).body.templates.find((t: any) => t.templateId === saved.templateId).shared, true);
  assert.equal((await call('GET', '/', 'owner')).body.templates.find((t: any) => t.templateId === state.templateId).shared, false);
  assert.ok((await call('GET', '/', 'friend')).body.templates.every((t: any) => t.by === null));
  const friendId = (await call('GET', '/editors', 'owner')).body.editors.find((e: any) => e.email === 'friend@test.local').id;
  assert.equal((await call('DELETE', `/editors/${friendId}`, 'owner')).status, 200);
  assert.equal((await call('GET', '/', 'friend')).status, 403);
});

async function uploadVideoAs(who: string, video: Blob) {
  const form = new FormData();
  form.append('video', video, 'example.mp4');
  return fetch(base + '/videos', {
    method: 'POST', headers: { Authorization: 'Bearer ' + tokens[who] }, body: form,
  });
}

test('video: rejects a renamed image without reporting a size error', async () => {
  const response = await uploadVideoAs('owner', new Blob([new Uint8Array(IMAGE)], { type: 'video/mp4' }));
  assert.equal(response.status, 400);
  assert.equal((await response.json() as { code: string }).code, 'VIDEO');
});

test('video: accepts exactly 500 MB and rejects one byte more', async (t) => {
  const example = process.env.TC_TEST_VIDEO;
  if (!example) { t.skip('set TC_TEST_VIDEO to a portrait 30-second MP4'); return; }
  const clip = await openAsBlob(example);
  // Append an MP4 free box, reusing a single block instead of allocating a 500 MB buffer.
  const block = new Blob([new Uint8Array(1024 * 1024)]);
  const extra = 500 * block.size - clip.size;
  assert.ok(extra === 0 || extra >= 8, 'fixture needs room for the free box header');
  const header = Buffer.from('\0\0\0\0free');
  header.writeUInt32BE(extra);
  const zeros = new Blob(Array(500).fill(block));
  const full = new Blob(extra ? [clip, header, zeros.slice(0, extra - 8)] : [clip], { type: 'video/mp4' });
  assert.equal(full.size, 500 * 1024 * 1024);
  const accepted = await uploadVideoAs('owner', full);
  assert.equal(accepted.status, 201, await accepted.text());
  const oversized = await uploadVideoAs('owner', new Blob([full, 'x'], { type: 'video/mp4' }));
  assert.equal(oversized.status, 413);
  assert.match(await oversized.text(), /500 MB/);
});

test('video: existing editors can publish and edit one example for all three version-3 catalogs', async (t) => {
  const example = process.env.TC_TEST_VIDEO;
  if (!example) { t.skip('set TC_TEST_VIDEO to a portrait 30-second MP4'); return; }
  const grant = await call('POST', '/editors', 'owner', { email: 'friend@test.local' });
  assert.equal(grant.status, 200);
  const clip = await openAsBlob(example, { type: 'video/mp4' });
  const response = await uploadVideoAs('friend', clip);
  const uploaded = await response.json() as { sourceAssetId: string; previewAssetId: string };
  assert.equal(response.status, 201, JSON.stringify(uploaded));
  const preset = JSON.parse(readFileSync(join(FIXTURES, '..', 'examples', 'thai-ugc-pov-video.json'), 'utf8'));
  const video = { ...preset, ...uploaded, rightsConfirmed: true, submit: true };
  const wrong = await call('POST', '/submissions', 'friend', { ...video, video: { ...video.video, seconds: 40 } });
  assert.equal(wrong.status, 422);
  const created = await call('POST', '/submissions', 'friend', video);
  assert.equal(created.status, 201, JSON.stringify(created.body));
  const template = created.body.item.templateId;
  const path = '/templates/' + template;
  const live = await call('GET', path, 'friend');
  assert.equal(live.body.kind, 'video');
  assert.equal(live.body.imagePrompt, video.imagePrompt.trim());
  const edited = await call('PUT', path, 'friend', { ...video, name: 'รีวิว POV ฉบับแก้', liveRevision: live.body.liveRevision });
  assert.equal(edited.status, 200, JSON.stringify(edited.body));
  for (const program of ['affiliate-link-post', 'shopee-affiliate-auto', 'shopee-to-facebook-ads-affiliate'] as const) {
    const old = await buildCatalog(sb.db, { offPrograms: () => [] }, program, 2);
    assert.ok(!old.body.items.some((item: any) => item.id === template));
    const current = await buildCatalog(sb.db, { offPrograms: () => [] }, program, 3);
    const match = current.body.items.find((item: any) => item.id === template) as any;
    assert.equal(match.name, 'รีวิว POV ฉบับแก้');
    assert.equal(match.payload.video.exampleAssetId, uploaded.sourceAssetId);
    assert.equal(match.payload.video.seconds, 30);
  }
  const mp4 = await fetch(base + '/images/' + uploaded.sourceAssetId, { headers: { Authorization: 'Bearer ' + tokens.friend } });
  assert.equal(mp4.headers.get('content-type'), 'video/mp4');
  assert.ok((await mp4.arrayBuffer()).byteLength > 1000);
  assert.equal((await call('POST', path + '/enabled', 'friend', { enabled: false, liveRevision: edited.body.liveRevision })).status, 403);
  assert.equal((await call('POST', path + '/enabled', 'owner', { enabled: false, liveRevision: edited.body.liveRevision })).status, 200);
});
