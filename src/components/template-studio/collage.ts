/**
 * ทำภาพที่จะส่งขึ้นคลังจากรูปที่เลือก — ทำในเบราว์เซอร์ ไม่ต้องใช้โปรแกรมแต่งรูป
 *   ภาพเดี่ยว: ครอปกลางเป็นสี่เหลี่ยมจัตุรัส
 *   ชุด 4 ภาพ: ต่อ 2×2 ตามลำดับ ปก / ใกล้ / ใช้งาน / กว้าง (โปรแกรม Thaimart ตัดช่องซ้ายบนไปใช้เป็นภาพปก
 *   — ดู cover_reference ใน programs/affiliate-link-post/album.py)
 */
export const SIDE = 1080;
const GAP = 6;
const QUALITY = 0.9;
export const MAX_FILE_BYTES = 25 * 1024 * 1024;
export const MIN_SIDE = 400;
const TYPES = ['image/jpeg', 'image/png', 'image/webp'];

export function checkFile(file: File): string | null {
  if (!TYPES.includes(file.type)) return 'ใช้ได้เฉพาะไฟล์ JPG, PNG หรือ WebP';
  if (file.size > MAX_FILE_BYTES) return 'ไฟล์ใหญ่เกิน 25 MB';
  return null;
}

export function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('เปิดภาพนี้ไม่ได้ ลองไฟล์อื่น'));
    };
    img.src = url;
  });
}

/** วาดแบบ cover: เต็มช่อง ตัดส่วนเกินเท่ากันสองข้าง */
function drawCover(ctx: CanvasRenderingContext2D, img: HTMLImageElement, x: number, y: number, w: number, h: number) {
  const scale = Math.max(w / img.naturalWidth, h / img.naturalHeight);
  const sw = w / scale;
  const sh = h / scale;
  ctx.drawImage(img, (img.naturalWidth - sw) / 2, (img.naturalHeight - sh) / 2, sw, sh, x, y, w, h);
}

function toJpeg(canvas: HTMLCanvasElement): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('ทำภาพไม่สำเร็จ'))), 'image/jpeg', QUALITY);
  });
}

export async function composeTemplateImage(images: HTMLImageElement[]): Promise<Blob> {
  const canvas = document.createElement('canvas');
  canvas.width = SIDE;
  canvas.height = SIDE;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('เบราว์เซอร์นี้ทำภาพไม่ได้');
  ctx.imageSmoothingQuality = 'high';
  if (images.length === 1) {
    drawCover(ctx, images[0], 0, 0, SIDE, SIDE);
    return toJpeg(canvas);
  }
  if (images.length !== 4) throw new Error('ชุด 4 ภาพต้องมีครบ 4 ภาพ');
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, SIDE, SIDE);
  const cell = (SIDE - GAP) / 2;
  images.forEach((img, i) => {
    drawCover(ctx, img, (i % 2) * (cell + GAP), Math.floor(i / 2) * (cell + GAP), cell, cell);
  });
  return toJpeg(canvas);
}
