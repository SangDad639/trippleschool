r"""Build the folder and zip that are sold. Development files, data, profiles and secrets never go in.

    .venv\Scripts\python.exe tools\package.py [--channel rc|final] [--out <folder>] [--no-setup]

Writes ``<out>/shopee-affiliate-auto/`` and ``<out>/shopee-affiliate-auto-<VERSION>.zip`` (default out:
``dist/``), its ``.zip.sha256``, and ``manifest.json``: what publish.py stages and updater.py reads. Then
tools/setup_exe.py turns the same folder into the one file a customer downloads.
Files copied from a shared kit (the feedback chat, template_catalog/) must match the kit's checksums.
The build stops, and nothing is replaced, when it finds a secret, a token, a browser profile,
a database or a path from the developer's computer in a file that would ship, or when a shipped file needs
one that was left out (tools/release_checks.py).

``bin/`` is not in git. Its three parts go in only when every file matches its pinned hash: adb and FFmpeg
from their makers (tools/adb_bundle.py, tools/ffmpeg_bundle.py), the Thai typing helper from the Triple-Bot
repo (tools/ime_bundle.py). This command puts back what is missing and stops when it cannot.

A ``build.json`` stamp marks the result as the sold build: incidents.py then never asks Codex, and
desktop_google.py never reads another program's folder. Its ``channel`` is ``rc`` (everything on, marked
รุ่นทดสอบ; publish.py refuses it) or ``final`` (built only when capabilities.py has real evidence for all of it,
and only from files that are committed).
"""
import argparse
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time
import zipfile

APP = Path(__file__).resolve().parent.parent
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import capabilities  # noqa: E402
import desktop_google  # noqa: E402
import updater  # noqa: E402
from phones import screen_reader  # noqa: E402
from tools import adb_bundle, ffmpeg_bundle, ime_bundle, release_checks, setup_exe  # noqa: E402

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
CHANNELS = ("rc", "final")
# Development-only files, by path: left out quietly (phones/publish.py is program code, publish.py is not).
# The developer's documents and tools are left out too: see release_checks.developer_only.
SKIP_FILES = {"dev.py", "simulate.py", "publish.py", STAMP, GOOGLE_FILE, GUIDE}
SKIP_NAMES = {".gitignore", ".gitattributes", "app.lock", "README.md"}     # wherever they are
SKIP_PATTERNS = ("test_*.py", "*_test.py", "*.local.*", "*.pyc", "*.pyo", "*.tmp", "*.log", "*.bak", "*.orig",
                 "*.swp", "*~", "Thumbs.db", "desktop.ini", ".DS_Store")
# Data that has no business outside data/: the build fails instead of quietly dropping it.
FORBIDDEN = ("Cookies", "Cookies-journal", "Login Data", "Web Data", "Local State", "History",
             "account.json", "device.json", "repair.json", "*.sqlite", "*.sqlite-*", "*.db", "*.db-*",
             ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "codex-thread*", "cookies*.json")
REQUIRED = ("start.py", "install.ps1", "uninstall.ps1", "assets/icon.ico", LAUNCHER, "requirements.txt", "VERSION",
            "index.html", "app.js", "desktop_auth.py", "issue_report.py", "incidents.py", "tools/adb_bundle.py", "updater.py",
            "CHANGELOG.md", "AGENTS.md", "feedback_service.py", "feedback_host.py", "feedback_cli.py",
            "ORIGINAL.json", "assets/feedback-source.json", "assets/update.js", "template_catalog/SOURCE.json",
            "meta_clip10/SOURCE.json", "features/clip10.py",
            *sorted(d for d in release_checks.CUSTOMER_DOCS if d.startswith("docs/")))
# One text file for people without a Markdown reader, in this order.
GUIDE_PARTS = ("INSTALL-TH.md", "USER-GUIDE-TH.md", "PHONE-TH.md", "TROUBLESHOOTING-TH.md")
# Copied from a shared kit: {checksum list: folder its names start from}.
KITS = {"assets/feedback-source.json": "", "template_catalog/SOURCE.json": "template_catalog/", "meta_clip10/SOURCE.json": "meta_clip10/"}
# AGENTS.md ships from this heading on; the lines above it are for the developer's checkout.
AGENT_GUIDE = "## รับข้อความแจ้งปัญหา Shopee Affiliate Auto"
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
TEXT = {".py", ".js", ".html", ".css", ".md", ".txt", ".json", ".cmd", ".bat", ".ps1", ".svg", ".toml",
        ".cfg", ".ini", ".yml", ".yaml", ".csv", ".xml"}
BINARY = {".ico", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ttf", ".woff", ".woff2", ".mp3", ".wav", ".mp4"}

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
            if (rel in SKIP_FILES or name in SKIP_NAMES or _matches(name, SKIP_PATTERNS)
                    or release_checks.developer_only(rel)):
                continue
            files[rel] = here / name
    return files, problems


def adb_files(app=APP):
    """bin/adb files, only when every one hashes exactly as pinned."""
    dest = Path(app) / "bin" / "adb"
    if not adb_bundle.installed(dest):
        return {}
    names = [*adb_bundle.pinned_files(), adb_bundle.STAMP] + [adb_bundle.NOTICE] * adb_bundle.has_notice(dest)
    return {f"bin/adb/{n}": dest / n for n in names}


def tool_files(app=APP):
    """{part: its files}: adb, FFmpeg and the typing helper. A part that is missing or not the pinned one is empty."""
    ffmpeg, ime = Path(app) / "bin" / "ffmpeg", Path(app) / "bin" / "ime"
    return dict(
        adb=adb_files(app),
        ffmpeg={f"bin/ffmpeg/{n}": ffmpeg / n for n in ffmpeg_bundle.names()} if ffmpeg_bundle.installed(ffmpeg) else {},
        typingHelper={f"bin/ime/{ime_bundle.NAME}": ime / ime_bundle.NAME} if ime_bundle.installed(ime) else {})


def tool_problems(tools):
    """Parts a customer cannot do without: phones, 20 and 30 second clips, Thai captions on a phone."""
    problems = [f"bin: ไม่มี {part} รุ่นที่รับรอง" for part, files in tools.items() if not files]
    if tools["adb"] and f"bin/adb/{adb_bundle.NOTICE}" not in tools["adb"]:
        problems.append(f"bin/adb/{adb_bundle.NOTICE}: ไม่มีเอกสารสิทธิ์ที่ต้องแนบกับ ADB")
    return problems


def restore_tools(app=APP):
    """Put back what bin/ lacks, each part from its documented source and checked against its pin."""
    folder = Path(app) / "bin"
    parts = (("ADB", folder / "adb", lambda d: adb_bundle.installed(d) and adb_bundle.has_notice(d), adb_bundle.download),
             ("FFmpeg", folder / "ffmpeg", ffmpeg_bundle.installed, ffmpeg_bundle.download),
             ("ตัวช่วยพิมพ์ไทย", folder / "ime", ime_bundle.installed, lambda d: ime_bundle.copy(dest=d)))
    problems = []
    for name, dest, ready, fetch in parts:
        try:
            if not ready(dest):
                print("กำลังเตรียม", name)
                fetch(dest)
        except (adb_bundle.BundleError, OSError) as exc:
            problems.append(f"{name}: {exc}")
    if problems:
        raise PackageError(problems)


def release_gaps(channel, app=APP):
    """Why this channel must not be built yet."""
    if channel not in CHANNELS:
        return [f"{channel}: ไม่รู้จักช่องทางนี้ ใช้ {' หรือ '.join(CHANNELS)}"]
    if channel != "final":
        return []
    unproven = getattr(capabilities, "unproven_for_release", None)
    if unproven is None:
        return ["capabilities.py: ไม่มี unproven_for_release() จึงบอกไม่ได้ว่าพิสูจน์ครบหรือยัง สร้างรุ่น final ไม่ได้"]
    return [f"{key}: ยังไม่มีหลักฐานว่าใช้กับบริการจริงได้ (release-evidence.json)" for key in unproven(app)]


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
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", errors="replace")
        for label, pattern in SECRETS:
            if pattern.search(text):
                problems.append(f"{rel}: พบ {label}")
    return problems


def kind_problems(files):
    """A kind of file this program has never had: a capture, a dump, an archive somebody left in the folder."""
    known = TEXT | BINARY
    # Only the pinned reader may ship as a JAR. Use the same digest as the phone runner.
    reader = "phones/tb-type.jar"
    problems = [f"{rel}: ไม่รู้จักไฟล์ชนิดนี้ ลบออก หรือเพิ่มชนิดใน tools/package.py ถ้าโปรแกรมต้องใช้"
                for rel in sorted(files) if rel != reader and PurePosixPath(rel).name not in REQUIRED
                and PurePosixPath(rel).suffix.lower() not in known]
    if reader in files:
        if _sha256(files[reader]) != screen_reader.SHA256:
            problems.append(f"{reader}: SHA-256 ของตัวช่วยอ่านหน้าจอไม่ตรงกับรุ่นที่รับรอง")
    elif "phones/screen_reader.py" in files:
        problems.append(f"{reader}: ไม่มีตัวช่วยอ่านหน้าจอ")
    return problems


def uncommitted(files, app=APP):
    """Shipped files git does not have in exactly this form: nobody could tell later what was sold."""
    app = Path(app).resolve()
    if not any((p / ".git").exists() for p in (app, *app.parents)):
        return []       # not a checkout (tests)
    done = subprocess.run(["git", "-c", "core.quotepath=off", "status", "--porcelain", "-z", "--untracked-files=all",
                           "--ignored", "--", "."],
                          cwd=app, capture_output=True, stdin=subprocess.DEVNULL)
    prefix = subprocess.run(["git", "rev-parse", "--show-prefix"], cwd=app, capture_output=True, stdin=subprocess.DEVNULL)
    if done.returncode or prefix.returncode:
        return ["git: ตรวจไม่ได้ว่าไฟล์ที่จะขายอยู่ใน git ครบ สร้างรุ่น final ไม่ได้"]
    top = prefix.stdout.decode("utf-8").strip()
    changed = {entry[3:].removeprefix(top) for entry in done.stdout.decode("utf-8").split("\0") if len(entry) > 3}
    return [f"{rel}: ยังไม่ได้ commit รุ่น final ต้องสร้างจากไฟล์ที่ commit แล้ว" for rel in sorted(changed & set(files))]


def kit_problems(files):
    """Shared files that differ from the checksums they were copied with, or were not copied at all."""
    problems = []
    for listing, prefix in KITS.items():
        if listing not in files:
            continue        # reported as a missing file
        try:
            expected = json.loads(Path(files[listing]).read_text(encoding="utf-8"))["files"]
            pairs = [(prefix + name, digest) for name, digest in expected.items()]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            problems.append(f"{listing}: อ่านรายการไฟล์ชุดกลางไม่ได้")
            continue
        for rel, digest in pairs:
            if rel not in files or _sha256(files[rel]) != digest:
                problems.append(f"{rel}: ไม่ตรงกับชุดกลางใน {listing} คัดลอกจากชุดกลางใหม่")
    return problems


def update_problems(files):
    """Files updater.py would leave out or refuse, so an updated copy equals a fresh one."""
    return [f"{rel}: ตัวอัปเดตไม่รับชื่อไฟล์นี้" for rel in sorted(files)
            if not updater.safe_name(rel)
            or updater.stays(PurePosixPath(rel)) and not updater.replaceable(PurePosixPath(rel))]


def agent_guide(app=APP):
    """AGENTS.md for the customer's own AI: only how to receive messages, none of the developer's rules."""
    _, found, rest = (Path(app) / "AGENTS.md").read_text(encoding="utf-8").partition(AGENT_GUIDE)
    if not found:
        raise PackageError([f"AGENTS.md: ไม่พบหัวข้อ {AGENT_GUIDE}"])
    return AGENT_GUIDE.replace("## ", "# ", 1) + rest


def plain(markdown):
    """Markdown as plain text, for Notepad: no heading marks, bold stars, code ticks, link addresses or table lines."""
    text = re.sub(r"(?m)^#+ +", "", markdown)
    text = re.sub(r"(?m)^\|[ :|-]+\|\n", "", text)
    text = re.sub(r"(?m)^\| *(.*?) *\|$", lambda row: "- " + re.sub(r" *\| *", " · ", row[1]), text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return text.replace("**", "").replace("`", "")


def customer_guide(app=APP):
    """The guide a customer opens from the Start menu: installing, using it, phones, then what to do when something is wrong."""
    parts = [(Path(app) / "docs" / name).read_text(encoding="utf-8-sig") for name in GUIDE_PARTS]
    line = "\n\n" + "=" * 60 + "\n\n"
    return line.join(plain(part).strip() for part in parts) + "\n"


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


def gather(app, channel="rc", require_tools=False):
    """-> ({published path: source}, {part: files}). Raises PackageError with everything that is wrong."""
    gaps = release_gaps(channel, app)
    if gaps:
        raise PackageError(gaps)
    files, problems = collect(app)
    problems += kind_problems(files) + (uncommitted(files, app) if channel == "final" else [])
    tools = tool_files(app)
    if require_tools:
        problems += tool_problems(tools)
    bundled = {rel: source for part in tools.values() for rel, source in part.items()}
    files.update(bundled)
    problems += [f"{name}: ไม่มีไฟล์นี้" for name in REQUIRED if name not in files]
    problems += scan(files, app, verified=set(bundled)) + kit_problems(files) + update_problems(files)
    problems += release_checks.private_problems(files) + release_checks.runtime_problems(files, app)
    if problems:
        raise PackageError(problems)
    return files, tools


def read_version(app):
    version = (Path(app) / "VERSION").read_text(encoding="utf-8-sig").strip()
    if not VERSION_RE.fullmatch(version):
        raise PackageError([f"VERSION: {version[:40]} ไม่ใช่เลขรุ่นแบบ x.y.z"])
    return version


def write_stamp(staging, files, tools, version, channel, google, now=None):
    at = time.time() if now is None else now
    stamp = dict(name="Shopee Affiliate Auto", slug=NAME, version=version, edition="sold", channel=channel,
                 builtAt=datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"),
                 built=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(at)),
                 **{part: bool(found) for part, found in tools.items()}, googleLogin=bool(google),
                 files={rel: _sha256(staging / rel) for rel in sorted(files)})
    (staging / STAMP).write_text(json.dumps(stamp, ensure_ascii=False, indent=1), encoding="utf-8")


def fill(staging, files, app, version, google):
    """Copy the program into ``staging`` and write the files made for this build."""
    guide = agent_guide(app)
    for rel, source in files.items():
        target = staging / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (staging / "AGENTS.md").write_text(guide, encoding="utf-8")
    (staging / GUIDE).write_text(f"Shopee Affiliate Auto {version}\n\n" + customer_guide(app), encoding="utf-8-sig")
    if google:
        (staging / GOOGLE_FILE).write_text(json.dumps(google), encoding="utf-8")


def written_problems(staging, files, app):
    """Check what was actually written, not only what was meant to be."""
    again, problems = collect(staging)
    problems += [f"{rel}: ไม่ควรอยู่ในชุดขาย" for rel in sorted(set(again) - set(files))]
    problems += release_checks.private_problems(shipped_names(staging))
    return problems + scan(again, app)


def shipped_names(folder):
    return {p.relative_to(folder).as_posix() for p in Path(folder).rglob("*") if p.is_file()}


def write_zip(folder, archive):
    temp = archive.with_suffix(".zip.partial")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as zipped:
        for rel in sorted(shipped_names(folder)):
            zipped.write(folder / rel, f"{NAME}/{rel}")
    temp.replace(archive)


def build(app=APP, out=None, now=None, channel="rc", require_tools=None):
    """``require_tools`` False (tests, rc only) lets a build go on without bin/; build.json then says what it lacks."""
    app = Path(app)
    out = _safe_out(out or app / OUT, app)
    files, tools = gather(app, channel, channel == "final" if require_tools is None else require_tools)
    version = read_version(app)
    google = google_config()
    final = out / NAME
    _check_ours(final)

    staging = out / f".{NAME}.partial"     # always this tool's own leftover, even after a crash
    if staging.exists():
        shutil.rmtree(staging)
    fill(staging, files, app, version, google)
    write_stamp(staging, files, tools, version, channel, google, now)
    problems = written_problems(staging, files, app)
    if problems:
        shutil.rmtree(staging, ignore_errors=True)
        raise PackageError(problems)

    _clear(final)
    staging.replace(final)
    archive = out / f"{NAME}-{version}.zip"
    write_zip(final, archive)
    manifest = write_manifest(out, archive, version, now)
    return dict(folder=final, zip=archive, manifest=manifest, files=len(files), version=version, channel=channel,
                googleLogin=bool(google), **{part: bool(found) for part, found in tools.items()})


def write_manifest(out, archive, version, now=None, setup=None):
    """What publish.py stages. The 🚀 ปล่อยอัพเดท email makes it what updater.py and the website read.
    ``key`` is the zip updater.py takes; ``setup`` (when built) is the file a new customer downloads."""
    digest = _sha256(archive)
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    stamp = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc)
    manifest = {
        "latest": version, "key": f"{NAME}/{version}/{digest}/{archive.name}", "sha256": digest,
        "signature": "", "notes": "", "mandatory": False, "min_supported_version": None,
        "size": archive.stat().st_size, "platform": "win-x64",
        "published_at": stamp.isoformat(timespec="seconds"),
    }
    if setup:
        setup_digest = _sha256(setup)
        manifest["setup"] = {"key": f"{NAME}/{version}/{setup_digest}/{setup.name}", "sha256": setup_digest,
                             "size": setup.stat().st_size, "name": setup.name}
    path = out / "manifest.json"
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="สร้างชุดขาย Shopee Affiliate Auto")
    parser.add_argument("--channel", choices=CHANNELS, default="rc",
                        help="rc = รุ่นทดสอบ (ค่าเริ่มต้น), final = รุ่นขายจริง ต้องมีหลักฐานครบ")
    parser.add_argument("--out", help="โฟลเดอร์ปลายทาง (ค่าเริ่มต้น dist)")
    parser.add_argument("--no-setup", action="store_true", help="ไม่สร้างไฟล์ติดตั้ง .exe")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")       # a Thai console (cp874) lacks some of these signs
    try:
        gaps = release_gaps(args.channel)
        if gaps:
            raise PackageError(gaps)
        restore_tools()
        result = build(out=args.out, channel=args.channel, require_tools=True)
        setup = None
        if not args.no_setup:
            setup = setup_exe.build(result["folder"], result["zip"].parent, result["version"], args.channel)
            write_manifest(result["zip"].parent, result["zip"], result["version"], setup=setup)
    except (PackageError, setup_exe.SetupError) as exc:
        print("สร้างชุดขายไม่สำเร็จ:", *getattr(exc, "problems", [str(exc)]), sep="\n  ", file=sys.stderr)
        return 1
    for path in filter(None, (result["zip"], setup)):
        print(f"{path}  {path.stat().st_size / 1e6:.1f} MB")
    print(f"รุ่น {result['version']} ช่องทาง {args.channel} · {result['files']} ไฟล์")
    if args.channel != "final":
        print("เป็นรุ่นทดสอบ publish.py จะไม่รับ")
    if not result["googleLogin"]:
        print("ไม่ได้ใส่การเข้าสู่ระบบด้วย Google ผู้ใช้เข้าสู่ระบบด้วยอีเมลและรหัสผ่าน")
    return 0


if __name__ == "__main__":
    sys.exit(main())
