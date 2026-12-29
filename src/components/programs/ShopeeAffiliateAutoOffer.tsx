import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Download, Lock, Pencil } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { MvStudioPurchaseProvider, useMvStudioPurchase } from '@/components/mvstudio/MvStudioPurchaseProvider';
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

function Purchase() {
  const { state, openBuy, product, price } = useMvStudioPurchase();
  if (state === 'loading') return <Status title={program.name}>กำลังตรวจสิทธิ์…</Status>;
  if (state === 'owned' || state === 'approved') {
    return (
      <Status title="คุณมีสิทธิ์ใช้งานแล้ว">
        {product?.downloadReady ? <DownloadButton className="mt-2" /> : 'ไฟล์ติดตั้งยังไม่พร้อมให้ดาวน์โหลด'}
      </Status>
    );
  }
  if (!product?.downloadReady || price === null) {
    return <Status title="ยังไม่เปิดรับชำระเงิน">กลับมาตรวจอีกครั้งภายหลัง</Status>;
  }
  const resend = state === 'pending' || state === 'rejected';
  return (
    <div className="grid gap-6 md:grid-cols-[1.35fr_1fr]">
      <YearlySubscriptionCard onCheckoutClick={() => track('saa_yearly_click', { source: 'pricing' })} />
      <div className="flex flex-col rounded-2xl border border-white/15 bg-white/[0.03] p-5 md:p-7">
        <h3 className="text-xl font-bold text-white">{program.name}</h3>
        <p className="mt-3 text-4xl font-extrabold text-white">{baht(price)} <span className="text-base font-normal text-[#d6c4b0]">บาท ซื้อขาด</span></p>
        <p className="mt-1 flex-1 text-sm text-[#b9a48f]">รวม VAT {VAT_RATE}% เป็น {withVat(price)} บาท</p>
        {state === 'pending' && <p className="mt-4 text-sm text-yellow-200">ส่งสลิปแล้ว รอตรวจสอบ</p>}
        {state === 'rejected' && <p className="mt-4 text-sm text-red-300">สลิปไม่ผ่าน {product.enrollment?.rejection_reason}</p>}
        <Button onClick={() => openBuy('pricing')} className={`mt-5 w-full ${orange}`}>{resend ? 'ส่งสลิปใหม่' : `ซื้อขาด ${baht(price)} บาท`}</Button>
      </div>
    </div>
  );
}

/** ก่อนเปิดขาย (comingSoon) ไม่ถามราคาจากเซิร์ฟเวอร์เลย · เปิดขายแล้วราคาและสิทธิ์มาจาก /product เท่านั้น */
export function Offer() {
  if (program.comingSoon) {
    return <Status title="เตรียมเปิดตัว">ยังไม่เปิดให้ซื้อหรือดาวน์โหลด สมาชิกรายปีใช้ได้เมื่อเปิดตัวโดยไม่ต้องซื้อเพิ่ม</Status>;
  }
  return <MvStudioPurchaseProvider program="shopee-affiliate-auto"><Purchase /></MvStudioPurchaseProvider>;
}
