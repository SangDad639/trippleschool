import { useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Info, Play } from 'lucide-react';
import { track } from '@/lib/track';

// Billboard ของโปรแกรม (MV Studio) — ขนาด/เลย์เอาต์เดียวกับ HeroBillboard ของคอร์ส
// หน้า Home เลือกตัวนี้แทนคอร์สเมื่อโปรแกรมใหม่กว่าคอร์สล่าสุด (ดู PROGRAM_BILLBOARD ใน Storefront)
export const PROGRAM_BILLBOARD = {
  /** วันเปิดขาย — ใช้เทียบกับ created_at ของคอร์สล่าสุด ใครใหม่กว่าได้ billboard */
  launchedAt: '2026-12-14T00:00:00+07:00',
  url: '/programs/mv-studio',
};

const ProgramBillboard = () => {
  const navigate = useNavigate();
  const open = (source: string) => {
    track('mvs_home_billboard_click', { source });
    navigate(source === 'demo' ? `${PROGRAM_BILLBOARD.url}#demo` : PROGRAM_BILLBOARD.url);
  };

  return (
    <section className="dark-stage relative h-[65vh] min-h-[440px] w-full overflow-hidden">
      <div className="absolute inset-0 bg-gray-900" />
      <img
        src="/programs/mv-studio-hero.jpg"
        alt="MV Studio — โปรแกรมทำ MV ด้วย AI"
        width={1920}
        height={1080}
        fetchPriority="high"
        className="absolute inset-0 w-full h-full object-cover object-right"
      />
      <div className="absolute inset-0 bg-gradient-to-r from-background via-background/60 to-transparent" />
      <div className="absolute inset-0 bg-gradient-to-t from-background via-transparent to-black/30" />

      <div className="absolute inset-x-0 bottom-0 px-4 md:px-12 xl:px-36 pb-14 max-w-3xl xl:max-w-[57rem]">
        <div className="flex items-center gap-2 mb-3">
          <Badge className="bg-red-600 text-white text-xs">ใหม่</Badge>
          <Badge className="bg-[#ff9a1f] text-black text-xs">โปรแกรม</Badge>
        </div>
        <div className="flex items-center gap-3 mb-2">
          <img src="/programs/mv-studio-mark.svg" alt="" className="h-10 w-10 md:h-12 md:w-12" />
          <h1 className="text-white text-3xl md:text-5xl lg:text-6xl font-extrabold leading-tight drop-shadow-lg">MV Studio 2.0</h1>
        </div>
        <p lang="th" className="text-[#ff9a1f] text-lg md:text-2xl lg:text-3xl font-bold mb-3 drop-shadow text-balance">
          ทำ MV เต็มเพลง พร้อมทีเซอร์เปิดตัว
        </p>
        <p className="text-gray-200 text-sm md:text-base max-w-xl mb-5 drop-shadow">
          ใช้เพลงของคุณหรือให้ AI ช่วยแต่งเพลงใหม่ · ซื้อขาดหรือใช้สิทธิ์สมาชิกรายปี
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <Button
            size="lg"
            onClick={() => open('demo')}
            className="bg-[#ff9a1f] bg-none hover:bg-[#ffad4a] text-black font-bold h-11 px-6"
          >
            <Play className="h-5 w-5 mr-2" />
            ดู MV ตัวอย่าง
          </Button>
          <Button
            size="lg"
            onClick={() => open('info')}
            className="bg-gray-600/60 bg-none hover:bg-gray-600/80 text-white font-semibold h-11 px-6 backdrop-blur-sm"
          >
            <Info className="h-5 w-5 mr-2" />
            ดูรายละเอียด
          </Button>
        </div>
      </div>
    </section>
  );
};

export default ProgramBillboard;

/** การ์ดใบใหญ่ในแถว "มาใหม่ล่าสุด" (mosaic hero cell) — รายละเอียดชุดเดียวกับ billboard ย่อขนาด */
export const ProgramNewestTile = ({ compact = false }: { compact?: boolean }) => {
  const navigate = useNavigate();
  const open = (source: string) => {
    track('mvs_home_newest_click', { source });
    navigate(source === 'demo' ? `${PROGRAM_BILLBOARD.url}#demo` : PROGRAM_BILLBOARD.url);
  };
  return (
    <div
      role="link"
      tabIndex={0}
      onClick={() => open('tile')}
      onKeyDown={(e) => { if (e.key === 'Enter') open('tile'); }}
      className={`${compact ? 'min-h-full' : 'min-h-[300px] aspect-video'} w-full dark-stage relative rounded-md overflow-hidden bg-gray-800 cursor-pointer group/card transition-transform duration-300 hover:scale-[1.02] hover:z-10 hover:shadow-2xl hover:shadow-black/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#ff9a1f]`}
    >
      <img src="/programs/mv-studio-hero.jpg" alt="MV Studio" loading="lazy" className="absolute inset-0 h-full w-full object-contain" />
      <div className="absolute inset-0 bg-gradient-to-r from-black/95 via-black/70 to-transparent" />
      <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-transparent" />
      <div className={`relative flex flex-col justify-end ${compact ? 'min-h-full gap-1 p-2.5' : 'h-full min-h-[300px] gap-2 p-4 md:p-6'}`}>
        <div className="flex items-center gap-2">
          <Badge className={`bg-red-600 text-white ${compact ? 'text-[8px] px-1.5 py-0' : 'text-xs'}`}>ใหม่</Badge>
          <Badge className={`bg-[#ff9a1f] text-black ${compact ? 'text-[8px] px-1.5 py-0' : 'text-xs'}`}>โปรแกรม</Badge>
        </div>
        <div className="flex items-center gap-2">
          <img src="/programs/mv-studio-mark.svg" alt="" className={compact ? 'size-5' : 'h-8 w-8 md:h-10 md:w-10'} />
          <p className={`text-white font-extrabold leading-tight ${compact ? 'text-base md:text-xl' : 'text-2xl md:text-4xl'}`}>MV Studio</p>
        </div>
        <p lang="th" className={`text-[#ff9a1f] font-bold leading-snug text-balance ${compact ? 'text-[10px]' : 'text-base md:text-xl'}`}>
          โปรแกรมทำ MV ด้วย AI เหมือนมีผู้กำกับระดับโลกเป็นผู้ช่วย
        </p>
        <p className={`text-gray-200 ${compact ? 'text-[8px] leading-snug' : 'text-xs md:text-sm'}`}>กดไม่ถึง 10 คลิก ได้ MV เต็มเพลง · ไม่ต้องตัดต่อเอง · ใช้ได้ทั้ง Windows และ Mac</p>
        <div className="flex flex-wrap gap-2 pt-1">
          <Button
            size="sm"
            onClick={(e) => { e.stopPropagation(); open('demo'); }}
            className={`bg-[#ff9a1f] bg-none hover:bg-[#ffad4a] text-black font-bold ${compact ? 'h-6 px-2 text-[9px] gap-0' : 'h-9 px-4'}`}
          >
            <Play className={compact ? 'size-3 mr-1' : 'h-4 w-4 mr-1.5'} />ดู MV ตัวอย่าง
          </Button>
          <Button
            size="sm"
            onClick={(e) => { e.stopPropagation(); open('info'); }}
            className={`bg-gray-600/60 bg-none hover:bg-gray-600/80 text-white font-semibold backdrop-blur-sm ${compact ? 'h-6 px-2 text-[9px] gap-0' : 'h-9 px-4'}`}
          >
            <Info className={compact ? 'size-3 mr-1' : 'h-4 w-4 mr-1.5'} />ดูรายละเอียด
          </Button>
        </div>
      </div>
    </div>
  );
};
