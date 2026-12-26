"""Is the Codex program that writes the scripts here and signed in? Only looks; it never asks Codex for anything.

``codex login status`` answers from the computer itself and uses no quota. ``open_login`` opens Codex's own
sign-in window; this program never sees the password.
"""
from functools import lru_cache
import os
import shutil
import subprocess
import sys

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
MISSING = "ยังไม่มี Codex ในเครื่อง ติดตั้งตามคู่มือติดตั้งก่อน"
SIGNED_OUT = "Codex ยังไม่ได้เข้าสู่ระบบ กดเข้าสู่ระบบ Codex"
UNKNOWN = "ยังตรวจ Codex ไม่ได้ ลองตรวจอีกครั้ง"
OUTDATED = ("Codex รุ่นนี้ใช้กับโปรแกรมไม่ได้ ติดตั้ง Codex รุ่นล่าสุดตามหน้าคู่มือ แล้วกดตรวจอีกครั้ง "
            "ถ้าเป็นรุ่นล่าสุดอยู่แล้ว แจ้งทีมงานที่ปุ่มแชท")

# Product names and shared templates are written by strangers and end up in front of the AI, whose answer is posted.
# So the AI gets no way to run a command, open a file or use the person's own connections: it can only write.
_MUST_CLOSE = "shell_tool"
_MUST_IGNORE = "--ignore-user-config"       # the person's own connected tools (MCP servers) are listed there
_ALSO_CLOSE = ("unified_exec", "view_image", "image_generation", "multi_agent", "apps", "plugins", "hooks", "goals",
               "sleep_tool", "browser_use", "browser_use_external", "in_app_browser", "computer_use", "memories")
_ALSO_FLAGS = ("--ignore-rules", "--no-subagents")


_UNKNOWN_WORDS = 2      # its exit code for a command or an option this version does not have


class _CannotClose(Exception):
    """This Codex keeps a tool open. Not remembered, so "check again" looks again."""


def find():
    return shutil.which("codex.exe") or shutil.which("codex")


def _under_test():
    return "unittest" in sys.modules


def _ask(cli, *words):
    """What Codex says about itself. Answered on this computer: no sign-in, no quota."""
    done = subprocess.run([cli, *words], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    if done.returncode == _UNKNOWN_WORDS:
        raise _CannotClose
    if done.returncode or not done.stdout.strip():
        raise OSError(f"codex {words[0]}: exit code {done.returncode}")     # no answer is not an old version
    return done.stdout.decode("utf8", "replace")


def write_only(features, options):
    """The words that leave Codex with nothing but writing, from its own lists; None when this version cannot."""
    known = {parts[0] for parts in (line.split() for line in features.splitlines())
             if len(parts) > 2 and "removed" not in parts}
    offered = set(options.replace(",", " ").split())
    if _MUST_CLOSE not in known or _MUST_IGNORE not in offered:
        return None
    words = [_MUST_IGNORE, *(flag for flag in _ALSO_FLAGS if flag in offered)]
    if "--web-search" in offered:
        words += ["--web-search", "disabled"]
    for name in (_MUST_CLOSE, *(n for n in _ALSO_CLOSE if n in known)):
        words += ["--disable", name]
    return tuple(words)


def is_closed(features):
    """Did Codex really switch the command tool off? A company's own settings can pin one on."""
    return any(line.split()[0] == _MUST_CLOSE and line.split()[-1] == "false" for line in features.splitlines() if line.strip())


@lru_cache(maxsize=4)
def _limits_of(cli, changed_at):
    words = write_only(_ask(cli, "features", "list"), _ask(cli, "exec", "--help"))
    if words is None:
        raise _CannotClose
    switches = [word for i, name in enumerate(words) if name == "--disable" for word in words[i:i + 2]]
    if not is_closed(_ask(cli, "features", "list", *switches)):
        raise _CannotClose
    return words


def limits(cli):
    """``write_only`` for the Codex on this computer, asked once per installed version. OSError: Codex did not answer."""
    try:
        return _limits_of(cli, os.stat(cli).st_mtime_ns)
    except _CannotClose:
        return None


def status(runner=subprocess.run, limiter=limits):
    """{"installed", "signedIn", "note"}. ``signedIn`` is None when Codex would not say."""
    cli = find()
    if not cli:
        return dict(installed=False, signedIn=False, note=MISSING)
    if _under_test() and runner is subprocess.run:
        return dict(installed=True, signedIn=None, note=UNKNOWN)
    try:
        answer = runner([cli, "login", "status"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL,
                        creationflags=NO_WINDOW)
        text = (answer.stdout + answer.stderr).decode("utf8", "replace").lower()
        if answer.returncode or "not logged in" in text:
            return dict(installed=True, signedIn=False, note=SIGNED_OUT)
        if limiter(cli) is None:
            return dict(installed=True, signedIn=False, outdated=True, note=OUTDATED)
    except (OSError, subprocess.TimeoutExpired):
        return dict(installed=True, signedIn=None, note=UNKNOWN)
    return dict(installed=True, signedIn=True, note="")


def open_login():
    """Codex's own sign-in, in its own window."""
    cli = find()
    if not cli:
        raise ValueError(MISSING)
    if _under_test():
        raise ValueError("ห้ามเปิดหน้าต่าง Codex ระหว่างทดสอบ")
    subprocess.Popen([cli, "login"], creationflags=NEW_CONSOLE)
