import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, Crown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/contexts/AuthContext';
import { api } from '@/lib/api';
import { perMonthOfYearly, yearlySavings } from '@/lib/pricing';

type Plan = Awaited<ReturnType<typeof api.getSubscriptionPlans>>['plans'][number];

const benefits = [
  'ใช้ได้ทุกโปรแกรมใน Triple School แบบบุฟเฟต์',
  'เรียนได้ทุกคอร์สตลอดปี รวมคอร์สที่เปิดใหม่',
  'อ่านและดาวน์โหลด E-book สมาชิกได้ทุกเล่ม',
];
const baht = (amount: number) => amount.toLocaleString('th-TH', { maximumFractionDigits: 2 });

export default function YearlySubscriptionCard({ onCheckoutClick, showTotal = false, annualFirst = false }: { onCheckoutClick: () => void; showTotal?: boolean; annualFirst?: boolean }) {
  const { user } = useAuth();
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
  const saving = yearly && monthly ? yearlySavings(monthly.subtotal, yearly.subtotal) : 0;
  const checkout = '/subscription/transfer-v2?plan=yearly';
  const yearlyLink = user ? checkout : '/login?redirect=' + encodeURIComponent(checkout);
  const hasYearly = user?.isYearlyMember;

  return (
    <div className="relative min-w-0 rounded-2xl border-2 border-[#ffbf36] bg-gradient-to-br from-[#35220f] to-[#17121b] p-5 md:p-6 flex flex-col shadow-[0_0_52px_-18px_rgba(255,170,10,0.45)] md:col-span-2 lg:col-span-1">
      <span className="absolute -top-4 left-5 inline-flex items-center gap-1.5 rounded-full bg-[#ffbf36] px-4 py-1 text-sm font-bold text-black">
        <Crown className="h-4 w-4" />{hasYearly ? 'แพ็กเกจของคุณ' : 'แนะนำสำหรับคนทำคอนเทนต์'}
      </span>
      <h3 className="text-xl font-bold text-white mt-3">สมาชิกรายปี</h3>
      {yearly ? (
        <div className="mt-3">
          {annualFirst ? (
            <>
              <p className="flex flex-wrap items-baseline gap-2">
                <strong className="text-4xl font-extrabold text-[#ffbf36]">฿{baht(yearly.subtotal)}</strong>
                <span className="text-gray-200">/ปี</span>
              </p>
              <p className="mt-1 text-sm text-gray-200">เฉลี่ย ฿{baht(yearly.subtotal / 12)} ต่อเดือน เมื่อชำระรายปี</p>
            </>
          ) : (
            <>
              <p className="flex flex-wrap items-baseline gap-2">
                <span className="text-lg text-gray-400 line-through">฿{baht(perMonthOfYearly(yearly.subtotal * 2))}</span>
                <strong className="text-4xl font-extrabold text-[#ffbf36]">฿{baht(perMonthOfYearly(yearly.subtotal))}</strong>
                <span className="text-gray-300">/เดือน</span>
                <span className="rounded-md bg-red-500/20 px-2 py-1 text-sm font-medium text-red-400">-50%</span>
              </p>
              <p className="mt-1 text-sm text-gray-200">ชำระเป็นรายปี ฿{baht(yearly.subtotal)}</p>
            </>
          )}
          {showTotal && <p className="mt-1 text-sm text-gray-200">รวม VAT ฿{baht(yearly.total)}</p>}
          {saving > 0 && <p className="mt-1 text-sm text-green-400">ประหยัด ฿{baht(saving)} ต่อปี เทียบจ่ายรายเดือน</p>}
        </div>
      ) : <p className="mt-3 text-gray-300">ดูราคาล่าสุดที่หน้าสมัครรายปี</p>}
      <ul className="my-5 space-y-3 text-white flex-1">
        {benefits.map(benefit => (
          <li className="flex items-start gap-2" key={benefit}><Check className="h-5 w-5 text-amber-300 mt-0.5 shrink-0" />{benefit}</li>
        ))}
      </ul>
      <Link to="/programs" className="mb-5 inline-flex items-center gap-1.5 self-start text-sm font-semibold text-amber-300 underline underline-offset-4 hover:text-amber-100">
        ดูโปรแกรมทั้งหมด <ArrowRight className="h-4 w-4" />
      </Link>
      <Button asChild className="min-h-12 h-auto whitespace-normal bg-gradient-to-r from-[#ffda50] via-[#ffbe24] to-[#ff9a1f] text-black font-extrabold shadow-[0_0_28px_-8px_rgba(255,179,0,0.55)] hover:brightness-110 w-full text-base">
        <Link to={hasYearly ? '/programs' : yearlyLink} onClick={onCheckoutClick}>
          {hasYearly ? 'เปิดคลังโปรแกรมของฉัน' : 'สมัครรายปี ใช้ได้ทุกโปรแกรม'}<ArrowRight className="ml-2 w-4 h-4 shrink-0" />
        </Link>
      </Button>
    </div>
  );
}
