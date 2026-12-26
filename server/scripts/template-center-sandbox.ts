/**
 * ระบบทดสอบในเครื่องของคลัง Template กลาง — ใช้ route/service จริง + migration 089 จริง บนฐานข้อมูลแยก (PGlite)
 * และที่เก็บไฟล์ในโฟลเดอร์ · ไม่อ่าน server/.env และไม่แตะฐานข้อมูล/S3 ของ production
 *
 *   npx tsx scripts/template-center-sandbox.ts --dir <โฟลเดอร์> [--port 8790] [--device <64 hex>]
 *
 * บัญชีทดสอบ (สร้างครั้งแรก): owner@sandbox.local (แอดมิน เผยแพร่ได้) · editor@sandbox.local (แอดมิน ร่างได้อย่างเดียว)
 * customer@sandbox.local (ลูกค้า: มีสิทธิ์ Thaimart + Shopee Auto และได้สิทธิ์อ่านคลัง Ads)
 * รหัสผ่านและ token ทดสอบเขียนไว้ที่ <dir>/sandbox.json — ใช้ได้เฉพาะระบบนี้ (secret แยก)
 */
import { mkdirSync, writeFileSync, existsSync, readFileSync } from 'fs';
import { join, resolve } from 'path';
import { randomBytes } from 'crypto';

const arg = (name: string, fallback?: string) => {
  const i = process.argv.indexOf(`--${name}`);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const dir = resolve(arg('dir', join(process.cwd(), '.template-center-sandbox'))!);
mkdirSync(dir, { recursive: true });
const secretFile = join(dir, 'jwt-secret.txt');
if (!existsSync(secretFile)) writeFileSync(secretFile, 'sandbox-' + randomBytes(24).toString('hex'));
process.env.JWT_SECRET = readFileSync(secretFile, 'utf-8').trim();
process.env.DATABASE_URL = 'postgres://sandbox-never-connects@127.0.0.1:1/none';

const express = (await import('express')).default;
const bcrypt = (await import('bcryptjs')).default;
const jwt = (await import('jsonwebtoken')).default;
const { sandboxDb } = await import('../src/services/templateCatalog/__tests__/harness.js');
const { templateCatalogRouters } = await import('../src/routes/templateCatalog.js');
const { diskBlobStore, ffmpegPreview } = await import('../src/services/templateCatalog/assets.js');
const { parseOffPrograms } = await import('../src/services/templateCatalog/catalog.js');

const port = Number(arg('port', '8790'));
const device = arg('device', 'e2e0'.repeat(16))!;
if (!/^[a-f0-9]{64}$/.test(device)) throw new Error('--device ต้องเป็นเลขฐานสิบหก 64 ตัว');

const sb = await sandboxDb(join(dir, 'db'));
const PASSWORDS = { owner: 'sandbox-owner-pass', editor: 'sandbox-editor-pass', customer: 'sandbox-customer-pass' };
const ids = {
  owner: await sb.addUser('owner@sandbox.local', { admin: true, passwordHash: bcrypt.hashSync(PASSWORDS.owner, 8) }),
  editor: await sb.addUser('editor@sandbox.local', { admin: true, passwordHash: bcrypt.hashSync(PASSWORDS.editor, 8) }),
  customer: await sb.addUser('customer@sandbox.local', { passwordHash: bcrypt.hashSync(PASSWORDS.customer, 8) }),
};
for (const app of ['affiliate-link-post', 'shopee-affiliate-auto', 'mvstudio']) await sb.bindDevice(ids.customer, app, device);
await sb.db.query(
  `INSERT INTO template_center_read_grants (user_id, program, granted_by) VALUES ($1, 'shopee-to-facebook-ads-affiliate', $2) ON CONFLICT DO NOTHING`,
  [ids.customer, ids.owner]);

const app = express();
app.use(express.json());
// แทน /api/auth/login ของจริงเฉพาะในระบบทดสอบ (claims ชุดเดียวกับ routes/auth.ts)
app.post('/api/auth/login', async (req, res) => {
  const r = await sb.db.query('SELECT id, email, password_hash, is_admin, is_super_admin FROM users WHERE email = $1', [req.body?.email]);
  const u = r.rows[0];
  if (!u?.password_hash || !bcrypt.compareSync(String(req.body?.password ?? ''), u.password_hash)) {
    return res.status(401).json({ error: 'อีเมลหรือรหัสผ่านไม่ถูกต้อง' });
  }
  const token = jwt.sign({ userId: u.id, email: u.email, isAdmin: !!u.is_admin, isSuperAdmin: !!u.is_super_admin }, process.env.JWT_SECRET!, { expiresIn: '7d' });
  return res.json({ token, user: { id: u.id, email: u.email, isAdmin: !!u.is_admin } });
});
const routers = templateCatalogRouters({
  db: sb.db,
  store: diskBlobStore(join(dir, 'blobs')),
  transcode: ffmpegPreview,
  entitled: async (_db, user) => user.id === ids.customer,
  offPrograms: () => parseOffPrograms(process.env.TEMPLATE_CENTER_OFF_PROGRAMS),
  publishers: () => (process.env.TEMPLATE_CENTER_PUBLISHERS ?? 'owner@sandbox.local').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean),
});
app.use('/api/admin/template-center', routers.admin);
app.use('/api/template-center/v1', routers.catalog);
app.get('/health', (_req, res) => res.json({ ok: true }));

const desktop = (appKey: string) => jwt.sign(
  { userId: ids.customer, email: 'customer@sandbox.local', isAdmin: false, app: appKey }, process.env.JWT_SECRET!, { expiresIn: '7d' });

const server = app.listen(port, '127.0.0.1', () => {
  const info = {
    url: `http://127.0.0.1:${port}`,
    note: 'ระบบทดสอบในเครื่องเท่านั้น — token/รหัสผ่านในไฟล์นี้ใช้กับ production ไม่ได้',
    admins: { owner: { email: 'owner@sandbox.local', password: PASSWORDS.owner }, editor: { email: 'editor@sandbox.local', password: PASSWORDS.editor } },
    customer: {
      userId: ids.customer, deviceId: device,
      tokens: { 'affiliate-link-post': desktop('affiliate-link-post'), 'shopee-affiliate-auto': desktop('shopee-affiliate-auto'), 'shopee-to-facebook-ads-affiliate': desktop('mvstudio') },
    },
  };
  writeFileSync(join(dir, 'sandbox.json'), JSON.stringify(info, null, 2));
  process.stdout.write(`template-center sandbox ready ${info.url} (${dir})\n`);
});

const stop = async () => {
  server.close();
  await sb.close();
  process.exit(0);
};
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
