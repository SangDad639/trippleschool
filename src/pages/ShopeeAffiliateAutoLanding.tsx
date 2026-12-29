import { useEffect, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowDown, ArrowLeft } from 'lucide-react';
import PublicHeader from '@/components/PublicHeader';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import ComingSoon from '@/components/programs/ComingSoon';
import ProgramVideoSection from '@/components/programs/ProgramVideoSection';
import { ClipPreview, ClipStyles, DaySchedule, ProductRules } from '@/components/programs/ShopeeAffiliateAutoDemos';
import { AdminPreviewBar, Offer } from '@/components/programs/ShopeeAffiliateAutoOffer';
import { MAX_CLIPS_PER_DAY, clipStyles, destinations, faq, notOnSaleFaq, requirements, trialModes } from '@/components/programs/shopeeAffiliateAutoContent';
import { getProgram } from '@/components/programs/programsData';
import { track } from '@/lib/track';

const program = getProgram('shopee-affiliate-auto')!;
const wrap = 'mx-auto max-w-6xl px-5';

/** ตัดบรรทัดหัวข้อเฉพาะตรงช่องว่าง (กันคำไทยขาดกลางคำบนมือถือ) */
const Words = ({ text }: { text: string }) => <>{text.split(' ').map((word, index) => <span key={index} className="inline-block max-w-full">{word}{'\u00a0'}</span>)}</>;

interface SectionProps { id?: string; title: string; intro?: string; children: ReactNode; className?: string; split?: boolean }

/** split = หัวข้ออยู่ซ้าย เนื้อหาอยู่ขวา (จอกว้าง) */
function Section({ id, title, intro, children, className = '', split }: SectionProps) {
  return (
    <section id={id} className={`scroll-mt-20 py-14 md:py-24 ${className}`}>
      <div className={split ? `${wrap} md:grid md:grid-cols-[.8fr_1.2fr] md:gap-12` : wrap}>
        <h2 className="max-w-3xl text-balance text-3xl font-bold leading-snug tracking-tight text-white md:text-5xl md:leading-tight"><Words text={title} /></h2>
        {intro && <p className="mt-4 max-w-2xl text-pretty leading-relaxed text-[#d6c4b0] md:text-lg">{intro}</p>}
        <div className={split ? 'mt-8 md:mt-2' : 'mt-8 md:mt-12'}>{children}</div>
      </div>
    </section>
  );
}

function Hero() {
  return (
    <section className="bg-[radial-gradient(ellipse_at_80%_45%,#4a2a13,transparent_58%)]">
      <div className={`${wrap} pb-14 pt-6 md:pb-20`}>
        <Link to="/programs" className="inline-flex min-h-11 items-center gap-2 text-sm text-[#d6c4b0] hover:text-white">
          <ArrowLeft aria-hidden="true" size={16} /> โปรแกรมทั้งหมด
        </Link>
        <div className="mt-4 grid items-center gap-12 md:grid-cols-[1.25fr_1fr]">
          <div className="min-w-0">
            <div className="flex items-center gap-3">
              <img src={program.logo} alt="" width={44} height={44} />
              <div>
                <strong className="block text-lg font-semibold text-white">{program.name}</strong>
                <span className="text-sm text-[#ffb45c]">{program.comingSoon ? 'เตรียมเปิดตัวบน Windows' : 'สำหรับ Windows'}</span>
              </div>
            </div>
            {program.comingSoon && <div className="mt-7"><ComingSoon placement="hero" /></div>}
            <h1 className={`${program.comingSoon ? 'mt-3' : 'mt-7'} text-[clamp(2.1rem,9.2vw,3.25rem)] font-bold leading-[1.22] tracking-tight text-white md:text-[clamp(2.4rem,4.8vw,4.25rem)]`}>
              หาของใน Shopee<br />ทำเป็นคลิป<br /><span className="text-[#ffb45c]">โพสต์พร้อมลิงก์</span>
            </h1>
            <p className="mt-6 max-w-xl text-pretty leading-relaxed text-[#d6c4b0] md:text-lg">
              ตั้งกฎสินค้าไว้ โปรแกรมจะหาสินค้า ทำลิงก์ Affiliate เขียนบท และทำคลิปแนวตั้งด้วยบัญชี Meta AI ของคุณ แล้วโพสต์ลง Facebook Reels, YouTube Shorts และ Shopee Video
            </p>
            <a href="#rules" className="mt-8 inline-flex min-h-12 items-center gap-2 rounded-lg bg-[#ff9a1f] px-5 font-semibold text-[#191310] transition-colors hover:bg-[#ffb45c] active:bg-[#e88610]">
              ลองตั้งกฎสินค้า <ArrowDown aria-hidden="true" className="size-4" />
            </a>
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

export default function ShopeeAffiliateAutoLanding() {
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
      <main className="dark-stage bg-[#191310] text-white [&_:focus-visible]:outline [&_:focus-visible]:outline-2 [&_:focus-visible]:outline-offset-4 [&_:focus-visible]:outline-[#ffb45c]">
        <AdminPreviewBar />
        <Hero />
        <div className="mx-auto max-w-4xl px-5"><ProgramVideoSection program={program} hideWhenEmpty /></div>
        <Section id="rules" title="ชิ้นที่ไม่ผ่านกฎ ไม่เอามาทำคลิป" className="bg-[#211813]"><ProductRules /></Section>
        <Section title={`แนวคลิป ${clipStyles.length} แบบที่มากับโปรแกรม`} intro="เลือกได้หลายแบบต่อหนึ่งชุด คลิปเป็นแนวตั้ง 9:16 ยาว 10, 20 หรือ 30 วินาที"><ClipStyles /></Section>
        <Section title="ลงช่องทางไหน ลิงก์อยู่ตรงไหน" className="bg-[#211813]"><Destinations /></Section>
        <Section title={`ตั้งได้ถึง ${MAX_CLIPS_PER_DAY} คลิปต่อวันต่อชุด`} intro="กำหนดเวลาเองทีละรอบ หรือให้โปรแกรมเกลี่ยเวลาให้ทั้งวันก็ได้ จำนวนที่ทำได้จริงขึ้นกับโควตา Meta AI ของคุณ"><DaySchedule /></Section>
        <Section title="ดูผลก่อน แล้วค่อยปล่อยให้โพสต์" className="bg-[#211813]"><TrialModes /></Section>
        <Section title="ของที่ต้องเตรียม" split>
          <ul className="space-y-4 text-lg leading-relaxed text-[#e9d9c6]">
            {requirements.map((item) => <li key={item} className="border-l-2 border-white/20 pl-4">{item}</li>)}
          </ul>
        </Section>
        <section id="pricing" className="scroll-mt-20 bg-[#2b1a11] py-16 md:py-24"><div className={wrap}><Offer /></div></section>
        <Section title="คำถามที่พบบ่อย" split><Questions /></Section>
        <Footer />
      </main>
    </div>
  );
}
