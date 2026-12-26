import { useState } from 'react';
import { Check, Loader2, Pencil, Undo2 } from 'lucide-react';
import { toast } from 'sonner';
import { api, type StudioSubmission } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { StudioImage } from './StudioImage';
import { ALBUM_SLOTS, DEFAULT_CAPTION, DEFAULT_SCENES, errorText, KIND_LABEL, LIMITS } from './labels';

interface Props {
  item: StudioSubmission;
  onEdit(): void;
  onDone(message: string): void;
}

function Field({ label, value, fallback }: { label: string; value: string; fallback?: string }) {
  return (
    <div className="space-y-1">
      <p className="text-xs font-semibold text-muted-foreground">{label}</p>
      {value ? (
        <p className="whitespace-pre-line rounded-md bg-muted/50 p-3 text-sm">{value}</p>
      ) : (
        <p className="rounded-md border border-dashed border-border p-3 text-sm text-muted-foreground">
          เว้นว่าง ใช้ค่ามาตรฐาน: {fallback}
        </p>
      )}
    </div>
  );
}

/** เจ้าของตรวจงานที่ส่งมา: อนุมัติฉบับที่เห็นนี้ · แก้เอง · ส่งกลับพร้อมบอกสิ่งที่อยากให้แก้ */
export function ReviewPanel({ item, onEdit, onDone }: Props) {
  const [confirm, setConfirm] = useState(false);
  const [returning, setReturning] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState<'approve' | 'return' | null>(null);

  const approve = async () => {
    setBusy('approve');
    try {
      await api.studioApprove(item.id, item.version);
      onDone(`เผยแพร่ "${item.name}" แล้ว ลูกค้าเห็นภายในราว 5 นาที`);
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(null);
      setConfirm(false);
    }
  };

  const sendBack = async () => {
    if (!note.trim()) return toast.error('บอกสิ่งที่อยากให้แก้ก่อน');
    setBusy('return');
    try {
      await api.studioReturn(item.id, item.version, note);
      onDone('ส่งกลับให้แก้แล้ว');
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid gap-8 lg:grid-cols-[360px_minmax(0,1fr)]">
      <div className="space-y-3">
        <StudioImage assetId={item.previewAssetId} alt={item.name} className="rounded-xl border border-border" />
        {item.kind === 'album' && (
          <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs text-muted-foreground">
            {ALBUM_SLOTS.map((s, i) => <span key={s.title}>{i + 1}. {s.title}</span>)}
          </div>
        )}
      </div>

      <div className="min-w-0 space-y-5">
        <div>
          <p className="text-sm text-muted-foreground">{KIND_LABEL[item.kind]} · ส่งโดย {item.mine ? 'คุณ' : item.by ?? 'ไม่ทราบ'}</p>
          <h2 className="mt-1 text-2xl font-semibold">{item.name}</h2>
        </div>
        <Field label={item.kind === 'album' ? 'Prompt สร้างภาพ (ภาพปก)' : 'Prompt สร้างภาพ'} value={item.imagePrompt} />
        {item.kind === 'album' &&
          ALBUM_SLOTS.slice(1).map((s, i) => (
            <Field key={s.title} label={`ภาพที่ ${i + 2} ${s.title}`} value={item.scenes[i] ?? ''} fallback={DEFAULT_SCENES[i]} />
          ))}
        <Field label="แนวแคปชัน" value={item.captionGuide} fallback={DEFAULT_CAPTION} />
        <p className="text-xs text-muted-foreground">ผู้ส่งยืนยันแล้วว่ามีสิทธิ์ใช้ภาพ และไม่มีโลโก้หรือชื่อร้านคนอื่น</p>

        {returning ? (
          <div className="space-y-3 rounded-lg border border-border p-4">
            <label htmlFor="tc-note" className="text-sm font-semibold">อยากให้แก้อะไร</label>
            <Textarea id="tc-note" value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={LIMITS.note} placeholder="เช่น ขอแสงสว่างขึ้น และไม่ให้มีคนในภาพปก" />
            <div className="flex gap-3">
              <Button onClick={sendBack} disabled={!!busy}>
                {busy === 'return' && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} ส่งกลับให้แก้
              </Button>
              <Button variant="ghost" onClick={() => setReturning(false)} disabled={!!busy}>ยกเลิก</Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap gap-3 border-t border-border pt-5">
            <Button onClick={() => setConfirm(true)} disabled={!!busy} className="bg-emerald-600 text-white hover:bg-emerald-500">
              <Check className="mr-2 h-4 w-4" /> อนุมัติและเผยแพร่
            </Button>
            <Button variant="outline" onClick={onEdit} disabled={!!busy}>
              <Pencil className="mr-2 h-4 w-4" /> แก้เอง
            </Button>
            {!item.mine && (
              <Button variant="outline" onClick={() => setReturning(true)} disabled={!!busy}>
                <Undo2 className="mr-2 h-4 w-4" /> ส่งกลับให้แก้
              </Button>
            )}
          </div>
        )}
      </div>

      <AlertDialog open={confirm} onOpenChange={(o) => !busy && setConfirm(o)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>เผยแพร่ "{item.name}"?</AlertDialogTitle>
            <AlertDialogDescription>
              ลูกค้า Thaimart ทุกคนจะเห็นเทมเพลตนี้ภายในราว 5 นาที
              {item.kind === 'album' ? ' (แบบชุด 4 ภาพ เห็นเฉพาะโปรแกรมรุ่น 0.1.4 ขึ้นไป)' : ''} ปิดใช้ภายหลังได้
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={!!busy}>ยกเลิก</AlertDialogCancel>
            <AlertDialogAction
              disabled={!!busy}
              onClick={(e) => {
                e.preventDefault();
                approve();
              }}
            >
              {busy === 'approve' && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} เผยแพร่
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
