"""Where ffmpeg and ffprobe are, and how they are run. One place, so every step uses the same copy.

The program's own copy (``bin/ffmpeg/``, put there by tools/package.py) comes first: a customer has none
installed. A copy on PATH is used while developing. ``None`` means the computer has neither; callers say what
cannot be done then, they never guess.
"""
from pathlib import Path
import shutil
import subprocess

BUNDLED = Path(__file__).resolve().parent / "bin" / "ffmpeg"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MISSING = "ไม่พบ FFmpeg ในโปรแกรม ติดตั้งโปรแกรมใหม่ทับของเดิม ข้อมูลเดิมอยู่ครบ"


def _tool(name):
    own = BUNDLED / f"{name}.exe"
    return str(own) if own.is_file() else shutil.which(name)


def ffmpeg():
    return _tool("ffmpeg")


def ffprobe():
    return _tool("ffprobe")


def run(tool, *args, timeout=300):
    """The finished process. Raises RuntimeError in Thai when it could not run to its end."""
    try:
        return subprocess.run([tool, *map(str, args)], capture_output=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"FFmpeg ทำงานเกิน {timeout} วินาที จึงหยุด") from None
    except OSError as exc:
        raise RuntimeError(f"เปิด FFmpeg ไม่ได้ · {exc}") from exc


def health():
    """For the setup page: is every tool a 20 or 30 second clip needs really able to start?"""
    found = {}
    for name, path in (("ffmpeg", ffmpeg()), ("ffprobe", ffprobe())):
        ok = False
        if path:
            try:
                ok = run(path, "-version", timeout=15).returncode == 0
            except RuntimeError:
                ok = False
        found[name] = ok
    return dict(ok=all(found.values()), **found, note="" if all(found.values()) else MISSING)
