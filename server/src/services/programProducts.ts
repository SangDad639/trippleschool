// "สินค้าโปรแกรม" (courses.content_type = 'program' · migration 081)
//   ขายผ่านระบบซื้อคอร์สเดิมทั้งหมด (enroll + สลิป + Thunder + ค่าคอม + แอดมินอนุมัติ) แต่ไม่ใช่คอร์สที่ผู้ใช้ควรเห็น
//   → ทุกจุดที่โชว์คอร์ส/ทิปให้ผู้ใช้กรองออกด้วย NOT_PROGRAM_SQL · เปิด /courses/<slug> ตรง ๆ ได้ 404 พร้อม
//     program_slug ให้หน้าเว็บพาไป /programs/<program_slug> (pages/CourseDetail.tsx)
//   ตอนนี้มีตัวเดียว: MV Studio ตัวเต็ม (slug คอร์ส = MVSTUDIO_COURSE_SLUG → หน้า /programs/mv-studio)
import { mvstudioCourseSlug } from './mvstudioAccess.js';

export const PROGRAM_CONTENT_TYPE = 'program';

/** เงื่อนไข SQL กรองสินค้าโปรแกรมออก — ใส่ alias ของตาราง courses */
export function notProgramSql(alias = 'c'): string {
  return `${alias}.content_type <> '${PROGRAM_CONTENT_TYPE}'`;
}

export function isProgramRow(row: { content_type?: string | null } | null | undefined): boolean {
  return row?.content_type === PROGRAM_CONTENT_TYPE;
}

/** slug ของหน้า /programs/<slug> (src/components/programs/programsData.ts) ที่ขายแถวคอร์สนี้ */
export function programPageSlugFor(courseSlug: string, env: NodeJS.ProcessEnv = process.env): string {
  return courseSlug === mvstudioCourseSlug(env) ? 'mv-studio' : courseSlug;
}

/** body ของ 404 เมื่อมีคนเปิดสินค้าโปรแกรมเป็นคอร์ส — FE เห็น code นี้แล้วพาไปหน้าโปรแกรม */
export function programNotCourseBody(courseSlug: string) {
  return {
    error: 'รายการนี้เป็นโปรแกรม ไม่ใช่คอร์ส',
    code: 'PROGRAM_PRODUCT',
    program_slug: programPageSlugFor(courseSlug),
  };
}
