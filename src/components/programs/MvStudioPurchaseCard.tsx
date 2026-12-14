import { CheckCircle2, Clock, Crown, Loader2, LogIn, ShoppingCart, Upload, XCircle } from 'lucide-react';
import CoursePrice from '@/components/CoursePrice';
import { Button } from '@/components/ui/button';
import { MvStudioPurchaseProvider, useMvStudioPurchase } from '@/components/mvstudio/MvStudioPurchaseProvider';

// แถบซื้อ "MV Studio ตัวเต็ม" แบบแถบเดียว (pages/ProgramDetail.tsx · footer: 'purchase')
//   หน้า /programs/mv-studio จริงใช้หน้าขาย pages/MvStudioLanding.tsx แล้ว — แถบนี้เหลือไว้สำหรับแม่แบบโปรแกรม
//   สถานะ/กล่องซื้ออยู่ใน MvStudioPurchaseProvider (ใช้ร่วมกับหน้าขาย)

const band = 'border-t border-gray-800 bg-[#FFB300]/5 px-6 py-4 flex flex-col sm:flex-row items-center gap-3';
const YEARLY_NOTE = 'สมาชิกรายปีใช้ตัวเต็มได้เลย ไม่ต้องซื้อเพิ่ม';

function Band() {
  const { state, product, price, loggedIn, openBuy } = useMvStudioPurchase();

  if (state === 'loading') {
    return <div className={band} data-testid="program-footer-purchase"><Loader2 className="h-4 w-4 animate-spin text-gray-500" /></div>;
  }
  if (state === 'unavailable' || !product) {
    return (
      <div className={band} data-testid="program-footer-purchase">
        <p className="flex-1 text-sm text-yellow-200/90 text-center sm:text-left">
          <Crown className="inline h-4 w-4 mr-1.5 text-[#FFB300]" />ตัวเต็มเปิดขายเร็ว ๆ นี้ · {YEARLY_NOTE}
        </p>
      </div>
    );
  }
  if (state === 'owned' || state === 'approved') {
    return (
      <div className={band} data-testid="program-footer-purchase">
        <p className="flex-1 text-sm text-green-300 text-center sm:text-left">
          <CheckCircle2 className="inline h-4 w-4 mr-1.5" />คุณมีตัวเต็มแล้ว — เปิด MV Studio แล้วกด “↻ ซื้อแล้ว? ตรวจสิทธิ์”
        </p>
      </div>
    );
  }
  if (state === 'pending') {
    return (
      <div className={band} data-testid="program-footer-purchase">
        <p className="flex-1 text-sm text-yellow-200/90 text-center sm:text-left">
          <Clock className="inline h-4 w-4 mr-1.5 text-[#FFB300]" />ส่งสลิปแล้ว รอแอดมินตรวจสอบ — อนุมัติแล้วเปิด MV Studio กด “↻ ซื้อแล้ว? ตรวจสิทธิ์”
        </p>
        <Button size="sm" variant="outline" onClick={() => openBuy('band')} className="shrink-0 border-yellow-500/40 text-yellow-400 hover:bg-yellow-500/10">
          <Upload className="h-4 w-4 mr-1.5" />ส่งสลิปใหม่
        </Button>
      </div>
    );
  }
  return (
    <div className={band} data-testid="program-footer-purchase">
      <div className="flex-1 text-center sm:text-left space-y-0.5">
        {state === 'rejected' && (
          <p className="text-sm text-red-300">
            <XCircle className="inline h-4 w-4 mr-1.5" />
            สลิปไม่ผ่าน{product.enrollment?.rejection_reason ? `: ${product.enrollment.rejection_reason}` : ''} — ส่งใหม่ได้
          </p>
        )}
        <p className="text-sm text-yellow-200/90">
          <Crown className="inline h-4 w-4 mr-1.5 text-[#FFB300]" />
          ปลดล็อกตัวเต็ม {price?.toLocaleString()} บาท จ่ายครั้งเดียว{product.autoApprove ? ' · ตรวจสลิปอัตโนมัติ ใช้ได้ทันที' : ''}
        </p>
        <p className="text-xs text-gray-400">{YEARLY_NOTE}</p>
      </div>
      <div className="flex items-center gap-3 shrink-0">
        <CoursePrice price={product.price} discountPrice={product.discountPrice} isFree={false} size="sm" />
        <Button size="sm" onClick={() => openBuy('band')} className="bg-purple-600 hover:bg-purple-700">
          {loggedIn ? <ShoppingCart className="h-4 w-4 mr-1.5" /> : <LogIn className="h-4 w-4 mr-1.5" />}
          {loggedIn ? (state === 'rejected' ? 'ส่งสลิปใหม่' : 'ซื้อตัวเต็ม') : 'เข้าสู่ระบบเพื่อซื้อ'}
        </Button>
      </div>
    </div>
  );
}

const MvStudioPurchaseCard = () => (
  <MvStudioPurchaseProvider>
    <Band />
  </MvStudioPurchaseProvider>
);

export default MvStudioPurchaseCard;
