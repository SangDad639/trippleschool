import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Check, ChevronLeft, ChevronRight, Clock, Download, Link2, Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import PublicHeader from '@/components/PublicHeader';
import { Button } from '@/components/ui/button';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { MvStudioPurchaseProvider, useMvStudioPurchase } from '@/components/mvstudio/MvStudioPurchaseProvider';
import { getProgram } from '@/components/programs/programsData';
import { faq, media, samples, templateImage, templates } from '@/components/programs/affiliateLinkPostContent';
import YearlySubscriptionCard from '@/components/programs/YearlySubscriptionCard';
import { api } from '@/lib/api';
import { track } from '@/lib/track';
import { VAT_RATE } from '@/lib/pricing';

const program = getProgram('affiliate-link-post')!;
const heading = 'text-3xl md:text-4xl font-bold leading-tight tracking-tight';
const section = 'max-w-6xl mx-auto px-5 py-12 md:py-20 scroll-mt-20';
const accent = 'text-[#ff786b] text-xs font-semibold tracking-wide mb-3 flex items-center gap-2 before:block before:w-6 before:h-[3px] before:bg-[#ff5148]';
const format = (amount: number) => amount.toLocaleString('th-TH', { maximumFractionDigits: 2 });
const vatTotal = (amount: number) => (amount + Math.round(amount * VAT_RATE) / 100).toLocaleString('th-TH', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function TemplateGallery() {
  const [selected, setSelected] = useState(0);
  const select = (index: number) => setSelected((index + templates.length) % templates.length);
  return (
    <section id="templates" className={`${section} grid items-center border-t border-white/10 md:grid-cols-[40%_minmax(0,1fr)] md:gap-x-12`}>
      <div className="md:col-start-2 md:row-start-1 md:self-end">
        <p className={accent}>{templates.length} เทมเพลตชุดคริสต์มาสและปีใหม่</p>
        <h2 className={heading}>เลือกภาพให้เข้ากับเพจ</h2>
        <p className="text-gray-300 mt-3 mb-5">แตะภาพเล็กเพื่อดูตัวอย่าง เลือกใช้แบบเดียวหรือให้โปรแกรมสุ่มจากชุดที่เลือกไว้สำหรับแต่ละเพจ</p>
      </div>
      <figure className="md:col-start-1 md:row-span-2 md:row-start-1 min-w-0">
        <img width={1080} height={1080} loading="lazy" src={templateImage(templates[selected][0])} alt={`ตัวอย่างเทมเพลต ${templates[selected][1]}`} className="w-full aspect-square object-cover rounded-[20px] shadow-lg" />
        <figcaption className="flex items-center justify-between gap-3 mt-3">
          <div aria-live="polite"><p className="text-xs text-gray-400">เทมเพลต {String(selected + 1).padStart(2, '0')} / {templates.length}</p><strong>{templates[selected][1]}</strong></div>
          <div className="flex gap-2 shrink-0">
            <button onClick={() => select(selected - 1)} aria-label="เทมเพลตก่อนหน้า" className="size-11 rounded-full border border-white/20 bg-white/5 grid place-items-center hover:border-[#ff786b]"><ChevronLeft className="size-5" /></button>
            <button onClick={() => select(selected + 1)} aria-label="เทมเพลตถัดไป" className="size-11 rounded-full border border-white/20 bg-white/5 grid place-items-center hover:border-[#ff786b]"><ChevronRight className="size-5" /></button>
          </div>
        </figcaption>
      </figure>
      <div role="group" aria-label="เลือกเทมเพลต" className="md:col-start-2 md:self-start grid grid-cols-5 gap-2 md:gap-3 mt-5 md:mt-0">
        {templates.map(([id, name], i) => <button key={id} aria-label={name} aria-pressed={selected === i} onClick={() => select(i)} className="relative rounded-xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-red-400 aria-pressed:ring-2 aria-pressed:ring-offset-2 aria-pressed:ring-offset-[#0b0b0b] aria-pressed:ring-red-500">
          <img width={1080} height={1080} src={templateImage(id)} alt="" loading="lazy" className="rounded-xl aspect-square object-cover w-full" />
          {selected === i && <span className="absolute bottom-1 right-1 rounded-full bg-red-600 text-white size-5 grid place-items-center"><Check className="size-3" /></span>}
        </button>)}
      </div>
    </section>
  );
}

function Pricing() {
  const { state, openBuy, product, price } = useMvStudioPurchase();
  const [busy, setBusy] = useState(false);
  const owned = state === 'owned' || state === 'approved';
  async function download() {
    setBusy(true);
    try {
      const { url } = await api.getAffiliateLinkPostDownload();
      track('alp_download_click', { source: 'pricing' });
      window.location.assign(url);
    } catch {
      toast.error('ดาวน์โหลดไม่สำเร็จ กรุณาตรวจสิทธิ์แล้วลองอีกครั้ง');
    } finally {
      setBusy(false);
    }
  }
  if (state === 'loading' || state === 'unavailable' || !product?.downloadReady || price === null) {
    return (
      <section id="pricing" className={section} aria-live="polite">
        <h2 className="text-2xl font-bold">{program.name} · v{program.version}</h2>
        <p className="mt-3 text-gray-300">{state === 'loading' ? 'กำลังตรวจสิทธิ์และไฟล์ติดตั้ง…'
          : owned ? 'คุณมีสิทธิ์แล้ว แต่ไฟล์ติดตั้งยังไม่พร้อมให้ดาวน์โหลด'
          : 'ยังไม่เปิดรับชำระเงินสำหรับโปรแกรมนี้ กรุณาตรวจสอบอีกครั้งภายหลัง'}</p>
        {state !== 'loading' && <Button className="mt-4" onClick={() => window.location.reload()}>ตรวจสอบอีกครั้ง</Button>}
      </section>
    );
  }
  return (
    <section id="pricing" className="scroll-mt-16 bg-[#0b0b0b] text-white">
      <div className={section}>
        <p className="text-[#ffb827] text-sm font-semibold mb-2">แพ็กเกจ Triple School</p>
        <h2 className="text-2xl md:text-4xl font-bold leading-tight">{owned ? 'คุณมีสิทธิ์ใช้งานแล้ว' : 'ซื้อขาดเฉพาะโปรแกรม หรือสมัครรายปีใช้ได้ทุกโปรแกรม'}</h2>
        <p className="mt-3 mb-10 text-sm leading-relaxed text-gray-300">สำหรับ Windows · ต้องมี Chrome, Python 3.12 หรือ 3.13 และ Codex CLI ใช้บัญชี AI และโควตาของคุณเอง ต้องเปิดเครื่องและโปรแกรมไว้ระหว่างทำงาน</p>
        <div className="grid md:grid-cols-[1.35fr_1fr] gap-6">
          <div className="min-w-0 flex flex-col [&>div]:flex-1"><YearlySubscriptionCard onCheckoutClick={() => track('alp_yearly_click', { source: 'pricing' })} /></div>
          <div className="min-w-0 rounded-2xl border border-white/15 bg-white/[0.025] p-5 md:p-7 flex flex-col">
            <h3 className="text-xl font-bold mt-3">Thaimart Affiliate Auto</h3>
            {owned ? <p className="mt-3 text-gray-300">v{program.version} · แตก ZIP แล้วเปิดไฟล์ “เปิด Thaimart Affiliate Auto.cmd”</p> : <><p className="text-4xl font-extrabold mt-3">{format(price)} <span className="text-base font-normal text-gray-300">บาท · ซื้อขาด</span></p>
            <p className="text-sm text-gray-400 mt-1">รวม VAT {VAT_RATE}% เป็น {vatTotal(price)} บาท · สำหรับ Windows</p></>}
            <ul className="space-y-3 text-sm text-gray-200 my-6 flex-1">
              {['คัดสินค้า Thaimart ตามราคาและค่าคอมขั้นต่ำ', 'ให้ AI ทำภาพและเขียนแคปชันตามสไตล์เพจ', 'ตั้งเวลาโพสต์พร้อมแปะลิงก์แยกได้หลายเพจ Facebook'].map(item => <li key={item} className="flex gap-2"><Check className="size-4 text-[#ff9a1f] mt-0.5 shrink-0" />{item}</li>)}
            </ul>
            {state === 'pending' && <p className="text-sm text-yellow-200">ส่งสลิปแล้ว รอตรวจสอบ</p>}
            {state === 'rejected' && <p className="text-sm text-red-300">สลิปไม่ผ่าน {product?.enrollment?.rejection_reason}</p>}
            {owned ? <Button onClick={download} disabled={busy} className="w-full"><Download className="mr-2 size-4" />{busy ? 'กำลังเตรียมไฟล์…' : 'ดาวน์โหลดสำหรับ Windows'}</Button>
              : <Button variant="outline" className="w-full bg-white/5 border-white/30 text-white hover:bg-white/10" onClick={() => openBuy('pricing')}>{state === 'pending' || state === 'rejected' ? 'ส่งสลิปใหม่' : `ซื้อขาด ${format(price)} บาท`}</Button>}
          </div>
        </div>
      </div>
    </section>
  );
}

function PostPreview() {
  const [active, setActive] = useState(0);
  const sample = samples[active];
  return (
    <div className="relative mx-auto w-full max-w-[420px]">
      <div className="mb-3 flex items-center justify-between gap-3">
        <span className="text-sm font-medium text-white">ตัวอย่างโพสต์</span>
        <div role="group" aria-label="เลือกเวลาโพสต์" className="flex gap-1 text-sm tabular-nums">
          {samples.map(({ time, page }, index) => (
            <button key={time} aria-label={`${time} น. ${page}`} aria-pressed={index === active}
              onClick={() => setActive(index)}
              className="min-h-11 rounded-lg px-2 text-gray-300 hover:bg-white/10 aria-pressed:bg-white/15 aria-pressed:font-semibold aria-pressed:text-white sm:px-4">
              {time}
            </button>
          ))}
        </div>
      </div>
      <figure aria-live="polite" aria-atomic="true" className="overflow-hidden rounded-[20px] border border-white/15 bg-[#201e20] shadow-2xl">
        <figcaption className="px-4 pb-3 pt-4 sm:px-5">
          <div className="flex items-center gap-2.5">
            <img src={templateImage(sample.image)} alt="" width={36} height={36} className="rounded-full" />
            <div>
              <strong className="block font-semibold">{sample.page}</strong>
              <span className="flex items-center gap-1 text-xs text-gray-400">
                <Clock aria-hidden="true" size={12} /> ตั้งเวลาไว้ {sample.time} น.
              </span>
            </div>
          </div>
          <p className="mt-3 text-sm leading-relaxed text-gray-200">{sample.caption}</p>
        </figcaption>
        <img src={templateImage(sample.image)} alt={`ภาพตัวอย่าง${sample.label}`} width={1080} height={1080}
          fetchPriority="high" className="mx-auto aspect-square w-[calc(100%-24px)] max-w-[358px] rounded-xl object-cover" />
        <p className="flex items-center gap-2 px-4 py-3 text-sm text-gray-200 sm:px-5">
          <Link2 aria-hidden="true" size={16} className="text-[#ff8b7d]" /> ลิงก์ Thaimart อยู่{sample.link}
        </p>
      </figure>
    </div>
  );
}

const products = [
  { name: 'ที่จัดลิ้นชัก', rate: 10 },
  { name: 'ชั้นวางของในครัว', rate: 15 },
];

function ProductFilter() {
  const [minimum, setMinimum] = useState(15);
  const count = products.filter(product => product.rate >= minimum).length;
  return (
    <section id="filter" className="scroll-mt-16 border-y border-white/10 bg-[#171617]">
      <div className={`${section} grid items-center gap-8 md:grid-cols-2 md:gap-12`}>
        <div>
          <p className={accent}>ทดลองคัดสินค้า</p>
          <h2 className={heading}>เลือกค่าคอมขั้นต่ำ<br />แล้วดูว่าชิ้นไหนผ่าน</h2>
          <p className="mt-4 max-w-md leading-relaxed text-gray-300">
            ตั้งคำค้น ช่วงราคา และค่าคอมแยกกันได้ทุกเพจ ลองเปลี่ยนเปอร์เซ็นต์ขั้นต่ำของเพจของใช้ในครัวจากตัวอย่างนี้
          </p>
          <div role="group" aria-label="ค่าคอมขั้นต่ำ" className="mt-6 flex gap-2">
            {[10, 15, 20].map(rate => (
              <button key={rate} onClick={() => setMinimum(rate)} aria-pressed={minimum === rate}
                className="min-h-11 flex-1 rounded-xl border border-white/15 bg-white/5 px-3 font-medium hover:border-white/50 aria-pressed:border-[#ff8978] aria-pressed:bg-[#542321] aria-pressed:text-[#ffae9f]">
                {rate}%
              </button>
            ))}
          </div>
          <ul className="mt-3 divide-y divide-white/10 text-sm sm:text-base">
            {products.map(({ name, rate }) => (
              <li key={name} className="flex items-center gap-3 py-3">
                <span className="flex-1">{name}</span>
                <span className="tabular-nums text-gray-300">{rate}%</span>
                <span className={`w-16 text-right ${rate >= minimum ? 'text-emerald-300' : 'text-gray-400'}`}>
                  {rate >= minimum ? 'ผ่าน' : 'ไม่ผ่าน'}
                </span>
              </li>
            ))}
          </ul>
          <p aria-live="polite" className="mt-1 font-medium text-[#ff9585]">
            {count ? `ผ่านเกณฑ์ ${count} จาก ${products.length} ชิ้น` : 'ยังไม่มีสินค้าที่ผ่านเกณฑ์'}
          </p>
          <p className="mt-1 text-xs text-gray-400">อัตราค่าคอมสมมติสำหรับสาธิตการคัดสินค้า</p>
        </div>
        <figure>
          <img src={media + '/rules.png'} loading="lazy" alt="หน้าตั้งกฎค้นหาสินค้าและค่าคอมขั้นต่ำของโปรแกรม" className="w-full rounded-2xl shadow-xl" />
          <figcaption className="mt-3 text-center text-sm text-gray-400">หน้าตั้งค่าในโปรแกรม เลือกกรองค่าคอมได้ทั้งแบบเปอร์เซ็นต์และจำนวนเงิน</figcaption>
        </figure>
      </div>
    </section>
  );
}

function Landing() {
  const { price, product, state } = useMvStudioPurchase();
  const owned = state === 'owned' || state === 'approved';
  const shownPrice = product?.downloadReady && state === 'buy' ? price : null;
  useEffect(() => {
    const previous = document.title;
    document.title = `${program.name} · ตั้งโพสต์พร้อมลิงก์ Thaimart | Triple School`;
    track('alp_view', {}, { event: 'ViewContent' });
    return () => { document.title = previous; };
  }, []);

  return (
    <div className="min-h-screen bg-background">
      <PublicHeader />
      <main className="dark-stage bg-[#100e0e] text-white [&_:focus-visible]:outline [&_:focus-visible]:outline-2 [&_:focus-visible]:outline-offset-4 [&_:focus-visible]:outline-[#ff9788]">
        <section className="bg-[radial-gradient(ellipse_at_78%_44%,#52211e,transparent_56%)]">
          <div className="mx-auto max-w-6xl px-5 pb-12 pt-6">
            <Link to="/programs" className="inline-flex items-center gap-2 text-sm text-gray-300 hover:text-white">
              <ArrowLeft aria-hidden="true" size={16} /> โปรแกรมทั้งหมด
            </Link>
            <div className="mt-6 grid items-center gap-8 md:grid-cols-[1.12fr_1fr] lg:gap-14">
              <div className="min-w-0">
                <div className="mb-6 flex items-center gap-3">
                  <img src={program.logo} alt="" width={44} height={44} className="rounded-xl" />
                  <div>
                    <strong className="block text-lg font-semibold">{program.name}</strong>
                    <span className="text-sm text-[#ff9788]">Windows · v{program.version}</span>
                  </div>
                </div>
                <h1 className="text-[clamp(1.875rem,8.55vw,3rem)] font-bold leading-[1.22] tracking-tight md:text-[clamp(2rem,4.2vw,3.6rem)]">
                  ตั้งคิวโพสต์หลายเพจ<br />พร้อมลิงก์ Thaimart
                </h1>
                <p className="mt-5 max-w-lg text-pretty leading-relaxed text-gray-300 lg:text-lg">
                  ตั้งคำค้นและค่าคอมขั้นต่ำให้แต่ละเพจ โปรแกรมจะคัดสินค้าจาก Thaimart Affiliate ให้ AI ทำภาพและเขียนแคปชัน แล้วโพสต์ลง Facebook ตามเวลาที่เลือก
                </p>
                <ul className="mt-5 space-y-2.5 text-sm text-gray-200 sm:text-base">
                  <li className="flex items-center gap-3"><Sparkles aria-hidden="true" className="size-5 shrink-0 text-[#ff8b7d]" />ลองสร้างโพสต์ดูก่อนเผยแพร่จริง</li>
                  <li className="flex items-center gap-3"><Link2 aria-hidden="true" className="size-5 shrink-0 text-[#ff8b7d]" />วางลิงก์ท้ายแคปชันหรือในคอมเมนต์แรก</li>
                </ul>
                {shownPrice !== null && (
                  <p className="mt-5">
                    <strong>ซื้อขาด <span className="text-3xl text-[#ff786b]">{format(shownPrice)}</span> บาท</strong>{' '}
                    <span className="text-sm text-gray-400">รวม VAT {VAT_RATE}% เป็น {vatTotal(shownPrice)} บาท</span>
                  </p>
                )}
                <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-2">
                  <a href="#pricing" className="inline-flex items-center gap-2 rounded-xl bg-[#db2523] px-4 py-3 font-semibold text-white hover:bg-red-700 sm:px-5">
                    {owned ? 'ไปที่ดาวน์โหลด' : state === 'pending' || state === 'rejected' ? 'ดูสถานะสลิป' : 'ดูแพ็กเกจ'} <ArrowRight aria-hidden="true" className="size-4" />
                  </a>
                  <a href="#templates" className="py-3 text-sm font-medium underline decoration-white/40 underline-offset-4 hover:decoration-white sm:text-base">
                    ดู {templates.length} เทมเพลต
                  </a>
                </div>
              </div>
              <PostPreview />
            </div>
          </div>
        </section>
        <TemplateGallery />
        <ProductFilter />
        <Pricing />
        <section className={`${section} grid gap-7 md:grid-cols-[.8fr_1.2fr]`}>
          <div>
            <h2 className={heading}>คำถามที่พบบ่อย</h2>
          </div>
          <Accordion type="single" collapsible defaultValue="q0">
            {faq.map(([q, a], i) => (
              <AccordionItem key={q} value={`q${i}`} className="border-white/10">
                <AccordionTrigger className="text-left text-white">{q}</AccordionTrigger>
                <AccordionContent className="leading-relaxed text-gray-300">{a}</AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </section>
        <footer className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 border-t border-white/10 px-5 py-8 text-sm">
          <div className="flex items-center gap-3">
            <img src={program.logo} alt="" width={36} height={36} className="rounded-xl" />
            <div>
              <strong>{program.name}</strong>
              <p className="text-gray-400">พัฒนาโดย Triple School เป็นเครื่องมืออิสระสำหรับผู้ใช้ Thaimart Affiliate</p>
            </div>
          </div>
          <Link to="/programs" className="underline underline-offset-4">ดูโปรแกรมทั้งหมด</Link>
        </footer>
      </main>
    </div>
  );
}

export default function AffiliateLinkPostLanding() {
  return <MvStudioPurchaseProvider program="affiliate-link-post"><Landing /></MvStudioPurchaseProvider>;
}
