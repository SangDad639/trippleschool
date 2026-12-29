import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, Download, Lock, Pencil } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { useMvStudioPurchase } from '@/components/mvstudio/MvStudioPurchaseProvider';
import YearlySubscriptionCard from '@/components/programs/YearlySubscriptionCard';
import { getProgram } from '@/components/programs/programsData';
import { useAuth } from '@/contexts/AuthContext';
import { api } from '@/lib/api';
import { track } from '@/lib/track';
import { VAT_RATE } from '@/lib/pricing';

const program = getProgram('shopee-affiliate-auto')!;
const baht = (amount: number) => amount.toLocaleString('th-TH', { maximumFractionDigits: 2 });
const withVat = (amount: number) => (amount + Math.round(amount * VAT_RATE) / 100)
  .toLocaleString('th-TH', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const orange = 'bg-[#ff9a1f] font-semibold text-[#191310] hover:bg-[#ffb45c]';

function DownloadButton({ className = '' }: { className?: string }) {
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true);
    try {
      const { url } = await api.getShopeeAffiliateAutoDownload();
      track('saa_download_click', { source: 'pricing' });
      window.location.assign(url);
    } catch (error) {
      toast.error(error instanceof Error && error.message ? error.message : 'ดาวน์โหลดไม่สำเร็จ ลองอีกครั้ง');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Button onClick={download} disabled={busy} className={`${orange} ${className}`}>
      <Download aria-hidden="true" className="mr-2 size-4" />{busy ? 'กำลังเตรียมไฟล์…' : 'ดาวน์โหลดสำหรับ Windows'}
    </Button>
  );
}

/** แถบบนสุดที่เห็นเฉพาะแอดมินก่อนเปิดขาย: ลองดาวน์โหลดและใส่คลิปได้ก่อนคนอื่น */
export function AdminPreviewBar() {
  const { user } = useAuth();
  if (!program.comingSoon || !user?.isAdmin) return null;
  return (
    <div className="border-b border-[#ff9a1f]/40 bg-[#2b1a11]">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-3 px-5 py-3 text-sm text-[#ffe0b5]">
        <p className="flex min-w-0 flex-1 basis-64 items-center gap-2"><Lock aria-hidden="true" className="size-4 shrink-0" />แถบนี้มีแต่แอดมินที่เห็น คนอื่นยังซื้อและดาวน์โหลดไม่ได้</p>
        <Link to={`/admin/programs?slug=${program.slug}`} className="inline-flex min-h-11 items-center gap-1.5 underline underline-offset-4 hover:text-white">
          <Pencil aria-hidden="true" className="size-4" />จัดการคลิปโปรแกรม
        </Link>
        <DownloadButton />
      </div>
    </div>
  );
}

function Status({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-l-4 border-[#ff9a1f] pl-5 md:pl-8">
      <h2 className="text-4xl font-bold leading-tight tracking-tight text-white md:text-6xl">{title}</h2>
      <div className="mt-4 max-w-xl leading-relaxed text-[#d6c4b0]">{children}</div>
    </div>
  );
}

function Price({ amount, compact = false }: { amount: number; compact?: boolean }) {
  return (
    <div className={compact ? 'flex w-full flex-wrap items-baseline gap-x-3 gap-y-1' : 'mt-3'}>
      <p className="flex items-baseline gap-2 font-semibold">
        {compact && 'ซื้อขาด'}
        <strong className={compact ? 'text-3xl font-extrabold text-[#ff9666]' : 'text-4xl font-extrabold'}>{baht(amount)}</strong>
        <span className="text-base">{compact ? 'บาท' : 'บาท · ซื้อขาด'}</span>
      </p>
      <p className="text-sm text-gray-300">รวม VAT {VAT_RATE}% เป็น <span className="whitespace-nowrap">{withVat(amount)} บาท</span></p>
    </div>
  );
}

export function HeroOffer() {
  const { price, product, state } = useMvStudioPurchase();
  const owned = state === 'owned' || state === 'approved';
  const review = state === 'pending' || state === 'rejected';
  return (
    <>
      {state === 'buy' && product?.downloadReady && price !== null && <Price amount={price} compact />}
      <a href="#pricing" className="inline-flex min-h-12 items-center gap-2 rounded-xl bg-[#cc3d0a] px-5 font-semibold text-white hover:bg-[#ad3208]">
        {owned ? 'ไปที่ดาวน์โหลด' : review ? 'ดูสถานะสลิป' : 'ดูแพ็กเกจ'} <ArrowRight aria-hidden="true" size={18} />
      </a>
    </>
  );
}

function Purchase() {
  const { state, openBuy, product, price } = useMvStudioPurchase();
  const owned = state === 'owned' || state === 'approved';
  if (state === 'loading') return <Status title={program.name}>กำลังตรวจสิทธิ์และไฟล์ติดตั้ง…</Status>;
  if (state === 'unavailable' || !product?.downloadReady || price === null) {
    return (
      <Status title={owned ? 'คุณมีสิทธิ์ใช้งานแล้ว' : 'ยังไม่เปิดรับชำระเงิน'}>
        <p>{owned ? 'ไฟล์ติดตั้งยังไม่พร้อมให้ดาวน์โหลด' : 'กรุณาตรวจสอบอีกครั้งภายหลัง'}</p>
        <Button className="mt-4" onClick={() => window.location.reload()}>ตรวจสอบอีกครั้ง</Button>
      </Status>
    );
  }
  const resend = state === 'pending' || state === 'rejected';
  return (
    <>
      <p className="mb-2 text-sm font-semibold text-[#ffb827]">แพ็กเกจ Triple School</p>
      <h2 className="text-2xl font-bold leading-tight md:text-4xl">{owned ? 'คุณมีสิทธิ์ใช้งานแล้ว' : 'ซื้อขาดเฉพาะโปรแกรม หรือสมัครรายปีใช้ได้ทุกโปรแกรม'}</h2>
      <p className="mb-9 mt-3 text-sm leading-relaxed text-gray-300">สำหรับ Windows · ใช้ Chrome, Codex CLI และบัญชี Meta AI ของคุณเอง เปิดเครื่องและโปรแกรมไว้ระหว่างทำงาน</p>
      <div className="grid gap-7 md:grid-cols-[1.35fr_1fr]">
        <div className="flex min-w-0 flex-col [&>div]:flex-1">
          <YearlySubscriptionCard annualFirst showTotal onCheckoutClick={() => track('saa_yearly_click', { source: 'pricing' })} />
        </div>
        <div className="order-first flex min-w-0 flex-col rounded-2xl border border-white/20 bg-white/[0.035] p-5 md:order-last md:p-6">
          <h3 className="mt-3 flex items-center gap-2 text-xl font-bold"><img width={36} height={36} src="/programs/shopee-affiliate-auto/shopee.svg" alt="" className="size-9 shrink-0 rounded-lg bg-white p-1" />{program.name}</h3>
          {owned
            ? <p className="mt-3 text-gray-300">Windows · v{program.version} เปิดไฟล์ .exe เพื่อติดตั้ง แล้วเข้าสู่ระบบด้วยบัญชี Triple School ที่มีสิทธิ์</p>
            : <Price amount={price} />}
          <ul className="my-6 flex-1 space-y-3 text-sm leading-relaxed text-gray-200">
            {['คัดสินค้า Shopee ตามราคาและค่าคอมขั้นต่ำ', 'เขียนบทและสร้างคลิปแนวตั้งด้วย AI', 'ตั้งเวลาโพสต์ลง Reels, Shorts และ Shopee Video'].map(text => (
              <li key={text} className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-[#ff905c]" />{text}</li>
            ))}
          </ul>
          {state === 'pending' && <p className="mb-3 text-sm text-yellow-200">ส่งสลิปแล้ว รอตรวจสอบ</p>}
          {state === 'rejected' && <p className="mb-3 text-sm text-red-300">สลิปไม่ผ่าน {product.enrollment?.rejection_reason}</p>}
          {owned ? <DownloadButton className="min-h-12 w-full" /> : (
            <Button onClick={() => openBuy('pricing')} className={`min-h-12 w-full text-base ${orange}`}>
              {resend ? 'ส่งสลิปใหม่' : `ซื้อขาด ${baht(price)} บาท`}
            </Button>
          )}
        </div>
      </div>
    </>
  );
}

export function Offer() {
  if (program.comingSoon) {
    return <Status title="เตรียมเปิดตัว">ยังไม่เปิดให้ซื้อหรือดาวน์โหลด สมาชิกรายปีใช้ได้เมื่อเปิดตัวโดยไม่ต้องซื้อเพิ่ม</Status>;
  }
  return <Purchase />;
}
