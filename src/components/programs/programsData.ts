import {
  Monitor,
  Apple,
  WifiOff,
  Mic,
  Languages,
  Music,
  Clock,
  Cpu,
  Library,
  Infinity as InfinityIcon,
  Sparkles,
  CalendarClock,
  Share2,
  Users,
  Image as ImageIcon,
  Pencil,
  Lock,
  type LucideIcon,
} from 'lucide-react';

// ── ลิงก์ดาวน์โหลดตัวติดตั้ง ──────────────────────────────────────────────
// วางลิงก์ไฟล์ติดตั้งตรง `url` ด้านล่างได้เลย (หรือจะตั้งค่าเป็น env var
// VITE_TRIPLE_VOICE_WIN_URL / VITE_TRIPLE_VOICE_MAC_URL ตอน build ก็ได้)
// ถ้าเว้นว่างไว้ ปุ่มจะขึ้นสถานะปิดใช้งานเหมือนเดิม

export type ProgramDownload = {
  key: string;
  label: string;
  /** ชื่อสั้นๆ ไว้โชว์เป็นชิปแพลตฟอร์มบนการ์ด */
  platform: string;
  icon: LucideIcon;
  url: string;
};

export type ProgramFeature = { icon: LucideIcon; text: string };

export type ProgramHighlight = { label: string; sub: string };

export type Program = {
  slug: string;
  name: string;
  /** บรรทัดสั้นใต้ชื่อโปรแกรม */
  tagline: string;
  version: string;
  logo: string;
  /** ภาพหน้าปกบนการ์ดในหน้า /programs */
  thumbnail: string;
  /** แสดงสถานะรอเปิดตัวแทนปุ่มซื้อและดาวน์โหลด */
  comingSoon?: boolean;
  /**
   * ยังไม่ประกาศ: ไม่ขึ้นในหน้าแรก หน้ารวม และผลค้นหา · เปิดลิงก์ตรงได้ "ไม่พบโปรแกรม" ยกเว้นแอดมิน
   * ซ่อนจากหน้าจอเท่านั้น (ชื่อยังอยู่ในไฟล์ JS ของเว็บ) สิทธิ์จริงอยู่ที่ COMING_SOON_PROGRAMS ใน server/src/services/mvstudioAccess.ts
   */
  hidden?: boolean;
  /**
   * ลิงก์วิดีโอสำรอง — คลิปคู่มือตัวจริงแอดมินใส่ที่ /admin/programs (ตาราง program_videos)
   * ค่านี้ใช้เฉพาะตอนที่ยังไม่มีคลิปใน DB หรือโหลด API ไม่ได้
   */
  videoUrl?: string;
  /** ภาพประกอบในหน้ารายละเอียด */
  screenshots: { src: string; alt: string }[];
  /** ย่อหน้าอธิบายเต็มในหน้ารายละเอียด */
  summary: string;
  features: ProgramFeature[];
  highlights: ProgramHighlight[];
  downloads: ProgramDownload[];
  /** กล่อง "เครื่องที่ใช้ได้" ในหน้ารายละเอียด (ไม่ใส่ = ไม่แสดง) */
  requirements?: string[];
  /** หมายเหตุใต้ปุ่มดาวน์โหลด เช่น มีเฉพาะ Windows — ใส่เป็น array ได้ถ้าต้องการหลายบรรทัด */
  downloadNote?: string | string[];
  /**
   * ใครโหลดได้: ไม่ใส่ = 'member' (แจกเฉพาะสมาชิก ป้าย 👑) · 'free' = ทุกคนโหลดได้ (ป้าย 🎁 แจกฟรี)
   * มีผลกับป้ายบนการ์ด/หน้ารายละเอียด บรรทัดรอง (เติม "ฟรี") และแถบล่างเริ่มต้น
   */
  access?: 'member' | 'free' | 'paid';
  /**
   * แถบล่างของหน้ารายละเอียด: ไม่ใส่ = member→'member' (ชวนสมัครสมาชิก → /pricing), free→'course'
   * 'course' = ชวนดูคอร์ส (ข้อความ/ปุ่มจาก footerText/footerCta) · 'specs' = ชวนเช็กสเปก (ปุ่มเลื่อนไปส่วน #specs)
   * 'purchase' = แถบซื้อตัวเต็มในหน้า (ตอนนี้มีเฉพาะ MV Studio · components/programs/MvStudioPurchaseCard.tsx)
   */
  footer?: 'member' | 'course' | 'specs' | 'purchase';
  footerText?: string;
  footerCta?: { label: string; to: string };
  /** ส่วน "สเปกเครื่องที่รองรับ" ใต้การ์ด 4 ใบ (warn = แถว "ไม่รองรับ" ขึ้นสีเตือน) */
  specs?: { label: string; value: string; warn?: boolean }[];
  /** ส่วน "วิธีติดตั้ง" (เรียงลำดับ) */
  installSteps?: string[];
  /** ส่วน "ข้อควรรู้" */
  notes?: string[];
};

// ลิงก์ macOS ของ Triple Music — MediaFire ที่ user ให้ (26 ก.ย. 2026) เป็นหน้าเว็บ ไม่ใช่ไฟล์ตรง → เปิดแท็บใหม่
// ถ้าเว้นว่าง ปุ่มจะขึ้นแบบกดไม่ได้ + มีโน้ต "macOS เร็วๆ นี้" ใต้ปุ่ม (โน้ตหายเองเมื่อมีลิงก์)
const TRIPLE_MUSIC_MAC_URL =
  import.meta.env.VITE_TRIPLE_MUSIC_MAC_URL ||
  'https://www.mediafire.com/file/yqutomc45ggmnl3/TripleMusic-2.2.0-macOS-arm64.dmg/file';

// ลิงก์ดาวน์โหลด Triple Idol — ตั้งผ่าน env บน Railway service frontend แล้ว redeploy (ค่า VITE_* ฝังตอน build):
//   VITE_TRIPLE_IDOL_WIN_URL = ไฟล์ .exe บน GitHub Releases ของแอป (R0llky/Triple-Idol-releases · ชื่อไฟล์มีเลขรุ่น
//                              → ออกรุ่นใหม่แก้ env + `version` ของการ์ด)
//   VITE_TRIPLE_IDOL_MAC_URL = ไฟล์ .dmg เมื่อมี build macOS
// ไม่ตั้ง = ปุ่มนั้นกดไม่ได้ + โน้ตใต้ปุ่มบอกว่าอันไหนยังไม่มา (โน้ตหายเองเมื่อมีครบ) — ตั้งใจไม่ hardcode ที่นี่
const TRIPLE_IDOL_WIN_URL = import.meta.env.VITE_TRIPLE_IDOL_WIN_URL || '';
const TRIPLE_IDOL_MAC_URL = import.meta.env.VITE_TRIPLE_IDOL_MAC_URL || '';

// ลิงก์ดาวน์โหลด Klein Studio — ตั้งผ่าน env บน Railway service frontend แล้ว redeploy (ค่า VITE_* ฝังตอน build):
//   VITE_KLEIN_STUDIO_WIN_URL = โฟลเดอร์ Google Drive / ไฟล์ .exe (ตั้งใจไม่ hardcode ที่นี่ — เปลี่ยนลิงก์ได้โดยไม่แตะโค้ด)
//   VITE_KLEIN_STUDIO_MAC_URL = ไฟล์ .dmg เมื่อมี build macOS → ตั้งค่าแล้วปุ่ม macOS + ชิปบนการ์ดโผล่เอง (ไม่ตั้ง = ไม่แสดงปุ่ม
//                               เพราะสเปกปัจจุบันระบุว่าไม่รองรับ macOS — อย่าลืมแก้ข้อความ "ไม่รองรับ" ในสเปกด้วย)
// Windows ไม่ตั้ง = ปุ่มกดไม่ได้ + โน้ตใต้ปุ่มบอกว่าลิงก์จะเปิดเร็ว ๆ นี้ (โน้ตหายเองเมื่อตั้งค่า)
// ปลายทางสาธารณะเลือก ZIP รุ่นฟรีล่าสุดเมื่อกดดาวน์โหลด ใช้ Vite proxy เมื่อรัน API ในเครื่อง
export const MVSTUDIO_DOWNLOAD_URL = import.meta.env.VITE_MVSTUDIO_DOWNLOAD_URL?.trim()
  || `${(import.meta.env.VITE_API_URL || '').replace(/\/+$/, '')}/api/mvstudio/download`;

const KLEIN_STUDIO_WIN_URL = import.meta.env.VITE_KLEIN_STUDIO_WIN_URL || '';
const KLEIN_STUDIO_MAC_URL = import.meta.env.VITE_KLEIN_STUDIO_MAC_URL || '';

export const PROGRAMS: Program[] = [
  {
    slug: 'triple-voice',
    name: 'Triple Voice',
    tagline: 'โปรแกรมพากย์เสียง AI บนเครื่องของคุณ',
    version: 'v1.0.0',
    logo: '/programs/triple-voice-mark.svg',
    thumbnail: '/programs/triple-voice-app.png',
    // คลิปคู่มือจัดการที่ /admin/programs — env var นี้เป็นแค่ลิงก์สำรอง
    videoUrl: import.meta.env.VITE_TRIPLE_VOICE_VIDEO_URL || '',
    screenshots: [
      { src: '/programs/triple-voice-app.png', alt: 'หน้าจอสร้างเสียงของโปรแกรม Triple Voice' },
      { src: '/programs/triple-voice-voices.png', alt: 'คลังเสียงไทยในโปรแกรม Triple Voice' },
    ],
    summary:
      'โปรแกรมสร้างเสียงพากย์ด้วย AI สำหรับครีเอเตอร์ — พิมพ์ข้อความแล้วได้ไฟล์เสียงคุณภาพสูงทันที ' +
      'ใช้พากย์คลิป ทำคอนเทนต์ ละครสั้น หรือวิดีโอรีวิวสินค้า โดยไม่ต้องอัดเสียงเอง ' +
      'และไม่ต้องจ่ายค่าบริการ TTS รายครั้งอีกต่อไป',
    features: [
      { icon: Languages, text: 'สร้างเสียงพูดจากข้อความ (Text-to-Speech) ทั้งภาษาไทยและอังกฤษ หลายเสียง ชาย-หญิง' },
      { icon: Mic, text: 'โคลนเสียงของคุณเอง — อัดเสียงตัวอย่างแล้วให้ AI พูดแทนด้วยน้ำเสียงของคุณ' },
      { icon: WifiOff, text: 'ทำงานออฟไลน์ 100% บนเครื่องของคุณ — ข้อมูลไม่ถูกส่งขึ้นเน็ต ปลอดภัยเต็มที่' },
      { icon: InfinityIcon, text: 'ใช้งานได้ไม่จำกัดจำนวนครั้ง ไม่มีค่าใช้จ่ายรายเดือนเพิ่ม — สิทธิ์สมาชิก Triple School' },
    ],
    highlights: [
      { label: 'เสียงไทย + อังกฤษ', sub: 'หลายเสียงให้เลือก' },
      { label: 'โคลนเสียงตัวเอง', sub: 'Voice Cloning ในตัว' },
      { label: 'ออฟไลน์ 100%', sub: 'ไม่ต้องต่ออินเทอร์เน็ต' },
      { label: 'ไม่จำกัดการใช้งาน', sub: 'ไม่มีค่าใช้จ่ายรายครั้ง' },
    ],
    downloads: [
      {
        key: 'windows',
        label: 'ดาวน์โหลด Windows',
        platform: 'Windows',
        icon: Monitor,
        url:
          import.meta.env.VITE_TRIPLE_VOICE_WIN_URL ||
          'https://www.mediafire.com/file/cgeolv2l9ves9xi/Triple_Voice.exe/file',
      },
      {
        key: 'macos',
        label: 'ดาวน์โหลด macOS',
        platform: 'macOS',
        icon: Apple,
        url:
          import.meta.env.VITE_TRIPLE_VOICE_MAC_URL ||
          'https://www.mediafire.com/file/wb7z1kyeoxujl2n/Triple_Voice.dmg/file',
      },
    ],
  },
  {
    // Triple Music (โปรเจกต์ yue-lab) — แอป Windows สร้างเพลงจากเนื้อร้องด้วย YuE2 · เพิ่ม 25 ก.ย. 2026
    slug: 'triple-music',
    name: 'Triple Music',
    tagline: 'โปรแกรมสร้างเพลง AI จากเนื้อร้องของคุณ',
    version: 'v2.1.0',
    logo: '/programs/triple-music-mark.svg',
    thumbnail: '/programs/triple-music-cover.png',
    // คลิปคู่มือจัดการที่ /admin/programs — env var นี้เป็นแค่ลิงก์สำรอง
    videoUrl: import.meta.env.VITE_TRIPLE_MUSIC_VIDEO_URL || '',
    screenshots: [
      { src: '/programs/triple-music-create.png', alt: 'หน้าสร้างเพลงของโปรแกรม Triple Music — เนื้อร้อง แนวเพลง ความยาว' },
      { src: '/programs/triple-music-settings.png', alt: 'หน้าตั้งค่าการประมวลผลของ Triple Music — เครื่องนี้ หรือ GPU บน Runpod' },
    ],
    summary:
      'พิมพ์เนื้อร้องกับแนวเพลงที่อยากได้ แล้วให้ AI แต่งทำนอง ร้อง และเรียบเรียงออกมาเป็นเพลงเต็มเพลงในไฟล์ MP3 ' +
      'ประมวลผลบนเครื่องของคุณเอง หรือใช้ GPU บน Runpod เมื่อเครื่องไม่แรงพอ ไม่ต้องติดตั้ง ComfyUI ไม่ต้องรู้เรื่อง Python ' +
      '— เหมาะกับทำเพลงประกอบคลิป เพลงโฆษณา หรือเพลงของตัวเอง',
    features: [
      { icon: Music, text: 'เขียนเนื้อร้องแบ่งท่อน [Verse] [Chorus] บอกแนวเพลง เครื่องดนตรี อารมณ์ → ได้เพลงพร้อมเสียงร้องเป็น MP3' },
      { icon: Clock, text: 'เลือกความยาว 1 / 2 / 3 นาที มี preset แนวเพลง (Acoustic pop, Lo-fi, Cinematic, Indie rock) และตั้งค่าขั้นสูงได้ (Seed, โน้ต ABC) สำหรับคนอยากคุมเอง' },
      { icon: Cpu, text: 'ประมวลผลบนเครื่อง (Auto / CPU / การ์ดจอ NVIDIA) หรือต่อ GPU บน Runpod — คอมไม่มีการ์ดจอก็ทำเพลงได้' },
      { icon: Library, text: 'คลังเพลงส่วนตัว ฟัง ค้นหา ดาวน์โหลด มีเครื่องเล่นในตัว และเห็นสถานะงานที่กำลังสร้างครบทุกขั้น' },
      { icon: InfinityIcon, text: 'ใช้ได้ไม่จำกัดจำนวนเพลง ไม่มีค่าใช้จ่ายรายครั้ง — Login ด้วยบัญชี Triple School ที่เป็นสมาชิก' },
    ],
    highlights: [
      { label: 'เพลงเต็ม 1–3 นาที', sub: 'พร้อมเสียงร้อง ไม่ใช่แค่ดนตรี' },
      { label: 'เครื่องคุณ หรือ Runpod', sub: 'เลือกที่ประมวลผลได้' },
      { label: 'ส่งออก MP3', sub: 'เอาไปใช้ในคลิปได้ทันที' },
      { label: 'ไม่จำกัดจำนวนเพลง', sub: 'ไม่มีค่าใช้จ่ายรายครั้ง' },
    ],
    requirements: [
      'Windows 10 / 11 แบบ 64-bit · ตัวติดตั้ง 30 MB ไม่ต้องลง Python เอง',
      // ไฟล์ .dmg เป็น arm64 → รันบน Mac รุ่น Intel ไม่ได้
      'macOS: เฉพาะ Mac ชิป Apple Silicon (M1 ขึ้นไป) · Mac รุ่น Intel ใช้ไม่ได้',
      'สร้างบนเครื่อง: การ์ดจอ NVIDIA ที่รองรับ BF16 (RTX 30 ซีรีส์ขึ้นไป) หรือใช้ CPU ได้แต่ช้ามาก · ครั้งแรกดาวน์โหลดโมเดลประมาณ 7.8 GB (เผื่อพื้นที่ราว 10 GB)',
      'ไม่มีการ์ดจอ: เช่า GPU บน Runpod แล้วใส่ URL ของ Pod ในแอป (ค่าเช่าคิดกับ Runpod แยกต่างหาก)',
    ],
    downloadNote: TRIPLE_MUSIC_MAC_URL ? undefined : 'ตอนนี้ดาวน์โหลดได้เฉพาะ Windows · macOS เร็วๆ นี้',
    downloads: [
      {
        key: 'windows',
        label: 'ดาวน์โหลด Windows',
        platform: 'Windows',
        icon: Monitor,
        // โฟลเดอร์ Google Drive ที่ user ให้ (25 ก.ย. 2026) — เป็นหน้าเว็บ ไม่ใช่ไฟล์ตรง → เปิดแท็บใหม่
        // (ตัด /u/0/ ออก เพื่อให้ลิงก์ไม่ผูกกับบัญชี Google ของคนเปิด)
        url:
          import.meta.env.VITE_TRIPLE_MUSIC_WIN_URL ||
          'https://drive.google.com/drive/folders/1BpFDS0fPPULKq1LtXkTrjF93H4Kn_0Yq',
      },
      {
        key: 'macos',
        label: 'ดาวน์โหลด macOS',
        platform: 'macOS',
        icon: Apple,
        url: TRIPLE_MUSIC_MAC_URL,
      },
    ],
  },
  {
    // Triple Idol (repo Triple-Idol) — แอป Windows สร้าง "ไอดอล AI" แล้วโพสต์ลง Facebook / Instagram / TikTok ตามตารางเอง
    // ล็อกอินด้วยบัญชี Triple School: ทุกบัญชีใช้ได้ 1 การ์ด · สมาชิกใช้ได้ 100 การ์ด
    // (server/src/services/tripleidolAccess.ts) · เพิ่ม 15 ต.ค. 2026
    slug: 'triple-idol',
    name: 'Triple Idol',
    tagline: 'ไอดอล AI ที่โพสต์คอนเทนต์ให้คุณทุกวัน',
    version: 'v1.0.8',
    logo: '/programs/triple-idol-mark.png',
    thumbnail: '/programs/triple-idol-cover.png',
    // คลิปคู่มือจัดการที่ /admin/programs — env var นี้เป็นแค่ลิงก์สำรอง
    videoUrl: import.meta.env.VITE_TRIPLE_IDOL_VIDEO_URL || '',
    screenshots: [],
    summary:
      'อัปโหลดรูปไอดอลหนึ่งรูป ตั้งวัน-เวลาโพสต์ แล้วปล่อยให้แอปทำที่เหลือ — คิดคอนเซปต์ เขียนแคปชัน ' +
      'เจนรูปหรือคลิปใหม่ให้ทุกโพสต์ และโพสต์ลง Facebook, Instagram, TikTok ตามตารางโดยอัตโนมัติ ' +
      'ประมวลผลบนเครื่องของคุณเอง หรือใช้ GPU บน Runpod เมื่อเครื่องไม่แรงพอ',
    features: [
      { icon: Sparkles, text: 'สร้างไอดอล AI จากรูปเดียว — ระบบคิดคอนเซปต์ เขียนแคปชัน และเจนรูป/คลิปใหม่ให้ทุกโพสต์' },
      { icon: CalendarClock, text: 'ตั้งวันและเวลาโพสต์ต่อการ์ด แล้วปล่อยให้แอปโพสต์เองตามตาราง ไม่ต้องเฝ้าหน้าจอ' },
      { icon: Share2, text: 'โพสต์ลง Facebook (โปรไฟล์ / เพจ / แชร์เข้ากลุ่ม) Instagram และ TikTok จากบัญชีที่เชื่อมไว้ในแอป' },
      {
        icon: Users,
        text:
          'ล็อกอินด้วยบัญชี Triple School — ทุกบัญชีใช้ได้ 1 การ์ด เชื่อม Facebook / Instagram / TikTok อย่างละ 1 บัญชี · ' +
          'สมาชิก Triple School ใช้ได้สูงสุด 100 การ์ด ไม่จำกัดบัญชี ปลดล็อกทันทีหลังสมัครสมาชิก',
      },
    ],
    highlights: [
      { label: 'ฟรี 1 การ์ด', sub: 'ทุกบัญชี Triple School' },
      { label: 'สมาชิก 100 การ์ด', sub: 'ปลดล็อกทันทีหลังสมัคร' },
      { label: '3 แพลตฟอร์ม', sub: 'Facebook · Instagram · TikTok' },
      { label: 'โพสต์อัตโนมัติ', sub: 'ตั้งเวลาแล้วปล่อยให้แอปทำ' },
    ],
    requirements: [
      'Windows 10 / 11 แบบ 64-bit · ไฟล์เดียว ไม่ต้องติดตั้ง Python',
      'macOS: เร็วๆ นี้',
      'Google Chrome สำหรับล็อกอินบัญชีโซเชียล (แอปเปิดหน้าต่างให้เอง)',
      'สร้างรูปบนเครื่อง: การ์ดจอ NVIDIA (แอปติดตั้ง Ollama + ComfyUI ให้ในคลิกเดียว) · ไม่มีการ์ดจอ: ใช้ GPU บน Runpod ผ่านแอป (ค่าเช่าคิดกับ Runpod แยกต่างหาก)',
    ],
    downloadNote:
      TRIPLE_IDOL_WIN_URL && TRIPLE_IDOL_MAC_URL
        ? undefined
        : !TRIPLE_IDOL_WIN_URL && !TRIPLE_IDOL_MAC_URL
          ? 'ลิงก์ดาวน์โหลดจะเปิดเร็ว ๆ นี้'
          : TRIPLE_IDOL_WIN_URL
            ? 'ตอนนี้ดาวน์โหลดได้เฉพาะ Windows · macOS เร็วๆ นี้'
            : 'ตอนนี้ดาวน์โหลดได้เฉพาะ macOS · Windows เร็วๆ นี้',
    downloads: [
      {
        key: 'windows',
        label: 'ดาวน์โหลด Windows',
        platform: 'Windows',
        icon: Monitor,
        url: TRIPLE_IDOL_WIN_URL,
      },
      {
        key: 'macos',
        label: 'ดาวน์โหลด macOS',
        platform: 'macOS',
        icon: Apple,
        url: TRIPLE_IDOL_MAC_URL,
      },
    ],
  },
  {
    // Klein Studio — แอป Windows สร้าง/แก้ภาพด้วย FLUX.3 Klein บนการ์ดจอของผู้ใช้เอง
    // โปรแกรม "แจกฟรี" ตัวแรกในคลัง (access: 'free') · เพิ่ม 21 ต.ค. 2026
    // โลโก้/ภาพหน้าจอ/ปก ตอนนี้เป็นภาพจำลองที่วาดไว้ — มีไฟล์จริงเมื่อไหร่แทนที่ไฟล์ใน public/programs/ ได้เลย
    slug: 'klein-studio',
    name: 'Klein Studio',
    tagline: 'โปรแกรมสร้างและแก้ภาพด้วย AI บนเครื่องของคุณ',
    version: 'v0.1.0',
    access: 'free',
    footer: 'course',
    footerText: '💡 อยากเขียน Prompt ให้ได้ภาพสวยแบบมือโปร? ดูคอร์สสอนใช้ AI ทำคอนเทนต์ได้ที่ Triple School',
    footerCta: { label: 'ดูคอร์ส', to: '/courses' },
    logo: '/programs/klein-studio-mark.svg',
    thumbnail: '/programs/klein-studio-cover.png',
    // คลิปคู่มือจัดการที่ /admin/programs — env var นี้เป็นแค่ลิงก์สำรอง
    videoUrl: import.meta.env.VITE_KLEIN_STUDIO_VIDEO_URL || '',
    screenshots: [
      { src: '/programs/klein-studio-create.png', alt: 'หน้าสร้างภาพจากข้อความของโปรแกรม Klein Studio' },
      { src: '/programs/klein-studio-edit.png', alt: 'หน้าแก้ภาพจากภาพอ้างอิงของโปรแกรม Klein Studio' },
    ],
    summary:
      'โปรแกรมสร้างภาพด้วย AI แจกฟรีสำหรับครีเอเตอร์ ใช้โมเดล FLUX.3 Klein จาก Black Forest Labs ' +
      'พิมพ์บรรยายภาพที่อยากได้ แล้วได้ภาพคุณภาพสูงภายในไม่ถึงนาที จะทำภาพปกคลิป ภาพโฆษณาสินค้า หรือแก้ภาพเดิมให้เป็นฉากใหม่ก็ได้ ' +
      'ประมวลผลบนการ์ดจอของคุณเองทั้งหมด ไม่ต้องสมัครสมาชิก ไม่ต้องเปิด ComfyUI ไม่ต้องรู้เรื่อง Python และไม่มีค่าใช้จ่ายรายภาพ',
    features: [
      { icon: ImageIcon, text: 'สร้างภาพจากข้อความ (Text-to-Image): ได้ภาพคมชัดราว 1 ล้านพิกเซล เลือกสัดส่วนได้ทั้ง 1:1, 16:9, 9:16, 4:3 และอื่น ๆ สั่งได้ครั้งละ 1–4 ภาพ' },
      { icon: Pencil, text: 'แก้ภาพจากภาพอ้างอิง: ใส่ภาพได้สูงสุด 10 ภาพ แล้วบรรยายผลลัพธ์ที่อยากได้ เช่น เปลี่ยนกลางวันเป็นกลางคืน หรือรวมหลายภาพเป็นภาพเดียว' },
      { icon: Lock, text: 'ทำงานบนเครื่องคุณ 100%: ภาพ, Prompt และภาพอ้างอิงไม่ถูกส่งออกนอกเครื่อง ส่วนอินเทอร์เน็ตใช้แค่ตอนดาวน์โหลดโมเดลครั้งแรก' },
      { icon: InfinityIcon, text: 'ฟรี สร้างได้ไม่จำกัด: ไม่ต้องสมัครสมาชิก ไม่มีค่ารายเดือน และไม่ต้องซื้อเครดิต' },
    ],
    highlights: [
      { label: 'สร้างภาพจากข้อความ', sub: 'ภาพคมชัด หลายสัดส่วน' },
      { label: 'แก้ภาพจากภาพอ้างอิง', sub: 'ใส่ได้สูงสุด 10 ภาพ' },
      { label: 'ออฟไลน์ 100%', sub: 'ภาพไม่ถูกส่งออกนอกเครื่อง' },
      { label: 'ฟรี ไม่จำกัด', sub: 'ไม่ต้องสมัครสมาชิก' },
    ],
    specs: [
      { label: 'ระบบ', value: 'Windows 10/11 64-bit' },
      { label: 'การ์ดจอ', value: 'NVIDIA RTX 20 series ขึ้นไป, VRAM 10 GB ขึ้นไป เช่น RTX 3060 12GB, 4070, 5070' },
      { label: 'ไดรเวอร์ NVIDIA', value: 'เวอร์ชัน 580 ขึ้นไป' },
      { label: 'RAM', value: '16 GB ขึ้นไป' },
      { label: 'พื้นที่ว่าง', value: 'ประมาณ 16 GB ขึ้นไป (เอนจิน 3.6 GB และโมเดล 12 GB ขึ้นไป)' },
      { label: 'ความเร็ว', value: 'บน RTX 5070 ใช้ประมาณ 30 วินาทีต่อภาพ' },
      { label: 'ไม่รองรับ', value: 'การ์ด AMD หรือ Intel, โน้ตบุ๊กที่ไม่มีการ์ดจอแยก, macOS', warn: true },
    ],
    installSteps: [
      'ดาวน์โหลดและติดตั้งโปรแกรม (ไฟล์ขนาด 121 MB)',
      'เปิดโปรแกรม แล้วโปรแกรมจะตรวจสเปกเครื่องให้อัตโนมัติ จากนั้นกด "ติดตั้งเอนจิน"',
      'เลือกรุ่นโมเดลแล้วกด "ดาวน์โหลด" (แนะนำรุ่น GGUF Q4 เพราะไม่ต้องสมัครบัญชีใด ๆ) เสร็จแล้วเริ่มสร้างภาพได้เลย',
    ],
    notes: [
      'แนะนำให้พิมพ์ Prompt เป็นภาษาอังกฤษ และบรรยายให้ละเอียด ทั้งวัตถุ แสง มุมกล้อง และสไตล์',
      'ภาพที่สร้างจากโปรแกรมใช้ตามใบอนุญาต FLUX Kommunity License ถ้าจะใช้เชิงพาณิชย์ ต้องเป็นผู้ที่มีรายได้ไม่ถึง 5 ล้านดอลลาร์ต่อปี และต้องตรวจภาพก่อนเผยแพร่',
    ],
    downloadNote: [
      ...(KLEIN_STUDIO_WIN_URL ? [] : ['ลิงก์ดาวน์โหลดจะเปิดเร็ว ๆ นี้']),
      'ต้องใช้การ์ดจอ NVIDIA RTX ที่มี VRAM 10 GB ขึ้นไป · Windows 10/11 64-bit',
      'ถ้า Windows ขึ้นคำเตือน ให้กด More info → Run anyway',
    ],
    downloads: [
      {
        key: 'windows',
        label: 'ดาวน์โหลดฟรี (Windows)',
        platform: 'Windows',
        icon: Monitor,
        // ลิงก์มาจาก env เท่านั้น (ดู KLEIN_STUDIO_WIN_URL ด้านบน) — โฟลเดอร์ Drive เป็นหน้าเว็บ ไม่ใช่ไฟล์ตรง → เปิดแท็บใหม่
        url: KLEIN_STUDIO_WIN_URL,
      },
      // macOS: โผล่เฉพาะเมื่อตั้ง VITE_KLEIN_STUDIO_MAC_URL แล้ว (ตอนนี้โปรแกรมยังไม่รองรับ)
      ...(KLEIN_STUDIO_MAC_URL
        ? [{ key: 'macos', label: 'ดาวน์โหลดฟรี (macOS)', platform: 'macOS', icon: Apple, url: KLEIN_STUDIO_MAC_URL }]
        : []),
    ],
  },
  {
    // MV Studio (programs/mv-studio) — แอป Windows/Mac ทำมิวสิกวิดีโอด้วย AI · เพิ่ม ธ.ค. 2026
    // ตัวติดตั้งตัวเดียวแจกทุกคน (รุ่นฟรี) · ล็อกอินด้วยบัญชี Triple School · ตัวเต็มปลดล็อกเมื่อซื้อในหน้านี้ หรือเป็นสมาชิกรายปี
    // (server/src/services/mvstudioAccess.ts) — แอปโหลดส่วนเสริมรุ่นเต็มเองหลังซื้อ ไม่ต้องติดตั้งใหม่
    slug: 'mv-studio',
    name: 'MV Studio',
    tagline: 'เพลงเดียว ได้ MV ทั้งเรื่องด้วย AI',
    version: 'v1.0.0',
    access: 'free',
    // ซื้อตัวเต็มได้ในหน้านี้เลย (สินค้า = คอร์สชนิด 'program' ที่ไม่โผล่ในแคตตาล็อก · migration 081)
    footer: 'purchase',
    logo: '/programs/mv-studio-mark.svg',
    // ภาพการ์ด = key art ไม่มีตัวหนังสือ (การ์ดใส่ชื่อทับเอง) · ภาพมีชื่อ mv-studio-cover.jpg ใช้แชร์ลิงก์
    thumbnail: '/programs/mv-studio-card.jpg',
    // คลิปคู่มือจัดการที่ /admin/programs — env var นี้เป็นแค่ลิงก์สำรอง
    videoUrl: import.meta.env.VITE_MVSTUDIO_VIDEO_URL || '',
    screenshots: [
      { src: '/programs/mv-studio-song.png', alt: 'หน้าเลือกแนวเพลงและเล่าเรื่องของ MV Studio' },
      { src: '/programs/mv-studio-style.png', alt: 'หน้าเลือกสไตล์ภาพและตัวละครของ MV Studio' },
      { src: '/programs/mv-studio-result.jpg', alt: 'ผลงานมิวสิกวิดีโอที่ MV Studio ทำเสร็จแล้ว' },
    ],
    summary:
      'โหลดฟรี ล็อกอินด้วยบัญชี Triple School แล้วให้ AI แต่งเพลง สร้างนักแสดง และทำ MV ทั้งเรื่อง ใช้คู่กับ AI ผู้ช่วยที่ติดตั้งในเครื่องคุณ · ค่า AI เริ่มต้นราว 150 บาท/MV ' +
      'อยากได้ครบทุกฟีเจอร์ ซื้อตัวเต็มในหน้านี้ แอปปลดล็อกให้เองไม่ต้องติดตั้งใหม่ · สมาชิกรายปีใช้ตัวเต็มได้เลย',
    features: [
      { icon: Music, text: 'AI แต่งเพลง วางเรื่อง สร้างนักแสดงและฉาก จนได้ MV ทั้งเรื่อง (ตัวเต็มใช้เพลงของคุณเองได้)' },
      { icon: Users, text: 'ล็อกอินด้วยบัญชี Triple School · ใช้ได้ทั้ง Windows และ Mac' },
      { icon: Sparkles, text: 'ตัวเต็ม: ซื้อครั้งเดียว (หรือเป็นสมาชิกรายปี) แอปปลดล็อกให้เอง' },
    ],
    highlights: [
      { label: 'ดาวน์โหลดฟรี', sub: 'ทุกบัญชี Triple School' },
      { label: 'ตัวเต็ม', sub: 'ซื้อครั้งเดียว · สมาชิกรายปีใช้ได้เลย' },
      { label: 'อัปเดตอัตโนมัติ', sub: 'ไม่ต้องโหลดใหม่' },
      { label: 'Windows และ Mac', sub: 'Windows 10/11 · macOS' },
    ],
    requirements: [
      'Windows 10/11 หรือ macOS + อินเทอร์เน็ต',
      'AI ผู้ช่วยที่ติดตั้งในเครื่อง เช่น Claude Code, Codex (ChatGPT), Antigravity (Gemini) หรือ Copilot',
    ],
    downloadNote: 'ใช้ได้ทั้ง Windows และ Mac',
    downloads: [
      {
        key: 'windows',
        label: 'ดาวน์โหลดฟรี',
        platform: 'Windows / Mac',
        icon: Monitor,
        url: MVSTUDIO_DOWNLOAD_URL,
      },
    ],
  },
  {
    slug: 'vdo-eng-post',
    name: 'Auto Motion Post',
    access: 'paid',
    tagline: 'จาก 1 คน สู่กองทัพ 100 เพจ',
    version: '0.3.8',
    logo: '/programs/vdo-eng-post-mark.png',
    thumbnail: '/programs/vdo-eng-post/templates/cover.jpg',
    screenshots: [
      { src: '/programs/vdo-eng-post-home.png', alt: 'หน้าแรกและรายการช่องของ Auto Motion Post' },
      { src: '/programs/vdo-eng-post-schedule.png', alt: 'หน้าตั้งวันและเวลาโพสต์ของ Auto Motion Post' },
    ],
    summary: 'สร้างคลิปเล่าเรื่องแนวตั้งด้วย Motion Toon จาก Triple Viral ตั้งวันและเวลาโพสต์รายสัปดาห์ ตรวจหัวข้อชุดแรก แล้วเปิดให้ระบบผลิตล่วงหน้า 2 ชั่วโมงและโพสต์อัตโนมัติ',
    features: [
      { icon: Users, text: 'แยกบัญชี ตาราง และคิวตามช่อง' },
      { icon: Sparkles, text: 'เลือกเทมเพลต เสียงพากย์ และความยาวคลิป' },
      { icon: CalendarClock, text: 'ตั้งเวลาโพสต์รายสัปดาห์และวนต่อเนื่อง' },
      { icon: Share2, text: 'เข้าสู่ระบบผ่าน Chrome และโพสต์ Reels ลงเพจ Facebook' },
    ],
    highlights: [{ label: '2 ชม.', sub: 'เริ่มผลิตก่อนเวลาโพสต์' }],
    requirements: ['Windows พร้อม Python 3.13, FFmpeg, Chrome และ Codex CLI', 'KIE API Key และบัญชี Facebook ที่จัดการเพจได้'],
    downloads: [
      {
        key: 'windows',
        label: 'ดาวน์โหลดสำหรับ Windows',
        platform: 'Windows',
        icon: Monitor,
        // The server checks purchase access before issuing a download link.
        url: '',
      },
    ],
  },
  {
    slug: 'affiliate-link-post',
    name: 'Thaimart Affiliate Auto',
    access: 'paid',
    tagline: 'ทำ Thaimart Affiliate ตั้งแต่หาของยันแปะลิงก์',
    version: '0.1.5',
    logo: '/programs/affiliate-link-post/thaimart-icon.png',
    thumbnail: '/programs/affiliate-link-post/templates/c0aee3000080.jpg',
    screenshots: [
      { src: '/programs/affiliate-link-post/rules.png', alt: 'ตั้งกฎคัดสินค้า Thaimart' },
      { src: '/programs/affiliate-link-post/schedule.png', alt: 'ตั้งเวลาโพสต์ของแต่ละเพจ' },
    ],
    summary: 'คัดสินค้า Thaimart Affiliate ทำภาพและแคปชันด้วย AI แล้วตั้งเวลาโพสต์พร้อมลิงก์บนเพจ Facebook',
    features: [
      { icon: Pencil, text: 'กรองด้วยคำค้น ราคา และค่าคอมมิชชัน' },
      { icon: Sparkles, text: 'เลือกเทมเพลตภาพและสไตล์ข้อความ' },
      { icon: CalendarClock, text: 'ตั้งตารางแยกเพจและเลือกตำแหน่งลิงก์' },
    ],
    highlights: [{ label: '1 แถว', sub: 'ต่อ 1 เพจ Facebook' }],
    downloads: [{ key: 'windows', label: 'ดาวน์โหลดสำหรับ Windows', platform: 'Windows', icon: Monitor, url: '' }],
  },
  {
    // ยังไม่เปิดขาย: ขั้นตอนวันเปิดขายอยู่ใน docs/shopee-affiliate-auto/SERVER-CHANGES.md
    slug: 'shopee-affiliate-auto',
    name: 'Shopee Affiliate Auto',
    access: 'paid',
    comingSoon: true,
    tagline: 'หาของใน Shopee ทำเป็นคลิป โพสต์พร้อมลิงก์',
    version: '1.0.0',
    logo: '/programs/shopee-affiliate-auto/icon.svg',
    thumbnail: '/programs/shopee-affiliate-auto/cover.svg',
    screenshots: [],
    summary: 'หาสินค้า Shopee ตามกฎ ทำลิงก์ Affiliate เขียนบท ทำคลิปแนวตั้งด้วยบัญชี Meta AI ของคุณ แล้วโพสต์ลง Facebook Reels, YouTube Shorts และ Shopee Video',
    features: [
      { icon: Pencil, text: 'กรองสินค้าด้วยคำค้น ราคา ค่าคอม ยอดขาย และคะแนนรีวิว' },
      { icon: Sparkles, text: 'ทำคลิป 9:16 ยาว 10, 20 หรือ 30 วินาที' },
      { icon: CalendarClock, text: 'ตั้งเวลาได้ถึง 30 คลิปต่อวันต่อชุด' },
    ],
    highlights: [],
    downloads: [{ key: 'windows', label: 'ดาวน์โหลดสำหรับ Windows', platform: 'Windows', icon: Monitor, url: '' }],
  },
];

/** โปรแกรมที่ประกาศแล้ว — หน้าไหนที่ลิสต์หรือค้นหาโปรแกรมให้คนทั่วไปเห็น ต้องใช้ตัวนี้ ไม่ใช่ PROGRAMS */
export const VISIBLE_PROGRAMS: readonly Program[] = PROGRAMS.filter((p) => !p.hidden);

export const getProgram = (slug?: string): Program | undefined =>
  PROGRAMS.find((p) => p.slug === slug);

// ลิงก์ที่ชี้ไป "ตัวไฟล์" ตรงๆ (ลงท้าย .exe/.msi/.dmg/.pkg/.zip) → กดแล้วโหลดทันที
// ส่วนลิงก์หน้าเว็บฝากไฟล์ (MediaFire/Drive) ชี้ไปหน้า HTML ไม่ใช่ไฟล์ ถ้าเปิดในแท็บเดิม
// ผู้ใช้จะหลุดออกจากเว็บเราไปเลย → ต้องเปิดแท็บใหม่แทน
// หมายเหตุ: MediaFire อย่าง `.../Triple_Voice.exe/file` ลงท้ายด้วย /file ไม่ใช่ .exe
// จึงถูกจัดเป็นลิงก์หน้าเว็บอย่างถูกต้อง
export const isDirectFileUrl = (url: string) => /\.(exe|msi|dmg|pkg|zip)(\?|$)/i.test(url);
