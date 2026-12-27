/**
 * ภาพของคลัง Template กลาง — ตรวจชนิดจากข้อมูลจริง จำกัดขนาด/พิกเซล และทำ preview ใหม่ทุกครั้ง
 * (re-encode เป็น JPEG ด้วย ffmpeg + -map_metadata -1 → ไม่มี EXIF/GPS/ชื่อกล้องติดไปถึงลูกค้า)
 *
 * key ใน storage คำนวณจากเนื้อหา: template-center/<kind>/<sha256>.<ext> → อัปโหลดซ้ำได้ผลเดิม
 */
import { spawn } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';
import crypto from 'crypto';
import probe from 'probe-image-size';
import { resolveFfmpeg } from '../../utils/imageResize.js';
import { sha256Hex } from './schema.js';

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const MAX_PIXELS = 40_000_000;
export const MIN_SIDE = 64;
export const PREVIEW_MAX_SIDE = 1024;
const TRANSCODE_TIMEOUT_MS = 30_000;

export type ImageMime = 'image/jpeg' | 'image/png' | 'image/webp';
const EXT: Record<ImageMime, string> = { 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp' };

/** ที่เก็บไฟล์ — server ใช้ S3 เดิม (utils/s3.ts) · ระบบทดสอบใช้โฟลเดอร์ในเครื่อง */
export interface BlobStore {
  put(key: string, body: Buffer, mime: string): Promise<void>;
  get(key: string): Promise<Buffer | null>;
}

export interface ImageInfo {
  mime: ImageMime;
  width: number;
  height: number;
  bytes: number;
  sha256: string;
}

export class AssetError extends Error {
  constructor(public code: string, message: string, public status = 400) {
    super(message);
  }
}

/** ชนิดไฟล์จาก magic bytes — ไม่เชื่อ Content-Type หรือนามสกุลที่ผู้ส่งบอก */
export function sniffImage(buf: Buffer): ImageMime | null {
  if (buf.length >= 3 && buf[0] === 0xff && buf[1] === 0xd8 && buf[2] === 0xff) return 'image/jpeg';
  if (buf.length >= 8 && buf.subarray(0, 8).equals(Buffer.from('89504e470d0a1a0a', 'hex'))) return 'image/png';
  if (buf.length >= 12 && buf.subarray(0, 4).toString('latin1') === 'RIFF' && buf.subarray(8, 12).toString('latin1') === 'WEBP') {
    return 'image/webp';
  }
  return null;
}

export function inspectImage(buf: Buffer): ImageInfo {
  if (!buf.length) throw new AssetError('EMPTY', 'ไม่พบไฟล์ภาพ');
  if (buf.length > MAX_UPLOAD_BYTES) throw new AssetError('TOO_LARGE', 'ภาพใหญ่เกิน 10 MB', 413);
  const mime = sniffImage(buf);
  if (!mime) throw new AssetError('TYPE', 'รองรับเฉพาะ JPEG, PNG และ WebP');
  let dims: { width: number; height: number } | null = null;
  try {
    dims = probe.sync(buf);
  } catch {
    dims = null;
  }
  if (!dims || !dims.width || !dims.height) throw new AssetError('CORRUPT', 'อ่านขนาดภาพไม่ได้ ไฟล์อาจเสีย');
  if (dims.width * dims.height > MAX_PIXELS) throw new AssetError('TOO_MANY_PIXELS', 'ภาพมีจำนวนพิกเซลเกิน 40 ล้าน');
  if (Math.min(dims.width, dims.height) < MIN_SIDE) throw new AssetError('TOO_SMALL', `ภาพต้องกว้างและสูงอย่างน้อย ${MIN_SIDE}px`);
  return { mime, width: dims.width, height: dims.height, bytes: buf.length, sha256: sha256Hex(buf) };
}

export function assetId(kind: 'original' | 'preview', sha256: string): string {
  return 'ast_' + sha256Hex(`${kind}:${sha256}`).slice(0, 24);
}

export function objectKey(kind: 'original' | 'preview', info: Pick<ImageInfo, 'sha256' | 'mime'>): string {
  return `template-center/${kind}/${info.sha256}.${EXT[info.mime]}`;
}

export type Transcode = (input: Buffer) => Promise<Buffer>;

const MAX_TRANSCODES = 2;
let running = 0;
const waiting: (() => void)[] = [];

/** ย่อภาพพร้อมกันได้ไม่เกิน MAX_TRANSCODES งาน (ffmpeg กิน CPU/RAM) */
async function slot<T>(fn: () => Promise<T>): Promise<T> {
  if (running >= MAX_TRANSCODES) await new Promise<void>((r) => waiting.push(r));
  running++;
  try {
    return await fn();
  } finally {
    running--;
    waiting.shift()?.();
  }
}

/** preview สำหรับลูกค้า: JPEG ด้านยาวไม่เกิน 1024px ไม่มี metadata — ffmpeg ไม่พร้อม = ปฏิเสธ (ไม่ส่งต้นฉบับแทน) */
export const ffmpegPreview: Transcode = (input) => slot(() => transcodeOnce(input));

const transcodeOnce: Transcode = (input) =>
  new Promise((resolve, reject) => {
    // ffmpeg-static ใน production · เครื่องพัฒนาที่ไม่มีไบนารีของแพ็กเกจระบุ FFMPEG_PATH ได้
    const fallback = process.env.FFMPEG_PATH;
    const bin = resolveFfmpeg() ?? (fallback && fs.existsSync(fallback) ? fallback : null);
    if (!bin) return reject(new AssetError('PREVIEW_UNAVAILABLE', 'เครื่องมือย่อภาพไม่พร้อม ลองใหม่ภายหลัง', 503));
    const out = path.join(os.tmpdir(), `tc-preview-${crypto.randomUUID()}.jpg`);
    const side = PREVIEW_MAX_SIDE;
    const proc = spawn(bin, [
      // อ่านจาก pipe เท่านั้น และบังคับ demuxer ภาพ (ไม่ให้ ffmpeg เดารูปแบบไฟล์หรือเปิด protocol อื่น)
      '-hide_banner', '-loglevel', 'error', '-protocol_whitelist', 'pipe', '-f', 'image2pipe', '-i', 'pipe:0',
      '-map_metadata', '-1',
      '-vf', `scale='if(gt(iw,ih),min(${side},iw),-2)':'if(gt(iw,ih),-2,min(${side},ih))'`,
      '-frames:v', '1', '-q:v', '3', '-y', out,
    ]);
    let done = false;
    const finish = (err: Error | null, buf?: Buffer) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      fs.unlink(out, () => undefined);
      if (err) reject(err);
      else resolve(buf as Buffer);
    };
    const timer = setTimeout(() => {
      proc.kill();
      finish(new AssetError('PREVIEW_TIMEOUT', 'ย่อภาพนานเกินไป', 503));
    }, TRANSCODE_TIMEOUT_MS);
    proc.on('error', (e) => finish(new AssetError('PREVIEW_FAILED', `ย่อภาพไม่สำเร็จ: ${e.message}`, 500)));
    proc.on('close', (code) => {
      if (code !== 0) return finish(new AssetError('PREVIEW_FAILED', 'ย่อภาพไม่สำเร็จ ไฟล์อาจเสีย'));
      fs.readFile(out, (err, data) => {
        if (err || !data?.length) finish(new AssetError('PREVIEW_FAILED', 'ย่อภาพไม่สำเร็จ'));
        else finish(null, data);
      });
    });
    proc.stdin.on('error', () => undefined);
    proc.stdin.end(input);
  });

/** โฟลเดอร์ในเครื่องสำหรับระบบทดสอบ — key ถูกจำกัดรูปแบบเพื่อกัน path traversal */
export function diskBlobStore(root: string): BlobStore {
  const KEY_RE = /^template-center\/(?:original\/[a-f0-9]{64}\.(?:jpg|png|webp|mp4)|preview\/[a-f0-9]{64}\.(?:jpg|png|webp))$/;
  const resolve = (key: string) => {
    if (!KEY_RE.test(key)) throw new AssetError('KEY', 'object key ไม่ถูกต้อง', 500);
    return path.join(root, ...key.split('/'));
  };
  return {
    async put(key, body) {
      const file = resolve(key);
      await fs.promises.mkdir(path.dirname(file), { recursive: true });
      const tmp = `${file}.${crypto.randomUUID()}.tmp`;
      await fs.promises.writeFile(tmp, body);
      await fs.promises.rename(tmp, file);
    },
    async get(key) {
      try {
        return await fs.promises.readFile(resolve(key));
      } catch {
        return null;
      }
    },
  };
}
