r"""Build the folder and zip that are sold. Development files, data, profiles and secrets never go in.

    .venv\Scripts\python.exe tools\package.py [--out <folder>]

Writes ``<out>/shopee-affiliate-auto/`` and ``<out>/shopee-affiliate-auto-<VERSION>.zip`` (default out:
``dist/``). The build stops, and nothing is replaced, when it finds a secret, a token, a browser profile,
a database or a path from the developer's computer in a file that would ship. ``bin/adb`` goes in only
when every file matches the hash pinned in tools/adb_bundle.py; otherwise install.ps1 downloads it.

A ``build.json`` stamp marks the result as the sold build: incidents.py then never asks Codex, and
desktop_google.py never reads another program's folder.
"""
import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import zipfile

APP = Path(__file__).resolve().parent.parent
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import desktop_google  # noqa: E402
from tools import adb_bundle  # noqa: E402

NAME = "shopee-affiliate-auto"
LAUNCHER = "เปิด Shopee Affiliate Auto.cmd"
STAMP = "build.json"
GOOGLE_FILE = desktop_google.PACKAGED_CONFIG.name

# Never walked into (so their contents are never read), never shipped. Folders starting with "." too.
SKIP_DIRS = {"__pycache__", "dev-data", "tests", "test", "node_modules", "profiles", "profile"}
# The same, but only at the top of the program folder (a nested "data" package may be real code).
SKIP_TOP = {"data", "design", "dist", "build", "bin"}
OUT = "dist"
GUIDE = "อ่านก่อนติดตั้ง.txt"
# Development-only files: left out quietly. README.md is the developer's guide; GUIDE replaces it.
SKIP_FILES = {"dev.py", "simulate.py", "AGENTS-BRIEF.md", "CLAUDE-HANDOFF.md", "PLAN.md", "PLAN-v1.md", "README.md",
              ".gitignore", "app.lock", STAMP, GOOGLE_FILE, GUIDE, "tools/package.py"}
SKIP_PATTERNS = ("test_*.py", "*_test.py", "*.local.*", "*.pyc", "*.pyo", "*.tmp", "*.log", "*.bak", "*.orig",
                 "*.swp", "*~", "Thumbs.db", "desktop.ini", ".DS_Store")
# Data that has no business outside data/: the build fails instead of quietly dropping it.
FORBIDDEN = ("Cookies", "Cookies-journal", "Login Data", "Web Data", "Local State", "History",
             "account.json", "device.json", "repair.json", "*.sqlite", "*.sqlite-*", "*.db", "*.db-*",
             ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "codex-thread*", "cookies*.json")
REQUIRED = ("start.py", "install.ps1", LAUNCHER, "requirements.txt", "VERSION", "index.html", "app.js",
            "desktop_auth.py", "issue_report.py", "incidents.py", "tools/adb_bundle.py")
TEXT = {".py", ".js", ".html", ".css", ".md", ".txt", ".json", ".cmd", ".bat", ".ps1", ".svg", ".toml",
        ".cfg", ".ini", ".yml", ".yaml", ".csv", ".xml"}

SECRETS = (
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("API key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Google token", re.compile(r"\bya29\.[0-9A-Za-z_-]{20,}")),
    ("Google client secret", re.compile(r"\bGOCSPX-[A-Za-z0-9_-]{20,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("hard-coded secret", re.compile(r"(?i)[\"']?\b(?:api[_-]?key|secret|password|passwd|access[_-]?token|"
                                     r"refresh[_-]?token|auth[_-]?token|client[_-]?secret)[\"']?\s*[:=]\s*"
                                     r"[\"'][A-Za-z0-9_.+/=-]{16,}[\"']")),
    ("personal email", re.compile(r"(?i)\b[\w.+-]+@(?:gmail|googlemail|hotmail|outlook|live|yahoo|icloud)\.[a-z.]+")),
)


GUIDE_TEXT = r"""Shopee Affiliate Auto {version}

ติดตั้งครั้งแรก
1. แตกไฟล์ zip ไว้ในโฟลเดอร์ที่เขียนไฟล์ได้ เช่น เอกสาร (ไม่ใช่ Program Files)
2. ติดตั้ง Python 3.12 หรือ 3.13 จาก python.org (ติ๊ก Add python.exe to PATH) และ Google Chrome
3. ดับเบิลคลิก "{launcher}" ครั้งแรกจะติดตั้งส่วนที่ต้องใช้ให้เอง แล้วเปิดหน้าโปรแกรมในเบราว์เซอร์
4. เข้าสู่ระบบด้วยบัญชี Triple School ที่มีสิทธิ์ใช้โปรแกรมนี้

ส่วนเสริม
- Codex CLI ใช้ตรวจว่าสินค้าตรงคำค้น ติดตั้งแล้วสั่ง codex login หนึ่งครั้ง
- ADB สำหรับมือถือ Android ติดตั้งให้ตอนติดตั้ง ถ้าดาวน์โหลดไม่ผ่าน ให้รันในโฟลเดอร์นี้
  .\.venv\Scripts\python.exe tools\adb_bundle.py --from <โฟลเดอร์ที่มี adb.exe รุ่นที่รับรอง>

อัปเดตรุ่นใหม่
ปิดโปรแกรม แตกไฟล์ zip รุ่นใหม่ทับโฟลเดอร์เดิม แล้วเปิด "{launcher}" ตามปกติ
ข้อมูลของคุณอยู่ในโฟลเดอร์ data ชุดติดตั้งไม่มีโฟลเดอร์นี้ จึงไม่ถูกเขียนทับ

แจ้งปัญหา
โปรแกรมเตรียมรายงานปัญหาที่ตัดข้อมูลส่วนตัวออกแล้วให้อ่านก่อนส่งทุกครั้ง ไม่แนบรหัสผ่าน คุกกี้ หรือโปรไฟล์
"""


class PackageError(RuntimeError):
    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


def _matches(name, patterns):
    return any(fnmatch.fnmatchcase(name, p) or fnmatch.fnmatchcase(name.lower(), p.lower()) for p in patterns)


def developer_markers(app=APP):
    """Strings that only exist on the developer's computer."""
    marks = {"content-scheduler-extension"}
    places = [Path.home(), app]
    repo = next((p for p in Path(app).resolve().parents if (p / ".git").exists()), None)
    if repo:
        places.append(repo)
    for place in places:
        text = str(place)
        if len(text) > 3:
            marks |= {text, text.replace("\\", "/"), text.replace("\\", "\\\\")}
    user = Path.home().name
    if len(user) >= 3:
        marks |= {f"Users\\{user}", f"Users/{user}", f"Users\\\\{user}"}
    return sorted(marks, key=len, reverse=True)


def collect(app=APP):
    """-> ({published path: source file}, problems). Skipped folders are pruned before they are read."""
    app = Path(app)
    files, problems = {}, []
    for folder, dirs, names in os.walk(app):
        here = Path(folder)
        top = here == app
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")
                         and not (top and d in SKIP_TOP))
        for name in sorted(names):
            rel = (here / name).relative_to(app).as_posix()
            if _matches(name, FORBIDDEN):
                problems.append(f"{rel}: ไฟล์ข้อมูลส่วนตัวหรือฐานข้อมูล ห้ามอยู่นอก data/")
                continue
            if rel in SKIP_FILES or name in SKIP_FILES or _matches(name, SKIP_PATTERNS):
                continue
            files[rel] = here / name
    return files, problems


def adb_files(app=APP):
    """bin/adb files, only when every one hashes exactly as pinned."""
    dest = Path(app) / "bin" / "adb"
    if not adb_bundle.installed(dest):
        return {}
    names = [*adb_bundle.pinned_files(), adb_bundle.STAMP]
    return {f"bin/adb/{n}": dest / n for n in names}


def scan(files, app=APP, verified=()):
    """Problems found in files that would ship. ``verified`` = paths already checked by hash."""
    marks = developer_markers(app)
    raw_marks = [m.encode("utf-8") for m in marks] + [m.encode("utf-16-le") for m in marks]
    problems = []
    for rel, source in sorted(files.items()):
        if rel in verified:
            continue
        data = Path(source).read_bytes()
        lowered = data.lower()
        if any(m.lower() in lowered for m in raw_marks):
            problems.append(f"{rel}: มีที่อยู่ไฟล์หรือชื่อเครื่องของผู้พัฒนา")
        if Path(rel).suffix.lower() not in TEXT and Path(rel).name not in REQUIRED:
            continue
        text = data.decode("utf-8", errors="replace")
        for label, pattern in SECRETS:
            if pattern.search(text):
                problems.append(f"{rel}: พบ {label}")
    return problems


def google_config():
    """The public desktop OAuth client for Google sign-in, or None when this build ships without it."""
    cid, secret = desktop_google.google_client()
    if not cid:
        return None
    return {"schema_version": 1, "client_type": "google-desktop-public",
            "google_desktop_client_id": cid, "google_desktop_client_secret": secret}


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _safe_out(out, app):
    out, app = Path(out).resolve(), Path(app).resolve()
    if out == app or out in app.parents:
        raise PackageError([f"{out}: ห้ามสร้างชุดขายทับโฟลเดอร์โปรแกรม"])
    if app in out.parents and out.relative_to(app).parts[0] != OUT:
        raise PackageError([f"{out}: เลือกโฟลเดอร์ปลายทางนอกไฟล์โปรแกรม เช่น dist"])
    return out


def _check_ours(folder):
    """An earlier build folder may be replaced; a folder holding anything else is left alone."""
    if folder.exists() and not (folder / STAMP).is_file() and any(folder.iterdir()):
        raise PackageError([f"{folder}: มีไฟล์อื่นอยู่ ไม่ลบให้ ย้ายออกก่อน"])


def _clear(folder):
    _check_ours(folder)
    if folder.exists():
        shutil.rmtree(folder)


def build(app=APP, out=None, now=None):
    app = Path(app)
    out = _safe_out(out or app / OUT, app)
    files, problems = collect(app)
    adb = adb_files(app)
    files.update(adb)
    problems += [f"{name}: ไม่มีไฟล์นี้" for name in REQUIRED if name not in files]
    problems += scan(files, app, verified=set(adb))
    if problems:
        raise PackageError(problems)
    version = (app / "VERSION").read_text(encoding="utf-8-sig").strip()
    google = google_config()
    final = out / NAME
    _check_ours(final)

    staging = out / f".{NAME}.partial"     # always this tool's own leftover, even after a crash
    if staging.exists():
        shutil.rmtree(staging)
    for rel, source in files.items():
        target = staging / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (staging / GUIDE).write_text(GUIDE_TEXT.format(version=version, launcher=LAUNCHER), encoding="utf-8-sig")
    if google:
        (staging / GOOGLE_FILE).write_text(json.dumps(google), encoding="utf-8")
    stamp = dict(name="Shopee Affiliate Auto", slug=NAME, version=version, edition="sold",
                 built=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), adb=bool(adb),
                 googleLogin=bool(google), files={rel: _sha256(staging / rel) for rel in sorted(files)})
    (staging / STAMP).write_text(json.dumps(stamp, ensure_ascii=False, indent=1), encoding="utf-8")

    # Check what was actually written, not only what was meant to be.
    again, problems = collect(staging)
    extra = sorted(set(again) - set(files))
    problems += [f"{rel}: ไม่ควรอยู่ในชุดขาย" for rel in extra]
    problems += scan(again, app)
    if problems:
        shutil.rmtree(staging, ignore_errors=True)
        raise PackageError(problems)

    _clear(final)
    staging.replace(final)
    archive = out / f"{NAME}-{version}.zip"
    temp = archive.with_suffix(".zip.partial")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as zipped:
        for path in sorted(p for p in final.rglob("*") if p.is_file()):
            zipped.write(path, f"{NAME}/{path.relative_to(final).as_posix()}")
    temp.replace(archive)
    return dict(folder=final, zip=archive, files=len(stamp["files"]), adb=bool(adb), googleLogin=bool(google))


def main(argv=None):
    parser = argparse.ArgumentParser(description="สร้างชุดขาย Shopee Affiliate Auto")
    parser.add_argument("--out", help="โฟลเดอร์ปลายทาง (ค่าเริ่มต้น dist)")
    args = parser.parse_args(argv)
    try:
        result = build(out=args.out)
    except PackageError as exc:
        print("สร้างชุดขายไม่สำเร็จ:", *exc.problems, sep="\n  ", file=sys.stderr)
        return 1
    print("ชุดขาย", result["zip"], f"({result['files']} ไฟล์)")
    if not result["adb"]:
        print("ไม่ได้ใส่ ADB (bin/adb ไม่ตรง hash) install.ps1 จะดาวน์โหลดให้")
    if not result["googleLogin"]:
        print("ไม่ได้ใส่การเข้าสู่ระบบด้วย Google ผู้ใช้เข้าสู่ระบบด้วยอีเมลและรหัสผ่าน")
    return 0


if __name__ == "__main__":
    sys.exit(main())
