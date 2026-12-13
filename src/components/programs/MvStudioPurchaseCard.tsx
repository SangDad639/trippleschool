import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { api, type MvStudioProduct } from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import CoursePrice from '@/components/CoursePrice';
import CoursePurchaseDialog, { type PurchaseResult } from '@/components/CoursePurchaseDialog';
import { Button } from '@/components/ui/button';
import { CheckCircle2, Clock, Crown, Loader2, LogIn, ShoppingCart, Upload, XCircle } from 'lucide-react';

// แถบซื้อ "MV Studio ตัวเต็ม" ใต้การ์ดโปรแกรม (pages/ProgramDetail.tsx · footer: 'purchase')
//   สินค้าคือแถว courses ชนิด 'program' (migration 081) → ซื้อด้วยกล่องเดียวกับหน้าคอร์ส (components/CoursePurchaseDialog.tsx)
//   สถานะ/ราคาอ่านจาก GET /api/mvstudio/product — owned ใช้กติกาเดียวกับแอป (ซื้อแล้ว / สมาชิกรายปี / แอดมิน)
//   หลังซื้อ ผู้ใช้กดปุ่ม "↻ ซื้อแล้ว? ตรวจสิทธิ์" ในแอปเพื่อโหลดตัวเต็ม (แอปไม่ได้ถามเซิร์ฟเวอร์เองทันที)

const band = 'border-t border-gray-800 bg-[#FFB300]/5 px-6 py-4 flex flex-col sm:flex-row items-center gap-3';
const YEARLY_NOTE = 'สมาชิกรายปีใช้ตัวเต็มได้เลย ไม่ต้องซื้อเพิ่ม';

const MvStudioPurchaseCard = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useAuth();
  const [product, setProduct] = useState<MvStudioProduct | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  // ตรวจสลิปผ่านทันที (Thunder) — โชว์ข้อความสำเร็จค้างไว้จนกว่าจะออกจากหน้า
  const [justApproved, setJustApproved] = useState(false);

  const load = useCallback(async () => {
    try {
      setFailed(false);
      setProduct(await api.getMvStudioProduct());
    } catch (error) {
      console.error('Failed to load MV Studio product:', error);
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, []);

  // ล็อกอิน/ออกจากระบบแล้วสถานะเปลี่ยน → โหลดใหม่
  useEffect(() => {
    void load();
  }, [load, user?.id]);

  const handlePurchased = async (result: PurchaseResult) => {
    if (result.status === 'approved') {
      setJustApproved(true);
      toast.success('ชำระเงินสำเร็จ ปลดล็อกตัวเต็มแล้ว');
    } else {
      toast.success('ส่งสลิปแล้ว รอแอดมินตรวจสอบ');
    }
    await load();
  };

  const openBuy = () => {
    if (!user) {
      navigate(`/login?redirect=${encodeURIComponent(location.pathname)}`);
      return;
    }
    setDialogOpen(true);
  };

  if (loading) {
    return (
      <div className={band} data-testid="program-footer-purchase">
        <Loader2 className="h-4 w-4 animate-spin text-gray-500" />
      </div>
    );
  }

  // ยังไม่เปิดขาย / โหลดไม่ได้ — ไม่โชว์ปุ่มซื้อที่กดแล้วพัง
  if (failed || !product) {
    return (
      <div className={band} data-testid="program-footer-purchase">
        <p className="flex-1 text-sm text-yellow-200/90 text-center sm:text-left">
          <Crown className="inline h-4 w-4 mr-1.5 text-[#FFB300]" />
          ตัวเต็มเปิดขายเร็ว ๆ นี้ · {YEARLY_NOTE}
        </p>
      </div>
    );
  }

  const price = Number(product.discountPrice ?? product.price);
  const status = product.enrollment?.status ?? null;

  let body: ReactNode;
  if (justApproved) {
    body = (
      <p className="flex-1 text-sm text-green-300 text-center sm:text-left">
        <CheckCircle2 className="inline h-4 w-4 mr-1.5" />
        ปลดล็อกตัวเต็มแล้ว — เปิด MV Studio แล้วกด “↻ ซื้อแล้ว? ตรวจสิทธิ์”
      </p>
    );
  } else if (product.owned) {
    body = (
      <p className="flex-1 text-sm text-green-300 text-center sm:text-left">
        <CheckCircle2 className="inline h-4 w-4 mr-1.5" />
        คุณมีตัวเต็มแล้ว — เปิด MV Studio แล้วกด ↻ ตรวจสิทธิ์
      </p>
    );
  } else if (status === 'pending') {
    body = (
      <>
        <p className="flex-1 text-sm text-yellow-200/90 text-center sm:text-left">
          <Clock className="inline h-4 w-4 mr-1.5 text-[#FFB300]" />
          ส่งสลิปแล้ว รอแอดมินตรวจสอบ — อนุมัติแล้วเปิด MV Studio กด ↻ ตรวจสิทธิ์
        </p>
        <Button size="sm" variant="outline" onClick={openBuy} className="shrink-0 border-yellow-500/40 text-yellow-400 hover:bg-yellow-500/10">
          <Upload className="h-4 w-4 mr-1.5" />
          ส่งสลิปใหม่
        </Button>
      </>
    );
  } else {
    body = (
      <>
        <div className="flex-1 text-center sm:text-left space-y-0.5">
          {status === 'rejected' && (
            <p className="text-sm text-red-300">
              <XCircle className="inline h-4 w-4 mr-1.5" />
              สลิปไม่ผ่าน{product.enrollment?.rejection_reason ? `: ${product.enrollment.rejection_reason}` : ''} — ส่งใหม่ได้
            </p>
          )}
          <p className="text-sm text-yellow-200/90">
            <Crown className="inline h-4 w-4 mr-1.5 text-[#FFB300]" />
            ปลดล็อกตัวเต็ม {price.toLocaleString()} บาท จ่ายครั้งเดียว
            {product.autoApprove ? ' · ตรวจสลิปอัตโนมัติ ใช้ได้ทันที' : ''}
          </p>
          <p className="text-xs text-gray-400">{YEARLY_NOTE}</p>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <CoursePrice price={product.price} discountPrice={product.discountPrice} isFree={false} size="sm" />
          <Button size="sm" onClick={openBuy} className="bg-purple-600 hover:bg-purple-700">
            {user ? <ShoppingCart className="h-4 w-4 mr-1.5" /> : <LogIn className="h-4 w-4 mr-1.5" />}
            {user ? (status === 'rejected' ? 'ส่งสลิปใหม่' : 'ซื้อตัวเต็ม') : 'เข้าสู่ระบบเพื่อซื้อ'}
          </Button>
        </div>
      </>
    );
  }

  return (
    <>
      <div className={band} data-testid="program-footer-purchase">{body}</div>
      {user && (
        <CoursePurchaseDialog
          open={dialogOpen}
          onOpenChange={setDialogOpen}
          title="ปลดล็อก MV Studio ตัวเต็ม"
          course={{
            id: product.courseId,
            name: product.name,
            price: product.price,
            discount_price: product.discountPrice,
            is_free: product.isFree,
          }}
          enrollment={product.enrollment}
          onSubmitted={handlePurchased}
        />
      )}
    </>
  );
};

export default MvStudioPurchaseCard;
