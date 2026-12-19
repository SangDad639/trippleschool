"""Keep Chrome's "Restore pages? Chrome didn't shut down correctly" bubble off the app's windows.

The app ends most of its Chromes with a kill, not a close (``_kill_tree``: a debuggable Chrome
that is done is killed, so its profile is free for the next launch at once). Chrome reads a kill
as a crash: it leaves ``profile.exit_type = "Crashed"`` in the profile's ``Preferences``, and the
next Chrome on that profile opens with the "Restore pages?" bubble on top of whatever the app
opened it for. Measured 2026-11-25 on the operator's machine: 20 of the 22 profiles under the
app's data folder sat at "Crashed", so nearly every window the app opened came up with it.

Two parts, both used at every launch on a profile the app owns:

- :func:`mark_exited_cleanly` writes ``"Normal"`` back before the launch, so Chrome starts as
  after a clean exit: no bubble, and none of the last session's tabs restored on top of ours.
- :data:`HIDE_CRASH_RESTORE_BUBBLE` hides the bubble when that write could not happen (a file
  Chrome still held, one that would not parse).

Only for a ``--user-data-dir`` the app made. Never the operator's own Chrome.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
from pathlib import Path

log = logging.getLogger("triple_bot.chrome")

HIDE_CRASH_RESTORE_BUBBLE = "--hide-crash-restore-bubble"

_CRASHED = "Crashed"
_NORMAL = "Normal"
_TEMP_SUFFIX = ".tb-clean-exit"


def mark_exited_cleanly(user_data_dir: Path | str) -> int:
    """Mark every profile in ``user_data_dir`` as having exited cleanly. Returns how many
    ``Preferences`` files were rewritten.

    Call it only while no Chrome runs on ``user_data_dir`` (just before launching one): a running
    Chrome writes its own copy over ours. Best-effort: a file that can't be read, parsed or written
    is left exactly as it was, and the launch goes on (the bubble flag still hides the bubble)."""
    try:
        files = sorted(Path(user_data_dir).glob("*/Preferences"))
    except OSError as e:
        log.debug("could not list Chrome profiles in %s: %s", user_data_dir, e)
        return 0
    return sum(1 for prefs in files if _mark_one(prefs))


def _mark_one(prefs: Path) -> bool:
    try:
        data = json.loads(prefs.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.debug("could not read %s: %s", prefs, e)
        return False
    profile = data.get("profile") if isinstance(data, dict) else None
    if not isinstance(profile, dict) or not _left_crashed(profile):
        return False
    clean = {**profile, "exit_type": _NORMAL}
    if "exited_cleanly" in profile:
        clean["exited_cleanly"] = True  # the pre-ExitTypeService key, still read by older Chrome
    try:
        # Encoded BEFORE any file is opened: a string UTF-8 can't hold (a lone surrogate the
        # parser let through) must cost nothing but the mark — never the launch, never a file.
        body = json.dumps({**data, "profile": clean}, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
        _write_atomic(prefs, body)
    except (OSError, ValueError) as e:
        log.debug("could not mark %s as exited cleanly: %s", prefs, e)
        return False
    return True


def _left_crashed(profile: dict) -> bool:
    return profile.get("exit_type") == _CRASHED or profile.get("exited_cleanly") is False


def _write_atomic(target: Path, body: bytes) -> None:
    """Replace ``target`` in one step, so a failure mid-write never leaves Chrome a cut-off file
    (Chrome resets every setting of a profile whose Preferences will not parse)."""
    temp = target.with_name(target.name + _TEMP_SUFFIX)
    try:
        temp.write_bytes(body)
        os.replace(temp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)
        raise
