import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import PublicHeader from '@/components/PublicHeader';
import { Button } from '@/components/ui/button';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { api } from '@/lib/api';
import { toast } from 'sonner';
import { getProgram } from '@/components/programs/programsData';
import ProgramVideoSection from '@/components/programs/ProgramVideoSection';
import { MvStudioPurchaseProvider, useMvStudioPurchase } from '@/components/mvstudio/MvStudioPurchaseProvider';
import {
  CLICK_LINE, COVERS, EXAMPLES, FAQ, FINAL, FULL_PLAN, HERO, HIGHLIGHTS, STEPS, YEARLY_PLAN,
} from '@/components/programs/autoMotionPostContent';
import { track } from '@/lib/track';
import { useAuth } from '@/contexts/AuthContext';
import { VAT_RATE, perMonthOfYearly, yearlySavings } from '@/lib/pricing';
import { ArrowLeft, ArrowRight, Check, Clock, Crown, Download, Upload, XCircle } from 'lucide-react';

// Clone of MvStudioLanding with a paid-only Windows download.
const program = getProgram('vdo-eng-post')!;

// ปุ่มยาวต้องตัดบรรทัดได้ ไม่ล้นกรอบ (Button ค่าเริ่มต้นเป็น whitespace-nowrap + h-10)
const ORANGE_BTN = 'bg-[#ff9a1f] hover:bg-[#ffad4a] text-black font-semibold whitespace-normal h-auto min-h-11 py-2.5 text-center';
const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });

function DownloadButton({ source, className }: { source: string; className: string }) {
  const { product } = useMvStudioPurchase();
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true);
    try {
      const { url } = await api.getAutoMotionPostDownload();
      track('amp_download_click', { source });
      window.location.assign(url);
    } catch {
      toast.error('ดาวน์โหลดไม่สำเร็จ กรุณาตรวจสิทธิ์แล้วลองอีกครั้ง');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Button className={`${ORANGE_BTN} ${className}`} disabled={busy || !product?.downloadReady} onClick={download}>
      <Download className="h-4 w-4 mr-2 shrink-0" />
      {!product?.downloadReady ? 'มีสิทธิ์แล้ว · รอไฟล์ติดตั้ง' : busy ? 'กำลังเตรียมไฟล์…' : 'ดาวน์โหลดสำหรับ Windows'}
    </Button>
  );
}

/** ปุ่มซื้อที่รู้สถานะ — ทุกจุดในหน้าเปิดกล่องซื้อกล่องเดียวกัน (ยังไม่ล็อกอิน → ไปหน้าเข้าสู่ระบบก่อน) */
function BuyButton({ source, className = '' }: { source: string; className?: string }) {
  const style = `min-h-12 h-auto whitespace-normal border border-white/30 bg-white/5 text-white hover:bg-white/10 font-semibold ${className}`;
  const { state, price, product, openBuy } = useMvStudioPurchase();
  if (state === 'owned' || state === 'approved') {
    return <DownloadButton source={source} className={className} />;
  }
  if (state === 'unavailable' || (state === 'buy' && !product?.downloadReady)) {
    return <Button variant="outline" disabled className={style}>เปิดขายเร็ว ๆ นี้ · {price ?? 990} บาท</Button>;
  }
  const resend = state === 'pending' || state === 'rejected';
  return (
    <Button variant="outline" disabled={state === 'loading'} onClick={() => openBuy(source)} className={style}>
      {resend && <Upload className="h-4 w-4 mr-2 shrink-0" />}
      {resend ? 'ส่งสลิปใหม่' : `ซื้อขาด${price != null ? ` ${price.toLocaleString()} บาท` : ''}`}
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
  <>{text.split(' ').map((w, i) => <span key={i} className="inline-block max-w-full">{w}{' '}</span>)}</>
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

const YEARLY_BUTTON = 'min-h-12 h-auto whitespace-normal bg-gradient-to-r from-[#ffda50] via-[#ffbe24] to-[#ff9a1f] text-black font-extrabold shadow-[0_0_28px_-8px_rgba(255,179,0,0.55)] hover:brightness-110';
const yearlyCheckout = '/subscription/transfer-v2?plan=yearly';
const baht = (amount: number) => amount.toLocaleString('th-TH', { maximumFractionDigits: 2 });
const withVat = (amount: number) => (amount + Math.round(amount * VAT_RATE) / 100)
  .toLocaleString('th-TH', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function ExampleSchedule() {
  return (
    <Section eyebrow="ตัวอย่างแผนโพสต์สำหรับคนดูแลหลายเพจ" title="วางคิว 100 คลิปต่อวัน กระจายลง 100 เพจ">
      <div className="rounded-2xl border border-[#ff9a1f]/30 bg-[#ff9a1f]/[0.04] p-5 md:p-7">
        <p className="text-lg text-white font-semibold mb-5">เพจละ 1 คลิปต่อวัน เลือกเรื่องและเวลาให้ต่างกันได้ทุกเพจ</p>
        <div className="grid gap-5 md:grid-cols-3">
          {EXAMPLES.map(({ page, time, title }) => (
            <div key={page} className="border-l-2 border-[#ff9a1f] pl-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-amber-300"><Clock className="h-4 w-4" />{time} น. · เพจ{page}</p>
              <p className="mt-2 text-xl font-bold text-white">{title}</p>
            </div>
          ))}
        </div>
        <p className="mt-6 border-t border-white/10 pt-4 text-sm text-gray-300">ตั้งตารางครั้งเดียวให้วนทุกสัปดาห์ โปรแกรมจะทยอยทำคลิปตามคิว จำนวนที่ทำเสร็จจริงขึ้นอยู่กับความยาวคลิป ความเร็วเครื่อง และบริการ AI</p>
      </div>
    </Section>
  );
}

type Plan = Awaited<ReturnType<typeof api.getSubscriptionPlans>>['plans'][number];

function YearlyPrice() {
  // Only quote prices returned by the public subscription endpoint.
  const [plans, setPlans] = useState<Plan[]>([]);
  useEffect(() => {
    let sequence = 0;
    async function refresh() {
      if (document.hidden) return;
      const request = ++sequence;
      try {
        const { plans } = await api.getSubscriptionPlans();
        if (request === sequence) setPlans(plans.filter(p => p.is_active && Number.isFinite(p.subtotal) && p.subtotal > 0));
      } catch {
        if (request === sequence) setPlans([]);
      }
    }
    void refresh();
    document.addEventListener('visibilitychange', refresh);
    const timer = window.setInterval(refresh, 60_000);
    return () => {
      sequence++;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, []);

  const yearly = plans.find(p => p.slug === 'yearly');
  const monthly = plans.find(p => p.slug === 'monthly');
  if (!yearly) return <p className="mt-3 text-gray-300">ดูราคาล่าสุดที่หน้าสมัครรายปี</p>;
  const saving = monthly ? yearlySavings(monthly.subtotal, yearly.subtotal) : 0;
  return (
    <div className="mt-3">
      <p className="flex flex-wrap items-baseline gap-2">
        <span className="text-lg text-gray-400 line-through">฿{baht(perMonthOfYearly(yearly.subtotal * 2))}</span>
        <strong className="text-4xl font-extrabold text-[#ffbf36]">฿{baht(perMonthOfYearly(yearly.subtotal))}</strong>
        <span className="text-gray-300">/เดือน</span>
        <span className="rounded-md bg-red-500/20 px-2 py-1 text-sm font-medium text-red-400">-50%</span>
      </p>
      <p className="mt-1 text-sm text-gray-200">ชำระเป็นรายปี ฿{baht(yearly.subtotal)}</p>
      {saving > 0 && <p className="mt-1 text-sm text-green-400">ประหยัด ฿{baht(saving)} ต่อปี เทียบจ่ายรายเดือน</p>}
    </div>
  );
}

function Landing() {
  const { user } = useAuth();
  const { price, state } = useMvStudioPurchase();
  const shownPrice = price ?? 990;
  const hasYearly = user?.isYearlyMember;
  const showOffer = !hasYearly && state !== 'owned' && state !== 'approved';
  const yearlyLink = user ? yearlyCheckout : '/login?redirect=' + encodeURIComponent(yearlyCheckout);

  const heroRef = useRef<HTMLElement>(null);
  const pricingRef = useRef<HTMLElement>(null);
  const [heroVisible, setHeroVisible] = useState(true);
  const [pricingVisible, setPricingVisible] = useState(false);

  useEffect(() => {
    window.scrollTo(0, 0);
    document.title = 'Auto Motion Post — ปั้นเพจด้วยคลิปโมชั่นกราฟิก | Triple School';
    track('amp_view', {}, { event: 'ViewContent' });
  }, []);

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

  const showSticky = !heroVisible && !pricingVisible && showOffer;

  return (
    <div className="min-h-screen bg-[#0b0b0b] text-foreground overflow-x-hidden">
      <PublicHeader />

      {/* HERO — 2 คอลัมน์ในกรอบเดียวกับหัวเว็บ: ข้อความซ้าย ภาพขวา */}
      <section ref={heroRef} className="relative overflow-hidden">
        <img src={COVERS[1].src} alt="" aria-hidden width={1920} height={1080}
          className="absolute inset-0 h-full w-full object-cover opacity-25 blur-2xl scale-110" />
        <div className="absolute inset-0 bg-gradient-to-b from-black/60 via-[#0b0b0b]/70 to-[#0b0b0b]" />
        <div className="relative max-w-6xl mx-auto px-4 pt-5 pb-10 md:pb-14">
          <Link to="/programs" className="inline-flex items-center gap-1.5 text-sm text-gray-400 hover:text-white w-fit">
            <ArrowLeft className="h-4 w-4" /> กลับไปหน้า Program
          </Link>
          <div className="grid lg:grid-cols-[1.05fr_1fr] gap-8 lg:gap-10 items-center pt-6 md:pt-8">
            <div className="min-w-0">
              <div className="flex items-center gap-3 mb-4">
                <span aria-hidden className="grid h-10 w-10 place-items-center rounded-xl bg-[#ff9a1f] text-black font-extrabold">AM</span>
                <span className="text-lg font-bold text-white">Auto Motion Post</span>
              </div>
              <h1 className="text-[32px] md:text-[46px] font-extrabold text-white leading-[1.15] mb-4">
                <span className="block"><Words text={HERO.title} /></span>
                <span className="block text-[#ff9a1f]"><Words text={HERO.titleAccent} /></span>
              </h1>
              <p className="inline-block rounded-xl bg-white text-black font-extrabold text-xl md:text-3xl px-4 py-2 mb-5 -rotate-1 shadow-[0_0_30px_-5px_rgba(255,154,31,0.6)]">
                👆 <Words text={CLICK_LINE} />
              </p>
              <p className="text-gray-200 text-base md:text-lg leading-relaxed mb-5"><Words text={HERO.sub} /></p>
              <ul className="flex flex-wrap gap-2 mb-6">
                {HIGHLIGHTS.map((h) => (
                  <li key={h} className="inline-flex items-center gap-1.5 rounded-full border border-[#ff9a1f]/50 bg-[#ff9a1f]/10 px-3 py-1.5 text-sm font-semibold text-white">
                    <Check className="h-4 w-4 text-[#ff9a1f]" />{h}
                  </li>
                ))}
              </ul>
              <div className="flex flex-col sm:flex-row sm:flex-wrap gap-3 mb-4">
                {showOffer && (
                  <Button onClick={() => scrollTo('pricing')} className={`${YEARLY_BUTTON} px-6 text-base`}>
                    <Crown className="h-5 w-5 mr-2" />รายปี ใช้ทุกโปรแกรมแบบบุฟเฟต์
                  </Button>
                )}
                <BuyButton source="hero" className="px-6 text-base" />
              </div>
              <p className="text-sm text-gray-300">สมัครรายปี ใช้ได้ทุกโปรแกรม เรียนได้ทุกคอร์ส</p>
              <BuyStatusNote />
            </div>
            <div>
              <div id="motion-covers" className="grid grid-cols-3 gap-1.5 md:gap-2 rounded-2xl bg-[#100f18] shadow-[0_0_60px_-10px_rgba(255,154,31,0.25)] overflow-hidden">
                {COVERS.map(({ src, line1, line2 }) => (
                  <div key={src} className="relative aspect-[9/16] flex items-center justify-center">
                    <img src={src} alt="" width={360} height={640} fetchPriority="high" className="absolute inset-0 w-full h-full" />
                    <p className="relative w-full text-center py-2 bg-[#0b0b18] text-white font-bold text-[clamp(11px,3.2vw,20px)] lg:text-[clamp(14px,1.38vw,18px)] leading-snug">
                      {line1}<span className="block text-amber-300">{line2}</span>
                    </p>
                  </div>
                ))}
              </div>
              <p className="text-center text-xs text-gray-400 mt-3">ตัวอย่างไอเดียคลิปเล่าความรู้</p>
            </div>
          </div>
        </div>
      </section>

      <ExampleSchedule />

      <div className="max-w-4xl mx-auto px-4">
        <ProgramVideoSection program={program} hideWhenEmpty />
      </div>

      {/* ทำงานยังไง */}
      <Section eyebrow="ใช้งานง่าย" title="3 ขั้นตอน จากไอเดียถึงหน้าเพจ">
        <div className="grid md:grid-cols-3 gap-6">
          {STEPS.map((s, i) => (
            <div key={s.title} className="min-w-0">
              <img src={s.img} alt={s.title} loading="lazy" width={1320} height={900}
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

      <div className="max-w-6xl mx-auto px-4 pb-6">
        <div className="rounded-2xl bg-[#ff9a1f]/[0.07] border border-[#ff9a1f]/25 p-5 md:p-7">
          <h2 className="text-xl md:text-2xl font-bold text-[#ffae47]">ลงคลิปได้บ่อยขึ้น ประหยัดค่าเจนวิดีโอทุกตอน</h2>
          <p className="mt-2 text-gray-200">Auto Motion Post ทำภาพเคลื่อนไหวบนคอมของคุณ จึงไม่ต้องซื้อเครดิตเพื่อสร้างวิดีโอ AI ทีละฉาก แม้จะทำวันละหลายคลิป</p>
          <p className="mt-2 text-sm text-gray-400">เสียงพากย์ใช้เครดิต KIE ตามความยาวบท และใช้ Codex ตามแพ็กเกจของคุณ</p>
        </div>
      </div>

      {/* ราคา */}
      <section id="pricing" ref={pricingRef} className="max-w-6xl mx-auto px-4 py-9 md:py-12 scroll-mt-20">
        <p className="text-[#ffb827] text-sm font-semibold mb-2">แพ็กเกจ Triple School</p>
        <h2 className="text-2xl md:text-4xl font-bold text-white mb-10"><Words text="สมัครรายปีครั้งเดียว ใช้ได้ทุกโปรแกรมแบบบุฟเฟต์" /></h2>
        <div className="grid md:grid-cols-[1.35fr_1fr] gap-6 items-stretch">
          <div className="relative min-w-0 rounded-2xl border-2 border-[#ffbf36] bg-gradient-to-br from-[#35220f] to-[#17121b] p-5 md:p-7 flex flex-col shadow-[0_0_52px_-18px_rgba(255,170,10,0.45)]">
            <span className="absolute -top-4 left-5 inline-flex items-center gap-1.5 rounded-full bg-[#ffbf36] px-4 py-1 text-sm font-bold text-black"><Crown className="h-4 w-4" />{hasYearly ? 'แพ็กเกจของคุณ' : 'แนะนำสำหรับคนทำคอนเทนต์'}</span>
            <h3 className="text-xl font-bold text-white mt-3">สมาชิกรายปี</h3>
            <YearlyPrice />
            <ul className="my-5 space-y-3 text-white flex-1">
              {YEARLY_PLAN.map((benefit) => (
                <li className="flex items-start gap-2" key={benefit}><Check className="h-5 w-5 text-amber-300 mt-0.5 shrink-0" />{benefit}</li>
              ))}
            </ul>
            <Link to="/programs" className="mb-5 inline-flex items-center gap-1.5 self-start text-sm font-semibold text-amber-300 underline underline-offset-4 hover:text-amber-100">
              ดูโปรแกรมทั้งหมด <ArrowRight className="h-4 w-4" />
            </Link>
            <Button asChild className={`${YEARLY_BUTTON} w-full text-base`}>
              <Link to={hasYearly ? '/programs' : yearlyLink} onClick={() => track('amp_yearly_click', { source: 'pricing' })}>
                {hasYearly ? 'เปิดคลังโปรแกรมของฉัน' : 'สมัครรายปี ใช้ได้ทุกโปรแกรม'}<ArrowRight className="ml-2 w-4 h-4" />
              </Link>
            </Button>
          </div>
          <div className="min-w-0 rounded-2xl border border-white/15 bg-white/[0.025] p-5 md:p-7 flex flex-col">
            <h3 className="text-xl font-bold text-white mt-3">Auto Motion Post</h3>
            <p className="text-4xl font-extrabold text-white mt-3">{baht(shownPrice)} <span className="text-base font-normal text-gray-300">บาท · ซื้อขาด</span></p>
            <p className="text-sm text-gray-400 mt-1">รวม VAT {VAT_RATE}% เป็น {withVat(shownPrice)} บาท · สำหรับ Windows</p>
            <ul className="space-y-3 text-sm text-gray-200 my-6 flex-1">
              {FULL_PLAN.map((f) => <li key={f} className="flex gap-2"><Check className="h-4 w-4 text-[#ff9a1f] mt-0.5 shrink-0" />{f}</li>)}
            </ul>
            <BuyStatusNote />
            <BuyButton source="pricing" className="w-full mt-2" />
          </div>
        </div>
      </section>

      <section className="max-w-6xl mx-auto px-4 py-9 md:py-12">
        <h2 className="text-2xl md:text-3xl font-bold text-white mb-6">คำถามที่พบบ่อย</h2>
        <Accordion type="single" collapsible className="rounded-2xl border border-white/10 px-4 md:px-6">
          {FAQ.map((f, i) => (
            <AccordionItem key={f.q} value={`q${i}`} className="border-white/10">
              <AccordionTrigger className="text-left text-white hover:no-underline">{f.q}</AccordionTrigger>
              <AccordionContent className="text-gray-300 leading-relaxed">{f.a}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </section>

      {/* ปิดท้าย */}
      <section className="relative overflow-hidden">
        <img src={COVERS[0].src} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
        <div className="absolute inset-0 bg-black/80 backdrop-blur-xl" />
        <div className="relative max-w-3xl mx-auto px-4 py-20 text-center">
          <h2 className="text-3xl md:text-5xl font-extrabold text-white mb-4">{FINAL.title}</h2>
          <p className="text-gray-300 mb-8">{FINAL.sub}</p>
          <div className="flex flex-col sm:flex-row gap-3 justify-center items-stretch sm:items-center max-w-md sm:max-w-none mx-auto">
            {showOffer && <Button className={`${YEARLY_BUTTON} px-7 text-base`} onClick={() => scrollTo('pricing')}><Crown className="h-5 w-5 mr-2" />ดูสิทธิ์สมาชิกรายปี</Button>}
            <BuyButton source="final" className="px-6" />
          </div>
        </div>
      </section>

      <p className="max-w-6xl mx-auto px-4 py-8 text-[11px] text-gray-600 leading-relaxed pb-28 md:pb-8">จำนวนผู้ติดตามและรายได้ขึ้นอยู่กับเนื้อหา ผู้ชม และเงื่อนไขของแต่ละเพจ</p>

      {/* แถบซื้อติดล่าง — มือถือ */}
      <div className={`md:hidden fixed inset-x-0 bottom-0 z-40 border-t border-white/10 bg-black/85 backdrop-blur px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] transition-transform ${showSticky ? 'translate-y-0' : 'translate-y-full'}`}>
        <div className="flex items-center gap-3">
          <span aria-hidden className="grid h-9 w-9 place-items-center rounded-xl bg-[#ff9a1f] text-black font-extrabold">AM</span>
          <div className="flex-1 min-w-0">
            <p className="text-white text-sm font-semibold leading-tight">รายปีแบบบุฟเฟต์</p>
            <p className="text-gray-400 text-xs">ใช้ทุกโปรแกรมและเรียนทุกคอร์ส</p>
          </div>
          <Button size="sm" onClick={() => scrollTo('pricing')} className="bg-[#ff9a1f] hover:bg-[#ffad4a] text-black font-semibold">ดูแพ็กเกจ</Button>
        </div>
      </div>
    </div>
  );
}

const AutoMotionPostLanding = () => (
  <MvStudioPurchaseProvider program="vdo-eng-post">
    <Landing />
  </MvStudioPurchaseProvider>
);

export default AutoMotionPostLanding;
