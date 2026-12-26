/**
 * หน้าเพิ่มเทมเพลต Thaimart — คนที่เจ้าของให้สิทธิ์ส่งแบบใหม่ เจ้าของอนุมัติแล้วจึงเข้าคลังกลาง
 *
 * สถานะ: draft → wait → (fix → wait)* → live
 *   - คนส่งแก้ได้เฉพาะงานตัวเองที่ยังไม่ส่ง (draft/fix) · รออนุมัติแล้วแก้ไม่ได้ เจ้าของจึงอนุมัติสิ่งที่เห็นจริง
 *   - อนุมัติใช้ saveDraft + publish ของคลังเดิม (service.ts) ด้วย requestId ที่ผูกกับฉบับที่ส่ง ทำซ้ำได้ไม่เกิดรายการซ้ำ
 */
import { randomUUID } from 'crypto';
import { SCHEMA_VERSION, validateDraft, ALBUM_SCENE_COUNT, LIMITS, ASSET_ID_RE, type Issue } from './schema.js';
import { CatalogError, saveDraft, publish, type Actor, type Db, type TxDb } from './service.js';

const PROGRAM = 'affiliate-link-post';
/** แบบที่เพิ่มจากหน้านี้ต่อท้ายชุดเดิม (100–390) เรียงตามลำดับที่ส่ง */
const SORT_BASE = 1000;
const SORT_SPAN = LIMITS.sortOrderMax - SORT_BASE;
const NOTE_MAX = 500;

/** ใช้เมื่อเว้นว่าง — ฉากชุดเดียวกับ DEFAULT_SCENES ใน programs/affiliate-link-post/album.py */
export const DEFAULT_SCENES = [
  'Macro detail of a visible feature or texture of the product.',
  'Realistic use of the product in context, from a different angle than a front view.',
  'Wide lifestyle shot showing the same product within the whole setting.',
];
export const DEFAULT_CAPTION = 'เปิดด้วยประโยชน์ที่เห็นภาพง่ายหนึ่งข้อ ตามด้วยข้อมูลจริงของสินค้า แล้วชวนดูรายละเอียด';

export type StudioRole = 'owner' | 'editor';
export interface StudioUser {
  userId: number;
  email: string;
  role: StudioRole;
}

export interface SubmissionRow {
  id: number;
  status: 'draft' | 'wait' | 'fix' | 'live';
  version: number;
  name: string;
  kind: 'single' | 'album';
  source_asset_id: string | null;
  preview_asset_id: string | null;
  image_prompt: string;
  scenes: string[];
  caption_guide: string;
  rights_confirmed: boolean;
  review_note: string | null;
  draft_request_id: string;
  publish_request_id: string;
  template_id: string | null;
  created_by: number | null;
  updated_at: string | Date;
}

interface SubmissionInput {
  name: string;
  kind: 'single' | 'album';
  sourceAssetId: string | null;
  previewAssetId: string | null;
  imagePrompt: string;
  scenes: string[];
  captionGuide: string;
  rightsConfirmed: boolean;
}

export async function studioRole(db: Db, userId: number | undefined, publishers: string[]): Promise<StudioUser | null> {
  const r = await db.query(
    `SELECT u.id, u.email, u.is_admin, u.is_super_admin, (e.user_id IS NOT NULL) AS editor
       FROM users u LEFT JOIN template_center_editors e ON e.user_id = u.id WHERE u.id = $1`, [userId]);
  const u = r.rows[0];
  if (!u) return null;
  const admin = u.is_admin === true || u.is_super_admin === true;
  const listed = publishers.includes(String(u.id)) || publishers.includes(String(u.email).toLowerCase());
  const role: StudioRole | null = admin && listed ? 'owner' : admin || u.editor ? 'editor' : null;
  return role && { userId: u.id, email: u.email, role };
}

function requireOwner(user: StudioUser) {
  if (user.role !== 'owner') throw new CatalogError(403, 'OWNER_ONLY', 'เฉพาะเจ้าของทำได้');
}

/** ข้อความที่คัดลอกจากเว็บหรือแชทมักมีอักขระที่มองไม่เห็นติดมา: ตัดออกให้ แทนที่จะให้คนส่งหาเอง */
function text(value: unknown, label: string, max: number): string {
  if (value === undefined || value === null) return '';
  if (typeof value !== 'string') throw new CatalogError(400, 'TYPE', `${label}ต้องเป็นข้อความ`);
  const clean = value.replace(/\r\n?/g, '\n').replace(/[\p{Cf}\p{Co}]/gu, '').trim();
  if (clean.length > max) throw new CatalogError(422, 'TOO_LONG', `${label}ยาวเกิน ${max} ตัวอักษร`);
  return clean;
}

function asset(value: unknown): string | null {
  if (value === undefined || value === null || value === '') return null;
  if (typeof value !== 'string' || !ASSET_ID_RE.test(value)) throw new CatalogError(400, 'ASSET', 'อ้างภาพไม่ถูกต้อง อัปโหลดใหม่');
  return value;
}

function readInput(body: Record<string, unknown>): SubmissionInput {
  if (body.kind !== 'single' && body.kind !== 'album') throw new CatalogError(400, 'KIND', 'เลือกภาพเดี่ยวหรือชุด 4 ภาพ');
  const raw = Array.isArray(body.scenes) ? body.scenes.slice(0, ALBUM_SCENE_COUNT) : [];
  return {
    name: text(body.name, 'ชื่อเทมเพลต', LIMITS.name),
    kind: body.kind,
    sourceAssetId: asset(body.sourceAssetId),
    previewAssetId: asset(body.previewAssetId),
    imagePrompt: text(body.imagePrompt, 'Prompt สร้างภาพ', LIMITS.longText),
    scenes: Array.from({ length: ALBUM_SCENE_COUNT }, (_, i) => text(raw[i], `Prompt ภาพที่ ${i + 2}`, LIMITS.shortText)),
    captionGuide: text(body.captionGuide, 'แนวแคปชัน', LIMITS.shortText),
    rightsConfirmed: body.rightsConfirmed === true,
  };
}

/** ข้อมูลที่จะเข้าคลังจริง ช่องที่เว้นว่างได้ใช้ค่ามาตรฐาน */
export function draftOf(s: SubmissionInput, id: number) {
  const album = s.kind === 'album'
    ? { photoFormat: 'album', albumScenes: s.scenes.map((scene, i) => scene || DEFAULT_SCENES[i]) } : {};
  return {
    schemaVersion: SCHEMA_VERSION,
    name: s.name,
    category: 'เทมเพลตจากทีม',
    sortOrder: SORT_BASE + (id % SORT_SPAN),
    sourceAssetId: s.sourceAssetId,
    previewAssetId: s.previewAssetId,
    previewKind: 'reference',
    previewCleared: s.rightsConfirmed,
    brief: 'เพิ่มจากหน้าเพิ่มเทมเพลต',
    targets: [PROGRAM],
    variants: { [PROGRAM]: { imagePrompt: s.imagePrompt, captionGuide: s.captionGuide || DEFAULT_CAPTION, ...album } },
    manualOverrides: [],
  };
}

const FIELD_NAMES: [RegExp, string][] = [
  [/imagePrompt$/, 'Prompt สร้างภาพ'], [/captionGuide$/, 'แนวแคปชัน'], [/^\/name$/, 'ชื่อเทมเพลต'],
];
function issueText(issue: Issue): string {
  const scene = /albumScenes\/(\d)$/.exec(issue.path);
  const label = scene ? `Prompt ภาพที่ ${Number(scene[1]) + 2}` : FIELD_NAMES.find(([re]) => re.test(issue.path))?.[1];
  return label ? `${label}: ${issue.message}` : issue.message;
}

/** ตรวจด้วยกติกาเดียวกับตอนเผยแพร่ ให้คนส่งเห็นปัญหาก่อน ไม่ใช่เจ้าของเจอตอนกดอนุมัติ */
function requireComplete(input: SubmissionInput) {
  if (!input.previewAssetId || !input.sourceAssetId) throw new CatalogError(422, 'IMAGE', 'ใส่ภาพให้ครบก่อน');
  if (!input.name) throw new CatalogError(422, 'NAME', 'ตั้งชื่อเทมเพลตก่อน');
  if (!input.imagePrompt) throw new CatalogError(422, 'PROMPT', 'ใส่ Prompt สร้างภาพก่อน');
  if (!input.rightsConfirmed) throw new CatalogError(422, 'RIGHTS', 'ยืนยันสิทธิ์ใช้ภาพก่อน');
  const issues = validateDraft(draftOf(input, 1), { forPublish: true });
  if (issues.length) throw new CatalogError(422, 'INVALID', issueText(issues[0]), { issues: issues.map(issueText) });
}

/** คู่ภาพต้องเป็นของจริงที่คนนี้มีสิทธิ์ใช้: อัปเอง หรือเป็นภาพของงานนี้อยู่แล้ว */
async function requireOwnImage(q: Db, input: SubmissionInput, user: StudioUser, current?: SubmissionRow) {
  if (!input.previewAssetId && !input.sourceAssetId) return;
  if (current && current.preview_asset_id === input.previewAssetId && current.source_asset_id === input.sourceAssetId) return;
  const r = await q.query(
    `SELECT 1 FROM template_center_assets p JOIN template_center_studio_uploads u ON u.preview_asset_id = p.id
      WHERE p.id = $1 AND p.derived_from = $2 AND u.user_id = $3`, [input.previewAssetId, input.sourceAssetId, user.userId]);
  if (!r.rows.length) throw new CatalogError(422, 'ASSET', 'ไม่พบภาพที่อัปโหลด เลือกภาพใหม่');
}

export async function recordUpload(db: Db, user: StudioUser, previewAssetId: string) {
  await db.query(`INSERT INTO template_center_studio_uploads (user_id, preview_asset_id) VALUES ($1, $2) ON CONFLICT DO NOTHING`,
    [user.userId, previewAssetId]);
}

export function shapeSubmission(s: SubmissionRow & { email?: string | null }, user: StudioUser) {
  return {
    id: s.id, status: s.status, version: s.version, name: s.name, kind: s.kind,
    sourceAssetId: s.source_asset_id, previewAssetId: s.preview_asset_id,
    imagePrompt: s.image_prompt, scenes: s.scenes, captionGuide: s.caption_guide,
    rightsConfirmed: s.rights_confirmed, reviewNote: s.review_note, templateId: s.template_id,
    mine: s.created_by === user.userId, by: s.email ?? null, updatedAt: s.updated_at,
  };
}

async function load(q: Db, id: number, lock = false): Promise<SubmissionRow> {
  const r = await q.query(`SELECT * FROM template_center_submissions WHERE id = $1${lock ? ' FOR UPDATE' : ''}`, [id]);
  if (!r.rows[0]) throw new CatalogError(404, 'NOT_FOUND', 'ไม่พบงานนี้');
  return r.rows[0] as SubmissionRow;
}

function requireVersion(row: SubmissionRow, version: unknown) {
  if (row.version !== version) throw new CatalogError(409, 'CHANGED', 'งานนี้ถูกแก้จากที่อื่นแล้ว เปิดดูใหม่ก่อน');
}

/** เจ้าของแก้งานที่รออนุมัติหรือขอให้แก้ได้ทุกคน · คนส่งแก้ได้เฉพาะงานตัวเองที่ยังไม่ส่ง */
function requireEditable(row: SubmissionRow, user: StudioUser) {
  const mine = row.created_by === user.userId;
  if (!mine && (user.role !== 'owner' || row.status === 'draft')) throw new CatalogError(404, 'NOT_FOUND', 'ไม่พบงานนี้');
  if (row.status === 'live') throw new CatalogError(409, 'LIVE', 'แบบนี้เผยแพร่ไปแล้ว');
  if (row.status === 'wait' && user.role !== 'owner') throw new CatalogError(409, 'WAITING', 'ส่งไปแล้ว รอเจ้าของตรวจก่อน');
}

const valuesOf = (s: SubmissionInput) =>
  [s.name, s.kind, s.sourceAssetId, s.previewAssetId, s.imagePrompt, JSON.stringify(s.scenes), s.captionGuide, s.rightsConfirmed];

export async function createSubmission(db: Db, user: StudioUser, body: Record<string, unknown>) {
  const input = readInput(body);
  const submit = body.submit === true;
  if (submit) requireComplete(input);
  await requireOwnImage(db, input, user);
  const r = await db.query(
    `INSERT INTO template_center_submissions (name, kind, source_asset_id, preview_asset_id, image_prompt, scenes, caption_guide,
       rights_confirmed, status, draft_request_id, publish_request_id, created_by)
     VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7, $8, $9, $10, $11, $12) RETURNING *`,
    [...valuesOf(input), submit ? 'wait' : 'draft', randomUUID(), randomUUID(), user.userId]);
  return shapeSubmission(r.rows[0], user);
}

export async function updateSubmission(db: TxDb, user: StudioUser, id: number, body: Record<string, unknown>) {
  const input = readInput(body);
  return db.tx(async (q) => {
    const row = await load(q, id, true);
    requireEditable(row, user);
    requireVersion(row, body.version);
    // เจ้าของแก้งานของคนอื่นแล้วยังต้องอยู่ในคิวเดิม ไม่ตกกลับเป็นร่างที่ไม่มีใครเห็น
    const status = body.submit === true ? 'wait' : row.created_by === user.userId && row.status === 'wait' ? 'draft' : row.status;
    if (status === 'wait') requireComplete(input);
    await requireOwnImage(q, input, user, row);
    // เนื้อหาเปลี่ยน = คำขอเข้าคลังชุดใหม่ (requestId เดิมใช้กับเนื้อหาอื่นไม่ได้)
    const r = await q.query(
      `UPDATE template_center_submissions SET name = $1, kind = $2, source_asset_id = $3, preview_asset_id = $4, image_prompt = $5,
         scenes = $6::jsonb, caption_guide = $7, rights_confirmed = $8, status = $9, draft_request_id = $10, publish_request_id = $11,
         version = version + 1, updated_at = NOW() WHERE id = $12 RETURNING *`,
      [...valuesOf(input), status, randomUUID(), randomUUID(), id]);
    return shapeSubmission(r.rows[0], user);
  });
}

export async function deleteSubmission(db: TxDb, user: StudioUser, id: number, version: unknown) {
  return db.tx(async (q) => {
    const row = await load(q, id, true);
    if (row.created_by !== user.userId) throw new CatalogError(404, 'NOT_FOUND', 'ไม่พบงานนี้');
    if (row.status !== 'draft' && row.status !== 'fix') throw new CatalogError(409, 'WAITING', 'ลบได้เฉพาะร่างหรืองานที่ขอให้แก้');
    requireVersion(row, version);
    await q.query(`DELETE FROM template_center_submissions WHERE id = $1`, [id]);
    return { deleted: true };
  });
}

export async function returnSubmission(db: TxDb, user: StudioUser, id: number, body: Record<string, unknown>) {
  requireOwner(user);
  const why = text(body.note, 'สิ่งที่อยากให้แก้', NOTE_MAX);
  if (!why) throw new CatalogError(422, 'NOTE', 'บอกสิ่งที่อยากให้แก้ก่อน');
  return db.tx(async (q) => {
    const row = await load(q, id, true);
    if (row.status !== 'wait') throw new CatalogError(409, 'NOT_WAITING', 'งานนี้ไม่ได้รออนุมัติแล้ว');
    requireVersion(row, body.version);
    const r = await q.query(
      `UPDATE template_center_submissions SET status = 'fix', review_note = $2, reviewed_by = $3, version = version + 1, updated_at = NOW()
        WHERE id = $1 RETURNING *`, [id, why, user.userId]);
    return shapeSubmission(r.rows[0], user);
  });
}

/** อนุมัติฉบับที่เห็น → ร่างในคลัง → เผยแพร่ · ล้มกลางทางแล้วกดซ้ำได้ ขั้นที่ทำแล้วคืนผลเดิม */
export async function approveSubmission(db: TxDb, user: StudioUser, id: number, version: unknown) {
  requireOwner(user);
  const actor: Actor = { userId: user.userId, canPublish: true };
  // จองทั้งขั้นตอนไว้ใน transaction เดียว: คนส่งแก้หรือเจ้าของส่งกลับพร้อมกันไม่ได้
  return db.tx(async (q) => {
    const row = await load(q, id, true);
    if (row.status === 'live') return shapeSubmission(row, user);
    if (row.status !== 'wait') throw new CatalogError(409, 'NOT_WAITING', 'งานนี้ไม่ได้รออนุมัติแล้ว');
    requireVersion(row, version);
    const inner: TxDb = { query: (t, v) => q.query(t, v), tx: (fn) => fn(q) };
    const input = readInput({
      name: row.name, kind: row.kind, sourceAssetId: row.source_asset_id, previewAssetId: row.preview_asset_id,
      imagePrompt: row.image_prompt, scenes: row.scenes, captionGuide: row.caption_guide, rightsConfirmed: row.rights_confirmed,
    });
    requireComplete(input);
    const saved = await saveDraft(inner, actor, { requestId: row.draft_request_id, draft: draftOf(input, row.id) }) as
      { templateId: string; revision: number; digest: string };
    await publish(inner, actor, saved.templateId, {
      requestId: row.publish_request_id, revision: saved.revision, digest: saved.digest, expectedLiveRevision: null,
    });
    const r = await q.query(
      `UPDATE template_center_submissions SET status = 'live', template_id = $2, reviewed_by = $3, review_note = NULL,
         version = version + 1, updated_at = NOW() WHERE id = $1 RETURNING *`, [id, saved.templateId, user.userId]);
    return shapeSubmission(r.rows[0], user);
  });
}

/** งานที่ยังไม่เข้าคลัง (เจ้าของไม่เห็นร่างที่คนอื่นยังไม่ส่ง) + แบบในคลังของ Thaimart */
export async function listStudio(db: Db, user: StudioUser) {
  const waiting = await db.query(
    `SELECT s.*, u.email FROM template_center_submissions s LEFT JOIN users u ON u.id = s.created_by
      WHERE s.status <> 'live' AND (s.created_by = $1 OR ($2 AND s.status <> 'draft'))
      ORDER BY s.updated_at DESC, s.id DESC`, [user.userId, user.role === 'owner']);
  const live = await db.query(
    `SELECT t.id, t.enabled, t.live_revision, t.updated_at, r.name, r.preview_asset_id, r.variants, r.targets, s.created_by, u.email
       FROM template_center_templates t
       JOIN template_center_revisions r ON r.template_id = t.id AND r.revision = t.live_revision
       LEFT JOIN template_center_submissions s ON s.template_id = t.id
       LEFT JOIN users u ON u.id = s.created_by
      WHERE r.targets @> $1::jsonb AND (t.enabled OR $2)
      ORDER BY t.updated_at DESC, r.sort_order, t.id`, [JSON.stringify([PROGRAM]), user.role === 'owner']);
  return {
    submissions: waiting.rows.map((s) => shapeSubmission(s, user)),
    templates: live.rows.map((t) => ({
      templateId: t.id, name: t.name, enabled: t.enabled, liveRevision: t.live_revision,
      kind: t.variants?.[PROGRAM]?.photoFormat === 'album' ? 'album' : 'single',
      previewAssetId: t.variants?.[PROGRAM]?.previewAssetId ?? t.preview_asset_id,
      // แบบที่ใช้ร่วมกับโปรแกรมอื่น ปิดจากหน้านี้ไม่ได้ (ปิดแล้วหายจากทุกโปรแกรม)
      shared: Array.isArray(t.targets) && t.targets.some((p: string) => p !== PROGRAM),
      mine: t.created_by === user.userId, by: user.role === 'owner' ? t.email ?? null : null, updatedAt: t.updated_at,
    })),
  };
}

/** ภาพที่คนนี้เปิดดูได้: อัปเอง · งานที่ตัวเองเห็น · แบบที่ลูกค้าเห็นอยู่แล้ว */
export async function studioAsset(db: Db, user: StudioUser, assetId: string) {
  const r = await db.query(
    `SELECT a.object_key, a.mime FROM template_center_assets a
      WHERE a.id = $1 AND a.kind = 'preview' AND ($3
        OR EXISTS (SELECT 1 FROM template_center_studio_uploads p WHERE p.preview_asset_id = a.id AND p.user_id = $2)
        OR EXISTS (SELECT 1 FROM template_center_submissions s WHERE s.preview_asset_id = a.id AND s.created_by = $2)
        OR EXISTS (SELECT 1 FROM template_center_templates t
                     JOIN template_center_revisions v ON v.template_id = t.id AND v.revision = t.live_revision
                    WHERE t.enabled AND v.targets @> $4::jsonb
                      AND (v.preview_asset_id = a.id OR v.variants -> $5 ->> 'previewAssetId' = a.id)))`,
    [assetId, user.userId, user.role === 'owner', JSON.stringify([PROGRAM]), PROGRAM]);
  return (r.rows[0] as { object_key: string; mime: string } | undefined) ?? null;
}

/** ปิด/เปิดจากหน้านี้ได้เฉพาะแบบที่ใช้กับ Thaimart อย่างเดียว · แบบที่ใช้ร่วมโปรแกรมอื่นต้องสั่งผ่าน tc */
export async function requireThaimartOnly(db: Db, user: StudioUser, templateId: string) {
  requireOwner(user);
  const r = await db.query(
    `SELECT v.targets FROM template_center_templates t
       JOIN template_center_revisions v ON v.template_id = t.id AND v.revision = t.live_revision WHERE t.id = $1`, [templateId]);
  const targets = r.rows[0]?.targets;
  if (!Array.isArray(targets) || !targets.includes(PROGRAM)) throw new CatalogError(404, 'NOT_FOUND', 'ไม่พบเทมเพลตนี้');
  if (targets.some((p: string) => p !== PROGRAM)) {
    throw new CatalogError(409, 'SHARED', 'เทมเพลตนี้ใช้ร่วมกับโปรแกรมอื่น ปิดจากหน้านี้ไม่ได้');
  }
}

// ---------------------------------------------------------------- คนที่เพิ่มเทมเพลตได้

export async function listEditors(db: Db, user: StudioUser) {
  requireOwner(user);
  const r = await db.query(
    `SELECT u.id, u.email FROM template_center_editors e JOIN users u ON u.id = e.user_id ORDER BY e.created_at, u.email`);
  return r.rows as { id: number; email: string }[];
}

export async function grantEditor(db: Db, user: StudioUser, email: unknown) {
  requireOwner(user);
  const wanted = typeof email === 'string' ? email.trim().toLowerCase() : '';
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(wanted)) throw new CatalogError(400, 'EMAIL', 'อีเมลไม่ถูกต้อง');
  const found = await db.query(`SELECT id, email FROM users WHERE LOWER(email) = $1`, [wanted]);
  if (!found.rows[0]) throw new CatalogError(404, 'NO_ACCOUNT', 'ยังไม่มีบัญชีนี้ ให้เพื่อนล็อกอินเว็บ Triple School ครั้งแรกก่อน แล้วค่อยให้สิทธิ์');
  await db.query(`INSERT INTO template_center_editors (user_id, granted_by) VALUES ($1, $2) ON CONFLICT (user_id) DO NOTHING`,
    [found.rows[0].id, user.userId]);
  return { id: found.rows[0].id, email: found.rows[0].email };
}

export async function revokeEditor(db: Db, user: StudioUser, id: number) {
  requireOwner(user);
  await db.query(`DELETE FROM template_center_editors WHERE user_id = $1`, [id]);
  return { revoked: true };
}
