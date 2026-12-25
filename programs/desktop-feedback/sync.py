"""Vendor the common feedback module and MV Studio widget into a desktop program."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent


def sync(target):
    target = Path(target).resolve()
    files = [Path("feedback_service.py"), Path("ORIGINAL.json"), *[p.relative_to(ROOT) for p in (ROOT / "assets").iterdir() if p.is_file()]]
    manifest = {}
    for name in files:
        source = ROOT / name
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        manifest[name.as_posix()] = hashlib.sha256(source.read_bytes()).hexdigest()
    for name in ("feedback.py", "statusio.py", "watch.py", "listener.py"):
        source=ROOT / "mvstudio-original" / name
        dest=target / "feedback_original" / name
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,dest)
        manifest["feedback_original/"+name]=hashlib.sha256(source.read_bytes()).hexdigest()
    (target / "assets" / "feedback-source.json").write_text(json.dumps(dict(source="desktop-feedback", derivedFrom="MV Studio ui/index.html", files=manifest), indent=2), encoding="utf8")


if __name__ == "__main__":
    sync(sys.argv[1])
