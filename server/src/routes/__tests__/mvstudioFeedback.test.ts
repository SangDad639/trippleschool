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

interface Row { id: number; status: string; title: string; product: string; fixed_version?: string | null; image_keys?: string[] }

function setup() {
  const rows: Row[] = [];
  const objects = new Map<string, Buffer>();
  const mails: Mail[] = [];
  let live: Record<string, { latest: string }> | undefined;
  const programLive = new Map<string, { latest: string; key: string }>();
  const db = {
    async query(sql: string, params: unknown[] = []) {
      if (sql.startsWith('INSERT INTO mvstudio_feedback')) {
        const row = { id: rows.length + 1, status: 'new', title: String(params[3]), product: String(params[6]) };
        rows.push(row);
        return { rows: [{ id: row.id }] };
      }
      if (sql.startsWith('UPDATE mvstudio_feedback SET image_keys')) {
        rows.find((r) => r.id === params[0])!.image_keys = params[1] as string[];
        return { rows: [] };
      }
      if (sql.startsWith('UPDATE mvstudio_feedback SET notified_at')) return { rows: [] };
      if (sql.startsWith('SELECT manifest FROM program_live_release')) {
        const m = programLive.get(String(params[0]));
        return { rows: m ? [{ manifest: m }] : [] };
      }
      if (sql.includes('INSERT INTO program_live_release')) {
        const m = JSON.parse(String(params[1]));
        const current = programLive.get(String(params[3]));
        if (current && current.latest >= m.latest) return { rows: [] };
        programLive.set(String(params[3]), m);
        rows.filter((r) => r.status === 'fixed' && r.fixed_version === params[2] && r.product === params[3])
          .forEach((r) => { r.status = 'released'; });
        return { rows: [{ app: params[3] }] };
      }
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
        rows.filter((r) => r.status === 'fixed' && r.fixed_version === params[2] && r.product === 'mvstudio').forEach((r) => { r.status = 'released'; });
        return { rows: [{ singleton: true }] };
      }
      if (sql.includes('FROM mvstudio_feedback WHERE status = $1')) {
        return { rows: rows.filter((r) => r.status === params[0] && (params[1] === 'all' || r.product === params[1]))
          .map((r) => ({ ...r, report: {} })) };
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
  return { h, rows, objects, mails, live: () => live, motionLive: () => programLive.get('vdo-eng-post'),
    thaimartLive: () => programLive.get('affiliate-link-post') };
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

const motionId = '70456789-a001-40ac-80ab-bbbbbbbbbbbb';

test('Auto Motion Post reports are tagged, stored under their own prefix and mailed as [Auto Motion Post]', async () => {
  const { h, rows, objects, mails } = setup();
  const out = res();
  await h.create({ body: { requestId: motionId, product: 'vdo-eng-post', kind: 'bug', title: 'โพสต์ไม่ขึ้น',
    app: { version: '0.3.7', agent: 'Auto Motion Post / Codex' }, images: [{ type: 'image/png', data: PNG }] } } as never, out.api);
  assert.equal(out.r.code, 200);
  assert.equal(rows[0].product, 'vdo-eng-post');
  assert.ok(objects.has('vdo-eng-post/feedback/1/1.png'));
  assert.equal(mails[0].subject, '[Auto Motion Post] 🐞 แจ้งปัญหา #1: โพสต์ไม่ขึ้น');
  assert.ok(mails[0].html.includes('Auto Motion Post 0.3.7'));
  assert.ok(!mails[0].html.includes('/mv-studio-fixes'));
  assert.equal(mails[0].deliveryKey, `vdo-eng-post-feedback-1-${motionId}`);
});

test('Auto Motion Post 0.3.6 (no product field) is recognised by its agent; unknown products are refused', async () => {
  const { h, rows, mails } = setup();
  await h.create({ body: { requestId: motionId, kind: 'idea', title: '[Auto Motion Post] x', app: { agent: 'Auto Motion Post / Codex' } } } as never, res().api);
  assert.equal(rows[0].product, 'vdo-eng-post');
  assert.equal(mails[0].subject, '[Auto Motion Post] 💡 ความคิดเห็น #1: x');
  await h.create({ body: { requestId, kind: 'idea', title: 'mv' } } as never, res().api);
  assert.equal(rows[1].product, 'mvstudio');
  assert.match(mails[1].subject, /^\[MV Studio\]/);
  const bad = res();
  await h.create({ body: { requestId, product: 'other', kind: 'bug', title: 'x' } } as never, bad.api);
  assert.equal(bad.r.code, 400);
  assert.equal(rows.length, 2);
});

test('queue stays MV-only by default (for /mv-studio-fixes); ?product= picks one, all shows both', async () => {
  const { h, rows } = setup();
  await h.create({ body: { requestId, kind: 'bug', title: 'mv' } } as never, res().api);
  await h.create({ body: { requestId: motionId, product: 'vdo-eng-post', kind: 'bug', title: 'motion' } } as never, res().api);
  rows.forEach((r) => { r.status = 'approved'; });
  const titles = async (query: Record<string, string>) => {
    const out = res();
    await h.queue({ headers: { 'x-feedback-key': ADMIN }, query } as never, out.api);
    return (out.r.body as Row[]).map((r) => r.title);
  };
  assert.deepEqual(await titles({}), ['mv']);
  assert.deepEqual(await titles({ product: 'vdo-eng-post' }), ['motion']);
  assert.deepEqual(await titles({ product: 'all' }), ['mv', 'motion']);
});

async function motionFixture(version = '0.3.7') {
  const ctx = setup();
  const { h, rows, objects, mails } = ctx;
  await h.create({ body: { requestId, kind: 'bug', title: 'mv' } } as never, res().api);
  await h.create({ body: { requestId: motionId, product: 'vdo-eng-post', kind: 'bug', title: 'motion' } } as never, res().api);
  rows.forEach((r) => Object.assign(r, { status: 'fixed', fixed_version: version }));
  const sha256 = 'b'.repeat(64);
  const key = `vdo-eng-post/${version}/${sha256}/vdo-eng-post-${version}.zip`;
  objects.set(key, Buffer.from('zipzip'));
  objects.set('vdo-eng-post/staging/manifest.json', Buffer.from(JSON.stringify({ latest: version, key, sha256, size: 6 })));
  const out = res();
  await h.releaseRequest({ headers: { 'x-feedback-key': ADMIN }, body: { version, product: 'vdo-eng-post' } } as never, out.api);
  assert.equal(out.r.code, 200);
  const mail = mails.at(-1)!;
  assert.equal(mail.subject, `[Auto Motion Post] แก้แล้ว · พร้อมปล่อยรุ่น ${version}`);
  const url = new URL(mail.html.match(/href="([^"]+)"/)![1].replaceAll('&amp;', '&'));
  return { ...ctx, body: Object.fromEntries(url.searchParams), key };
}

test('Auto Motion Post release: confirm page, then one manifest goes live and only its own tickets close', async () => {
  const { h, body, rows, live, motionLive, key } = await motionFixture();
  assert.equal(body.p, 'vdo-eng-post');
  const pg = res();
  await h.releasePage({ query: body } as never, pg.api);
  assert.match(String(pg.r.body), /Auto Motion Post 0\.3\.7/);
  assert.match(String(pg.r.body), /name="p" value="vdo-eng-post"/);
  assert.equal(motionLive(), undefined);
  for (const expected of [200, 409]) {
    const out = res();
    await h.release({ body } as never, out.api);
    assert.equal(out.r.code, expected);
  }
  assert.equal(motionLive()?.key, key);
  assert.equal(live(), undefined);
  assert.deepEqual(rows.map((r) => [r.product, r.status]), [['mvstudio', 'fixed'], ['vdo-eng-post', 'released']]);
});

test('Auto Motion Post release refuses a link moved to another product, changed bytes, or an older version', async () => {
  const moved = await motionFixture();
  const a = res();
  await moved.h.release({ body: { ...moved.body, p: 'mvstudio' } } as never, a.api);
  assert.equal(a.r.code, 403);
  const b = res();
  await moved.h.release({ body: { ...moved.body, p: undefined } } as never, b.api);
  assert.equal(b.r.code, 403);

  const changed = await motionFixture();
  const m = changed.objects.get('vdo-eng-post/staging/manifest.json')!;
  changed.objects.set('vdo-eng-post/staging/manifest.json', Buffer.from(m.toString() + ' '));
  const c = res();
  await changed.h.release({ body: changed.body } as never, c.api);
  assert.equal(c.r.code, 409);
  assert.equal(changed.motionLive(), undefined);

  const old = await motionFixture('0.3.7');
  await old.h.release({ body: old.body } as never, res().api);
  const older = res();
  const sha256 = 'c'.repeat(64);
  const key = `vdo-eng-post/0.3.6/${sha256}/vdo-eng-post-0.3.6.zip`;
  old.objects.set(key, Buffer.from('z'));
  old.objects.set('vdo-eng-post/staging/manifest.json', Buffer.from(JSON.stringify({ latest: '0.3.6', key, sha256, size: 1 })));
  await old.h.releaseRequest({ headers: { 'x-feedback-key': ADMIN }, body: { version: '0.3.6', product: 'vdo-eng-post' } } as never, older.api);
  assert.equal(older.r.code, 409);
});

test('mine: no ?product= lists every report of the account (Auto Motion Post 0.3.6); ?product= narrows it', async () => {
  const seen: unknown[][] = [];
  const db = { async query(_sql: string, params: unknown[] = []) { seen.push(params); return { rows: [] }; } };
  const h = mvstudioFeedbackHandlers(db as never, {} as never);
  await h.mine({ userId: 3, query: {} } as never, res().api);
  await h.mine({ userId: 3, query: { product: 'vdo-eng-post' } } as never, res().api);
  const bad = res();
  await h.mine({ userId: 3, query: { product: 'x' } } as never, bad.api);
  assert.deepEqual(seen, [[3, 'all'], [3, 'vdo-eng-post']]);
  assert.equal(bad.r.code, 400);
});

test('Thaimart release: staged build goes live on its own feed after the email confirm, never Auto Motion Post\'s', async () => {
  const ctx = setup();
  const { h, objects, mails } = ctx;
  const version = '0.1.5';
  const sha256 = 'd'.repeat(64);
  const key = `affiliate-link-post/${version}/${sha256}/affiliate-link-post-${version}.zip`;
  objects.set(key, Buffer.from('zipzipzip'));
  objects.set('affiliate-link-post/staging/manifest.json', Buffer.from(JSON.stringify({ latest: version, key, sha256, size: 9 })));
  const ask = res();
  await h.releaseRequest({ headers: { 'x-feedback-key': ADMIN }, body: { version, product: 'affiliate-link-post' } } as never, ask.api);
  assert.equal(ask.r.code, 200);
  assert.equal(mails.at(-1)!.subject, `[Thaimart Affiliate Auto] แก้แล้ว · พร้อมปล่อยรุ่น ${version}`);
  const url = new URL(mails.at(-1)!.html.match(/href="([^"]+)"/)![1].replaceAll('&amp;', '&'));
  const body = Object.fromEntries(url.searchParams);
  assert.equal(body.p, 'affiliate-link-post');
  const pg = res();
  await h.releasePage({ query: body } as never, pg.api);
  assert.match(String(pg.r.body), /Thaimart Affiliate Auto 0\.1\.5/);
  const moved = res();
  await h.release({ body: { ...body, p: 'vdo-eng-post' } } as never, moved.api);
  assert.equal(moved.r.code, 403);
  for (const expected of [200, 409]) {
    const out = res();
    await h.release({ body } as never, out.api);
    assert.equal(out.r.code, expected);
  }
  assert.equal(ctx.thaimartLive()?.key, key);
  assert.equal(ctx.motionLive(), undefined);
  // A wrong zip name (another program's) is never staged.
  objects.set('affiliate-link-post/staging/manifest.json', Buffer.from(JSON.stringify({
    latest: '0.1.6', key: `vdo-eng-post/0.1.6/${sha256}/vdo-eng-post-0.1.6.zip`, sha256, size: 9 })));
  const bad = res();
  await h.releaseRequest({ headers: { 'x-feedback-key': ADMIN }, body: { version: '0.1.6', product: 'affiliate-link-post' } } as never, bad.api);
  assert.equal(bad.r.code, 409);
  // Thaimart has releases only: feedback tickets still refuse it.
  const ticket = res();
  await h.create({ body: { requestId, product: 'affiliate-link-post', kind: 'bug', title: 'x' } } as never, ticket.api);
  assert.equal(ticket.r.code, 400);
});
