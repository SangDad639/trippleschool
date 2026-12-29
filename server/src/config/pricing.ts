/**
 * Fallback for legacy callers. Public prices come from subscription_plans.
 * VAT is added to the subtotal. The VAT-inclusive total is the commission base.
 * Keep the fallback in sync with src/lib/pricing.ts.
 */

export const VAT_RATE = 7; // %
export const WHT_RATE = 3; // %

export type PlanType = 'monthly' | 'yearly';

interface PlanPricing {
  subtotal: number; // before VAT
  vat: number; // VAT amount
  total: number; // user-facing price (vat-inclusive)
  days: number;
  centsTotal: number; // total × 100 — for Stripe / commission idempotency
}

export const PRICING: Record<PlanType, PlanPricing> = {
  monthly: {
    subtotal: 695,
    vat: 48.65,
    total: 743.65,
    days: 30,
    centsTotal: 74365,
  },
  yearly: {
    subtotal: 3945,
    vat: 276.15,
    total: 4221.15,
    days: 365,
    centsTotal: 422115,
  },
};

export function planFromDays(days: number): PlanType {
  return days >= 365 ? 'yearly' : 'monthly';
}

export function pricingFromPlan(plan: PlanType | string): PlanPricing {
  return plan === 'yearly' ? PRICING.yearly : PRICING.monthly;
}

export function pricingFromDays(days: number): PlanPricing {
  return pricingFromPlan(planFromDays(days));
}

/**
 * Split a vat-inclusive total back to (subtotal, vat) using the standard rate.
 * Used when we know the total but need to record the VAT breakdown.
 */
export function splitVatInclusive(total: number, rate = VAT_RATE) {
  const subtotal = +(total / (1 + rate / 100)).toFixed(2);
  const vat = +(total - subtotal).toFixed(2);
  return { subtotal, vat, total, rate };
}

/**
 * Calculate WHT on a gross commission and return breakdown.
 */
export function calculateWht(grossCommission: number, rate = WHT_RATE) {
  const wht = +(grossCommission * (rate / 100)).toFixed(2);
  const net = +(grossCommission - wht).toFixed(2);
  return { gross: +grossCommission.toFixed(2), wht, net, rate };
}
