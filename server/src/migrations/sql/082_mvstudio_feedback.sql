-- 082: แจ้งปัญหา / เสนอความคิดเห็น จากปุ่ม 💬 ในแอป MV Studio (routes/mvstudioFeedback.ts)
--   AI ของลูกค้าตอบเองก่อน · ส่งมาที่นี่เฉพาะเรื่องที่เป็นปัญหาของโปรแกรม (ลูกค้ากดยืนยันส่ง)
--   เจ้าของได้อีเมล → กด ตกลงแก้ / ไม่แก้ → Claude ฝั่งผู้พัฒนาดึงคิว approved ไปแก้ → fixed (รอปล่อย) → กดปล่อยอัพเดทในอีเมล → released
--   รูปแนบเก็บใน S3 mvstudio/feedback/<id>/<n>.<ext> (image_keys) · idempotent · additive-only
CREATE TABLE IF NOT EXISTS mvstudio_feedback (
  id             SERIAL PRIMARY KEY,
  user_id        INTEGER      REFERENCES users(id) ON DELETE SET NULL,
  email          VARCHAR(255),
  kind           VARCHAR(8)   NOT NULL CHECK (kind IN ('bug', 'idea')),
  title          VARCHAR(200) NOT NULL,
  report         JSONB        NOT NULL,                     -- summary/steps/tried/userMessage/app/log (ตัด key ออกแล้วฝั่งแอป)
  image_keys     TEXT[]       NOT NULL DEFAULT '{}',
  status         VARCHAR(16)  NOT NULL DEFAULT 'new'
                 CHECK (status IN ('new', 'approved', 'rejected', 'fixing', 'fixed', 'released')),
  fixed_version  VARCHAR(32),
  fix_notes      TEXT,
  created_at     TIMESTAMP    NOT NULL DEFAULT NOW(),
  decided_at     TIMESTAMP,
  fixed_at       TIMESTAMP,
  released_at    TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_mvstudio_feedback_status ON mvstudio_feedback (status, created_at);
CREATE INDEX IF NOT EXISTS idx_mvstudio_feedback_user ON mvstudio_feedback (user_id, created_at DESC);

-- One customer retry key, including when delivery succeeded but the HTTP response was lost.
ALTER TABLE mvstudio_feedback ADD COLUMN IF NOT EXISTS request_id UUID;
ALTER TABLE mvstudio_feedback ADD COLUMN IF NOT EXISTS notified_at TIMESTAMPTZ;
ALTER TABLE mvstudio_feedback ADD COLUMN IF NOT EXISTS sending_until TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS idx_mvstudio_feedback_request ON mvstudio_feedback (user_id, request_id);

-- The feed reads one committed pair. Until the first promotion it reads the legacy S3 objects.
CREATE TABLE IF NOT EXISTS mvstudio_live_release (
  singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
  version_parts INTEGER[] NOT NULL,
  manifests JSONB NOT NULL,
  released_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
