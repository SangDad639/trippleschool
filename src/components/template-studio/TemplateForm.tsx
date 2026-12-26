import { useState } from 'react';
import { Loader2, Send, Save, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { api, type StudioInput, type StudioKind, type StudioSubmission } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Checkbox } from '@/components/ui/checkbox';
import { cn } from '@/lib/utils';
import { ALBUM_SLOTS, DEFAULT_CAPTION, DEFAULT_SCENES, errorText, KIND_LABEL, LIMITS } from './labels';
import { ImagePicker, type PickedImage } from './ImagePicker';
import { CustomerTile } from './CustomerTile';

interface Props {
  initial: StudioSubmission | null;
  isOwner: boolean;
  onDone(message: string): void;
  onCancel(): void;
}

function Counter({ value, max }: { value: string; max: number }) {
  return (
    <span className={cn('text-xs tabular-nums', value.length > max ? 'text-red-400' : 'text-muted-foreground')}>
      {value.length}/{max}
    </span>
  );
}

export function TemplateForm({ initial, isOwner, onDone, onCancel }: Props) {
  const [kind, setKind] = useState<StudioKind>(initial?.kind ?? 'single');
  const [name, setName] = useState(initial?.name ?? '');
  const [imagePrompt, setImagePrompt] = useState(initial?.imagePrompt ?? '');
  const [scenes, setScenes] = useState<string[]>(initial?.scenes ?? ['', '', '']);
  const [captionGuide, setCaptionGuide] = useState(initial?.captionGuide ?? '');
  const [rights, setRights] = useState(initial?.rightsConfirmed ?? false);
  const [image, setImage] = useState<PickedImage | null>(
    initial?.previewAssetId && initial.sourceAssetId
      ? { previewAssetId: initial.previewAssetId, sourceAssetId: initial.sourceAssetId, kind: initial.kind }
      : null,
  );
  const [localPreview, setLocalPreview] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [saving, setSaving] = useState<'draft' | 'send' | 'delete' | null>(null);

  // เจ้าของแก้งานที่คนอื่นส่งมา: บันทึกแล้วยังอยู่ในคิวรออนุมัติ
  const othersWork = !!initial && !initial.mine;
  const imageReady = !!image && image.kind === kind;

  const changeKind = (next: StudioKind) => {
    if (next === kind) return;
    // ภาพเดิมยังเก็บไว้: สลับกลับมาแบบเดิมก็ได้ภาพคืน (ส่งไปเฉพาะเมื่อแบบตรงกัน ดู imageReady)
    setKind(next);
    setLocalPreview(null);
  };

  const payload = (submit: boolean): StudioInput => ({
    name, kind, imagePrompt, captionGuide, rightsConfirmed: rights, submit,
    scenes: kind === 'album' ? scenes : ['', '', ''],
    sourceAssetId: imageReady ? image.sourceAssetId : null,
    previewAssetId: imageReady ? image.previewAssetId : null,
  });

  const missing = [
    !imageReady && (kind === 'album' ? 'ภาพครบ 4 ภาพ' : 'ภาพตัวอย่าง'),
    !name.trim() && 'ชื่อเทมเพลต',
    !imagePrompt.trim() && 'Prompt สร้างภาพ',
    !rights && 'ยืนยันสิทธิ์ใช้ภาพ',
  ].filter(Boolean) as string[];

  const save = async (submit: boolean) => {
    if (submit && missing.length) return toast.error(`ยังขาด: ${missing.join(' · ')}`);
    setSaving(submit ? 'send' : 'draft');
    try {
      const body = payload(submit || (othersWork && initial?.status === 'wait'));
      const out = initial ? await api.studioUpdate(initial.id, { ...body, version: initial.version }) : await api.studioCreate(body);
      if (out.item.status === 'wait') {
        onDone(isOwner ? 'บันทึกแล้ว อยู่ในคิวรออนุมัติ' : out.notified ? 'ส่งแล้ว แจ้งเจ้าของทางอีเมลแล้ว' : 'ส่งแล้ว รอเจ้าของอนุมัติ');
      } else onDone('เก็บร่างแล้ว');
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setSaving(null);
    }
  };

  const remove = async () => {
    if (!initial || !window.confirm('ลบร่างนี้? ลบแล้วเอาคืนไม่ได้')) return;
    setSaving('delete');
    try {
      await api.studioDelete(initial.id, initial.version);
      onDone('ลบร่างแล้ว');
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setSaving(null);
    }
  };

  const busy = uploading || !!saving;

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_280px]">
      <form className="min-w-0 space-y-8" onSubmit={(e) => e.preventDefault()}>
        {initial?.status === 'fix' && initial.reviewNote && (
          <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-4">
            <p className="text-sm font-semibold text-red-300">เจ้าของขอให้แก้</p>
            <p className="mt-1 whitespace-pre-line text-sm">{initial.reviewNote}</p>
          </div>
        )}

        <section className="space-y-3">
          <h2 className="text-base font-semibold">1. แบบโพสต์</h2>
          <div className="grid grid-cols-2 gap-3 sm:max-w-md" role="radiogroup" aria-label="แบบโพสต์">
            {(['single', 'album'] as const).map((k) => (
              <button
                key={k}
                type="button"
                role="radio"
                aria-checked={kind === k}
                onClick={() => changeKind(k)}
                className={cn(
                  'rounded-lg border-2 px-4 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FFB300]',
                  kind === k ? 'border-[#FFB300] bg-[#FFB300]/10' : 'border-border hover:border-muted-foreground',
                )}
              >
                <span className="block font-semibold">{KIND_LABEL[k]}</span>
                <span className="block text-xs text-muted-foreground">{k === 'single' ? 'โพสต์ละ 1 ภาพ' : 'โพสต์ละ 4 ภาพ ปก ใกล้ ใช้งาน กว้าง'}</span>
              </button>
            ))}
          </div>
        </section>

        <section className="space-y-3">
          <h2 className="text-base font-semibold">2. ภาพตัวอย่าง</h2>
          <ImagePicker kind={kind} value={image} onChange={setImage} onBusy={setUploading} onLocalPreview={setLocalPreview} />
          <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-border p-3">
            <Checkbox checked={rights} onCheckedChange={(v) => setRights(v === true)} className="mt-0.5" />
            <span className="text-sm leading-snug">ฉันมีสิทธิ์ใช้ภาพนี้ และในภาพไม่มีโลโก้ ชื่อร้าน หรือหน้าคนที่ไม่ได้อนุญาต</span>
          </label>
        </section>

        <section className="space-y-5">
          <h2 className="text-base font-semibold">3. ชื่อและ Prompt</h2>
          <div className="space-y-1.5">
            <div className="flex items-baseline justify-between">
              <Label htmlFor="tc-name">ชื่อเทมเพลต</Label>
              <Counter value={name} max={LIMITS.name} />
            </div>
            <Input id="tc-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="เช่น มุมกาแฟริมหน้าต่าง" maxLength={LIMITS.name + 20} />
            <p className="text-xs text-muted-foreground">ลูกค้าเห็นชื่อนี้ตอนเลือกเทมเพลต</p>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-baseline justify-between">
              <Label htmlFor="tc-prompt">Prompt สร้างภาพ{kind === 'album' ? ' (ภาพปก)' : ''}</Label>
              <Counter value={imagePrompt} max={LIMITS.imagePrompt} />
            </div>
            <Textarea
              id="tc-prompt"
              value={imagePrompt}
              onChange={(e) => setImagePrompt(e.target.value)}
              rows={5}
              placeholder="เช่น วางสินค้าอ้างอิงบนโต๊ะไม้สีอ่อนริมหน้าต่าง แสงเช้านุ่มจากด้านข้าง คงรูปทรง สี และรายละเอียดสินค้า"
            />
            <p className="text-xs text-muted-foreground">
              โปรแกรมส่ง Prompt นี้พร้อมภาพสินค้าของลูกค้าไปสร้างภาพ เขียนว่าฉาก แสง มุมกล้องเป็นอย่างไร เรียกสินค้าว่า "สินค้าอ้างอิง" ห้ามใส่ลิงก์หรือเบอร์โทร
            </p>
          </div>

          {kind === 'album' && (
            <div className="space-y-4 rounded-lg border border-border p-4">
              <p className="text-sm text-muted-foreground">Prompt ภาพที่ 2–4 เว้นว่างได้ โปรแกรมจะใช้ฉากมาตรฐานแทน</p>
              {ALBUM_SLOTS.slice(1).map((slot, i) => (
                <div key={slot.title} className="space-y-1.5">
                  <div className="flex items-baseline justify-between">
                    <Label htmlFor={`tc-scene-${i}`}>ภาพที่ {i + 2} {slot.title}</Label>
                    <Counter value={scenes[i]} max={LIMITS.scene} />
                  </div>
                  <Textarea
                    id={`tc-scene-${i}`}
                    value={scenes[i]}
                    rows={2}
                    onChange={(e) => setScenes(scenes.map((s, j) => (j === i ? e.target.value : s)))}
                    placeholder={DEFAULT_SCENES[i]}
                  />
                </div>
              ))}
            </div>
          )}

          <div className="space-y-1.5">
            <div className="flex items-baseline justify-between">
              <Label htmlFor="tc-caption">แนวแคปชัน (เว้นว่างได้)</Label>
              <Counter value={captionGuide} max={LIMITS.captionGuide} />
            </div>
            <Textarea id="tc-caption" value={captionGuide} rows={2} onChange={(e) => setCaptionGuide(e.target.value)} placeholder={DEFAULT_CAPTION} />
            <p className="text-xs text-muted-foreground">บอกแนวการเขียน ไม่ใช่ข้อความที่จะโพสต์ตรง ๆ</p>
          </div>
        </section>

        <div className="flex flex-wrap items-center gap-3 border-t border-border pt-6">
          {(!othersWork || initial?.status !== 'wait') && (
            <Button type="button" onClick={() => save(true)} disabled={busy} className="bg-[#FFB300] text-black hover:bg-[#FFB300]/90">
              {saving === 'send' ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Send className="mr-2 h-4 w-4" />}
              {isOwner ? 'บันทึกเข้าคิวอนุมัติ' : 'ส่งให้เจ้าของอนุมัติ'}
            </Button>
          )}
          <Button type="button" variant="outline" onClick={() => save(false)} disabled={busy}>
            {saving === 'draft' ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />}
            {othersWork && initial?.status === 'wait' ? 'บันทึกที่แก้' : 'เก็บเป็นร่าง'}
          </Button>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={!!saving}>ยกเลิก</Button>
          {initial?.mine && (initial.status === 'draft' || initial.status === 'fix') && (
            <Button type="button" variant="ghost" onClick={remove} disabled={busy} className="ml-auto text-red-400 hover:text-red-300">
              <Trash2 className="mr-2 h-4 w-4" /> ลบ
            </Button>
          )}
          {missing.length > 0 && <p className="w-full text-xs text-muted-foreground">ก่อนส่งยังขาด: {missing.join(' · ')}</p>}
        </div>
      </form>

      <aside className="max-w-[240px] lg:sticky lg:top-24 lg:max-w-none lg:self-start">
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">ลูกค้าจะเห็นแบบนี้</p>
        <CustomerTile name={name || 'ชื่อเทมเพลต'} kind={kind} assetId={imageReady ? image.previewAssetId : null} localUrl={localPreview} />
      </aside>
    </div>
  );
}
