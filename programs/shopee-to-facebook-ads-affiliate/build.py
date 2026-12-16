"""Create the Triple School download from shipped files only."""

import re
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
    print(target)


if __name__ == "__main__":
    main()
