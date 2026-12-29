/**
 * Frontend mirror of server/src/config/pricing.ts
 *
 * Keep these constants in sync with the BE — both are imported wherever
 * pricing is displayed (Landing, Subscription, Profile, Admin, Affiliate).
 *
 * If you change rates here, also update server/src/config/pricing.ts.
 */

export const VAT_RATE = 7; // %
export const WHT_RATE = 3; // %

export type PlanType = 'monthly' | 'yearly';

interface PlanPricing {
  subtotal: number; // ราคาสินค้าก่อน VAT
  vat: number; // VAT amount
  total: number; // ยอดที่ user จ่าย (vat-inclusive)
  days: number;
}

// Legacy fallback only. Use /api/subscription/plans for current prices.
export const PRICING: Record<PlanType, PlanPricing> = {
  monthly: { subtotal: 695, vat: 48.65, total: 743.65, days: 30 },
  yearly: { subtotal: 3945, vat: 276.15, total: 4221.15, days: 365 },
};

export function planFromDays(days: number): PlanType {
  return days >= 365 ? 'yearly' : 'monthly';
}

/**
 * ราคา/เดือนของยอดรายปี ปัดลงจำนวนเต็ม
 * ยอดจ่ายจริงต้องระบุคู่กันในบรรทัด "ชำระเป็นรายปี ฿X" เสมอ
 */
export const perMonthOfYearly = (yearlySubtotal: number) => Math.floor(yearlySubtotal / 12);

/** เงินที่ประหยัดต่อปีเมื่อจ่ายรายปี เทียบกับจ่ายรายเดือน 12 เดือน */
export const yearlySavings = (monthlySubtotal: number, yearlySubtotal: number) =>
  Math.max(0, Math.round(monthlySubtotal * 12 - yearlySubtotal));

export function pricingFromPlan(plan: PlanType | string | null | undefined): PlanPricing {
  return plan === 'yearly' ? PRICING.yearly : PRICING.monthly;
}

/**
 * Split a vat-inclusive total back to (subtotal, vat).
 */
export function splitVatInclusive(total: number, rate = VAT_RATE) {
  const subtotal = +(total / (1 + rate / 100)).toFixed(2);
  const vat = +(total - subtotal).toFixed(2);
  return { subtotal, vat, total, rate };
}

/**
 * Calculate WHT breakdown from gross commission (snapshot of legacy records may
 * have NULL — call sites should fall back to the original gross display).
 */
export function calculateWht(grossCommission: number, rate = WHT_RATE) {
  const wht = +(grossCommission * (rate / 100)).toFixed(2);
  const net = +(grossCommission - wht).toFixed(2);
  return { gross: +grossCommission.toFixed(2), wht, net, rate };
}
