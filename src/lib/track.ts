// ส่ง event ไป GA4 (gtag) + Meta Pixel (fbq) ที่โหลดไว้ใน index.html — ห้ามให้ analytics ทำหน้าพัง
type Params = Record<string, string | number | boolean | undefined>;

type Gtag = (cmd: 'event', name: string, params?: Params) => void;
type Fbq = (cmd: 'track' | 'trackCustom', name: string, params?: Params) => void;

/** GA4 event + (ถ้าระบุ) Meta standard event — ไม่มีสคริปต์/โดนบล็อกก็เงียบไป */
export function track(name: string, params: Params = {}, pixel?: { event: string; standard?: boolean }) {
  try {
    (window as unknown as { gtag?: Gtag }).gtag?.('event', name, params);
  } catch {
    /* analytics must never break the page */
  }
  if (!pixel) return;
  try {
    (window as unknown as { fbq?: Fbq }).fbq?.(pixel.standard === false ? 'trackCustom' : 'track', pixel.event, params);
  } catch {
    /* analytics must never break the page */
  }
}
