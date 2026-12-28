import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import PublicHeader from '@/components/PublicHeader';
import YearlySubscriptionCard from '@/components/programs/YearlySubscriptionCard';
import { Button } from '@/components/ui/button';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { api } from '@/lib/api';
import { VAT_RATE } from '@/lib/pricing';
import { toast } from 'sonner';
import { MvStudioPurchaseProvider, useMvStudioPurchase } from '@/components/mvstudio/MvStudioPurchaseProvider';
import {
  DEMO_CAPTION, DISCLAIMER, FAQ, FINAL, FULL_PLAN, GALLERY, HERO, INCLUDED, MVS, OLD_WAYS, OLD_WAYS_SOURCE,
  KPOP_CAPTION, TUTORIALS, PROBLEMS, PROBLEMS_TITLE, REQUIREMENTS, RUNNING_COSTS, SOLUTION_HEAD, SOLUTION_NOTE, SOLUTIONS, STEPS,
} from '@/components/mvstudio/mvStudioContent';
import { track } from '@/lib/track';
import { ArrowLeft, Check, CheckCircle2, Clock, Crown, Download, Play, Upload, X, XCircle } from 'lucide-react';

// หน้าขาย MV Studio (/programs/mv-studio) — ปัญหา → ขยี้ → ทางแก้ → พิสูจน์ → ราคา
// สีในหน้า = ส้มของ MV Studio · รายปีใช้การ์ดแพ็กเกจ Triple School

// ปุ่มยาวต้องตัดบรรทัดได้ ไม่ล้นกรอบ (Button ค่าเริ่มต้นเป็น whitespace-nowrap + h-10)
const ORANGE_BTN = 'bg-[#ff9a1f] hover:bg-[#ffad4a] text-black font-semibold whitespace-normal h-auto min-h-11 py-2.5 text-center';

const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });

/** เฉพาะบัญชีที่มีสิทธิ์ — server ตรวจอีกครั้งแล้วส่งลิงก์ไฟล์อายุสั้นมาให้ */
function DownloadButton({ source, className = '' }: { source: string; className?: string }) {
  const { product } = useMvStudioPurchase();
  const [busy, setBusy] = useState(false);
  const isReady = !!product?.downloadReady;

  const download = async () => {
    setBusy(true);
    try {
      const { url } = await api.getMvStudioDownload();
      track('mvs_download_click', { source });
      window.location.assign(url);
    } catch (error) {
      toast.error(error instanceof Error && error.message ? error.message : 'ดาวน์โหลดไม่สำเร็จ ลองใหม่อีกครั้ง');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Button disabled={busy || !isReady} onClick={download} className={`${ORANGE_BTN} ${className}`}>
      <Download className="h-4 w-4 mr-2 shrink-0" />
      {!isReady ? 'มีสิทธิ์แล้ว · รอไฟล์ติดตั้ง 2.0' : busy ? 'กำลังเตรียมไฟล์…' : 'ดาวน์โหลด 2.0 (Windows / Mac)'}
    </Button>
  );
}

const GOLD_BTN = 'min-h-12 h-auto whitespace-normal bg-gradient-to-r from-[#ffda50] to-[#ff9a1f] text-black font-extrabold hover:brightness-110';

function BuyButton({ source, className = '' }: { source: string; className?: string }) {
  const { state, price, openBuy } = useMvStudioPurchase();
  if (state === 'owned' || state === 'approved') {
    return (
      <div className="min-w-0">
        <DownloadButton source={source} className={`w-full ${className}`} />
        <p className="mt-2 text-xs text-green-300">
          <CheckCircle2 className="inline h-3.5 w-3.5 mr-1" />มีสิทธิ์แล้ว · เข้าสู่ระบบในโปรแกรมด้วยบัญชีนี้
        </p>
      </div>
    );
  }
  if (state === 'pending') return <Button disabled variant="outline" className={className}><Clock className="mr-2 h-4 w-4" />กำลังตรวจสอบสลิป</Button>;
  if (state === 'unavailable') return <Button disabled variant="outline" className={className}>เปิดขายเร็ว ๆ นี้</Button>;
  const resend = state === 'rejected';
  return (
    <Button variant="outline" disabled={state === 'loading'} onClick={() => openBuy(source)}
      className={`min-h-12 h-auto whitespace-normal border-white/30 bg-black/30 text-white hover:bg-white/10 hover:text-white ${className}`}>
      {resend && <Upload className="h-4 w-4 mr-2 shrink-0" />}
      {state === 'loading' ? 'กำลังตรวจสอบสิทธิ์…' : resend ? 'ส่งสลิปใหม่' : `ซื้อขาด${price != null ? ` ${price.toLocaleString()} บาท` : ''}`}
    </Button>
  );
}

function BuyStatusNote() {
  const { state, product } = useMvStudioPurchase();
  if (state === 'pending') return <p className="text-xs text-yellow-200/90"><Clock className="inline h-3.5 w-3.5 mr-1" />ส่งสลิปแล้ว รอตรวจสอบ</p>;
  if (state === 'rejected') {
    return (
      <p className="text-xs text-red-300">
        <XCircle className="inline h-3.5 w-3.5 mr-1" />สลิปไม่ผ่าน{product?.enrollment?.rejection_reason ? `: ${product.enrollment.rejection_reason}` : ''}
      </p>
    );
  }
  return null;
}

/** หัวข้อใหญ่ภาษาไทย: ตัดบรรทัดได้แค่ตรงช่องว่าง (กัน "ทั้ง/เรื่อง" หลุดคนละบรรทัดบนมือถือ) */
const Words = ({ text }: { text: string }) => (
  <>{text.split(' ').map((w, i) => <span key={i} className="inline-block whitespace-nowrap">{w}{' '}</span>)}</>
);

function Section({ id, eyebrow, title, children, className = '' }: { id?: string; eyebrow?: string; title: string; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={`max-w-6xl mx-auto px-4 py-9 md:py-12 scroll-mt-20 ${className}`}>
      {eyebrow && <p className="text-[#ff9a1f] text-sm font-semibold mb-2">{eyebrow}</p>}
      <h2 className="text-2xl md:text-4xl font-bold text-white mb-8 leading-tight">{title}</h2>
      {children}
    </section>
  );
}

/** MV ตัวอย่าง: ใครก็ดูได้ ไม่ต้องเข้าสู่ระบบ */
const DemoButton = ({ className = '' }: { className?: string }) => (
  <Button variant="outline" onClick={() => scrollTo('demo')}
    className={`min-h-11 h-auto px-6 text-base border-white/30 bg-black/30 text-white hover:bg-white/10 ${className}`}>
    <Play className="h-4 w-4 mr-2 shrink-0" />ดู MV ตัวอย่าง
  </Button>
);

function Landing() {
  const { price, state, loggedIn } = useMvStudioPurchase();
  const { pathname, hash } = useLocation();
  const hasAccess = state === 'owned' || state === 'approved';
  const heroRef = useRef<HTMLElement>(null);
  const pricingRef = useRef<HTMLElement>(null);
  const [heroVisible, setHeroVisible] = useState(true);
  const [pricingVisible, setPricingVisible] = useState(false);

  useEffect(() => {
    window.scrollTo(0, 0);
    document.title = 'MV Studio 2.0 — ทำ MV และทีเซอร์ด้วย AI | Triple School';
    track('mvs_view', {}, { event: 'ViewContent' });
  }, []);

  useEffect(() => {
    if (hash === '#upgrade') scrollTo('upgrade');
  }, [hash]);

  // แถบซื้อล่างจอ (มือถือ): โผล่เมื่อเลื่อนพ้น hero · ซ่อนเมื่อถึงส่วนราคา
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
    <div className="dark-stage min-h-screen bg-[#0b0b0b] text-foreground overflow-x-clip">
      <PublicHeader />

      {/* HERO — 2 คอลัมน์ในกรอบเดียวกับหัวเว็บ: ข้อความซ้าย ภาพขวา */}
      <section ref={heroRef} className="relative overflow-hidden">
        <img src={MVS.hero} alt="" aria-hidden width={1920} height={1080}
          className="absolute inset-0 h-full w-full object-cover opacity-25 blur-2xl scale-110" />
        <div className="absolute inset-0 bg-gradient-to-b from-black/60 via-[#0b0b0b]/70 to-[#0b0b0b]" />
        <div className="relative max-w-6xl mx-auto px-4 pt-5 pb-10 md:pb-14">
          <Link to="/programs" className="inline-flex items-center gap-1.5 text-sm text-gray-400 hover:text-white w-fit">
            <ArrowLeft className="h-4 w-4" /> กลับไปหน้า Program
          </Link>
          <div className="grid lg:grid-cols-[1.05fr_1fr] gap-8 lg:gap-10 items-center pt-6 md:pt-8">
            <div className="min-w-0">
              <div className="flex items-center gap-3 mb-4">
                <img src="/programs/mv-studio-mark.svg" alt="" className="h-10 w-10" />
                <span className="text-lg font-bold text-white">MV Studio 2.0</span>
              </div>
              <h1 className="text-[32px] md:text-[46px] font-extrabold text-white leading-[1.15] mb-4">
                <span className="block"><Words text={HERO.title} /></span>
                <span className="block text-[#ff9a1f]"><Words text={HERO.titleAccent} /></span>
              </h1>
              <p className="text-gray-200 text-base md:text-lg leading-relaxed mb-5"><Words text={HERO.sub} /></p>
              <div className="flex flex-col sm:flex-row sm:flex-wrap gap-3 mb-4">
                {!hasAccess && <Button onClick={() => scrollTo('pricing')} className={GOLD_BTN}><Crown className="mr-2 h-4 w-4" />รายปี ใช้ได้ทุกโปรแกรม</Button>}
                <BuyButton source="hero" />
              </div>
              <div className="mb-3 empty:hidden"><BuyStatusNote /></div>
              <p className="text-xs text-gray-400">{HERO.facts.join(' · ')}</p>
              <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 text-sm">
                <a href="#demo" className="text-amber-300 underline underline-offset-4">ดู MV ตัวอย่าง</a>
                <a href="#upgrade" className="text-amber-300 underline underline-offset-4">อัปเกรดจาก 1.x</a>
              </div>
            </div>
            <img src={MVS.hero} alt="ตัวอย่างภาพจาก MV ที่ทำด้วย MV Studio" width={1920} height={1080} fetchPriority="high"
              className="w-full aspect-video object-cover object-right rounded-2xl border border-white/10 shadow-[0_0_60px_-10px_rgba(255,154,31,0.45)]" />
          </div>
        </div>
      </section>

      <Section eyebrow="ใหม่ใน 2.0" title="ตัดทีเซอร์จาก MV ที่ทำเสร็จแล้ว">
        <div className="grid gap-4 sm:grid-cols-3">
          {[
            ['เลือกความยาว 5–30 วินาที', 'เปิด MV ที่เสร็จแล้ว กดตัดทีเซอร์ แล้วเลือกความยาวที่ต้องการ'],
            ['คัดหลายช็อตให้โดยอัตโนมัติ', 'ปรับช่วงเพลงและล็อกช็อตที่ชอบไว้ได้ก่อนส่งออก'],
            ['เลือกภาษาไตเติล', 'ใช้ชื่อภาษาไทย อังกฤษ ทั้งสองภาษา หรือใส่ข้อความเอง'],
          ].map(([title, detail]) => (
            <div key={title} className="rounded-xl border border-white/15 bg-white/[0.035] p-5">
              <h3 className="mb-2 text-lg font-bold text-white">{title}</h3>
              <p className="text-sm leading-relaxed text-gray-300">{detail}</p>
            </div>
          ))}
        </div>
      </Section>

      {/* ปัญหา — ทำเองแล้วดูสมัครเล่น (หัวใหญ่ สั้น บรรทัดเดียว) */}
      <Section eyebrow="ถ้าเคยลองทำเอง น่าจะเจอแบบนี้" title={PROBLEMS_TITLE}>
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          {PROBLEMS.map((p) => (
            <div key={p.title} className="min-w-0 rounded-2xl border border-red-500/25 bg-red-500/[0.05] p-4 md:p-5 last:col-span-2 lg:last:col-span-1">
              <X className="h-7 w-7 text-red-400 mb-3" />
              <p className="text-white font-extrabold text-lg md:text-xl leading-snug mb-2"><Words text={p.title} /></p>
              <p className="text-gray-400 text-sm">{p.text}</p>
            </div>
          ))}
        </div>
        {/* ขยี้ — แถบเดียว จบที่คำตอบสีส้ม */}
        <div className="grid md:grid-cols-3 mt-8 rounded-2xl border border-white/10 overflow-hidden">
          {OLD_WAYS.map((o) => (
            <div key={o.label}
              className={`min-w-0 p-5 border-white/10 border-b md:border-b-0 md:border-r last:border-0 ${o.answer ? 'bg-[#ff9a1f] text-black' : 'bg-white/[0.02]'}`}>
              <p className={`text-sm ${o.answer ? 'font-bold' : 'text-gray-400'}`}>{o.label}</p>
              <p className={`text-2xl font-extrabold my-1 ${o.answer ? '' : 'text-white'}`}>{o.value}</p>
              <p className={`text-sm ${o.answer ? 'font-semibold' : 'text-gray-400'}`}>{o.note}</p>
            </div>
          ))}
        </div>
        <p className="text-[11px] text-gray-500 mt-2">{OLD_WAYS_SOURCE}</p>
      </Section>

      {/* ทางแก้ — ผู้กำกับ AI ของคุณ: 4 ขั้นต่อกัน */}
      <Section eyebrow={SOLUTION_HEAD.eyebrow} title={SOLUTION_HEAD.title}>
        <ol className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {SOLUTIONS.map((s, i) => (
            <li key={s.title} className="relative min-w-0 rounded-2xl border border-[#ff9a1f]/30 bg-[#ff9a1f]/[0.05] p-5">
              <span className="mb-3 inline-flex h-8 w-8 items-center justify-center rounded-full bg-[#ff9a1f] text-black font-bold">{i + 1}</span>
              <p className="text-white font-bold text-lg leading-snug mb-1"><Words text={s.title} /></p>
              <p className="text-gray-300 text-sm"><Words text={s.text} /></p>
            </li>
          ))}
        </ol>
        <p className="text-sm text-gray-300 mt-5"><CheckCircle2 className="inline h-4 w-4 mr-1.5 text-[#ff9a1f]" />{SOLUTION_NOTE}</p>
      </Section>

      {/* พิสูจน์ — MV จริง + เฟรม */}
      <Section id="demo" eyebrow="ผลงานจริง" title="ดูของจริงก่อนตัดสินใจ">
        <div className="grid md:grid-cols-2 gap-5">
          <div className="min-w-0">
            <div className="relative rounded-2xl overflow-hidden border border-[#ff9a1f]/50 bg-black aspect-video">
              <span className="absolute left-3 top-3 z-10 rounded-full bg-red-600 px-2 py-0.5 text-xs font-bold text-white">ใหม่ · MV เกาหลี</span>
              <video controls preload="none" playsInline poster={MVS.kpopPoster} className="h-full w-full" onPlay={() => track('mvs_kpop_play')}>
                <source src={MVS.kpopVideo} type="video/mp4" />
              </video>
            </div>
            <p className="text-xs text-gray-400 mt-3">{KPOP_CAPTION}</p>
          </div>
          <div className="min-w-0">
            <div className="rounded-2xl overflow-hidden border border-white/10 bg-black aspect-video">
              <video controls preload="none" playsInline poster={MVS.demoPoster} className="h-full w-full" onPlay={() => track('mvs_demo_play')}>
                <source src={MVS.demoVideo} type="video/mp4" />
              </video>
            </div>
            <p className="text-xs text-gray-500 mt-3">{DEMO_CAPTION}</p>
          </div>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mt-8">
          {GALLERY.map((g, i) => (
            <img key={g.src} src={g.src} alt={g.alt} loading="lazy" width={640} height={360}
              className={`w-full rounded-xl border border-white/10 object-cover aspect-video ${i === 0 ? 'md:col-span-2 md:row-span-2 md:aspect-auto md:h-full' : ''}`} />
          ))}
        </div>
      </Section>

      {/* คลิปสอนใช้ (YouTube) — โหลดเมื่อเลื่อนถึง */}
      <Section eyebrow="ตัวอย่างการใช้งาน" title="ดูวิธีใช้ทีละขั้น">
        <div className="grid md:grid-cols-2 gap-5">
          {TUTORIALS.map((v) => (
            <div key={v.id} className="min-w-0">
              <div className="rounded-2xl overflow-hidden border border-white/10 bg-black aspect-video">
                <iframe
                  src={`https://www.youtube-nocookie.com/embed/${v.id}?rel=0`}
                  title={v.title}
                  loading="lazy"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                  className="h-full w-full"
                />
              </div>
              <p className="text-sm text-white font-semibold mt-3">{v.title}</p>
            </div>
          ))}
        </div>
      </Section>

      {/* ทำงานยังไง */}
      <Section eyebrow="ใช้งานง่าย" title="3 ช่วงหลัก จากเพลงถึง MV">
        <div className="grid md:grid-cols-3 gap-6">
          {STEPS.map((s, i) => (
            <div key={s.title} className="min-w-0">
              <img src={s.img} alt={s.title} loading="lazy" width={1440} height={900}
                className="w-full rounded-xl border border-white/10 shadow-2xl shadow-black/60 mb-4" />
              <p className="text-white font-bold text-lg flex items-center gap-2">
                <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#ff9a1f] text-black text-sm">{i + 1}</span>
                {s.title}
              </p>
              <p className="text-gray-400 text-sm mt-1 pl-9">{s.text}</p>
            </div>
          ))}
        </div>
      </Section>

      {/* ได้ครบทุกอย่างในราคาเดียว */}
      <Section eyebrow="ราคาเดียว ได้ครบ" title="ทุกอย่างที่ได้ใน MV Studio">
        <ul className="grid sm:grid-cols-2 gap-x-8 divide-y divide-white/10 sm:divide-y-0 border-y border-white/10">
          {INCLUDED.map((r) => (
            <li key={r.label} className="flex min-w-0 gap-3 py-4 sm:border-b sm:border-white/10 sm:last:border-b-0">
              <Check className="mt-0.5 h-5 w-5 shrink-0 text-[#ff9a1f]" />
              <div className="min-w-0">
                <p className="font-bold text-white">{r.label}</p>
                <p className="text-sm text-gray-300">{r.text}</p>
              </div>
            </li>
          ))}
        </ul>
      </Section>

      {/* ราคา */}
      <section id="pricing" ref={pricingRef} className="max-w-6xl mx-auto px-4 py-9 md:py-12 scroll-mt-20">
        <p className="text-[#ffb827] text-sm font-semibold mb-2">แพ็กเกจ Triple School</p>
        <h2 className="text-2xl md:text-4xl font-bold text-white mb-10">เลือกวิธีใช้ MV Studio 2.0</h2>
        <div className="grid lg:grid-cols-[1.35fr_1fr] gap-6 items-stretch">
          <YearlySubscriptionCard showTotal onCheckoutClick={() => track('mvs_yearly_click', { source: 'pricing' })} />

          <div className="min-w-0 rounded-2xl border border-white/15 bg-white/[0.025] p-5 md:p-6 flex flex-col">
            <h3 className="text-xl font-bold text-white mt-3">MV Studio</h3>
            <p className="text-4xl font-extrabold text-white my-3">
              {price != null ? price.toLocaleString() : '—'} <span className="text-base font-normal text-gray-300">บาท · ซื้อขาด</span>
              {price != null && <span className="block text-sm font-normal text-gray-300 mt-1">
                ชำระครั้งเดียว · รวม VAT {VAT_RATE}% เป็น {(price + Math.round(price * VAT_RATE) / 100).toLocaleString('th-TH', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} บาท
              </span>}
            </p>
            <ul className="space-y-2 text-sm text-gray-200 mb-6 flex-1">
              {FULL_PLAN.map((f) => <li key={f} className="flex gap-2"><Check className="h-4 w-4 text-[#ff9a1f] mt-0.5 shrink-0" />{f}</li>)}
            </ul>
            <BuyButton source="pricing" className="w-full" />
            <div className="mt-2"><BuyStatusNote /></div>
          </div>
        </div>

        <div className="mt-8 space-y-5">
          <img
            src="/programs/mv-studio-costs-v2.png"
            alt="ทำ MV ต้องจ่ายอะไรบ้าง? ใช้ AI ที่มีอยู่ได้เลย Gemini, Claude หรือ ChatGPT เลือกใช้เพียงตัวเดียว ค่าสร้างวิดีโอเริ่มต้นเพียง 150 บาท ขึ้นอยู่กับจำนวนฉากและความยาว MV"
            width={1536}
            height={1024}
            loading="lazy"
            className="block h-auto w-full rounded-2xl"
          />
          <div className="min-w-0 rounded-xl border border-white/10 bg-white/[0.02] p-5">
            <p className="text-white font-semibold mb-2">นอกจากค่าโปรแกรม</p>
            <ul className="space-y-1.5 text-sm text-gray-300 list-disc pl-5">
              {RUNNING_COSTS.map((c) => <li key={c}>{c}</li>)}
            </ul>
          </div>
        </div>
      </section>

      <Section id="upgrade" title="อัปเกรดเป็น MV Studio 2.0">
        <p className="mb-3 max-w-2xl text-gray-300">ถ้าใช้รุ่น 1.x อยู่ คุณเปิดรุ่นที่ติดตั้งไว้ทำงานต่อได้ เมื่อพร้อมอัปเกรด ให้เข้าสู่ระบบ Triple School เพื่อตรวจสิทธิ์และรับตัวติดตั้ง 2.0</p>
        {hasAccess ? <DownloadButton source="upgrade" /> : !loggedIn ? (
          <Button asChild className={GOLD_BTN}><Link to={`/login?redirect=${encodeURIComponent(pathname + '#upgrade')}`}>เข้าสู่ระบบเพื่อตรวจสิทธิ์</Link></Button>
        ) : state === 'buy' || state === 'rejected' || state === 'pending' ? (
          <div className="rounded-xl border border-amber-400/30 bg-amber-400/10 p-5">
            <p className="mb-3 font-semibold text-white">{state === 'pending' ? 'กำลังตรวจสอบสลิป' : 'บัญชีนี้ยังไม่มีสิทธิ์ใช้รุ่น 2.0'}</p>
            <Button className={GOLD_BTN} onClick={() => scrollTo('pricing')}>ดูราคาและเลือกแพ็กเกจ</Button>
          </div>
        ) : <p className="text-gray-300">{state === 'loading' ? 'กำลังตรวจสอบสิทธิ์…' : 'โหลดข้อมูลสิทธิ์ไม่ได้ กรุณาลองใหม่'}</p>}
      </Section>

      {/* สิ่งที่ต้องมี + FAQ */}
      <Section eyebrow="ก่อนเริ่ม" title="ต้องมีอะไรบ้าง">
        <ul className="grid sm:grid-cols-2 gap-3 mb-14">
          {REQUIREMENTS.map((r) => (
            <li key={r} className="min-w-0 flex gap-2.5 rounded-xl border border-white/10 bg-white/[0.02] p-4 text-sm text-gray-200">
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

      {/* ปิดท้าย */}
      <section className="relative overflow-hidden">
        <img src={MVS.finalBg} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
        <div className="absolute inset-0 bg-black/75" />
        <div className="relative max-w-3xl mx-auto px-4 py-20 text-center">
          <h2 className="text-3xl md:text-5xl font-extrabold text-white mb-4">{FINAL.title}</h2>
          <p className="text-gray-300 mb-8">{FINAL.sub}</p>
          <div className="flex flex-col sm:flex-row gap-3 justify-center items-stretch sm:items-center max-w-md sm:max-w-none mx-auto">
            <BuyButton source="final" className="px-6" />
            <DemoButton />
          </div>
        </div>
      </section>

      <p className="max-w-6xl mx-auto px-4 py-8 text-[11px] text-gray-600 leading-relaxed pb-28 md:pb-8">{DISCLAIMER}</p>

      {/* แถบซื้อติดล่าง — มือถือ */}
      <div className={`md:hidden fixed inset-x-0 bottom-0 z-40 border-t border-white/10 bg-black/85 backdrop-blur px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] transition-transform ${showSticky ? 'translate-y-0' : 'translate-y-full'}`}>
        <div className="flex items-center gap-3">
          <img src="/programs/mv-studio-mark.svg" alt="" className="h-9 w-9" />
          <div className="flex-1 min-w-0">
            <p className="text-white text-sm font-semibold leading-tight">MV Studio</p>
            <p className="text-gray-400 text-xs">{price != null ? `ซื้อขาด ${price.toLocaleString()} บาท` : 'ซื้อครั้งเดียว'} · รายปีใช้ได้เลย</p>
          </div>
          <Button size="sm" onClick={() => scrollTo('pricing')} className={GOLD_BTN}>ดูแพ็กรายปี</Button>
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
