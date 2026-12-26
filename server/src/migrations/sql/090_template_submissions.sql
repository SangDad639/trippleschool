-- หน้าเพิ่มเทมเพลต Thaimart (/admin/templates) — งานที่เพื่อนส่งเข้ามา ก่อนเข้าคลังกลาง (089)
-- logic: services/templateCatalog/studio.ts · routes: routes/templateStudio.ts
-- แก้ทับได้ตลอดจนเจ้าของอนุมัติ แล้วจึงกลายเป็น revision + release ในคลัง ซึ่งแก้ทับไม่ได้

-- คนที่เพิ่มเทมเพลตได้: เข้าได้เฉพาะหน้านี้ ไม่ใช่แอดมิน และเผยแพร่เองไม่ได้
CREATE TABLE IF NOT EXISTS template_center_editors (
  user_id     INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  granted_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS template_center_submissions (
  id                  SERIAL PRIMARY KEY,
  status              VARCHAR(8) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'wait', 'fix', 'live')),
  version             INTEGER NOT NULL DEFAULT 1,            -- เพิ่มทุกครั้งที่เปลี่ยน กันอนุมัติฉบับที่ไม่ได้ดู
  name                TEXT NOT NULL,
  kind                VARCHAR(8) NOT NULL CHECK (kind IN ('single', 'album')),
  source_asset_id     VARCHAR(28) REFERENCES template_center_assets(id),
  preview_asset_id    VARCHAR(28) REFERENCES template_center_assets(id),
  image_prompt        TEXT NOT NULL DEFAULT '',
  scenes              JSONB NOT NULL DEFAULT '["","",""]'::jsonb,
  caption_guide       TEXT NOT NULL DEFAULT '',
  rights_confirmed    BOOLEAN NOT NULL DEFAULT false,
  review_note         TEXT,
  draft_request_id    UUID NOT NULL,                         -- อนุมัติซ้ำหลังเน็ตหลุดต้องได้เทมเพลตเดิม ไม่ใช่ตัวใหม่
  publish_request_id  UUID NOT NULL,
  template_id         VARCHAR(16) REFERENCES template_center_templates(id),
  created_by          INTEGER REFERENCES users(id) ON DELETE SET NULL,
  reviewed_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS template_center_submissions_owner_idx ON template_center_submissions (created_by, status);

-- ใครอัปโหลดภาพไหนจากหน้านี้ (ภาพเดียวกันได้ assetId เดียวกัน จึงดู created_by ของภาพไม่ได้)
CREATE TABLE IF NOT EXISTS template_center_studio_uploads (
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  preview_asset_id  VARCHAR(28) NOT NULL REFERENCES template_center_assets(id),
  created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, preview_asset_id)
);
