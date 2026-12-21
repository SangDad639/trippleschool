-- Report evidence for manually reviewed program sales. A replacement slip
-- must never inherit the amount read from an earlier submission.
CREATE TABLE IF NOT EXISTS program_sale_receipts (
  enrollment_id INTEGER NOT NULL REFERENCES course_enrollments(id) ON DELETE CASCADE,
  slip_url TEXT NOT NULL,
  amount NUMERIC(12,2) NOT NULL CHECK (amount > 0),
  source TEXT NOT NULL CHECK (source IN ('thunder', 'admin_review')),
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (enrollment_id, slip_url)
);
