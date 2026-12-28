"""Publishing temporary data belongs to Auto Motion Post, never Triple Bot."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def profile_data_dir() -> Path:
    configured = os.environ.get("VDO_ENG_DATA_DIR")
    if configured:
        root = Path(configured)
    elif sys.platform == "darwin":
        import mac_env
        root = mac_env.DATA_ROOT
    else:
        root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TripleSchool" / "VdoEngPost"
    return root / "publishing-profiles"
