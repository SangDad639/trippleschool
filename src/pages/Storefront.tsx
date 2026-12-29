import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import PublicHeader from '@/components/PublicHeader';
import AffiliateHome from '@/components/browse/AffiliateHome';
import NewestMosaic from '@/components/browse/NewestMosaic';
import { templates } from '@/components/programs/affiliateLinkPostContent';
import ProgramCard from '@/components/programs/ProgramCard';
import ComingSoon from '@/components/programs/ComingSoon';
import { VISIBLE_PROGRAMS } from '@/components/programs/programsData';
import NetflixRow from '@/components/browse/NetflixRow';
import NetflixCard from '@/components/browse/NetflixCard';
import CoursePrice from '@/components/CoursePrice';
import StarRating from '@/components/StarRating';
import { difficultyLabels, isBestseller, isNewCourse, type BrowseCourse } from '@/components/browse/browseRows';
import { Badge } from '@/components/ui/badge';
import { BookOpen, ChevronRight, Loader2, Sparkles, Star } from 'lucide-react';

interface ContinueItem {
  course_id: number;
  course_slug: string;
  course_name: string;
  thumbnail_url: string;
  /** เวลาปกเปลี่ยนล่าสุด (จาก /enrollments/mine) — ต่อท้าย URL ปกให้รูปเปลี่ยนทันที */
  cover_rev?: string | null;
  total_lessons: number;
  progress_percent: number;
  last_lesson_id: number | null;
  updated_at: string;
}

const newestPrograms = [...VISIBLE_PROGRAMS].reverse().slice(0, 5);
const teasers: Record<string, string> = {
  'shopee-affiliate-auto': 'หาสินค้า Shopee ตามกฎที่ตั้งไว้ ทำคลิปแนวตั้งด้วย AI แล้วโพสต์พร้อมลิงก์ลง Reels, Shorts และ Shopee Video',
  'affiliate-link-post': 'คัดสินค้าจาก Thaimart ตามค่าคอมที่ต้องการ ให้ AI ทำภาพและแคปชัน แล้วโพสต์พร้อมลิงก์ลงเพจ Facebook',
  'vdo-eng-post': 'ทำคลิปพร้อมเสียงพากย์ ตั้งคิวลง Facebook Reels',
  'mv-studio': 'ให้ AI วางเรื่องและตัดต่อ MV เต็มเพลงพร้อมซับ',
  'klein-studio': 'สร้างภาพจากข้อความและแก้ภาพด้วย AI บนคอมของคุณ',
  'triple-idol': 'สร้างไอดอล AI จากรูปเดียว ตั้งโพสต์ลง 3 แพลตฟอร์ม',
};

function SectionHeading({ title, to }: { title: string; to: string }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-3">
      <h2 className="text-xl font-semibold md:text-2xl">{title}</h2>
      <Link to={to} aria-label={to === '/courses' ? 'ดูคอร์สทั้งหมด' : 'ดูโปรแกรมทั้งหมด'}
        className="inline-flex min-h-11 shrink-0 items-center gap-1 text-sm font-medium text-[#FFB300] hover:underline">
        ดูทั้งหมด <ChevronRight aria-hidden="true" className="size-4" />
      </Link>
    </div>
  );
}

const Storefront = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [courses, setCourses] = useState<BrowseCourse[]>([]);
  const [continueItems, setContinueItems] = useState<ContinueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const searchQuery = searchParams.get('q') ?? '';

  function setSearchQuery(value: string) {
    const next = new URLSearchParams(searchParams);
    if (value) next.set('q', value);
    else next.delete('q');
    setSearchParams(next, { replace: true });
  }

  function loadCourses() {
    setLoading(true);
    setLoadFailed(false);
    api
      .getCourses()
      .then(setCourses)
      .catch(() => setLoadFailed(true))
      .finally(() => setLoading(false));
  }
  useEffect(loadCourses, []);

  const retryCourses = loadFailed && (
    <div role="alert" className="flex items-center justify-center gap-3 py-8 text-sm text-muted-foreground">
      โหลดคอร์สไม่สำเร็จ
      <button onClick={loadCourses} className="min-h-11 font-semibold text-brand underline underline-offset-4">ลองอีกครั้ง</button>
    </div>
  );

  // Continue-watching rail (logged-in only, most recent first).
  useEffect(() => {
    if (!user) {
      setContinueItems([]);
      return;
    }
    api
      .getMyEnrollments('approved')
      .then((rows: ContinueItem[]) =>
        setContinueItems(
          rows
            .filter((r) => r.progress_percent > 0 && r.progress_percent < 100)
            .sort((a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime())
        )
      )
      .catch(() => setContinueItems([]));
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // หน้า Home โชว์เฉพาะคอร์สที่ "เปิดแล้ว" (มีบทเรียนอย่างน้อย 1 บท) — คอร์สเปล่า
  // (Coming Soon) ยังอยู่ใน /courses ตามปกติ แต่ไม่ถูกเอามาขึ้น Billboard/rail ใดๆ
  const launched = courses.filter((c) => Number(c.lesson_count) > 0);

  // Latest launched courses, excluding single-episode tips.
  const newestCourses = [...launched]
    .filter((c) => c.content_type !== 'tip')
    .sort((a, b) => new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime())
    .slice(0, 5);
  // "คอร์สแนะนำ" กติกาเดิม: is_featured ตามลำดับ display_order จาก backend
  const featured = launched.filter((c) => c.is_featured);

  const seeAllButton = (
    <button
      onClick={() => navigate('/courses')}
      className="inline-flex shrink-0 items-center gap-1 rounded-full border border-[#FFB300]/40 px-3 py-1 text-xs md:text-sm font-semibold text-[#FFB300] transition-colors hover:bg-[#FFB300]/10"
    >
      ดูทั้งหมด
      <ChevronRight className="h-3.5 w-3.5" />
    </button>
  );

  const query = searchQuery.trim().toLowerCase();
  const searchResults = query
    ? courses.filter(
        (c) =>
          c.name.toLowerCase().includes(query) ||
          c.description?.toLowerCase().includes(query) ||
          c.instructor_name?.toLowerCase().includes(query)
      )
    : [];

  const matchingPrograms = query
    ? VISIBLE_PROGRAMS.filter(program => [program.name, program.tagline, program.slug].some(value => value.toLowerCase().includes(query)))
    : [];
  const resultCount = matchingPrograms.length + searchResults.length;

  if (query) {
    return (
      <div className="min-h-screen bg-background text-foreground overflow-x-clip">
        <PublicHeader overlay search={{ query: searchQuery, onChange: setSearchQuery }} />
        <div key="results" className="mx-auto max-w-[1344px] px-4 pb-16 pt-32 sm:px-8 sm:pt-24 md:px-12">
          <p className="text-gray-400 text-sm mb-4" role="status">
            ผลการค้นหา “{searchQuery.trim()}” {loading ? 'กำลังโหลดคอร์ส…' : `รวม ${resultCount} รายการ`}
          </p>
          {!loading && !loadFailed && resultCount === 0 ? (
            <p className="text-center text-gray-400 py-24">ไม่พบโปรแกรม คอร์ส หรือ Tip ที่ค้นหา ลองใช้คำอื่นดูนะ</p>
          ) : (
            <div className="grid grid-cols-1 min-[540px]:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
              {matchingPrograms.map(program => <ProgramCard key={program.slug} program={program} />)}
              {searchResults.map((course) => (
                <NetflixCard
                  key={course.id}
                  course={course}
                  variant="grid"
                  statusBadge={
                    course.content_type === 'tip' ? (
                      <Badge className="bg-sky-500/90 text-white text-[10px] px-1.5 py-0.5">💡 Tip</Badge>
                    ) : undefined
                  }
                  onClick={() => navigate(`/courses/${course.slug}?ep=latest`)}
                />
              ))}
            </div>
          )}
          {retryCourses}
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background text-foreground overflow-x-clip">
      <PublicHeader overlay search={{ query: searchQuery, onChange: setSearchQuery }} />

      <main>
        <AffiliateHome />
        <div className="mx-auto max-w-[1344px] pt-6 sm:pt-8">
          {continueItems.length > 0 && (
            <NetflixRow compact title="เรียนต่อของฉัน">
              {continueItems.map((item) => (
                <NetflixCard
                  key={`cont-${item.course_id}`}
                  course={{
                    id: item.course_id,
                    name: item.course_name,
                    slug: item.course_slug,
                    thumbnail_url: item.thumbnail_url,
                    cover_rev: item.cover_rev ?? null,
                    total_lessons: item.total_lessons,
                  } as BrowseCourse}
                  variant="grid"
                  progressPercent={item.progress_percent}
                  onClick={() =>
                    item.last_lesson_id
                      ? navigate(`/app/courses/${item.course_slug}/learn/${item.last_lesson_id}`)
                      : navigate(`/courses/${item.course_slug}`)
                  }
                />
              ))}
            </NetflixRow>
          )}

          <section className="mb-8 px-4 sm:px-8 md:px-12">
            <SectionHeading title="โปรแกรมใหม่" to="/programs" />
            <NewestMosaic items={newestPrograms.map(program => ({
              key: program.slug,
              href: `/programs/${program.slug}`,
              title: program.name,
              image: program.thumbnail,
              cropHeadline: program.slug === 'affiliate-link-post',
              badge: program.comingSoon && <ComingSoon placement="featured" />,
              program: {
                logo: program.logo,
                cta: program.comingSoon ? 'ดูรายละเอียดโปรแกรม' : program.slug === 'shopee-affiliate-auto' ? 'ดูรายละเอียดและราคา' : undefined,
                description: teasers[program.slug] ?? program.tagline,
                highlights: program.slug === 'shopee-affiliate-auto'
                  ? ['คัดตามค่าคอม', 'คลิปแนวตั้ง 9:16', 'ตั้งเวลาโพสต์']
                  : program.slug === 'affiliate-link-post'
                  ? [`${templates.length} เทมเพลต`, 'ตั้งเวลาแยกเพจ', 'เลือกตำแหน่งลิงก์ได้']
                  : undefined,
              },
            }))} />
          </section>

          {loading ? (
            <div role="status" className="flex justify-center gap-2 py-12 text-muted-foreground">
              <Loader2 aria-hidden="true" className="size-5 motion-safe:animate-spin" />กำลังโหลดคอร์ส…
            </div>
          ) : newestCourses.length > 0 && (
            <section className="mb-8 px-4 sm:px-8 md:px-12">
              <SectionHeading title="คอร์สใหม่" to="/courses" />
              <NewestMosaic items={newestCourses.map(course => ({
                key: String(course.id),
                href: `/courses/${course.slug}?ep=latest`,
                title: course.name,
                image: api.courseCoverUrl(course, 'card', { pick: 'lesson' }),
                badge: <>
                  {isBestseller(course) && <Badge className="flex items-center gap-1 bg-orange-700 px-2 text-[11px] text-white"><Star aria-hidden="true" className="size-3 fill-white" />ขายดี</Badge>}
                  {isNewCourse(course.created_at) && <Badge className="flex items-center gap-1 bg-emerald-800 px-2 text-[11px] text-white"><Sparkles aria-hidden="true" className="size-3" />ใหม่</Badge>}
                </>,
                detail: (
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-300">
                    <span className="flex items-center gap-1"><BookOpen aria-hidden="true" className="size-3.5" />{Number(course.lesson_count)} บท</span>
                    <span className="hidden sm:inline">{difficultyLabels[course.difficulty] || 'เริ่มต้น'}</span>
                    {Number(course.review_count) > 0 && <StarRating value={course.avg_rating ?? 0} count={Number(course.review_count)} size={12} />}
                    <CoursePrice price={course.price} discountPrice={course.discount_price} isFree={course.is_free === true} />
                  </div>
                ),
              }))} />
            </section>
          )}

          {/* Featured courses keep the existing backend order. */}
          {featured.length > 0 && (
            <NetflixRow compact title="คอร์สแนะนำ" action={seeAllButton}>
              {featured.map((course) => (
                <NetflixCard
                  key={`featured-${course.id}`}
                  course={course}
                  variant="grid"
                  onClick={() => navigate(`/courses/${course.slug}?ep=latest`)}
                />
              ))}
            </NetflixRow>
          )}

          {retryCourses}
          {!loading && !loadFailed && courses.length === 0 && (
            <p className="text-center text-gray-400 py-24">ยังไม่มีคอร์สเปิดสอนในขณะนี้</p>
          )}
        </div>
      </main>

      <footer className="px-4 md:px-12 xl:px-36 py-10 text-center text-gray-500 text-xs">
        Triple School — คอร์สเรียนออนไลน์
      </footer>
    </div>
  );
};

export default Storefront;
