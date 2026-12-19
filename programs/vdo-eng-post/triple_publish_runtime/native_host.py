"""Child-process environment helper extracted unchanged from Triple Bot."""
from __future__ import annotations

import os


def clean_relaunch_env() -> dict:
    """Environment for relaunching the frozen one-file app, with PyInstaller's bootloader
    vars stripped. A one-file exe extracts to a temp ``_MEIxxxx`` dir and exports
    ``_MEIPASS2`` / ``_PYI_*`` so child processes REUSE that dir. But the host (parent)
    deletes its temp dir on exit — so a child that inherited those vars would point at a
    directory that no longer exists and crash on startup ("Directory '…\\_MEIxxxx\\…' does
    not exist"). Removing them forces the child to extract its OWN copy."""
    env = dict(os.environ)
    for key in list(env):
        if key == "_MEIPASS2" or key.startswith("_PYI"):
            env.pop(key, None)
    return env
