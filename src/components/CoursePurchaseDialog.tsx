import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import CoursePrice from '@/components/CoursePrice';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Copy, Loader2, ShoppingCart, Upload } from 'lucide-react';
import { PAYMENT_ACCOUNT } from '@/lib/paymentAccount';
import { VAT_RATE } from '@/lib/pricing';

// กล่องซื้อคอร์ส (โค้ดส่วนลด/ผู้แนะนำ + ยอดโอน + อัปโหลดสลิป → POST /api/enrollments/:courseId/enroll)
// ใช้ร่วมกัน: หน้าคอร์ส (pages/CourseDetail.tsx) และการ์ดซื้อตัวเต็มในหน้าโปรแกรม (components/programs/ProgramPurchaseCard.tsx)
// ผลลัพธ์ส่งกลับทาง onSubmitted — ผู้เรียกเลือกข้อความ/โหลดข้อมูลใหม่เอง (คอร์สปลดล็อกบท · โปรแกรมบอกให้กดตรวจสิทธิ์ในแอป)
// 080: คอร์สที่เปิดตรวจสลิปอัตโนมัติ (Thunder) ผ่านแล้วได้ status 'approved' ทันที

const MAX_SLIP_BYTES = 10 * 1024 * 1024; // 10MB

export interface PurchasableCourse {
  id: number;
  name: string;
  price: number;
  discount_price: number | null;
  is_free?: boolean | null;
}

export interface PurchaseEnrollment {
  status: string;
  paid_amount?: number | string | null;
  refcode?: string | null;
}

export interface PurchaseResult {
  /** 'approved' = ตรวจสลิปผ่านอัตโนมัติ ปลดล็อกแล้ว · 'pending' = รอแอดมิน */
  status: 'approved' | 'pending';
  /** เคยส่งสลิปแล้ว (pending/rejected) แล้วส่งใหม่ */
  wasResubmit: boolean;
  /** มียอดต้องจ่าย (ไม่ใช่ลงทะเบียนฟรี) */
  paid: boolean;
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  course: PurchasableCourse;
  /** คำสั่งซื้อเดิมของบัญชีนี้ (ถ้ามี) — ใช้ prefill โค้ด + ยอดลดเดิมตอนส่งสลิปใหม่ */
  enrollment: PurchaseEnrollment | null;
  /** หัวกล่อง (ค่าเริ่มต้น: ซื้อคอร์สนี้ / ลงทะเบียนเรียนฟรี) */
  title?: string;
  /** คอร์ส/สินค้านี้เปิดตรวจสลิปอัตโนมัติ (080) — เปลี่ยนข้อความใต้ยอดโอนให้ตรงความจริง */
  autoApprove?: boolean;
  /** ราคาที่ตั้งไว้ยังไม่รวม VAT → ยอดโอน = ราคา (หลังโค้ด) + VAT 7% · ต้องตรงกับ server (chargesVat ใน courseSlipAutoApprove.ts) */
  addVat?: boolean;
  onSubmitted: (result: PurchaseResult) => void | Promise<void>;
}

const refReasonText = (reason?: string) =>
  reason === 'OWN_CODE' ? 'ใช้โค้ดของตัวเองไม่ได้'
    : reason === 'OWNER_INACTIVE' ? 'โค้ดนี้ใช้ไม่ได้ในขณะนี้ (เจ้าของโค้ดยังไม่ได้เป็นสมาชิก)'
    : reason === 'CODE_INACTIVE' ? 'โค้ดนี้ปิดใช้งานแล้ว'
    : 'ไม่พบโค้ดนี้';

const CoursePurchaseDialog = ({ open, onOpenChange, course, enrollment, title, autoApprove, addVat, onSubmitted }: Props) => {
  const [slipFile, setSlipFile] = useState<File | null>(null);
  const [slipPreview, setSlipPreview] = useState<string>('');
  const [submitting, setSubmitting] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  // โค้ดผู้แนะนำตอน checkout — valid แล้วราคาลด % (ตรวจกับ server ก่อนใช้)
  const [refCode, setRefCode] = useState('');
  const [refCheck, setRefCheck] = useState<{ valid: boolean; pct: number; reason?: string; code: string } | null>(null);
  const [refChecking, setRefChecking] = useState(false);

  // ฟรีตาม flag is_free (admin ติ๊ก) — ไม่มียอดโอน (แม้ตั้งราคาไว้) → ซ่อนช่องโค้ด/สลิป/ยอดโอนเอง
  const isFree = course.is_free === true;
  const buyAmount = isFree ? 0 : Number(course.discount_price ?? course.price) || 0;

  const validateCode = async (raw: string, silent = false) => {
    const code = raw.trim();
    if (!code) { setRefCheck(null); return null; }
    try {
      setRefChecking(true);
      const r = await api.validateRefcode(code);
      const state = { valid: r.valid, pct: r.discount_percent, reason: r.reason, code: code.toLowerCase() };
      setRefCheck(state);
      if (!silent) {
        if (r.valid) toast.success(`ใช้โค้ดสำเร็จ 🎉 ลด ${r.discount_percent}%`);
        else toast.error(refReasonText(r.reason));
      }
      return state;
    } catch {
      if (!silent) toast.error('ตรวจสอบโค้ดไม่สำเร็จ ลองใหม่อีกครั้ง');
      return null;
    } finally {
      setRefChecking(false);
    }
  };

  // เปิดกล่องทุกครั้ง = เริ่มใหม่ · prefill โค้ดที่เคยใช้กับคำสั่งซื้อนี้ (resubmit) มาก่อนโค้ดจากลิงก์แนะนำ
  useEffect(() => {
    if (!open) return;
    setSlipFile(null);
    setSlipPreview('');
    let prefill = enrollment?.refcode || '';
    if (!prefill) {
      try { prefill = localStorage.getItem('ts_ref') || ''; } catch { prefill = ''; }
    }
    setRefCode(prefill);
    setRefCheck(null);
    // auto-validate โค้ดที่ prefill — ให้ยอดโอนบนจอถูกตั้งแต่แรก ไม่ต้องรอกดใช้โค้ดเอง
    if (prefill.trim()) void validateCode(prefill, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // ยอดโอนจริง: โค้ด valid → คำนวณลดสด; ยังไม่ valid แต่คำสั่งซื้อเดิมบันทึกยอดลดไว้
  // (resubmit สลิป) → ใช้ยอดที่บันทึก (server คงค่าเดิมเมื่อไม่ส่งโค้ด) — สูตร round2 ตรงกับ server
  const storedPaid = enrollment && (enrollment.status === 'pending' || enrollment.status === 'rejected') && enrollment.paid_amount != null
    ? Number(enrollment.paid_amount)
    : null;
  const effectiveBuyAmount = refCheck?.valid
    ? Math.round(buyAmount * (1 - refCheck.pct / 100) * 100) / 100
    : (storedPaid ?? buyAmount);
  // VAT บวกหลังส่วนลด — round2 แบบเดียวกับ server withVat()
  const vatAmount = addVat ? Math.round(effectiveBuyAmount * VAT_RATE) / 100 : 0;
  const transferAmount = Math.round((effectiveBuyAmount + vatAmount) * 100) / 100;
  const baht = (n: number) => n.toLocaleString('th-TH', addVat ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : undefined);

  const handleSlipChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      toast.error('กรุณาเลือกไฟล์รูปภาพ');
      return;
    }
    if (file.size > MAX_SLIP_BYTES) {
      toast.error('ไฟล์ใหญ่เกิน 10MB');
      return;
    }
    setSlipFile(file);
    setSlipPreview(URL.createObjectURL(file));
  };

  const handleConfirm = async () => {
    if (buyAmount > 0 && !slipFile) {
      toast.error('กรุณาอัปโหลดสลิปการโอนเงิน');
      return;
    }
    // มีโค้ดในช่องแต่ยังไม่ validate (หรือแก้ข้อความหลัง validate) → ห้ามส่งเงียบๆ
    // ไม่ auto-apply เพราะยอดบนจอ/ยอดที่โอนไปแล้วอาจไม่ตรงกับยอดหลังลด
    const typed = refCode.trim().toLowerCase();
    if (typed && !(refCheck?.valid && refCheck.code === typed)) {
      toast.error('กดปุ่ม "ใช้โค้ด" เพื่อตรวจสอบโค้ดก่อน หรือลบโค้ดออกจากช่อง');
      return;
    }
    const wasResubmit = enrollment?.status === 'pending' || enrollment?.status === 'rejected';
    try {
      setSubmitting(true);
      const result = await api.enrollCourse(course.id, slipFile ?? undefined, refCheck?.valid ? refCheck.code : undefined);
      const status = (result as { status?: string } | null)?.status === 'approved' ? 'approved' : 'pending';
      onOpenChange(false);
      await onSubmitted({ status, wasResubmit, paid: buyAmount > 0 });
    } catch (error: any) {
      console.error('Failed to enroll:', error);
      // โค้ดใช้ไม่ได้/สลับโค้ดไม่ได้ → เคลียร์สถานะ ✅ ค้าง ไม่ให้ราคาลดโชว์ผิดๆ
      if (error?.errorCode === 'INVALID_REFCODE' || error?.errorCode === 'REFCODE_LOCKED') {
        setRefCheck(null);
      }
      toast.error(error?.message || 'ส่งคำขอไม่สำเร็จ');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!submitting) onOpenChange(o); }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ShoppingCart className="h-5 w-5 text-purple-400" />
            {title ?? (isFree ? 'ลงทะเบียนเรียนฟรี' : 'ซื้อคอร์สนี้')}
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-4">
          <div className="flex items-center justify-between rounded-md bg-gray-800/50 px-3 py-2.5">
            <span className="text-white text-sm font-medium">{course.name}</span>
            <CoursePrice price={course.price} discountPrice={course.discount_price} isFree={isFree} size="sm" />
          </div>

          {buyAmount > 0 && (
            <>
              {/* โค้ดส่วนลด: โค้ดผู้แนะนำ (เจ้าของได้ค่าคอม) หรือโค้ดส่วนลดของแอดมิน (069) — ช่องเดียวกัน ลด % เท่ากัน */}
              <div className="space-y-1.5">
                <p className="text-gray-300 text-xs font-medium">🎟️ โค้ดส่วนลด / โค้ดผู้แนะนำ (ถ้ามี)</p>
                <div className="flex gap-2">
                  <Input
                    value={refCode}
                    onChange={(e) => { setRefCode(e.target.value); setRefCheck(null); }}
                    placeholder="กรอกโค้ดเพื่อรับส่วนลด"
                    className="h-11 md:h-9 font-mono"
                    maxLength={20}
                    autoCapitalize="none"
                    disabled={submitting}
                  />
                  <Button
                    variant="outline"
                    onClick={() => void validateCode(refCode)}
                    disabled={refChecking || !refCode.trim() || submitting}
                    className="h-11 md:h-9 text-xs shrink-0 border-purple-500/40 text-purple-300 hover:bg-purple-500/10"
                  >
                    {refChecking ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'ใช้โค้ด'}
                  </Button>
                </div>
                {refCheck?.valid && (
                  <p className="text-green-400 text-xs">
                    ✅ ใช้โค้ดแล้ว ลด {refCheck.pct}% (−฿{(buyAmount - effectiveBuyAmount).toLocaleString()})
                  </p>
                )}
                {refCheck && !refCheck.valid && (
                  <p className="text-red-400 text-xs">
                    ❌ {refCheck.reason ? refReasonText(refCheck.reason) : 'ไม่พบโค้ดนี้ ตรวจสอบอีกครั้ง'}
                  </p>
                )}
              </div>

              {/* บัญชีรับโอน — ชุดเดียวกับหน้าสมัครสมาชิก (lib/paymentAccount.ts) */}
              <div className="rounded-lg border border-green-500/20 bg-green-500/5 px-3 py-2.5 space-y-1">
                <p className="text-green-300 text-xs font-semibold">โอนเงินเข้าบัญชี · {PAYMENT_ACCOUNT.bankTh}</p>
                <p className="text-gray-300 text-xs">{PAYMENT_ACCOUNT.nameTh}</p>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-green-400 font-bold tracking-wider">{PAYMENT_ACCOUNT.accountNo}</span>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 text-xs border-green-500/30 text-green-400 hover:bg-green-500/10"
                    onClick={() => {
                      void navigator.clipboard.writeText(PAYMENT_ACCOUNT.accountNo.replace(/-/g, ''));
                      toast.success('คัดลอกเลขบัญชีแล้ว');
                    }}
                  >
                    <Copy className="h-3 w-3 mr-1" />คัดลอก
                  </Button>
                </div>
              </div>

              {/* สรุปยอด — แจงทีละบรรทัด จบที่ยอดโอนตัวใหญ่ */}
              <div className="rounded-lg border border-white/10 bg-gray-800/40 px-4 py-3 text-sm">
                <div className="flex justify-between text-gray-300"><span>ราคาสินค้า</span><span>฿{baht(buyAmount)}</span></div>
                {effectiveBuyAmount !== buyAmount && (
                  <div className="flex justify-between text-green-400"><span>ส่วนลดจากโค้ด</span><span>−฿{baht(Math.round((buyAmount - effectiveBuyAmount) * 100) / 100)}</span></div>
                )}
                {addVat && (
                  <div className="flex justify-between text-gray-300"><span>VAT {VAT_RATE}%</span><span>+฿{baht(vatAmount)}</span></div>
                )}
                <div className="flex justify-between items-baseline border-t border-white/10 mt-2 pt-2">
                  <span className="text-white font-semibold">ยอดที่ต้องโอน</span>
                  <span className="text-2xl font-extrabold text-[#ffb300]">฿{baht(transferAmount)}</span>
                </div>
              </div>
              <p className="text-gray-400 text-xs">
                โอนยอดนี้ แล้วอัปโหลดสลิปด้านล่าง{autoApprove ? ' — ระบบตรวจสลิปอัตโนมัติ ผ่านแล้วใช้ได้ทันที' : ' เพื่อให้แอดมินตรวจสอบ'}
              </p>
              {storedPaid != null && !refCheck?.valid && enrollment?.refcode && (
                <p className="text-green-400/80 text-xs">
                  🎟️ คำสั่งซื้อนี้ใช้โค้ด <span className="font-mono">{enrollment.refcode}</span> ไปแล้ว — ยอดโอนตามส่วนลดเดิม
                </p>
              )}

              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={handleSlipChange}
              />

              {slipPreview ? (
                <div className="space-y-2">
                  <div className="flex items-center justify-center bg-gray-900 rounded-lg p-3">
                    <img src={slipPreview} alt="สลิปการโอนเงิน" className="max-h-72 max-w-full object-contain rounded" />
                  </div>
                  <Button variant="outline" onClick={() => fileInputRef.current?.click()} className="w-full">
                    <Upload className="h-4 w-4 mr-2" />
                    เลือกรูปอื่น
                  </Button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="w-full flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed border-gray-700 hover:border-purple-500/50 bg-gray-800/30 py-8 transition-colors"
                >
                  <Upload className="h-7 w-7 text-gray-400" />
                  <span className="text-gray-300 text-sm">อัปโหลดสลิปการโอนเงิน</span>
                  <span className="text-gray-500 text-xs">รูปภาพ ขนาดไม่เกิน 10MB</span>
                </button>
              )}
            </>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={submitting}>
            ยกเลิก
          </Button>
          <Button onClick={handleConfirm} disabled={submitting} className="bg-purple-600 hover:bg-purple-700">
            {submitting && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            ยืนยัน
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

export default CoursePurchaseDialog;
