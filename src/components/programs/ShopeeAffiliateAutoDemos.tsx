import { useState } from 'react';
import { Check, X } from 'lucide-react';
import {
  LENGTHS, MAX_CLIPS_PER_DAY, PART_SECONDS, clipParts, clipStyles, rejectReason, sampleProducts,
} from './shopeeAffiliateAutoContent';

// ส่วนที่ผู้ชมลองกดเองได้ในหน้า Shopee Affiliate Auto — ทุกตัวอย่างเป็นข้อมูลสมมติ ไม่เรียก API
const choice = 'min-h-11 rounded-lg px-3 font-medium text-[#e9d9c6] ring-1 ring-inset ring-white/15 transition-colors hover:ring-[#ffb45c] aria-pressed:bg-[#ff9a1f] aria-pressed:text-[#191310] aria-pressed:ring-[#ff9a1f]';

/** คลิปตัวอย่าง: เลือกความยาวแล้วเห็นว่าบทพูดแบ่งเป็นกี่ช่วง */
export function ClipPreview() {
  const [length, setLength] = useState<number>(20);
  const [active, setActive] = useState(0);
  const parts = clipParts.slice(0, length / PART_SECONDS);
  const part = parts[Math.min(active, parts.length - 1)];
  const pickLength = (seconds: number) => {
    setLength(seconds);
    setActive(0);
  };
  return (
    <div className="mx-auto w-full max-w-[21rem] md:mr-0">
      <div role="group" aria-label="ความยาวคลิป" className="mb-3 grid grid-cols-3 gap-2">
        {LENGTHS.map((seconds) => (
          <button key={seconds} type="button" aria-pressed={seconds === length} onClick={() => pickLength(seconds)} className={choice}>
            {seconds} วินาที
          </button>
        ))}
      </div>
      <figure className="relative overflow-hidden rounded-[28px] bg-[#33231d] shadow-[0_30px_80px_-24px_rgba(255,154,31,.38)] ring-1 ring-[#ffb45c]/40">
        <img src={part.image} alt={part.alt} width={540} height={960} fetchPriority="high" className="aspect-[9/16] w-full object-cover" />
        <figcaption className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/90 via-black/65 to-transparent px-4 pb-3 pt-24">
          <p aria-live="polite" className="min-h-[4.5rem] text-pretty font-medium leading-relaxed text-white">{part.line}</p>
          <div role="group" aria-label="ช่วงของบทพูด" className="mt-1 flex gap-1.5">
            {parts.map((item, index) => (
              <button key={item.image} type="button" onClick={() => setActive(index)} aria-pressed={item === part}
                aria-label={`ช่วงที่ ${index + 1} วินาทีที่ ${index * PART_SECONDS} ถึง ${(index + 1) * PART_SECONDS}`}
                className="group flex h-11 flex-1 items-center">
                <span className="h-1.5 w-full rounded-full bg-white/35 transition-colors group-hover:bg-white/60 group-aria-pressed:bg-[#ff9a1f]" />
              </button>
            ))}
          </div>
        </figcaption>
      </figure>
      <p className="mt-3 text-center text-sm text-[#b9a48f]">ตัวอย่างบทจากสินค้าสมมติ ภาพประกอบเป็นภาพวาด</p>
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

/** แนวคลิปที่มากับโปรแกรม: ชื่อเรียงเป็นแถว แตะแล้วอ่านฉากกับคนนำเสนอ */
export function ClipStyles() {
  const [selected, setSelected] = useState(0);
  const style = clipStyles[selected];
  return (
    <div className="grid gap-8 md:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] md:items-end md:gap-12">
      <div role="group" aria-label="แนวคลิป" className="flex flex-wrap gap-x-5 gap-y-1 md:gap-x-7">
        {clipStyles.map(({ name }, index) => (
          <button key={name} type="button" aria-pressed={index === selected} onClick={() => setSelected(index)}
            className="min-h-11 text-2xl font-semibold text-[#8f7a67] underline-offset-[10px] transition-colors hover:text-white aria-pressed:text-[#ffb45c] aria-pressed:underline aria-pressed:decoration-2 md:text-4xl md:leading-[1.45]">
            {name}
          </button>
        ))}
      </div>
      <dl aria-live="polite" className="grid grid-cols-[5.5rem_minmax(0,1fr)] gap-y-2 border-l-2 border-[#ff9a1f] pl-5 leading-relaxed">
        <dt className="text-[#b9a48f]">ฉาก</dt><dd className="min-h-[3.25rem] text-white md:min-h-0">{style.scene}</dd>
        <dt className="text-[#b9a48f]">คนนำเสนอ</dt><dd className="min-h-[3.25rem] text-white md:min-h-0">{style.presenter}</dd>
      </dl>
    </div>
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
