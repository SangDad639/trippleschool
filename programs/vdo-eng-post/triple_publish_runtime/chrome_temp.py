"""A throwaway Chrome's own temp files, kept inside its throwaway profile.

Chrome unpacks every extension it installs into ``%TEMP%\\scoped_dir…`` (Adobe Acrobat's, which Adobe
Reader registers for every Chrome profile, is 16 MB) and removes that folder only when it exits
cleanly. A Chrome on a fresh profile installs them again every launch, and one we end with a kill
never exits cleanly, so each such launch left its unpack in %TEMP% for good: measured 2026-11-18,
1,421 of these folders, 8.8 GB, in three days (most from test runs, which launch many). With the
Chrome's TMP/TEMP inside its profile, the profile's own removal takes them too.

Windows only. Elsewhere Chrome keeps its singleton socket under the temp folder, and a socket path
has a length limit a profile path can pass, so the environment is left as it was there."""
from __future__ import annotations

import os
import sys
from pathlib import Path

TEMP_DIR_NAME = "tmp"


def env_with_temp_inside(profile: Path) -> dict[str, str] | None:
    """The environment for a Chrome on ``profile``, with TMP/TEMP at ``profile/tmp`` (made here).
    ``None`` off Windows: the Chrome inherits ours, as before."""
    if sys.platform != "win32":
        return None
    tmp = profile / TEMP_DIR_NAME
    tmp.mkdir(parents=True, exist_ok=True)
    return {**os.environ, "TMP": str(tmp), "TEMP": str(tmp)}
