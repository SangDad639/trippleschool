/**
 * หน้าเพิ่มเทมเพลต Thaimart (/admin/templates) — /api/template-center/studio/*
 *
 * สิทธิ์ตรวจจากฐานข้อมูลทุกคำขอ: owner = ผู้มีสิทธิ์เผยแพร่ (TEMPLATE_CENTER_PUBLISHERS) · editor = คนที่เจ้าของให้สิทธิ์ หรือแอดมินอื่น
 * ไม่ import db.ts / s3.ts เหมือน templateCatalog.ts จึงทดสอบด้วยฐานข้อมูลแยกได้
 */
import { Router, type Response, type NextFunction } from 'express';
import jwt from 'jsonwebtoken';
import multer from 'multer';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomUUID } from 'crypto';
import { authenticate, type AuthRequest } from '../middleware/auth.js';
import { rateLimit } from '../middleware/rateLimit.js';
import { MAX_UPLOAD_BYTES, AssetError } from '../services/templateCatalog/assets.js';
import { MAX_VIDEO_UPLOAD, VIDEO_SIZE_ERROR, uploadVideoExample } from '../services/templateCatalog/videoAssets.js';
import { ASSET_ID_RE } from '../services/templateCatalog/schema.js';
import { CatalogError, uploadAsset, disable, rollback } from '../services/templateCatalog/service.js';
import {
  studioRole, listStudio, createSubmission, updateSubmission, deleteSubmission,
  recordUpload, studioAsset, listEditors, grantEditor, revokeEditor, requireThaimartOnly, getLiveTemplate, updateLiveTemplate,
  type StudioUser,
} from '../services/templateCatalog/studio.js';
import { wrap, type TemplateCatalogDeps } from './templateCatalog.js';

export interface TemplateStudioDeps extends Pick<TemplateCatalogDeps, 'db' | 'store' | 'transcode' | 'publishers'> {
  /** แจ้งเจ้าของว่ามีเทมเพลตใหม่ขึ้นแล้ว (เจ้าของปิดใช้ได้) — ส่งไม่ได้ต้องไม่ทำให้งานหาย */
  notifyOwner(item: { name: string; by: string }): Promise<void>;
}

type StudioRequest = AuthRequest & { studio: StudioUser };
const HOUR = 60 * 60_000;

export function templateStudioRouter(deps: TemplateStudioDeps) {
  const router = Router();
  const upload = multer({ storage: multer.memoryStorage(), limits: { fileSize: MAX_UPLOAD_BYTES, files: 1 } });
  const me = (req: AuthRequest) => (req as StudioRequest).studio;
  const idOf = (req: AuthRequest) => {
    const id = Number(req.params.id);
    if (!Number.isSafeInteger(id) || id < 1) throw new CatalogError(404, 'NOT_FOUND', 'ไม่พบรายการนี้');
    return id;
  };
  const notify = async (item: { name: string; by: string | null }, user: StudioUser) => {
    if (user.role === 'owner') return false;
    try {
      await deps.notifyOwner({ name: item.name, by: user.email });
      return true;
    } catch (err) {
      console.error('[template-studio] notify owner failed:', (err as Error)?.message);
      return false;
    }
  };

  router.use((_req, res, next) => {
    res.set('Cache-Control', 'no-store');
    next();
  });
  router.use(rateLimit({ windowMs: 60_000, max: 300, keyBy: (req) => 'tc-studio-ip:' + req.ip }));
  router.use(authenticate);
  router.use((req: AuthRequest, res: Response, next: NextFunction) => {
    // token ของโปรแกรม desktop และ token ของ CLI มีขอบเขตของตัวเอง ใช้กับหน้าเว็บนี้ไม่ได้
    const claims = jwt.decode(req.headers.authorization?.replace('Bearer ', '') ?? '');
    const scoped = !!claims && typeof claims === 'object' && !!(claims.app || claims.scope);
    (scoped ? Promise.resolve(null) : studioRole(deps.db, req.userId, deps.publishers())).then((user) => {
      if (!user) return res.status(403).json({ error: 'บัญชีนี้ยังไม่มีสิทธิ์เพิ่มเทมเพลต', code: 'STUDIO_FORBIDDEN' });
      (req as StudioRequest).studio = user;
      return next();
    }).catch((err) => {
      console.error('[template-studio] role check failed:', (err as Error)?.message);
      res.status(500).json({ error: 'Server error', code: 'SERVER_ERROR' });
    });
  });

  router.get('/', wrap(async (req) => ({ role: me(req).role, ...(await listStudio(deps.db, me(req))) })));

  router.post('/images', rateLimit({ windowMs: HOUR, max: 60, keyBy: (req) => 'tc-studio-image:' + String((req as AuthRequest).userId) }),
    (req, res, next) => {
      upload.single('image')(req, res, (err: unknown) => {
        if (!err) return next();
        const tooBig = (err as { code?: string }).code === 'LIMIT_FILE_SIZE';
        return res.status(tooBig ? 413 : 400).json({ error: tooBig ? 'ภาพใหญ่เกิน 10 MB' : 'อ่านไฟล์ที่ส่งมาไม่ได้', code: 'UPLOAD' });
      });
    },
    wrap(async (req, res) => {
      const file = (req as AuthRequest & { file?: Express.Multer.File }).file;
      if (!file) throw new AssetError('EMPTY', 'เลือกภาพก่อน');
      const out = await uploadAsset(deps.db, deps.store, deps.transcode, file.buffer, { userId: me(req).userId, canPublish: false });
      await recordUpload(deps.db, me(req), out.preview.assetId);
      res.status(201);
      return { sourceAssetId: out.original.assetId, previewAssetId: out.preview.assetId };
    }));

  router.post('/videos', rateLimit({ windowMs: HOUR, max: 12, keyBy: (req) => 'tc-studio-video:' + String((req as AuthRequest).userId) }),
    wrap(async (req, res) => {
      // Stream the original straight to disk. Each upload owns its input and ffmpeg outputs.
      const folder = await mkdtemp(join(tmpdir(), 'template-video-'));
      try {
        // Busboy emits "limit" at equality, so allow exactly MAX_VIDEO_UPLOAD bytes.
        const receive = multer({ dest: folder, limits: { fileSize: MAX_VIDEO_UPLOAD + 1, files: 1, fields: 0 } }).single('video');
        await new Promise<void>((resolve, reject) => {
          receive(req, res, (err) => {
            if (!err) return resolve();
            if (err.code === 'LIMIT_FILE_SIZE') return reject(new AssetError('UPLOAD', VIDEO_SIZE_ERROR, 413));
            reject(new AssetError('UPLOAD', 'อัปโหลดวิดีโอไม่สำเร็จ กรุณาเลือกไฟล์ MP4 หนึ่งไฟล์'));
          });
        });
        if (!req.file) throw new AssetError('EMPTY', 'เลือกวิดีโอก่อน');
        const out = await uploadVideoExample(deps.db, deps.store, req.file, me(req).userId);
        await recordUpload(deps.db, me(req), out.previewAssetId);
        res.status(201);
        return out;
      } finally {
        await rm(folder, { recursive: true, force: true, maxRetries: 3 }).catch((err) =>
          console.error('[template-studio] video cleanup failed:', err.message));
      }
    }));

  router.get('/images/:assetId', wrap(async (req, res) => {
    const row = ASSET_ID_RE.test(req.params.assetId) ? await studioAsset(deps.db, me(req), req.params.assetId) : null;
    const buf = row && await deps.store.get(row.object_key);
    if (!row || !buf) throw new CatalogError(404, 'ASSET', 'ไม่พบภาพ');
    res.set({ 'Content-Type': row.mime, 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, max-age=86400, immutable' });
    res.send(buf);
    return undefined;
  }));

  router.post('/submissions', wrap(async (req, res) => {
    const item = await createSubmission(deps.db, me(req), req.body ?? {});
    res.status(201);
    return { item, notified: item.status === 'live' && await notify(item, me(req)) };
  }));
  router.put('/submissions/:id', wrap(async (req) => {
    const item = await updateSubmission(deps.db, me(req), idOf(req), req.body ?? {});
    return { item, notified: item.status === 'live' && await notify(item, me(req)) };
  }));
  router.delete('/submissions/:id', wrap(async (req) => deleteSubmission(deps.db, me(req), idOf(req), Number(req.query.version))));

  router.get('/templates/:templateId', wrap(async (req) => getLiveTemplate(deps.db, me(req), req.params.templateId)));
  router.put('/templates/:templateId', wrap(async (req) => updateLiveTemplate(deps.db, me(req), req.params.templateId, req.body ?? {})));

  /** ปิดหรือเปิดแบบที่อยู่ในคลัง · expectedLiveRevision กันสั่งทับการเปลี่ยนจากที่อื่น */
  router.post('/templates/:templateId/enabled', wrap(async (req) => {
    const actor = { userId: me(req).userId, canPublish: me(req).role === 'owner' };
    const { enabled, liveRevision } = req.body ?? {};
    await requireThaimartOnly(deps.db, me(req), req.params.templateId);
    const body = { requestId: randomUUID(), revision: liveRevision, expectedLiveRevision: liveRevision };
    if (enabled === false) await disable(deps.db, actor, req.params.templateId, body);
    else if (enabled === true) await rollback(deps.db, actor, req.params.templateId, body);
    else throw new CatalogError(400, 'ENABLED', 'ต้องส่ง enabled เป็น true หรือ false');
    return { enabled };
  }));

  router.get('/editors', wrap(async (req) => ({ editors: await listEditors(deps.db, me(req)) })));
  router.post('/editors', wrap(async (req) => grantEditor(deps.db, me(req), req.body?.email)));
  router.delete('/editors/:id', wrap(async (req) => revokeEditor(deps.db, me(req), idOf(req))));

  return router;
}
