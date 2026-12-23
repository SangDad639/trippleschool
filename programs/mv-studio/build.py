"""Build a release.   py build.py            (version = the VERSION file — bump it before every release)

  build/MV-Studio-<v>.zip       the app = the free edition. Public installer (Programs page) AND the "app" update.
                                Entries "MV Studio/...", never pro/.
  build/MV-Studio-Pro-<v>.zip   the full-edition pack, entries "pro/..." — served only to buyers (/version/pro).
  build/app-manifest.json, build/pro-manifest.json   uploaded to mvstudio/<channel>/staging/manifest.json

Never put the Pro zip anywhere public — publish.py uploads it to private S3; the school backend presigns it for buyers.
"""
import datetime
import hashlib
import json
import zipfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
TOP = "MV Studio"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
SKIP_DIRS = {"build", "projects", "library", "bin", "__pycache__", ".git", ".venv", "feedback"}
SKIP_FILES = {".gitignore", ".gitattributes", "build.py", "publish.py", "fixes.py", ".account.json", "AGENTS.md", "GEMINI.md", "CLAUDE.md",
              "config.json", "config.json.lock", ".device_id"}  # config.json: per-machine (start.py writes claude_cwd)
SKIP_SUFFIXES = {".pyc", ".zip", ".log"}
JUNK = {"Thumbs.db", ".DS_Store", "desktop.ini"}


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


def build_app():
    target = OUT / f"MV-Studio-{VERSION}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files(ROOT):
            if rel.parts[0] != "pro":
                add(z, p, f"{TOP}/{rel.as_posix()}")
    with zipfile.ZipFile(target) as z:
        if any(n.startswith(f"{TOP}/pro/") for n in z.namelist()):
            raise SystemExit("pro/ LEAKED into the app zip — not shipping it")
    return target


def build_pro():
    target = OUT / f"MV-Studio-Pro-{VERSION}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files(ROOT / "pro"):
            if rel.as_posix() != "pro/VERSION":  # written below; a copy on disk made a duplicate entry
                z.write(p, rel.as_posix())  # "pro/..."
        z.writestr("pro/VERSION", VERSION + "\n")
    with zipfile.ZipFile(target) as z:
        if "pro/PRO.md" not in z.namelist():
            raise SystemExit("pro/PRO.md missing from the pro pack")
    return target


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    build_id = uuid.uuid4().hex
    for channel, target in (("app", build_app()), ("pro", build_pro())):
        m = manifest(channel, target, build_id)
        print(f"{channel:4} {target.name}  {m['size'] / 1e6:.1f} MB  sha256 {m['sha256'][:12]}…  -> s3 {m['key']}")
