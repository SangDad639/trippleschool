import { ArrowUpRight, ArrowRight, BookOpen, Check } from 'lucide-react';
import { Link } from 'react-router-dom';
import type { ReactNode } from 'react';

export interface MosaicItem {
  key: string;
  href: string;
  title: string;
  image: string;
  cropHeadline?: boolean;
  badge?: ReactNode;
  detail?: ReactNode;
  program?: { description: string; highlights?: string[]; logo: string; cta?: string };
}

function MosaicCard({ item, featured }: { item: MosaicItem; featured: boolean }) {
  const { program } = item;
  const imageClass = featured && program
    ? 'absolute inset-x-0 top-0 h-[70%]'
    : 'relative aspect-video shrink-0';
  return (
    <Link
      to={item.href}
      className={`dark-stage group relative isolate flex min-w-0 flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#19191b] transition-colors hover:border-white/40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#ffb300] ${featured ? 'col-span-2 lg:row-span-2' : ''}`}
    >
      <div className={`-z-10 w-full overflow-hidden ${imageClass}`}>
        {!program && <BookOpen aria-hidden="true" className="absolute inset-0 m-auto size-10 text-gray-500" />}
        <img key={item.image} src={item.image} alt="" loading="lazy" onError={event => { event.currentTarget.hidden = true; }}
          className={`absolute inset-0 w-full object-cover motion-safe:transition-transform motion-safe:duration-500 motion-safe:group-hover:scale-[1.035] ${item.cropHeadline ? '-mt-[22%]' : 'h-full'}`} />
        <div className={featured && program
          ? 'absolute inset-0 bg-[linear-gradient(0deg,#19191b_0%,#19191be6_15%,transparent_50%)]'
          : 'absolute -bottom-px inset-x-0 h-[42%] bg-gradient-to-t from-[#19191b] to-transparent'} />
      </div>
      {item.badge && (
        <div className="absolute left-2 top-2 flex flex-wrap gap-1 sm:left-3 sm:top-3">
          {item.badge}
        </div>
      )}
      <div className={featured
        ? `flex flex-1 flex-col justify-end px-4 pb-4 sm:px-6 sm:pb-6 lg:px-7 lg:pb-7 ${program ? 'pt-[45%]' : '-mt-5'}`
        : 'relative -mt-2 flex flex-1 flex-col px-2.5 pb-3 sm:-mt-3 sm:px-4 sm:pb-4'}>
        <div className="flex items-center gap-2">
          {program && <img src={program.logo} alt="" loading="lazy" width={40} height={40}
            className={`shrink-0 rounded-lg object-contain ${featured ? 'size-8 sm:size-10' : 'hidden size-6 xs:block'}`} />}
          <h3 title={item.title} className={`min-w-0 font-semibold leading-snug text-white [overflow-wrap:anywhere] ${featured ? 'text-xl sm:text-2xl xl:text-[28px]' : 'text-sm sm:text-base'} ${program ? '' : 'line-clamp-3'}`}>{item.title}</h3>
          {program && !featured && <ArrowUpRight aria-hidden="true" className="ml-auto hidden size-4 shrink-0 text-gray-400 group-hover:text-white sm:block" />}
        </div>
        {program && (
          <>
            <p className={`text-pretty text-gray-300 ${featured ? 'mt-2 max-w-md text-sm leading-relaxed sm:text-base' : 'mt-1 text-xs leading-relaxed sm:text-sm'}`}>
              {program.description}
            </p>
            {featured && program.highlights && (
              <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-200 sm:text-sm">
                {program.highlights.map(text => <li key={text} className="flex items-center gap-1">
                  <Check aria-hidden="true" className="size-4 text-[#ff8978]" />{text}
                </li>)}
              </ul>
            )}
            {featured && (
              <span className="mt-5 inline-flex items-center gap-2 self-start rounded-lg bg-white px-4 py-2 text-sm font-semibold text-[#19191b] group-hover:bg-gray-200">
                {program.cta ?? 'ดูตัวอย่างโพสต์'} <ArrowRight aria-hidden="true" size={16} />
              </span>
            )}
          </>
        )}
        {item.detail}
      </div>
    </Link>
  );
}

/** With fewer than three entries there is no second row for a lead tile. */
export default function NewestMosaic({ items }: { items: MosaicItem[] }) {
  return (
    <div className={`grid gap-2 sm:gap-4 ${items.length === 1 ? 'grid-cols-1 md:grid-cols-2' : 'grid-cols-2'} ${items.length > 2 ? 'lg:grid-cols-4' : ''}`}>
      {items.map((item, index) => <MosaicCard key={item.key} item={item} featured={index === 0 && items.length > 2} />)}
    </div>
  );
}
