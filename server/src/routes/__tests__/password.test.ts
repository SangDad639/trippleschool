// Offline unit tests for services/passwordChange.ts (POST /api/auth/password) — DB ปลอม ไม่ต่อ Postgres
// Run: npm run test:password   (tsx --test src/routes/__tests__/password.test.ts)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import bcrypt from 'bcryptjs';
import {
  PASSWORD_BCRYPT_COST,
  changeOwnPassword,
  newPasswordProblem,
  type PasswordDeps,
} from '../../services/passwordChange.js';

const OLD = 'old-pass-123';
const OLD_HASH = bcrypt.hashSync(OLD, 4);

function fakeDb(state: { exists?: boolean; hash: string | null; raceChanged?: boolean }) {
  const calls: Array<{ sql: string; params: unknown[] }> = [];
  const db = {
    async query(sql: string, params: unknown[] = []) {
      calls.push({ sql, params });
      if (/^SELECT password_hash FROM users/.test(sql)) {
        return { rows: state.exists === false ? [] : [{ password_hash: state.hash }] };
      }
      if (/^UPDATE users SET password_hash/.test(sql)) {
        // เลียน WHERE password_hash IS NOT DISTINCT FROM $3
        if (state.raceChanged || params[2] !== state.hash) return { rows: [] };
        state.hash = params[0] as string;
        return { rows: [{ id: params[1] }] };
      }
      throw new Error('unexpected sql: ' + sql.slice(0, 60));
    },
  };
  return { db, calls, state };
}

// hash ปลอมที่อ่านออก + จดค่า cost ไว้ตรวจ · compare ใช้ bcrypt จริงกับ OLD_HASH
function deps() {
  const costs: number[] = [];
  const d: PasswordDeps = {
    hash: async (plain, cost) => { costs.push(cost); return `hashed:${plain}`; },
    compare: (plain, hash) => bcrypt.compare(plain, hash),
  };
  return { d, costs };
}

test('newPasswordProblem: สั้นกว่า 8 / ว่าง / ไม่ใช่ string / ยาวเกิน 72 ไบต์ / มีช่องว่างหัวท้าย → ปฏิเสธ', () => {
  assert.equal(newPasswordProblem('1234567')?.ok, false);
  assert.equal((newPasswordProblem('1234567') as { code: string }).code, 'PASSWORD_TOO_SHORT');
  assert.equal((newPasswordProblem('') as { code: string }).code, 'INVALID_INPUT');
  assert.equal((newPasswordProblem(12345678) as { code: string }).code, 'INVALID_INPUT');
  assert.equal((newPasswordProblem('a'.repeat(73)) as { code: string }).code, 'PASSWORD_TOO_LONG');
  // ภาษาไทย 3 ไบต์ต่อตัว — 25 ตัว = 75 ไบต์ เกิน (bcrypt ตัดเงียบ ๆ ที่ 72 ไบต์)
  assert.equal((newPasswordProblem('ก'.repeat(25)) as { code: string }).code, 'PASSWORD_TOO_LONG');
  assert.equal((newPasswordProblem(' abcdefgh') as { code: string }).code, 'PASSWORD_WHITESPACE');
  assert.equal(newPasswordProblem('12345678'), null);
  assert.equal(newPasswordProblem('a'.repeat(72)), null);
});

test('บัญชี Google (ไม่มีรหัส) → ตั้งได้ด้วย new_password อย่างเดียว · hash cost 10 เท่าตอนสมัคร', async () => {
  const f = fakeDb({ hash: null });
  const p = deps();
  const r = await changeOwnPassword(f.db, 42, { new_password: 'brand-new-1' }, p.d);
  assert.deepEqual(r, { ok: true, mode: 'set' });
  assert.equal(f.state.hash, 'hashed:brand-new-1');
  assert.deepEqual(p.costs, [PASSWORD_BCRYPT_COST]);
  assert.equal(PASSWORD_BCRYPT_COST, 10);
  const upd = f.calls.find((c) => /^UPDATE/.test(c.sql));
  assert.deepEqual(upd!.params, ['hashed:brand-new-1', 42, null], 'เขียนเฉพาะเมื่อยังไม่มีรหัส');
});

test('มีรหัสแล้ว: ไม่ส่งรหัสเดิม → 400 CURRENT_PASSWORD_REQUIRED · รหัสเดิมผิด → 400 WRONG_CURRENT_PASSWORD ไม่เขียน', async () => {
  const f = fakeDb({ hash: OLD_HASH });
  const missing = await changeOwnPassword(f.db, 42, { new_password: 'brand-new-1' }, deps().d);
  assert.deepEqual(missing.ok === false && [missing.status, missing.code], [400, 'CURRENT_PASSWORD_REQUIRED']);
  const wrong = await changeOwnPassword(f.db, 42, { current_password: 'nope', new_password: 'brand-new-1' }, deps().d);
  assert.deepEqual(wrong.ok === false && [wrong.status, wrong.code], [400, 'WRONG_CURRENT_PASSWORD']);
  assert.equal(f.calls.filter((c) => /^UPDATE/.test(c.sql)).length, 0);
  assert.equal(f.state.hash, OLD_HASH);
});

test('มีรหัสแล้ว: รหัสเดิมถูก → เปลี่ยนสำเร็จ (mode change) · รหัสใหม่ซ้ำรหัสเดิม → 400 SAME_PASSWORD', async () => {
  const same = fakeDb({ hash: OLD_HASH });
  const r1 = await changeOwnPassword(same.db, 42, { current_password: OLD, new_password: OLD }, deps().d);
  assert.equal(r1.ok === false && r1.code, 'SAME_PASSWORD');

  const f = fakeDb({ hash: OLD_HASH });
  const r2 = await changeOwnPassword(f.db, 42, { current_password: OLD, new_password: 'brand-new-1' }, deps().d);
  assert.deepEqual(r2, { ok: true, mode: 'change' });
  assert.equal(f.state.hash, 'hashed:brand-new-1');
});

test('รหัสใหม่สั้นเกิน → 400 ไม่แตะ bcrypt/ไม่เขียน DB', async () => {
  const f = fakeDb({ hash: null });
  const p = deps();
  const r = await changeOwnPassword(f.db, 42, { new_password: 'short' }, p.d);
  assert.equal(r.ok === false && r.code, 'PASSWORD_TOO_SHORT');
  assert.equal(p.costs.length, 0);
  assert.equal(f.calls.filter((c) => /^UPDATE/.test(c.sql)).length, 0);
});

test('ไม่พบบัญชี → 404 · รหัสถูกเปลี่ยนจากที่อื่นระหว่างทาง → 409 CONFLICT', async () => {
  const gone = await changeOwnPassword(fakeDb({ exists: false, hash: null }).db, 42, { new_password: 'brand-new-1' }, deps().d);
  assert.equal(gone.ok === false && gone.status, 404);
  const raced = await changeOwnPassword(fakeDb({ hash: null, raceChanged: true }).db, 42, { new_password: 'brand-new-1' }, deps().d);
  assert.deepEqual(raced.ok === false && [raced.status, raced.code], [409, 'CONFLICT']);
});

test('ค่าเริ่มต้นใช้ bcrypt จริง — hash ที่ได้ compare กับรหัสใหม่ผ่าน', async () => {
  const f = fakeDb({ hash: null });
  const r = await changeOwnPassword(f.db, 42, { new_password: 'real-bcrypt-1' });
  assert.equal(r.ok, true);
  assert.equal(await bcrypt.compare('real-bcrypt-1', f.state.hash as string), true);
});
