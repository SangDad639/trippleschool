"""Publishing temporary data belongs to Auto Motion Post, never Triple Bot."""
from __future__ import annotations

import os
from pathlib import Path


def profile_data_dir() -> Path:
    configured = os.environ.get("VDO_ENG_DATA_DIR")
    root = (Path(configured) if configured else
            Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TripleSchool" / "VdoEngPost")
    return root / "publishing-profiles"
