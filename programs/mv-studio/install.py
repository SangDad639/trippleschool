"""MV Studio installer — run by install.bat from the unzipped "MV Studio" folder.

1. Python packages (ตัวเต็ม adds the audio/vision ones)   2. ffmpeg (winget if missing)
3. Skills -> ~/.claude/skills, with <MVS>/<SKILLS> replaced by this folder / the skills folder.
   An existing skill folder is moved to ~/.claude/skills-backup/<name>-<time> first (outside the folder
   Claude Code scans, so two skills with the same name never load).
4. Checks that Claude Code and the `py` launcher exist, then prints what to do next (Thai).
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILLS_DIR = Path.home() / ".claude" / "skills"
BACKUP_DIR = Path.home() / ".claude" / "skills-backup"
IS_PRO = (ROOT / "pro" / "PRO.md").exists()
PRO_REQUIREMENTS = ROOT / "pro" / "requirements.txt"
FREE_PACKAGES = ["pillow"]
MIN_PYTHON = (3, 10)


def say(msg):
    print(msg, flush=True)


def have(cmd):
    return shutil.which(cmd) is not None


def install_packages():
    pro = PRO_REQUIREMENTS.read_text(encoding="utf-8").split() if IS_PRO and PRO_REQUIREMENTS.exists() else []
    pkgs = FREE_PACKAGES + pro
    say(f"\n[1/4] ติดตั้งไลบรารี Python: {', '.join(pkgs)}")
    # no --upgrade: a version that is already installed stays, so other apps' pins are not broken
    r = subprocess.run([sys.executable, "-m", "pip", "install", *pkgs])
    if r.returncode != 0:
        sys.exit("ติดตั้งไลบรารีไม่สำเร็จ — ตรวจอินเทอร์เน็ตแล้วรัน install.bat ใหม่")


def install_ffmpeg():
    say("\n[2/4] ตรวจ ffmpeg")
    if have("ffmpeg") and have("ffprobe"):
        say("  มีแล้ว ✓")
        return
    if not have("winget"):
        say("  ⚠️ ไม่พบ ffmpeg — ติดตั้งจาก https://www.gyan.dev/ffmpeg/builds/ แล้วเพิ่มเข้า PATH")
        return
    say("  ไม่พบ ffmpeg — กำลังติดตั้งด้วย winget ...")
    r = subprocess.run(["winget", "install", "--id", "Gyan.FFmpeg", "-e",
                        "--accept-source-agreements", "--accept-package-agreements"])
    if r.returncode == 0:
        say("  ติดตั้งแล้ว ✓ (ปิดแล้วเปิด Claude Code ใหม่ เพื่อให้เห็น ffmpeg)")
    else:
        say("  ⚠️ ติดตั้ง ffmpeg ไม่สำเร็จ — ติดตั้งเองจาก https://www.gyan.dev/ffmpeg/builds/")


def fill_placeholders(folder):
    mvs = ROOT.as_posix()
    skills = SKILLS_DIR.as_posix()
    for md in folder.rglob("*.md"):
        text = md.read_text(encoding="utf-8")
        new = text.replace("<MVS>", mvs).replace("<SKILLS>", skills)
        if new != text:
            md.write_text(new, encoding="utf-8")


def install_skills():
    say("\n[3/4] ติดตั้งสกิลเข้า Claude Code")
    sources = list((ROOT / "skills").iterdir())
    if IS_PRO:
        sources += list((ROOT / "pro" / "skills").iterdir())
    SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for src in sources:
        if not (src / "SKILL.md").exists():
            continue
        dest = SKILLS_DIR / src.name
        if dest.exists():
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            backup = BACKUP_DIR / f"{src.name}-{stamp}"
            try:
                shutil.move(str(dest), str(backup))
            except OSError as e:
                sys.exit(f"ย้ายสกิลเดิม {src.name} ไม่ได้ ({e}) — ปิด Claude Code / โปรแกรมที่เปิดไฟล์นั้นอยู่ แล้วรันใหม่")
            say(f"  สำรองสกิลเดิมไว้ที่ {backup}")
        shutil.copytree(src, dest)
        fill_placeholders(dest)
        say(f"  {src.name} ✓")


def check_tools():
    say("\n[4/4] ตรวจเครื่องมือ")
    ok = True
    if not have("py"):
        ok = False
        say("  ⚠️ ไม่พบคำสั่ง py — ติดตั้ง Python จาก python.org (ติ๊ก 'py launcher') แล้วรันใหม่")
    if not have("claude"):
        ok = False
        say("  ⚠️ ไม่พบ Claude Code — ติดตั้งตามวิดีโอสอนก่อน แล้วค่อยใช้งาน")
    if ok:
        say("  Python + Claude Code พร้อม ✓")


def main():
    if sys.version_info < MIN_PYTHON:
        sys.exit(f"ต้องใช้ Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} ขึ้นไป (ตอนนี้ {sys.version.split()[0]})")
    say(f"ติดตั้ง MV Studio {'ตัวเต็ม' if IS_PRO else 'ตัวฟรี'} ที่ {ROOT}")
    install_packages()
    install_ffmpeg()
    install_skills()
    check_tools()
    say("\nเสร็จแล้ว 🎉  เปิด Claude Code แล้วพิมพ์  /mv-studio  เพื่อเริ่มใช้งาน")
    say("อย่าย้ายโฟลเดอร์นี้หลังติดตั้ง — ถ้าย้าย ให้รัน install.bat ใหม่")


if __name__ == "__main__":
    main()
