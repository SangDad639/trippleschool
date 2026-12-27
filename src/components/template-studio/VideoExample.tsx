import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Loader2, Play } from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';

export function VideoExample({ assetId, localUrl, cover }: { assetId: string; localUrl?: string | null; cover: ReactNode }) {
  const [src, setSrc] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [state, setState] = useState<'idle' | 'loading' | 'error'>('idle');
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  useEffect(() => () => { if (src) URL.revokeObjectURL(src); }, [src]);

  const play = async () => {
    if (localUrl || src) {
      setPlaying(true);
      return;
    }
    setState('loading');
    try {
      const url = await api.studioImageUrl(assetId);
      if (!active.current) {
        URL.revokeObjectURL(url);
        return;
      }
      setSrc(url);
      setState('idle');
      setPlaying(true);
    } catch {
      if (active.current) setState('error');
    }
  };

  const url = localUrl || src;
  if (playing && url) return (
    <div className="relative aspect-[9/16] bg-black">
      <video className="h-full w-full object-contain" src={url} autoPlay controls playsInline aria-label="วิดีโอตัวอย่าง" />
      <Button variant="secondary" size="sm" type="button" className="absolute right-2 top-2" onClick={() => setPlaying(false)}>ปิดวิดีโอ</Button>
    </div>
  );

  const label = state === 'loading' ? 'กำลังโหลดวิดีโอ' : state === 'error' ? 'โหลดวิดีโออีกครั้ง' : 'เล่นวิดีโอตัวอย่าง';
  return (
    <div className="relative">
      {cover}
      <Button type="button" variant="ghost" onClick={play} disabled={state === 'loading'} aria-label={label} title={label}
        className="absolute left-1/2 top-1/2 h-12 w-12 -translate-x-1/2 -translate-y-1/2 rounded-full border border-white/50 bg-black/80 p-0 text-white hover:bg-[#FFB300] hover:text-black">
        {state === 'loading' ? <Loader2 className="h-5 w-5 animate-spin" /> : <Play className="h-5 w-5 fill-current" />}
      </Button>
      {state === 'error' && <p className="absolute inset-x-2 bottom-2 text-center text-xs text-white" role="status">โหลดวิดีโอไม่สำเร็จ ลองกดอีกครั้ง</p>}
    </div>
  );
}
