// หน้าเพิ่มเทมเพลต Thaimart — เทสต์ครบเส้นทางบนฐานข้อมูลแยก (PGlite) + ที่เก็บไฟล์ชั่วคราว + ffmpeg จริง
// ไม่แตะ DATABASE_URL / S3 / production · Run: npm run test:template-studio
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, rmSync } from 'fs';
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

const state = { img: { sourceAssetId: '', previewAssetId: '' }, id: 0, version: 0, templateId: '' };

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

test('ส่งให้เจ้าของ: แจ้งทางอีเมล · ส่งแล้วแก้ไม่ได้ · คนอื่นไม่เห็นงาน', async () => {
  const sent = await call('POST', '/submissions', 'friend', { ...album(state.img), submit: true });
  assert.equal(sent.status, 201);
  assert.equal(sent.body.item.status, 'wait');
  assert.equal(sent.body.item.name, 'โฮมคาเฟ่ วันคริสต์มาส', 'อักขระที่มองไม่เห็นถูกตัดออก');
  assert.equal(sent.body.notified, true);
  assert.deepEqual(mails.at(-1), { name: 'โฮมคาเฟ่ วันคริสต์มาส', by: 'friend@test.local' });
  Object.assign(state, { id: sent.body.item.id, version: sent.body.item.version });
  assert.equal((await call('PUT', `/submissions/${state.id}`, 'friend', { ...album(state.img), version: state.version })).status, 409);
  assert.equal((await call('GET', '/', 'other')).body.submissions.length, 0);
  assert.equal((await call('GET', '/', 'owner')).body.submissions.find((s: any) => s.id === state.id)?.by, 'friend@test.local');
  assert.equal((await call('POST', `/submissions/${state.id}/approve`, 'friend', { version: state.version })).status, 403);
  assert.equal((await call('POST', `/submissions/${state.id}/approve`, 'admin', { version: state.version })).status, 403);
});

test('ส่งกลับให้แก้ แล้วส่งใหม่ · อนุมัติฉบับเก่าไม่ได้', async () => {
  assert.equal((await call('POST', `/submissions/${state.id}/return`, 'owner', { version: state.version, note: ' ' })).status, 422);
  const back = await call('POST', `/submissions/${state.id}/return`, 'owner', { version: state.version, note: 'ขอแสงสว่างขึ้น' });
  assert.equal(back.body.item.status, 'fix');
  assert.equal(back.body.item.reviewNote, 'ขอแสงสว่างขึ้น');
  const stale = state.version;
  mailFails = true;
  const again = await call('PUT', `/submissions/${state.id}`, 'friend', { ...album(state.img), imagePrompt: 'แสงสว่าง ' + album(state.img).imagePrompt, version: back.body.item.version, submit: true });
  mailFails = false;
  assert.equal(again.status, 200, 'อีเมลส่งไม่ได้ งานที่ส่งต้องไม่หาย');
  assert.equal(again.body.item.status, 'wait');
  assert.equal(again.body.notified, false);
  assert.equal((await call('POST', `/submissions/${state.id}/approve`, 'owner', { version: stale })).status, 409);
  state.version = again.body.item.version;
});

test('อนุมัติ: เข้าคลังและลูกค้า Thaimart รุ่นใหม่เห็น · ช่องที่เว้นว่างใช้ค่ามาตรฐาน · กดซ้ำไม่เกิดรายการซ้ำ', async () => {
  const ok = await call('POST', `/submissions/${state.id}/approve`, 'owner', { version: state.version });
  assert.equal(ok.status, 200, JSON.stringify(ok.body));
  assert.equal(ok.body.item.status, 'live');
  state.templateId = ok.body.item.templateId;
  const again = await call('POST', `/submissions/${state.id}/approve`, 'owner', { version: state.version });
  assert.equal(again.body.item.templateId, state.templateId);
  assert.equal((await sb.db.query(`SELECT COUNT(*)::int AS n FROM template_center_templates`)).rows[0].n, 1);
  const deps = { offPrograms: () => [] };
  const fresh = (await buildCatalog(sb.db, deps, THAIMART, 2)).body as any;
  const item = fresh.items.find((x: any) => x.id === state.templateId);
  assert.ok(item, 'โปรแกรมรุ่นใหม่ได้แบบนี้');
  assert.equal(item.payload.photoFormat, 'album');
  assert.deepEqual(item.payload.albumScenes, ['ภาพใกล้ เห็นพื้นผิวสินค้า', DEFAULT_SCENES[1], 'ภาพกว้างทั้งโต๊ะ']);
  assert.equal(item.payload.captionGuide, DEFAULT_CAPTION);
  const old = (await buildCatalog(sb.db, deps, THAIMART, 1)).body as any;
  assert.equal(old.items.some((x: any) => x.id === state.templateId), false, 'รุ่นเก่าไม่เห็นแบบชุด 4 ภาพ');
  const list = (await call('GET', '/', 'friend')).body;
  assert.equal(list.submissions.length, 0);
  assert.deepEqual(list.templates.map((t: any) => [t.templateId, t.kind, t.mine]), [[state.templateId, 'album', true]]);
  assert.equal((await call('GET', `/images/${list.templates[0].previewAssetId}`, 'other')).status, 200, 'แบบที่ลูกค้าเห็นแล้ว ทีมเปิดดูได้');
});

test('ภาพเดี่ยว: ส่งจากเจ้าของไม่ต้องแจ้งตัวเอง · ฉากชุด 4 ภาพไม่ติดไป', async () => {
  const up = await uploadAs('owner', IMAGE2);
  const before = mails.length;
  const sent = await call('POST', '/submissions', 'owner', { ...album(up.body), kind: 'single', name: 'มุมกาแฟ', submit: true });
  assert.equal(sent.body.notified, false);
  assert.equal(mails.length, before);
  const ok = await call('POST', `/submissions/${sent.body.item.id}/approve`, 'owner', { version: sent.body.item.version });
  const item = ((await buildCatalog(sb.db, { offPrograms: () => [] }, THAIMART, 1)).body as any).items.find((x: any) => x.id === ok.body.item.templateId);
  assert.ok(item, 'ภาพเดี่ยวรุ่นเก่าก็เห็น');
  assert.equal(item.payload.albumScenes, undefined);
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
