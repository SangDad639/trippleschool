import { useState } from 'react';
import { Check, ChevronLeft, ChevronRight, Clock3, Link2, X } from 'lucide-react';
import {
  MAX_CLIPS_PER_DAY, clipStyles, previewImage, rejectReason, sampleProducts, samples,
} from './shopeeAffiliateAutoContent';

// ส่วนที่ผู้ชมลองกดเองได้ในหน้า Shopee Affiliate Auto — ทุกตัวอย่างเป็นข้อมูลสมมติ ไม่เรียก API
const choice = 'min-h-11 rounded-lg px-3 font-medium text-[#e9d9c6] ring-1 ring-inset ring-white/15 transition-colors hover:ring-[#ffb45c] aria-pressed:bg-[#ff9a1f] aria-pressed:text-[#191310] aria-pressed:ring-[#ff9a1f]';

export function ClipPreview() {
  const [active, setActive] = useState(0);
  const sample = samples[active];
  return (
    <div className="mx-auto w-full max-w-[410px]">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium">ตัวอย่างเปิดคลิป</span>
        <div role="group" aria-label="เลือกความยาวคลิป" className="flex gap-1.5">
          {samples.map(({ seconds }, index) => (
            <button key={seconds} aria-pressed={active === index} onClick={() => setActive(index)}
              className={`${choice} min-h-10 px-2.5 text-sm`}>{seconds} วิ</button>
          ))}
        </div>
      </div>
      <figure className="overflow-hidden rounded-[22px] border border-white/15 bg-[#1e1c1c] p-3 shadow-[0_20px_54px_-16px_#000a]">
        <img className="aspect-square w-full rounded-xl object-cover" src={previewImage(sample.image)}
          width={1080} height={1080} alt={`ภาพเทมเพลต${sample.product}`} fetchPriority="high" />
        <figcaption aria-live="polite" className="px-1 pb-1 pt-3">
          <div className="flex flex-wrap items-center justify-between gap-1 text-sm">
            <strong>{sample.channel}</strong>
            <span className="flex items-center gap-1.5 text-gray-300"><Clock3 size={14} />{sample.seconds} วินาที</span>
          </div>
          <p className="my-2 text-sm leading-relaxed text-gray-200">{sample.line}</p>
          <p className="flex items-center gap-2 text-sm text-[#ffae82]"><Link2 size={16} />{sample.link}</p>
        </figcaption>
      </figure>
    </div>
  );
}

/** ลองตั้งกฎสินค้า: ชิ้นที่ไม่ผ่านบอกเหตุผล */
export function ProductRules() {
  const [rules, setRules] = useState({ rate: 8, rating: 4.5, inStockOnly: true });
  const checked = sampleProducts.map((product) => ({ ...product, reason: rejectReason(product, rules) }));
  const passed = checked.filter((product) => !product.reason).length;
  return (
    <div className="grid gap-8 md:grid-cols-[17rem_minmax(0,1fr)] md:gap-12">
      <div className="space-y-5">
        <RuleChoice label="ค่าคอมขั้นต่ำ" values={[4, 8, 12]} unit="%" value={rules.rate} onPick={(rate) => setRules({ ...rules, rate })} />
        <RuleChoice label="คะแนนรีวิวขั้นต่ำ" values={[4, 4.5, 4.8]} unit="" value={rules.rating} onPick={(rating) => setRules({ ...rules, rating })} />
        <label className="flex min-h-11 cursor-pointer items-center gap-3 text-[#e9d9c6]">
          <input type="checkbox" checked={rules.inStockOnly} onChange={(e) => setRules({ ...rules, inStockOnly: e.target.checked })} className="size-5 accent-[#ff9a1f]" />
          เฉพาะสินค้าที่มีของ
        </label>
      </div>
      <div className="min-w-0">
        <ul className="divide-y divide-white/10 border-y border-white/10">
          {checked.map(({ name, price, rate, rating, reason }) => (
            <li key={name} className="grid grid-cols-[1.5rem_minmax(0,1fr)_auto] items-center gap-x-3 py-3">
              {reason ? <X aria-hidden="true" className="size-5 text-[#ff9d8a]" /> : <Check aria-hidden="true" className="size-5 text-[#ffb45c]" />}
              <span className="min-w-0">
                <span className={`block ${reason ? 'text-[#b9a48f]' : 'text-white'}`}>{name}</span>
                <span className="block text-sm tabular-nums text-[#b9a48f]">{price} บาท · คอม {rate}% · {rating} ดาว</span>
              </span>
              <span className={`text-sm ${reason ? 'text-[#ff9d8a]' : 'text-[#ffb45c]'}`}>{reason ? `ไม่ผ่าน ${reason}` : 'ผ่าน'}</span>
            </li>
          ))}
        </ul>
        <p aria-live="polite" className="mt-4 font-medium text-white">
          {passed ? `เหลือ ${passed} จาก ${checked.length} ชิ้นให้เลือกไปทำคลิป` : 'ไม่มีชิ้นไหนผ่าน ลองลดเกณฑ์ลง'}
        </p>
        <p className="mt-1 text-sm text-[#b9a48f]">สินค้าและตัวเลขสมมติ ในโปรแกรมตั้งคำค้น คำที่ไม่ต้องการ ช่วงราคา ยอดขาย และหมวดสินค้าได้ด้วย</p>
      </div>
    </div>
  );
}

function RuleChoice({ label, values, unit, value, onPick }: { label: string; values: number[]; unit: string; value: number; onPick: (value: number) => void }) {
  return (
    <div role="group" aria-label={label}>
      <p className="mb-2 text-[#e9d9c6]">{label}</p>
      <div className="grid grid-cols-3 gap-2 tabular-nums">
        {values.map((item) => (
          <button key={item} type="button" aria-pressed={item === value} onClick={() => onPick(item)} className={choice}>{item}{unit}</button>
        ))}
      </div>
    </div>
  );
}

export function ClipStyles() {
  const [selected, setSelected] = useState(0);
  const style = clipStyles[selected];
  const move = (delta: number) => setSelected((index) => (index + delta + clipStyles.length) % clipStyles.length);
  return (
    <section id="templates" className="mx-auto grid max-w-6xl scroll-mt-16 items-center gap-x-12 gap-y-5 px-5 py-12 md:grid-cols-[40%_minmax(0,1fr)] md:py-16">
      <div className="md:col-start-2 md:self-end">
        <p className="mb-3 text-sm font-medium text-[#ff996a]">เทมเพลตในโปรแกรม · {clipStyles.length} แบบ</p>
        <h2 className="text-3xl font-bold leading-tight md:text-4xl">เลือกแนวรีวิวให้เข้ากับสินค้า</h2>
        <p className="mt-3 text-gray-300">แตะรูปเพื่อดูแนวคลิป ในโปรแกรมเลือกได้หลายแบบต่อชุดงาน</p>
      </div>
      <figure className="min-w-0 md:col-start-1 md:row-span-2 md:row-start-1">
        <img className="aspect-square w-full rounded-[20px] object-cover" src={previewImage(style.image)}
          alt={`ตัวอย่างเทมเพลต${style.name}`} width={1080} height={1080} loading="lazy" />
        <figcaption className="mt-3 flex items-center justify-between gap-3">
          <strong aria-live="polite">{selected + 1} / {clipStyles.length} · {style.name}</strong>
          <div className="flex gap-2">
            <button aria-label="เทมเพลตก่อนหน้า" onClick={() => move(-1)} className="grid size-11 place-items-center rounded-full border border-white/20 hover:border-orange-400"><ChevronLeft size={18} /></button>
            <button aria-label="เทมเพลตถัดไป" onClick={() => move(1)} className="grid size-11 place-items-center rounded-full border border-white/20 hover:border-orange-400"><ChevronRight size={18} /></button>
          </div>
        </figcaption>
      </figure>
      <div className="min-w-0 md:self-start">
        <div role="group" aria-label="เลือกเทมเพลต" className="grid grid-cols-4 gap-2 md:gap-3">
          {clipStyles.map(({ image, name }, index) => (
            <button key={image} aria-label={name} aria-pressed={selected === index} onClick={() => setSelected(index)}
              className="relative rounded-xl ring-offset-[#100e0e] aria-pressed:ring-2 aria-pressed:ring-[#ff8049] aria-pressed:ring-offset-2">
              <img width={1080} height={1080} src={previewImage(image)} alt="" loading="lazy" className="aspect-square w-full rounded-xl" />
              {selected === index && <span className="absolute bottom-1 right-1 grid size-6 place-items-center rounded-full bg-orange-600 text-white"><Check size={16} /></span>}
            </button>
          ))}
        </div>
        <dl aria-live="polite" className="mt-5 grid grid-cols-[5.5rem_1fr] gap-y-2 text-sm sm:text-base">
          <dt className="text-gray-400">ฉากในคลิป</dt><dd>{style.scene}</dd>
          <dt className="text-gray-400">ผู้นำเสนอ</dt><dd>{style.presenter}</dd>
        </dl>
      </div>
    </section>
  );
}

const HOURS = [0, 6, 12, 18, 24];
/** ตารางของหนึ่งชุด: จำนวนคลิปต่อวันเกลี่ยเต็ม 24 ชั่วโมง */
export function DaySchedule() {
  const [count, setCount] = useState(6);
  return (
    <div>
      <label htmlFor="clips-per-day" className="flex items-baseline gap-3 text-[#e9d9c6]">
        <strong className="text-6xl font-bold tabular-nums leading-none text-[#ffb45c]">{count}</strong> คลิปต่อวัน
      </label>
      <input id="clips-per-day" type="range" min={1} max={MAX_CLIPS_PER_DAY} value={count} onChange={(e) => setCount(Number(e.target.value))}
        className="mt-3 h-11 w-full cursor-pointer accent-[#ff9a1f]" />
      <div aria-hidden="true" className="relative mt-3 h-12 rounded-lg bg-white/5">
        {Array.from({ length: count }, (_, index) => (
          <span key={index} className="absolute inset-y-2 w-1 rounded-full bg-[#ff9a1f]" style={{ left: `calc(${((index + 0.5) / count) * 100}% - 2px)` }} />
        ))}
      </div>
      <div aria-hidden="true" className="mt-1.5 flex justify-between text-sm tabular-nums text-[#b9a48f]">
        {HOURS.map((hour) => <span key={hour}>{String(hour).padStart(2, '0')}:00</span>)}
      </div>
    </div>
  );
}
