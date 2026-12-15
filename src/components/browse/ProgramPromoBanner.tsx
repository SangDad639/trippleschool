import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { track } from '@/lib/track';

// แบนเนอร์โปรแกรมบนหน้าแรก (Storefront) — ตอนนี้โปรโมต MV Studio · กดทั้งแผ่นไปหน้าขาย /programs/mv-studio
const MV_STUDIO_URL = '/programs/mv-studio';

export default function ProgramPromoBanner() {
  return (
    <section className="mb-7 px-4 md:px-12">
      <Link
        to={MV_STUDIO_URL}
        onClick={() => track('mvs_home_banner_click')}
        className="group relative block overflow-hidden rounded-2xl border border-[#ff9a1f]/40 bg-[#0b0b0b] shadow-[0_0_40px_-12px_rgba(255,154,31,0.6)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#ff9a1f]"
      >
        <img
          src="/programs/mv-studio-hero.jpg"
          alt=""
          width={1920}
          height={1080}
          loading="lazy"
          className="absolute inset-0 h-full w-full object-cover object-right transition-transform duration-500 group-hover:scale-[1.03] motion-reduce:transition-none"
        />
        <div className="absolute inset-0 bg-gradient-to-r from-black via-black/85 to-black/10" />
        <div className="relative flex min-h-[220px] md:min-h-[260px] max-w-2xl flex-col justify-center gap-3 p-5 md:p-8">
          <div className="flex items-center gap-2">
            <img src="/programs/mv-studio-mark.svg" alt="" className="h-8 w-8" />
            <span className="font-bold text-white">MV Studio</span>
            <span className="rounded-full bg-red-600 px-2 py-0.5 text-[11px] font-bold text-white">ใหม่</span>
          </div>
          <p className="text-2xl md:text-4xl font-extrabold leading-tight text-white">
            โปรแกรมทำ MV ด้วย AI{' '}
            <span className="text-[#ff9a1f]">เหมือนมีผู้กำกับระดับโลกเป็นผู้ช่วย</span>
          </p>
          <p className="text-sm md:text-base text-gray-200">กดไม่ถึง 10 คลิก ได้ MV เต็มเพลง · ไม่ต้องตัดต่อเอง · ใช้ได้ทั้ง Windows และ Mac</p>
          <span className="inline-flex w-fit items-center gap-2 rounded-full bg-[#ff9a1f] px-5 py-2.5 text-sm font-bold text-black transition-colors group-hover:bg-[#ffad4a]">
            ดาวน์โหลดฟรี · ดูรายละเอียด <ArrowRight className="h-4 w-4" />
          </span>
        </div>
      </Link>
    </section>
  );
}
