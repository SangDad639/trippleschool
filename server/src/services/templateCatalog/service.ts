/**
 * คลัง Template กลาง — ร่าง / ตรวจ / เผยแพร่ / ปิด / ย้อนรุ่น (ฝั่งผู้ดูแล)
 *
 * กติกาหลัก (docs/template-center/PLAN.md "ข้อมูลและสถานะ"):
 *   - ทุกการแก้ได้ revision ใหม่ ไม่เขียนทับ (trigger ใน migration 089 กันอีกชั้น)
 *   - publish ต้องส่ง revision + digest + expectedLiveRevision ของฉบับที่ตรวจจริง
 *     ร่างเก่าที่ถูกแก้ต่อแล้ว = 409 พร้อมรายการเปลี่ยนแปลง · ตรวจไม่ผ่านแม้โปรแกรมเดียว = ไม่เผยแพร่ทั้งชุด
 *   - requestId กันส่งซ้ำ: ร่างเก็บใน template_center_requests · release ใช้ UNIQUE(request_id)
 *   - ทุกคำสั่งที่เปลี่ยนสถานะทำใน transaction เดียวและล็อกแถว template (FOR UPDATE)
 *
 * ไม่มี side effect ตอน import — รับ db/store จากผู้เรียก (index.ts ใช้ pg + S3, เทสต์ใช้ PGlite + โฟลเดอร์)
 */
import { randomBytes } from 'crypto';
import {
  PROGRAMS, type Program, type DraftDoc, type RevisionContent, type Issue,
  validateDraft, normalizeDraft, revisionDigest, diffByProgram, issuesByProgram,
  canonicalJson, sha256Hex, parsePointer, isProgram, TEMPLATE_ID_RE, ASSET_ID_RE,
} from './schema.js';
import { AssetError, assetId, inspectImage, objectKey, type BlobStore, type Transcode } from './assets.js';

export interface Db {
  query(text: string, values?: unknown[]): Promise<{ rows: any[] }>;
}
/** Db ที่เปิด transaction ได้ — fn ได้ client ตัวเดียวที่อยู่ใน BEGIN…COMMIT */
export interface TxDb extends Db {
  tx<T>(fn: (q: Db) => Promise<T>): Promise<T>;
}

export interface Actor {
  userId: number;
  canPublish: boolean;
}

export class CatalogError extends Error {
  constructor(public status: number, public code: string, message: string, public details: Record<string, unknown> = {}) {
    super(message);
  }
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function requireRequestId(value: unknown): string {
  if (typeof value !== 'string' || !UUID_RE.test(value)) {
    throw new CatalogError(400, 'REQUEST_ID', 'ต้องส่ง requestId รูปแบบ UUID (ใช้ค่าเดิมเมื่อส่งซ้ำหลังเน็ตหลุด)');
  }
  return value.toLowerCase();
}

function requireTemplateId(value: unknown): string {
  if (typeof value !== 'string' || !TEMPLATE_ID_RE.test(value)) throw new CatalogError(400, 'TEMPLATE_ID', 'templateId ไม่ถูกต้อง');
  return value;
}

/** expectedLiveRevision: null/0 = ยังไม่เคยเผยแพร่ · ต้องส่งมาเสมอ (กันกดเผยแพร่ทับฉบับที่ไม่ได้ดู) */
function requireExpectedLive(value: unknown): number {
  if (value === null) return 0;
  if (typeof value === 'number' && Number.isInteger(value) && value >= 0) return value;
  throw new CatalogError(400, 'EXPECTED_LIVE', 'ต้องส่ง expectedLiveRevision (null หรือ 0 ถ้ายังไม่เคยเผยแพร่)');
}

function requireRevision(value: unknown): number {
  if (typeof value === 'number' && Number.isInteger(value) && value >= 1) return value;
  throw new CatalogError(400, 'REVISION', 'revision ต้องเป็นจำนวนเต็มตั้งแต่ 1');
}

function note(value: unknown): string | null {
  if (value === undefined || value === null || value === '') return null;
  if (typeof value !== 'string' || value.length > 500) throw new CatalogError(400, 'NOTE', 'บันทึกเหตุผลต้องเป็นข้อความไม่เกิน 500 ตัวอักษร');
  return value;
}

// ---------------------------------------------------------------- assets

export interface AssetRow {
  id: string;
  kind: 'original' | 'preview';
  object_key: string;
  mime: string;
  bytes: number;
  width: number;
  height: number;
  sha256: string;
  derived_from: string | null;
}

export function shapeAsset(a: AssetRow) {
  return { assetId: a.id, kind: a.kind, mime: a.mime, bytes: a.bytes, width: a.width, height: a.height, sha256: a.sha256 };
}

const ASSET_COLUMNS = 'id, kind, object_key, mime, bytes, width, height, sha256, derived_from';

/**
 * รับภาพหนึ่งภาพ → เก็บต้นฉบับ (ส่วนตัว ไม่ส่งถึงลูกค้า) + preview ที่ทำใหม่ไม่มี metadata
 * ภาพเดิมซ้ำ = คืน assetId เดิม (id มาจากเนื้อหา) จึงส่งซ้ำได้ปลอดภัยเมื่อเน็ตหลุด
 */
export async function uploadAsset(db: Db, store: BlobStore, transcode: Transcode, buf: Buffer, actor: Actor) {
  const info = inspectImage(buf);
  const originalId = assetId('original', info.sha256);
  const existing = await db.query(
    `SELECT ${ASSET_COLUMNS} FROM template_center_assets WHERE id = $1 OR derived_from = $1`, [originalId]);
  const foundOriginal = existing.rows.find((r: AssetRow) => r.id === originalId) as AssetRow | undefined;
  const foundPreview = existing.rows.find((r: AssetRow) => r.derived_from === originalId) as AssetRow | undefined;
  if (foundOriginal && foundPreview) {
    return { original: shapeAsset(foundOriginal), preview: shapeAsset(foundPreview), deduplicated: true };
  }

  const previewBuf = await transcode(buf);
  const pinfo = inspectImage(previewBuf);
  if (pinfo.mime !== 'image/jpeg') throw new AssetError('PREVIEW_FAILED', 'preview ต้องเป็น JPEG', 500);
  const originalKey = objectKey('original', info);
  const previewKey = objectKey('preview', pinfo);
  const previewId = assetId('preview', pinfo.sha256);
  await store.put(originalKey, buf, info.mime);
  await store.put(previewKey, previewBuf, pinfo.mime);

  const insert = `INSERT INTO template_center_assets (id, kind, object_key, mime, bytes, width, height, sha256, derived_from, created_by)
                  VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10) ON CONFLICT DO NOTHING`;
  await db.query(insert, [originalId, 'original', originalKey, info.mime, info.bytes, info.width, info.height, info.sha256, null, actor.userId]);
  await db.query(insert, [previewId, 'preview', previewKey, pinfo.mime, pinfo.bytes, pinfo.width, pinfo.height, pinfo.sha256, originalId, actor.userId]);
  const rows = await db.query(`SELECT ${ASSET_COLUMNS} FROM template_center_assets WHERE id = ANY($1::varchar[])`, [[originalId, previewId]]);
  const original = rows.rows.find((r: AssetRow) => r.id === originalId) as AssetRow;
  const preview = rows.rows.find((r: AssetRow) => r.id === previewId) as AssetRow;
  return { original: shapeAsset(original), preview: shapeAsset(preview), deduplicated: false };
}

/** assetId ทุกตัวที่ร่างอ้างต้องมีอยู่จริงและชนิดถูก (ต้นฉบับ vs preview) */
async function assetIssues(db: Db, c: RevisionContent): Promise<Issue[]> {
  const wanted: { path: string; id: string; kind: 'original' | 'preview'; program?: Program; mime?: string }[] = [];
  if (c.sourceAssetId) wanted.push({ path: '/sourceAssetId', id: c.sourceAssetId, kind: 'original' });
  if (c.previewAssetId) wanted.push({ path: '/previewAssetId', id: c.previewAssetId, kind: 'preview' });
  for (const p of c.targets) {
    const video = c.variants[p]?.video as { exampleAssetId?: string } | undefined;
    if (video?.exampleAssetId) {
      wanted.push({ path: '/variants/' + p + '/video/exampleAssetId', id: video.exampleAssetId,
        kind: 'original', program: p, mime: 'video/mp4' });
    }
    const own = c.variants[p]?.previewAssetId;
    if (typeof own === 'string') wanted.push({ path: `/variants/${p}/previewAssetId`, id: own, kind: 'preview', program: p });
  }
  if (!wanted.length) return [];
  const r = await db.query(`SELECT id, kind, mime FROM template_center_assets WHERE id = ANY($1::varchar[])`, [wanted.map((w) => w.id)]);
  const kinds = new Map(r.rows.map((x: { id: string; kind: string; mime: string }) => [x.id, x]));
  return wanted.flatMap((w) => {
    const asset = kinds.get(w.id);
    const kind = asset?.kind;
    if (!kind) return [{ path: w.path, program: w.program, code: 'ASSET_MISSING', message: `ไม่พบภาพ ${w.id} บน Server` }];
    if (w.mime && (w.mime !== asset?.mime || w.id !== c.sourceAssetId)) {
      return [{ path: w.path, program: w.program, code: 'ASSET_KIND', message: 'วิดีโอตัวอย่างต้องเป็นไฟล์ MP4 ที่อัปโหลดกับเทมเพลต' }];
    }
    if (kind !== w.kind) return [{ path: w.path, program: w.program, code: 'ASSET_KIND', message: `${w.id} เป็นภาพชนิด ${kind} ไม่ใช่ ${w.kind}` }];
    return [];
  });
}

// ---------------------------------------------------------------- revisions

interface RevisionRow {
  template_id: string;
  revision: number;
  base_revision: number | null;
  schema_version: number;
  name: string;
  category: string;
  sort_order: number;
  source_asset_id: string | null;
  preview_asset_id: string | null;
  preview_kind: 'reference' | 'generated';
  preview_cleared: boolean;
  brief: string;
  targets: Program[];
  variants: RevisionContent['variants'];
  manual_overrides: string[];
  digest: string;
  created_by: number | null;
  created_at: string | Date;
}

const REVISION_COLUMNS = `template_id, revision, base_revision, schema_version, name, category, sort_order,
  source_asset_id, preview_asset_id, preview_kind, preview_cleared, brief, targets, variants,
  manual_overrides, digest, created_by, created_at`;

export function contentOf(r: RevisionRow): RevisionContent {
  return {
    schemaVersion: r.schema_version,
    name: r.name,
    category: r.category,
    sortOrder: r.sort_order,
    sourceAssetId: r.source_asset_id,
    previewAssetId: r.preview_asset_id,
    previewKind: r.preview_kind,
    previewCleared: r.preview_cleared,
    brief: r.brief,
    targets: r.targets,
    variants: r.variants,
    manualOverrides: r.manual_overrides,
  };
}

export async function loadRevision(db: Db, templateId: string, revision: number): Promise<RevisionRow | null> {
  const r = await db.query(`SELECT ${REVISION_COLUMNS} FROM template_center_revisions WHERE template_id = $1 AND revision = $2`, [templateId, revision]);
  return (r.rows[0] as RevisionRow | undefined) ?? null;
}

interface TemplateRow {
  id: string;
  latest_revision: number;
  live_revision: number | null;
  enabled: boolean;
  live_release_id: number | null;
}

async function lockTemplate(q: Db, id: string): Promise<TemplateRow> {
  const r = await q.query(
    `SELECT id, latest_revision, live_revision, enabled, live_release_id FROM template_center_templates WHERE id = $1 FOR UPDATE`, [id]);
  const row = r.rows[0] as TemplateRow | undefined;
  if (!row) throw new CatalogError(404, 'NOT_FOUND', `ไม่พบ Template ${id}`);
  return row;
}

function valueAt(doc: unknown, pointer: string): unknown {
  let cur: any = doc;
  for (const s of parsePointer(pointer)) {
    if (cur === null || typeof cur !== 'object') return undefined;
    cur = cur[s];
  }
  return cur;
}

/** ฟิลด์ที่เจ้าของแก้เอง (manualOverrides ของฉบับฐาน) ห้ามเปลี่ยนเงียบ ๆ — ต้องระบุใน changes */
function overrideConflicts(base: RevisionContent, next: RevisionContent, changes: string[]): string[] {
  const allowed = (p: string) => changes.some((c) => p === c || p.startsWith(c + '/') || c.startsWith(p + '/'));
  return base.manualOverrides.filter(
    (p) => !allowed(p) && canonicalJson(valueAt(base, p)) !== canonicalJson(valueAt(next, p)),
  );
}

function readChanges(value: unknown): string[] {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > 50 || !value.every((p) => typeof p === 'string' && p.startsWith('/') && p.length <= 200)) {
    throw new CatalogError(400, 'CHANGES', 'changes ต้องเป็นรายการ JSON Pointer ของฟิลด์ที่เจ้าของสั่งแก้');
  }
  return value as string[];
}

function readLegacy(value: unknown): { program: Program; legacyId: string }[] {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > 20) throw new CatalogError(400, 'LEGACY', 'legacy ต้องเป็นรายการไม่เกิน 20');
  return value.map((x) => {
    if (!x || typeof x !== 'object' || !isProgram(x.program) || typeof x.legacyId !== 'string' || !/^[A-Za-z0-9_.:-]{1,120}$/.test(x.legacyId)) {
      throw new CatalogError(400, 'LEGACY', 'legacy แต่ละรายการต้องมี program และ legacyId');
    }
    return { program: x.program, legacyId: x.legacyId };
  });
}

/** คำขอซ้ำ: คืนผลเดิมถ้าเนื้อหาเดียวกัน · ใช้ requestId เดิมกับเนื้อหาอื่น = 409 */
async function claimRequest(q: Db, requestId: string, kind: string, bodyDigest: string, userId: number) {
  const ins = await q.query(
    `INSERT INTO template_center_requests (request_id, kind, body_digest, user_id) VALUES ($1, $2, $3, $4)
     ON CONFLICT (request_id) DO NOTHING RETURNING request_id`, [requestId, kind, bodyDigest, userId]);
  if (ins.rows.length) return null;
  const prev = await q.query(`SELECT kind, body_digest, response FROM template_center_requests WHERE request_id = $1`, [requestId]);
  const row = prev.rows[0];
  if (!row || row.kind !== kind || row.body_digest !== bodyDigest) {
    throw new CatalogError(409, 'REQUEST_REUSED', 'requestId นี้ถูกใช้กับคำขออื่นแล้ว สร้าง requestId ใหม่');
  }
  return { ...(row.response as object), replayed: true };
}

export interface DraftBody {
  requestId?: unknown;
  draft?: unknown;
  changes?: unknown;
  legacy?: unknown;
}

/** สร้างร่างใหม่ หรือ revision ถัดไปเมื่อมี templateId + baseRevision */
export async function saveDraft(db: TxDb, actor: Actor, body: DraftBody) {
  const requestId = requireRequestId(body.requestId);
  const changes = readChanges(body.changes);
  const legacy = readLegacy(body.legacy);
  const issues = validateDraft(body.draft);
  if (issues.length) {
    throw new CatalogError(422, 'INVALID_DRAFT', 'ร่างยังไม่ผ่านการตรวจ', { issues, byProgram: issuesByProgram(issues) });
  }
  const draft = body.draft as DraftDoc;
  const bodyDigest = sha256Hex(canonicalJson({ draft, changes, legacy }));

  return db.tx(async (q) => {
    const replay = await claimRequest(q, requestId, 'draft', bodyDigest, actor.userId);
    if (replay) return replay;

    let content = normalizeDraft(draft);
    const missing = await assetIssues(q, content);
    if (missing.length) throw new CatalogError(422, 'INVALID_DRAFT', 'ภาพที่อ้างไม่ถูกต้อง', { issues: missing, byProgram: issuesByProgram(missing) });

    let templateId: string;
    let revision: number;
    let base: RevisionContent | null = null;
    if (draft.templateId) {
      templateId = draft.templateId;
      const t = await lockTemplate(q, templateId);
      if (t.latest_revision !== draft.baseRevision) {
        const latestRow = await loadRevision(q, templateId, t.latest_revision);
        const baseRow = await loadRevision(q, templateId, draft.baseRevision!);
        throw new CatalogError(409, 'STALE_BASE', `ร่างนี้แก้จากฉบับ ${draft.baseRevision} แต่ล่าสุดคือฉบับ ${t.latest_revision}`, {
          latestRevision: t.latest_revision,
          changes: latestRow && baseRow ? diffByProgram(contentOf(baseRow), contentOf(latestRow)) : null,
        });
      }
      base = contentOf((await loadRevision(q, templateId, t.latest_revision))!);
      const conflicts = overrideConflicts(base, content, changes);
      if (conflicts.length) {
        throw new CatalogError(409, 'MANUAL_OVERRIDE', 'ร่างนี้เปลี่ยนฟิลด์ที่เจ้าของแก้เองไว้ ต้องระบุใน changes ก่อน', { fields: conflicts });
      }
      // ฟิลด์ที่เจ้าของแก้เองติดไปทุกฉบับถัดไป (เว้นแต่ฟิลด์นั้นถูกลบออกจากร่าง)
      const keep = [...new Set([...base.manualOverrides, ...content.manualOverrides, ...changes])]
        .filter((p) => valueAt(content, p) !== undefined);
      content = { ...content, manualOverrides: keep };
      revision = t.latest_revision + 1;
    } else {
      templateId = 'tpl_' + randomBytes(6).toString('hex');
      await q.query(`INSERT INTO template_center_templates (id, created_by) VALUES ($1, $2)`, [templateId, actor.userId]);
      revision = 1;
    }

    const digest = revisionDigest(content);
    await q.query(
      `INSERT INTO template_center_revisions (template_id, revision, base_revision, schema_version, name, category, sort_order,
         source_asset_id, preview_asset_id, preview_kind, preview_cleared, brief, targets, variants, manual_overrides,
         digest, request_id, created_by)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13::jsonb, $14::jsonb, $15::jsonb, $16, $17, $18)`,
      [templateId, revision, base ? revision - 1 : null, content.schemaVersion, content.name, content.category, content.sortOrder,
        content.sourceAssetId, content.previewAssetId, content.previewKind, content.previewCleared, content.brief,
        JSON.stringify(content.targets), JSON.stringify(content.variants), JSON.stringify(content.manualOverrides),
        digest, requestId, actor.userId],
    );
    await q.query(`UPDATE template_center_templates SET latest_revision = $2, updated_at = NOW() WHERE id = $1`, [templateId, revision]);

    for (const l of legacy) {
      const r = await q.query(
        `INSERT INTO template_center_legacy_map (program, legacy_id, template_id, created_by) VALUES ($1, $2, $3, $4)
         ON CONFLICT (program, legacy_id) DO NOTHING RETURNING template_id`, [l.program, l.legacyId, templateId, actor.userId]);
      if (!r.rows.length) {
        const owner = await q.query(`SELECT template_id FROM template_center_legacy_map WHERE program = $1 AND legacy_id = $2`, [l.program, l.legacyId]);
        if (owner.rows[0]?.template_id !== templateId) {
          throw new CatalogError(409, 'LEGACY_TAKEN', `${l.program}:${l.legacyId} ผูกกับ ${owner.rows[0]?.template_id} อยู่แล้ว`);
        }
      }
    }

    const publishIssues = validateDraft({ ...content }, { forPublish: true });
    const response = {
      templateId,
      revision,
      baseRevision: base ? revision - 1 : null,
      digest,
      changes: diffByProgram(base, content),
      readyToPublish: publishIssues.length === 0,
      publishIssues: issuesByProgram(publishIssues),
    };
    await q.query(`UPDATE template_center_requests SET response = $2::jsonb WHERE request_id = $1`, [requestId, JSON.stringify(response)]);
    return response;
  });
}

// ---------------------------------------------------------------- read (admin)

interface ReleaseRow {
  release_id: number;
  template_id: string;
  revision: number;
  action: 'publish' | 'disable' | 'rollback';
  targets: Program[];
  affected_programs: Program[];
  approved_by: number | null;
  request_id: string;
  note: string | null;
  created_at: string | Date;
}

const RELEASE_COLUMNS = 'release_id, template_id, revision, action, targets, affected_programs, approved_by, request_id, note, created_at';

function shapeRelease(r: ReleaseRow) {
  return {
    releaseId: r.release_id, templateId: r.template_id, revision: r.revision, action: r.action,
    targets: r.targets, approvedBy: r.approved_by, note: r.note, createdAt: r.created_at,
  };
}

function liveTargets(t: TemplateRow, live: RevisionContent | null): Program[] {
  return t.enabled && live ? live.targets : [];
}

export async function listTemplates(db: Db, query = '') {
  const q = query.trim().toLowerCase();
  const r = await db.query(
    `SELECT t.id, t.latest_revision, t.live_revision, t.enabled, t.updated_at,
            l.name, l.category, l.sort_order, l.targets AS latest_targets, l.digest,
            v.targets AS live_targets,
            (SELECT COALESCE(json_agg(json_build_object('program', m.program, 'legacyId', m.legacy_id)), '[]'::json)
               FROM template_center_legacy_map m WHERE m.template_id = t.id) AS legacy
       FROM template_center_templates t
       JOIN template_center_revisions l ON l.template_id = t.id AND l.revision = t.latest_revision
       LEFT JOIN template_center_revisions v ON v.template_id = t.id AND v.revision = t.live_revision
      ORDER BY l.sort_order, l.name, t.id`,
  );
  return r.rows
    .filter((x) => !q || String(x.name).toLowerCase().includes(q) || String(x.category).toLowerCase().includes(q) || x.id === q)
    .map((x) => ({
      templateId: x.id,
      name: x.name,
      category: x.category,
      sortOrder: x.sort_order,
      latestRevision: x.latest_revision,
      latestDigest: x.digest,
      latestTargets: x.latest_targets,
      liveRevision: x.live_revision,
      enabled: x.enabled,
      liveTargets: x.enabled && x.live_targets ? x.live_targets : [],
      legacy: x.legacy,
      updatedAt: x.updated_at,
    }));
}

export async function getTemplate(db: Db, id: string) {
  requireTemplateId(id);
  const t = await db.query(`SELECT id, latest_revision, live_revision, enabled, live_release_id, created_at FROM template_center_templates WHERE id = $1`, [id]);
  const row = t.rows[0] as (TemplateRow & { created_at: string }) | undefined;
  if (!row) throw new CatalogError(404, 'NOT_FOUND', `ไม่พบ Template ${id}`);
  const revs = await db.query(
    `SELECT revision, base_revision, name, targets, digest, created_by, created_at FROM template_center_revisions WHERE template_id = $1 ORDER BY revision`, [id]);
  const rels = await db.query(`SELECT ${RELEASE_COLUMNS} FROM template_center_releases WHERE template_id = $1 ORDER BY release_id`, [id]);
  const liveRow = row.live_revision ? await loadRevision(db, id, row.live_revision) : null;
  return {
    templateId: id,
    latestRevision: row.latest_revision,
    liveRevision: row.live_revision,
    enabled: row.enabled,
    liveTargets: liveTargets(row, liveRow ? contentOf(liveRow) : null),
    revisions: revs.rows.map((r) => ({
      revision: r.revision, baseRevision: r.base_revision, name: r.name, targets: r.targets,
      digest: r.digest, createdBy: r.created_by, createdAt: r.created_at,
    })),
    releases: rels.rows.map(shapeRelease),
  };
}

/** อ่านร่างเพื่อตรวจ — สรุป ความต่างจากฉบับก่อนและฉบับที่เผยแพร่ และข้อผิดพลาดแยกตามโปรแกรม */
export async function reviewRevision(db: Db, id: string, revision: number) {
  requireTemplateId(id);
  const row = await loadRevision(db, id, revision);
  if (!row) throw new CatalogError(404, 'NOT_FOUND', `ไม่พบ ${id} ฉบับ ${revision}`);
  const t = (await db.query(`SELECT latest_revision, live_revision, enabled FROM template_center_templates WHERE id = $1`, [id])).rows[0];
  const content = contentOf(row);
  const prev = revision > 1 ? await loadRevision(db, id, revision - 1) : null;
  const live = t.live_revision ? await loadRevision(db, id, t.live_revision) : null;
  const issues = [...validateDraft({ ...content }, { forPublish: true }), ...(await assetIssues(db, content))];
  return {
    templateId: id,
    revision,
    digest: row.digest,
    latestRevision: t.latest_revision,
    liveRevision: t.live_revision,
    enabled: t.enabled,
    isLatest: t.latest_revision === revision,
    content,
    changesFromPrevious: diffByProgram(prev ? contentOf(prev) : null, content),
    changesFromLive: diffByProgram(live ? contentOf(live) : null, content),
    readyToPublish: issues.length === 0 && t.latest_revision === revision,
    issues: issuesByProgram(issues),
  };
}

// ---------------------------------------------------------------- publish / disable / rollback

export interface ReleaseBody {
  revision?: unknown;
  digest?: unknown;
  expectedLiveRevision?: unknown;
  requestId?: unknown;
  note?: unknown;
}

function programEffects(before: Program[], after: Program[], changedRevision: boolean) {
  const out: Record<string, 'added' | 'updated' | 'removed' | 'unchanged' | 'absent'> = {};
  for (const p of PROGRAMS) {
    const was = before.includes(p);
    const now = after.includes(p);
    out[p] = was && now ? (changedRevision ? 'updated' : 'unchanged') : now ? 'added' : was ? 'removed' : 'absent';
  }
  return out;
}

/** release ที่ requestId นี้สร้างไว้แล้ว — คืนผลเดิมถ้าเป็นคำสั่งเดียวกัน */
async function replayRelease(q: Db, requestId: string, templateId: string, action: string, revision: number | null) {
  const r = await q.query(`SELECT ${RELEASE_COLUMNS} FROM template_center_releases WHERE request_id = $1`, [requestId]);
  const rel = r.rows[0] as ReleaseRow | undefined;
  if (!rel) return null;
  if (rel.template_id !== templateId || rel.action !== action || (revision !== null && rel.revision !== revision)) {
    throw new CatalogError(409, 'REQUEST_REUSED', 'requestId นี้ถูกใช้กับคำสั่งอื่นแล้ว สร้าง requestId ใหม่');
  }
  return { ...shapeRelease(rel), replayed: true };
}

function requirePublisher(actor: Actor) {
  if (!actor.canPublish) throw new CatalogError(403, 'PUBLISH_FORBIDDEN', 'บัญชีนี้สร้างร่างได้ แต่ไม่มีสิทธิ์เผยแพร่');
}

async function insertRelease(q: Db, a: {
  templateId: string; revision: number; action: string; targets: Program[]; affected: Program[];
  actor: Actor; requestId: string; note: string | null;
}): Promise<number> {
  const r = await q.query(
    `INSERT INTO template_center_releases (template_id, revision, action, targets, affected_programs, approved_by, request_id, note)
     VALUES ($1, $2, $3, $4::jsonb, $5::jsonb, $6, $7, $8) RETURNING release_id`,
    [a.templateId, a.revision, a.action, JSON.stringify(a.targets), JSON.stringify(a.affected), a.actor.userId, a.requestId, a.note],
  );
  return Number(r.rows[0].release_id);
}

export async function publish(db: TxDb, actor: Actor, id: string, body: ReleaseBody) {
  requirePublisher(actor);
  requireTemplateId(id);
  const requestId = requireRequestId(body.requestId);
  const revision = requireRevision(body.revision);
  const expected = requireExpectedLive(body.expectedLiveRevision);
  const why = note(body.note);
  if (typeof body.digest !== 'string') throw new CatalogError(400, 'DIGEST', 'ต้องส่ง digest ของฉบับที่ตรวจแล้ว');

  return db.tx(async (q) => {
    const early = await replayRelease(q, requestId, id, 'publish', revision);
    if (early) return early;
    const t = await lockTemplate(q, id);
    // คำขอเดิมที่ส่งซ้ำระหว่างคำขอแรกยังไม่จบ: รอล็อกแล้วได้ผลของคำขอแรก
    const replay = await replayRelease(q, requestId, id, 'publish', revision);
    if (replay) return replay;
    if (revision !== t.latest_revision) {
      const latest = await loadRevision(q, id, t.latest_revision);
      const asked = await loadRevision(q, id, revision);
      throw new CatalogError(409, 'STALE_REVISION', `ฉบับ ${revision} ไม่ใช่ฉบับล่าสุด (ล่าสุดคือ ${t.latest_revision}) ตรวจฉบับใหม่ก่อนเผยแพร่`, {
        latestRevision: t.latest_revision,
        latestDigest: latest?.digest,
        changes: latest && asked ? diffByProgram(contentOf(asked), contentOf(latest)) : null,
      });
    }
    const row = (await loadRevision(q, id, revision))!;
    if (row.digest !== body.digest) {
      throw new CatalogError(409, 'DIGEST_MISMATCH', 'digest ไม่ตรงกับข้อมูลจริงของฉบับนี้ อ่านฉบับนี้ใหม่ก่อนเผยแพร่', { digest: row.digest });
    }
    if ((t.live_revision ?? 0) !== expected) {
      throw new CatalogError(409, 'LIVE_CHANGED', `ฉบับที่เผยแพร่อยู่คือ ${t.live_revision ?? 'ยังไม่มี'} ไม่ใช่ ${expected || 'ยังไม่มี'}`, {
        liveRevision: t.live_revision,
      });
    }
    if (t.enabled && t.live_revision === revision) {
      throw new CatalogError(409, 'ALREADY_LIVE', `ฉบับ ${revision} เผยแพร่อยู่แล้ว`, { liveRevision: t.live_revision });
    }
    const content = contentOf(row);
    const issues = [...validateDraft({ ...content }, { forPublish: true }), ...(await assetIssues(q, content))];
    if (issues.length) {
      throw new CatalogError(422, 'PUBLISH_BLOCKED', 'ตรวจข้อมูลไม่ผ่าน ยังไม่เผยแพร่ทุกโปรแกรม', { issues, byProgram: issuesByProgram(issues) });
    }
    const before = liveTargets(t, t.live_revision ? contentOf((await loadRevision(q, id, t.live_revision))!) : null);
    const affected = [...new Set([...before, ...content.targets])];
    const releaseId = await insertRelease(q, { templateId: id, revision, action: 'publish', targets: content.targets, affected, actor, requestId, note: why });
    await q.query(
      `UPDATE template_center_templates SET live_revision = $2, enabled = true, live_release_id = $3, updated_at = NOW() WHERE id = $1`,
      [id, revision, releaseId]);
    return {
      releaseId, templateId: id, revision, action: 'publish', targets: content.targets,
      programs: programEffects(before, content.targets, t.live_revision !== revision), replayed: false,
    };
  });
}

export async function disable(db: TxDb, actor: Actor, id: string, body: ReleaseBody) {
  requirePublisher(actor);
  requireTemplateId(id);
  const requestId = requireRequestId(body.requestId);
  const expected = requireExpectedLive(body.expectedLiveRevision);
  const why = note(body.note);
  return db.tx(async (q) => {
    const early = await replayRelease(q, requestId, id, 'disable', null);
    if (early) return early;
    const t = await lockTemplate(q, id);
    // คำขอเดิมที่ส่งซ้ำระหว่างคำขอแรกยังไม่จบ: รอล็อกแล้วได้ผลของคำขอแรก
    const replay = await replayRelease(q, requestId, id, 'disable', null);
    if (replay) return replay;
    if ((t.live_revision ?? 0) !== expected) {
      throw new CatalogError(409, 'LIVE_CHANGED', `ฉบับที่เผยแพร่อยู่คือ ${t.live_revision ?? 'ยังไม่มี'}`, { liveRevision: t.live_revision });
    }
    if (!t.enabled || !t.live_revision) throw new CatalogError(409, 'NOT_LIVE', 'รายการนี้ไม่ได้เปิดใช้อยู่');
    const before = contentOf((await loadRevision(q, id, t.live_revision))!).targets;
    const releaseId = await insertRelease(q, { templateId: id, revision: t.live_revision, action: 'disable', targets: [], affected: before, actor, requestId, note: why });
    await q.query(`UPDATE template_center_templates SET enabled = false, live_release_id = $2, updated_at = NOW() WHERE id = $1`, [id, releaseId]);
    return {
      releaseId, templateId: id, revision: t.live_revision, action: 'disable', targets: [],
      programs: programEffects(before, [], false), replayed: false,
    };
  });
}

export async function rollback(db: TxDb, actor: Actor, id: string, body: ReleaseBody) {
  requirePublisher(actor);
  requireTemplateId(id);
  const requestId = requireRequestId(body.requestId);
  const revision = requireRevision(body.revision);
  const expected = requireExpectedLive(body.expectedLiveRevision);
  const why = note(body.note);
  return db.tx(async (q) => {
    const early = await replayRelease(q, requestId, id, 'rollback', revision);
    if (early) return early;
    const t = await lockTemplate(q, id);
    // คำขอเดิมที่ส่งซ้ำระหว่างคำขอแรกยังไม่จบ: รอล็อกแล้วได้ผลของคำขอแรก
    const replay = await replayRelease(q, requestId, id, 'rollback', revision);
    if (replay) return replay;
    if ((t.live_revision ?? 0) !== expected) {
      throw new CatalogError(409, 'LIVE_CHANGED', `ฉบับที่เผยแพร่อยู่คือ ${t.live_revision ?? 'ยังไม่มี'}`, { liveRevision: t.live_revision });
    }
    const was = await q.query(
      `SELECT 1 FROM template_center_releases WHERE template_id = $1 AND revision = $2 AND action IN ('publish', 'rollback') LIMIT 1`, [id, revision]);
    if (!was.rows.length) throw new CatalogError(409, 'NEVER_PUBLISHED', `ฉบับ ${revision} ไม่เคยเผยแพร่ ย้อนกลับไปไม่ได้`);
    if (t.enabled && t.live_revision === revision) throw new CatalogError(409, 'ALREADY_LIVE', `ฉบับ ${revision} เผยแพร่อยู่แล้ว`);
    const content = contentOf((await loadRevision(q, id, revision))!);
    const issues = await assetIssues(q, content);
    if (issues.length) throw new CatalogError(422, 'PUBLISH_BLOCKED', 'ภาพของฉบับนี้ไม่ครบ', { issues, byProgram: issuesByProgram(issues) });
    const before = liveTargets(t, t.live_revision ? contentOf((await loadRevision(q, id, t.live_revision))!) : null);
    const affected = [...new Set([...before, ...content.targets])];
    const releaseId = await insertRelease(q, { templateId: id, revision, action: 'rollback', targets: content.targets, affected, actor, requestId, note: why });
    await q.query(
      `UPDATE template_center_templates SET live_revision = $2, enabled = true, live_release_id = $3, updated_at = NOW() WHERE id = $1`,
      [id, revision, releaseId]);
    return {
      releaseId, templateId: id, revision, action: 'rollback', targets: content.targets,
      programs: programEffects(before, content.targets, true), replayed: false,
    };
  });
}

/** สิทธิ์อ่านคลังรายบัญชี (บัญชีทดสอบ / Ads ที่ยังไม่มีสินค้า) — ให้หรือถอนได้เฉพาะผู้มีสิทธิ์เผยแพร่ */
export async function setReadGrant(db: Db, actor: Actor, body: { userId?: unknown; program?: unknown; granted?: unknown }) {
  requirePublisher(actor);
  if (!Number.isInteger(body.userId) || !isProgram(body.program) || typeof body.granted !== 'boolean') {
    throw new CatalogError(400, 'GRANT', 'ต้องส่ง userId, program และ granted (true/false)');
  }
  if (body.granted) {
    await db.query(
      `INSERT INTO template_center_read_grants (user_id, program, granted_by) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING`,
      [body.userId, body.program, actor.userId]);
  } else {
    await db.query(`DELETE FROM template_center_read_grants WHERE user_id = $1 AND program = $2`, [body.userId, body.program]);
  }
  return { userId: body.userId, program: body.program, granted: body.granted };
}

export async function listLegacyMap(db: Db, program?: string) {
  const r = await db.query(
    `SELECT program, legacy_id, template_id FROM template_center_legacy_map WHERE ($1::varchar IS NULL OR program = $1) ORDER BY program, legacy_id`,
    [program && isProgram(program) ? program : null]);
  return r.rows.map((x) => ({ program: x.program, legacyId: x.legacy_id, templateId: x.template_id }));
}

export { ASSET_ID_RE };
