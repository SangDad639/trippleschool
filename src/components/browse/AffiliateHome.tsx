import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Clock3, Link2 } from 'lucide-react';
import { getProgram } from '@/components/programs/programsData';
import { samples, templateImage, templates } from '@/components/programs/affiliateLinkPostContent';
import { clipStyles, previewImage, samples as videoSamples } from '@/components/programs/shopeeAffiliateAutoContent';

const thaimart = getProgram('affiliate-link-post')!;
const shopee = getProgram('shopee-affiliate-auto')!;
const options = [shopee, thaimart].filter(program => !program.hidden);

export default function AffiliateHome() {
  const [program, setProgram] = useState(options[0]);
  if (!program) return null;
  const video = program.slug === shopee.slug;
  const url = `/programs/${program.slug}`;
  const [morning, noon, evening] = samples;
  const [demo, pitcher, cup] = videoSamples;
  const images = video
    ? [pitcher.image, cup.image, demo.image].map(previewImage)
    : [morning.image, noon.image, evening.image].map(templateImage);
  return (
    <section className="dark-stage overflow-hidden bg-[#100e0e] bg-[radial-gradient(ellipse_at_76%_52%,#5c201b,transparent_50%),linear-gradient(to_bottom,transparent_75%,#141414)]">
      <div className="mx-auto grid max-w-[1344px] items-center gap-7 px-4 pb-8 pt-24 sm:px-8 md:grid-cols-[1.05fr_1fr] md:px-12 md:pb-12 md:pt-28">
        <div className="min-w-0">
          {options.length > 1 && (
            <div role="group" aria-label="โปรแกรม Affiliate" className="mb-5 inline-flex gap-1 rounded-xl border border-white/15 bg-black/30 p-1">
              {options.map(item => (
                <button key={item.slug} aria-pressed={program === item} onClick={() => setProgram(item)}
                  className="rounded-lg px-4 py-2 text-sm font-medium text-gray-300 hover:text-white aria-pressed:bg-white aria-pressed:text-black">
                  {item === shopee ? 'Shopee' : 'Thaimart'}
                </button>
              ))}
            </div>
          )}
          <div className="flex items-center gap-2.5">
            <img src={program.logo} alt="" width={40} height={40} className="size-9 rounded-xl md:size-10" />
            <div>
              <h1 className="text-lg font-semibold leading-tight text-white lg:text-xl">{program.name}</h1>
              <p className="mt-0.5 flex items-center gap-2 text-sm text-[#ff9788]">
                <span aria-hidden="true" className="size-1.5 rounded-full bg-[#ff6352]" />
                Windows · v{program.version}{program.comingSoon && ' · เตรียมเปิดตัว'}
              </p>
            </div>
          </div>
          <p className="mt-3 text-[clamp(2rem,9.2vw,3rem)] font-bold leading-[1.19] tracking-tight text-white md:text-[clamp(2rem,4.35vw,3.8rem)]">
            {video ? <>คัดสินค้า Shopee<br />ทำคลิปพร้อมแปะลิงก์</> : <>คัดสินค้าให้ตรงเพจ<br />ตั้งโพสต์พร้อมลิงก์</>}
          </p>
          <p className="mt-4 max-w-[30rem] text-base leading-relaxed text-gray-300 lg:text-lg">
            {video
              ? 'เลือกสินค้าตามค่าคอม ให้ AI เขียนบทและทำคลิปรีวิว ตั้งเวลาโพสต์ลง Reels, Shorts และ Shopee Video'
              : 'คัดสินค้า Thaimart ตามค่าคอมที่ตั้งไว้ ให้ AI ทำภาพและแคปชัน แล้วโพสต์ลง Facebook ตามเวลาของแต่ละเพจ'}
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-2">
            <Link to={url} className={`inline-flex items-center gap-2 rounded-xl ${video ? 'bg-[#cc3d0a]' : 'bg-[#db2523]'} px-5 py-3 font-semibold text-white transition-colors hover:bg-red-700`}>
              {program.comingSoon ? 'ดูรายละเอียดโปรแกรม' : 'ดูรายละเอียดและราคา'} <ArrowRight aria-hidden="true" size={18} />
            </Link>
            <Link to={url + '#templates'} className="py-3 text-sm font-medium text-white underline decoration-white/40 underline-offset-4 hover:decoration-white sm:text-base">
              ดู {video ? clipStyles.length : templates.length} เทมเพลต
            </Link>
          </div>
        </div>

        <figure className="relative isolate mx-auto flex w-full max-w-[560px] items-center justify-center py-2">
          <img src={images[0]} alt="" width={1080} height={1080}
            className="absolute left-[5%] -z-10 w-[48%] -rotate-[14deg] rounded-2xl border border-white/20 brightness-75" />
          <img src={images[1]} alt="" width={1080} height={1080}
            className="absolute right-[5%] -z-10 w-[48%] rotate-[14deg] rounded-2xl border border-white/20 brightness-75" />
          <div className="w-[62%] rounded-[20px] border border-white/15 bg-[#211f20] p-2 text-white shadow-[0_18px_45px_#0009] sm:p-3">
            <div className="mb-2 flex items-center justify-between gap-1 px-1 text-xs sm:mb-3 sm:text-sm">
              <strong className="font-medium">{video ? demo.channel : evening.page}</strong>
              <span className="flex items-center gap-1 text-gray-300"><Clock3 aria-hidden="true" size={14} /> {video ? `${demo.seconds} วินาที` : evening.time}</span>
            </div>
            <img src={images[2]} alt={video ? 'ภาพเทมเพลตเดโมสินค้า' : 'ตัวอย่างโพสต์โคมไฟของเพจแต่งห้องเล็ก'} width={1080} height={1080} fetchPriority="high" className="w-full rounded-xl" />
            <div className="mt-2 flex items-center gap-1.5 px-1 text-xs text-gray-200 sm:mt-3 sm:text-sm">
              <Link2 aria-hidden="true" className="size-4 shrink-0 text-[#ff8879]" /> {video ? demo.link : 'พิกัดในคอมเมนต์แรก'}
            </div>
          </div>
          <figcaption className="sr-only">ภาพจากเทมเพลตของ {program.name}</figcaption>
        </figure>
      </div>
    </section>
  );
}
