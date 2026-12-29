-- Retain the original filename: the runner uses it as the applied migration ID.
-- Seed new installations from the preceding migration's defaults only.
-- Existing installations use the prices managed in subscription_plans.
UPDATE subscription_plans SET subtotal = 695, updated_at = NOW()
WHERE slug = 'monthly' AND subtotal = 1190;
UPDATE subscription_plans SET subtotal = 3945, updated_at = NOW()
WHERE slug = 'yearly' AND subtotal = 5890;
