"""Where things are on a Mac. Windows keeps its own code beside each call; only macOS uses this file.

Standard library only: launch.py loads it before it updates the program.
"""
import os
import re
import subprocess
from pathlib import Path

SUPPORT = Path.home() / "Library" / "Application Support" / "TripleSchool"
DATA_ROOT = SUPPORT / "VdoEngPost"  # what %LOCALAPPDATA%\TripleSchool\VdoEngPost is on Windows
TOOLS = SUPPORT / "tools"  # the Python and FFmpeg that install.command downloads
USUAL_FOLDERS = (Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/opt/local/bin"), Path.home() / ".local/bin")
APP_FOLDERS = (Path("/Applications"), Path.home() / "Applications")
CODEX_APPS = ("Codex.app", "ChatGPT.app")  # the desktop app carries the codex program inside itself
OPEN_FILES = 4096

SANDBOX_EXIT = 3
SANDBOX_NOTE = (
    "Auto Motion Post cannot run inside this AI's sandbox: it needs the internet, the Keychain and "
    "~/Library/Application Support. Ask the customer for permission, then run the same command again outside "
    "the sandbox.\nคำสั่งนี้ต้องรันนอก sandbox ของ AI ให้ขออนุญาตผู้ใช้ก่อน แล้วรันคำสั่งเดิมอีกครั้ง")


def sandboxed(env=os.environ):
    """True for a command Codex runs in macOS's sandbox (Codex sets this for them, and only for them)."""
    return bool(env.get("CODEX_SANDBOX"))


def extend_path(env=os.environ):
    """Find FFmpeg, Homebrew's programs and codex however the app was opened.

    The Finder, an AI and the start at login all hand over a short PATH. Our own FFmpeg goes first (it is
    there only when the Mac had none that works), then the customer's order, then what is missing."""
    before = [folder for folder in env.get("PATH", "").split(os.pathsep) if folder]
    codex = [apps / name / "Contents" / "Resources" for apps in APP_FOLDERS for name in CODEX_APPS]
    after = [str(folder) for folder in USUAL_FOLDERS if folder.is_dir()]
    after += [str(folder) for folder in codex if (folder / "codex").is_file()]
    env["PATH"] = os.pathsep.join(dict.fromkeys([str(TOOLS / "bin"), *before, *after]))


def allow_more_files():
    """macOS starts a program with room for 256 open files and sockets. Windows has no such limit to run into."""
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft < OPEN_FILES:
        resource.setrlimit(resource.RLIMIT_NOFILE, (min(OPEN_FILES, hard), hard))


def open_in_chrome(url):
    """Show a page in the customer's own Chrome window. True when it opened.

    -n starts Chrome on the customer's own profile, where it hands the page to the window already open. Without
    it macOS may give the page to one of the hidden Chromes this app drives: same program, other profile."""
    command = ["/usr/bin/open", "-n", "-b", "com.google.Chrome", "--args", url]
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def machine_id():
    """The Mac's own id (what MachineGuid is on Windows), or None when it cannot be read."""
    try:
        text = subprocess.run(["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True,
                              text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r'"IOPlatformUUID" = "([^"]+)"', text)
    return found.group(1) if found else None
