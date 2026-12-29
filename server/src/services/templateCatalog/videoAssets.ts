import { execFile } from 'node:child_process';
import { open, readFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { promisify } from 'node:util';
import { resolveFfmpeg } from '../../utils/imageResize.js';
import { AssetError, assetId, inspectImage, objectKey, type BlobStore } from './assets.js';
import { sha256Hex } from './schema.js';
import type { Db } from './service.js';

const MAX_VIDEO_MB = 500;
export const MAX_VIDEO_UPLOAD = MAX_VIDEO_MB * 1024 * 1024;
export const VIDEO_SIZE_ERROR = `วิดีโอตัวอย่างต้องมีขนาดไม่เกิน ${MAX_VIDEO_MB} MB`;
const run = promisify(execFile);
let processing = false;

export async function uploadVideoExample(db: Db, store: BlobStore, file: { path: string; size: number }, user: number) {
  if (file.size > MAX_VIDEO_UPLOAD) throw new AssetError('UPLOAD', VIDEO_SIZE_ERROR, 413);
  const input = file.path;
  const handle = await open(input, 'r');
  try {
    const header = Buffer.alloc(8);
    await handle.read(header, 0, header.length, 0);
    if (header.toString('latin1', 4) !== 'ftyp') throw new AssetError('VIDEO', 'เลือกไฟล์วิดีโอ MP4');
  } finally {
    await handle.close();
  }
  if (processing) throw new AssetError('VIDEO_BUSY', 'กำลังประมวลผลตัวอย่างอีกไฟล์ ลองใหม่อีกครั้ง', 503);
  const binary = resolveFfmpeg() ?? process.env.FFMPEG_PATH;
  if (!binary) throw new AssetError('VIDEO_UNAVAILABLE', 'เครื่องมือวิดีโอยังไม่พร้อม', 503);
  processing = true;
  try {
    const folder = dirname(input);
    const output = join(folder, 'preview.mp4');
    const cover = join(folder, 'cover.jpg');
    const options = { timeout: 180_000, maxBuffer: 1024 * 1024, windowsHide: true };
    const args = ['-nostdin', '-hide_banner', '-protocol_whitelist', 'file', '-f', 'mov', '-enable_drefs', '0', '-i', input];
    const { stderr } = await run(binary, [...args, '-map', '0:v:0', '-map', '0:a:0?', '-sn', '-dn', '-t', '31',
      '-vf', 'scale=540:960:force_original_aspect_ratio=decrease,pad=540:960:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24',
      '-threads', '2', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '25', '-pix_fmt', 'yuv420p',
      '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', '-map_metadata', '-1', '-map_chapters', '-1', output], options);
    const duration = /Duration: (\d+):(\d+):([\d.]+)/.exec(stderr);
    const dimensions = /Stream #0:\d+[^\n]*Video: [^\n]*?\b(\d{2,5})x(\d{2,5})\b/.exec(stderr);
    const seconds = duration ? +duration[1] * 3600 + +duration[2] * 60 + +duration[3] : 0;
    if (Math.abs(seconds - 30) > .25 || !dimensions || Math.abs(+dimensions[1] / +dimensions[2] - 9 / 16) > .012) {
      throw new AssetError('VIDEO_FORMAT', 'ตัวอย่างต้องเป็นวิดีโอแนวตั้ง 9:16 ความยาว 30 วินาที');
    }
    await run(binary, ['-nostdin', '-loglevel', 'error', '-protocol_whitelist', 'file', '-ss', '1', '-i', output,
      '-map_metadata', '-1', '-frames:v', '1', '-q:v', '4', cover], options);
    const clip = await readFile(output);
    const hash = sha256Hex(clip);
    const jpeg = await readFile(cover);
    const comment = Buffer.from(hash, 'ascii');
    const poster = Buffer.concat([jpeg.subarray(0, 2), Buffer.from([255, 254, 0, comment.length + 2]), comment, jpeg.subarray(2)]);
    const info = inspectImage(poster);
    const sourceAssetId = assetId('original', hash);
    const previewAssetId = assetId('preview', info.sha256);
    const key = 'template-center/original/' + hash + '.mp4';
    const posterKey = objectKey('preview', info);
    await store.put(key, clip, 'video/mp4');
    await store.put(posterKey, poster, 'image/jpeg');
    const insert = `INSERT INTO template_center_assets (id,kind,object_key,mime,bytes,width,height,sha256,derived_from,created_by)
      VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) ON CONFLICT DO NOTHING`;
    await db.query(insert, [sourceAssetId, 'original', key, 'video/mp4', clip.length, 540, 960, hash, null, user]);
    await db.query(insert, [previewAssetId, 'preview', posterKey, 'image/jpeg', poster.length, info.width, info.height, info.sha256, sourceAssetId, user]);
    return { sourceAssetId, previewAssetId };
  } catch (err) {
    if (err instanceof AssetError) throw err;
    throw new AssetError('VIDEO_PROCESS', 'เปิดวิดีโอ MP4 นี้ไม่ได้');
  } finally {
    processing = false;
  }
}
