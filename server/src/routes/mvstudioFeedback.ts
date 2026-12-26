import crypto from 'crypto';
import express, { Request, Response } from 'express';
import pool from '../db.js';
import { authenticate, AuthRequest, JWT_SECRET } from '../middleware/auth.js';
import { rateLimit } from '../middleware/rateLimit.js';
import { getFileSize, getObjectBuffer, getSignedFileUrl, uploadFile } from '../utils/s3.js';
import type { Db } from '../services/desktopAppAccess.js';

// MV Studio · ปุ่ม 💬 แจ้งปัญหา / เสนอความคิดเห็น — mount ที่ /api/mvstudio/feedback (routes/mvstudio.ts)
//   AI ของลูกค้าตอบในแอปก่อน · ส่งมาที่นี่เฉพาะเรื่องที่เป็นปัญหาของโปรแกรม และลูกค้ากด "ส่งให้ทีมงาน" เอง
//
//   POST /                 Bearer (บัญชีในแอป)  {requestId,kind,title,summary,steps,tried,userMessage,app,log,images[≤5]} → {id}
//                          บันทึก + รูปขึ้น S3 + อีเมลหาเจ้าของ พร้อมปุ่ม ตกลงแก้ / ไม่แก้
//   GET  /mine             Bearer                → [{id,title,kind,status,fixed_version}]  แอปบอกลูกค้าว่าแก้แล้วในรุ่นไหน
//   GET  /:id/decide?a=approve|reject&t=sig     → หน้ายืนยัน (ปุ่ม POST — กันตัวสแกนลิงก์ในอีเมลกดแทน)
//   POST /:id/decide       (ฟอร์มจากหน้าด้านบน)   → บันทึก approved / rejected
//   GET  /queue?status=approved   X-Feedback-Key → คิวงานให้ Claude ฝั่งผู้พัฒนา (รูปเป็นลิงก์ presign 1 ชม.)
//   POST /:id/status       X-Feedback-Key {status: fixing|fixed|approved, version?, notes?}
//   POST /release-request  X-Feedback-Key {version, notes?} → อีเมล "แก้แล้ว · กดปล่อยอัพเดท" (รุ่นนั้นอยู่ใน staging แล้ว)
//   GET  /release?v=&t=    → หน้ายืนยัน · POST /release → เปิดใช้ manifest ทั้งสองช่องพร้อมกันในฐานข้อมูล
//
//
//   Auto Motion Post (programs/vdo-eng-post) ใช้ระบบเดียวกัน: ส่ง product='vdo-eng-post' · /mine, /queue รับ ?product=
//   (ไม่ส่ง = mvstudio · queue รับ all) · release-request {product:'vdo-eng-post'} ตรวจ vdo-eng-post/staging/manifest.json
//   แล้วปล่อยลง program_live_release (migration 084) ซึ่ง feed อัปเดตกับปุ่มดาวน์โหลดบนเว็บอ่าน
//   Shopee Affiliate Auto (programs/shopee-affiliate-auto) เหมือนกัน: product='shopee-affiliate-auto' (คอลัมน์ product ขยายใน 091)
//
//   env: RESEND_API_KEY · FEEDBACK_EMAIL_TO (ค่าเริ่มต้น sangdaddad09@gmail.com) · FEEDBACK_EMAIL_FROM
//        FEEDBACK_ADMIN_KEY (≥16 ตัว · ไม่ตั้ง = ปิด endpoint ฝั่งผู้พัฒนา) · FEEDBACK_SECRET (ไม่ตั้ง = ใช้ JWT_SECRET)
//        MVSTUDIO_PUBLIC_API (โดเมน backend สำหรับลิงก์ในอีเมล)

export const MAX_IMAGES = 5;
export const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
const IMAGE_TYPES: Record<string, string> = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif' };
const TEXT_LIMITS = { title: 200, summary: 4000, steps: 4000, tried: 4000, userMessage: 4000, log: 20000 };
const STATUSES_BY_DEV = new Set(['approved', 'fixing', 'fixed']);
const VERSION_RE = /^(?:0|[1-9]\d{0,8})(?:\.(?:0|[1-9]\d{0,8})){2}$/;
const RELEASE_TTL = 24 * 3600;
const CHANNELS = ['app', 'pro'] as const;
type Channel = typeof CHANNELS[number];

export const PRODUCTS = {
  mvstudio: { name: 'MV Studio', fix: 'เปิด Claude Code ที่เครื่องคุณ แล้วพิมพ์ <b>/mv-studio-fixes</b>' },
  'vdo-eng-post': { name: 'Auto Motion Post', fix: 'เปิด Claude Code ใน repo trippleschool แล้วสั่งแก้เรื่องนี้ใน programs/vdo-eng-post' },
  'shopee-affiliate-auto': { name: 'Shopee Affiliate Auto', fix: 'เปิด Claude Code ใน repo trippleschool แล้วสั่งแก้เรื่องนี้ใน programs/shopee-affiliate-auto' },
} as const;
export type Product = keyof typeof PRODUCTS;
const MOTION = 'vdo-eng-post';
const SHOPEE = 'shopee-affiliate-auto';
/** Clients whose report names the program only in app.agent: Auto Motion Post 0.3.6, and programs using the
 *  shared widget (programs/desktop-feedback, what Thaimart sends today). Thaimart itself stays under mvstudio. */
const productOfAgent = (agent: unknown): Product | undefined => typeof agent !== 'string' ? undefined
  : agent.startsWith(PRODUCTS[MOTION].name) ? MOTION : agent.startsWith(PRODUCTS[SHOPEE].name) ? SHOPEE : undefined;
export const MOTION_MANIFEST = `${MOTION}/manifest.json`;
/** Single-channel programs with in-app updates: publish.py stages <app>/staging/manifest.json, the owner
 *  presses 🚀 ปล่อยอัพเดท, and program_live_release holds what the app and website read. Thaimart has no
 *  feedback tickets here (it is not in PRODUCTS), only releases. */
export const PROGRAM_APPS = {
  'vdo-eng-post': 'Auto Motion Post', 'affiliate-link-post': 'Thaimart Affiliate Auto', 'shopee-affiliate-auto': 'Shopee Affiliate Auto',
} as const;
export type ProgramApp = keyof typeof PROGRAM_APPS;
type ReleaseProduct = 'mvstudio' | ProgramApp;
export const THAIMART_MANIFEST = 'affiliate-link-post/manifest.json';
export const SHOPEE_MANIFEST = `${SHOPEE}/manifest.json`;

/** body.product / ?p= of a release: like productOf, plus the programs that only release. */
function releaseProductOf(v: unknown): ReleaseProduct | '' {
  if (typeof v === 'string' && Object.hasOwn(PROGRAM_APPS, v)) return v as ProgramApp;
  return productOf(v);
}
const releaseName = (p: ReleaseProduct) => p === 'mvstudio' ? PRODUCTS.mvstudio.name : PROGRAM_APPS[p];

/** ?product= / body.product · ไม่ส่ง = mvstudio · ค่าอื่น = '' (ปฏิเสธ) */
export function productOf(v: unknown): Product | '' {
  if (v === undefined || v === null || v === '') return 'mvstudio';
  return typeof v === 'string' && Object.hasOwn(PRODUCTS, v) ? v as Product : '';
}

/** A program's update feed and website download read the released manifest, else the legacy S3 object. */
export async function readMotionManifest(db: Db, legacy: FeedbackDeps['readObject'], key: string) {
  const app = (Object.keys(PROGRAM_APPS) as ProgramApp[]).find((a) => key === `${a}/manifest.json`);
  if (!app) return legacy(key);
  try {
    const { rows } = await db.query('SELECT manifest FROM program_live_release WHERE app = $1', [app]);
    if (rows.length) return Buffer.from(JSON.stringify(rows[0].manifest));
  } catch (error) {
    // A missing table (migration 084 not applied yet) must not take the product page and feed down.
    console.error(`[${app}] live release read failed, using S3:`, (error as Error)?.message);
  }
  return legacy(key);
}

/** true when `parts` is newer than the live manifest's version (no live manifest = newer). */
function newerThanLive(parts: number[], live: Buffer | null): boolean {
  if (!live) return true;
  let current: unknown;
  try { current = JSON.parse(live.toString('utf8'))?.latest; } catch { return false; }
  if (typeof current !== 'string' || !VERSION_RE.test(current)) return false;
  const prev = current.split('.').map(Number);
  const diff = parts.findIndex((x, i) => x !== prev[i]);
  return diff >= 0 && parts[diff] > prev[diff];
}

function releasePurpose(p: ReleaseProduct, v: string, d: string, e: string): string {
  // MV keeps its original purpose so release links already in the inbox stay valid.
  return p === 'mvstudio' ? `release:${v}:${d}:${e}` : `release:${p}:${v}:${d}:${e}`;
}

export async function readLiveManifest(db: Db, legacy: FeedbackDeps['readObject'], key: string) {
  const channel = CHANNELS.find(c => key === `mvstudio/${c}/manifest.json`);
  if (!channel) return legacy(key);
  const { rows } = await db.query('SELECT manifests FROM mvstudio_live_release WHERE singleton');
  return rows.length ? Buffer.from(JSON.stringify(rows[0].manifests[channel])) : legacy(key);
}
const QUEUE_URL_TTL_S = 60 * 60;

export type { Mail } from '../utils/resendMail.js';
import type { Mail } from '../utils/resendMail.js';
import { sendViaResend } from '../utils/resendMail.js';

export interface FeedbackDeps {
  putObject: (buf: Buffer, key: string, type: string) => Promise<void>;
  readObject: (key: string) => Promise<Buffer | null>;
  fileSize: (key: string) => Promise<number | null>;
  signUrl: (key: string, ttl: number) => Promise<string>;
  sendMail: (mail: Mail) => Promise<void>;
  config: () => { to: string; publicApi: string; secret: string; adminKey: string };
}

export function esc(s: unknown): string {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));
}

export function sign(secret: string, purpose: string): string {
  return crypto.createHmac('sha256', secret).update(purpose).digest('hex').slice(0, 40);
}

function signOk(secret: string, purpose: string, given: unknown): boolean {
  const want = Buffer.from(sign(secret, purpose));
  const got = Buffer.from(typeof given === 'string' ? given : '');
  return want.length === got.length && crypto.timingSafeEqual(want, got);
}

function clip(v: unknown, n: number): string {
  return typeof v === 'string' ? v.trim().slice(0, n) : '';
}

/** ตรวจรูปแนบ: ≤5 รูป · png/jpg/webp/gif · รูปละ ≤4 MB · ตรวจ magic bytes ด้วย ไม่เชื่อ type ที่ส่งมา */
export function parseImages(raw: unknown): { buf: Buffer; ext: string; type: string }[] | string {
  if (raw === undefined || raw === null) return [];
  if (!Array.isArray(raw)) return 'images ต้องเป็นรายการ';
  if (raw.length > MAX_IMAGES) return `แนบรูปได้ไม่เกิน ${MAX_IMAGES} รูป`;
  const out = [];
  for (const item of raw) {
    const type = typeof item?.type === 'string' ? item.type : '';
    const ext = IMAGE_TYPES[type];
    if (!ext || typeof item?.data !== 'string') return 'รองรับเฉพาะรูป png / jpg / webp / gif';
    const buf = Buffer.from(item.data, 'base64');
    if (!buf.length || buf.length > MAX_IMAGE_BYTES) return 'รูปละไม่เกิน 4 MB';
    const magic = buf.subarray(0, 12).toString('hex');
    const real = magic.startsWith('89504e47') ? 'png' : magic.startsWith('ffd8ff') ? 'jpg'
      : magic.startsWith('47494638') ? 'gif' : (magic.startsWith('52494646') && magic.slice(16, 24) === '57454250') ? 'webp' : '';
    if (real !== ext) return 'ไฟล์รูปไม่ถูกต้อง';
    out.push({ buf, ext, type });
  }
  return out;
}

function page(title: string, body: string): string {
  return `<!doctype html><html lang="th"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(title)}</title><style>body{font-family:system-ui,sans-serif;background:#121212;color:#eee;display:grid;place-items:center;min-height:100vh;margin:0;padding:16px}
main{max-width:520px;background:#1c1c1c;border:1px solid #333;border-radius:14px;padding:28px}h1{font-size:20px;margin:0 0 12px}
button{font:inherit;font-weight:700;border:0;border-radius:10px;padding:12px 22px;cursor:pointer;background:#06c755;color:#fff}
button.no{background:#444}p{line-height:1.6;color:#ccc}</style></head><body><main>${body}</main></body></html>`;
}

function button(href: string, label: string, color: string): string {
  return `<a href="${esc(href)}" style="display:inline-block;background:${color};color:#fff;text-decoration:none;font-weight:700;padding:12px 22px;border-radius:10px;margin:0 8px 8px 0">${esc(label)}</a>`;
}

function section(label: string, text: string, pre = false): string {
  if (!text) return '';
  const body = pre
    ? `<pre style="white-space:pre-wrap;background:#f4f4f4;padding:10px;border-radius:8px;font-size:12px">${esc(text)}</pre>`
    : `<p style="white-space:pre-wrap;margin:4px 0 0">${esc(text)}</p>`;
  return `<h3 style="margin:18px 0 0;font-size:15px">${esc(label)}</h3>${body}`;
}

export function mvstudioFeedbackHandlers(db: Db, deps: FeedbackDeps) {
  function adminOk(req: Request, res: Response): boolean {
    const key = deps.config().adminKey;
    const given = String(req.headers['x-feedback-key'] ?? '');
    if (key.length < 16) {
      res.status(503).json({ error: 'FEEDBACK_ADMIN_KEY not configured' });
      return false;
    }
    if (Buffer.byteLength(given) !== Buffer.byteLength(key) || !crypto.timingSafeEqual(Buffer.from(given), Buffer.from(key))) {
      res.status(403).json({ error: 'forbidden' });
      return false;
    }
    return true;
  }

  async function create(req: AuthRequest, res: Response) {
    try {
      const b = req.body ?? {};
      const kind = b.kind === 'idea' ? 'idea' : b.kind === 'bug' ? 'bug' : '';
      let title = clip(b.title, TEXT_LIMITS.title);
      if (!kind || !title) return res.status(400).json({ error: 'ต้องมีประเภทและหัวข้อ', code: 'INVALID_INPUT' });
      const images = parseImages(b.images);
      if (typeof images === 'string') return res.status(400).json({ error: images, code: 'INVALID_IMAGES' });
      const app = typeof b.app === 'object' && b.app ? b.app : {};
      const product = (b.product === undefined && productOfAgent(app.agent)) || productOf(b.product);
      if (!product) return res.status(400).json({ error: 'ไม่รู้จักโปรแกรมนี้', code: 'INVALID_PRODUCT' });
      const name = PRODUCTS[product].name;
      // 0.3.6 put the name in the title too; the subject already carries it.
      if (title.startsWith(`[${name}]`)) title = title.slice(name.length + 2).trim() || title;
      const report = {
        summary: clip(b.summary, TEXT_LIMITS.summary),
        steps: clip(b.steps, TEXT_LIMITS.steps),
        tried: clip(b.tried, TEXT_LIMITS.tried),
        userMessage: clip(b.userMessage, TEXT_LIMITS.userMessage),
        log: clip(b.log, TEXT_LIMITS.log),
        app: { version: clip(app.version, 32), pro: clip(app.pro, 32), os: clip(app.os, 80), agent: clip(app.agent, 40) },
      };
      const requestId = b.requestId;
      if (!requestId) {
        return res.status(426).json({ error: `กรุณาอัปเดต ${name} โดยปิดและเปิดโปรแกรมใหม่ แล้วแจ้งปัญหาอีกครั้ง` });
      }
      if (typeof requestId !== 'string' || !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(requestId)) {
        return res.status(400).json({ error: 'Invalid requestId' });
      }
      const ins = await db.query(
        `INSERT INTO mvstudio_feedback (user_id, email, kind, title, report, request_id, product, sending_until)
         VALUES ($1, $2, $3, $4, $5, $6, $7, NOW() + INTERVAL '5 minutes')
         ON CONFLICT (user_id, request_id) DO NOTHING RETURNING id`,
        [req.userId ?? null, req.userEmail ?? null, kind, title, JSON.stringify(report), requestId, product],
      );
      let id = ins.rows[0]?.id as number;
      if (!id) {
        // Only one client can take over after a failed delivery or a crashed process.
        const claimed = await db.query(
          `UPDATE mvstudio_feedback SET sending_until = NOW() + INTERVAL '5 minutes'
           WHERE user_id = $1 AND request_id = $2 AND notified_at IS NULL AND status = 'new'
             AND (sending_until IS NULL OR sending_until < NOW()) RETURNING id, report`,
          [req.userId, requestId],
        );
        if (!claimed.rows.length) {
          const prior = await db.query(
            `SELECT id FROM mvstudio_feedback WHERE user_id = $1 AND request_id = $2
               AND (notified_at IS NOT NULL OR status <> 'new')`, [req.userId, requestId]);
          if (prior.rows.length) return res.json({ id: prior.rows[0].id });
          return res.status(409).json({ error: 'กำลังส่งรายงานนี้อยู่ กรุณารอสักครู่แล้วลองอีกครั้ง' });
        }
        id = claimed.rows[0].id;
        // Retries must match the original, even when the local log has rotated.
        Object.assign(report, claimed.rows[0].report);
      }
      const keys: string[] = [];
      try {
        for (const [i, img] of images.entries()) {
          const key = `${product}/feedback/${id}/${i + 1}.${img.ext}`;
          await deps.putObject(img.buf, key, img.type);
          keys.push(key);
        }
        if (keys.length) await db.query('UPDATE mvstudio_feedback SET image_keys = $2 WHERE id = $1', [id, keys]);
      } catch (error) {
        // Never discard a previously stored report when an upload retry fails.
        if (ins.rows.length) await db.query('DELETE FROM mvstudio_feedback WHERE id = $1', [id]);
        else await db.query('UPDATE mvstudio_feedback SET sending_until = NULL WHERE id = $1', [id]);
        throw error;
      }

      const cfg = deps.config();
      const link = (a: string) => `${cfg.publicApi}/api/mvstudio/feedback/${id}/decide?a=${a}&t=${sign(cfg.secret, `decide:${id}:${a}`)}`;
      const head = kind === 'bug' ? '🐞 แจ้งปัญหา' : '💡 ความคิดเห็น';
      const html = `<div style="font-family:system-ui,sans-serif;max-width:640px;color:#222">
<h2 style="margin:0 0 4px">${head} #${id}: ${esc(title)}</h2>
<p style="color:#666;margin:0">จาก ${esc(req.userEmail || '-')} · ${name} ${esc(report.app.version || '?')}${report.app.pro ? ` · Pro ${esc(report.app.pro)}` : ''} · ${esc(report.app.os || '?')} · AI: ${esc(report.app.agent || '?')}</p>
${section('ลูกค้าพิมพ์ว่า', report.userMessage)}${section('สรุปจาก AI ของลูกค้า', report.summary)}
${section('ขั้นตอนที่ทำให้เกิด', report.steps)}${section('AI ลองแล้ว / ทำไมแก้เองไม่ได้', report.tried)}
${section('log', report.log, true)}${keys.length ? `<p>📎 รูปแนบ ${keys.length} รูป (ดูในไฟล์แนบ)</p>` : ''}
<div style="margin-top:22px">${button(link('approve'), '✅ ตกลงแก้', '#06c755')}${button(link('reject'), '❌ ไม่แก้', '#777')}</div>
<p style="color:#888;font-size:12px">กดตกลงแล้ว ${PRODUCTS[product].fix} เพื่อให้ไปแก้ เสร็จแล้วจะมีอีเมลให้กดปล่อยอัพเดท</p></div>`;
      try {
        await deps.sendMail({
          deliveryKey: `${product === 'mvstudio' ? 'mv' : product}-feedback-${id}-${requestId.toLowerCase()}`,
          to: cfg.to,
          subject: `[${name}] ${head} #${id}: ${title}`,
          html,
          attachments: images.map((img, i) => ({ filename: `${id}-${i + 1}.${img.ext}`, content: img.buf.toString('base64') })),
        });
      } catch (error) {
        await db.query('UPDATE mvstudio_feedback SET sending_until = NULL WHERE id = $1', [id]);
        console.error('[mvstudio feedback] email failed:', id, (error as Error)?.message);
        return res.status(503).json({ error: 'บันทึกรายงานแล้ว แต่ยังส่งอีเมลไม่ได้ กรุณากดส่งอีกครั้ง', id });
      }
      await db.query('UPDATE mvstudio_feedback SET notified_at = NOW(), sending_until = NULL WHERE id = $1', [id]);
      return res.json({ id });
    } catch (error) {
      console.error('[mvstudio feedback] create error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function mine(req: AuthRequest, res: Response) {
    try {
      // No ?product= = every report of this account, as before: Auto Motion Post 0.3.6 asks without one
      // (and shows only the ids it sent itself). Newer clients ask for their own product.
      const product = req.query?.product === undefined ? 'all' : productOf(req.query.product);
      if (!product) return res.status(400).json({ error: 'ไม่รู้จักโปรแกรมนี้', code: 'INVALID_PRODUCT' });
      const r = await db.query(
        `SELECT id, kind, title, status, fixed_version, created_at, product FROM mvstudio_feedback
         WHERE user_id = $1 AND ($2::varchar = 'all' OR product = $2::varchar) ORDER BY created_at DESC LIMIT 50`,
        [req.userId, product],
      );
      res.set('Cache-Control', 'no-store');
      return res.json(r.rows);
    } catch (error) {
      console.error('[mvstudio feedback] mine error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function decidePage(req: Request, res: Response) {
    const id = Number(req.params.id);
    const a = req.query.a === 'approve' ? 'approve' : req.query.a === 'reject' ? 'reject' : '';
    if (!Number.isInteger(id) || !a || !signOk(deps.config().secret, `decide:${id}:${a}`, req.query.t)) {
      return res.status(403).send(page('ลิงก์ไม่ถูกต้อง', '<h1>ลิงก์ไม่ถูกต้อง</h1>'));
    }
    const r = await db.query('SELECT title, status, product FROM mvstudio_feedback WHERE id = $1', [id]).catch(() => null);
    const row = r?.rows[0];
    if (!row) return res.status(404).send(page('ไม่พบ', '<h1>ไม่พบเรื่องนี้</h1>'));
    const verb = a === 'approve' ? '✅ ตกลงแก้' : '❌ ไม่แก้';
    const name = PRODUCTS[productOf(row.product) || 'mvstudio'].name;
    return res.send(page(verb, `<h1>${verb} · ${esc(name)} #${id}</h1><p>${esc(row.title)}</p><p>สถานะตอนนี้: ${esc(row.status)}</p>
<form method="post"><input type="hidden" name="a" value="${a}"><input type="hidden" name="t" value="${esc(req.query.t)}">
<button class="${a === 'approve' ? '' : 'no'}">ยืนยัน ${verb}</button></form>`));
  }

  async function decide(req: Request, res: Response) {
    try {
      const id = Number(req.params.id);
      const a = req.body?.a === 'approve' ? 'approve' : req.body?.a === 'reject' ? 'reject' : '';
      if (!Number.isInteger(id) || !a || !signOk(deps.config().secret, `decide:${id}:${a}`, req.body?.t)) {
        return res.status(403).send(page('ลิงก์ไม่ถูกต้อง', '<h1>ลิงก์ไม่ถูกต้อง</h1>'));
      }
      const status = a === 'approve' ? 'approved' : 'rejected';
      const r = await db.query(
        `UPDATE mvstudio_feedback SET status = $2, decided_at = NOW()
         WHERE id = $1 AND status = 'new' AND created_at > NOW() - INTERVAL '30 days' RETURNING id, product`,
        [id, status],
      );
      if (!r.rows.length) return res.send(page('เปลี่ยนไม่ได้', `<h1>#${id} ตัดสินใจแล้วหรือลิงก์หมดอายุ</h1>`));
      const fix = PRODUCTS[productOf(r.rows[0].product) || 'mvstudio'].fix;
      const next = a === 'approve'
        ? `<p>${fix} — แก้เสร็จจะมีอีเมลให้กดปล่อยอัพเดท</p>`
        : '<p>บันทึกแล้ว ไม่แก้เรื่องนี้</p>';
      return res.send(page('บันทึกแล้ว', `<h1>บันทึกแล้ว · #${id} ${a === 'approve' ? '✅ ตกลงแก้' : '❌ ไม่แก้'}</h1>${next}`));
    } catch (error) {
      console.error('[mvstudio feedback] decide error:', error);
      return res.status(500).send(page('ผิดพลาด', '<h1>เกิดข้อผิดพลาด ลองใหม่</h1>'));
    }
  }

  async function queue(req: Request, res: Response) {
    if (!adminOk(req, res)) return;
    try {
      const status = typeof req.query.status === 'string' ? req.query.status : 'approved';
      // /mv-studio-fixes reads the queue without ?product=: it must keep seeing MV Studio only.
      const product = req.query.product === 'all' ? 'all' : productOf(req.query.product);
      if (!product) return res.status(400).json({ error: 'product ต้องเป็น mvstudio | vdo-eng-post | shopee-affiliate-auto | all' });
      const r = await db.query(
        `SELECT id, kind, title, email, report, image_keys, status, fixed_version, created_at, product
         FROM mvstudio_feedback WHERE status = $1 AND ($2::varchar = 'all' OR product = $2::varchar) ORDER BY created_at LIMIT 50`,
        [status, product],
      );
      const rows = [];
      for (const row of r.rows) {
        const images = [];
        for (const key of row.image_keys ?? []) images.push(await deps.signUrl(key, QUEUE_URL_TTL_S));
        rows.push({ ...row, image_keys: undefined, images });
      }
      return res.json(rows);
    } catch (error) {
      console.error('[mvstudio feedback] queue error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function setStatus(req: Request, res: Response) {
    if (!adminOk(req, res)) return;
    try {
      const id = Number(req.params.id);
      const status = String(req.body?.status ?? '');
      const version = clip(req.body?.version, 32);
      if (!Number.isInteger(id) || !STATUSES_BY_DEV.has(status) || (status === 'fixed' && !VERSION_RE.test(version))) {
        return res.status(400).json({ error: 'status ต้องเป็น approved|fixing|fixed (fixed ต้องมี version x.y.z)' });
      }
      const r = await db.query(
        `UPDATE mvstudio_feedback SET status = $2::varchar,
           fixed_version = CASE WHEN $2::varchar = 'fixed' THEN $3::varchar ELSE NULL END,
           fix_notes = COALESCE(NULLIF($4, ''), fix_notes),
           fixed_at = CASE WHEN $2::varchar = 'fixed' THEN NOW() ELSE NULL END
         WHERE id = $1 AND (status IN ('approved','fixing','fixed') OR (status = 'new' AND $2::varchar = 'approved'))
         RETURNING id, status`,
        [id, status, version || null, clip(req.body?.notes, 4000)],
      );
      if (!r.rows.length) return res.status(409).json({ error: 'ไม่พบรายงานหรือสถานะปัจจุบันไม่อนุญาตให้เปลี่ยน' });
      return res.json(r.rows[0]);
    } catch (error) {
      console.error('[mvstudio feedback] status error:', error);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function candidate(version: string) {
    const parts = version.split('.').map(Number);
    const manifests = {} as Record<Channel, unknown>;
    let buildId: string | undefined;
    const hash = crypto.createHash('sha256');
    for (const channel of CHANNELS) {
      const prefix = `mvstudio/${channel}`;
      const raw = await deps.readObject(`${prefix}/staging/manifest.json`);
      if (!raw) return null;
      let m;
      try { m = JSON.parse(raw.toString('utf8')); } catch { return null; }
      const name = channel === 'app' ? 'MV-Studio' : 'MV-Studio-Pro';
      if (m?.latest !== version || m.exeKey || !/^[0-9a-f]{64}$/.test(m.sha256) ||
          m.key !== `${prefix}/${version}/${m.sha256}/${name}-${version}.zip` ||
          !Number.isSafeInteger(m.size) || m.size <= 0 || await deps.fileSize(m.key) !== m.size) return null;
      if (!newerThanLive(parts, await readLiveManifest(db, deps.readObject, `${prefix}/manifest.json`))) return null;
      if (!/^[0-9a-f]{32}$/.test(m.build_id) || (buildId && buildId !== m.build_id)) return null;
      buildId = m.build_id;
      manifests[channel] = m;
      hash.update(raw).update('\n');
    }
    return { manifests, parts, digest: hash.digest('hex') };
  }

  /** manifest.setup (Shopee's publish.py): the .exe a new customer downloads. Named = must be uploaded whole. */
  async function setupReady(app: ProgramApp, version: string, setup: unknown): Promise<boolean> {
    if (setup === undefined) return true;
    const { key, name, sha256, size } = (setup ?? {}) as Record<string, unknown>;
    return typeof name === 'string' && /^[A-Za-z0-9._-]+\.exe$/.test(name)
      && typeof sha256 === 'string' && /^[0-9a-f]{64}$/.test(sha256)
      && key === `${app}/${version}/${sha256}/${name}`
      && Number.isSafeInteger(size) && (size as number) > 0 && await deps.fileSize(key) === size;
  }

  /** A single-channel program: build.py's manifest, uploaded by publish.py to <app>/staging. */
  async function programCandidate(app: ProgramApp, version: string) {
    const parts = version.split('.').map(Number);
    const raw = await deps.readObject(`${app}/staging/manifest.json`);
    if (!raw) return null;
    let m;
    try { m = JSON.parse(raw.toString('utf8')); } catch { return null; }
    if (m?.latest !== version || m.exeKey || typeof m.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(m.sha256) ||
        m.key !== `${app}/${version}/${m.sha256}/${app}-${version}.zip` ||
        !Number.isSafeInteger(m.size) || m.size <= 0 || await deps.fileSize(m.key) !== m.size) return null;
    if (!(await setupReady(app, version, m.setup))) return null;
    if (!newerThanLive(parts, await readMotionManifest(db, deps.readObject, `${app}/manifest.json`))) return null;
    return { manifest: m, parts, digest: crypto.createHash('sha256').update(raw).digest('hex') };
  }

  function staged(p: ReleaseProduct, version: string) {
    return p === 'mvstudio' ? candidate(version) : programCandidate(p, version);
  }

  function validRelease(fields: Record<string, unknown> | undefined) {
    const { v, d, e, t } = fields ?? {};
    const p = releaseProductOf(fields?.p);
    if (!p || typeof v !== 'string' || !VERSION_RE.test(v) || typeof d !== 'string' || !/^[a-f0-9]{64}$/.test(d) ||
        typeof e !== 'string' || !/^\d{10}$/.test(e) || Number(e) <= Date.now() / 1000 ||
        !signOk(deps.config().secret, releasePurpose(p, v, d, e), t)) return null;
    return { p, v, d, e, t: String(t) };
  }

  async function releaseRequest(req: Request, res: Response) {
    if (!adminOk(req, res)) return;
    try {
      const version = clip(req.body?.version, 32);
      const p = releaseProductOf(req.body?.product);
      if (!VERSION_RE.test(version) || !p) return res.status(400).json({ error: 'version x.y.z · product mvstudio|vdo-eng-post|affiliate-link-post|shopee-affiliate-auto' });
      const name = releaseName(p);
      const ready = await staged(p, version);
      if (!ready) {
        return res.status(409).json({ error: p === 'mvstudio'
          ? `ตรวจสอบว่า App และ Pro รุ่น ${version} ใหม่กว่าตัวจริง และอัปโหลดครบทั้งคู่`
          : `ตรวจสอบว่า ${name} รุ่น ${version} ใหม่กว่าตัวจริง และ publish.py --go อัปโหลดครบแล้ว` });
      }
      const r = await db.query(
        `SELECT id, kind, title, fix_notes FROM mvstudio_feedback
         WHERE status = 'fixed' AND fixed_version = $1 AND product = $2 ORDER BY id`,
        [version, p],
      );
      const cfg = deps.config();
      const e = String(Math.floor(Date.now() / 1000) + RELEASE_TTL);
      const d = ready.digest;
      const link = `${cfg.publicApi}/api/mvstudio/feedback/release?${p === 'mvstudio' ? '' : `p=${p}&`}v=${version}&d=${d}&e=${e}&t=${sign(cfg.secret, releasePurpose(p, version, d, e))}`;
      const items = r.rows.map((x) => `<li><b>#${x.id} ${esc(x.title)}</b>${x.fix_notes ? `<br><span style="white-space:pre-wrap">${esc(x.fix_notes)}</span>` : ''}</li>`).join('');
      await deps.sendMail({
        to: cfg.to,
        subject: `[${name}] แก้แล้ว · พร้อมปล่อยรุ่น ${version}`,
        html: `<div style="font-family:system-ui,sans-serif;max-width:640px;color:#222"><h2>แก้แล้ว · ${esc(name)} รุ่น ${esc(version)} รอปล่อย</h2>
<ul>${items || '<li>(ไม่มีรายการผูกกับรุ่นนี้)</li>'}</ul>${section('หมายเหตุ', clip(req.body?.notes, 4000))}
<p>ลิงก์ยืนยันใช้ได้ 24 ชั่วโมง ลูกค้าจะได้รับอัปเดตหลังยืนยัน</p>${button(link, '🚀 ปล่อยอัพเดท', '#ff9a1f')}</div>`,
      });
      return res.json({ ok: true, items: r.rows.length });
    } catch (error) {
      console.error('[mvstudio feedback] release-request error:', (error as Error)?.message);
      return res.status(500).json({ error: 'Server error' });
    }
  }

  async function releasePage(req: Request, res: Response) {
    const fields = validRelease(req.query);
    if (!fields) return res.status(403).send(page('ไม่ถูกต้อง', '<h1>ลิงก์ไม่ถูกต้องหรือหมดอายุ</h1>'));
    const { p, v, d, e, t } = fields;
    return res.send(page('ปล่อยอัพเดท', `<h1>🚀 ปล่อยอัพเดท ${esc(releaseName(p))} ${esc(v)}</h1>
<p>กดแล้วลูกค้าทุกคนจะได้รุ่นนี้ตอนเปิดโปรแกรมครั้งถัดไป</p>
<form method="post"><input type="hidden" name="p" value="${p}"><input type="hidden" name="v" value="${esc(v)}"><input type="hidden" name="d" value="${d}"><input type="hidden" name="e" value="${e}"><input type="hidden" name="t" value="${esc(t)}">
<button style="background:#ff9a1f">ยืนยันปล่อยอัพเดท</button></form>`));
  }

  async function release(req: Request, res: Response) {
    try {
      const fields = validRelease(req.body);
      if (!fields) return res.status(403).send(page('ไม่ถูกต้อง', '<h1>ลิงก์ไม่ถูกต้องหรือหมดอายุ</h1>'));
      const { p, v, d } = fields;
      const ready = await staged(p, v);
      if (!ready || ready.digest !== d) {
        return res.status(409).send(page('ยังไม่พร้อม', '<h1>ชุดไฟล์เปลี่ยนไป ไม่ครบ หรือปล่อยรุ่นนี้แล้ว</h1>'));
      }
      if (p !== 'mvstudio') return await releaseProgram(res, p, v, ready.parts, (ready as { manifest: unknown }).manifest);
      // One SQL statement commits both feeds and the matching tickets. Concurrent releases
      // serialize on the singleton row, and a slower request cannot undo a newer release.
      const result = await db.query(
        `WITH promoted AS (
           INSERT INTO mvstudio_live_release (version_parts, manifests) VALUES ($1::integer[], $2::jsonb)
           ON CONFLICT (singleton) DO UPDATE SET version_parts = EXCLUDED.version_parts,
             manifests = EXCLUDED.manifests, released_at = NOW()
           WHERE mvstudio_live_release.version_parts < EXCLUDED.version_parts RETURNING singleton
         ), closed AS (
           UPDATE mvstudio_feedback SET status = 'released', released_at = NOW()
           WHERE status = 'fixed' AND fixed_version = $3 AND product = 'mvstudio' AND EXISTS (SELECT FROM promoted)
         ) SELECT singleton FROM promoted`,
        [ready.parts, JSON.stringify((ready as { manifests: unknown }).manifests), v],
      );
      if (!result.rows.length) return res.status(409).send(page('ซ้ำ', '<h1>ปล่อยรุ่นนี้หรือรุ่นใหม่กว่าแล้ว</h1>'));
      return res.send(page('ปล่อยแล้ว', `<h1>✅ ปล่อย MV Studio ${esc(v)} แล้ว</h1><p>App + Pro พร้อมอัปเดต</p>`));
    } catch (error) {
      console.error('[mvstudio feedback] release error:', error);
      return res.status(500).send(page('ผิดพลาด', '<h1>เกิดข้อผิดพลาด ลองใหม่</h1>'));
    }
  }

  /** Same rules as MV's pair, one manifest: never moves the live version backwards, closes only this product's tickets. */
  async function releaseProgram(res: Response, p: ProgramApp, v: string, parts: number[], manifest: unknown) {
    const result = await db.query(
      `WITH promoted AS (
         INSERT INTO program_live_release (app, version_parts, manifest) VALUES ($4::varchar, $1::integer[], $2::jsonb)
         ON CONFLICT (app) DO UPDATE SET version_parts = EXCLUDED.version_parts,
           manifest = EXCLUDED.manifest, released_at = NOW()
         WHERE program_live_release.version_parts < EXCLUDED.version_parts RETURNING app
       ), closed AS (
         UPDATE mvstudio_feedback SET status = 'released', released_at = NOW()
         WHERE status = 'fixed' AND fixed_version = $3 AND product = $4::varchar AND EXISTS (SELECT FROM promoted)
       ) SELECT app FROM promoted`,
      [parts, JSON.stringify(manifest), v, p],
    );
    if (!result.rows.length) return res.status(409).send(page('ซ้ำ', '<h1>ปล่อยรุ่นนี้หรือรุ่นใหม่กว่าแล้ว</h1>'));
    return res.send(page('ปล่อยแล้ว', `<h1>✅ ปล่อย ${esc(releaseName(p))} ${esc(v)} แล้ว</h1><p>ลูกค้าได้รุ่นนี้ตอนเปิดโปรแกรมครั้งถัดไป</p>`));
  }

  return { create, mine, decidePage, decide, queue, setStatus, releaseRequest, releasePage, release };
}


const handlers = mvstudioFeedbackHandlers(pool, {
  putObject: (buf, key, type) => uploadFile(buf, key, type),
  readObject: getObjectBuffer,
  fileSize: getFileSize,
  signUrl: (key, ttl) => getSignedFileUrl(key, ttl),
  sendMail: sendViaResend,
  config: () => ({
    to: process.env.FEEDBACK_EMAIL_TO || 'sangdaddad09@gmail.com',
    publicApi: (process.env.MVSTUDIO_PUBLIC_API || 'https://be-production-0eef4.up.railway.app').replace(/\/$/, ''),
    secret: process.env.FEEDBACK_SECRET || JWT_SECRET,
    adminKey: process.env.FEEDBACK_ADMIN_KEY || '',
  }),
});

const router = express.Router();
router.use((_req, res, next) => {
  res.set('Cache-Control', 'no-store');
  res.set('Referrer-Policy', 'strict-origin');
  res.set('X-Frame-Options', 'DENY');
  next();
});
// ลูกค้าส่งได้ 10 เรื่อง / ชม. ต่อบัญชี · หน้าในอีเมลจำกัดต่อ IP
const createLimiter = rateLimit({ windowMs: 60 * 60 * 1000, max: 10, keyBy: (req) => `mvfb:${req.userId ?? req.ip}`, message: 'ส่งถี่เกินไป รอสักครู่แล้วลองใหม่' });
const pageLimiter = rateLimit({ windowMs: 15 * 60 * 1000, max: 60, message: 'ถี่เกินไป รอสักครู่' });
const form = express.urlencoded({ extended: false, limit: '8kb' });

router.post('/', authenticate, createLimiter, handlers.create);
router.get('/mine', authenticate, handlers.mine);
router.get('/queue', handlers.queue);
router.post('/release-request', handlers.releaseRequest);
router.get('/release', pageLimiter, handlers.releasePage);
router.post('/release', pageLimiter, form, handlers.release);
router.get('/:id/decide', pageLimiter, handlers.decidePage);
router.post('/:id/decide', pageLimiter, form, handlers.decide);
router.post('/:id/status', handlers.setStatus);

export default router;
