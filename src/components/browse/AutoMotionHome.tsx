import { Link } from 'react-router-dom';
import { ArrowRight, Clapperboard } from 'lucide-react';
import MotionTemplates from '@/components/programs/MotionTemplates';
import { getProgram } from '@/components/programs/programsData';
import { HERO } from '@/components/programs/autoMotionPostContent';

const program = getProgram('vdo-eng-post')!;
const url = '/programs/vdo-eng-post';

export default function AutoMotionHome() {
  return (
    <section className="relative overflow-hidden bg-[#0b0b0b]">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_75%_40%,#361d12,transparent_60%)]" />
      <div className="relative grid min-[900px]:grid-cols-[1.05fr_1fr] gap-x-10 max-w-[1536px] mx-auto px-4 md:px-12 xl:px-36 pt-24 md:pt-28 pb-20">
        <div className="min-w-0 min-[900px]:self-end">
          <div className="flex items-center gap-2 mb-5">
            <span className="rounded-full bg-red-600 px-3 py-1 text-xs font-bold text-white">ใหม่</span>
            <span className="rounded-full border border-amber-400/40 bg-amber-400/10 px-3 py-1 text-xs font-semibold text-amber-300">Coming Soon</span>
          </div>
          <div className="flex items-center gap-2.5 mb-4">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#ff9a1f] text-black"><Clapperboard /></span>
            <h1 className="text-[min(8vw,40px)] min-[900px]:text-[clamp(26px,3.2vw,44px)] font-extrabold text-white leading-tight">Auto Motion Post</h1>
          </div>
          <p className="text-[min(7vw,32px)] font-bold leading-tight text-[#ffad32] mb-5">{HERO.title}<br />{HERO.titleAccent}</p>
          <p className="inline-block rounded-xl bg-white text-black font-extrabold text-[min(5.7vw,26px)] px-4 py-2 mb-5 -rotate-1 shadow-[0_0_30px_-8px_rgba(255,154,31,0.55)]">{program.tagline}</p>
        </div>
        <MotionTemplates home />
        <div className="min-w-0 mt-5 min-[900px]:mt-0 min-[900px]:pb-8">
          <p className="text-gray-200 text-sm md:text-base leading-relaxed mb-5 max-w-xl">{HERO.sub}</p>
          <div className="flex flex-wrap gap-3 items-center">
            <span className="rounded-xl bg-[#ff9a1f] px-6 py-3 text-black font-bold">Coming Soon</span>
            <Link to={url} className="inline-flex items-center gap-2 rounded-xl border border-white/30 bg-white/5 px-6 py-3 text-white font-semibold hover:bg-white/10">
              ดูรายละเอียด <ArrowRight size={18} />
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

export function AutoMotionNewestTile() {
  return (
    <Link to={url} className="relative block min-h-[300px] aspect-video overflow-hidden rounded-md bg-[#141414] group">
      <img src="/programs/vdo-eng-post/templates/home-card.jpg" alt="" className="absolute inset-0 h-full w-full object-contain transition-transform duration-500 group-hover:scale-105" />
      <div className="absolute inset-0 bg-gradient-to-t from-black via-black/60 to-transparent" />
      <div className="relative flex h-full min-h-[300px] flex-col justify-end gap-2 p-5 md:p-6">
        <span className="self-start rounded-full bg-[#ff9a1f] px-3 py-1 text-xs font-bold text-black">Coming Soon</span>
        <h3 className="text-2xl md:text-4xl font-extrabold text-white">Auto Motion Post</h3>
        <p className="text-lg md:text-2xl font-bold text-amber-300">{program.tagline}</p>
        <p className="text-sm text-gray-200">ทำคลิป Motion เล่าความรู้ ปั้นเพจให้คนติดตาม</p>
        <span className="mt-2 inline-flex items-center gap-2 self-start rounded-lg bg-white/15 px-4 py-2 text-sm font-semibold text-white">ดูรายละเอียด <ArrowRight size={16} /></span>
      </div>
    </Link>
  );
}
