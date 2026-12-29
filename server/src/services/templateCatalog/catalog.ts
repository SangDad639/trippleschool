/**
 * คลัง Template กลาง — ฝั่งโปรแกรมลูกค้า (อ่านอย่างเดียว)
 *
 * GET /api/template-center/v1/catalog/:program คืน manifest เต็มของโปรแกรมนั้น:
 *   รายการที่เผยแพร่และเปิดใช้อยู่ + payload เฉพาะของโปรแกรมนั้น + ภาพตัวอย่างที่อนุญาตแล้ว
 *   ไม่ส่ง brief / ภาพต้นฉบับ / ประวัติผู้ดูแล / Prompt ของโปรแกรมอื่น
 *   items ว่างก็คืน 200 พร้อม releaseId เพื่อให้ client รู้ว่า "ถอนหมดแล้ว" ต่างจาก "โหลดไม่สำเร็จ"
 *
 * สิทธิ์: token ต้องออกให้โปรแกรมที่อ่าน (claim app) + เครื่องที่ถือเซสชัน + สิทธิ์ใช้โปรแกรม
 *   ดู CATALOG_ACCESS ด้านล่าง · โปรแกรมที่ยังไม่เปิดขาย (COMING_SOON_PROGRAMS) อ่านได้เฉพาะแอดมินและบัญชีที่ให้สิทธิ์รายคน (tc grant)
 */
import { type Program, PROGRAMS, canonicalJson, sha256Hex, programPayload, previewAssetFor, servedTo } from './schema.js';
import { contentOf, loadRevision, type Db, CatalogError } from './service.js';

export const CATALOG_API_PREFIX = '/api/template-center/v1/catalog';

/**
 * ใครอ่านคลังของโปรแกรมไหนได้
 *   apps        — claim `app` ของ token desktop ที่รับ (ตรงกับ app_key ใน desktop_app_access)
 *   entitlement — edition: สิทธิ์ full ของโปรแกรมนั้น (ซื้อ/สมาชิกรายปี/แอดมิน) หรือ grant รายบัญชี
 *                 grant:   ต้องมีแถวใน template_center_read_grants เท่านั้น
 * Shopee to Facebook Ads ยังไม่มีสินค้าและไม่มีระบบล็อกอินของตัวเอง — ใช้บัญชี Triple School
 * ที่ล็อกอินใน MV Studio (support.py ของ Ads ใช้ทางเดียวกัน) + สิทธิ์อ่านคลังที่ผู้ดูแลให้เป็นราย
 */
export const CATALOG_ACCESS: Record<Program, { apps: string[]; entitlement: 'edition' | 'grant' }> = {
  'affiliate-link-post': { apps: ['affiliate-link-post'], entitlement: 'edition' },
  'shopee-affiliate-auto': { apps: ['shopee-affiliate-auto'], entitlement: 'edition' },
  'shopee-to-facebook-ads-affiliate': { apps: ['mvstudio'], entitlement: 'grant' },
};

export interface CatalogUser {
  id: number;
  email: string;
  is_admin: boolean | null;
  is_super_admin: boolean | null;
}

export interface CatalogDeps {
  /** สิทธิ์ full ของโปรแกรม (production: mvstudioEdition(db, user, slug) === 'full') */
  entitled(db: Db, user: CatalogUser, program: Program): Promise<boolean>;
  /** โปรแกรมที่ปิดคลังกลางชั่วคราว (สวิตช์ย้อนกลับไปใช้คลังเดิม) */
  offPrograms(): Program[];
}

export interface AccessInput {
  userId?: number;
  app?: unknown;
  deviceId?: string;
}

function isAdmin(u: CatalogUser) {
  return u.is_admin === true || u.is_super_admin === true;
}

/**
 * ตรวจสิทธิ์อ่านคลัง — คืนบัญชีเมื่อผ่าน, โยน CatalogError เมื่อไม่ผ่าน
 * แอดมินอ่านได้ทุกโปรแกรมด้วย token เว็บ (ใช้ตรวจผลหลังเผยแพร่) · token desktop ของโปรแกรมอื่นอ่านไม่ได้
 */
export async function checkCatalogAccess(db: Db, deps: CatalogDeps, program: Program, input: AccessInput): Promise<CatalogUser> {
  if (!input.userId) throw new CatalogError(401, 'UNAUTHORIZED', 'เข้าสู่ระบบก่อน');
  const found = await db.query(`SELECT id, email, is_admin, is_super_admin FROM users WHERE id = $1`, [input.userId]);
  const user = found.rows[0] as CatalogUser | undefined;
  if (!user) throw new CatalogError(401, 'UNAUTHORIZED', 'ไม่พบบัญชีนี้แล้ว');
  const app = typeof input.app === 'string' ? input.app : null;
  if (!app) {
    if (isAdmin(user)) return user;
    throw new CatalogError(401, 'TOKEN_APP_MISMATCH', 'เข้าสู่ระบบจากโปรแกรมก่อน');
  }
  const rule = CATALOG_ACCESS[program];
  if (!rule.apps.includes(app)) throw new CatalogError(401, 'TOKEN_APP_MISMATCH', 'token นี้ไม่ได้ออกให้โปรแกรมนี้');

  const bound = await db.query(`SELECT device_id FROM desktop_app_access WHERE user_id = $1 AND app_key = $2`, [user.id, app]);
  const device = bound.rows[0]?.device_id as string | null | undefined;
  if (!device || !input.deviceId) throw new CatalogError(401, 'DEVICE_REQUIRED', 'เข้าสู่ระบบบนเครื่องนี้ใหม่อีกครั้ง');
  if (device !== input.deviceId) throw new CatalogError(401, 'DEVICE_CHANGED', 'บัญชีนี้ถูกใช้งานบนเครื่องอื่น');

  const grant = await db.query(`SELECT 1 FROM template_center_read_grants WHERE user_id = $1 AND program = $2`, [user.id, program]);
  if (grant.rows.length) return user;
  if (rule.entitlement === 'edition' && (isAdmin(user) || (await deps.entitled(db, user, program)))) return user;
  throw new CatalogError(403, 'NOT_ENTITLED', 'บัญชีนี้ยังไม่มีสิทธิ์รับคลัง Template ของโปรแกรมนี้');
}

interface LiveRow {
  id: string;
  live_revision: number;
}

export interface CatalogBody {
  schemaVersion: number;
  program: Program;
  mode: 'on' | 'off';
  releaseId: number;
  items: unknown[];
  assets: unknown[];
}

/** manifest ของโปรแกรม — ETag คำนวณจากโปรแกรม + เนื้อหาที่ส่ง (ไม่รวมเวลา) */
export async function buildCatalog(db: Db, deps: Pick<CatalogDeps, 'offPrograms'>, program: Program, catalogSchema = 1): Promise<{ body: CatalogBody; etag: string }> {
  const rel = await db.query(
    `SELECT COALESCE(MAX(release_id), 0)::int AS release_id FROM template_center_releases WHERE jsonb_exists(affected_programs, $1)`, [program]);
  const releaseId = Number(rel.rows[0].release_id);
  const off = deps.offPrograms().includes(program);
  const items: Record<string, unknown>[] = [];
  const assets = new Map<string, Record<string, unknown>>();

  if (!off) {
    const live = await db.query(
      `SELECT t.id, t.live_revision FROM template_center_templates t
         JOIN template_center_revisions r ON r.template_id = t.id AND r.revision = t.live_revision
        WHERE t.enabled AND jsonb_exists(r.targets, $1)`, [program]);
    const legacy = await db.query(`SELECT legacy_id, template_id FROM template_center_legacy_map WHERE program = $1`, [program]);
    const legacyOf = new Map<string, string[]>();
    for (const l of legacy.rows) legacyOf.set(l.template_id, [...(legacyOf.get(l.template_id) ?? []), l.legacy_id]);

    for (const row of live.rows as LiveRow[]) {
      const content = contentOf((await loadRevision(db, row.id, row.live_revision))!);
      if (!servedTo(content, program, catalogSchema)) continue;
      const payload = programPayload(content, program, catalogSchema)!;
      const previewId = content.previewCleared ? previewAssetFor(content, program) : null;
      let preview: Record<string, unknown> | null = null;
      if (previewId) {
        const a = (await db.query(`SELECT id, mime, bytes, width, height, sha256 FROM template_center_assets WHERE id = $1 AND kind = 'preview'`, [previewId])).rows[0];
        if (a) {
          preview = { assetId: a.id, sha256: a.sha256, kind: content.previewKind };
          assets.set(a.id, {
            assetId: a.id, sha256: a.sha256, mime: a.mime, bytes: a.bytes, width: a.width, height: a.height,
            path: `${CATALOG_API_PREFIX}/${program}/assets/${a.id}`,
          });
        }
      }
      items.push({
        id: row.id,
        revision: row.live_revision,
        name: content.name,
        category: content.category,
        sortOrder: content.sortOrder,
        legacyIds: (legacyOf.get(row.id) ?? []).sort(),
        checksum: 'sha256:' + sha256Hex(canonicalJson(payload)),
        preview,
        payload,
      });
    }
    items.sort((a, b) => (a.sortOrder as number) - (b.sortOrder as number)
      || String(a.name).localeCompare(String(b.name)) || String(a.id).localeCompare(String(b.id)));
  }
  const body: CatalogBody = {
    schemaVersion: catalogSchema,
    program,
    mode: off ? 'off' : 'on',
    releaseId,
    items,
    assets: [...assets.values()].sort((a, b) => String(a.assetId).localeCompare(String(b.assetId))),
  };
  const etag = '"' + sha256Hex(canonicalJson(body)).slice(0, 40) + '"';
  return { body, etag };
}

/** ภาพตัวอย่างที่โปรแกรมนี้มีสิทธิ์โหลด: ต้องเป็น preview ของรายการที่เปิดใช้อยู่ของโปรแกรมนี้เท่านั้น */
export async function catalogAsset(db: Db, deps: Pick<CatalogDeps, 'offPrograms'>, program: Program, assetIdValue: string) {
  if (deps.offPrograms().includes(program)) return null;
  const r = await db.query(
    `SELECT a.object_key, a.mime, a.sha256 FROM template_center_assets a
      WHERE a.id = $2 AND (a.kind = 'preview' OR a.mime = 'video/mp4') AND EXISTS (
        SELECT 1 FROM template_center_templates t
          JOIN template_center_revisions r ON r.template_id = t.id AND r.revision = t.live_revision
         WHERE t.enabled AND r.preview_cleared AND jsonb_exists(r.targets, $1)
           AND (COALESCE(r.variants -> $1 ->> 'previewAssetId', r.preview_asset_id) = a.id
             OR (a.mime = 'video/mp4' AND r.variants -> $1 -> 'video' ->> 'exampleAssetId' = a.id)))`,
    [program, assetIdValue]);
  return (r.rows[0] as { object_key: string; mime: string; sha256: string } | undefined) ?? null;
}

export function parseOffPrograms(raw: string | undefined): Program[] {
  return (raw ?? '').split(',').map((s) => s.trim()).filter((s): s is Program => (PROGRAMS as readonly string[]).includes(s));
}
