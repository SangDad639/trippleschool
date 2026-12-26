import { useEffect, useRef, useState } from 'react';
import { ImagePlus, Loader2, RefreshCw, X } from 'lucide-react';
import { toast } from 'sonner';
import { api, type StudioKind } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { ALBUM_SLOTS, errorText } from './labels';
import { checkFile, composeTemplateImage, loadImage, MIN_SIDE } from './collage';
import { StudioImage } from './StudioImage';

export interface PickedImage {
  sourceAssetId: string;
  previewAssetId: string;
  kind: StudioKind;
}

interface Slot {
  img: HTMLImageElement;
  url: string;
}

interface Props {
  kind: StudioKind;
  value: PickedImage | null;
  onChange(image: PickedImage | null): void;
  onBusy(busy: boolean): void;
  /** ภาพที่ทำเสร็จในเครื่อง ให้ตัวอย่างข้างฟอร์มแสดงได้ทันที */
  onLocalPreview(url: string | null): void;
}

/** เลือกภาพ 1 หรือ 4 ภาพ → ทำเป็นภาพเดียวในเครื่อง → อัปโหลดทันที */
export function ImagePicker({ kind, value, onChange, onBusy, onLocalPreview }: Props) {
  const count = kind === 'album' ? 4 : 1;
  const [slots, setSlots] = useState<(Slot | null)[]>(() => Array(count).fill(null));
  const [busy, setBusy] = useState(false);
  const [composed, setComposed] = useState<string | null>(null);
  const inputs = useRef<(HTMLInputElement | null)[]>([]);
  const run = useRef(0);

  useEffect(() => {
    run.current++; // งานต่อภาพของแบบก่อนหน้าที่ยังค้าง ต้องไม่กลับมาทับ
    setWorking(false);
    replaceSlot(Array(count).fill(null));
    setComposed(null);
  }, [count]);

  // ภาพย่อของแต่ละช่อง: คืนหน่วยความจำตอนออกจากฟอร์ม (ช่องที่เปลี่ยนคืนทันทีใน replaceSlot)
  const slotUrls = useRef(new Set<string>());
  useEffect(() => () => slotUrls.current.forEach((u) => URL.revokeObjectURL(u)), []);
  const replaceSlot = (next: (Slot | null)[]) => {
    const keep = new Set(next.filter(Boolean).map((s) => (s as Slot).url));
    slotUrls.current.forEach((u) => {
      if (!keep.has(u)) {
        URL.revokeObjectURL(u);
        slotUrls.current.delete(u);
      }
    });
    keep.forEach((u) => slotUrls.current.add(u));
    setSlots(next);
  };

  useEffect(() => () => {
    if (composed) URL.revokeObjectURL(composed);
  }, [composed]);

  const setWorking = (on: boolean) => {
    setBusy(on);
    onBusy(on);
  };

  const build = async (next: (Slot | null)[]) => {
    if (next.some((s) => !s)) return;
    const mine = ++run.current;
    setWorking(true);
    try {
      const blob = await composeTemplateImage(next.map((s) => (s as Slot).img));
      const local = URL.createObjectURL(blob);
      if (mine !== run.current) return URL.revokeObjectURL(local);
      setComposed(local);
      onLocalPreview(local);
      const up = await api.studioUploadImage(blob);
      if (mine !== run.current) return;
      onChange({ ...up, kind });
    } catch (err) {
      if (mine !== run.current) return;
      toast.error(errorText(err));
      setComposed(null);
      onLocalPreview(null);
      onChange(null);
    } finally {
      if (mine === run.current) setWorking(false);
    }
  };

  const pick = async (index: number, file: File | undefined) => {
    if (!file) return;
    const bad = checkFile(file);
    if (bad) return toast.error(bad);
    try {
      const img = await loadImage(file);
      if (Math.min(img.naturalWidth, img.naturalHeight) < MIN_SIDE) {
        toast.warning(`ภาพนี้เล็ก (${img.naturalWidth}×${img.naturalHeight}) ลูกค้าอาจเห็นภาพไม่คม`);
      }
      const next = slots.map((s, i) => (i === index ? { img, url: URL.createObjectURL(file) } : s));
      replaceSlot(next);
      await build(next);
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const clear = (index: number) => {
    run.current++;
    setWorking(false);
    replaceSlot(slots.map((s, i) => (i === index ? null : s)));
    setComposed(null);
    onLocalPreview(null);
    onChange(null);
  };

  const restart = () => {
    run.current++;
    setWorking(false);
    replaceSlot(Array(count).fill(null));
    setComposed(null);
    onLocalPreview(null);
    onChange(null);
  };

  // งานเดิมที่มีภาพแล้ว: แสดงภาพนั้น จนกว่าจะกดเปลี่ยน
  const saved = value && value.kind === kind && !composed && slots.every((s) => !s);
  if (saved) {
    return (
      <div className="flex flex-wrap items-end gap-4">
        <StudioImage assetId={value.previewAssetId} alt="ภาพเทมเพลต" className="w-40 rounded-lg border border-border" />
        <Button type="button" variant="outline" onClick={restart}>
          <RefreshCw className="mr-2 h-4 w-4" /> เปลี่ยนภาพ
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className={cn('grid gap-3', count === 4 ? 'grid-cols-2 sm:grid-cols-4' : 'grid-cols-1 max-w-[220px]')}>
        {slots.map((slot, i) => {
          const meta = count === 4 ? ALBUM_SLOTS[i] : { title: 'ภาพตัวอย่าง', hint: 'ภาพจะถูกครอปเป็นสี่เหลี่ยมจัตุรัส' };
          return (
            <div key={i} className="space-y-1.5">
              <div className="relative">
                <button
                  type="button"
                  onClick={() => inputs.current[i]?.click()}
                  className={cn(
                    'group relative flex aspect-square w-full items-center justify-center overflow-hidden rounded-lg border-2 border-dashed transition-colors',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FFB300]',
                    slot ? 'border-transparent' : 'border-muted-foreground/40 hover:border-[#FFB300] hover:bg-[#FFB300]/5',
                  )}
                  aria-label={`${slot ? 'เปลี่ยน' : 'เลือก'}${meta.title}`}
                >
                  {slot ? (
                    <img src={slot.url} alt={meta.title} className="h-full w-full object-cover" />
                  ) : (
                    <span className="flex flex-col items-center gap-1 text-muted-foreground group-hover:text-[#FFB300]">
                      <ImagePlus className="h-6 w-6" aria-hidden />
                      <span className="text-xs">เลือกภาพ</span>
                    </span>
                  )}
                  {count === 4 && (
                    <span className="absolute left-1.5 top-1.5 flex h-6 w-6 items-center justify-center rounded-full bg-black/70 text-xs font-semibold text-white">
                      {i + 1}
                    </span>
                  )}
                </button>
                {slot && (
                  <button
                    type="button"
                    onClick={() => clear(i)}
                    className="absolute right-1.5 top-1.5 rounded-full bg-black/70 p-1 text-white hover:bg-black"
                    aria-label={`เอา${meta.title}ออก`}
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
              <input
                ref={(el) => (inputs.current[i] = el)}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={(e) => {
                  pick(i, e.target.files?.[0]);
                  e.target.value = '';
                }}
              />
              <p className="text-sm font-medium leading-tight">{meta.title}</p>
              <p className="text-xs leading-snug text-muted-foreground">{meta.hint}</p>
            </div>
          );
        })}
      </div>
      <p className="flex items-center gap-2 text-xs text-muted-foreground" aria-live="polite">
        {busy ? (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> กำลังอัปโหลดภาพ…
          </>
        ) : value && value.kind === kind ? (
          <span className="text-emerald-400">อัปโหลดภาพแล้ว</span>
        ) : count === 4 ? (
          'ใส่ครบ 4 ภาพ แล้วเว็บจะต่อเป็นภาพเดียวให้เอง'
        ) : (
          'เลือกภาพที่อยากให้ลูกค้าได้แบบนี้'
        )}
      </p>
    </div>
  );
}
