/**
 * tc — เครื่องมือของ Agent สำหรับคลัง Template กลาง (คู่มือ: AGENT.md ในโฟลเดอร์นี้)
 *
 * ทุกคำสั่งพิมพ์ JSON หนึ่งก้อนทาง stdout: { ok, command, summary, ... } — summary คือข้อความไทยให้เจ้าของอ่าน
 * exit code: 0 สำเร็จ · 1 ตรวจไม่ผ่าน/ชนกัน · 2 ใช้คำสั่งผิด · 3 ต้องให้เจ้าของยืนยัน (--yes) · 4 ล็อกอิน/เครือข่าย
 *
 * token ไม่อยู่ในไฟล์ร่าง ไม่อยู่ใน repo และไม่พิมพ์ออกมา — เก็บที่ %APPDATA%\TripleSchool\template-center\credentials.json
 * (หรือโฟลเดอร์ใน TC_HOME) · รันผ่าน tc.cmd / tc หรือ `npm --prefix server run -s tc -- <คำสั่ง>`
 */
import { readFileSync, writeFileSync, mkdirSync, existsSync, rmSync } from 'fs';
import { homedir } from 'os';
import { join, dirname, resolve, basename } from 'path';
import { fileURLToPath } from 'url';
import { randomUUID, createHash } from 'crypto';
import {
  PROGRAMS, PROGRAM_LABELS, type Program, type RevisionContent, type Issue,
  validateDraft, normalizeDraft, revisionDigest, diffByProgram, issuesByProgram, parsePointer, isProgram, canonicalJson,
} from '../../server/src/services/templateCatalog/schema.js';
import { legacyInventory } from './legacy.js';

// ---------------------------------------------------------------- output

class CliError extends Error {
  constructor(public exitCode: number, public code: string, message: string, public details: Record<string, unknown> = {}) {
    super(message);
  }
}

function out(command: string, result: Record<string, unknown>, exitCode = 0): never {
  process.stdout.write(JSON.stringify({ ok: exitCode === 0, command, ...result }, null, 2) + '\n');
  process.exit(exitCode);
}

// ---------------------------------------------------------------- args

interface Args {
  _: string[];
  flags: Record<string, string | boolean>;
  sets: string[];
}

function parseArgs(argv: string[]): Args {
  const a: Args = { _: [], flags: {}, sets: [] };
  for (let i = 0; i < argv.length; i++) {
    const t = argv[i];
    if (!t.startsWith('--')) { a._.push(t); continue; }
    const [k, inline] = t.slice(2).split(/=(.*)/s, 2);
    const next = argv[i + 1];
    const value = inline !== undefined ? inline : next !== undefined && !next.startsWith('--') ? (i++, next) : true;
    if (k === 'set') a.sets.push(String(value));
    else a.flags[k] = value;
  }
  return a;
}

function flag(a: Args, name: string, required = false): string | undefined {
  const v = a.flags[name];
  if (v === undefined || v === true) {
    if (required) throw new CliError(2, 'USAGE', `ต้องระบุ --${name}`);
    return undefined;
  }
  return String(v);
}

function intFlag(a: Args, name: string, required = false): number | undefined {
  const v = flag(a, name, required);
  if (v === undefined) return undefined;
  const n = Number(v);
  if (!Number.isInteger(n) || n < 0) throw new CliError(2, 'USAGE', `--${name} ต้องเป็นจำนวนเต็ม`);
  return n;
}

/** --expected-live 3 | none (ยังไม่เคยเผยแพร่) */
function expectedLive(a: Args): number | null {
  const v = flag(a, 'expected-live', true)!;
  if (v === 'none' || v === '0') return null;
  const n = Number(v);
  if (!Number.isInteger(n) || n < 1) throw new CliError(2, 'USAGE', '--expected-live ต้องเป็นเลขฉบับที่เผยแพร่อยู่ หรือ none');
  return n;
}

function readJson(path: string): any {
  try {
    return JSON.parse(readFileSync(path, 'utf-8').replace(/^﻿/, ''));
  } catch (e) {
    throw new CliError(2, 'FILE', `อ่าน JSON จาก ${path} ไม่ได้: ${(e as Error).message}`);
  }
}

// ---------------------------------------------------------------- credentials

const home = () => process.env.TC_HOME || join(process.env.APPDATA || join(homedir(), '.config'), 'TripleSchool', 'template-center');
const credFile = () => join(home(), 'credentials.json');

interface Creds { server: string; token: string; email?: string; savedAt?: string }

function checkServer(url: string): string {
  let u: URL;
  try { u = new URL(url); } catch { throw new CliError(2, 'SERVER', 'URL ของ Server ไม่ถูกต้อง'); }
  const local = ['127.0.0.1', 'localhost', '[::1]'].includes(u.hostname);
  if (u.protocol !== 'https:' && !(u.protocol === 'http:' && local)) {
    throw new CliError(2, 'SERVER', 'ใช้ได้เฉพาะ https:// (หรือ http://127.0.0.1 สำหรับระบบทดสอบในเครื่อง)');
  }
  if (u.username || u.password) throw new CliError(2, 'SERVER', 'ห้ามใส่รหัสผ่านใน URL');
  return u.origin;
}

function loadCreds(): Creds {
  if (process.env.TC_TOKEN && process.env.TC_SERVER) return { server: checkServer(process.env.TC_SERVER), token: process.env.TC_TOKEN };
  if (!existsSync(credFile())) throw new CliError(4, 'NOT_LOGGED_IN', 'ยังไม่ได้ล็อกอินผู้ดูแล ให้เจ้าของรัน `tc login --server <URL> --email <อีเมล>` ในเทอร์มินัลของตัวเองก่อน');
  const c = readJson(credFile()) as Creds;
  return { ...c, server: checkServer(c.server) };
}

async function readStdin(): Promise<string> {
  const chunks: Buffer[] = [];
  for await (const c of process.stdin) chunks.push(c as Buffer);
  return Buffer.concat(chunks).toString('utf-8').trim();
}

/** เทอร์มินัลจริง: ถามแบบไม่แสดงตัวอักษร · ถูกส่งผ่าน pipe (Agent/สคริปต์ทดสอบ): อ่านจาก stdin */
async function readSecret(question: string): Promise<string> {
  const stdin = process.stdin;
  if (!stdin.isTTY) return readStdin();
  process.stderr.write(question);
  return new Promise((resolve) => {
    let value = '';
    stdin.setRawMode(true);
    stdin.resume();
    stdin.setEncoding('utf8');
    const onData = (chunk: string) => {
      for (const c of chunk) {
        if (c === '\r' || c === '\n') {
          stdin.setRawMode(false);
          stdin.pause();
          stdin.off('data', onData);
          process.stderr.write('\n');
          return resolve(value.trim());
        }
        if (c === '\u0003') process.exit(130);
        value = c === '\u007f' || c === '\b' ? value.slice(0, -1) : value + c;
      }
    };
    stdin.on('data', onData);
  });
}

// ---------------------------------------------------------------- http

async function api(method: string, path: string, body?: unknown, extra: { form?: FormData } = {}) {
  const c = loadCreds();
  let res: Response;
  try {
    res = await fetch(c.server + path, {
      method,
      headers: { Authorization: `Bearer ${c.token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: extra.form ?? (body ? JSON.stringify(body) : undefined),
      signal: AbortSignal.timeout(60_000),
    });
  } catch (e) {
    throw new CliError(4, 'NETWORK', `ติดต่อ Server ไม่ได้ (${(e as Error).message}) — ข้อมูลส่วนกลางยังไม่เปลี่ยน ส่งคำสั่งเดิมซ้ำได้`);
  }
  const text = await res.text();
  let json: any = null;
  try { json = text ? JSON.parse(text) : null; } catch { json = { error: text.slice(0, 300) }; }
  if (res.status === 401) throw new CliError(4, 'UNAUTHORIZED', 'token หมดอายุหรือไม่ถูกต้อง ให้เจ้าของรัน `tc login` ใหม่');
  if (!res.ok) throw new CliError(res.status >= 500 ? 4 : 1, json?.code ?? `HTTP_${res.status}`, json?.error ?? `Server ตอบ ${res.status}`, { status: res.status, ...json });
  return json;
}

const ADMIN = '/api/admin/template-center';

/** โหลดภาพตัวอย่างมาไว้ในเครื่องให้ Agent เปิดให้เจ้าของดูก่อนยืนยันว่าส่งถึงลูกค้าได้ */
async function downloadPreview(assetIdValue: unknown): Promise<string | null> {
  if (typeof assetIdValue !== 'string' || !/^ast_[a-f0-9]{24}$/.test(assetIdValue)) return null;
  const c = loadCreds();
  const res = await fetch(`${c.server}${ADMIN}/assets/${assetIdValue}`, {
    headers: { Authorization: `Bearer ${c.token}` }, signal: AbortSignal.timeout(60_000),
  }).catch(() => null);
  if (!res?.ok) return null;
  const dest = join(home(), 'previews', `${assetIdValue}.jpg`);
  mkdirSync(dirname(dest), { recursive: true });
  writeFileSync(dest, Buffer.from(await res.arrayBuffer()));
  return dest;
}

/**
 * requestId ที่คงที่ต่อ "คำสั่งเดียวกัน" (publish/disable/rollback ฉบับเดิม) — รันซ้ำหลังเน็ตหลุดได้ผลเดิมจาก Server
 * แทนที่จะได้ 409 · เก็บไว้ใน TC_HOME ไม่เกิน 200 รายการล่าสุด
 */
function stableRequestId(a: Args, key: string): string {
  const given = flag(a, 'request-id');
  if (given) return given;
  const file = join(home(), 'request-ids.json');
  const known: Record<string, string> = existsSync(file) ? readJson(file) : {};
  if (known[key]) return known[key];
  const id = randomUUID();
  const kept = Object.entries({ ...known, [key]: id }).slice(-200);
  mkdirSync(home(), { recursive: true });
  writeFileSync(file, JSON.stringify(Object.fromEntries(kept)));
  return id;
}

// ---------------------------------------------------------------- summaries (ข้อความให้เจ้าของอ่าน)

const FORMAT_TH: Record<string, string> = { square: 'ภาพเดี่ยว', carousel: 'ภาพชุด', video: 'วิดีโอ' };
/** ข้อความเต็มทุกฟิลด์ — เจ้าของต้องเห็นสิ่งที่จะส่งถึงลูกค้าครบก่อนอนุมัติ (ไม่ตัดทอน) */
function variantLine(p: Program, v: Record<string, any>): string {
  const lines = (title: string, rows: [string, unknown][]) => [title, ...rows.map(([k, val]) => `  ${k}: ${val}`)].join('\n');
  if (p === 'affiliate-link-post') {
    const scenes = Array.isArray(v.albumScenes) ? v.albumScenes : [];
    return lines('**Thaimart**', [['รูปแบบ', v.photoFormat === 'album' ? 'ชุด 4 ภาพ (โพสต์ 4 ภาพเสมอ)' : 'ภาพเดี่ยว (โพสต์ 4 ภาพได้ตามที่ลูกค้าตั้ง)'], ['ภาพ', v.imagePrompt], ['แนวแคปชัน', v.captionGuide],
      ...(scenes.length ? scenes.map((s, i) => [`ชุด 4 ภาพ ภาพที่ ${i + 2}`, s] as [string, unknown])
        : [['ชุด 4 ภาพ', 'ใช้ฉากมาตรฐาน'] as [string, unknown]])]);
  }
  if (p === 'shopee-affiliate-auto') {
    return lines('**Shopee Auto**', [['Hook', v.hook], ['ฉาก', v.scene], ['ผู้เล่า', v.presenter], ['การเคลื่อนไหว', v.motion],
      ['วิดีโอ', v.videoPrompt], ['แนวบท', v.scriptGuide], ['แนวแคปชัน', v.captionGuide]]);
  }
  return lines('**Shopee to Facebook Ads**', [
    ['ภาพ', `${v.description} · สี ${(v.palette ?? []).join(' ')} · เอียง ${v.angle}°`],
    ...(v.formats ?? []).map((f: string) => [FORMAT_TH[f] ?? f, v.directions?.[f] ?? ''] as [string, unknown]),
    ['แคปชัน', v.captionPattern],
  ]);
}

function changeLine(changes: { shared: string[]; programs: Record<string, string[]> } | null, baseRev: number | null): string {
  if (!changes || baseRev === null) return '';
  const parts = [
    ...changes.shared.map((p) => p.slice(1)),
    ...Object.entries(changes.programs).map(([p, ptrs]) =>
      `${PROGRAM_LABELS[p as Program] ?? p} (${ptrs.map((x) => x.split('/').slice(3).join('/') || 'ทั้งชุด').join(', ')})`),
  ];
  return parts.length ? `เปลี่ยนจากร่าง ${baseRev}: ${parts.join(' · ')}` : `ไม่มีอะไรเปลี่ยนจากร่าง ${baseRev}`;
}

function issueLines(issues: Issue[]): string[] {
  return issues.map((i) => `- ${i.program ? PROGRAM_LABELS[i.program] + ' ' : ''}${i.path}: ${i.message}`);
}

function reviewSummary(c: RevisionContent, o: {
  revision?: number | null; live?: number | null; enabled?: boolean; local?: boolean;
  changes?: { shared: string[]; programs: Record<string, string[]> } | null; baseRev?: number | null; issues: Issue[];
}): string {
  const status = o.local ? 'ร่างในเครื่อง ยังไม่ได้ส่ง Server' : o.enabled && o.live === o.revision ? 'เผยแพร่อยู่' : 'ยังไม่เผยแพร่';
  const head = `**${c.name}** · ${c.category} · ${o.revision ? `ร่าง ${o.revision}` : 'ร่างใหม่'} · ${status}`;
  const preview = c.previewAssetId
    ? (c.previewKind === 'reference' ? 'ภาพที่แนบเป็นภาพอ้างอิง' : 'ภาพตัวอย่างเป็นผลสร้างจริงที่อนุญาตแล้ว') + ' ตัวอย่างต่อไปนี้เป็นข้อความ ยังไม่ได้สร้างสื่อจริง'
    : 'ยังไม่มีภาพตัวอย่าง (ต้องมีก่อนเผยแพร่) ตัวอย่างต่อไปนี้เป็นข้อความ ยังไม่ได้สร้างสื่อจริง';
  const lines = c.targets.map((p) => '- ' + variantLine(p, c.variants[p] as Record<string, any>));
  const changed = changeLine(o.changes ?? null, o.baseRev ?? null);
  const verdict = o.issues.length
    ? ['ยังเผยแพร่ไม่ได้:', ...issueLines(o.issues)].join('\n')
    : `ทั้ง ${c.targets.length} แบบผ่านการตรวจข้อมูลแล้ว`;
  const next = o.issues.length || !o.revision
    ? 'บอกส่วนที่อยากแก้ได้เลย'
    : `พิมพ์ “เผยแพร่ร่าง ${o.revision} ${c.targets.length === 3 ? 'ทั้งสามโปรแกรม' : c.targets.map((t) => PROGRAM_LABELS[t]).join(' + ')}” หรือบอกส่วนที่อยากแก้ได้เลย`;
  return [head, '', preview, '', ...lines, '', ...(changed ? [changed] : []), verdict, '', next].join('\n');
}

// ---------------------------------------------------------------- local edits

/** --set /variants/<program>/<field>=<JSON หรือข้อความ> */
function parseSet(spec: string): { pointer: string; value: unknown } {
  const i = spec.indexOf('=');
  if (i < 2 || !spec.startsWith('/')) throw new CliError(2, 'USAGE', `--set ต้องเป็น /path=value (ได้ ${spec})`);
  const pointer = spec.slice(0, i);
  const raw = spec.slice(i + 1);
  let value: unknown = raw;
  try { value = JSON.parse(raw); } catch { value = raw; }
  return { pointer, value };
}

function setAt(doc: any, pointer: string, value: unknown) {
  const segs = parsePointer(pointer);
  let cur = doc;
  for (const s of segs.slice(0, -1)) {
    if (cur[s] === undefined || cur[s] === null || typeof cur[s] !== 'object') cur[s] = {};
    cur = cur[s];
  }
  const last = segs[segs.length - 1];
  if (value === null && !Array.isArray(cur)) delete cur[last];
  else cur[last] = value;
}

/** แก้เฉพาะฟิลด์ที่สั่ง ฟิลด์อื่นคงเดิม และจดฟิลด์ที่แก้เป็น manualOverrides */
function applyEdits(content: RevisionContent, a: Args): { doc: any; changes: string[] } {
  const doc: any = JSON.parse(JSON.stringify(content));
  const changes: string[] = [];
  for (const spec of a.sets) {
    const { pointer, value } = parseSet(spec);
    if (!pointer.startsWith('/variants/') && !['/name', '/category', '/sortOrder', '/brief', '/previewAssetId', '/previewKind', '/previewCleared'].includes(pointer)) {
      throw new CliError(2, 'USAGE', `แก้ ${pointer} ผ่าน --set ไม่ได้ (targets ใช้ --remove-target / --add-target)`);
    }
    setAt(doc, pointer, value);
    changes.push(pointer);
  }
  const remove = flag(a, 'remove-target');
  if (remove) {
    if (!isProgram(remove)) throw new CliError(2, 'USAGE', `ไม่รู้จักโปรแกรม ${remove}`);
    doc.targets = doc.targets.filter((t: string) => t !== remove);
    delete doc.variants[remove];
    doc.manualOverrides = (doc.manualOverrides ?? []).filter((p: string) => !p.startsWith(`/variants/${remove}`));
    changes.push('/targets', `/variants/${remove}`);
  }
  const add = flag(a, 'add-target');
  if (add) {
    if (!isProgram(add)) throw new CliError(2, 'USAGE', `ไม่รู้จักโปรแกรม ${add}`);
    const file = flag(a, 'variant', true)!;
    if (!doc.targets.includes(add)) doc.targets.push(add);
    doc.variants[add] = readJson(file);
    changes.push('/targets', `/variants/${add}`);
  }
  if (!changes.length) throw new CliError(2, 'USAGE', 'ไม่มีอะไรให้แก้ ใช้ --set, --remove-target หรือ --add-target');
  const overrides = new Set<string>(doc.manualOverrides ?? []);
  for (const c of changes) if (c.startsWith('/variants/') && parsePointer(c).length > 2) overrides.add(c);
  doc.manualOverrides = [...overrides];
  return { doc, changes: [...new Set(changes)] };
}

function localDraftDir() {
  return join(home(), 'drafts');
}

// ---------------------------------------------------------------- commands

type Cmd = (a: Args) => Promise<never>;

const commands: Record<string, Cmd> = {
  async login(a) {
    const server = checkServer(flag(a, 'server', true)!);
    let token: string;
    let email = flag(a, 'email');
    if (a.flags['token-stdin']) {
      token = await readSecret('วาง token ผู้ดูแลแล้วกด Enter: ');
    } else {
      if (!email) throw new CliError(2, 'USAGE', 'ต้องระบุ --email (หรือใช้ --token-stdin)');
      const password = await readSecret('รหัสผ่านผู้ดูแล (ไม่แสดงบนจอ): ');
      if (!password) throw new CliError(2, 'USAGE', 'ไม่ได้รับรหัสผ่าน — ห้ามใส่รหัสผ่านในบรรทัดคำสั่ง');
      const res = await fetch(server + '/api/auth/login', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password }),
        signal: AbortSignal.timeout(30_000),
      }).catch((e) => { throw new CliError(4, 'NETWORK', `ติดต่อ Server ไม่ได้: ${e.message}`); });
      const body: any = await res.json().catch(() => ({}));
      if (!res.ok || !body.token) throw new CliError(4, 'LOGIN_FAILED', body.error ?? 'ล็อกอินไม่สำเร็จ');
      token = body.token;
    }
    mkdirSync(home(), { recursive: true });
    // แลก token ผู้ดูแลเต็มระบบเป็น token ที่ใช้ได้เฉพาะคลัง Template แล้วเก็บเฉพาะตัวหลัง
    writeFileSync(credFile(), JSON.stringify({ server, token, email, savedAt: new Date().toISOString() }), { mode: 0o600 });
    const scoped = await api('POST', `${ADMIN}/cli-token`).catch((e: CliError) => {
      rmSync(credFile(), { force: true });
      throw e.code === 'ADMIN_REQUIRED' ? new CliError(4, 'ADMIN_REQUIRED', 'บัญชีนี้ไม่ใช่ผู้ดูแล — ไม่ได้บันทึก token') : e;
    });
    writeFileSync(credFile(), JSON.stringify({ server, token: scoped.token, scope: scoped.scope, email, savedAt: new Date().toISOString() }), { mode: 0o600 });
    const me = await api('GET', `${ADMIN}/whoami`);
    out('login', { server, ...me, credentials: credFile(), summary: `ล็อกอินผู้ดูแลแล้ว · สร้างร่างได้ · ${me.canPublish ? 'เผยแพร่ได้' : 'เผยแพร่ไม่ได้'}` });
  },

  async logout() {
    rmSync(credFile(), { force: true });
    out('logout', { summary: 'ลบ token ผู้ดูแลออกจากเครื่องนี้แล้ว' });
  },

  async whoami() {
    const c = loadCreds();
    const me = await api('GET', `${ADMIN}/whoami`);
    out('whoami', { server: c.server, ...me, summary: `${c.email ?? 'ผู้ดูแล'} · ${me.canPublish ? 'ร่างและเผยแพร่ได้' : 'ร่างได้อย่างเดียว'}` });
  },

  async validate(a) {
    const file = a._[0] ?? flag(a, 'file', true)!;
    const doc = readJson(file);
    const issues = validateDraft(doc, { forPublish: !!a.flags.publish });
    const result: Record<string, unknown> = {
      file, valid: issues.length === 0, issues, byProgram: issuesByProgram(issues),
      digest: issues.length ? null : revisionDigest(normalizeDraft(doc)),
    };
    result.summary = issues.length ? ['ร่างยังไม่ผ่าน:', ...issueLines(issues)].join('\n') : 'ร่างผ่านการตรวจ (ตรวจในเครื่อง ยังไม่ได้ส่ง Server)';
    out('validate', result, issues.length ? 1 : 0);
  },

  async review(a) {
    const template = flag(a, 'template');
    if (template) {
      const rev = intFlag(a, 'revision') ?? (await api('GET', `${ADMIN}/${template}`)).latestRevision;
      const r = await api('GET', `${ADMIN}/${template}/revisions/${rev}`);
      const issues = Object.values(r.issues as Record<string, Issue[]>).flat();
      const previewFile = await downloadPreview(r.content.previewAssetId);
      const summary = reviewSummary(r.content, { revision: rev, live: r.liveRevision, enabled: r.enabled, changes: r.changesFromPrevious, baseRev: rev > 1 ? rev - 1 : null, issues });
      out('review', {
        templateId: template, revision: rev, digest: r.digest, liveRevision: r.liveRevision, latestRevision: r.latestRevision,
        isLatest: r.isLatest, readyToPublish: r.readyToPublish, changesFromPrevious: r.changesFromPrevious, changesFromLive: r.changesFromLive,
        issues: r.issues, content: r.content, previewFile,
        publishArgs: r.readyToPublish ? { template, revision: rev, digest: r.digest, expectedLive: r.liveRevision ?? 'none' } : null,
        summary: previewFile ? `${summary}\n\nภาพตัวอย่างที่ลูกค้าจะเห็น: ${previewFile}` : summary,
      }, issues.length ? 1 : 0);
    }
    const file = a._[0] ?? flag(a, 'file', true)!;
    const doc = readJson(file);
    const issues = validateDraft(doc, { forPublish: true });
    if (validateDraft(doc).length) {
      out('review', { file, valid: false, issues, byProgram: issuesByProgram(issues), summary: ['ร่างยังไม่ผ่าน:', ...issueLines(issues)].join('\n') }, 1);
    }
    const content = normalizeDraft(doc);
    const baseFile = flag(a, 'base');
    const base = baseFile ? normalizeDraft(readJson(baseFile)) : null;
    const changes = base ? diffByProgram(base, content) : null;
    out('review', {
      file, valid: true, digest: revisionDigest(content), changes, issues, byProgram: issuesByProgram(issues),
      summary: reviewSummary(content, { local: true, changes, baseRev: base ? 0 : null, issues }).replace('เปลี่ยนจากร่าง 0', 'เปลี่ยนจากไฟล์ฐาน'),
    });
  },

  async list(a) {
    const r = await api('GET', `${ADMIN}/templates?q=${encodeURIComponent(flag(a, 'q') ?? '')}`);
    const lines = r.items.map((t: any) => `- ${t.templateId} · ${t.name} · ร่างล่าสุด ${t.latestRevision} · ${t.enabled ? `เผยแพร่ฉบับ ${t.liveRevision} → ${t.liveTargets.map((p: Program) => PROGRAM_LABELS[p]).join(', ')}` : t.liveRevision ? 'ปิดอยู่' : 'ยังไม่เผยแพร่'}`);
    out('list', { items: r.items, summary: lines.length ? lines.join('\n') : 'ยังไม่มีรายการในคลัง' });
  },

  async inspect(a) {
    const template = flag(a, 'template', true)!;
    const t = await api('GET', `${ADMIN}/${template}`);
    out('inspect', { ...t, summary: `${template} · ร่างล่าสุด ${t.latestRevision} · ${t.enabled ? `เผยแพร่ฉบับ ${t.liveRevision}` : 'ไม่ได้เปิดใช้'} · release ${t.releases.length} ครั้ง` });
  },

  async draft(a) {
    const file = a._[0] ?? flag(a, 'file', true)!;
    const doc = readJson(file);
    const image = flag(a, 'image');
    if (a.flags.local) {
      const issues = validateDraft(doc);
      if (issues.length) out('draft', { issues, byProgram: issuesByProgram(issues), summary: ['ร่างยังไม่ผ่าน:', ...issueLines(issues)].join('\n') }, 1);
      mkdirSync(localDraftDir(), { recursive: true });
      const dest = join(localDraftDir(), `${Date.now()}-${basename(file)}`);
      writeFileSync(dest, JSON.stringify(doc, null, 2));
      out('draft', { local: true, savedTo: dest, image: image ? resolve(image) : null, summary: `ร่างในเครื่อง (ยังไม่ได้อัปโหลด) บันทึกที่ ${dest}` });
    }
    let uploaded: any = null;
    if (image) {
      const buf = readFileSync(image);
      const form = new FormData();
      form.append('image', new Blob([new Uint8Array(buf)]), basename(image));
      uploaded = await api('POST', `${ADMIN}/assets`, undefined, { form });
      doc.sourceAssetId ??= uploaded.original.assetId;
      doc.previewAssetId ??= uploaded.preview.assetId;
    }
    const issues = validateDraft(doc);
    if (issues.length) out('draft', { issues, byProgram: issuesByProgram(issues), uploaded, summary: ['ร่างยังไม่ผ่าน:', ...issueLines(issues)].join('\n') }, 1);
    // requestId ผูกกับเนื้อหาร่าง (เก็บไว้ข้างไฟล์ร่าง): ส่งซ้ำหลังเน็ตหลุด หรือรันคำสั่งเดิมซ้ำ ได้รายการเดิม ไม่เกิดรายการซ้ำ
    // แก้เนื้อหาร่างแล้ว = requestId ใหม่
    const legacy = flag(a, 'legacy') ? JSON.parse(flag(a, 'legacy')!) : undefined;
    const pendingFile = `${file}.request.json`;
    const bodyKey = createHash('sha256').update(canonicalJson({ doc, legacy })).digest('hex');
    const pending = existsSync(pendingFile) ? readJson(pendingFile) : null;
    const requestId = flag(a, 'request-id') ?? (pending?.bodyKey === bodyKey ? pending.requestId : randomUUID());
    writeFileSync(pendingFile, JSON.stringify({ requestId, bodyKey }));
    const r = await api('POST', `${ADMIN}/drafts`, { requestId, draft: doc, legacy });
    const content = normalizeDraft(doc);
    const publishIssues = Object.values(r.publishIssues as Record<string, Issue[]>).flat();
    out('draft', {
      ...r, requestId, uploaded,
      summary: reviewSummary(content, { revision: r.revision, live: null, changes: r.changes, baseRev: r.baseRevision, issues: publishIssues }),
    });
  },

  async revise(a) {
    const template = flag(a, 'template');
    if (!template) {
      // แก้ไฟล์ในเครื่อง (ออฟไลน์)
      const file = flag(a, 'file', true)!;
      const before = readJson(file);
      const { doc, changes } = applyEdits(normalizeDraft(before), a);
      const issues = validateDraft(doc);
      const dest = flag(a, 'out') ?? file;
      if (!issues.length) writeFileSync(dest, JSON.stringify(doc, null, 2) + '\n');
      const diff = diffByProgram(normalizeDraft(before), issues.length ? normalizeDraft({ ...before, ...doc }) : normalizeDraft(doc));
      out('revise', { local: true, file: dest, changes, diff, issues, summary: issues.length ? ['แก้แล้วไม่ผ่าน:', ...issueLines(issues)].join('\n') : changeLine(diff, 0).replace('ร่าง 0', 'ไฟล์เดิม') }, issues.length ? 1 : 0);
    }
    const baseRevision = intFlag(a, 'base', true)!;
    const r = await api('GET', `${ADMIN}/${template}/revisions/${baseRevision}`);
    const { doc, changes } = applyEdits(r.content, a);
    const draft = { ...doc, templateId: template, baseRevision };
    const issues = validateDraft(draft);
    if (issues.length) out('revise', { issues, byProgram: issuesByProgram(issues), summary: ['แก้แล้วไม่ผ่าน:', ...issueLines(issues)].join('\n') }, 1);
    const requestId = flag(a, 'request-id') ?? randomUUID();
    const saved = await api('POST', `${ADMIN}/drafts`, { requestId, draft, changes });
    const publishIssues = Object.values(saved.publishIssues as Record<string, Issue[]>).flat();
    out('revise', {
      ...saved, requestId,
      summary: reviewSummary(normalizeDraft(draft), { revision: saved.revision, live: r.liveRevision, changes: saved.changes, baseRev: baseRevision, issues: publishIssues }),
    });
  },

  async publish(a) {
    const template = flag(a, 'template', true)!;
    const revision = intFlag(a, 'revision', true)!;
    const digest = flag(a, 'digest', true)!;
    const live = expectedLive(a);
    const review = await api('GET', `${ADMIN}/${template}/revisions/${revision}`);
    const targets = (review.content.targets as Program[]).map((p) => PROGRAM_LABELS[p]).join(', ');
    if (!a.flags.yes) {
      out('publish', {
        needsConfirmation: true, templateId: template, revision, digest: review.digest, targets: review.content.targets, readyToPublish: review.readyToPublish,
        summary: `จะเผยแพร่ **${review.content.name}** ฉบับ ${revision} ไปที่ ${targets} — รันซ้ำพร้อม --yes เมื่อเจ้าของสั่งเผยแพร่ฉบับนี้ชัดเจนแล้ว`,
      }, 3);
    }
    const r = await api('POST', `${ADMIN}/${template}/publish`, {
      revision, digest, expectedLiveRevision: live, requestId: stableRequestId(a, `publish:${loadCreds().server}:${template}:${revision}:${digest}:${live}`), note: flag(a, 'note'),
    });
    out('publish', { ...r, summary: `เผยแพร่บน Server แล้ว · release ${r.releaseId} · ${review.content.name} ฉบับ ${revision} → ${targets}\nยังไม่ได้ยืนยันจากเครื่องลูกค้า — ตรวจรายการของแต่ละโปรแกรมด้วย tc status --template ${template}` });
  },

  async status(a) {
    const template = flag(a, 'template', true)!;
    const t = await api('GET', `${ADMIN}/${template}`);
    const programs: Record<string, unknown> = {};
    for (const p of PROGRAMS) {
      const c = await api('GET', `${ADMIN}/catalog/${p}`);
      const item = c.items.find((i: any) => i.id === template);
      programs[p] = { releaseId: c.releaseId, mode: c.mode, visible: !!item, revision: item?.revision ?? null, checksum: item?.checksum ?? null };
    }
    const lines = PROGRAMS.map((p) => {
      const s = programs[p] as any;
      return `- ${PROGRAM_LABELS[p]}: ${s.visible ? `เห็นฉบับ ${s.revision} (release ${s.releaseId})` : 'ไม่อยู่ในคลังของโปรแกรมนี้'}`;
    });
    out('status', {
      templateId: template, liveRevision: t.liveRevision, enabled: t.enabled, latestRevision: t.latestRevision, programs, releases: t.releases,
      summary: ['ตรวจรายการของโปรแกรมแล้ว (มุมมอง Server — ยังไม่ใช่การยืนยันจากเครื่องลูกค้า)', ...lines].join('\n'),
    });
  },

  async disable(a) {
    const template = flag(a, 'template', true)!;
    const live = expectedLive(a);
    const t = await api('GET', `${ADMIN}/${template}`);
    if (!a.flags.yes) {
      out('disable', {
        needsConfirmation: true, templateId: template, liveRevision: t.liveRevision, affects: t.liveTargets,
        summary: `ปิด ${template} จะเอาออกจากหน้าสร้างใหม่ของ ${t.liveTargets.map((p: Program) => PROGRAM_LABELS[p]).join(', ') || 'ไม่มีโปรแกรมใด'} หลังซิงก์ครั้งถัดไป งานที่ตรึงแล้วใช้ของเดิมต่อ — รันซ้ำพร้อม --yes เมื่อเจ้าของยืนยัน`,
      }, 3);
    }
    const r = await api('POST', `${ADMIN}/${template}/disable`, {
      expectedLiveRevision: live, requestId: stableRequestId(a, `disable:${loadCreds().server}:${template}:${live}`), note: flag(a, 'note'),
    });
    out('disable', { ...r, summary: `ปิดรายการบน Server แล้ว · release ${r.releaseId}` });
  },

  async rollback(a) {
    const template = flag(a, 'template', true)!;
    const revision = intFlag(a, 'revision', true)!;
    const live = expectedLive(a);
    const review = await api('GET', `${ADMIN}/${template}/revisions/${revision}`);
    if (!a.flags.yes) {
      out('rollback', {
        needsConfirmation: true, templateId: template, revision, liveRevision: review.liveRevision, changes: review.changesFromLive,
        summary: `ย้อน ${review.content.name} จากฉบับ ${review.liveRevision ?? '-'} กลับไปฉบับ ${revision} · ${changeLine(review.changesFromLive, review.liveRevision ?? 0)} — รันซ้ำพร้อม --yes เมื่อเจ้าของยืนยัน`,
      }, 3);
    }
    const r = await api('POST', `${ADMIN}/${template}/rollback`, {
      revision, expectedLiveRevision: live, requestId: stableRequestId(a, `rollback:${loadCreds().server}:${template}:${revision}:${live}`), note: flag(a, 'note'),
    });
    out('rollback', { ...r, summary: `ย้อนรุ่นบน Server แล้ว · release ${r.releaseId} · ฉบับ ${revision}` });
  },

  async catalog(a) {
    const program = flag(a, 'program', true)!;
    if (!isProgram(program)) throw new CliError(2, 'USAGE', `ไม่รู้จักโปรแกรม ${program}`);
    const version = intFlag(a, 'schema');
    const c = await api('GET', `${ADMIN}/catalog/${program}${version === undefined ? '' : `?schema=${version}`}`);
    out('catalog', { ...c, summary: `${PROGRAM_LABELS[program]}: ${c.items.length} รายการ · ข้อมูลรุ่น ${c.schemaVersion} · release ${c.releaseId} · ${c.mode === 'off' ? 'ปิดคลังกลางอยู่' : 'เปิดใช้'}` });
  },

  async grant(a) {
    const userId = intFlag(a, 'user-id', true)!;
    const program = flag(a, 'program', true)!;
    const r = await api('POST', `${ADMIN}/read-grants`, { userId, program, granted: !a.flags.revoke });
    out('grant', { ...r, summary: `${r.granted ? 'ให้' : 'ถอน'}สิทธิ์อ่านคลัง ${program} ของบัญชี ${userId} แล้ว` });
  },

  async 'import-legacy'(a) {
    const root = resolve(flag(a, 'programs') ?? join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'programs'));
    const inv = legacyInventory(root);
    if (!a.flags.apply) {
      out('import-legacy', { dryRun: true, ...inv, summary: inv.summary });
    }
    throw new CliError(2, 'USAGE', 'นำเข้าจริงต้องทำทีละรายการผ่าน tc draft --legacy หลังเจ้าของตัดสินรายการซ้ำ (ดู AGENT.md)');
  },
};

async function main() {
  const argv = process.argv.slice(2);
  const name = argv[0];
  if (!name || !commands[name]) {
    out('help', { commands: Object.keys(commands), summary: `คำสั่งที่มี: ${Object.keys(commands).join(', ')} — ดู tools/template-center/AGENT.md` }, name ? 2 : 0);
  }
  try {
    await commands[name](parseArgs(argv.slice(1)));
  } catch (e) {
    if (e instanceof CliError) out(name, { error: e.message, code: e.code, ...e.details, summary: e.message }, e.exitCode);
    out(name, { error: (e as Error).message, code: 'UNEXPECTED', summary: `เกิดข้อผิดพลาด: ${(e as Error).message}` }, 1);
  }
}

void main();
