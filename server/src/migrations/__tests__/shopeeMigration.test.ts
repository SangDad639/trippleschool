// Migrations 092 and 093 through the real runner and the real base schema of db.ts, on an in-memory PostgreSQL (PGlite).
// pg.Pool is replaced before db.ts and runner.ts load, and DATABASE_URL is a dead address: nothing else can be reached.
// Run: npx tsx --test src/migrations/__tests__/shopeeMigration.test.ts
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';
import pgDriver from 'pg';
import { PRICING } from '../../config/pricing.js';
import { PGlite } from '@electric-sql/pglite';

process.env.DATABASE_URL = 'postgres://nobody:nobody@127.0.0.1:1/none';

const MIGRATIONS = join(dirname(fileURLToPath(import.meta.url)), '..');
const NAME = '092_shopee_affiliate_feedback';
const FILES = readdirSync(join(MIGRATIONS, 'sql')).filter((f) => f.endsWith('.sql')).sort();
/** Waits in launch/ and moves to sql/ on launch day, maybe under a later number. */
const isLaunch = (f: string) => f.endsWith('_shopee_affiliate_launch.sql');
const file = (...path: string[]) => readFileSync(join(MIGRATIONS, ...path), 'utf-8');
const rollback = (kind: 'down' | 'restore') => readFileSync(join(MIGRATIONS, 'rollback', `${NAME}.${kind}.sql`), 'utf-8');

// What production already had before the numbered migrations and db.ts do not create.
const LEGACY = `
CREATE TABLE users (id SERIAL PRIMARY KEY, email VARCHAR(255) UNIQUE NOT NULL, password_hash VARCHAR(255) NOT NULL,
  credits INTEGER DEFAULT 100, is_admin BOOLEAN DEFAULT false, join_date TIMESTAMP DEFAULT NOW(), commission_percent NUMERIC(5,2));
CREATE TABLE system_settings (id SERIAL PRIMARY KEY, setting_key VARCHAR(255) UNIQUE NOT NULL, setting_value TEXT);
CREATE TABLE affiliate_settings (id INTEGER PRIMARY KEY DEFAULT 1, announcement TEXT, tier1_percent NUMERIC(10,2),
  tier2_percent NUMERIC(10,2), updated_at TIMESTAMP DEFAULT NOW());
CREATE TABLE credit_transactions (id SERIAL PRIMARY KEY, user_id INTEGER, amount NUMERIC, type VARCHAR(50),
  reference_type VARCHAR(50), reference_id VARCHAR(255), created_at TIMESTAMP DEFAULT NOW());`;

let pg: PGlite;
let runMigrations: () => Promise<void>;
let comingSoon: readonly string[] = [];
let running = 0;
const realPool = pgDriver.Pool;

class PglitePool {
  on() { return this; }
  async query(text: string, values?: unknown[]) {
    running++;
    try {
      // Like pg: only a statement without values may hold several commands.
      return values ? await pg.query(text, values) : (await pg.exec(text)).at(-1);
    } finally { running--; }
  }
  async connect() { return { query: this.query, release() {} }; }
  async end() {}
}

/** db.ts builds its tables from import-time queries nobody awaits: wait until none has run for a while. */
async function baseSchemaReady() {
  for (let quiet = 0; quiet < 20; quiet = running ? 0 : quiet + 1) await new Promise((r) => setTimeout(r, 10));
}

before(async () => {
  pg = new PGlite();
  await pg.exec(LEGACY);
  Object.assign(pgDriver, { Pool: PglitePool });
  await import('../../db.js');
  await baseSchemaReady();
  ({ runMigrations } = await import('../runner.js'));
  ({ COMING_SOON_PROGRAMS: comingSoon } = await import('../../services/mvstudioAccess.js'));
});

after(async () => {
  Object.assign(pgDriver, { Pool: realPool });
  await pg?.close();
});

const names = async () => (await pg.query<{ name: string }>('SELECT name FROM _migrations ORDER BY name')).rows.map((r) => r.name);
const products = async (table = 'mvstudio_feedback') =>
  (await pg.query<{ product: string }>(`SELECT product FROM ${table} ORDER BY id`)).rows.map((r) => r.product);
const report = (product: string, title = product) => pg.query(
  `INSERT INTO mvstudio_feedback (kind, title, report, product, status, fixed_version) VALUES ('bug', $1, $2, $3, 'fixed', '0.2.0')`,
  [title, JSON.stringify({ app: { agent: title } }), product]);
const shopeeProduct = async () => (await pg.query(
  `SELECT content_type, price::int AS price, discount_price, is_free, is_active, auto_approve_slip FROM courses WHERE slug = 'shopee-affiliate-auto'`)).rows[0];
const DRAFT = { content_type: 'program', price: 990, discount_price: null, is_free: false, is_active: false, auto_approve_slip: true };
const schema = async () => (await pg.query(
  `SELECT c.character_maximum_length AS size, c.is_nullable, c.column_default AS def, pg_get_constraintdef(k.oid) AS rule
     FROM information_schema.columns c, pg_constraint k
    WHERE c.table_name = 'mvstudio_feedback' AND c.column_name = 'product' AND k.conname = 'mvstudio_feedback_product_check'`)).rows;

test('apply all: every numbered migration runs in order on the base schema, nothing from rollback/', async () => {
  await runMigrations();
  assert.deepEqual(await names(), FILES.map((f) => f.replace(/\.sql$/, '')).sort());
  assert.ok(FILES.includes(`${NAME}.sql`));
  const seeded = await pg.query<{ slug: 'monthly' | 'yearly'; amount: number }>(
    "SELECT slug, subtotal::int AS amount FROM subscription_plans WHERE slug IN ('monthly', 'yearly')",
  );
  assert.equal(seeded.rows.length, 2);
  for (const { slug, amount } of seeded.rows) assert.equal(amount, PRICING[slug].subtotal);
  assert.equal(FILES.some((f) => /down|restore|rollback/.test(f)), false, 'a rollback file in sql/ would run at the next boot');
  const [product] = await schema() as { size: number; is_nullable: string; def: string; rule: string }[];
  assert.deepEqual([product.size, product.is_nullable], [32, 'NO']);
  assert.match(product.def, /'mvstudio'/, 'the default stays, so an older client without product still lands with MV Studio');
  assert.match(product.rule, /shopee-affiliate-auto/);
  assert.deepEqual(await shopeeProduct(), DRAFT, 'priced like Thaimart, not on sale');
});

test('apply twice: the runner has nothing left, and 092 itself is repeatable without touching rows', async () => {
  for (const product of ['mvstudio', 'vdo-eng-post', 'shopee-affiliate-auto']) await report(product);
  const before = [await schema(), (await pg.query('SELECT * FROM mvstudio_feedback ORDER BY id')).rows];
  await runMigrations();
  assert.equal((await names()).length, FILES.length);
  const sql = readFileSync(join(MIGRATIONS, 'sql', `${NAME}.sql`), 'utf-8');
  await pg.exec(sql);
  await pg.exec(sql);
  assert.deepEqual([await schema(), (await pg.query('SELECT * FROM mvstudio_feedback ORDER BY id')).rows], before);
  await assert.rejects(report('other'), /product_check/);
});

test('rollback: the 084 schema is back, the other programs\' reports are untouched, Shopee\'s are archived; repeatable', async () => {
  const others = `SELECT * FROM mvstudio_feedback WHERE product <> 'shopee-affiliate-auto' ORDER BY id`;
  const kept = (await pg.query(others)).rows;
  for (let round = 1; round <= 2; round++) {
    await pg.exec(rollback('down'));
    const [product] = await schema() as { size: number; rule: string }[];
    assert.equal(product.size, 16, `round ${round}`);
    assert.doesNotMatch(product.rule, /shopee/);
    assert.deepEqual((await pg.query(others)).rows, kept);
    assert.deepEqual(await products(), ['mvstudio', 'vdo-eng-post']);
    assert.deepEqual(await products('mvstudio_feedback_092_archive'), ['shopee-affiliate-auto']);
    assert.equal((await names()).includes(NAME), false);
  }
  await assert.rejects(report('shopee-affiliate-auto'));
  await report('vdo-eng-post', 'written by the code before 092');
});

test('forward again after a rollback: only 092 is pending, and restore puts the archived reports back once', async () => {
  await runMigrations();
  assert.equal((await names()).length, FILES.length);
  for (let round = 1; round <= 2; round++) {
    await pg.exec(rollback('restore'));
    assert.deepEqual(await products(), ['mvstudio', 'vdo-eng-post', 'shopee-affiliate-auto', 'vdo-eng-post'], `round ${round}`);
  }
  const row = (await pg.query(`SELECT id, title, status, fixed_version FROM mvstudio_feedback WHERE product = 'shopee-affiliate-auto'`)).rows[0];
  assert.deepEqual(row, { id: 3, title: 'shopee-affiliate-auto', status: 'fixed', fixed_version: '0.2.0' });

  // Rolled back once more after the report moved on: the archive holds its latest state, once.
  await pg.query(`UPDATE mvstudio_feedback SET status = 'released' WHERE id = 3`);
  await pg.exec(rollback('down'));
  assert.deepEqual((await pg.query('SELECT id, status FROM mvstudio_feedback_092_archive')).rows, [{ id: 3, status: 'released' }]);
});

test('product 093: the same price and slip rule as Thaimart, and a second run keeps what the owner changed', async () => {
  const thaimart = (await pg.query(`SELECT price::int AS price, discount_price, is_free, auto_approve_slip FROM courses WHERE slug = 'affiliate-link-post'`)).rows[0];
  const { price, discount_price, is_free, auto_approve_slip } = DRAFT;
  assert.deepEqual(thaimart, { price, discount_price, is_free, auto_approve_slip });
  await pg.query(`UPDATE courses SET price = 1290 WHERE slug = 'shopee-affiliate-auto'`);
  await pg.exec(file('sql', '093_shopee_affiliate_program.sql'));
  assert.equal((await shopeeProduct() as typeof DRAFT).price, 1290);
});

test('launch file: never runs before launch day, opens only the 990 baht draft, repeatable', async () => {
  const launched = FILES.find(isLaunch);
  // One way only: after an emergency stop the slug is back on the list while the file stays in sql/.
  assert.ok(launched || comingSoon.includes('shopee-affiliate-auto'), 'off the COMING_SOON_PROGRAMS list, but the launch file never runs');
  const launch = launched ? file('sql', launched) : file('launch', readdirSync(join(MIGRATIONS, 'launch')).find(isLaunch)!);
  await pg.exec(launch);
  assert.equal((await shopeeProduct() as typeof DRAFT).is_active, false, 'a price nobody confirmed is not put on sale');
  await pg.query(`UPDATE courses SET price = 990 WHERE slug = 'shopee-affiliate-auto'`);
  for (let round = 1; round <= 2; round++) {
    await pg.exec(launch);
    assert.deepEqual(await shopeeProduct(), { ...DRAFT, is_active: true }, `round ${round}`);
  }
});

test('rollback 093: a product on sale or already bought stays, an unsold draft goes and comes back with the next boot', async () => {
  const down = file('rollback', '093_shopee_affiliate_program.down.sql');
  await pg.exec(down);
  assert.ok(await shopeeProduct(), 'on sale');
  await pg.query(`UPDATE courses SET is_active = false WHERE slug = 'shopee-affiliate-auto'`);
  await pg.query(`INSERT INTO users (email, password_hash) VALUES ('buyer@test.local', 'x')`);
  await pg.query(`INSERT INTO course_enrollments (user_id, course_id, status) SELECT u.id, c.id, 'approved' FROM users u, courses c
    WHERE u.email = 'buyer@test.local' AND c.slug = 'shopee-affiliate-auto'`);
  await pg.exec(down);
  assert.ok(await shopeeProduct(), 'bought');
  await pg.query('DELETE FROM course_enrollments');
  for (let round = 1; round <= 2; round++) {
    await pg.exec(down);
    assert.equal(await shopeeProduct(), undefined, `round ${round}`);
  }
  await runMigrations();
  assert.deepEqual(await shopeeProduct(), DRAFT);
});
