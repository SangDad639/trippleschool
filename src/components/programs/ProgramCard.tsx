import { Link } from 'react-router-dom';
import { Badge } from '@/components/ui/badge';
import { Crown, Gift, ArrowRight } from 'lucide-react';
import ComingSoon from './ComingSoon';
import type { Program } from './programsData';

interface ProgramCardProps {
  program: Program;
}

// การ์ดโปรแกรมในหน้า /programs — จังหวะเดียวกับการ์ดคอร์ส (16:9, ชื่อวางบนแถบไล่สี,
// รายละเอียดโผล่ตอน hover) เพื่อให้ตะแกรงทั้งเว็บอ่านเป็นระบบเดียวกัน
const ProgramCard = ({ program }: ProgramCardProps) => (
  <Link
    to={`/programs/${program.slug}`}
    className="dark-stage relative block w-full min-w-0 aspect-video min-h-36 rounded-xl overflow-hidden bg-gray-800 group/card motion-safe:transition-transform duration-300 motion-safe:hover:scale-[1.02] hover:z-10 hover:shadow-2xl hover:shadow-black/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FFB300]/70"
  >
    <img
      src={program.thumbnail}
      alt=""
      loading="lazy"
      className={`absolute inset-0 w-full h-full object-cover ${program.comingSoon ? 'object-center' : 'object-top'}`}
    />

    {/* Permanent bottom gradient + identity */}
    <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/95 via-black/60 to-transparent pt-12 pb-2.5 px-3">
      <div className="flex items-center gap-2">
        <img src={program.logo} alt="" className="h-5 w-auto shrink-0" />
        <h3 className="text-white text-sm font-semibold truncate drop-shadow">{program.name}</h3>
      </div>
      <p className="text-xs text-gray-200 truncate mt-0.5">{program.tagline}</p>

      {/* Meta revealed on hover */}
      <div className="hidden group-hover/card:block group-focus-visible/card:block mt-2">
        <div className="flex items-center gap-1.5 flex-wrap">
          {program.downloads.map((d) => (
            <span
              key={d.key}
              className="flex items-center gap-1 rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-gray-200"
            >
              <d.icon className="h-2.5 w-2.5" />
              {d.platform}
            </span>
          ))}
        </div>
        <span className="mt-1.5 flex items-center gap-1 text-[11px] font-medium text-[#FFB300]">
          ดูรายละเอียด
          <ArrowRight className="h-3 w-3" />
        </span>
      </div>
    </div>

    {/* ป้ายมุมการ์ด: แจกฟรี (เขียว) แยกจากสมาชิก (ทอง) ให้เห็นตั้งแต่ในตะแกรง */}
    {program.comingSoon ? (
      <span className="absolute top-2 left-2 text-white"><ComingSoon placement="card" /></span>
    ) : program.access === 'free' ? (
      <Badge className="absolute top-2 left-2 bg-black/60 backdrop-blur text-emerald-400 border border-emerald-400/50 text-[10px] px-1.5 py-0.5">
        <Gift className="h-2.5 w-2.5 mr-1" /> แจกฟรี
      </Badge>
    ) : (
      <Badge className="absolute top-2 left-2 bg-black/60 backdrop-blur text-[#FFB300] border border-[#FFB300]/40 text-[10px] px-1.5 py-0.5">
        <Crown className="h-2.5 w-2.5 mr-1" /> {program.access === 'paid' ? 'ซื้อครั้งเดียว' : 'สมาชิก'}
      </Badge>
    )}
  </Link>
);

export default ProgramCard;
