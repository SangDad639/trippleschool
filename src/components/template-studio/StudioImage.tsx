import { useEffect, useState } from 'react';
import { ImageOff } from 'lucide-react';
import { api } from '@/lib/api';
import { cn } from '@/lib/utils';

/** ภาพในคลังต้องส่ง token ไปด้วย เก็บ blob URL ไว้ใช้ซ้ำทั้งหน้า (ภาพของ assetId เดิมไม่เปลี่ยน) */
const cache = new Map<string, Promise<string>>();

function urlOf(assetId: string) {
  let hit = cache.get(assetId);
  if (!hit) {
    hit = api.studioImageUrl(assetId);
    hit.catch(() => cache.delete(assetId));
    cache.set(assetId, hit);
  }
  return hit;
}

interface Props {
  assetId?: string | null;
  /** ภาพในเครื่องที่ยังไม่ได้อัปโหลด ใช้ก่อน assetId */
  localUrl?: string | null;
  alt: string;
  className?: string;
  vertical?: boolean;
}

export function StudioImage({ assetId, localUrl, alt, className, vertical = false }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    setFailed(false);
    setUrl(null);
    if (localUrl || !assetId) return;
    urlOf(assetId).then((u) => alive && setUrl(u), () => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [assetId, localUrl]);

  const src = localUrl || url;
  return (
    <div className={cn('relative overflow-hidden bg-muted', vertical ? 'aspect-[9/16]' : 'aspect-square', className)}>
      {src ? (
        <img src={src} alt={alt} className={cn('h-full w-full', vertical ? 'object-contain' : 'object-cover')} draggable={false} />
      ) : (
        <div className="flex h-full w-full items-center justify-center text-muted-foreground">
          {failed || !assetId ? <ImageOff className="h-6 w-6" aria-hidden /> : <span className="text-xs">กำลังโหลดภาพ…</span>}
        </div>
      )}
    </div>
  );
}
