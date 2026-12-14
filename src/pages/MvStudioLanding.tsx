import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import PublicHeader from '@/components/PublicHeader';
import { Button } from '@/components/ui/button';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { getProgram } from '@/components/programs/programsData';
import { MvStudioPurchaseProvider, useMvStudioPurchase } from '@/components/mvstudio/MvStudioPurchaseProvider';
import {
  COMPARE, DISCLAIMER, FAQ, FREE_PLAN, FULL_PLAN, GALLERY, HERO, MVS, PROOF, REQUIREMENTS, RUNNING_COSTS, STEPS, TRUST,
  YEARLY_PLAN,
} from '@/components/mvstudio/mvStudioContent';
import { track } from '@/lib/track';
import { ArrowLeft, Check, CheckCircle2, Clock, Crown, Download, Minus, Play, ShieldCheck, Upload, XCircle } from 'lucide-react';

// หน้าขาย MV Studio (/programs/mv-studio) — แทนแม่แบบ ProgramDetail สำหรับโปรแกรมนี้โปรแกรมเดียว
// สีในหน้า = ส้มของ MV Studio · ม่วงของ Triple School ใช้แค่การ์ดสมาชิกรายปี · เนื้อหาทั้งหมดอยู่ใน mvStudioContent.ts

const ORANGE_BTN = 'bg-[#ff9a1f] hover:bg-[#ffad4a] text-black font-semibold';
const DOWNLOAD_URL = getProgram('mv-studio')?.downloads[0]?.url || '';

const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });

function DownloadButton({ source, className = '' }: { source: string; className?: string }) {
  if (!DOWNLOAD_URL) {
    return (
      <Button disabled className={`${ORANGE_BTN} ${className}`}>
        <Download className="h-4 w-4 mr-2" /> ดาวน์โหลดฟรี · เร็ว ๆ นี้
      </Button>
    );
  }
  return (
    <Button asChild className={`${ORANGE_BTN} ${className}`}>
      <a href={DOWNLOAD_URL} onClick={() => track('mvs_download_click', { source })}>
        <Download className="h-4 w-4 mr-2" /> ดาวน์โหลดฟรี · ลองทำ MV แรก
      </a>
    </Button>
  );
}

/** ปุ่มซื้อที่รู้สถานะ — ใช้ได้ทุกจุดในหน้า เปิดกล่องซื้อกล่องเดียวกัน */
function BuyButton({ source, className = '' }: { source: string; className?: string }) {
  const { state, price, loggedIn, openBuy } = useMvStudioPurchase();
  if (state === 'owned' || state === 'approved') {
    return (
      <p className={`text-sm text-green-300 ${className}`}>
        <CheckCircle2 className="inline h-4 w-4 mr-1.5" />
        คุณมีตัวเต็มแล้ว — เปิด MV Studio แล้วกด “↻ ซื้อแล้ว? ตรวจสิทธิ์”
      </p>
    );
  }
  if (state === 'unavailable') {
    return <Button disabled variant="outline" className={className}>ตัวเต็มเปิดขายเร็ว ๆ นี้</Button>;
  }
  const label = state === 'loading' ? 'กำลังโหลด…'
    : state === 'pending' || state === 'rejected' ? 'ส่งสลิปใหม่'
    : `${loggedIn ? '' : 'เข้าสู่ระบบแล้ว'}ปลดล็อกตัวเต็ม ${price != null ? price.toLocaleString() + ' บาท' : ''}`;
  return (
    <Button disabled={state === 'loading'} onClick={() => openBuy(source)} className={`${ORANGE_BTN} ${className}`}>
      {state === 'pending' || state === 'rejected' ? <Upload className="h-4 w-4 mr-2" /> : <Crown className="h-4 w-4 mr-2" />}
      {label}
    </Button>
  );
}

function BuyStatusNote() {
  const { state, product } = useMvStudioPurchase();
  if (state === 'pending') {
    return (
      <p className="text-xs text-yellow-200/90"><Clock className="inline h-3.5 w-3.5 mr-1" />ส่งสลิปแล้ว รอตรวจสอบ — อนุมัติแล้วเปิด MV Studio กด ↻ ตรวจสิทธิ์</p>
    );
  }
  if (state === 'rejected') {
    return (
      <p className="text-xs text-red-300">
        <XCircle className="inline h-3.5 w-3.5 mr-1" />สลิปไม่ผ่าน{product?.enrollment?.rejection_reason ? `: ${product.enrollment.rejection_reason}` : ''} — ส่งใหม่ได้
      </p>
    );
  }
  return null;
}

function Section({ id, eyebrow, title, children, className = '' }: { id?: string; eyebrow?: string; title: string; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={`max-w-6xl mx-auto px-4 md:px-12 py-14 md:py-20 scroll-mt-20 ${className}`}>
      {eyebrow && <p className="text-[#ff9a1f] text-sm font-semibold mb-2">{eyebrow}</p>}
      <h2 className="text-2xl md:text-4xl font-bold text-white mb-8 leading-tight">{title}</h2>
      {children}
    </section>
  );
}

const Cell = ({ v }: { v: boolean | string }) =>
  v === true ? <Check className="h-5 w-5 text-[#ff9a1f] mx-auto" aria-label="มี" />
    : v === false ? <Minus className="h-5 w-5 text-gray-600 mx-auto" aria-label="ไม่มี" />
    : <span className="text-xs md:text-sm text-gray-300">{v}</span>;

function Landing() {
  const { price, state } = useMvStudioPurchase();
  const heroRef = useRef<HTMLElement>(null);
  const pricingRef = useRef<HTMLElement>(null);
  const [heroVisible, setHeroVisible] = useState(true);
  const [pricingVisible, setPricingVisible] = useState(false);

  useEffect(() => {
    window.scrollTo(0, 0);
    document.title = 'MV Studio — ทำมิวสิกวิดีโอด้วย AI | Triple School';
    track('mvs_view', {}, { event: 'ViewContent' });
  }, []);

  // แถบซื้อล่างจอ (มือถือ): โผล่เมื่อเลื่อนพ้น hero · ซ่อนเมื่อถึงส่วนราคา (มีปุ่มอยู่แล้ว)
  useEffect(() => {
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.target === heroRef.current) setHeroVisible(e.isIntersecting);
      if (e.target === pricingRef.current) setPricingVisible(e.isIntersecting);
    }), { threshold: 0.05 });
    if (heroRef.current) io.observe(heroRef.current);
    if (pricingRef.current) io.observe(pricingRef.current);
    return () => io.disconnect();
  }, []);

  const showSticky = !heroVisible && !pricingVisible && state !== 'owned' && state !== 'approved';

  return (
    <div className="min-h-screen bg-[#0b0b0b] text-foreground overflow-x-hidden [overflow-wrap:anywhere]">
      <PublicHeader />

      {/* HERO — ภาพปก (key art) เต็มจอ */}
      <section ref={heroRef} className="relative overflow-hidden">
        <img src={MVS.hero} alt="" width={1920} height={1080} fetchPriority="high"
          className="absolute inset-0 h-full w-full object-cover object-right" />
        <div className="absolute inset-0 bg-gradient-to-r from-black via-black/85 to-black/10" />
        <div className="absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-[#0b0b0b] to-transparent" />
        <div className="relative max-w-6xl mx-auto px-4 md:px-12 pt-6 pb-20 md:pb-28 min-h-[620px] md:min-h-[680px] flex flex-col">
          <Link to="/programs" className="inline-flex items-center gap-1.5 text-sm text-gray-400 hover:text-white w-fit">
            <ArrowLeft className="h-4 w-4" /> กลับไปหน้า Program
          </Link>
          <div className="my-auto max-w-xl pt-10">
            <div className="flex items-center gap-3 mb-5">
              <img src="/programs/mv-studio-mark.svg" alt="" className="h-12 w-12" />
              <span className="text-xl font-bold text-white">MV Studio</span>
            </div>
            <p className="text-[#ff9a1f] text-sm font-semibold mb-3">{HERO.eyebrow}</p>
            <h1 className="text-4xl md:text-6xl font-extrabold text-white leading-[1.1] mb-5">
              {HERO.title}<br /><span className="text-[#ff9a1f]">{HERO.titleAccent}</span>
            </h1>
            <p className="text-gray-200 text-base md:text-lg leading-relaxed mb-7">{HERO.sub}</p>
            <div className="flex flex-col sm:flex-row gap-3 mb-5">
              <DownloadButton source="hero" className="h-12 px-6 text-base" />
              <Button variant="outline" onClick={() => scrollTo('compare')}
                className="h-12 px-6 text-base border-white/30 bg-black/30 text-white hover:bg-white/10">
                ตัวฟรี vs ตัวเต็ม{price != null ? ` · ${price.toLocaleString()} บาท` : ''}
              </Button>
            </div>
            <p className="text-xs text-gray-400">{HERO.facts.join(' · ')}</p>
          </div>
        </div>
      </section>

      {/* PROOF STRIP */}
      <div className="max-w-6xl mx-auto px-4 md:px-12 grid grid-cols-2 md:grid-cols-4 gap-4 -mt-6 relative">
        {PROOF.map((p) => (
          <div key={p.k} className="min-w-0 rounded-xl border border-white/10 bg-white/[0.03] p-4">
            <p className="text-white font-semibold">{p.k}</p>
            <p className="text-gray-400 text-xs mt-1 break-words">{p.v}</p>
          </div>
        ))}
      </div>

      {/* DEMO */}
      <Section eyebrow="ผลงานจริง" title="ดู MV ที่ทำด้วยชุดเครื่องมือของ MV Studio">
        <div className="rounded-2xl overflow-hidden border border-white/10 bg-black aspect-video">
          <video controls preload="none" playsInline poster={MVS.demoPoster} className="h-full w-full"
            onPlay={() => track('mvs_demo_play')}>
            <source src={MVS.demoVideo} type="video/mp4" />
          </video>
        </div>
        <p className="text-xs text-gray-500 mt-3">
          เพลง นักแสดง ฉาก และวิดีโอสร้างด้วย AI ทั้งหมด ไม่มีการถ่ายทำจริง · ทำด้วยฟีเจอร์ตัวเต็ม ที่ความละเอียด 480P แล้วเกรดสี
        </p>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mt-8">
          {GALLERY.map((g, i) => (
            <img key={g.src} src={g.src} alt={g.alt} loading="lazy" width={640} height={360}
              className={`w-full rounded-xl border border-white/10 object-cover aspect-video ${i === 0 ? 'md:col-span-2 md:row-span-2 md:aspect-auto md:h-full' : ''}`} />
          ))}
        </div>
        <p className="text-xs text-gray-500 mt-3">ทุกเฟรมจากเพลงเดียว ไม่มีการถ่ายจริง</p>
      </Section>

      {/* HOW IT WORKS */}
      <Section eyebrow="ทำงานยังไง" title="จากเพลงหนึ่งเพลง สู่ MV ทั้งเรื่อง ใน 3 ขั้น">
        <div className="space-y-12">
          {STEPS.map((s, i) => (
            <div key={s.title} className={`grid md:grid-cols-5 gap-6 items-center ${i % 2 ? 'md:[&>*:first-child]:order-2' : ''}`}>
              <img src={s.img} alt={s.title} loading="lazy" width={1440} height={900}
                className="md:col-span-3 w-full rounded-xl border border-white/10 shadow-2xl shadow-black/60" />
              <div className="md:col-span-2">
                <span className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-[#ff9a1f] text-black font-bold mb-3">{i + 1}</span>
                <h3 className="text-xl md:text-2xl font-bold text-white mb-2">{s.title}</h3>
                <p className="text-gray-300 leading-relaxed">{s.text}</p>
              </div>
            </div>
          ))}
        </div>
      </Section>

      {/* COMPARE — ตัวฟรี vs ตัวเต็ม */}
      <Section id="compare" eyebrow="เลือกให้ตรงกับงาน" title="ตัวฟรี vs ตัวเต็ม ต่างกันยังไง">
        <div className="overflow-hidden rounded-2xl border border-white/10">
          <table className="w-full text-left">
            <thead>
              <tr className="bg-white/[0.04]">
                <th className="p-3 md:p-4 text-sm font-semibold text-gray-300">ฟีเจอร์</th>
                <th className="p-3 md:p-4 text-sm font-semibold text-gray-300 text-center w-[26%]">ตัวฟรี</th>
                <th className="p-3 md:p-4 text-sm font-semibold text-[#ff9a1f] text-center w-[30%] bg-[#ff9a1f]/[0.07]">ตัวเต็ม</th>
              </tr>
            </thead>
            <tbody>
              {COMPARE.map((r) => (
                <tr key={r.label} className="border-t border-white/5">
                  <td className="p-3 md:p-4 text-sm text-gray-200">{r.label}</td>
                  <td className="p-3 md:p-4 text-center"><Cell v={r.free} /></td>
                  <td className="p-3 md:p-4 text-center bg-[#ff9a1f]/[0.07]"><Cell v={r.full} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-gray-500 mt-3">ตัวฟรีทำ MV ได้จบทั้งเพลง · ตัวเต็มเพิ่มงานกล้อง การตัดต่อ และการใช้เพลงของคุณเอง</p>
      </Section>

      {/* PRICING */}
      <section id="pricing" ref={pricingRef} className="max-w-6xl mx-auto px-4 md:px-12 py-14 md:py-20 scroll-mt-20">
        <p className="text-[#ff9a1f] text-sm font-semibold mb-2">ราคา</p>
        <h2 className="text-2xl md:text-4xl font-bold text-white mb-8">ลองฟรีก่อน แล้วค่อยปลดล็อก</h2>
        <div className="grid md:grid-cols-3 gap-5 items-stretch">
          <div className="rounded-2xl border border-white/10 bg-white/[0.02] p-6 flex flex-col">
            <p className="text-gray-300 font-semibold">ตัวฟรี</p>
            <p className="text-4xl font-extrabold text-white my-3">0 <span className="text-base font-normal text-gray-400">บาท</span></p>
            <ul className="space-y-2 text-sm text-gray-300 mb-6 flex-1">
              {FREE_PLAN.map((f) => <li key={f} className="flex gap-2"><Check className="h-4 w-4 text-gray-400 mt-0.5 shrink-0" />{f}</li>)}
            </ul>
            <DownloadButton source="pricing_free" className="w-full" />
          </div>

          <div className="relative rounded-2xl border-2 border-[#ff9a1f] bg-[#ff9a1f]/[0.06] p-6 flex flex-col md:-my-3 shadow-[0_0_60px_-15px_rgba(255,154,31,0.45)]">
            <span className="absolute -top-3 left-6 rounded-full bg-[#ff9a1f] px-3 py-0.5 text-xs font-bold text-black">แนะนำ</span>
            <p className="text-[#ff9a1f] font-semibold">ตัวเต็ม</p>
            <p className="text-4xl font-extrabold text-white my-3">
              {price != null ? price.toLocaleString() : '—'} <span className="text-base font-normal text-gray-300">บาท · จ่ายครั้งเดียว</span>
            </p>
            <ul className="space-y-2 text-sm text-gray-200 mb-6 flex-1">
              {FULL_PLAN.map((f) => <li key={f} className="flex gap-2"><Check className="h-4 w-4 text-[#ff9a1f] mt-0.5 shrink-0" />{f}</li>)}
            </ul>
            <BuyButton source="pricing" className="w-full" />
            <div className="mt-2"><BuyStatusNote /></div>
          </div>

          <div className="rounded-2xl border border-purple-500/40 bg-purple-500/[0.06] p-6 flex flex-col">
            <p className="text-purple-300 font-semibold">สมาชิกรายปี Triple School</p>
            <p className="text-2xl font-extrabold text-white my-3">ได้ตัวเต็มฟรี</p>
            <ul className="space-y-2 text-sm text-gray-300 mb-6 flex-1">
              {YEARLY_PLAN.map((f) => <li key={f} className="flex gap-2"><Check className="h-4 w-4 text-purple-300 mt-0.5 shrink-0" />{f}</li>)}
            </ul>
            <Button asChild variant="outline" className="w-full border-purple-400/50 text-purple-200 hover:bg-purple-500/10">
              <Link to="/pricing" onClick={() => track('mvs_yearly_click')}>ดูแพ็กเกจสมาชิกรายปี</Link>
            </Button>
          </div>
        </div>

        {/* ค่าใช้จ่ายที่จ่ายเอง + ความน่าเชื่อถือ — วางติดราคา ห้ามซ่อน */}
        <div className="grid md:grid-cols-2 gap-5 mt-8">
          <div className="rounded-xl border border-white/10 bg-white/[0.02] p-5">
            <p className="text-white font-semibold mb-2">นอกจากค่าโปรแกรม คุณจ่ายเอง</p>
            <ul className="space-y-1.5 text-sm text-gray-300 list-disc pl-5">
              {RUNNING_COSTS.map((c) => <li key={c}>{c}</li>)}
            </ul>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/[0.02] p-5">
            <p className="text-white font-semibold mb-2"><ShieldCheck className="inline h-4 w-4 mr-1.5 text-[#ff9a1f]" />ซื้ออย่างสบายใจ</p>
            <ul className="space-y-1.5 text-sm text-gray-300">
              {TRUST.map((t) => <li key={t} className="flex gap-2"><Check className="h-4 w-4 text-[#ff9a1f] mt-0.5 shrink-0" />{t}</li>)}
            </ul>
          </div>
        </div>
      </section>

      {/* REQUIREMENTS + FAQ */}
      <Section eyebrow="ก่อนเริ่ม" title="ต้องมีอะไรบ้าง">
        <ul className="grid md:grid-cols-2 gap-3 mb-14">
          {REQUIREMENTS.map((r) => (
            <li key={r} className="flex gap-2.5 rounded-xl border border-white/10 bg-white/[0.02] p-4 text-sm text-gray-200">
              <CheckCircle2 className="h-4 w-4 text-[#ff9a1f] mt-0.5 shrink-0" />{r}
            </li>
          ))}
        </ul>
        <h2 className="text-2xl md:text-3xl font-bold text-white mb-6">คำถามที่พบบ่อย</h2>
        <Accordion type="single" collapsible className="rounded-2xl border border-white/10 px-4 md:px-6">
          {FAQ.map((f, i) => (
            <AccordionItem key={f.q} value={`q${i}`} className="border-white/10">
              <AccordionTrigger className="text-left text-white hover:no-underline">{f.q}</AccordionTrigger>
              <AccordionContent className="text-gray-300 leading-relaxed">{f.a}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </Section>

      {/* FINAL CTA */}
      <section className="relative overflow-hidden">
        <img src={MVS.finalBg} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
        <div className="absolute inset-0 bg-black/75" />
        <div className="relative max-w-3xl mx-auto px-4 py-20 text-center">
          <h2 className="text-3xl md:text-5xl font-extrabold text-white mb-4">เพลงของคุณ ควรมี MV</h2>
          <p className="text-gray-300 mb-8">เริ่มจากตัวฟรีวันนี้ ถูกใจแล้วค่อยปลดล็อกตัวเต็ม</p>
          <div className="flex flex-col sm:flex-row gap-3 justify-center items-center">
            <DownloadButton source="final" className="h-12 px-6" />
            <BuyButton source="final" className="h-12 px-6" />
          </div>
        </div>
      </section>

      <p className="max-w-6xl mx-auto px-4 md:px-12 py-8 text-[11px] text-gray-600 leading-relaxed pb-28 md:pb-8">{DISCLAIMER}</p>

      {/* STICKY BUY BAR — มือถือ */}
      <div className={`md:hidden fixed inset-x-0 bottom-0 z-40 border-t border-white/10 bg-black/85 backdrop-blur px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] transition-transform ${showSticky ? 'translate-y-0' : 'translate-y-full'}`}>
        <div className="flex items-center gap-3">
          <img src="/programs/mv-studio-mark.svg" alt="" className="h-9 w-9" />
          <div className="flex-1 min-w-0">
            <p className="text-white text-sm font-semibold leading-tight">MV Studio ตัวเต็ม</p>
            <p className="text-gray-400 text-xs">{price != null ? `${price.toLocaleString()} บาท · จ่ายครั้งเดียว` : 'ลองตัวฟรีได้เลย'}</p>
          </div>
          <Button size="sm" onClick={() => scrollTo('pricing')} className={ORANGE_BTN}><Play className="h-3.5 w-3.5 mr-1" />ดูราคา</Button>
        </div>
      </div>
    </div>
  );
}

const MvStudioLanding = () => (
  <MvStudioPurchaseProvider>
    <Landing />
  </MvStudioPurchaseProvider>
);

export default MvStudioLanding;
