type Placement = 'hero' | 'featured' | 'card';

const styles: Record<Placement, string> = {
  hero: 'block text-[clamp(2rem,10vw,3.5rem)] md:text-[clamp(2rem,4.4vw,3.75rem)] leading-none tracking-tight text-[#ff7768]',
  featured: 'inline-block rounded-lg bg-[#c92322] px-3 py-1.5 text-lg leading-tight shadow-md sm:px-4 sm:text-2xl',
  card: 'inline-block rounded-md bg-[#c92322] px-2.5 py-1 text-base leading-tight shadow-md xl:text-lg',
};

export default function ComingSoon({ placement }: { placement: Placement }) {
  return (
    <span className={`whitespace-nowrap font-extrabold ${styles[placement]}`}>
      <span lang="en">COMING SOON</span>
      {placement !== 'hero' && <span className="sr-only"> เตรียมเปิดตัว</span>}
    </span>
  );
}
