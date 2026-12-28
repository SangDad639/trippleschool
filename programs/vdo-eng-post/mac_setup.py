"""Finish installing Auto Motion Post on a Mac. install.command makes .venv, then runs this with it.

  mac_setup.py                    packages, FFmpeg, a check, and an icon on the Desktop
  mac_setup.py --start-at-login   the same, and open the service after signing in to this Mac
  mac_setup.py --check            only check: 0 ready, 1 a program is missing (printed), 2 packages are missing
"""
import argparse
import gzip
import hashlib
import importlib.util
import os
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import mac_env

HERE = Path(__file__).resolve().parent
HOME = Path.home()
OPENER = "VDO ENG Post.command"
ICON = "Auto Motion Post.command"
LOGIN_ITEM = "com.triple-school.auto-motion-post"
GUARDED = ("Desktop", "Documents", "Downloads")  # macOS asks before a program may read these
DOWNLOAD_S = 300
# The Mac builds Triple Bot uses (libx264, no other library needed); sha256 of the .gz.
FFMPEG_URL = "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.0/"
FFMPEG = {
    "arm64": {"ffmpeg": "6be74d6f449889c2e87a75873894f8520cad56c08ac76f2a628d85b0519daaca",
              "ffprobe": "a4db76bafdb8529312e138fb55aaf143cad21b6d672e2634c9dd07ae83c6a310"},
    "x64": {"ffmpeg": "a12354fce7eb62361473bbe10d53a1893695babd35869ec8e92e5dfea8d0440b",
            "ffprobe": "b75d816c5658bd417a2a05e174957963e2f9f85be3eb731b2a04467545a665dc"},
}


class SetupError(Exception):
    """A message the customer can read."""


def say(text):
    print(text, flush=True)


def works(tool):
    """True when the program is found and starts: a leftover of an old Homebrew can be found and be broken."""
    found = shutil.which(tool)
    try:
        return bool(found) and subprocess.run([found, "-version"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=DOWNLOAD_S) as answer:
            return answer.read()
    except OSError as exc:
        raise SetupError(f"ดาวน์โหลดไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วลองใหม่ ({exc})") from None


def install_packages():
    say("กำลังติดตั้งส่วนประกอบของโปรแกรม (ครั้งแรกใช้เวลาหลายนาที)")
    # Only ready-made packages: compiling one needs Apple's developer tools, which few customers have.
    done = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:",
                           "-r", str(HERE / "requirements.txt")], cwd=HERE, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise SetupError("ติดตั้งส่วนประกอบไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วลองใหม่")


def install_ffmpeg():
    """FFmpeg without Homebrew, which would ask for this Mac's password."""
    chip = "arm64" if platform.machine() == "arm64" else "x64"
    folder = mac_env.TOOLS / "bin"
    for tool, expected in FFMPEG[chip].items():
        if works(tool):
            continue
        say(f"กำลังดาวน์โหลด {tool}")
        data = fetch(f"{FFMPEG_URL}{tool}-darwin-{chip}.gz")
        if hashlib.sha256(data).hexdigest() != expected:
            raise SetupError(f"ไฟล์ {tool} ที่ดาวน์โหลดมาไม่ตรงกับที่ตรวจไว้ ลองใหม่อีกครั้ง")
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / f"{tool}.part"
        part.write_bytes(gzip.decompress(data))
        part.chmod(0o755)
        os.replace(part, folder / tool)


def load_app():
    """Import what the running app imports, the same list as install.ps1. Returns the Chrome finder."""
    if not importlib.util.find_spec("yt_dlp"):  # the app runs it as a program of its own
        raise ModuleNotFoundError("yt_dlp")
    import start  # noqa: F401  first: it finds runtime/ for the imports below
    import chat_clip  # noqa: F401
    import cryptography  # noqa: F401
    import faster_whisper  # noqa: F401
    import psutil  # noqa: F401
    from triple_bot_app import launcher
    from triple_publish_runtime.cdp_login import CdpLogin  # noqa: F401
    from triple_publish_runtime.cdp_publish import CdpPublish  # noqa: F401
    from triple_publish_runtime.tiktok_public import video_is_public  # noqa: F401
    from triple_publish_runtime.youtube_hybrid import YouTubeHybridPublish  # noqa: F401
    from triple_publish_runtime.youtube_publish import YouTubePublish  # noqa: F401
    return launcher


def check():
    try:
        launcher = load_app()
    except (ImportError, OSError) as exc:
        say(f"ส่วนประกอบของโปรแกรมยังไม่ครบ ({exc})")
        return 2
    missing = [f"ไม่พบ {tool} ที่ใช้งานได้ ให้รัน install.command อีกครั้ง" for tool in ("ffmpeg", "ffprobe") if not works(tool)]
    if not launcher.find_chrome():
        missing.append("ไม่พบ Google Chrome ติดตั้งจาก https://www.google.com/chrome/ แล้วเปิดโปรแกรมใหม่")
    if not shutil.which("codex"):
        # Not a reason to stay closed: the page itself says so when a step needs Codex.
        say("ยังไม่พบ Codex ในเครื่องนี้ ติดตั้งแอป Codex แล้วเข้าสู่ระบบก่อนให้โปรแกรมคิดเรื่อง")
    for line in missing:
        say(line)
    return 1 if missing else 0


def desktop_icon():
    """A file made on this Mac opens with a double-click; one from a downloaded zip is held back by macOS."""
    text = f'#!/bin/bash\nexec /bin/bash {shlex.quote(str(HERE / OPENER))} "$@"\n'
    icon = HOME / "Desktop" / ICON
    try:
        icon.write_bytes(text.encode("utf-8"))
        icon.chmod(0o755)
        return True
    except OSError:
        say(f'วางไอคอนบน Desktop ไม่ได้ เปิดโปรแกรมด้วยคำสั่ง  bash {shlex.quote(str(HERE / OPENER))}')
        return False


def start_at_login():
    """Open the service (no page) when this user signs in. Switch it off in System Settings > Login Items."""
    if any(HERE.is_relative_to(HOME / name) for name in GUARDED):
        raise SetupError("macOS ไม่ให้โปรแกรมที่เปิดเองตอนเข้าเครื่องอ่าน Downloads, Desktop และ Documents "
                         "ย้ายโฟลเดอร์โปรแกรมไปไว้ใน Applications แล้วติดตั้งใหม่")
    path = HOME / "Library" / "LaunchAgents" / f"{LOGIN_ITEM}.plist"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps({
        "Label": LOGIN_ITEM,
        "ProgramArguments": [str(HERE / ".venv/bin/python"), "-X", "utf8", str(HERE / "launch.py")],
        "WorkingDirectory": str(HERE),
        "RunAtLoad": True,
        "AbandonProcessGroup": True,  # launch.py ends once the server runs; the server must stay
        "ProcessType": "Interactive",  # rendering is not background work macOS may slow down
    }))
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Install Auto Motion Post on a Mac")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--start-at-login", action="store_true")
    options = parser.parse_args(argv)
    if mac_env.sandboxed():
        say(mac_env.SANDBOX_NOTE)
        return mac_env.SANDBOX_EXIT
    mac_env.extend_path()
    if options.check:
        return check()
    try:
        install_packages()
        install_ffmpeg()
        icon = desktop_icon()  # before the check: a customer without Chrome installs it, then opens the icon
        problem = check()
        if problem:
            return problem
        if options.start_at_login:
            start_at_login()
            say("ตั้งให้เปิดบริการเองหลังเข้าสู่ Mac แล้ว")
    except SetupError as exc:
        say(str(exc))
        return 1
    say('ติดตั้งเสร็จแล้ว เปิดจากไอคอน "Auto Motion Post" บน Desktop' if icon else "ติดตั้งเสร็จแล้ว")
    return 0


if __name__ == "__main__":
    sys.exit(main())
