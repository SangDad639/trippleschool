import { useEffect, useState } from 'react';
import { Copy, Loader2, UserMinus, UserPlus } from 'lucide-react';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { errorText } from './labels';

/** เจ้าของให้สิทธิ์เพื่อนเพิ่มเทมเพลต — เพื่อนต้องมีบัญชีเว็บก่อน · ถอนสิทธิ์แล้วมีผลคำขอถัดไปทันที */
export function EditorsPanel() {
  const [editors, setEditors] = useState<{ id: number; email: string }[] | null>(null);
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState<number | 'add' | null>(null);
  const link = `${window.location.origin}/admin/templates`;

  const load = () => api.studioEditors().then((r) => setEditors(r.editors), (err) => toast.error(errorText(err)));
  useEffect(() => {
    load();
  }, []);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy('add');
    try {
      const added = await api.studioGrant(email);
      setEmail('');
      toast.success(`ให้สิทธิ์ ${added.email} แล้ว ส่งลิงก์หน้านี้ให้เพื่อนได้เลย`);
      await load();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  const revoke = async (id: number, who: string) => {
    if (!window.confirm(`ถอนสิทธิ์ ${who}? งานที่ส่งมาแล้วยังอยู่`)) return;
    setBusy(id);
    try {
      await api.studioRevoke(id);
      await load();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="space-y-4 rounded-xl border border-border bg-card/60 p-5" aria-labelledby="tc-editors">
      <div>
        <h2 id="tc-editors" className="text-base font-semibold">คนที่เพิ่มเทมเพลตได้</h2>
        <p className="text-sm text-muted-foreground">เพื่อนต้องสมัครเว็บ Triple School ก่อน · เพิ่มแล้วขึ้นให้ลูกค้าเลย คุณได้อีเมลแจ้งและกดปิดใช้ได้</p>
      </div>
      <form onSubmit={add} className="flex flex-col gap-2 sm:flex-row">
        <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="อีเมลที่เพื่อนใช้ล็อกอิน" className="sm:max-w-sm" />
        <Button type="submit" disabled={busy === 'add' || !email.trim()}>
          {busy === 'add' ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <UserPlus className="mr-2 h-4 w-4" />} ให้สิทธิ์
        </Button>
      </form>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-muted-foreground">ลิงก์ให้เพื่อน:</span>
        <code className="rounded bg-muted px-2 py-1 text-xs">{link}</code>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          onClick={() => navigator.clipboard.writeText(link).then(() => toast.success('คัดลอกลิงก์แล้ว'), () => toast.error('คัดลอกไม่ได้'))}
        >
          <Copy className="mr-1.5 h-3.5 w-3.5" /> คัดลอก
        </Button>
      </div>
      {editors === null ? (
        <p className="text-sm text-muted-foreground">กำลังโหลด…</p>
      ) : editors.length === 0 ? (
        <p className="text-sm text-muted-foreground">ยังไม่มี</p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border">
          {editors.map((ed) => (
            <li key={ed.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
              <span className="truncate text-sm">{ed.email}</span>
              <Button size="sm" variant="ghost" onClick={() => revoke(ed.id, ed.email)} disabled={busy === ed.id} className="text-red-400 hover:text-red-300">
                <UserMinus className="mr-1.5 h-3.5 w-3.5" /> ถอนสิทธิ์
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
