-- คลัง Template กลางของ Triple School (docs/template-center/PLAN.md)
-- แยกจาก Template เว็บเดิม (viral_templates / idol_templates / image-templates)
-- logic: services/templateCatalog/service.ts · routes: routes/templateCatalog.ts
--
-- revision = ฉบับของเนื้อหา (แก้แล้วได้เลขใหม่ ไม่เขียนทับ)
-- release  = เหตุการณ์ publish/disable/rollback (releaseId เพิ่มขึ้นเสมอ ใช้ซิงก์)
-- schema_version = รูปแบบข้อมูลของร่าง

CREATE TABLE IF NOT EXISTS template_center_assets (
  id            VARCHAR(28) PRIMARY KEY,                     -- ast_<24 hex> คำนวณจาก kind + sha256
  kind          VARCHAR(16) NOT NULL CHECK (kind IN ('original', 'preview')),
  object_key    TEXT NOT NULL,                               -- template-center/<kind>/<sha256>.<ext>
  mime          VARCHAR(32) NOT NULL,
  bytes         INTEGER NOT NULL CHECK (bytes > 0),
  width         INTEGER NOT NULL CHECK (width > 0),
  height        INTEGER NOT NULL CHECK (height > 0),
  sha256        CHAR(64) NOT NULL,
  derived_from  VARCHAR(28) REFERENCES template_center_assets(id),
  created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (kind, sha256)
);

-- ตัวชี้ฉบับเผยแพร่ปัจจุบันอยู่ในแถวนี้ (live_*) และอัปเดตใน transaction เดียวกับ release
CREATE TABLE IF NOT EXISTS template_center_templates (
  id               VARCHAR(16) PRIMARY KEY,                  -- tpl_<12 hex> ถาวร
  latest_revision  INTEGER NOT NULL DEFAULT 0,
  live_revision    INTEGER,                                  -- NULL = ยังไม่เคยเผยแพร่
  enabled          BOOLEAN NOT NULL DEFAULT false,           -- false = ปิดการเลือกใหม่
  live_release_id  INTEGER,
  created_by       INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS template_center_revisions (
  template_id       VARCHAR(16) NOT NULL REFERENCES template_center_templates(id),
  revision          INTEGER NOT NULL CHECK (revision >= 1),
  base_revision     INTEGER,
  schema_version    INTEGER NOT NULL,
  name              TEXT NOT NULL,
  category          TEXT NOT NULL,
  sort_order        INTEGER NOT NULL,
  source_asset_id   VARCHAR(28) REFERENCES template_center_assets(id),
  preview_asset_id  VARCHAR(28) REFERENCES template_center_assets(id),
  preview_kind      VARCHAR(16) NOT NULL DEFAULT 'reference',
  preview_cleared   BOOLEAN NOT NULL DEFAULT false,
  brief             TEXT NOT NULL,
  targets           JSONB NOT NULL,
  variants          JSONB NOT NULL,
  manual_overrides  JSONB NOT NULL DEFAULT '[]'::jsonb,
  digest            VARCHAR(80) NOT NULL,
  request_id        UUID,
  created_by        INTEGER,                                 -- ไม่ผูก FK: ประวัติแก้ทับไม่ได้ และลบบัญชีต้องไม่ติด trigger
  created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (template_id, revision)
);

CREATE TABLE IF NOT EXISTS template_center_releases (
  release_id         SERIAL PRIMARY KEY,
  template_id        VARCHAR(16) NOT NULL REFERENCES template_center_templates(id),
  revision           INTEGER NOT NULL,
  action             VARCHAR(16) NOT NULL CHECK (action IN ('publish', 'disable', 'rollback')),
  targets            JSONB NOT NULL,                         -- ปลายทางที่เห็นรายการหลัง release นี้ ([] เมื่อปิด)
  affected_programs  JSONB NOT NULL,                         -- ปลายทางเดิม ∪ ใหม่ — ใช้คำนวณ releaseId ต่อโปรแกรม
  approved_by        INTEGER,                                -- ไม่ผูก FK (เหตุผลเดียวกับ revisions.created_by)
  request_id         UUID NOT NULL UNIQUE,
  note               TEXT,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  FOREIGN KEY (template_id, revision) REFERENCES template_center_revisions(template_id, revision)
);
CREATE INDEX IF NOT EXISTS template_center_releases_template_idx ON template_center_releases (template_id, release_id DESC);

-- กันส่งซ้ำของร่าง/อัปโหลด: requestId เดิม + เนื้อหาเดิม = คืนผลเดิม · เนื้อหาต่าง = 409
CREATE TABLE IF NOT EXISTS template_center_requests (
  request_id   UUID PRIMARY KEY,
  kind         VARCHAR(16) NOT NULL,
  body_digest  CHAR(64) NOT NULL,
  response     JSONB,
  user_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ย้ายข้อมูลเดิม: (โปรแกรม + รหัสเดิม) → templateId · ใช้ให้เครื่องลูกค้าแทนรายการแถมด้วยรายการกลางโดยงานเดิมไม่หลุด
CREATE TABLE IF NOT EXISTS template_center_legacy_map (
  program      VARCHAR(48) NOT NULL,
  legacy_id    VARCHAR(120) NOT NULL,
  template_id  VARCHAR(16) NOT NULL REFERENCES template_center_templates(id),
  created_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (program, legacy_id)
);

-- สิทธิ์อ่านคลังที่ผู้ดูแลให้เป็นราย (บัญชี, โปรแกรม) — แยกจากสถานะเปิดขาย
-- ใช้กับโปรแกรมที่ยังไม่มีสินค้า (Shopee to Facebook Ads) และบัญชีทดสอบ
CREATE TABLE IF NOT EXISTS template_center_read_grants (
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  program     VARCHAR(48) NOT NULL,
  granted_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, program)
);

-- revision และ release บันทึกแล้วห้ามแก้ทับหรือลบ (ย้อนกลับด้วย release ใหม่)
CREATE OR REPLACE FUNCTION template_center_append_only() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'template center history is append-only (%)', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS template_center_revisions_append_only ON template_center_revisions;
CREATE TRIGGER template_center_revisions_append_only
  BEFORE UPDATE OR DELETE ON template_center_revisions
  FOR EACH ROW EXECUTE FUNCTION template_center_append_only();

DROP TRIGGER IF EXISTS template_center_releases_append_only ON template_center_releases;
CREATE TRIGGER template_center_releases_append_only
  BEFORE UPDATE OR DELETE ON template_center_releases
  FOR EACH ROW EXECUTE FUNCTION template_center_append_only();
