import { useEffect, useState } from 'react';
import { Check, Loader2, Search } from 'lucide-react';
import { toast } from 'sonner';
import { api, type ApprovableProductDto } from '@/lib/api';
import { formatCurrency } from '@/lib/currency';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';

/**
 * เปิดสิทธิ์คอร์ส / Tip / โปรแกรมที่ขายแยก ให้ลูกค้าคนหนึ่ง (/admin ▸ Users ▸ ⋮)
 * ทุกรายการที่อนุมัติ = ยอดขาย ตามยอดที่โชว์ในแถว — กติกาอยู่ฝั่ง server (services/adminProductApproval.ts)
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

function stateNote({ state, slip_url }: ApprovableProductDto): { text: string; className: string } | null {
  switch (state) {
    case 'owned': return { text: 'มีสิทธิ์แล้ว', className: 'text-green-400' };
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
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set());
  const [search, setSearch] = useState('');
  const [saving, setSaving] = useState(false);
  const userId = user?.id;

  useEffect(() => {
    if (userId == null) return;
    let current = true;
    setData(null);
    setFailed(false);
    setSelected(new Set());
    setSearch('');
    api.getUserProducts(userId)
      .then((loaded) => { if (current) setData(loaded); })
      .catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [userId, reload]);

  const toggle = (id: number) => setSelected((prev) => {
    const next = new Set(prev);
    if (!next.delete(id)) next.add(id);
    return next;
  });

  const approve = async () => {
    if (userId == null) return;
    setSaving(true);
    try {
      const { approved, skipped } = await api.approveUserProducts(userId, [...selected]);
      // skipped = แอดมินอีกคนอนุมัติไปก่อน หรือคำขอแรกสำเร็จแต่คำตอบหลุด แล้ว api ยิงซ้ำให้
      toast.success([
        approved.length > 0 && `อนุมัติแล้ว ${approved.length} รายการ บันทึกยอดขาย ${thb(approved.reduce((sum, p) => sum + p.amount, 0))}`,
        skipped.length > 0 && `${skipped.length} รายการอนุมัติไว้แล้ว ไม่บันทึกยอดซ้ำ`,
      ].filter(Boolean).join(' · '));
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'อนุมัติไม่สำเร็จ');
      setReload((n) => n + 1); // แสดงสถานะล่าสุดจริง — คำขออาจสำเร็จไปแล้วแต่คำตอบหลุดกลางทาง
    } finally {
      setSaving(false);
    }
  };

  const products = data?.products ?? [];
  const query = search.trim().toLowerCase();
  const visible = products.filter((p) => p.name.toLowerCase().includes(query));
  const total = products.reduce((sum, p) => (selected.has(p.id) ? sum + p.amount : sum), 0);

  return (
    <Dialog open={!!user} onOpenChange={(open) => { if (!open && !saving) onClose(); }}>
      <DialogContent className="flex max-w-xl flex-col gap-0 p-0 sm:p-0">
        <DialogHeader className="space-y-3 border-b border-border p-4 text-left sm:px-6">
          <div className="space-y-1 pr-6">
            <DialogTitle>อนุมัติคอร์ส / โปรแกรม</DialogTitle>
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
                  <ProductRow key={p.id} product={p} checked={selected.has(p.id)} disabled={saving} onToggle={toggle} onSlip={onSlip} />
                ))}
              </section>
            );
          })}
        </div>

        <div className="flex flex-col gap-3 border-t border-border p-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <p className="text-sm">
            รวม <span className="font-semibold text-[#FFB300]">{thb(total)}</span>
            <span className="text-muted-foreground"> (บันทึกเป็นยอดขาย)</span>
          </p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose} disabled={saving} className="flex-1 sm:flex-none">ยกเลิก</Button>
            <Button
              onClick={approve}
              disabled={saving || selected.size === 0}
              className="flex-1 bg-[#FFB300] text-black hover:bg-[#FF9D00] sm:flex-none"
            >
              {saving && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}
              {selected.size > 0 ? `อนุมัติ ${selected.size} รายการ` : 'อนุมัติ'}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function ProductRow({ product, checked, disabled, onToggle, onSlip }: {
  product: ApprovableProductDto;
  checked: boolean;
  disabled: boolean;
  onToggle: (id: number) => void;
  onSlip: (url: string) => void;
}) {
  const { id, name, amount, state, slip_url, refcode, code_owner } = product;
  const owned = state === 'owned';
  const note = stateNote(product);
  const inputId = `approve-product-${id}`;
  return (
    <div className={`flex items-start gap-3 rounded-md px-2 py-2 text-sm ${checked ? 'bg-[#FFB300]/10' : owned ? '' : 'hover:bg-muted'}`}>
      {owned
        ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-green-400" aria-hidden />
        : <Checkbox id={inputId} checked={checked} disabled={disabled} onCheckedChange={() => onToggle(id)} className="mt-0.5" />}
      <div className="min-w-0 flex-1">
        <label htmlFor={owned ? undefined : inputId} className={`block break-words ${owned ? 'text-muted-foreground' : 'cursor-pointer'}`}>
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
      {!owned && <span className="shrink-0 tabular-nums">{thb(amount)}</span>}
    </div>
  );
}
