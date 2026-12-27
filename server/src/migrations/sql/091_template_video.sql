ALTER TABLE template_center_submissions
    DROP CONSTRAINT template_center_submissions_kind_check,
    ADD CONSTRAINT template_center_submissions_kind_check CHECK (kind IN ('single', 'album', 'video')),
    ADD COLUMN video_settings JSONB;
