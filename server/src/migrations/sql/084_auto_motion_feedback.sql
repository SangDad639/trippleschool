-- 084: Auto Motion Post ใช้ระบบแจ้งปัญหา / ปล่อยอัพเดทเดียวกับ MV Studio (routes/mvstudioFeedback.ts)
--   product บอกว่ารายงานมาจากโปรแกรมไหน · แถวเก่าทั้งหมดเป็นของ MV Studio · idempotent · additive-only
ALTER TABLE mvstudio_feedback ADD COLUMN IF NOT EXISTS product VARCHAR(16) NOT NULL DEFAULT 'mvstudio';
DO $$ BEGIN
  ALTER TABLE mvstudio_feedback ADD CONSTRAINT mvstudio_feedback_product_check
    CHECK (product IN ('mvstudio', 'vdo-eng-post'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
-- Reports Auto Motion Post 0.3.6 sent before this migration (it named itself only in app.agent).
UPDATE mvstudio_feedback SET product = 'vdo-eng-post'
 WHERE product = 'mvstudio' AND report->'app'->>'agent' LIKE 'Auto Motion Post%';
CREATE INDEX IF NOT EXISTS idx_mvstudio_feedback_product ON mvstudio_feedback (product, status, created_at);

-- Released manifest of a single-channel program (vdo-eng-post). The update feed and the website download
-- read it; until the first release they read the legacy S3 objects.
CREATE TABLE IF NOT EXISTS program_live_release (
  app VARCHAR(32) PRIMARY KEY,
  version_parts INTEGER[] NOT NULL,
  manifest JSONB NOT NULL,
  released_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
