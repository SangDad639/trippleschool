"""Build a release.   py build.py            (version = the VERSION file — bump it before every release)

  build/MV-Studio-<v>.zip       the app: the download for accounts with access AND the "app" update.
                                Entries "MV Studio/...", never pro/ or tests/.
  build/MV-Studio-Pro-<v>.zip   the pro pack, entries "pro/..." + pro/FILES.json (the app checks the pack against it)
                                — served only to accounts with access (/version/pro).
  build/app-manifest.json, build/pro-manifest.json   uploaded to mvstudio/<channel>/staging/manifest.json

Never put the Pro zip anywhere public — publish.py uploads it to private S3; the school backend presigns it for buyers.
"""
import datetime
import hashlib
import json
import re
import zipfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
TOP = "MV Studio"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
SKIP_DIRS = {"build", "projects", "library", "bin", "__pycache__", ".git", ".venv", "feedback", "tests", "pro.new", "pro.old"}
SKIP_FILES = {".gitignore", ".gitattributes", "build.py", "publish.py", "fixes.py", ".account.json", "AGENTS.md", "GEMINI.md", "CLAUDE.md",
              "config.json", "config.json.lock", ".device_id", ".account.json.lock", "pro.lock", ".installed"}  # config.json: per-machine (start.py writes claude_cwd)
SKIP_SUFFIXES = {".pyc", ".zip", ".log", ".tmp", ".lock"}
JUNK = {"Thumbs.db", ".DS_Store", "desktop.ini"}
APP_REQUIRED = ("start.py", "install.py", "ui/index.html", "tools/cloud.py", "tools/entitlement.py",
                "tools/auth-config.json")  # auth-config.json is not in git; without it Google login is broken
PACK_LIST = "pro/FILES.json"
PAID_ONLY_MAJOR = 2  # same number as MVSTUDIO_PAID_ONLY_MAJOR on the server, which decides who may download


def files(base):
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(ROOT)
        if (not p.is_file() or SKIP_DIRS & set(rel.parts) or p.name in SKIP_FILES or p.name.startswith(".env")
                or p.suffix in SKIP_SUFFIXES or p.name in JUNK):
            continue
        yield p, rel


def add(z, path, arcname):
    """Add a file; shell installers (.command/.sh) get the unix exec bit so macOS can run them by double-click."""
    info = zipfile.ZipInfo.from_file(path, arcname)
    info.compress_type = zipfile.ZIP_DEFLATED
    mode = 0o755 if path.suffix in (".command", ".sh") else 0o644
    info.external_attr = (0o100000 | mode) << 16
    with open(path, "rb") as f:
        z.writestr(info, f.read())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest(channel, zip_path, build_id):
    digest = sha256(zip_path)
    m = {"build_id": build_id, "latest": VERSION, "key": f"mvstudio/{channel}/{VERSION}/{digest}/{zip_path.name}", "sha256": digest,
         "size": zip_path.stat().st_size, "platform": "win-x64", "mandatory": False, "notes": "",
         "published_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    (OUT / f"{channel}-manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    return m


def check_version(version):
    """The server gives 2.x and later only to accounts with access. A 1.x number on this code would hand the
    paid-only app to everyone, and 1.x installs would update into it and lock."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or int(version.split(".")[0]) < PAID_ONLY_MAJOR:
        raise SystemExit(f"not building: VERSION is {version!r}, it must be {PAID_ONLY_MAJOR}.0.0 or later (three numbers)")


def require_files(names):
    missing = [name for name in names if not (ROOT / name).is_file()]
    if missing:
        raise SystemExit("not building, missing: " + ", ".join(missing))


def page_files():
    """The scripts and styles that ui/index.html loads."""
    page = (ROOT / "ui/index.html").read_text(encoding="utf-8")
    return ["ui/" + name for name in re.findall(r'(?:src|href)="((?:[\w-]+/)+[\w.-]+\.(?:js|css))"', page)]


def build_app():
    require_files(APP_REQUIRED)
    require_files(page_files())
    target = OUT / f"MV-Studio-{VERSION}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files(ROOT):
            if rel.parts[0] != "pro":
                add(z, p, f"{TOP}/{rel.as_posix()}")
    with zipfile.ZipFile(target) as z:
        if any(n.startswith((f"{TOP}/pro/", f"{TOP}/tests/")) for n in z.namelist()):
            raise SystemExit("pro/ or tests/ LEAKED into the app zip — not shipping it")
    return target


def build_pro():
    target = OUT / f"MV-Studio-Pro-{VERSION}.zip"
    generated = {"pro/VERSION", PACK_LIST}  # written below; a copy on disk made a duplicate entry
    packed = [(p, rel.as_posix()) for p, rel in files(ROOT / "pro") if rel.as_posix() not in generated]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p, name in packed:
            z.write(p, name)  # "pro/..."
        z.writestr("pro/VERSION", VERSION + "\n")
        names = sorted([name[len("pro/"):] for _, name in packed] + ["VERSION"])
        z.writestr(PACK_LIST, json.dumps(names, indent=1, ensure_ascii=False) + "\n")
    with zipfile.ZipFile(target) as z:
        if "pro/PRO.md" not in z.namelist():
            raise SystemExit("pro/PRO.md missing from the pro pack")
    return target


if __name__ == "__main__":
    check_version(VERSION)
    OUT.mkdir(exist_ok=True)
    build_id = uuid.uuid4().hex
    for channel, target in (("app", build_app()), ("pro", build_pro())):
        m = manifest(channel, target, build_id)
        print(f"{channel:4} {target.name}  {m['size'] / 1e6:.1f} MB  sha256 {m['sha256'][:12]}…  -> s3 {m['key']}")
