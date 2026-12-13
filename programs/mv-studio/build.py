"""Build the two customer zips.   py build.py

  build/MV-Studio-Free.zip   everything except pro/
  build/MV-Studio-Full.zip   everything, including pro/ (PRO.md + pro tools, craft and mv-breakdown)
Both unzip to a single "MV Studio" folder; the customer double-clicks install.bat.
Never put these zips in the public web folder — upload them to private storage (signed links only).
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
TOP = "MV Studio"
SKIP_DIRS = {"build", "projects", "library", "bin", "__pycache__", ".git"}
SKIP_FILES = {".gitignore", ".gitattributes", "build.py"}
SKIP_SUFFIXES = {".pyc", ".zip", ".log"}
JUNK = {"Thumbs.db", ".DS_Store", "desktop.ini"}


def files(include_pro):
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if (not p.is_file() or SKIP_DIRS & set(rel.parts) or p.name in SKIP_FILES or p.name.startswith(".env")
                or p.suffix in SKIP_SUFFIXES or p.name in JUNK):
            continue
        if rel.parts[0] == "pro" and not include_pro:
            continue
        yield p, rel


def build(name, include_pro):
    OUT.mkdir(exist_ok=True)
    target = OUT / name
    count = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files(include_pro):
            z.write(p, f"{TOP}/{rel.as_posix()}")
            count += 1
    with zipfile.ZipFile(target) as z:
        has_pro = any(n.startswith(f"{TOP}/pro/") for n in z.namelist())
    if has_pro != include_pro:
        raise SystemExit(f"{name}: pro/ {'missing' if include_pro else 'LEAKED'} — not shipping this zip")
    print(f"{target}  {count} files  {target.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    build("MV-Studio-Free.zip", include_pro=False)
    build("MV-Studio-Full.zip", include_pro=True)
