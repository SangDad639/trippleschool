import type { StudioKind } from '@/lib/api';
import { StudioImage } from './StudioImage';
import { KIND_LABEL } from './labels';

/** หน้าตาเหมือนช่องเลือกเทมเพลตในโปรแกรม Thaimart */
export function CustomerTile({ name, kind, assetId, localUrl }: { name: string; kind: StudioKind; assetId: string | null; localUrl?: string | null }) {
  return (
    <figure className="overflow-hidden rounded-xl border border-border bg-card shadow-[0_12px_32px_-16px_rgba(0,0,0,0.6)]">
      <StudioImage assetId={assetId} localUrl={localUrl} alt={name} />
      <figcaption className="flex items-center justify-between gap-2 px-3 py-2.5">
        <span className="truncate text-sm font-medium">{name}</span>
        <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">{KIND_LABEL[kind]}</span>
      </figcaption>
    </figure>
  );
}
