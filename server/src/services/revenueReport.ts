import { VAT_RATE } from '../config/pricing.js';

export type ReportRange = 'today' | 'yesterday' | '7d' | '30d' | '90d' | '1y' | 'all';
type ProductType = 'subscription' | 'course' | 'program' | 'tip';
type ApprovalMethod = 'admin' | 'autoapprove' | 'stripe';

export interface RevenueRow {
  id: string;
  user_id: number;
  email: string | null;
  product_type: ProductType;
  product_name: string;
  product_id?: number | null;
  checkout_amount?: number | string | null;
  days_added: number | null;
  amount: number | string | null;
  subtotal: number | string | null;
  vat_amount: number | string | null;
  slip_url: string | null;
  approval_method: ApprovalMethod;
  created_at: Date | string;
  admin_id: number | null;
  admin_email: string | null;
  admin_is_super: boolean | null;
  from_affiliate: boolean;
  referrer_email: string | null;
  period_label: string;
  period_start: Date | string;
}

const TZ = 'Asia/Bangkok';
const TODAY = `(DATE_TRUNC('day', NOW() AT TIME ZONE '${TZ}') AT TIME ZONE '${TZ}')`;

export function revenueQuery(requestedRange: unknown, requestedScope: unknown = 'all') {
  const scope = requestedScope === 'program' || requestedScope === 'course' ? requestedScope : 'all';
  const range: ReportRange = scope !== 'all' && requestedRange === 'all' ? 'all' : typeof requestedRange === 'string'
    && ['today', 'yesterday', '7d', '30d', '90d', '1y'].includes(requestedRange)
    ? requestedRange as ReportRange : '7d';
  const bucket = range === 'today' || range === 'yesterday' ? 'hour'
    : range === '90d' ? 'week' : range === '1y' || range === 'all' ? 'month' : 'day';
  const start = range === 'today' ? TODAY
    : range === 'yesterday' ? `(${TODAY} - INTERVAL '1 day')`
    : range === '1y' ? `((DATE_TRUNC('month', NOW() AT TIME ZONE '${TZ}') - INTERVAL '11 months') AT TIME ZONE '${TZ}')`
    : `(${TODAY} - INTERVAL '${range === '30d' ? 29 : range === '90d' ? 89 : 6} days')`;
  const end = range === 'yesterday' ? TODAY : 'NOW()';
  const localBucket = `DATE_TRUNC('${bucket}', rt.created_at AT TIME ZONE 'UTC' AT TIME ZONE '${TZ}')`;
  const label = bucket === 'hour' ? 'HH24":00"' : bucket === 'month' ? 'YYYY-MM' : 'YYYY-MM-DD';

  // Each purchase appears once. Program paid_amount is the pre-VAT checkout
  // price, which can differ from the approved transfer after a manual discount.
  // verified_slips and approval share a transaction timestamp (CURRENT_TIMESTAMP).
  // Never pick another payment by the same user or guess a missing amount.
  // A receipt under '' is a sale an admin recorded without a slip (services/adminProductApproval.ts).
  const sql = `
    WITH revenue_transactions AS (
      SELECT 'subscription_' || s.id AS id, s.user_id,
        'subscription'::text AS product_type,
        CASE WHEN s.days_added >= 365 THEN 'สมาชิก Yearly' ELSE 'สมาชิก Monthly' END AS product_name,
        NULL::integer AS product_id, NULL::numeric AS checkout_amount,
        s.days_added, NULLIF(s.amount, '')::numeric AS amount, s.subtotal, s.vat_amount,
        s.slip_url, s.approval_method, s.created_at, s.admin_id,
        s.referrer_user_id, s.admin_code_id
      FROM subscription_extension_logs s
      WHERE s.approval_method IN ('admin', 'autoapprove', 'stripe')
        AND (NULLIF(s.amount, '') IS NULL OR NULLIF(s.amount, '')::numeric > 0)
      UNION ALL
      SELECT 'enrollment_' || e.id, e.user_id,
        c.content_type,
        c.name, c.id,
        CASE WHEN c.content_type = 'program' THEN ROUND(e.paid_amount * (1 + ${VAT_RATE}::numeric / 100), 2) END,
        NULL::integer,
        CASE WHEN c.content_type = 'program' THEN COALESCE(v.amount, r.amount) ELSE COALESCE(v.amount, e.paid_amount) END,
        CASE WHEN c.content_type <> 'program' THEN COALESCE(v.amount, e.paid_amount) END,
        CASE WHEN c.content_type <> 'program' AND COALESCE(v.amount, e.paid_amount) IS NOT NULL THEN 0::numeric END,
        e.slip_url,
        CASE WHEN e.approved_by IS NULL THEN 'autoapprove' ELSE 'admin' END,
        COALESCE(e.approved_at, e.enrolled_at), e.approved_by,
        e.referrer_user_id, e.admin_code_id
      FROM course_enrollments e
      JOIN courses c ON c.id = e.course_id
      LEFT JOIN program_sale_receipts r ON r.enrollment_id = e.id AND r.slip_url = COALESCE(e.slip_url, '')
      LEFT JOIN LATERAL (
        SELECT vs.amount FROM verified_slips vs
        WHERE vs.source = 'course' AND vs.user_id = e.user_id AND vs.plan_slug = 'course_' || e.course_id
          AND vs.created_at = e.approved_at
        ORDER BY vs.id DESC LIMIT 1
      ) v ON e.approved_by IS NULL
      WHERE e.source = 'purchase' AND e.status = 'approved'
        AND (e.paid_amount IS NULL OR e.paid_amount > 0)
    )
    SELECT rt.*, rt.created_at AT TIME ZONE 'UTC' AS created_at,
      u.email, a.email AS admin_email, a.is_super_admin AS admin_is_super,
      (rt.admin_code_id IS NULL AND rt.referrer_user_id IS NOT NULL) AS from_affiliate,
      CASE WHEN rt.admin_code_id IS NULL THEN ru.email END AS referrer_email,
      TO_CHAR(${localBucket}, '${label}') AS period_label,
      (${localBucket} AT TIME ZONE '${TZ}') AS period_start
    FROM revenue_transactions rt
    LEFT JOIN users u ON u.id = rt.user_id
    LEFT JOIN users a ON a.id = rt.admin_id
    LEFT JOIN users ru ON ru.id = rt.referrer_user_id
    WHERE rt.created_at AT TIME ZONE 'UTC' < ${end}
      ${range === 'all' ? '' : `AND rt.created_at AT TIME ZONE 'UTC' >= ${start}`}
      ${scope === 'program' ? "AND rt.product_type = 'program'" : scope === 'course' ? "AND rt.product_type = 'course'" : ''}
    ORDER BY rt.created_at DESC, rt.id
  `;
  return { range, scope, sql };
}

const iso = (value: Date | string) => new Date(value).toISOString();
const cents = (value: number | string | null) => value == null ? 0 : Math.round(Number(value) * 100);

function summarize(rows: RevenueRow[]) {
  const sum = (selected: RevenueRow[]) => selected.reduce((total, row) => total + cents(row.amount), 0) / 100;
  const buyers = (selected: RevenueRow[]) => new Set(selected.map(row => row.user_id)).size;
  const admin = rows.filter(row => row.approval_method === 'admin');
  const direct = rows.filter(row => row.approval_method === 'autoapprove' && !row.from_affiliate);
  const affiliate = rows.filter(row => row.approval_method === 'autoapprove' && row.from_affiliate);
  const stripe = rows.filter(row => row.approval_method === 'stripe');
  const monthly = rows.filter(row => row.product_type === 'subscription' && (row.days_added ?? 0) < 365);
  const yearly = rows.filter(row => row.product_type === 'subscription' && (row.days_added ?? 0) >= 365);
  const courses = rows.filter(row => row.product_type === 'course');
  const tips = rows.filter(row => row.product_type === 'tip');
  const programs = rows.filter(row => row.product_type === 'program');
  return {
    totalTransactions: rows.length,
    totalBuyers: buyers(rows),
    unknownAmountCount: rows.filter(row => row.amount == null).length,
    totalAdmin: admin.length, totalWebDirect: direct.length,
    totalWebAff: affiliate.length, totalStripe: stripe.length,
    totalMonthly: monthly.length, totalYearly: yearly.length,
    totalCourses: courses.length, totalPrograms: programs.length, totalTips: tips.length,
    totalAdminBuyers: buyers(admin), totalWebDirectBuyers: buyers(direct),
    totalWebAffBuyers: buyers(affiliate), totalStripeBuyers: buyers(stripe),
    totalMonthlyBuyers: buyers(monthly), totalYearlyBuyers: buyers(yearly),
    totalProgramBuyers: buyers(programs), totalCourseBuyers: buyers(courses),
    totalRevenue: sum(rows), totalAdminRevenue: sum(admin),
    totalWebDirectRevenue: sum(direct), totalWebAffRevenue: sum(affiliate),
    totalStripeRevenue: sum(stripe), totalMonthlyRevenue: sum(monthly),
    totalYearlyRevenue: sum(yearly), totalCourseRevenue: sum(courses),
    totalProgramRevenue: sum(programs), totalTipRevenue: sum(tips),
  };
}

export function buildRevenueReport(rows: RevenueRow[], range: ReportRange) {
  const periods = new Map<string, RevenueRow[]>();
  for (const row of rows) {
    const period = periods.get(row.period_label) ?? [];
    period.push(row);
    periods.set(row.period_label, period);
  }
  return {
    range,
    summary: summarize(rows),
    data: [...periods.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([label, entries]) => {
      const s = summarize(entries);
      return {
        label, periodStart: iso(entries[0].period_start),
        adminCount: s.totalAdmin, webDirectCount: s.totalWebDirect,
        webAffCount: s.totalWebAff, stripeCount: s.totalStripe,
        monthlyCount: s.totalMonthly, yearlyCount: s.totalYearly,
        courseCount: s.totalCourses, programCount: s.totalPrograms, tipCount: s.totalTips,
        unknownAmountCount: s.unknownAmountCount,
        adminRevenue: s.totalAdminRevenue, webDirectRevenue: s.totalWebDirectRevenue,
        webAffRevenue: s.totalWebAffRevenue, stripeRevenue: s.totalStripeRevenue,
        monthlyRevenue: s.totalMonthlyRevenue, yearlyRevenue: s.totalYearlyRevenue,
        courseRevenue: s.totalCourseRevenue, programRevenue: s.totalProgramRevenue, tipRevenue: s.totalTipRevenue,
        totalRevenue: s.totalRevenue,
      };
    }),
    transactions: rows.map(row => {
      const program = row.product_type === 'program';
      const subtotal = program
        ? row.amount == null ? null : Math.round(cents(row.amount) * 100 / (100 + VAT_RATE)) / 100
        : row.subtotal == null ? null : Number(row.subtotal);
      const vatAmount = program
        ? subtotal == null ? null : (cents(row.amount) - cents(subtotal)) / 100
        : row.vat_amount == null ? null : Number(row.vat_amount);
      return {
        id: row.id, userId: row.user_id, email: row.email, productType: row.product_type,
        productId: row.product_id ?? null,
        checkoutAmount: row.checkout_amount == null ? null : Number(row.checkout_amount),
        productName: row.product_name, daysAdded: row.days_added,
        amount: row.amount == null ? null : Number(row.amount),
        subtotal, vatAmount,
        slipUrl: row.slip_url, source: row.approval_method,
        createdAt: iso(row.created_at), periodLabel: row.period_label,
        fromAffiliate: row.from_affiliate, referrerEmail: row.referrer_email,
        adminId: row.admin_id, adminEmail: row.admin_email,
        adminIsSuper: !!row.admin_is_super,
      };
    }),
  };
}
