/**
 * คลัง Template กลาง — schema ของร่าง (ไฟล์ที่ Agent เขียน) + กฎตรวจ + digest + diff
 *
 * ไฟล์นี้ไม่มี side effect และไม่แตะ DB/S3 — ใช้ร่วมกันโดย
 *   - server  (services/templateCatalog/service.ts ตรวจซ้ำก่อนบันทึก/เผยแพร่)
 *   - CLI     (tools/template-center/cli.ts ตรวจร่างในเครื่องแบบออฟไลน์)
 * แผนงาน: docs/template-center/PLAN.md · ตัวอย่างข้อมูล: docs/template-center/AGENT-WORKFLOW.md
 */
import { createHash } from 'crypto';

/** รุ่นของ "ร่าง" ที่ Agent เขียน — คนละเลขกับรุ่นข้อมูลที่ส่งให้โปรแกรมด้านล่าง */
export const SCHEMA_VERSION = 1;
/** รุ่นข้อมูลที่ส่งให้โปรแกรม — โปรแกรมขอด้วย ?schema=N · ไม่ส่งมา = 1 (Thaimart 0.1.2/0.1.3) */
export const CATALOG_SCHEMA_MAX = 3;

/** รหัสโปรแกรมปลายทาง — ตรงกับชื่อโฟลเดอร์ programs/<id> และ slug ฝั่ง server */
export const PROGRAMS = ['affiliate-link-post', 'shopee-affiliate-auto', 'shopee-to-facebook-ads-affiliate'] as const;
export type Program = (typeof PROGRAMS)[number];

export const PROGRAM_LABELS: Record<Program, string> = {
  'affiliate-link-post': 'Thaimart',
  'shopee-affiliate-auto': 'Shopee Auto',
  'shopee-to-facebook-ads-affiliate': 'Shopee to Facebook Ads',
};

export const ADS_FORMATS = ['square', 'carousel', 'video'] as const;
/** ตัวแปรที่ Ads แทนค่าได้จริงใน captionPattern (workflow.py แทน {สินค้า} {ราคา}) */
export const ADS_CAPTION_VARIABLES = ['สินค้า', 'ราคา'] as const;
/** องศาเอียงภาพปกของ Ads (templates.py STYLES ใช้ -8..14, แม่แบบที่แกะเองใช้ ±8) */
export const ADS_ANGLE_MIN = -30;
export const ADS_ANGLE_MAX = 30;

export const LIMITS = {
  name: 80,
  category: 60,
  brief: 1000,
  shortText: 600,
  longText: 2000,
  sortOrderMax: 100000,
  manualOverrides: 50,
} as const;

/** ฟิลด์ข้อความของแต่ละโปรแกรม — required ต้องไม่ว่าง · ฟิลด์ที่ไม่อยู่ในรายการถูกปฏิเสธ */
const TEXT_FIELDS: Record<Program, { required: Record<string, number>; optional: Record<string, number> }> = {
  'affiliate-link-post': {
    required: { imagePrompt: LIMITS.longText, captionGuide: LIMITS.shortText },
    optional: {},
  },
  'shopee-affiliate-auto': {
    required: {
      scene: LIMITS.shortText,
      presenter: LIMITS.shortText,
      motion: LIMITS.shortText,
      hook: LIMITS.shortText,
      videoPrompt: LIMITS.longText,
      scriptGuide: LIMITS.shortText,
      captionGuide: LIMITS.shortText,
    },
    optional: {},
  },
  'shopee-to-facebook-ads-affiliate': {
    required: { description: LIMITS.shortText, captionPattern: LIMITS.shortText },
    optional: {},
  },
};
/** ฟิลด์ที่ไม่ใช่ข้อความของแต่ละโปรแกรม (ตรวจแยกในฟังก์ชันของโปรแกรมนั้น) */
const EXTRA_FIELDS: Record<Program, string[]> = {
  'affiliate-link-post': ['previewAssetId', 'albumScenes', 'photoFormat'],
  'shopee-affiliate-auto': ['previewAssetId'],
  'shopee-to-facebook-ads-affiliate': ['previewAssetId', 'palette', 'angle', 'formats', 'directions'],
};

/**
 * ฟิลด์ที่เพิ่มหลังข้อมูลรุ่น 1 — โปรแกรมที่ขอรุ่นต่ำกว่านี้ไม่ได้รับฟิลด์นั้น
 * (ตัวตรวจของโปรแกรมรุ่นเก่าเจอฟิลด์ที่ไม่รู้จักแล้วทิ้งทั้งชุด) · เพิ่มฟิลด์ใหม่ทุกครั้งต้องลงตารางนี้
 */
export const VIDEO_CATALOG_SCHEMA = 3;
export const VIDEO_SYSTEM_LIMIT = 24000;

const FIELD_SINCE: Record<Program, Record<string, number>> = {
  'affiliate-link-post': { albumScenes: 2, photoFormat: 2, video: VIDEO_CATALOG_SCHEMA },
  'shopee-affiliate-auto': { video: VIDEO_CATALOG_SCHEMA },
  'shopee-to-facebook-ads-affiliate': { video: VIDEO_CATALOG_SCHEMA },
};
/** ฉากของภาพที่ 2, 3 และ 4 ในโพสต์ชุด 4 ภาพ (ภาพที่ 1 ใช้ imagePrompt) */
export const ALBUM_SCENE_COUNT = 3;

const TOP_FIELDS = [
  'schemaVersion', 'templateId', 'baseRevision', 'name', 'category', 'sortOrder',
  'sourceAssetId', 'previewAssetId', 'previewKind', 'previewCleared',
  'brief', 'targets', 'variants', 'manualOverrides',
] as const;

/** ฟิลด์ที่เป็นเนื้อหาของ revision (ไม่รวม templateId/baseRevision ซึ่งเป็นคำสั่งแก้) */
export const CONTENT_FIELDS = [
  'schemaVersion', 'name', 'category', 'sortOrder', 'sourceAssetId', 'previewAssetId',
  'previewKind', 'previewCleared', 'brief', 'targets', 'variants', 'manualOverrides',
] as const;

export const PREVIEW_KINDS = ['reference', 'generated'] as const;

export interface DraftDoc {
  schemaVersion: number;
  templateId?: string;
  baseRevision?: number;
  name: string;
  category: string;
  sortOrder: number;
  sourceAssetId: string | null;
  previewAssetId: string | null;
  /** reference = ภาพอ้างอิงจากต้นทาง (ไม่ใช่ผลสร้างจริง) · generated = ผลสร้างจริงที่อนุญาตให้ใช้ */
  previewKind: (typeof PREVIEW_KINDS)[number];
  /** เจ้าของยืนยันว่าภาพตัวอย่างส่งถึงลูกค้าได้ (สิทธิ์ภาพ/ไม่มีบุคคล โลโก้ที่ไม่ได้รับอนุญาต) */
  previewCleared: boolean;
  brief: string;
  targets: Program[];
  variants: Partial<Record<Program, Record<string, unknown>>>;
  manualOverrides: string[];
}

export type RevisionContent = Omit<DraftDoc, 'templateId' | 'baseRevision'>;

export interface Issue {
  path: string;
  program?: Program;
  code: string;
  message: string;
}

export interface ValidateOptions {
  /** ตรวจระดับเผยแพร่: ต้องมีภาพตัวอย่างที่อนุญาตแล้ว */
  forPublish?: boolean;
}

export const TEMPLATE_ID_RE = /^tpl_[a-f0-9]{12}$/;
export const ASSET_ID_RE = /^ast_[a-f0-9]{24}$/;
const HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/;
// eslint-disable-next-line no-control-regex
const CONTROL_RE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/;
// อักขระจัดรูปแบบที่มองไม่เห็น (zero-width, bidi override) และ private use — ซ่อนคำสั่งจากผู้ตรวจได้
const INVISIBLE_RE = /[\p{Cf}\p{Co}]/u;
const URL_RE = /(https?:\/\/|www\.|\b[a-z0-9-]+\.(?:com|net|org|co|th|ly|me|io|app|link|shop|page|gl|to|cc|xyz|info|biz)\b(?:\/|\s|$)|line\.me|wa\.me|t\.me)/i;
const PHONE_RE = /(?:\+?66|0)[\s-]?\d(?:[\s-]?\d){7,9}/;
const POINTER_RE = /^(\/[^/~]*(~[01][^/~]*)*)+$/;

export function isProgram(value: unknown): value is Program {
  return typeof value === 'string' && (PROGRAMS as readonly string[]).includes(value);
}

function isPlainObject(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

function checkText(issues: Issue[], value: unknown, path: string, max: number, program?: Program, required = true) {
  if (value === undefined || value === null || value === '') {
    if (required) issues.push({ path, program, code: 'REQUIRED', message: 'ต้องกรอกข้อความ' });
    return;
  }
  if (typeof value !== 'string') {
    issues.push({ path, program, code: 'TYPE', message: 'ต้องเป็นข้อความ' });
    return;
  }
  if (!value.trim()) {
    issues.push({ path, program, code: 'REQUIRED', message: 'ข้อความว่าง' });
    return;
  }
  if (value.length > max) issues.push({ path, program, code: 'TOO_LONG', message: `ยาวเกิน ${max} ตัวอักษร` });
  if (CONTROL_RE.test(value)) issues.push({ path, program, code: 'CONTROL_CHAR', message: 'มีอักขระควบคุมที่ไม่อนุญาต' });
  if (INVISIBLE_RE.test(value)) issues.push({ path, program, code: 'INVISIBLE_CHAR', message: 'มีอักขระที่มองไม่เห็น (zero-width/bidi) ไม่อนุญาต' });
}

/** ข้อความที่ส่งไปให้ AI ของลูกค้า — ห้ามฝังลิงก์ (ลิงก์ต้องมาจากงานจริงเท่านั้น) */
function checkNoUrl(issues: Issue[], value: unknown, path: string, program?: Program) {
  if (typeof value === 'string' && URL_RE.test(value)) {
    issues.push({ path, program, code: 'URL_NOT_ALLOWED', message: 'ห้ามใส่ลิงก์หรือชื่อเว็บในข้อความแนวทาง' });
  }
  if (typeof value === 'string' && PHONE_RE.test(value)) {
    issues.push({ path, program, code: 'PHONE_NOT_ALLOWED', message: 'ห้ามใส่เบอร์โทรในข้อความแนวทาง' });
  }
}

function checkAssetRef(issues: Issue[], value: unknown, path: string, program?: Program) {
  if (value === undefined || value === null) return;
  if (typeof value !== 'string' || !ASSET_ID_RE.test(value)) {
    issues.push({ path, program, code: 'ASSET_ID', message: 'assetId ต้องเป็นรูปแบบ ast_ + 24 ตัวอักษรฐานสิบหก' });
  }
}

function checkAds(issues: Issue[], v: Record<string, unknown>, base: string) {
  const program: Program = 'shopee-to-facebook-ads-affiliate';
  const palette = v.palette;
  if (!Array.isArray(palette) || palette.length !== 2 || !palette.every((c) => typeof c === 'string' && HEX_COLOR_RE.test(c))) {
    issues.push({ path: `${base}/palette`, program, code: 'PALETTE', message: 'palette ต้องเป็นสี HEX สองค่า เช่น ["#FFF1D6", "#805133"]' });
  }
  const angle = v.angle;
  if (typeof angle !== 'number' || !Number.isInteger(angle) || angle < ADS_ANGLE_MIN || angle > ADS_ANGLE_MAX) {
    issues.push({ path: `${base}/angle`, program, code: 'ANGLE', message: `angle ต้องเป็นจำนวนเต็ม ${ADS_ANGLE_MIN}–${ADS_ANGLE_MAX}` });
  }
  const formats = v.formats;
  const formatList: string[] = [];
  if (!Array.isArray(formats) || formats.length === 0) {
    issues.push({ path: `${base}/formats`, program, code: 'FORMATS', message: 'ต้องเลือกอย่างน้อยหนึ่งรูปแบบ (square/carousel/video)' });
  } else {
    formats.forEach((f, i) => {
      if (typeof f !== 'string' || !(ADS_FORMATS as readonly string[]).includes(f)) {
        issues.push({ path: `${base}/formats/${i}`, program, code: 'FORMAT_UNKNOWN', message: `รูปแบบที่รองรับ: ${ADS_FORMATS.join(', ')}` });
      } else if (formatList.includes(f)) {
        issues.push({ path: `${base}/formats/${i}`, program, code: 'FORMAT_DUPLICATE', message: `รูปแบบ ${f} ซ้ำ` });
      } else {
        formatList.push(f);
      }
    });
  }
  const directions = v.directions;
  if (!isPlainObject(directions)) {
    issues.push({ path: `${base}/directions`, program, code: 'DIRECTIONS', message: 'ต้องมีคำแนะนำของแต่ละรูปแบบ' });
  } else {
    for (const f of formatList) checkText(issues, directions[f], `${base}/directions/${f}`, LIMITS.shortText, program);
    for (const key of Object.keys(directions)) {
      if (!formatList.includes(key)) {
        issues.push({ path: `${base}/directions/${key}`, program, code: 'DIRECTION_UNUSED', message: `มีคำแนะนำของ ${key} แต่ไม่ได้เลือกรูปแบบนี้` });
      }
      checkNoUrl(issues, directions[key], `${base}/directions/${key}`, program);
    }
  }
  const pattern = v.captionPattern;
  if (typeof pattern === 'string') {
    const vars = [...pattern.matchAll(/\{([^{}]*)\}/g)].map((m) => m[1]);
    for (const name of vars) {
      if (!(ADS_CAPTION_VARIABLES as readonly string[]).includes(name)) {
        issues.push({
          path: `${base}/captionPattern`, program, code: 'CAPTION_VARIABLE',
          message: `ตัวแปร {${name}} ไม่รองรับ ใช้ได้เฉพาะ ${ADS_CAPTION_VARIABLES.map((n) => `{${n}}`).join(' ')}`,
        });
      }
    }
    if (/[{}]/.test(pattern.replace(/\{[^{}]*\}/g, ''))) {
      issues.push({ path: `${base}/captionPattern`, program, code: 'CAPTION_BRACES', message: 'วงเล็บปีกกาไม่ครบคู่' });
    }
  }
}

function checkThaimart(issues: Issue[], v: Record<string, unknown>, base: string) {
  const program: Program = 'affiliate-link-post';
  const scenes = v.albumScenes;
  const noScenes = scenes === undefined || scenes === null;
  if (v.photoFormat !== undefined && v.photoFormat !== null) {
    if (v.photoFormat !== 'album') {
      issues.push({ path: `${base}/photoFormat`, program, code: 'PHOTO_FORMAT', message: 'photoFormat ใส่ได้ค่าเดียวคือ album (ชุด 4 ภาพ) ถ้าเป็นภาพเดี่ยวไม่ต้องใส่' });
    } else if (noScenes) {
      issues.push({ path: `${base}/albumScenes`, program, code: 'ALBUM_SCENES', message: `แบบชุด 4 ภาพต้องมีฉากของภาพที่ 2, 3 และ 4 ครบ ${ALBUM_SCENE_COUNT} ข้อ` });
    }
  }
  if (noScenes) return;   // ไม่ใส่ = โปรแกรมใช้ฉากมาตรฐาน
  if (!Array.isArray(scenes) || scenes.length !== ALBUM_SCENE_COUNT) {
    issues.push({ path: `${base}/albumScenes`, program, code: 'ALBUM_SCENES', message: `ต้องมีฉากของภาพที่ 2, 3 และ 4 ครบ ${ALBUM_SCENE_COUNT} ข้อ` });
    return;
  }
  scenes.forEach((scene, i) => {
    checkText(issues, scene, `${base}/albumScenes/${i}`, LIMITS.shortText, program);
    checkNoUrl(issues, scene, `${base}/albumScenes/${i}`, program);
  });
}

function checkVariant(issues: Issue[], program: Program, v: unknown, base: string) {
  if (!isPlainObject(v)) {
    issues.push({ path: base, program, code: 'VARIANT', message: 'ต้องเป็น object ของรูปแบบโปรแกรมนี้' });
    return;
  }
  const spec = TEXT_FIELDS[program];
  const allowed = new Set([...Object.keys(spec.required), ...Object.keys(spec.optional), ...EXTRA_FIELDS[program], 'video']);
  for (const key of Object.keys(v)) {
    if (!allowed.has(key)) issues.push({ path: `${base}/${key}`, program, code: 'UNKNOWN_FIELD', message: `ไม่รู้จักฟิลด์ ${key}` });
  }
  if (v.video !== undefined) {
    const cfg = v.video;
    const field = base + '/video';
    if (!isPlainObject(cfg) || cfg.seconds !== 30 || typeof cfg.exampleAssetId !== 'string'
        || !ASSET_ID_RE.test(cfg.exampleAssetId)
        || Object.keys(cfg).some((k) => !['seconds', 'exampleAssetId', 'systemPrompt', 'titleStyle', 'wordingStyle'].includes(k))) {
      issues.push({ path: field, program, code: 'VIDEO', message: 'ข้อมูลเทมเพลตวิดีโอ 30 วิไม่ครบ' });
      return;
    }
    checkText(issues, cfg.systemPrompt, field + '/systemPrompt', VIDEO_SYSTEM_LIMIT, program);
    checkText(issues, cfg.titleStyle, field + '/titleStyle', LIMITS.longText, program);
    checkText(issues, cfg.wordingStyle, field + '/wordingStyle', LIMITS.longText, program);
    if (v.photoFormat || v.albumScenes) issues.push({ path: field, program, code: 'VIDEO', message: 'เลือกได้หนึ่งแบบโพสต์ต่อเทมเพลต' });
  }
  for (const [key, max] of Object.entries(spec.required)) {
    checkText(issues, v[key], `${base}/${key}`, max, program);
    checkNoUrl(issues, v[key], `${base}/${key}`, program);
  }
  for (const [key, max] of Object.entries(spec.optional)) {
    checkText(issues, v[key], `${base}/${key}`, max, program, false);
    checkNoUrl(issues, v[key], `${base}/${key}`, program);
  }
  checkAssetRef(issues, v.previewAssetId, `${base}/previewAssetId`, program);
  if (program === 'affiliate-link-post') checkThaimart(issues, v, base);
  if (program === 'shopee-to-facebook-ads-affiliate') checkAds(issues, v, base);
}

/** JSON Pointer (RFC 6901) → path segments */
export function parsePointer(pointer: string): string[] {
  return pointer.split('/').slice(1).map((s) => s.replace(/~1/g, '/').replace(/~0/g, '~'));
}

export function pointerOf(segments: string[]): string {
  return '/' + segments.map((s) => s.replace(/~/g, '~0').replace(/\//g, '~1')).join('/');
}

function getAt(doc: unknown, segments: string[]): unknown {
  let cur: unknown = doc;
  for (const s of segments) {
    if (Array.isArray(cur)) cur = cur[Number(s)];
    else if (isPlainObject(cur)) cur = cur[s];
    else return undefined;
  }
  return cur;
}

/**
 * ตรวจร่างทั้งชุด — คืนปัญหาทั้งหมด (ไม่หยุดที่ข้อแรก) เพื่อให้ Agent แก้ได้ในรอบเดียว
 * ร่างผ่านเมื่อ issues ว่าง · ถ้ารูปแบบใดไม่ผ่าน ทั้งชุดไม่ผ่าน (ห้ามเผยแพร่บางโปรแกรม)
 */
export function validateDraft(input: unknown, opts: ValidateOptions = {}): Issue[] {
  const issues: Issue[] = [];
  if (!isPlainObject(input)) {
    return [{ path: '', code: 'TYPE', message: 'ร่างต้องเป็น JSON object' }];
  }
  const d = input;
  for (const key of Object.keys(d)) {
    if (!(TOP_FIELDS as readonly string[]).includes(key)) {
      issues.push({ path: `/${key}`, code: 'UNKNOWN_FIELD', message: `ไม่รู้จักฟิลด์ ${key}` });
    }
  }
  if (d.schemaVersion !== SCHEMA_VERSION) {
    issues.push({ path: '/schemaVersion', code: 'SCHEMA_VERSION', message: `รองรับ schemaVersion ${SCHEMA_VERSION} เท่านั้น` });
  }
  if (d.templateId !== undefined && (typeof d.templateId !== 'string' || !TEMPLATE_ID_RE.test(d.templateId))) {
    issues.push({ path: '/templateId', code: 'TEMPLATE_ID', message: 'templateId ต้องเป็นรูปแบบ tpl_ + 12 ตัวอักษรฐานสิบหก' });
  }
  if (d.baseRevision !== undefined && (!Number.isInteger(d.baseRevision) || (d.baseRevision as number) < 1)) {
    issues.push({ path: '/baseRevision', code: 'BASE_REVISION', message: 'baseRevision ต้องเป็นจำนวนเต็มตั้งแต่ 1' });
  }
  if ((d.baseRevision !== undefined) !== (d.templateId !== undefined)) {
    issues.push({ path: '/baseRevision', code: 'BASE_REVISION', message: 'แก้ร่างต้องส่ง templateId และ baseRevision คู่กัน' });
  }
  checkText(issues, d.name, '/name', LIMITS.name);
  checkText(issues, d.category, '/category', LIMITS.category);
  checkText(issues, d.brief, '/brief', LIMITS.brief);
  checkNoUrl(issues, d.brief, '/brief');
  if (!Number.isInteger(d.sortOrder) || (d.sortOrder as number) < 0 || (d.sortOrder as number) > LIMITS.sortOrderMax) {
    issues.push({ path: '/sortOrder', code: 'SORT_ORDER', message: `sortOrder ต้องเป็นจำนวนเต็ม 0–${LIMITS.sortOrderMax}` });
  }
  checkAssetRef(issues, d.sourceAssetId, '/sourceAssetId');
  checkAssetRef(issues, d.previewAssetId, '/previewAssetId');
  if (d.previewKind !== undefined && !(PREVIEW_KINDS as readonly unknown[]).includes(d.previewKind)) {
    issues.push({ path: '/previewKind', code: 'PREVIEW_KIND', message: 'previewKind ต้องเป็น reference หรือ generated' });
  }
  if (d.previewCleared !== undefined && typeof d.previewCleared !== 'boolean') {
    issues.push({ path: '/previewCleared', code: 'TYPE', message: 'previewCleared ต้องเป็น true/false' });
  }

  // targets ↔ variants ต้องตรงกันทุกตัว
  const targets: Program[] = [];
  if (!Array.isArray(d.targets) || d.targets.length === 0) {
    issues.push({ path: '/targets', code: 'TARGETS', message: 'ต้องเลือกโปรแกรมปลายทางอย่างน้อยหนึ่งตัว' });
  } else {
    d.targets.forEach((t, i) => {
      if (!isProgram(t)) issues.push({ path: `/targets/${i}`, code: 'TARGET_UNKNOWN', message: `ไม่รู้จักโปรแกรม ${String(t)}` });
      else if (targets.includes(t)) issues.push({ path: `/targets/${i}`, code: 'TARGET_DUPLICATE', message: `${t} ซ้ำ` });
      else targets.push(t);
    });
  }
  if (!isPlainObject(d.variants)) {
    issues.push({ path: '/variants', code: 'VARIANTS', message: 'ต้องมี variants ของทุกโปรแกรมที่เลือก' });
  } else {
    const variants = d.variants;
    for (const key of Object.keys(variants)) {
      if (!isProgram(key)) issues.push({ path: `/variants/${key}`, code: 'TARGET_UNKNOWN', message: `ไม่รู้จักโปรแกรม ${key}` });
      else if (!targets.includes(key)) {
        issues.push({ path: `/variants/${key}`, program: key, code: 'VARIANT_NOT_TARGETED', message: `มี variant ของ ${key} แต่ไม่ได้อยู่ใน targets` });
      }
    }
    for (const t of targets) {
      if (variants[t] === undefined) {
        issues.push({ path: `/variants/${t}`, program: t, code: 'VARIANT_MISSING', message: `ขาด variant ของ ${PROGRAM_LABELS[t]}` });
      } else {
        checkVariant(issues, t, variants[t], `/variants/${t}`);
      }
    }
  }

  if (d.manualOverrides !== undefined) {
    if (!Array.isArray(d.manualOverrides) || d.manualOverrides.length > LIMITS.manualOverrides) {
      issues.push({ path: '/manualOverrides', code: 'MANUAL_OVERRIDES', message: `manualOverrides ต้องเป็นรายการ JSON Pointer ไม่เกิน ${LIMITS.manualOverrides}` });
    } else {
      const seen = new Set<string>();
      d.manualOverrides.forEach((p, i) => {
        if (typeof p !== 'string' || !POINTER_RE.test(p)) {
          issues.push({ path: `/manualOverrides/${i}`, code: 'POINTER', message: 'ต้องเป็น JSON Pointer เช่น /variants/<program>/palette' });
        } else if (seen.has(p)) {
          issues.push({ path: `/manualOverrides/${i}`, code: 'POINTER_DUPLICATE', message: `${p} ซ้ำ` });
        } else {
          seen.add(p);
          if (getAt(d, parsePointer(p)) === undefined) {
            issues.push({ path: `/manualOverrides/${i}`, code: 'POINTER_MISSING', message: `${p} ไม่มีอยู่ในร่าง` });
          }
        }
      });
    }
  }

  if (opts.forPublish) {
    if (!d.previewAssetId) {
      issues.push({ path: '/previewAssetId', code: 'PREVIEW_REQUIRED', message: 'ต้องมีภาพตัวอย่างก่อนเผยแพร่' });
    }
    if (d.previewCleared !== true) {
      issues.push({ path: '/previewCleared', code: 'PREVIEW_NOT_CLEARED', message: 'เจ้าของต้องยืนยันว่าภาพตัวอย่างส่งถึงลูกค้าได้ก่อนเผยแพร่' });
    }
  }
  return issues;
}

/** ค่าปกติของฟิลด์ที่ละได้ — เรียกหลัง validateDraft ผ่านแล้วเท่านั้น */
export function normalizeDraft(d: DraftDoc): RevisionContent {
  const variants: Partial<Record<Program, Record<string, unknown>>> = {};
  for (const t of d.targets) variants[t] = d.variants[t];
  return {
    schemaVersion: d.schemaVersion,
    name: d.name.trim(),
    category: d.category.trim(),
    sortOrder: d.sortOrder,
    sourceAssetId: d.sourceAssetId ?? null,
    previewAssetId: d.previewAssetId ?? null,
    previewKind: d.previewKind ?? 'reference',
    previewCleared: d.previewCleared === true,
    brief: d.brief.trim(),
    targets: [...d.targets],
    variants,
    manualOverrides: [...(d.manualOverrides ?? [])],
  };
}

/** JSON ที่เรียง key เสมอ — digest ตรงกันทั้ง server, CLI และตอนอ่านกลับจาก JSONB */
export function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return '[' + value.map(canonicalJson).join(',') + ']';
  if (isPlainObject(value)) {
    const keys = Object.keys(value).filter((k) => value[k] !== undefined).sort();
    return '{' + keys.map((k) => JSON.stringify(k) + ':' + canonicalJson(value[k])).join(',') + '}';
  }
  return JSON.stringify(value ?? null);
}

export function sha256Hex(text: string | Buffer): string {
  return createHash('sha256').update(text).digest('hex');
}

/** digest ของเนื้อหา revision — ผู้อนุมัติต้องส่งค่านี้กลับมาตอน publish */
export function revisionDigest(content: RevisionContent): string {
  const picked: Record<string, unknown> = {};
  for (const k of CONTENT_FIELDS) picked[k] = (content as unknown as Record<string, unknown>)[k];
  return 'sha256:' + sha256Hex(canonicalJson(picked));
}

/** รายการ JSON Pointer ที่ค่าต่างกันระหว่างสองเอกสาร (ลงลึกถึงระดับ leaf/array ทั้งก้อน) */
export function diffPointers(a: unknown, b: unknown, base: string[] = []): string[] {
  if (isPlainObject(a) && isPlainObject(b)) {
    const keys = [...new Set([...Object.keys(a), ...Object.keys(b)])].sort();
    return keys.flatMap((k) => diffPointers(a[k], b[k], [...base, k]));
  }
  return canonicalJson(a) === canonicalJson(b) ? [] : [base.length ? pointerOf(base) : '/'];
}

/** สรุปความต่างแยกตามโปรแกรม — ใช้ใน review/publish 409 */
export function diffByProgram(a: RevisionContent | null, b: RevisionContent): { shared: string[]; programs: Record<string, string[]> } {
  const changed = diffPointers(a ?? {}, b).filter((p) => !p.startsWith('/manualOverrides'));
  const out = { shared: [] as string[], programs: {} as Record<string, string[]> };
  for (const p of changed) {
    const m = /^\/variants\/([^/]+)/.exec(p);
    if (m) (out.programs[m[1]] ??= []).push(p);
    else out.shared.push(p);
  }
  return out;
}

/** ปัญหาแยกตามโปรแกรม (ปัญหาที่ไม่ผูกโปรแกรม = shared) */
export function issuesByProgram(issues: Issue[]): Record<string, Issue[]> {
  const out: Record<string, Issue[]> = {};
  for (const i of issues) (out[i.program ?? 'shared'] ??= []).push(i);
  return out;
}

/** payload ที่ส่งให้โปรแกรมหนึ่งตัว — เฉพาะ variant ของโปรแกรมนั้น ไม่ส่ง brief/ภาพต้นฉบับ/ประวัติ */
export function programPayload(content: RevisionContent, program: Program, catalogSchema = 1): Record<string, unknown> | null {
  if (!content.targets.includes(program)) return null;
  const since = FIELD_SINCE[program];
  return Object.fromEntries(Object.entries(content.variants[program] ?? {})
    .filter(([key, value]) => key !== 'previewAssetId' && value !== null && (since[key] ?? 1) <= catalogSchema));
}

/** แบบชุด 4 ภาพส่งให้เฉพาะโปรแกรมที่โพสต์ 4 ภาพได้ — รุ่นเก่าจะเอาภาพตัวอย่าง 4 ช่องไปทำเป็นภาพเดี่ยว */
export function servedTo(content: RevisionContent, program: Program, catalogSchema: number): boolean {
  if (content.variants[program]?.video && catalogSchema < VIDEO_CATALOG_SCHEMA) return false;
  return content.variants[program]?.photoFormat !== 'album' || catalogSchema >= FIELD_SINCE['affiliate-link-post'].photoFormat;
}

/** ?schema=N จากโปรแกรม → รุ่นข้อมูลที่จะส่ง · ค่าแปลก/ไม่ส่ง = 1 · ใหม่กว่าที่ Server รู้จัก = รุ่นล่าสุดของ Server */
export function parseCatalogSchema(raw: unknown): number {
  return typeof raw === 'string' && /^[1-9]\d{0,3}$/.test(raw) ? Math.min(Number(raw), CATALOG_SCHEMA_MAX) : 1;
}

export function previewAssetFor(content: RevisionContent, program: Program): string | null {
  const own = content.variants[program]?.previewAssetId;
  return typeof own === 'string' ? own : content.previewAssetId;
}
