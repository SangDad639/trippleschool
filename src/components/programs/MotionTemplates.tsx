import { useEffect, useRef, useState } from 'react';
import { Heart, Maximize2, Pause, Play, UserPlus } from 'lucide-react';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import './motionTemplates.css';

// Transcoded from the same previews/{sampleGif}.gif files as the app's concept picker.
const sets = [
  [[78, 'พ่อมดพิกเซล'], [96, 'ผู้ชายนักคิด'], [85, 'ทางด่วนนีออน']],
  [[76, 'จิ้งจอกใต้แสงดาว'], [79, 'หุ่นยนต์นักคิด'], [88, 'ฝูงปลาใต้ทะเล']],
  [[81, 'ไล่ล่าใต้จันทร์'], [77, 'ออฟฟิศวุ่น ๆ'], [82, 'นิทานกระดาษ']],
  [[87, 'ป่าสนในหมอก'], [84, 'เมืองของเล่น'], [80, 'เจ้ากล่องจอมสงสัย']],
  [[90, 'พลุเหนือเมือง'], [95, 'เรือกระดาษ'], [86, 'ฝนริมหน้าต่าง']],
  [[92, 'ทุ่งข้าวกลางคืน'], [91, 'ทะลุมิติดาว'], [83, 'ก้างปลาดวลเดือด']],
  [[94, 'หิ่งห้อยในทุ่ง'], [93, 'แผ่นเสียง'], [89, 'กลีบดอกไม้']],
] as const;

type Template = (typeof sets)[number][number];
const src = (id: number) => `/programs/vdo-eng-post/templates/${id}.mp4`;
const poster = (id: number) => `/programs/vdo-eng-post/templates/${id}.jpg`;

export default function MotionTemplates({ home = false }: { home?: boolean }) {
  const [index, setIndex] = useState(0);
  const [expanded, setExpanded] = useState<Template | null>(null);
  const [paused, setPaused] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const grid = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = grid.current!;
    const clips = container.querySelectorAll('video');
    const observer = new IntersectionObserver(([entry]) => {
      clips.forEach(clip => {
        if (paused || expanded || !entry.isIntersecting) clip.pause();
        else void clip.play().catch(error => {
          if (error.name === 'NotAllowedError') setPaused(true);
        });
      });
    });
    observer.observe(container);
    return () => observer.disconnect();
  }, [index, paused, expanded]);

  return (
    <div className={`amp-gallery mx-auto w-full min-w-0 ${home
      ? 'max-w-[380px] min-[900px]:max-w-[460px] min-[900px]:col-start-2 min-[900px]:row-start-1 min-[900px]:row-span-2 min-[900px]:self-center'
      : 'max-w-xl lg:col-start-2 lg:row-start-1 lg:row-span-2 lg:self-center'}`}>
      <h2 className="sr-only">ตัวอย่างเทมเพลตในโปรแกรม</h2>
      <div ref={grid} className="amp-stage">
        {sets[index].map(item => (
          <button type="button" key={item[0]} onClick={() => setExpanded(item)} aria-label={`ขยายเทมเพลต ${item[1]}`}
            className="amp-reel">
            <video src={src(item[0])} poster={poster(item[0])} muted loop playsInline preload="auto" width="216" height="384" />
            <span className="amp-caption">{item[1]} <Maximize2 aria-hidden /></span>
          </button>
        ))}
        <span aria-hidden className="amp-reaction amp-follow"><UserPlus strokeWidth={2.7} /></span>
        <span aria-hidden className="amp-reaction amp-like"><Heart fill="currentColor" /></span>
      </div>
      <div className="amp-picker" role="group" aria-label="เลือกดูตัวอย่างเทมเพลต">
        {sets.map((set, i) => (
          <button type="button" key={set[1][0]} aria-pressed={index === i}
            aria-label={`ดูตัวอย่าง ${set.map(item => item[1]).join(' ')}`}
            onClick={() => setIndex(i)} className="amp-thumb">
            <img alt="" src={poster(set[1][0])} />
          </button>
        ))}
        <button type="button" aria-label={paused ? 'เล่นตัวอย่าง' : 'หยุดตัวอย่างชั่วคราว'}
          className="amp-play" onClick={() => setPaused(!paused)}>
          {paused ? <Play fill="currentColor" /> : <Pause fill="currentColor" />}
        </button>
      </div>
      <Dialog open={!!expanded} onOpenChange={open => { if (!open) setExpanded(null); }}>
        {expanded && (
          <DialogContent aria-describedby={undefined} className="max-w-sm bg-[#101010] text-white">
            <DialogTitle>{expanded[1]}</DialogTitle>
            <video className="mx-auto max-h-[72dvh] rounded-lg" src={src(expanded[0])} aria-label={expanded[1]} autoPlay muted playsInline loop controls />
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}
