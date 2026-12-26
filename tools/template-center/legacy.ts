/**
 * ย้ายข้อมูลเดิม (dry-run) — อ่านคลังแถมของทั้งสามโปรแกรม นับจำนวน และชี้รายการที่คาดว่าซ้ำ
 * ไม่แก้ ไม่ลบ ไม่รวม และไม่ส่งอะไรขึ้น Server — เจ้าของตัดสินรายการซ้ำก่อนนำเข้าทีละรายการด้วย tc draft --legacy
 *
 * ห้ามรวมจากชื่ออย่างเดียว: รายงานซ้ำแยก "ภาพเดียวกัน (sha256)" กับ "ชื่อเหมือนกัน" ให้ตรวจเอง
 * ของเดิมที่มีแค่ภาพ (เช่น Thaimart/Ads) ไม่ต้องแปลงเป็นคลิปก่อน — เสนอ targets เฉพาะโปรแกรมต้นทาง
 */
import { readFileSync, readdirSync, existsSync } from 'fs';
import { join } from 'path';
import { createHash } from 'crypto';
import type { Program } from '../../server/src/services/templateCatalog/schema.js';

export interface LegacyItem {
  program: Program;
  legacyId: string;
  name: string;
  image: string | null;
  imageSha256: string | null;
  hasPrompt: boolean;
  source: string;
}

const sha = (file: string) => (existsSync(file) ? createHash('sha256').update(readFileSync(file)).digest('hex') : null);
const readJson = (file: string) => JSON.parse(readFileSync(file, 'utf-8').replace(/^﻿/, ''));

function fromCatalog(root: string, program: Program): LegacyItem[] {
  const dir = join(root, program);
  const file = join(dir, 'catalog.json');
  if (!existsSync(file)) return [];
  return (readJson(file).templates ?? []).map((t: any) => {
    const image = typeof t.preview === 'string' && /^assets\/[A-Za-z0-9_.-]+$/.test(t.preview) ? join(dir, t.preview) : null;
    return {
      program, legacyId: String(t.id), name: String(t.name ?? ''), image, imageSha256: image ? sha(image) : null,
      hasPrompt: typeof t.prompt === 'string' && t.prompt.trim() !== '', source: `${program}/catalog.json`,
    };
  });
}

function fromAdsLibrary(root: string): LegacyItem[] {
  const program: Program = 'shopee-to-facebook-ads-affiliate';
  const dir = join(root, program, 'library');
  if (!existsSync(dir)) return [];
  return readdirSync(dir).filter((n) => /^c0aee[0-9a-f]{7}\.json$/.test(n)).sort().map((n) => {
    const t = readJson(join(dir, n));
    const image = join(dir, n.replace(/\.json$/, '.jpg'));
    return {
      program, legacyId: String(t.id), name: String(t.name ?? ''), image: existsSync(image) ? image : null, imageSha256: sha(image),
      hasPrompt: typeof t.description === 'string' && t.description.trim() !== '', source: `${program}/library/${n}`,
    };
  });
}

function groups(items: LegacyItem[], key: (i: LegacyItem) => string | null) {
  const map = new Map<string, LegacyItem[]>();
  for (const i of items) {
    const k = key(i);
    if (k) map.set(k, [...(map.get(k) ?? []), i]);
  }
  return [...map.entries()].filter(([, v]) => v.length > 1).map(([k, v]) => ({
    key: k,
    items: v.map((i) => ({ program: i.program, legacyId: i.legacyId, name: i.name })),
  }));
}

export function legacyInventory(programsRoot: string) {
  const items = [
    ...fromCatalog(programsRoot, 'affiliate-link-post'),
    ...fromCatalog(programsRoot, 'shopee-affiliate-auto'),
    ...fromAdsLibrary(programsRoot),
  ];
  const counts: Record<string, number> = {};
  for (const i of items) counts[i.program] = (counts[i.program] ?? 0) + 1;
  const sameImage = groups(items, (i) => i.imageSha256);
  const sameName = groups(items, (i) => i.name.trim().toLowerCase() || null);
  const missingImage = items.filter((i) => !i.imageSha256).map((i) => ({ program: i.program, legacyId: i.legacyId }));
  const proposals = items.map((i) => ({
    program: i.program, legacyId: i.legacyId, name: i.name, targets: [i.program],
    legacy: [{ program: i.program, legacyId: i.legacyId }], image: i.image, note: i.hasPrompt ? '' : 'ไม่มี prompt ในข้อมูลเดิม ต้องเขียนก่อนนำเข้า',
  }));
  const summary = [
    `พบของเดิม ${items.length} รายการ: Thaimart ${counts['affiliate-link-post'] ?? 0} · Shopee Auto ${counts['shopee-affiliate-auto'] ?? 0} · Ads ${counts['shopee-to-facebook-ads-affiliate'] ?? 0}`,
    `ภาพเดียวกันหลายรายการ ${sameImage.length} กลุ่ม · ชื่อซ้ำ ${sameName.length} กลุ่ม · ไม่มีภาพ ${missingImage.length} รายการ`,
    'ยังไม่ได้ลบ รวม หรือส่งอะไรขึ้น Server — ให้เจ้าของตัดสินกลุ่มที่ซ้ำก่อนนำเข้า',
  ].join('\n');
  return { counts, total: items.length, sameImage, sameName, missingImage, proposals, summary };
}
