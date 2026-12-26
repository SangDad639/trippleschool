/**
 * คลัง Template กลาง — เส้นทาง HTTP (docs/template-center/PLAN.md "API")
 *
 *   /api/admin/template-center/*      ผู้ดูแล (CLI tools/template-center ของ Agent เรียก) — ร่าง ตรวจ เผยแพร่ ปิด ย้อนรุ่น
 *   /api/template-center/v1/catalog/*  โปรแกรมลูกค้า — อ่านรายการที่เผยแพร่ของโปรแกรมตัวเอง + ภาพตัวอย่าง
 *
 * ไฟล์นี้ไม่ import db.ts / s3.ts — index.ts ส่ง pg + S3 เข้ามา, ระบบทดสอบส่ง PGlite + โฟลเดอร์
 * (scripts/template-center-sandbox.ts) จึงทดสอบครบได้โดยไม่แตะฐานข้อมูลจริง
 */
import { Router, type Request, type Response, type NextFunction } from 'express';
import jwt from 'jsonwebtoken';
import multer from 'multer';
import { authenticate, JWT_SECRET, type AuthRequest } from '../middleware/auth.js';
import { rateLimit } from '../middleware/rateLimit.js';
import { isProgram, parseCatalogSchema, CATALOG_SCHEMA_MAX, ASSET_ID_RE, TEMPLATE_ID_RE } from '../services/templateCatalog/schema.js';
import { AssetError, MAX_UPLOAD_BYTES, type BlobStore, type Transcode } from '../services/templateCatalog/assets.js';
import {
  CatalogError, type Actor, type TxDb,
  uploadAsset, saveDraft, listTemplates, getTemplate, reviewRevision, publish, disable, rollback, setReadGrant, listLegacyMap,
} from '../services/templateCatalog/service.js';
import { buildCatalog, catalogAsset, checkCatalogAccess, type CatalogDeps } from '../services/templateCatalog/catalog.js';
import { deviceIdHeader } from '../services/desktopAppAccess.js';

export interface TemplateCatalogDeps extends CatalogDeps {
  db: TxDb;
  store: BlobStore;
  transcode: Transcode;
  /** ผู้มีสิทธิ์เผยแพร่ (id หรืออีเมล ตัวพิมพ์เล็ก) — ว่าง = ไม่มีใครเผยแพร่ได้ · ตั้งจาก TEMPLATE_CENTER_PUBLISHERS */
  publishers(): string[];
}

type Handler = (req: AuthRequest, res: Response) => Promise<unknown>;

function send(res: Response, err: unknown) {
  if (err instanceof CatalogError) return res.status(err.status).json({ error: err.message, code: err.code, ...err.details });
  if (err instanceof AssetError) return res.status(err.status).json({ error: err.message, code: err.code });
  console.error('[template-center] unexpected error:', (err as Error)?.message);
  return res.status(500).json({ error: 'Server error', code: 'SERVER_ERROR' });
}

/** async handler ใน Express 4: error ที่หลุดต้องตอบเอง ไม่งั้นเป็น unhandled rejection */
export const wrap = (fn: Handler) => (req: Request, res: Response) => {
  fn(req as AuthRequest, res).then((body) => {
    if (body !== undefined && !res.headersSent) res.json(body);
  }).catch((err) => send(res, err));
};

export function templateCatalogRouters(deps: TemplateCatalogDeps) {
  const admin = Router();
  const catalog = Router();
  const upload = multer({ storage: multer.memoryStorage(), limits: { fileSize: MAX_UPLOAD_BYTES, files: 1 } });

  const claimsOf = (req: Request) => {
    const c = jwt.decode(req.headers.authorization?.replace('Bearer ', '') ?? '');
    return c && typeof c === 'object' ? c : {};
  };

  /**
   * สิทธิ์แอดมินตรวจจาก DB ทุกคำขอ (token อายุ 7 วัน — ถอดสิทธิ์แล้วต้องหมดผลทันที)
   * ไม่รับ token ของโปรแกรม desktop (มี claim app) · ผู้เผยแพร่ต้องอยู่ใน TEMPLATE_CENTER_PUBLISHERS (ว่าง = ไม่มีใครเผยแพร่ได้)
   */
  const requireCatalogAdmin = async (req: AuthRequest, res: Response, next: NextFunction) => {
    try {
      if (claimsOf(req).app) return res.status(403).json({ error: 'ใช้ token ของโปรแกรมกับเครื่องมือผู้ดูแลไม่ได้', code: 'ADMIN_REQUIRED' });
      const r = await deps.db.query(`SELECT id, email, is_admin, is_super_admin FROM users WHERE id = $1`, [req.userId]);
      const u = r.rows[0];
      if (!u || !(u.is_admin === true || u.is_super_admin === true)) {
        return res.status(403).json({ error: 'ต้องใช้บัญชีผู้ดูแล', code: 'ADMIN_REQUIRED' });
      }
      const allowed = deps.publishers();
      const canPublish = allowed.includes(String(u.id)) || allowed.includes(String(u.email).toLowerCase());
      (req as AuthRequest & { actor?: Actor }).actor = { userId: u.id, canPublish };
      next();
    } catch (err) {
      send(res, err);
    }
  };
  const actor = (req: AuthRequest) => (req as AuthRequest & { actor: Actor }).actor;

  admin.use((_req, res, next) => {
    res.set('Cache-Control', 'no-store');
    next();
  });
  // จำกัดตาม IP ก่อนตรวจ token/DB (กันยิง token ปลอมรัว ๆ) แล้วจำกัดตามบัญชีอีกชั้น
  admin.use(rateLimit({ windowMs: 60_000, max: 300, keyBy: (req) => 'tc-admin-ip:' + req.ip }));
  admin.use(authenticate, requireCatalogAdmin);
  admin.use(rateLimit({ windowMs: 60_000, max: 120, keyBy: (req) => 'tc-admin:' + String(req.userId) }));

  admin.get('/whoami', wrap(async (req) => ({ userId: actor(req).userId, canDraft: true, canPublish: actor(req).canPublish })));

  /**
   * token สำหรับ CLI ของ Agent: ใช้ได้เฉพาะ /api/admin/template-center (isAdmin=false ใน claim จึงผ่าน requireAdmin
   * ของ route ผู้ดูแลอื่นไม่ได้) — CLI เก็บเฉพาะ token นี้ ไม่เก็บ token ผู้ดูแลเต็มระบบ
   */
  admin.post('/cli-token', wrap(async (req) => {
    const r = await deps.db.query(`SELECT id, email FROM users WHERE id = $1`, [req.userId]);
    const token = jwt.sign({ userId: r.rows[0].id, email: r.rows[0].email, isAdmin: false, scope: 'template-center' }, JWT_SECRET, { expiresIn: '7d' });
    return { token, scope: 'template-center', expiresIn: '7d', canPublish: actor(req).canPublish };
  }));

  /** ภาพตัวอย่างให้ผู้ดูแลเปิดดูก่อนยืนยันว่าส่งถึงลูกค้าได้ */
  admin.get('/assets/:assetId', wrap(async (req, res) => {
    if (!ASSET_ID_RE.test(req.params.assetId)) throw new CatalogError(404, 'ASSET', 'ไม่พบภาพ');
    const row = (await deps.db.query(`SELECT object_key, mime FROM template_center_assets WHERE id = $1 AND kind = 'preview'`, [req.params.assetId])).rows[0];
    const buf = row ? await deps.store.get(row.object_key) : null;
    if (!buf) throw new CatalogError(404, 'ASSET', 'ไม่พบภาพ');
    res.set({ 'Content-Type': row.mime, 'X-Content-Type-Options': 'nosniff' });
    res.send(buf);
    return undefined;
  }));

  admin.post('/assets', (req, res, next) => {
    upload.single('image')(req, res, (err: unknown) => {
      if (err) {
        const tooBig = (err as { code?: string }).code === 'LIMIT_FILE_SIZE';
        return res.status(tooBig ? 413 : 400).json({ error: tooBig ? 'ภาพใหญ่เกิน 10 MB' : 'อ่านไฟล์ที่ส่งมาไม่ได้', code: tooBig ? 'TOO_LARGE' : 'UPLOAD' });
      }
      next();
    });
  }, wrap(async (req, res) => {
    const file = (req as AuthRequest & { file?: Express.Multer.File }).file;
    if (!file) throw new AssetError('EMPTY', 'แนบภาพในฟิลด์ image');
    const out = await uploadAsset(deps.db, deps.store, deps.transcode, file.buffer, actor(req));
    res.status(out.deduplicated ? 200 : 201);
    return out;
  }));

  admin.get('/templates', wrap(async (req) => ({ items: await listTemplates(deps.db, String(req.query.q ?? '')) })));
  admin.post('/drafts', wrap(async (req, res) => {
    const out = await saveDraft(deps.db, actor(req), req.body ?? {});
    res.status((out as { replayed?: boolean }).replayed ? 200 : 201);
    return out;
  }));
  admin.get('/legacy-map', wrap(async (req) => ({ items: await listLegacyMap(deps.db, typeof req.query.program === 'string' ? req.query.program : undefined) })));
  admin.post('/read-grants', wrap(async (req) => setReadGrant(deps.db, actor(req), req.body ?? {})));

  admin.get('/catalog/:program', wrap(async (req) => {
    if (!isProgram(req.params.program)) throw new CatalogError(404, 'PROGRAM', 'ไม่รู้จักโปรแกรมนี้');
    // ผู้ดูแลเห็นรุ่นล่าสุดเสมอ · ใส่ ?schema=1 เพื่อดูสิ่งที่โปรแกรมรุ่นเก่าได้รับ
    return (await buildCatalog(deps.db, deps, req.params.program, parseCatalogSchema(req.query.schema ?? String(CATALOG_SCHEMA_MAX)))).body;
  }));

  admin.get('/:id', wrap(async (req) => getTemplate(deps.db, req.params.id)));
  admin.get('/:id/revisions/:rev', wrap(async (req) => {
    const rev = Number(req.params.rev);
    if (!Number.isInteger(rev) || rev < 1) throw new CatalogError(400, 'REVISION', 'revision ไม่ถูกต้อง');
    return reviewRevision(deps.db, req.params.id, rev);
  }));
  admin.post('/:id/publish', wrap(async (req) => publish(deps.db, actor(req), req.params.id, req.body ?? {})));
  admin.post('/:id/disable', wrap(async (req) => disable(deps.db, actor(req), req.params.id, req.body ?? {})));
  admin.post('/:id/rollback', wrap(async (req) => rollback(deps.db, actor(req), req.params.id, req.body ?? {})));

  // ---------------------------------------------------------------- โปรแกรมลูกค้า

  const access = async (req: AuthRequest, program: string) => {
    if (!isProgram(program)) throw new CatalogError(404, 'PROGRAM', 'ไม่รู้จักโปรแกรมนี้');
    await checkCatalogAccess(deps.db, deps, program, { userId: req.userId, app: claimsOf(req).app, deviceId: deviceIdHeader(req) });
    return program;
  };

  catalog.use(rateLimit({ windowMs: 15 * 60_000, max: 3000, keyBy: (req) => 'tc-catalog-ip:' + req.ip }));
  catalog.use(authenticate);
  const manifestLimit = rateLimit({ windowMs: 15 * 60_000, max: 300, keyBy: (req) => 'tc-catalog:' + String(req.userId) + '|' + req.ip });
  const assetLimit = rateLimit({ windowMs: 15 * 60_000, max: 2000, keyBy: (req) => 'tc-asset:' + String(req.userId) + '|' + req.ip });

  catalog.get('/catalog/:program', manifestLimit, wrap(async (req, res) => {
    const program = await access(req, req.params.program);
    const { body, etag } = await buildCatalog(deps.db, deps, program, parseCatalogSchema(req.query.schema));
    res.set({ ETag: etag, 'Cache-Control': 'private, no-cache', Vary: 'Authorization' });
    if (req.headers['if-none-match'] === etag) {
      res.status(304).end();
      return undefined;
    }
    return { ...body, generatedAt: new Date().toISOString() };
  }));

  catalog.get('/catalog/:program/assets/:assetId', assetLimit, wrap(async (req, res) => {
    const program = await access(req, req.params.program);
    if (!ASSET_ID_RE.test(req.params.assetId)) throw new CatalogError(404, 'ASSET', 'ไม่พบภาพ');
    const row = await catalogAsset(deps.db, deps, program, req.params.assetId);
    if (!row) throw new CatalogError(404, 'ASSET', 'ไม่พบภาพนี้ในคลังของโปรแกรม');
    const buf = await deps.store.get(row.object_key);
    if (!buf) throw new CatalogError(503, 'ASSET_UNAVAILABLE', 'โหลดภาพจากที่เก็บไม่สำเร็จ ลองใหม่ภายหลัง');
    res.set({ 'Content-Type': row.mime, 'Cache-Control': 'private, max-age=86400, immutable', ETag: `"${row.sha256}"`, 'X-Content-Type-Options': 'nosniff' });
    res.send(buf);
    return undefined;
  }));

  return { admin, catalog };
}

export { TEMPLATE_ID_RE };
