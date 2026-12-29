import { useEffect, useState } from 'react';
import { Check, Loader2, Search } from 'lucide-react';
import { toast } from 'sonner';
import { api, type ApprovableProductDto } from '@/lib/api';
import { formatCurrency } from '@/lib/currency';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';

/**
 * เปิดสิทธิ์ และแก้สิทธิ์ที่เปิดผิด ของคอร์ส / Tip / โปรแกรมที่ขายแยก ให้ลูกค้าคนหนึ่ง (/admin ▸ Users ▸ ⋮)
 * ติ๊ก = อนุมัติ (ยอดขายตามยอดในแถว) · เอาติ๊กออก = ยกเลิกรายการที่แอดมินเคยอนุมัติ — กติกาอยู่ฝั่ง server (services/adminProductApproval.ts)
 */
interface Props {
  /** null = ปิดอยู่ */
  user: { id: number; email: string } | null;
  onClose: () => void;
  onSlip: (url: string) => void;
}

const GROUPS = [
  { type: 'program', label: 'โปรแกรม' },
  { type: 'course', label: 'คอร์ส' },
  { type: 'tip', label: 'Tip' },
] as const;

const thb = (amount: number) => formatCurrency(amount, 'THB');

const sumAmount = (items: Array<{ amount: number }>) => items.reduce((sum, p) => sum + p.amount, 0);

function stateNote({ state, slip_url, can_cancel }: ApprovableProductDto, changed: boolean): { text: string; className: string } | null {
  switch (state) {
    case 'owned':
      if (changed) return { text: 'จะยกเลิกสิทธิ์', className: 'text-red-400' };
      return { text: can_cancel ? 'มีสิทธิ์แล้ว' : 'มีสิทธิ์แล้ว · ลูกค้าซื้อเองผ่านเว็บ', className: 'text-green-400' };
    case 'member': return { text: 'ดูได้จากสมาชิก', className: 'text-blue-400' };
    case 'pending': return { text: slip_url ? 'ส่งสลิปแล้ว รอตรวจ' : 'สั่งซื้อไว้ รอตรวจ', className: 'text-yellow-400' };
    case 'rejected': return { text: 'เคยถูกปฏิเสธหรือเพิกถอน', className: 'text-red-400' };
    default: return null;
  }
}

export default function ApproveProductsDialog({ user, onClose, onSlip }: Props) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.getUserProducts>> | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  /** รายการที่แอดมินกดเปลี่ยน: ยังไม่มีสิทธิ์ → จะอนุมัติ · มีสิทธิ์แล้ว → จะยกเลิก */
  const [changed, setChanged] = useState<ReadonlySet<number>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [search, setSearch] = useState('');
  const [saving, setSaving] = useState(false);
  const userId = user?.id;

  useEffect(() => {
    if (userId == null) return;
    let current = true;
    setData(null);
    setFailed(false);
    setChanged(new Set());
    setConfirming(false);
    setSearch('');
    api.getUserProducts(userId)
      .then((loaded) => { if (current) setData(loaded); })
      .catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [userId, reload]);

  const toggle = (id: number) => setChanged((prev) => {
    const next = new Set(prev);
    if (!next.delete(id)) next.add(id);
    return next;
  });

  const products = data?.products ?? [];
  const adding = products.filter((p) => changed.has(p.id) && p.state !== 'owned');
  const cancelling = products.filter((p) => changed.has(p.id) && p.state === 'owned');

  const save = async () => {
    if (userId == null) return;
    setConfirming(false);
    setSaving(true);
    try {
      const { approved, skipped, cancelled } = await api.saveUserProducts(
        userId, adding.map((p) => p.id), cancelling.map((p) => p.id));
      // skipped / ยกเลิกได้น้อยกว่าที่สั่ง = แอดมินอีกคนทำไปก่อน หรือคำขอแรกสำเร็จแต่คำตอบหลุด แล้ว api ยิงซ้ำให้
      const alreadyCancelled = cancelling.length - cancelled.length;
      toast.success([
        approved.length > 0 && `อนุมัติแล้ว ${approved.length} รายการ บันทึกยอดขาย ${thb(sumAmount(approved))}`,
        cancelled.length > 0 && `ยกเลิกแล้ว ${cancelled.length} รายการ หักยอดขาย ${thb(sumAmount(cancelled))}`,
        skipped.length > 0 && `${skipped.length} รายการอนุมัติไว้แล้ว ไม่บันทึกยอดซ้ำ`,
        alreadyCancelled > 0 && `${alreadyCancelled} รายการยกเลิกไว้แล้ว`,
      ].filter(Boolean).join(' · '));
      const clawback = cancelled.reduce((sum, p) => sum + p.clawback, 0);
      if (clawback > 0) {
        toast.warning(`รายการที่ยกเลิกเคยโอนค่าคอมให้คนแนะนำไปแล้ว ${thb(clawback)} ต้องตามคืนเอง`, { duration: 15000 });
      }
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'บันทึกไม่สำเร็จ');
      setReload((n) => n + 1); // แสดงสถานะล่าสุดจริง — คำขออาจสำเร็จไปแล้วแต่คำตอบหลุดกลางทาง
    } finally {
      setSaving(false);
    }
  };

  const query = search.trim().toLowerCase();
  const visible = products.filter((p) => p.name.toLowerCase().includes(query));

  return (
    <Dialog open={!!user} onOpenChange={(open) => { if (!open && !saving) onClose(); }}>
      <DialogContent className="flex max-w-xl flex-col gap-0 p-0 sm:p-0">
        <DialogHeader className="space-y-3 border-b border-border p-4 text-left sm:px-6">
          <div className="space-y-1 pr-6">
            <DialogTitle>อนุมัติ / แก้ไขคอร์ส โปรแกรม</DialogTitle>
            <DialogDescription className="break-all">{user?.email}</DialogDescription>
          </div>
          {data?.membership.active && (
            <p className="rounded-md bg-blue-500/10 px-3 py-2 text-xs text-blue-300">
              {data.membership.isYearly
                ? 'ลูกค้าคนนี้เป็นสมาชิกรายปีอยู่ ดูได้ทุกคอร์สและใช้ได้ทุกโปรแกรมแล้ว'
                : 'ลูกค้าคนนี้เป็นสมาชิกอยู่ ดูได้ทุกคอร์สแล้ว แต่โปรแกรมต้องซื้อแยก'}
            </p>
          )}
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="ค้นหาชื่อคอร์ส / โปรแกรม"
              aria-label="ค้นหาชื่อคอร์ส / โปรแกรม"
              className="pl-9"
            />
          </div>
        </DialogHeader>

        <div className="h-[45dvh] overflow-y-auto px-2 py-3 sm:px-4">
          {failed ? (
            <div className="flex flex-col items-center gap-3 py-10 text-sm text-muted-foreground">
              โหลดรายการไม่สำเร็จ
              <Button variant="outline" size="sm" onClick={() => setReload((n) => n + 1)}>ลองใหม่</Button>
            </div>
          ) : !data ? (
            <div className="flex justify-center py-10">
              <Loader2 className="h-6 w-6 animate-spin text-[#FFB300]" />
            </div>
          ) : visible.length === 0 ? (
            <p className="py-10 text-center text-sm text-muted-foreground">ไม่พบรายการที่ค้นหา</p>
          ) : GROUPS.map(({ type, label }) => {
            const items = visible.filter((p) => p.content_type === type);
            return items.length > 0 && (
              <section key={type} className="mb-3">
                <h3 className="px-2 pb-1 text-xs font-medium text-muted-foreground">{label}</h3>
                {items.map((p) => (
                  <ProductRow key={p.id} product={p} changed={changed.has(p.id)} disabled={saving} onToggle={toggle} onSlip={onSlip} />
                ))}
              </section>
            );
          })}
        </div>

        <div className="flex flex-col gap-3 border-t border-border p-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="text-sm">
            {changed.size === 0 && <p className="text-muted-foreground">ติ๊กเพื่ออนุมัติ เอาติ๊กออกเพื่อยกเลิก</p>}
            {adding.length > 0 && (
              <p>
                อนุมัติ {adding.length} รายการ <span className="font-semibold text-[#FFB300]">{thb(sumAmount(adding))}</span>
                <span className="text-muted-foreground"> (บันทึกเป็นยอดขาย)</span>
              </p>
            )}
            {cancelling.length > 0 && (
              <p>ยกเลิก {cancelling.length} รายการ <span className="font-semibold text-red-400">-{thb(sumAmount(cancelling))}</span></p>
            )}
          </div>
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose} disabled={saving} className="flex-1 sm:flex-none">ปิด</Button>
            <Button
              onClick={() => (cancelling.length > 0 ? setConfirming(true) : save())}
              disabled={saving || changed.size === 0}
              className="flex-1 bg-[#FFB300] text-black hover:bg-[#FF9D00] sm:flex-none"
            >
              {saving && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}
              {cancelling.length > 0 ? 'บันทึกการแก้ไข' : adding.length > 0 ? `อนุมัติ ${adding.length} รายการ` : 'อนุมัติ'}
            </Button>
          </div>
        </div>

        <AlertDialog open={confirming} onOpenChange={setConfirming}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>ยกเลิกสิทธิ์ {cancelling.length} รายการ?</AlertDialogTitle>
              <AlertDialogDescription asChild>
                <div className="space-y-3 text-left">
                  <p className="break-all">{user?.email} จะใช้รายการนี้จากการซื้อไม่ได้อีก</p>
                  <ChangeList items={cancelling} sign="-" />
                  {adding.length > 0 && (
                    <>
                      <p>และอนุมัติแทน</p>
                      <ChangeList items={adding} sign="+" />
                    </>
                  )}
                  {cancelling.some((p) => p.slip_url || p.refcode) && (
                    <p>รายการที่ลูกค้าเคยส่งสลิปหรือใช้โค้ดจะกลับไปรอตรวจ</p>
                  )}
                  <p>ยอดขายของรายการที่ยกเลิกจะหายจากรายงานรายได้ และค่าคอมของคนแนะนำถูกยกเลิกด้วย</p>
                </div>
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>กลับไปแก้</AlertDialogCancel>
              <AlertDialogAction onClick={save} className="bg-red-600 bg-none text-white shadow-none hover:bg-red-700 hover:shadow-none">ยืนยัน</AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </DialogContent>
    </Dialog>
  );
}

function ChangeList({ items, sign }: { items: ApprovableProductDto[]; sign: '+' | '-' }) {
  return (
    <ul className="space-y-1 rounded-md bg-muted px-3 py-2 text-foreground">
      {items.map((p) => (
        <li key={p.id} className="flex justify-between gap-3">
          <span className="min-w-0 break-words">{p.name}</span>
          <span className={`shrink-0 tabular-nums ${sign === '-' ? 'text-red-400' : 'text-[#FFB300]'}`}>{sign}{thb(p.amount)}</span>
        </li>
      ))}
    </ul>
  );
}

function ProductRow({ product, changed, disabled, onToggle, onSlip }: {
  product: ApprovableProductDto;
  /** แอดมินกดเปลี่ยนจากสถานะปัจจุบัน */
  changed: boolean;
  disabled: boolean;
  onToggle: (id: number) => void;
  onSlip: (url: string) => void;
}) {
  const { id, name, amount, state, slip_url, refcode, code_owner, can_cancel } = product;
  const owned = state === 'owned';
  const locked = owned && !can_cancel;
  const note = stateNote(product, changed);
  const inputId = `approve-product-${id}`;
  return (
    <div className={`flex items-start gap-3 rounded-md px-2 py-2 text-sm ${changed ? (owned ? 'bg-red-500/10' : 'bg-[#FFB300]/10') : locked ? '' : 'hover:bg-muted'}`}>
      {locked
        ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-green-400" aria-hidden />
        : <Checkbox id={inputId} checked={owned !== changed} disabled={disabled} onCheckedChange={() => onToggle(id)} className="mt-0.5" />}
      <div className="min-w-0 flex-1">
        <label htmlFor={locked ? undefined : inputId} className={`block break-words ${locked ? 'text-muted-foreground' : 'cursor-pointer'}`}>
          {name}
        </label>
        {note && (
          <p className={`mt-0.5 text-xs ${note.className}`}>
            {note.text}
            {slip_url && !owned && (
              <button type="button" onClick={() => onSlip(slip_url)} className="ml-2 text-foreground underline underline-offset-2 hover:text-[#FFB300]">
                ดูสลิป
              </button>
            )}
          </p>
        )}
        {refcode && !owned && (
          <p className="mt-0.5 break-all text-xs text-muted-foreground">
            🎟️ {[refcode, code_owner].filter(Boolean).join(' · ')}
          </p>
        )}
      </div>
      {owned
        ? changed && <span className="shrink-0 tabular-nums text-red-400">-{thb(amount)}</span>
        : <span className="shrink-0 tabular-nums">{thb(amount)}</span>}
    </div>
  );
}
