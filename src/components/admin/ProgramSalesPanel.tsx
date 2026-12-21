import { useEffect, useState } from 'react';
import { ImageIcon, Loader2, RefreshCcw, Search, ShoppingBag } from 'lucide-react';
import { api } from '@/lib/api';
import { formatCurrency } from '@/lib/currency';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';

const ranges = [
  ['all', 'ตั้งแต่เริ่มขาย'], ['today', 'วันนี้'], ['yesterday', 'เมื่อวาน'],
  ['7d', '7 วัน'], ['30d', '30 วัน'], ['90d', '90 วัน'], ['1y', '1 ปี'],
] as const;

interface Sale {
  id: string;
  userId: number;
  email: string | null;
  productId: number;
  productName: string;
  checkoutAmount: number | null;
  amount: number | null;
  createdAt: string;
  source: 'admin' | 'autoapprove';
  adminEmail: string | null;
  slipUrl: string | null;
}

const thb = (amount: number) => formatCurrency(amount, 'THB');
const date = new Intl.DateTimeFormat('th-TH', {
  timeZone: 'Asia/Bangkok', dateStyle: 'medium', timeStyle: 'short',
});
const orderNo = (sale: Sale) => sale.id.replace(/^enrollment_/, '#');
const countBuyers = (sales: Sale[]) => new Set(sales.map(sale => sale.userId)).size;
const sum = (sales: Sale[]) => sales.reduce((n, sale) => n + Math.round((sale.amount ?? 0) * 100), 0) / 100;
const pageSize = 25;

export default function ProgramSalesPanel({ scope, initialRange, onSlip }: {
  scope: 'course' | 'program';
  initialRange: string;
  onSlip: (url: string) => void;
}) {
  const category = scope === 'course' ? 'คอร์ส' : 'โปรแกรม';
  const [range, setRange] = useState(initialRange);
  const [refresh, setRefresh] = useState(0);
  const [sales, setSales] = useState<Sale[] | null>(null);
  const [error, setError] = useState(false);
  const [product, setProduct] = useState<number | null>(null);
  const [search, setSearch] = useState('');
  const [limit, setLimit] = useState(pageSize);
  useEffect(() => {
    let current = true;
    setSales(null);
    setError(false);
    setLimit(pageSize);
    api.getAdminRevenueReport(range, scope).then(data => {
      if (!current) return;
      if (data.scope !== scope || !Array.isArray(data.transactions)) throw new Error('Missing sales report');
      setSales(data.transactions);
      setProduct(previous => data.transactions.some((sale: Sale) => sale.productId === previous) ? previous : null);
    }).catch(() => { if (current) setError(true); });
    return () => { current = false; };
  }, [scope, range, refresh]);

  const query = search.trim().toLowerCase();
  const matches = (sales ?? []).filter(sale => !query ||
    sale.email?.toLowerCase().includes(query) || orderNo(sale).includes(query));
  const groups = new Map<number, Sale[]>();
  for (const sale of sales ?? []) {
    const group = groups.get(sale.productId) ?? [];
    group.push(sale);
    groups.set(sale.productId, group);
  }
  const visible = product == null ? matches : matches.filter(sale => sale.productId === product);
  const missing = visible.filter(sale => sale.amount == null).length;
  const adminCount = visible.filter(sale => sale.source === 'admin').length;

  return (
    <Card>
      <CardHeader className="gap-3">
        <div className="flex items-center justify-between gap-2 flex-wrap pr-8">
          <CardTitle className="flex items-center gap-2">
            <ShoppingBag className="h-5 w-5 text-[#FFB300]" />ยอดขาย{category}
          </CardTitle>
          <Button size="sm" variant="outline" disabled={!sales && !error} onClick={() => setRefresh(n => n + 1)}>
            <RefreshCcw className="h-4 w-4 mr-1" />รีเฟรช
          </Button>
        </div>
        <p className="text-sm text-muted-foreground">เฉพาะรายการซื้อที่อนุมัติแล้ว · ไม่รวมสิทธิ์จากสมาชิก · เวลาไทย</p>
        <div className="flex flex-wrap gap-2">
          {ranges.map(([key, label]) => (
            <Button key={key} size="sm" variant="outline" aria-pressed={range === key}
              className={range === key ? 'bg-[#FFB300] text-black hover:bg-[#FFB300]/90 hover:text-black' : ''}
              onClick={() => { setRange(key); setProduct(null); }}>
              {label}
            </Button>
          ))}
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        {error ? <p role="alert">โหลดรายงานไม่สำเร็จ กรุณากดรีเฟรชอีกครั้ง</p>
          : !sales ? <div role="status" className="flex justify-center gap-2 py-8"><Loader2 className="animate-spin" /> กำลังโหลดรายการซื้อ</div>
          : sales.length === 0 ? <p className="text-center text-muted-foreground py-8">ไม่มีรายการซื้อ{category}ที่อนุมัติในช่วงนี้</p>
          : <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap gap-2">
                {[[null, sales], ...groups.entries()].map(([id, group]: [number | null, Sale[]]) => (
                  <Button key={id ?? 'all'} variant={product === id ? 'secondary' : 'outline'} size="sm"
                    aria-pressed={product === id} className={`h-auto min-h-9 whitespace-normal break-words ${product === id ? 'ring-1 ring-[#FFB300]' : ''}`}
                    onClick={() => { setProduct(id); setLimit(pageSize); }}>
                    {id == null ? `ทุก${category}` : group[0].productName} · {group.length}
                  </Button>
                ))}
              </div>
              <div className="relative w-full sm:w-72">
                <Search className="absolute top-3 left-3 h-4 w-4 text-muted-foreground" />
                <Input type="search" aria-label="ค้นหาอีเมลหรือเลขรายการ" placeholder="ค้นหาอีเมลหรือเลขรายการ"
                  value={search} className="pl-9" onChange={e => { setSearch(e.target.value); setLimit(pageSize); }} />
              </div>
            </div>
            <div aria-live="polite" className="grid grid-cols-2 md:grid-cols-3 rounded-xl bg-muted/50 gap-4 p-4">
              <div className="col-span-2 md:col-span-1">
                <p className="text-sm text-muted-foreground">{scope === 'program' ? 'ยอดตามสลิปรวม VAT' : 'ยอดคอร์สที่บันทึกไว้'}</p>
                <p className="text-2xl font-bold text-foreground tabular-nums">{visible.length && missing === visible.length ? 'ยังไม่ทราบยอด' : thb(sum(visible))}</p>
              </div>
              <div><p className="text-sm text-muted-foreground">ผู้ซื้อไม่ซ้ำ</p><p className="text-xl font-semibold">{countBuyers(visible)} บัญชี</p></div>
              <div><p className="text-sm text-muted-foreground">รายการซื้อ</p><p className="text-xl font-semibold">{visible.length} รายการ</p>
                <p className="text-xs text-muted-foreground">อัตโนมัติ {visible.length - adminCount} · แอดมิน {adminCount}</p></div>
            </div>
            {missing > 0 && <p role="status" className="text-sm text-amber-700 dark:text-amber-400">มี {missing} รายการที่ยังไม่บันทึกยอดเงิน นับผู้ซื้อแล้วและเว้นยอดเงินไว้</p>}
            {!query && product == null && groups.size > 1 && <div className="divide-y">
              {[...groups.values()].map(group => (
                <div key={group[0].productId} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <span>{group[0].productName} <span className="text-muted-foreground">· {countBuyers(group)} บัญชี · {group.length} รายการ</span></span>
                  <strong className="tabular-nums">{group.some(row => row.amount != null) ? thb(sum(group)) : 'ยังไม่ทราบยอด'}</strong>
                </div>
              ))}
            </div>}
            <h3 className="font-semibold">รายชื่อผู้ซื้อ</h3>
            {!visible.length && <p className="text-muted-foreground">ไม่พบรายการที่ค้นหา</p>}
            <ul className="divide-y">
              {visible.slice(0, limit).map(sale => (
                <li key={sale.id} className="grid gap-3 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-center text-sm">
                  <div className="min-w-0">
                    <p className="font-semibold break-all">{sale.email || `บัญชี #${sale.userId}`}</p>
                    <p className="text-xs text-muted-foreground">{orderNo(sale)} · {date.format(new Date(sale.createdAt))} น.</p>
                  </div>
                  <div className="min-w-0"><p>{sale.productName}</p>
                    <p className="text-xs text-muted-foreground break-all">{sale.source === 'admin'
                      ? `แอดมินอนุมัติ${sale.adminEmail ? ' · ' + sale.adminEmail : ''}` : 'อนุมัติอัตโนมัติ'}</p>
                  </div>
                  <div className="flex items-center justify-between sm:justify-end gap-3">
                    <div className="sm:text-right tabular-nums">
                      <p className="font-semibold">{sale.amount == null ? 'ยังไม่ทราบยอด' : thb(sale.amount)}</p>
                      {sale.checkoutAmount != null && sale.checkoutAmount !== sale.amount &&
                        <p className="text-xs text-muted-foreground">ยอดสั่งซื้อ {thb(sale.checkoutAmount)}</p>}
                    </div>
                    {sale.slipUrl && <Button size="sm" variant="outline" aria-label={`ดูสลิป ${orderNo(sale)}`} onClick={() => onSlip(sale.slipUrl!)}>
                      <ImageIcon className="w-4 h-4 mr-1" /> สลิป
                    </Button>}
                  </div>
                </li>
              ))}
            </ul>
            {visible.length > limit && <Button variant="outline" onClick={() => setLimit(n => n + pageSize)}>ดูเพิ่ม (เหลือ {visible.length - limit} รายการ)</Button>}
          </>}
      </CardContent>
    </Card>
  );
}
