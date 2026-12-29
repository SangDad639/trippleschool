import { useEffect, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowDown, ArrowLeft, CalendarClock, Sparkles } from 'lucide-react';
import PublicHeader from '@/components/PublicHeader';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import ComingSoon from '@/components/programs/ComingSoon';
import ProgramVideoSection from '@/components/programs/ProgramVideoSection';
import { ClipPreview, ClipStyles, DaySchedule, ProductRules } from '@/components/programs/ShopeeAffiliateAutoDemos';
import { AdminPreviewBar, HeroOffer, Offer } from '@/components/programs/ShopeeAffiliateAutoOffer';
import { MAX_CLIPS_PER_DAY, clipStyles, destinations, faq, notOnSaleFaq, requirements, trialModes } from '@/components/programs/shopeeAffiliateAutoContent';
import { getProgram } from '@/components/programs/programsData';
import { MvStudioPurchaseProvider } from '@/components/mvstudio/MvStudioPurchaseProvider';
import { track } from '@/lib/track';

const program = getProgram('shopee-affiliate-auto')!;
const wrap = 'mx-auto max-w-6xl px-5';

/** ตัดบรรทัดหัวข้อเฉพาะตรงช่องว่าง (กันคำไทยขาดกลางคำบนมือถือ) */
const Words = ({ text }: { text: string }) => <>{text.split(' ').map((word, index) => <span key={index} className="inline-block max-w-full">{word}{'\u00a0'}</span>)}</>;

interface SectionProps { id?: string; title: string; intro?: string; children: ReactNode; className?: string; split?: boolean }

/** split = หัวข้ออยู่ซ้าย เนื้อหาอยู่ขวา (จอกว้าง) */
function Section({ id, title, intro, children, className = '', split }: SectionProps) {
  return (
    <section id={id} className={`scroll-mt-20 py-10 md:py-14 ${className}`}>
      <div className={split ? `${wrap} md:grid md:grid-cols-[.8fr_1.2fr] md:gap-12` : wrap}>
        <h2 className="max-w-3xl text-balance text-3xl font-bold leading-snug tracking-tight text-white md:text-4xl md:leading-tight"><Words text={title} /></h2>
        {intro && <p className="mt-4 max-w-2xl text-pretty leading-relaxed text-[#d6c4b0] md:text-lg">{intro}</p>}
        <div className={split ? 'mt-8 md:mt-2' : 'mt-6 md:mt-8'}>{children}</div>
      </div>
    </section>
  );
}

function Hero() {
  return (
    <section className="border-b border-white/10 bg-[radial-gradient(ellipse_at_76%_45%,#592712,transparent_55%)]">
      <div className={`${wrap} pb-12 pt-6`}>
        <Link to="/programs" className="inline-flex items-center gap-2 text-sm text-gray-300 hover:text-white">
          <ArrowLeft aria-hidden="true" size={16} /> โปรแกรมทั้งหมด
        </Link>
        <div className="mt-6 grid items-center gap-8 md:grid-cols-[1.12fr_1fr] lg:gap-14">
          <div className="min-w-0">
            <div className="mb-6 flex items-center gap-3">
              <img src="/programs/shopee-affiliate-auto/shopee.svg" alt="" width={48} height={48} className="size-12 shrink-0 rounded-xl bg-white p-1.5" />
              <div>
                <strong className="block text-lg font-semibold">{program.name}</strong>
                <span className="text-sm text-[#ffa276]">Windows · v{program.version}</span>
              </div>
            </div>
            {program.comingSoon && <div className="mb-4"><ComingSoon placement="card" /></div>}
            <h1 className="text-[clamp(1.875rem,8.55vw,3rem)] font-bold leading-[1.22] tracking-tight md:text-[clamp(2rem,4.2vw,3.6rem)]">
              คัดสินค้า Shopee<br />ทำคลิปพร้อมแปะลิงก์
            </h1>
            <p className="mt-5 max-w-lg text-pretty leading-relaxed text-gray-300 lg:text-lg">
              ตั้งคำค้นและค่าคอมขั้นต่ำ ให้ AI เขียนบทและทำคลิปรีวิว แล้วตั้งเวลาโพสต์ลง Facebook Reels, YouTube Shorts และ Shopee Video
            </p>
            <ul className="mt-5 space-y-2.5 text-sm text-gray-200 sm:text-base">
              <li className="flex items-center gap-3"><Sparkles aria-hidden="true" className="size-5 shrink-0 text-[#ff996a]" />เลือกเทมเพลตแล้วดูคลิปก่อนโพสต์</li>
              <li className="flex items-center gap-3"><CalendarClock aria-hidden="true" className="size-5 shrink-0 text-[#ff996a]" />ตั้งตารางแยกแต่ละชุดได้ถึง {MAX_CLIPS_PER_DAY} คลิปต่อวัน</li>
            </ul>
            <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-4">
              {program.comingSoon
                ? <a href="#rules" className="inline-flex min-h-12 items-center gap-2 rounded-xl bg-[#ff9a1f] px-5 font-semibold text-black">ลองคัดสินค้า <ArrowDown size={16} /></a>
                : <HeroOffer />}
              <a href="#templates" className="py-3 text-sm font-medium underline decoration-white/40 underline-offset-4 hover:decoration-white sm:text-base">ดู {clipStyles.length} เทมเพลต</a>
            </div>
          </div>
          <ClipPreview />
        </div>
      </div>
    </section>
  );
}

function Destinations() {
  return (
    <ul className="divide-y divide-white/10 border-y border-white/10">
      {destinations.map(({ name, how, link }) => (
        <li key={name} className="grid gap-1 py-5 md:grid-cols-[16rem_1fr_1.2fr] md:gap-8 md:py-6">
          <strong className="text-xl font-semibold text-white">{name}</strong>
          <span className="leading-relaxed text-[#e9d9c6]">{how}</span>
          <span className="leading-relaxed text-[#b9a48f]">{link}</span>
        </li>
      ))}
    </ul>
  );
}

function TrialModes() {
  return (
    <ol className="grid gap-8 md:grid-cols-3 md:gap-6">
      {trialModes.map(({ name, result }, index) => (
        <li key={name} className={index === trialModes.length - 1 ? 'border-t-4 border-[#ff9a1f] pt-5' : 'border-t-4 border-white/15 pt-5'}>
          <h3 className="text-xl font-semibold text-white">{name}</h3>
          <p className="mt-2 leading-relaxed text-[#d6c4b0]">{result}</p>
        </li>
      ))}
    </ol>
  );
}

function Questions() {
  return (
    <Accordion type="single" collapsible>
      {(program.comingSoon ? [...faq, notOnSaleFaq] : faq).map(([question, answer]) => (
        <AccordionItem key={question} value={question} className="border-white/10">
          <AccordionTrigger className="text-left text-lg text-white">{question}</AccordionTrigger>
          <AccordionContent className="text-base leading-relaxed text-[#d6c4b0]">{answer}</AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  );
}

function Footer() {
  return (
    <footer className={`${wrap} flex flex-wrap items-center justify-between gap-4 border-t border-white/10 py-8 text-sm text-[#b9a48f]`}>
      <p className="max-w-xl">{program.name} พัฒนาโดย Triple School เป็นเครื่องมืออิสระ ไม่ใช่ผลิตภัณฑ์ของ Shopee, Meta หรือ YouTube</p>
      <Link to="/programs" className="inline-flex min-h-11 items-center underline underline-offset-4 hover:text-white">ดูโปรแกรมทั้งหมด</Link>
    </footer>
  );
}

function Landing() {
  useEffect(() => {
    const previous = document.title;
    document.title = `${program.name}${program.comingSoon ? ' · Coming Soon' : ''} · ทำคลิป Shopee พร้อมลิงก์ | Triple School`;
    // หน้านี้โหลดแยกไฟล์ มาทีหลังการเลื่อนตาม #hash ของ ProgramDetail
    document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
    // แอดมินเปิดดูหน้าที่ยังซ่อนอยู่ ไม่นับเป็นผู้ชมโฆษณา
    if (!program.hidden) track('saa_view', {}, { event: 'ViewContent' });
    return () => { document.title = previous; };
  }, []);

  return (
    <div className="min-h-screen bg-background">
      <PublicHeader />
      <main className="dark-stage bg-[#100e0e] text-white [&_:focus-visible]:outline [&_:focus-visible]:outline-2 [&_:focus-visible]:outline-offset-4 [&_:focus-visible]:outline-[#ffb45c]">
        <AdminPreviewBar />
        <Hero />
        <div className="mx-auto max-w-4xl px-5"><ProgramVideoSection program={program} hideWhenEmpty /></div>
        <ClipStyles />
        <section id="pricing" className="scroll-mt-16 border-t border-white/10 bg-[#0b0b0b] py-12 md:py-16">
          <div className={wrap}><Offer /></div>
        </section>
        <Section id="rules" title="ลองคัดสินค้าจากค่าคอมและคะแนนรีวิว" className="bg-[#181617]"><ProductRules /></Section>
        <Section title="ลงช่องทางไหน ลิงก์อยู่ตรงไหน" className="bg-[#181617]"><Destinations /></Section>
        <Section title={`ตั้งได้ถึง ${MAX_CLIPS_PER_DAY} คลิปต่อวันต่อชุด`} intro="กำหนดเวลาเองทีละรอบ หรือให้โปรแกรมเกลี่ยเวลาให้ทั้งวันก็ได้ จำนวนที่ทำได้จริงขึ้นกับโควตา Meta AI ของคุณ"><DaySchedule /></Section>
        <Section title="ดูผลก่อน แล้วค่อยปล่อยให้โพสต์" className="bg-[#181617]"><TrialModes /></Section>
        <Section title="ของที่ต้องเตรียม" split>
          <ul className="space-y-4 text-lg leading-relaxed text-[#e9d9c6]">
            {requirements.map((item) => <li key={item} className="border-l-2 border-white/20 pl-4">{item}</li>)}
          </ul>
        </Section>
        <Section title="คำถามที่พบบ่อย" split><Questions /></Section>
        <Footer />
      </main>
    </div>
  );
}

export default function ShopeeAffiliateAutoLanding() {
  return program.comingSoon
    ? <Landing />
    : <MvStudioPurchaseProvider program="shopee-affiliate-auto"><Landing /></MvStudioPurchaseProvider>;
}
