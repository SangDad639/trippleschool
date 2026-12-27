"""Create the Triple School download from shipped files only."""

import hashlib
import json
import re
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
SLUG = "shopee-to-facebook-ads-affiliate"


def files():
    docs = {"README.md", "VERSION", "requirements.txt", "AGENTS.md", "USER_PREFERENCES.md", "Kanit-OFL.txt"}
    for path in sorted(ROOT.iterdir()):
        public = path.name in docs or path.suffix in {".cmd", ".ps1", ".svg", ".css", ".html", ".js", ".ttf"}
        if path.is_file() and (public or path.suffix == ".py" and not path.name.startswith(("check_", "verify_", "test_"))):
            yield path
    yield ROOT / "account.example.json"
    for path in sorted((ROOT / "fonts").iterdir()):
        if path.is_file() and (path.suffix == ".ttf" or path.name.startswith("OFL-") and path.suffix == ".txt"):
            yield path
    for path in sorted((ROOT / "library").iterdir()):
        if path.is_file() and re.fullmatch(r"c0aee[0-9a-f]{7}\.(jpg|json)", path.name):
            yield path
    yield from catalog_client()


def catalog_client():
    """โค้ดกลางที่คัดลอกจาก programs/shared (client คลัง Template และวิดีโอ 10 วิ) — ตรวจ checksum ก่อนบรรจุ"""
    for package in ("template_catalog", "meta_clip10"):
        folder = ROOT / package
        source = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
        for name, digest in sorted(source["files"].items()):
            path = folder / name
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(f"{package}/{name} ไม่ตรง SOURCE.json — รัน programs/shared/vendor_{package}.py")
            yield path
        yield folder / "SOURCE.json"


def main():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid VERSION")
    dist = ROOT / "build"
    dist.mkdir(exist_ok=True)
    target = dist / f"{SLUG}-{version}.zip"
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for path in files():
            archive.write(path, Path(SLUG) / path.relative_to(ROOT))
        tool_source = ROOT.parent / "shopee-affiliate-auto"
        if (tool_source / "tools" / "ffmpeg_bundle.py").is_file():
            sys.path.append(str(tool_source))
            from tools import ffmpeg_bundle
            if ffmpeg_bundle.installed():
                for filename in ffmpeg_bundle.names():
                    archive.write(ffmpeg_bundle.DEST / filename, Path(SLUG) / "bin" / "ffmpeg" / filename)
    print(target)


if __name__ == "__main__":
    main()
