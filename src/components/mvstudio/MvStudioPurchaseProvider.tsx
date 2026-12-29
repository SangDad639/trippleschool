import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { api, type MvStudioProduct } from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { getProgram } from '@/components/programs/programsData';
import { track } from '@/lib/track';
import CoursePurchaseDialog, { type PurchaseResult } from '@/components/CoursePurchaseDialog';

// สถานะการซื้อ MV Studio ใช้ร่วมกันทั้งหน้า — ปุ่มซื้อหลายจุด (hero / การ์ดราคา / แถบล่างมือถือ)
// เปิดกล่องซื้อกล่องเดียวกัน (CoursePurchaseDialog) ที่ render ไว้ที่นี่ที่เดียว
//   สินค้า = แถว courses ชนิด 'program' (081) · GET /api/mvstudio/product คืนราคา/สถานะ/owned
//   owned = ซื้อแล้ว / สมาชิกรายปี / แอดมิน (กติกาเดียวกับแอป) · หลังซื้อ ปุ่มซื้อกลายเป็นปุ่มดาวน์โหลด

export type MvStudioBuyState = 'loading' | 'unavailable' | 'owned' | 'approved' | 'pending' | 'rejected' | 'buy';

interface Ctx {
  product: MvStudioProduct | null;
  state: MvStudioBuyState;
  /** ราคาที่ต้องจ่ายจริง (ส่วนลดถ้ามี) — null ตอนยังโหลด/ยังไม่เปิดขาย */
  price: number | null;
  loggedIn: boolean;
  /** source = ปุ่มไหนถูกกด (hero / pricing / sticky / final) — ใช้วัดผล */
  openBuy: (source: string) => void;
}

const MvStudioPurchaseContext = createContext<Ctx | null>(null);

export function useMvStudioPurchase(): Ctx {
  const ctx = useContext(MvStudioPurchaseContext);
  if (!ctx) throw new Error('useMvStudioPurchase must be used inside <MvStudioPurchaseProvider>');
  return ctx;
}

type PurchaseProps = { children: ReactNode; program?: 'mv-studio' | 'vdo-eng-post' | 'affiliate-link-post' | 'shopee-affiliate-auto' };

export function MvStudioPurchaseProvider({ children, program = 'mv-studio' }: PurchaseProps) {
  const { user } = useAuth();
  return <PurchaseSession key={program + ':' + (user?.id ?? 'guest')} program={program}>{children}</PurchaseSession>;
}

function PurchaseSession({ children, program = 'mv-studio' }: PurchaseProps) {
  const productName = getProgram(program)!.name;
  const prefix = { 'mv-studio': 'mvs', 'vdo-eng-post': 'amp', 'affiliate-link-post': 'alp', 'shopee-affiliate-auto': 'saa' }[program];
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useAuth();
  const [product, setProduct] = useState<MvStudioProduct | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [justApproved, setJustApproved] = useState(false);

  const load = useCallback(async () => {
    try {
      setFailed(false);
      setProduct(await (program === 'mv-studio' ? api.getMvStudioProduct() : api.getPostProduct(program)));
    } catch (error) {
      console.error('Failed to load program product:', error);
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, [program]);

  // ล็อกอิน/ออกจากระบบแล้วสถานะเปลี่ยน → โหลดใหม่ (ครั้งเดียวต่อหน้า ไม่ใช่ต่อปุ่ม)
  useEffect(() => {
    void load();
  }, [load, user?.id]);

  useEffect(() => {
    if (program !== 'mv-studio' || !user) return;
    const recheck = () => { void load(); };
    window.addEventListener('focus', recheck);
    return () => window.removeEventListener('focus', recheck);
  }, [load, program, user]);

  const price = product ? Number(product.discountPrice ?? product.price) : null;

  const openBuy = useCallback((source: string) => {
    track(prefix + '_cta_click', { source, logged_in: !!user });
    if (!user) {
      track(prefix + '_login_redirect', { source });
      navigate(`/login?redirect=${encodeURIComponent(location.pathname)}`);
      return;
    }
    if (!product) return;
    track(prefix + '_dialog_open', { source }, { event: 'InitiateCheckout' });
    setDialogOpen(true);
  }, [user, product, navigate, location.pathname, prefix]);

  const handlePurchased = async (result: PurchaseResult) => {
    track(prefix + '_slip_submit', { resubmit: result.wasResubmit }, { event: 'AddPaymentInfo' });
    if (result.status === 'approved') {
      setJustApproved(true);
      track(prefix + '_auto_approved', { value: price ?? 0, currency: 'THB' }, { event: 'Purchase' });
      toast.success('ชำระเงินสำเร็จ ดาวน์โหลดได้เลย');
    } else {
      toast.success('ส่งสลิปแล้ว รอแอดมินตรวจสอบ');
    }
    await load();
  };

  const status = product?.enrollment?.status ?? null;
  const state: MvStudioBuyState = loading ? 'loading'
    : failed || !product ? 'unavailable'
    : justApproved ? 'approved'
    : product.owned ? 'owned'
    : status === 'pending' ? 'pending'
    : status === 'rejected' ? 'rejected'
    : 'buy';

  const value = useMemo<Ctx>(() => ({ product, state, price, loggedIn: !!user, openBuy }),
    [product, state, price, user, openBuy]);

  return (
    <MvStudioPurchaseContext.Provider value={value}>
      {children}
      {user && product && (
        <CoursePurchaseDialog
          open={dialogOpen}
          onOpenChange={setDialogOpen}
          title={'ซื้อ ' + productName}
          course={{
            id: product.courseId,
            name: product.name,
            price: product.price,
            discount_price: product.discountPrice,
            is_free: product.isFree,
          }}
          enrollment={product.enrollment}
          autoApprove={product.autoApprove}
          addVat
          onSubmitted={handlePurchased}
        />
      )}
    </MvStudioPurchaseContext.Provider>
  );
}
