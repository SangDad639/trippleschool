import { Fragment, Suspense, lazy, useEffect } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import PublicHeader from '@/components/PublicHeader';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import ProgramVideoSection from '@/components/programs/ProgramVideoSection';
import MvStudioPurchaseCard from '@/components/programs/MvStudioPurchaseCard';
import MvStudioLanding from '@/pages/MvStudioLanding';
import AffiliateLinkPostLanding from '@/pages/AffiliateLinkPostLanding';
import AutoMotionPostLanding from '@/pages/AutoMotionPostLanding';
import { getProgram, isDirectFileUrl } from '@/components/programs/programsData';
import { useAuth } from '@/contexts/AuthContext';
import { Crown, Gift, ArrowRight, ArrowLeft, CheckCircle2, Download, Pencil, Cpu, ListChecks, Info, Loader2 } from 'lucide-react';

// โหลดแยกไฟล์: คนที่เปิดหน้านี้ไม่ได้จะไม่ได้โหลดเนื้อหาของโปรแกรมที่ยังซ่อนอยู่
const ShopeeAffiliateAutoLanding = lazy(() => import('@/pages/ShopeeAffiliateAutoLanding'));

const LoadingPage = () => (
  <div className="min-h-screen bg-background text-foreground">
    <PublicHeader />
    <p role="status" className="flex justify-center gap-2 py-24 text-gray-400"><Loader2 aria-hidden="true" className="size-5 motion-safe:animate-spin" />กำลังโหลด…</p>
  </div>
);

// หน้ารายละเอียดโปรแกรม /programs/:slug — ภาพ + ฟีเจอร์ + ปุ่มดาวน์โหลด
const ProgramDetail = () => {
  const navigate = useNavigate();
  const { slug } = useParams();
  const { hash } = useLocation();
  const { user, loading } = useAuth();
  const found = getProgram(slug);
  // โปรแกรมที่ยังซ่อนอยู่: คนทั่วไปเห็นเหมือนไม่มีโปรแกรมนี้
  const program = found?.hidden && !user?.isAdmin ? undefined : found;

  // เข้ามาจากการ์ดกลางหน้า /programs ถ้าไม่รีเซ็ต จะเปิดหน้าใหม่ค้างอยู่ตรงกลางหน้า
  useEffect(() => {
    const section = hash ? document.getElementById(hash.slice(1)) : null;
    if (section) {
      section.scrollIntoView();
      return;
    }
    window.scrollTo(0, 0);
  }, [slug, hash]);

  if (found?.hidden && loading) return <LoadingPage />;

  // MV Studio ขายขาด → ใช้หน้าขายของตัวเอง (pages/MvStudioLanding.tsx) แทนแม่แบบโปรแกรมแจกฟรี
  if (slug === 'mv-studio') return <MvStudioLanding />;
  if (slug === 'affiliate-link-post') return <AffiliateLinkPostLanding />;
  if (slug === 'vdo-eng-post') return <AutoMotionPostLanding />;
  if (program?.slug === 'shopee-affiliate-auto') return <Suspense fallback={<LoadingPage />}><ShopeeAffiliateAutoLanding /></Suspense>;

  if (!program) {
    return (
      <div className="min-h-screen bg-background text-foreground">
        <PublicHeader />
        <div className="max-w-6xl mx-auto px-4 py-24 text-center space-y-4">
          <p className="text-gray-400">ไม่พบโปรแกรมที่ต้องการ</p>
          <Button onClick={() => navigate('/programs')} className="bg-purple-600 hover:bg-purple-700">
            กลับไปหน้า Program
          </Button>
        </div>
      </div>
    );
  }

  // โปรแกรมแจกฟรี (access: 'free') ป้าย/แถบล่างต่างจากโปรแกรมสมาชิก — ค่าเริ่มต้นของแถบล่างตามประเภท
  const isFree = program.access === 'free';
  const footer = program.footer ?? (isFree ? 'course' : 'member');
  const downloadNotes = Array.isArray(program.downloadNote)
    ? program.downloadNote
    : program.downloadNote
      ? [program.downloadNote]
      : [];
  const hasExtraSections = !!(program.specs?.length || program.installSteps?.length || program.notes?.length);

  return (
    <div className="min-h-screen bg-background text-foreground">
      <PublicHeader />

      <div className="max-w-6xl mx-auto px-4 md:px-12 pt-6 pb-16">
        <div className="flex items-center gap-3 mb-5">
          <Link
            to="/programs"
            className="inline-flex items-center gap-1.5 text-sm text-gray-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="h-4 w-4" />
            กลับไปหน้า Program
          </Link>
          {/* ทางลัดของแอดมิน — ไปใส่/แก้คลิปของโปรแกรมนี้
              (ห้ามใช้ชื่อ "จัดการคลิปคู่มือ" ซ้ำ — ชื่อนั้นคือเมนูของ /admin/guide คนละหน้ากัน) */}
          {user?.isAdmin && (
            <Link
              to={`/admin/programs?slug=${program.slug}`}
              className="ml-auto inline-flex items-center gap-1.5 rounded-md border border-[#FFB300]/40 px-2.5 py-1 text-xs text-[#FFB300] hover:bg-[#FFB300]/10 transition-colors"
            >
              <Pencil className="h-3.5 w-3.5" />
              จัดการคลิปโปรแกรม
            </Link>
          )}
        </div>

        <div className="rounded-2xl border border-gray-800 bg-gray-900/40 overflow-hidden">
          <div className="grid lg:grid-cols-2 gap-0">
            {/* Media — วิดีโอเป็นสื่อหลัก ภาพหน้าจอลดชั้นลงเป็นแถวย่อยด้านล่าง */}
            <div className="dark-stage relative bg-[#0d0d14] p-4 lg:p-6 flex flex-col justify-center gap-3">
              <ProgramVideoSection program={program} />

              <div className="grid grid-cols-2 gap-3">
                {program.screenshots.map((shot) => (
                  <img
                    key={shot.src}
                    src={shot.src}
                    alt={shot.alt}
                    loading="lazy"
                    className="w-full aspect-video rounded-lg border border-gray-800 object-cover object-top opacity-90 hover:opacity-100 transition-opacity"
                  />
                ))}
              </div>
            </div>

            {/* Info — min-w-0 กัน grid column ถูกดันกว้างตามเนื้อหาที่ไม่ยอมหด */}
            <div className="p-6 lg:p-8 flex flex-col min-w-0">
              {isFree ? (
                <Badge className="self-start bg-emerald-400/15 text-emerald-300 border border-emerald-400/30 mb-4" data-testid="program-access-badge">
                  <Gift className="h-3.5 w-3.5 mr-1" /> แจกฟรี
                </Badge>
              ) : (
                <Badge className="self-start bg-[#FFB300]/15 text-[#FFB300] border border-[#FFB300]/30 mb-4" data-testid="program-access-badge">
                  <Crown className="h-3.5 w-3.5 mr-1" /> สิทธิพิเศษสมาชิก
                </Badge>
              )}

              <div className="flex items-center gap-3 mb-3">
                <img src={program.logo} alt="" className="h-12 w-auto" />
                <div>
                  <h1 className="text-2xl font-bold text-white leading-tight">{program.name}</h1>
                  <p className="text-gray-500 text-xs">
                    {program.tagline}{isFree ? ' · ฟรี' : ''} · {program.version}
                  </p>
                </div>
              </div>

              <p className="text-gray-300 text-sm leading-relaxed mb-5">{program.summary}</p>

              <ul className="space-y-3 mb-6">
                {program.features.map((f) => (
                  <li key={f.text} className="flex items-start gap-2.5 text-sm text-gray-300">
                    <f.icon className="h-4 w-4 text-[#FFB300] mt-0.5 shrink-0" />
                    <span>{f.text}</span>
                  </li>
                ))}
              </ul>

              {/* เครื่องที่ใช้ได้ — เฉพาะโปรแกรมที่ระบุ (Triple Music ต้องการการ์ดจอ/พื้นที่/Runpod) */}
              {program.requirements && program.requirements.length > 0 && (
                <div className="rounded-lg border border-gray-800 bg-black/20 px-3.5 py-3 mb-6" data-testid="program-requirements">
                  <p className="text-xs font-semibold text-gray-400 mb-1.5">เครื่องที่ใช้ได้</p>
                  <ul className="list-disc pl-4 space-y-1 text-xs text-gray-300 leading-relaxed">
                    {program.requirements.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Download buttons */}
              <div className="mt-auto">
                {/* flex-wrap + basis: ปุ่มยืดเต็มแถวเองเมื่อพื้นที่ไม่พอ แทนที่จะล้นออกนอกการ์ด
                    (ข้อความในปุ่มเป็น whitespace-nowrap จึงหดตามคอลัมน์ไม่ได้) */}
                <div className="flex flex-wrap gap-3">
                  {program.downloads.map((d) =>
                    d.url ? (
                      <Button
                        key={d.key}
                        asChild
                        className="flex-1 basis-48 h-11 bg-purple-600 hover:bg-purple-700"
                      >
                        {isDirectFileUrl(d.url) ? (
                          // ลิงก์ไฟล์ตรง: กดแล้วดาวน์โหลดทันที ไม่เด้งออกจากหน้าเว็บ
                          <a href={d.url} download>
                            <d.icon className="h-4 w-4 mr-2" />
                            {d.label}
                            <Download className="h-4 w-4 ml-2" />
                          </a>
                        ) : (
                          // ลิงก์หน้าเว็บฝากไฟล์ (MediaFire): ต้องเปิดแท็บใหม่ ไม่งั้นผู้ใช้
                          // จะถูกพาออกจากเว็บเราไปเลย — หน้าตาปุ่มเหมือนกันทุกอย่าง
                          <a href={d.url} target="_blank" rel="noopener noreferrer">
                            <d.icon className="h-4 w-4 mr-2" />
                            {d.label}
                            <Download className="h-4 w-4 ml-2" />
                          </a>
                        )}
                      </Button>
                    ) : (
                      <Button
                        key={d.key}
                        disabled
                        className="flex-1 basis-48 h-11 bg-purple-600 disabled:opacity-60"
                      >
                        <d.icon className="h-4 w-4 mr-2" />
                        {d.label}
                        <Download className="h-4 w-4 ml-2" />
                      </Button>
                    ),
                  )}
                </div>
                {downloadNotes.length > 0 && (
                  <div className="text-[11px] text-gray-500 mt-2 space-y-0.5" data-testid="program-download-note">
                    {downloadNotes.map((line) => (
                      <p key={line}>{line}</p>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* แถบล่าง: สมาชิก = ชวนสมัคร · course = ชวนดูคอร์ส (โปรแกรมฟรี) · specs = ชวนเช็กสเปกก่อนโหลด · purchase = ซื้อโปรแกรมในหน้านี้ */}
          {footer === 'purchase' ? (
            // ซื้อโปรแกรมในหน้านี้ (ตอนนี้มีเฉพาะ MV Studio — สินค้าคือคอร์สชนิด 'program' ที่ไม่โผล่ในแคตตาล็อก)
            <MvStudioPurchaseCard />
          ) : footer === 'member' ? (
            <div className="border-t border-gray-800 bg-[#FFB300]/5 px-6 py-4 flex flex-col sm:flex-row items-center gap-3" data-testid="program-footer-member">
              <p className="flex-1 text-sm text-yellow-200/90 text-center sm:text-left">
                <Crown className="inline h-4 w-4 mr-1.5 text-[#FFB300]" />
                โปรแกรมนี้แจกเฉพาะสมาชิกรายเดือนและรายปีเท่านั้น — สมัครวันนี้ เข้าเรียนได้ทุกคอร์สพร้อมรับโปรแกรมฟรี
              </p>
              <Button size="sm" onClick={() => navigate('/pricing')} className="bg-purple-600 hover:bg-purple-700 shrink-0">
                ดูแพ็กเกจสมาชิก
                <ArrowRight className="h-4 w-4 ml-1.5" />
              </Button>
            </div>
          ) : footer === 'course' ? (
            <div className="border-t border-gray-800 bg-[#FFB300]/5 px-6 py-4 flex flex-col sm:flex-row items-center gap-3" data-testid="program-footer-course">
              <p className="flex-1 text-sm text-yellow-200/90 text-center sm:text-left">
                {program.footerText ?? '💡 อยากต่อยอดทักษะ AI ให้ไกลกว่านี้? ดูคอร์สทั้งหมดได้ที่ Triple School'}
              </p>
              <Button size="sm" onClick={() => navigate(program.footerCta?.to ?? '/courses')} className="bg-purple-600 hover:bg-purple-700 shrink-0">
                {program.footerCta?.label ?? 'ดูคอร์ส'}
                <ArrowRight className="h-4 w-4 ml-1.5" />
              </Button>
            </div>
          ) : (
            <div className="border-t border-gray-800 bg-[#FFB300]/5 px-6 py-4 flex flex-col sm:flex-row items-center gap-3" data-testid="program-footer-specs">
              <p className="flex-1 text-sm text-yellow-200/90 text-center sm:text-left">
                {program.footerText ?? '⚙️ ก่อนดาวน์โหลด เช็กสเปกเครื่องให้ชัวร์ว่ารองรับ'}
              </p>
              <Button
                size="sm"
                onClick={() => document.getElementById('program-specs')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
                className="bg-purple-600 hover:bg-purple-700 shrink-0"
              >
                {program.footerCta?.label ?? 'ดูสเปกที่รองรับ'}
                <ArrowRight className="h-4 w-4 ml-1.5" />
              </Button>
            </div>
          )}
        </div>

        {/* Highlights row */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-6">
          {program.highlights.map((h) => (
            <div key={h.label} className="rounded-xl border border-gray-800 bg-gray-900/40 px-4 py-3 text-center">
              <p className="text-sm font-semibold text-white flex items-center justify-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-green-400" /> {h.label}
              </p>
              <p className="text-xs text-gray-500 mt-0.5">{h.sub}</p>
            </div>
          ))}
        </div>

        {/* สเปกเครื่อง / วิธีติดตั้ง / ข้อควรรู้ — เฉพาะโปรแกรมที่ให้ข้อมูลมา (Klein Studio) มือถือเรียง 1 คอลัมน์ */}
        {hasExtraSections && (
          <div className="grid lg:grid-cols-[1.15fr_1fr_1fr] gap-3 mt-6" data-testid="program-extra-sections">
            {program.specs && program.specs.length > 0 && (
              <section
                id="program-specs"
                className="rounded-xl border border-gray-800 bg-gray-900/40 px-4 py-4 min-w-0 scroll-mt-24"
                data-testid="program-specs"
              >
                <h2 className="text-sm font-semibold text-white flex items-center gap-2 mb-3">
                  <Cpu className="h-4 w-4 text-[#FFB300]" /> สเปกเครื่องที่รองรับ
                </h2>
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-xs leading-relaxed">
                  {program.specs.map((s) => (
                    <Fragment key={s.label}>
                      <dt className="text-gray-400 whitespace-nowrap">{s.label}</dt>
                      <dd className={`m-0 min-w-0 ${s.warn ? 'text-red-300' : 'text-gray-300'}`}>{s.value}</dd>
                    </Fragment>
                  ))}
                </dl>
              </section>
            )}
            {program.installSteps && program.installSteps.length > 0 && (
              <section className="rounded-xl border border-gray-800 bg-gray-900/40 px-4 py-4 min-w-0" data-testid="program-install-steps">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2 mb-3">
                  <ListChecks className="h-4 w-4 text-[#FFB300]" /> วิธีติดตั้ง {program.installSteps.length} ขั้น
                </h2>
                <ol className="space-y-2.5 text-xs text-gray-300">
                  {program.installSteps.map((step, i) => (
                    <li key={step} className="flex gap-2.5">
                      <span className="shrink-0 h-5 w-5 rounded-full bg-purple-600/25 border border-purple-700 text-purple-200 text-[11px] font-medium flex items-center justify-center">
                        {i + 1}
                      </span>
                      <span className="leading-relaxed">{step}</span>
                    </li>
                  ))}
                </ol>
              </section>
            )}
            {program.notes && program.notes.length > 0 && (
              <section className="rounded-xl border border-gray-800 bg-gray-900/40 px-4 py-4 min-w-0" data-testid="program-notes">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2 mb-3">
                  <Info className="h-4 w-4 text-[#FFB300]" /> ข้อควรรู้
                </h2>
                <ul className="list-disc pl-4 space-y-2 text-xs text-gray-300 leading-relaxed">
                  {program.notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default ProgramDetail;
