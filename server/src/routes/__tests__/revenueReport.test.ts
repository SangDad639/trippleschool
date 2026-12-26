import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildRevenueReport, revenueQuery, type RevenueRow } from '../../services/revenueReport.js';

function row(overrides: Partial<RevenueRow> = {}): RevenueRow {
  return {
    id: 'subscription_1', user_id: 1, email: 'buyer@example.com',
    product_type: 'subscription', product_name: 'สมาชิก Monthly', days_added: 30,
    amount: '743.65', subtotal: '695', vat_amount: '48.65', slip_url: null,
    approval_method: 'autoapprove', created_at: '2026-12-16T05:00:00Z',
    admin_id: null, admin_email: null, admin_is_super: null,
    from_affiliate: false, referrer_email: null,
    period_label: '2026-12-16', period_start: '2026-12-15T17:00:00Z',
    ...overrides,
  };
}

test('unified report includes courses and VAT-inclusive programs without classifying them as Monthly', () => {
  const report = buildRevenueReport([
    row(),
    row({ id: 'enrollment_1', product_type: 'course', product_name: 'Home Tour', days_added: null, amount: '2950', approval_method: 'admin', user_id: 2 }),
    row({ id: 'enrollment_2', product_type: 'program', product_name: 'MV Studio', days_added: null, amount: '1059.30', subtotal: 990, vat_amount: 69.30, user_id: 3 }),
  ], '7d');
  assert.equal(report.summary.totalRevenue, 4752.95);
  assert.equal(report.summary.totalMonthly, 1);
  assert.equal(report.summary.totalMonthlyRevenue, 743.65);
  assert.equal(report.summary.totalCourses, 1);
  assert.equal(report.summary.totalProgramRevenue, 1059.30);
  assert.equal(report.summary.totalBuyers, 3);
  assert.equal(report.data[0].totalRevenue, report.summary.totalRevenue);
  assert.equal(new Set(report.transactions.map(tx => tx.id)).size, 3);
  assert.equal(report.transactions[2].vatAmount, 69.30);
});

test('unknown historical amounts stay null and visible, without adding guessed revenue', () => {
  const report = buildRevenueReport([
    row(), row({ id: 'enrollment_9', product_type: 'course', days_added: null, amount: null, subtotal: null, vat_amount: null }),
  ], '1y');
  assert.equal(report.summary.totalRevenue, 743.65);
  assert.equal(report.summary.unknownAmountCount, 1);
  assert.equal(report.summary.totalTransactions, 2);
  assert.equal(report.summary.totalBuyers, 1);
  assert.equal(report.transactions[1].amount, null);
});

test('all channels and product categories reconcile in cents; distinct buyers are separate from transactions', () => {
  const report = buildRevenueReport([
    row({ amount: '0.10' }),
    row({ id: 'subscription_2', amount: '0.20', from_affiliate: true }),
    row({ id: 'subscription_3', amount: '4221.15', days_added: 365, approval_method: 'admin' }),
    row({ id: 'subscription_4', amount: '4221.15', days_added: 365, approval_method: 'admin' }),
    row({ id: 'subscription_5', amount: '20.01', approval_method: 'stripe', period_label: '2026-12-17', period_start: '2026-12-16T17:00:00Z' }),
  ], '7d');
  const s = report.summary;
  assert.equal(s.totalRevenue, 8462.61);
  assert.equal(s.totalAdmin, 2); // Do not silently discard possible duplicate admin entries.
  assert.equal(s.totalAdminBuyers, 1);
  assert.equal(s.totalYearlyBuyers, 1);
  assert.equal(s.totalMonthlyBuyers, 1);
  assert.equal(s.totalWebAffBuyers, 1);
  assert.equal(s.totalWebDirectBuyers, 1);
  assert.equal(s.totalStripeBuyers, 1);
  assert.equal(s.totalTransactions, 5);
  assert.equal(s.totalBuyers, 1);
  assert.equal(s.totalWebAffRevenue, 0.20);
  assert.deepEqual(report.data.map(d => d.label), ['2026-12-16', '2026-12-17']);
  assert.equal(Math.round(report.data.reduce((sum, d) => sum + d.totalRevenue, 0) * 100), 846261);
});

test('empty report returns zero totals and no periods', () => {
  const report = buildRevenueReport([], 'today');
  assert.equal(report.summary.totalRevenue, 0);
  assert.equal(report.summary.totalBuyers, 0);
  assert.deepEqual(report.transactions, []);
  assert.deepEqual(report.data, []);
});

test('manual program discounts use slip totals, not checkout prices, and count distinct buyers', () => {
  const purchase = (id: number, user: number, paid: number | null) => row({
    id: 'enrollment_' + id, user_id: user, product_id: id, product_type: 'program',
    days_added: null, amount: paid, checkout_amount: 1059.30, approval_method: 'admin',
  });
  const report = buildRevenueReport([
    purchase(1, 42, 845.30), purchase(2, 42, 952.30),
    purchase(3, 43, null), row({ user_id: 44, amount: 100 }),
  ], '7d');
  assert.equal(report.summary.totalProgramBuyers, 2);
  assert.equal(report.summary.totalBuyers, 3);
  assert.equal(report.summary.totalPrograms, 3);
  assert.equal(report.summary.totalProgramRevenue, 1797.60);
  assert.equal(report.summary.totalRevenue, 1897.60);
  assert.equal(report.summary.unknownAmountCount, 1);
  assert.equal(report.data[0].programRevenue, 1797.60);
  const [first, second, unknown] = report.transactions;
  assert.equal(first.checkoutAmount, 1059.30);
  assert.equal(first.userId, second.userId);
  assert.equal(first.subtotal, 790);
  assert.equal(second.vatAmount, 62.30);
  assert.equal(unknown.amount, null);
  assert.equal(unknown.subtotal, null);
  assert.equal(unknown.vatAmount, null);
});

test('a repeat course buyer counts once across periods, and a single lesson is separate', () => {
  const course = row({ id: 'enrollment_1', product_type: 'course', days_added: null, amount: '990', approval_method: 'admin' });
  const report = buildRevenueReport([
    course,
    { ...course, id: 'enrollment_2', amount: null, period_label: '2026-12-17', period_start: '2026-12-16T17:00:00Z' },
    { ...course, id: 'enrollment_3', product_type: 'tip', user_id: 2, amount: '100' },
    row({ amount: '20.10' }),
  ], '7d');
  const s = report.summary;
  assert.equal(s.totalTransactions, 4);
  assert.equal(s.totalBuyers, 2);
  assert.equal(s.totalAdminBuyers, 2);
  assert.equal(s.totalCourseBuyers, 1);
  assert.equal(s.totalCourses, 2);
  assert.equal(s.totalTips, 1);
  assert.equal(s.unknownAmountCount, 1);
  assert.equal(s.totalCourseRevenue, 990);
  assert.equal(s.totalTipRevenue, 100);
  assert.equal(s.totalRevenue, 1110.10);
  assert.equal(report.data[0].courseCount, 1);
  assert.equal(report.data[0].tipCount, 1);
  assert.equal(report.data[1].unknownAmountCount, 1);
});

test('course details exclude subscription access, free purchases and other products', () => {
  const { range, sql } = revenueQuery('all', 'course');
  assert.equal(range, 'all');
  assert.match(sql, /rt.product_type = 'course'/);
  assert.match(sql, /e.source = 'purchase' AND e.status = 'approved'/);
  assert.match(sql, /e.paid_amount IS NULL OR e.paid_amount > 0/);
  assert.match(sql, /COALESCE\(v.amount, e.paid_amount\)/);
  assert.doesNotMatch(sql, /rt.created_at AT TIME ZONE 'UTC' >=/);
});

test('all-time scope only includes approved direct program purchases with evidence tied to the same payment', () => {
  const { sql, range } = revenueQuery('all', 'program');
  assert.equal(range, 'all');
  assert.equal(revenueQuery('all').range, '7d');
  assert.match(sql, /rt.product_type = 'program'/);
  assert.doesNotMatch(sql, /rt.created_at AT TIME ZONE 'UTC' >=/);
  assert.match(sql, /e.source = 'purchase' AND e.status = 'approved'/);
  // A sale an admin recorded without a slip keeps its receipt under '' (services/adminProductApproval.ts).
  assert.match(sql, /r\.enrollment_id = e\.id AND r\.slip_url = COALESCE\(e\.slip_url, ''\)/);
  assert.match(sql, /vs.created_at = e.approved_at/);
  assert.match(sql, /COALESCE\(v.amount, r.amount\)/);
});

test('query accepts only supported ranges and uses Bangkok calendar boundaries', () => {
  for (const range of ['today', 'yesterday', '7d', '30d', '90d', '1y']) {
    assert.equal(revenueQuery(range).range, range);
    assert.match(revenueQuery(range).sql, /Asia\/Bangkok/);
  }
  assert.equal(revenueQuery("7d'; DROP TABLE users; --").range, '7d');
  assert.match(revenueQuery('7d').sql, /INTERVAL '6 days'/);
  assert.match(revenueQuery('30d').sql, /INTERVAL '29 days'/);
  assert.match(revenueQuery('90d').sql, /DATE_TRUNC\('week'/);
  assert.match(revenueQuery('1y').sql, /INTERVAL '11 months'/);
  assert.match(revenueQuery('yesterday').sql, /< \(DATE_TRUNC\('day'/);
});
