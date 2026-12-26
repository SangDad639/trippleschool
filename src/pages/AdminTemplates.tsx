import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, LayoutTemplate, Loader2, Plus } from 'lucide-react';
import { toast } from 'sonner';
import { api, type StudioList, type StudioSubmission, type StudioTemplate } from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { StudioImage } from '@/components/template-studio/StudioImage';
import { TemplateForm } from '@/components/template-studio/TemplateForm';
import { ReviewPanel } from '@/components/template-studio/ReviewPanel';
import { EditorsPanel } from '@/components/template-studio/EditorsPanel';
import { errorText, KIND_LABEL, STATUS } from '@/components/template-studio/labels';

/**
 * /admin/templates — เพื่อนที่ได้สิทธิ์ส่งเทมเพลต Thaimart ใหม่ (ภาพ + Prompt ที่พิมพ์เอง)
 * เจ้าของอนุมัติแล้วขึ้นคลังกลาง ลูกค้าเห็นภายในราว 5 นาที · server: routes/templateStudio.ts
 */
type View = { name: 'list' } | { name: 'form'; item: StudioSubmission | null } | { name: 'review'; item: StudioSubmission };
type Tab = 'all' | 'draft' | 'wait' | 'fix' | 'live';

const TABS: { key: Tab; label: string }[] = [
  { key: 'all', label: 'ทั้งหมด' },
  { key: 'draft', label: 'ร่าง' },
  { key: 'wait', label: 'รออนุมัติ' },
  { key: 'fix', label: 'ขอให้แก้' },
  { key: 'live', label: 'ลูกค้าใช้อยู่' },
];

function SubmissionCard({ item, isOwner, onOpen }: { item: StudioSubmission; isOwner: boolean; onOpen(): void }) {
  const st = STATUS[item.status];
  return (
    <button
      type="button"
      onClick={onOpen}
      className="group flex flex-col overflow-hidden rounded-xl border border-border bg-card text-left transition-all hover:-translate-y-0.5 hover:border-[#FFB300]/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FFB300]"
    >
      <StudioImage assetId={item.previewAssetId} alt={item.name || 'ยังไม่มีภาพ'} />
      <div className="space-y-1.5 p-3">
        <div className="flex items-center gap-2">
          <span className={cn('rounded-full border px-2 py-0.5 text-[11px] font-medium', st.tone)}>{st.label}</span>
          <span className="text-[11px] text-muted-foreground">{KIND_LABEL[item.kind]}</span>
        </div>
        <p className="truncate font-medium">{item.name || 'ยังไม่ตั้งชื่อ'}</p>
        {isOwner && !item.mine && <p className="truncate text-xs text-muted-foreground">{item.by}</p>}
        {item.status === 'fix' && item.reviewNote && <p className="line-clamp-2 text-xs text-red-300">{item.reviewNote}</p>}
      </div>
    </button>
  );
}

function TemplateCard({ t, isOwner, onToggle, busy }: { t: StudioTemplate; isOwner: boolean; onToggle(): void; busy: boolean }) {
  return (
    <div className={cn('overflow-hidden rounded-xl border border-border bg-card', !t.enabled && 'opacity-60')}>
      <StudioImage assetId={t.previewAssetId} alt={t.name} />
      <div className="space-y-1.5 p-3">
        <div className="flex items-center gap-2">
          <span className={cn('rounded-full border px-2 py-0.5 text-[11px] font-medium', t.enabled ? STATUS.live.tone : STATUS.draft.tone)}>
            {t.enabled ? 'ลูกค้าใช้อยู่' : 'ปิดใช้'}
          </span>
          <span className="text-[11px] text-muted-foreground">{KIND_LABEL[t.kind]}</span>
        </div>
        <p className="truncate font-medium">{t.name}</p>
        {t.mine && <p className="text-xs text-[#FFB300]">ของคุณ</p>}
        {isOwner && t.shared && <p className="text-xs text-muted-foreground">ใช้ร่วมกับโปรแกรมอื่น</p>}
        {isOwner && !t.shared && (
          <Button size="sm" variant="outline" className="mt-1 w-full" onClick={onToggle} disabled={busy}>
            {busy && <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />}
            {t.enabled ? 'ปิดใช้' : 'เปิดใช้อีกครั้ง'}
          </Button>
        )}
      </div>
    </div>
  );
}

const AdminTemplates = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [data, setData] = useState<StudioList | null>(null);
  const [denied, setDenied] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [view, setView] = useState<View>({ name: 'list' });
  const [tab, setTab] = useState<Tab>('all');
  const [toggling, setToggling] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api.studioList());
      setLoadError('');
    } catch (err) {
      if ((err as { status?: number }).status === 403) setDenied(true);
      else setLoadError(errorText(err));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const isOwner = data?.role === 'owner';
  const counts = useMemo(() => {
    const c: Record<Tab, number> = { all: 0, draft: 0, wait: 0, fix: 0, live: 0 };
    data?.submissions.forEach((s) => {
      c[s.status as Tab] += 1;
      c.all += 1;
    });
    c.live = data?.templates.filter((t) => t.enabled || isOwner).length ?? 0;
    return c;
  }, [data, isOwner]);
  const waitingForMe = data?.submissions.filter((s) => s.status === 'wait' && !s.mine) ?? [];

  // กลับมาหน้ารายการทุกครั้งต้องโหลดใหม่: งานอาจถูกแก้จากที่อื่น (เลข version เก่าจะถูกปฏิเสธ)
  const toList = () => {
    setView({ name: 'list' });
    load();
  };
  const done = (message: string) => {
    toast.success(message);
    toList();
  };

  const open = (item: StudioSubmission) => {
    if (item.status === 'wait' && isOwner) return setView({ name: 'review', item });
    if (item.status === 'wait') return toast.info('ส่งไปแล้ว รอเจ้าของตรวจ');
    setView({ name: 'form', item });
  };

  const toggle = async (t: StudioTemplate) => {
    if (t.enabled && !window.confirm(`ปิดใช้ "${t.name}"? ลูกค้าจะเลือกแบบนี้ไม่ได้ภายในราว 5 นาที`)) return;
    setToggling(t.templateId);
    try {
      await api.studioSetEnabled(t.templateId, t.liveRevision, !t.enabled);
      toast.success(t.enabled ? 'ปิดใช้แล้ว' : 'เปิดใช้แล้ว');
      await load();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setToggling(null);
    }
  };

  const back = () => (view.name === 'list' ? navigate(user?.isAdmin || user?.isSuperAdmin ? '/admin' : '/') : toList());
  const title = view.name === 'list' ? 'เทมเพลต Thaimart' : view.name === 'review' ? 'ตรวจเทมเพลต' : view.item ? 'แก้เทมเพลต' : 'เพิ่มเทมเพลต';

  if (denied) {
    return (
      <div className="page-wrapper flex flex-col items-center justify-center gap-3 px-4 text-center">
        <LayoutTemplate className="h-10 w-10 text-[#FFB300]" aria-hidden />
        <p className="text-lg font-semibold">บัญชีนี้ยังไม่มีสิทธิ์เพิ่มเทมเพลต</p>
        <p className="max-w-md text-sm text-muted-foreground">
          บอกเจ้าของให้เพิ่มอีเมล <span className="font-medium text-foreground">{user?.email}</span> ในหน้านี้ แล้วกดรีเฟรช
        </p>
        <Button variant="outline" onClick={() => navigate('/')}>กลับหน้าแรก</Button>
      </div>
    );
  }

  const shown = data && tab !== 'live' ? data.submissions.filter((s) => tab === 'all' || s.status === tab) : [];

  return (
    <div className="page-wrapper">
      <div className="sticky top-0 z-10 border-b border-border bg-card/95 backdrop-blur">
        <div className="container mx-auto flex max-w-6xl items-center gap-3 px-4 py-3">
          <Button variant="ghost" size="icon" onClick={back} aria-label="ย้อนกลับ">
            <ArrowLeft className="h-5 w-5" />
          </Button>
          <div className="min-w-0 flex-1">
            <h1 className="flex items-center gap-2 truncate text-lg font-semibold">
              <LayoutTemplate className="h-5 w-5 shrink-0 text-[#FFB300]" /> {title}
            </h1>
            <p className="truncate text-xs text-muted-foreground">
              {isOwner ? 'งานที่ส่งมา อนุมัติแล้วลูกค้าเห็นภายในราว 5 นาที' : 'ใส่ภาพกับ Prompt แล้วส่งให้เจ้าของอนุมัติ'}
            </p>
          </div>
          {view.name === 'list' && data && (
            <Button onClick={() => setView({ name: 'form', item: null })} className="bg-[#FFB300] text-black hover:bg-[#FFB300]/90">
              <Plus className="mr-1.5 h-4 w-4" /> เพิ่มเทมเพลต
            </Button>
          )}
        </div>
      </div>

      <main className="container mx-auto max-w-6xl px-4 py-8">
        {!data ? (
          <div className="flex flex-col items-center gap-3 py-20 text-muted-foreground">
            {loadError ? (
              <>
                <p>{loadError}</p>
                <Button variant="outline" onClick={load}>ลองใหม่</Button>
              </>
            ) : (
              <Loader2 className="h-6 w-6 animate-spin" />
            )}
          </div>
        ) : view.name === 'form' ? (
          <TemplateForm initial={view.item} isOwner={isOwner} onDone={done} onCancel={toList} />
        ) : view.name === 'review' ? (
          <ReviewPanel item={view.item} onEdit={() => setView({ name: 'form', item: view.item })} onDone={done} />
        ) : (
          <div className="space-y-10">
            {isOwner && waitingForMe.length > 0 && (
              <button
                type="button"
                onClick={() => setTab('wait')}
                className="flex w-full items-center justify-between rounded-xl border border-[#FFB300]/50 bg-[#FFB300]/10 px-5 py-4 text-left hover:bg-[#FFB300]/15"
              >
                <span>
                  <span className="block text-lg font-semibold text-[#FFB300]">รอคุณอนุมัติ {waitingForMe.length} แบบ</span>
                  <span className="text-sm text-muted-foreground">กดเพื่อดูงานที่ส่งมา</span>
                </span>
                <span className="text-2xl text-[#FFB300]" aria-hidden>→</span>
              </button>
            )}

            <div>
              <div className="mb-5 flex gap-1 overflow-x-auto border-b border-border" role="tablist">
                {TABS.map((t) => (
                  <button
                    key={t.key}
                    role="tab"
                    aria-selected={tab === t.key}
                    onClick={() => setTab(t.key)}
                    className={cn(
                      '-mb-px shrink-0 border-b-2 px-3 py-2 text-sm transition-colors',
                      tab === t.key ? 'border-[#FFB300] font-semibold text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground',
                    )}
                  >
                    {t.label} <span className="tabular-nums text-muted-foreground">{counts[t.key]}</span>
                  </button>
                ))}
              </div>

              {tab === 'live' ? (
                data.templates.length === 0 ? (
                  <p className="py-12 text-center text-muted-foreground">ยังไม่มีเทมเพลตที่ลูกค้าใช้</p>
                ) : (
                  <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
                    {data.templates.map((t) => (
                      <TemplateCard key={t.templateId} t={t} isOwner={isOwner} busy={toggling === t.templateId} onToggle={() => toggle(t)} />
                    ))}
                  </div>
                )
              ) : shown.length === 0 ? (
                <div className="flex flex-col items-center gap-3 py-12 text-center text-muted-foreground">
                  <p>{tab === 'all' ? 'ยังไม่มีงาน เริ่มเพิ่มเทมเพลตแรกได้เลย' : 'ไม่มีงานในหมวดนี้'}</p>
                  {tab === 'all' && (
                    <Button variant="outline" onClick={() => setView({ name: 'form', item: null })}>
                      <Plus className="mr-1.5 h-4 w-4" /> เพิ่มเทมเพลต
                    </Button>
                  )}
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
                  {shown.map((s) => (
                    <SubmissionCard key={s.id} item={s} isOwner={isOwner} onOpen={() => open(s)} />
                  ))}
                </div>
              )}
            </div>

            {isOwner && <EditorsPanel />}
          </div>
        )}
      </main>
    </div>
  );
};

export default AdminTemplates;
