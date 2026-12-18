// Offline unit tests for routes/mvstudioFeedback.ts (DB ปลอม · S3 ปลอม · อีเมลปลอม)
// Run: npx tsx --test src/routes/__tests__/mvstudioFeedback.test.ts
import { test } from 'node:test';
import assert from 'node:assert/strict';
import type { Response } from 'express';

process.env.JWT_SECRET = 'test-secret';
process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';

const { mvstudioFeedbackHandlers, parseImages, sign, MAX_IMAGES } = await import('../mvstudioFeedback.js');
type Mail = import('../mvstudioFeedback.js').Mail;

const PNG = Buffer.concat([Buffer.from('89504e470d0a1a0a', 'hex'), Buffer.alloc(20)]).toString('base64');
const requestId = '70456789-a001-40ac-80ab-aaaaaaaaaaaa';
const SECRET = 'fb-secret';
const ADMIN = 'admin-key-0123456789';

interface Row { id: number; status: string; title: string; fixed_version?: string | null; image_keys?: string[] }

function setup() {
  const rows: Row[] = [];
  const objects = new Map<string, Buffer>();
  const mails: Mail[] = [];
  let live: Record<string, { latest: string }> | undefined;
  const db = {
    async query(sql: string, params: unknown[] = []) {
      if (sql.startsWith('INSERT INTO mvstudio_feedback')) {
        const row = { id: rows.length + 1, status: 'new', title: String(params[3]) };
        rows.push(row);
        return { rows: [{ id: row.id }] };
      }
      if (sql.startsWith('UPDATE mvstudio_feedback SET image_keys')) {
        rows.find((r) => r.id === params[0])!.image_keys = params[1] as string[];
        return { rows: [] };
      }
      if (sql.startsWith('UPDATE mvstudio_feedback SET notified_at')) return { rows: [] };
      if (sql.startsWith('SELECT manifests')) return { rows: live ? [{ manifests: live }] : [] };
      if (sql.startsWith('SELECT id, kind, title, fix_notes')) return { rows: [] };
      if (sql.startsWith('SELECT title, status')) return { rows: rows.filter((r) => r.id === params[0]) };
      if (sql.includes("SET status = $2, decided_at")) {
        const r = rows.find((x) => x.id === params[0] && x.status === 'new');
        if (r) r.status = String(params[1]);
        return { rows: r ? [{ id: r.id }] : [] };
      }
      if (sql.includes("SET status = 'released'")) {
        live = JSON.parse(String(params[1]));
        rows.filter((r) => r.status === 'fixed' && r.fixed_version === params[2]).forEach((r) => { r.status = 'released'; });
        return { rows: [{ singleton: true }] };
      }
      if (sql.includes('FROM mvstudio_feedback WHERE status = $1')) {
        return { rows: rows.filter((r) => r.status === params[0]).map((r) => ({ ...r, report: {} })) };
      }
      throw new Error(`unexpected sql: ${sql}`);
    },
  };
  const h = mvstudioFeedbackHandlers(db as never, {
    putObject: async (buf, key) => { objects.set(key, buf); },
    fileSize: async (key) => objects.get(key)?.length ?? null,
    readObject: async (key) => objects.get(key) ?? null,
    signUrl: async (key) => `https://signed/${key}`,
    sendMail: async (m) => { mails.push(m); },
    config: () => ({ to: 'owner@example.com', publicApi: 'https://api.test', secret: SECRET, adminKey: ADMIN }),
  });
  return { h, rows, objects, mails, live: () => live };
}

function res() {
  const r = { code: 200, body: undefined as unknown, headers: {} as Record<string, string> };
  const api = {
    status(c: number) { r.code = c; return api; },
    json(b: unknown) { r.body = b; return api; },
    send(b: unknown) { r.body = b; return api; },
    set(k: string, v: string) { r.headers[k] = v; return api; },
  };
  return { r, api: api as unknown as Response };
}

test('parseImages: accepts real png, rejects >5, wrong type, and lying magic bytes', () => {
  assert.equal((parseImages([{ type: 'image/png', data: PNG }]) as unknown[]).length, 1);
  assert.match(String(parseImages(Array(MAX_IMAGES + 1).fill({ type: 'image/png', data: PNG }))), /ไม่เกิน 5/);
  assert.equal(typeof parseImages([{ type: 'application/pdf', data: PNG }]), 'string');
  assert.equal(typeof parseImages([{ type: 'image/jpeg', data: PNG }]), 'string');
  assert.deepEqual(parseImages(undefined), []);
});

test('create stores the report, uploads images, emails escaped HTML with signed approve/reject links', async () => {
  const { h, rows, objects, mails } = setup();
  const { r, api } = res();
  await h.create({
    body: { requestId, kind: 'bug', title: 'ปุ่ม <b>ค้าง</b>', userMessage: '<script>x</script>', images: [{ type: 'image/png', data: PNG }] },
    userId: 7, userEmail: 'c@example.com',
  } as never, api);
  assert.equal(r.code, 200);
  assert.deepEqual(r.body, { id: 1 });
  assert.deepEqual(rows[0].image_keys, ['mvstudio/feedback/1/1.png']);
  assert.ok(objects.has('mvstudio/feedback/1/1.png'));
  assert.equal(mails.length, 1);
  assert.equal(mails[0].to, 'owner@example.com');
  assert.ok(!mails[0].html.includes('<script>'));
  assert.ok(mails[0].html.includes('&lt;b&gt;ค้าง'));
  assert.ok(mails[0].html.includes(`a=approve&amp;t=${sign(SECRET, 'decide:1:approve')}`));
  assert.equal(mails[0].attachments?.length, 1);
});

test('create rejects missing title and bad images', async () => {
  const { h } = setup();
  const a = res();
  await h.create({ body: { kind: 'bug' } } as never, a.api);
  assert.equal(a.r.code, 400);
  const b = res();
  await h.create({ body: { kind: 'idea', title: 'x', images: [{ type: 'image/png', data: 'AAAA' }] } } as never, b.api);
  assert.equal(b.r.code, 400);
});

test('create removes the row when an image upload fails (no orphan duplicate on retry)', async () => {
  const deleted: unknown[] = [];
  const db = {
    async query(sql: string, params: unknown[] = []) {
      if (sql.startsWith('INSERT')) return { rows: [{ id: 9 }] };
      if (sql.startsWith('DELETE')) { deleted.push(params[0]); return { rows: [] }; }
      return { rows: [] };
    },
  };
  const h = mvstudioFeedbackHandlers(db as never, {
    putObject: async () => { throw new Error('s3 down'); },
    readObject: async () => null,
    fileSize: async () => null,
    signUrl: async () => '',
    sendMail: async () => {},
    config: () => ({ to: 'o@x', publicApi: 'https://api.test', secret: SECRET, adminKey: ADMIN }),
  });
  const out = res();
  await h.create({ body: { requestId, kind: 'bug', title: 't', images: [{ type: 'image/png', data: PNG }] } } as never, out.api);
  assert.equal(out.r.code, 500);
  assert.deepEqual(deleted, [9]);
});

test('decide: bad signature is refused; a valid POST approves', async () => {
  const { h, rows } = setup();
  await h.create({ body: { requestId, kind: 'bug', title: 't' } } as never, res().api);
  const bad = res();
  await h.decide({ params: { id: '1' }, body: { a: 'approve', t: 'nope' } } as never, bad.api);
  assert.equal(bad.r.code, 403);
  assert.equal(rows[0].status, 'new');
  const ok = res();
  await h.decide({ params: { id: '1' }, body: { a: 'approve', t: sign(SECRET, 'decide:1:approve') } } as never, ok.api);
  assert.equal(rows[0].status, 'approved');
  // a reject signature cannot be reused to approve
  rows[0].status = 'new';
  await h.decide({ params: { id: '1' }, body: { a: 'approve', t: sign(SECRET, 'decide:1:reject') } } as never, res().api);
  assert.equal(rows[0].status, 'new');
});

test('decide GET only shows a confirm form (link scanners cannot approve)', async () => {
  const { h, rows } = setup();
  await h.create({ body: { requestId, kind: 'bug', title: 't' } } as never, res().api);
  const p = res();
  await h.decidePage({ params: { id: '1' }, query: { a: 'approve', t: sign(SECRET, 'decide:1:approve') } } as never, p.api);
  assert.match(String(p.r.body), /<form method="post">/);
  assert.equal(rows[0].status, 'new');
});

test('queue needs the admin key', async () => {
  const { h } = setup();
  const no = res();
  await h.queue({ headers: {}, query: {} } as never, no.api);
  assert.equal(no.r.code, 403);
  const yes = res();
  await h.queue({ headers: { 'x-feedback-key': ADMIN }, query: {} } as never, yes.api);
  assert.equal(yes.r.code, 200);
});

async function releaseFixture() {
  const ctx = setup();
  const { h, rows, objects, mails } = ctx;
  await h.create({ body: { requestId, kind: 'bug', title: 't' } } as never, res().api);
  Object.assign(rows[0], { status: 'fixed', fixed_version: '1.2.0' });
  for (const channel of ['app', 'pro']) {
    const sha256 = 'a'.repeat(64);
    const key = `mvstudio/${channel}/1.2.0/${sha256}/MV-Studio-${channel === 'pro' ? 'Pro-' : ''}1.2.0.zip`;
    objects.set(key, Buffer.from('zip'));
    objects.set(`mvstudio/${channel}/staging/manifest.json`, Buffer.from(JSON.stringify({
      latest: '1.2.0', key, sha256, size: 3, build_id: 'c'.repeat(32),
    })));
  }
  const out = res();
  await h.releaseRequest({ headers: { 'x-feedback-key': ADMIN }, body: { version: '1.2.0' } } as never, out.api);
  assert.equal(out.r.code, 200);
  const url = new URL(mails[1].html.match(/href="([^"]+)"/)![1].replaceAll('&amp;', '&'));
  const body = Object.fromEntries(url.searchParams);
  return { ...ctx, body };
}

test('release commits both manifests and refuses reuse', async () => {
  const { h, body, rows, live } = await releaseFixture();
  for (const expected of [200, 409]) {
    const out = res();
    await h.release({ body } as never, out.api);
    assert.equal(out.r.code, expected);
    assert.equal(live()?.app.latest, '1.2.0');
    assert.equal(live()?.pro.latest, '1.2.0');
    assert.equal(rows[0].status, 'released');
  }
});

for (const scenario of ['missing pro', 'changed bytes', 'different build', 'wrong version', 'expired', 'missing zip']) {
  test('no partial release: ' + scenario, async () => {
    const { h, body, rows, live, objects } = await releaseFixture();
    const key = 'mvstudio/pro/staging/manifest.json';
    const m = JSON.parse(objects.get(key)!.toString());
    if (scenario === 'missing pro') objects.delete(key);
    if (scenario === 'missing zip') objects.delete(m.key);
    if (scenario === 'changed bytes') objects.set(key, Buffer.from(JSON.stringify(m) + ' '));
    if (scenario === 'different build') objects.set(key, Buffer.from(JSON.stringify({ ...m, build_id: 'd'.repeat(32) })));
    if (scenario === 'wrong version') objects.set(key, Buffer.from(JSON.stringify({ ...m, latest: '1.3.0' })));
    if (scenario === 'expired') {
      body.e = '1000000000';
      body.t = sign(SECRET, `release:${body.v}:${body.d}:${body.e}`);
    }
    const out = res();
    await h.release({ body } as never, out.api);
    assert.equal(out.r.code, scenario === 'expired' ? 403 : 409);
    assert.equal(live(), undefined);
    assert.equal(rows[0].status, 'fixed');
  });
}

test('legacy client cannot submit an unscoped report or send its log to the team', async () => {
  const { h, rows, mails } = setup();
  const out = res();
  await h.create({ body: { kind: 'bug', title: 'old', log: 'legacy' } } as never, out.api);
  assert.equal(out.r.code, 426);
  assert.equal(rows.length, 0);
  assert.equal(mails.length, 0);
});
