import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';

export function VideoExample({ assetId, localUrl }: { assetId?: string | null; localUrl?: string | null }) {
  const [src, setSrc] = useState<string | null>(null);
  const [state, setState] = useState<'idle' | 'loading' | 'error'>('idle');
  useEffect(() => {
    setSrc(null);
    setState('idle');
  }, [assetId, localUrl]);
  useEffect(() => () => { if (src) URL.revokeObjectURL(src); }, [src]);
  if (localUrl || src) return <video className="mx-auto max-h-96 w-full bg-black" src={localUrl || src!} controls playsInline preload="metadata" />;
  if (!assetId) return null;
  return <Button variant="outline" type="button" disabled={state === 'loading'} onClick={async () => {
    setState('loading');
    try {
      setSrc(await api.studioImageUrl(assetId));
    } catch {
      setState('error');
    }
  }}>{state === 'loading' ? 'กำลังโหลดวิดีโอ…' : state === 'error' ? 'โหลดวิดีโออีกครั้ง' : 'เล่นวิดีโอตัวอย่าง'}</Button>;
}
