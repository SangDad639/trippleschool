import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useAuth } from '@/contexts/AuthContext';
import { useLanguage } from '@/contexts/LanguageContext';
import { api } from '@/lib/api';
import { KeyRound, Loader2 } from 'lucide-react';
import { toast } from 'sonner';

// การ์ด "ตั้งรหัสผ่าน / เปลี่ยนรหัสผ่าน" ในหน้าโปรไฟล์ — POST /api/auth/password (server/src/services/passwordChange.ts)
//   บัญชี Google (ยังไม่มีรหัส) → ตั้งรหัสใหม่ได้เลย ใช้ล็อกอินด้วยอีเมล+รหัสผ่านได้ทั้งเว็บและโปรแกรม desktop
//   บัญชีที่มีรหัสแล้ว         → ต้องกรอกรหัสปัจจุบันก่อน
// กติกาความยาวตรงกับ server (8 ตัวขึ้นไป) — server ตรวจซ้ำอีกชั้นเสมอ

const MIN_LENGTH = 8;

const PasswordSection = () => {
  const { user, refreshUser } = useAuth();
  const { language } = useLanguage();
  const th = language === 'th';

  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const askedOnce = useRef(false);

  // ล็อกอินด้วย Google ยังไม่รู้ว่ามีรหัสไหม (response ของ /google ไม่มีฟิลด์นี้) → ถาม /me หนึ่งครั้ง
  useEffect(() => {
    if (user && user.hasPassword === undefined && !askedOnce.current) {
      askedOnce.current = true;
      void refreshUser();
    }
  }, [user, refreshUser]);

  if (!user || user.hasPassword === undefined) return null;
  const hasPassword = user.hasPassword;

  const title = hasPassword
    ? (th ? 'เปลี่ยนรหัสผ่าน' : 'Change password')
    : (th ? 'ตั้งรหัสผ่าน' : 'Set a password');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (hasPassword && !current) {
      toast.error(th ? 'กรุณากรอกรหัสผ่านปัจจุบัน' : 'Enter your current password');
      return;
    }
    if (next.length < MIN_LENGTH) {
      toast.error(th ? `รหัสผ่านใหม่ต้องยาวอย่างน้อย ${MIN_LENGTH} ตัวอักษร` : `New password must be at least ${MIN_LENGTH} characters`);
      return;
    }
    if (next !== confirm) {
      toast.error(th ? 'ยืนยันรหัสผ่านใหม่ไม่ตรงกัน' : 'Passwords do not match');
      return;
    }
    try {
      setSaving(true);
      const result = await api.changePassword(next, hasPassword ? current : undefined);
      toast.success(result.message || (th ? 'บันทึกรหัสผ่านแล้ว' : 'Password saved'));
      setCurrent('');
      setNext('');
      setConfirm('');
      await refreshUser();
    } catch (error: any) {
      toast.error(error?.message || (th ? 'บันทึกรหัสผ่านไม่สำเร็จ' : 'Could not save password'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="bg-card p-6 rounded-xl border border-border space-y-4">
      <div className="flex items-center gap-2">
        <KeyRound className="h-5 w-5 text-[#FFB300]" />
        <h2 className="text-lg font-semibold">{title}</h2>
      </div>
      {!hasPassword && (
        <p className="text-sm text-muted-foreground">
          {th
            ? 'บัญชีนี้สมัครด้วย Google จึงยังไม่มีรหัสผ่าน — ตั้งไว้แล้วจะล็อกอินด้วยอีเมล + รหัสผ่านได้ด้วย (ปุ่ม Google ยังใช้ได้เหมือนเดิม)'
            : 'This account was created with Google and has no password yet. Set one to also sign in with email + password (Google sign-in keeps working).'}
        </p>
      )}
      {hasPassword && (
        <div className="space-y-1.5">
          <Label htmlFor="current-password">{th ? 'รหัสผ่านปัจจุบัน' : 'Current password'}</Label>
          <Input
            id="current-password"
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </div>
      )}
      <div className="space-y-1.5">
        <Label htmlFor="new-password">{th ? 'รหัสผ่านใหม่' : 'New password'}</Label>
        <Input
          id="new-password"
          type="password"
          autoComplete="new-password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          placeholder={th ? `อย่างน้อย ${MIN_LENGTH} ตัวอักษร` : `At least ${MIN_LENGTH} characters`}
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="confirm-password">{th ? 'ยืนยันรหัสผ่านใหม่' : 'Confirm new password'}</Label>
        <Input
          id="confirm-password"
          type="password"
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
      </div>
      <Button type="submit" disabled={saving} className="bg-[#FFB300] text-black hover:bg-[#FFB300]/90 font-semibold">
        {saving && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
        {hasPassword ? (th ? 'เปลี่ยนรหัสผ่าน' : 'Change password') : (th ? 'ตั้งรหัสผ่าน' : 'Set password')}
      </Button>
    </form>
  );
};

export default PasswordSection;
