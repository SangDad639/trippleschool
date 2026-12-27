r"""Put the Thai typing helper into ``bin/ime`` for the sold package. Development only, never sold itself.

``tb-ime.apk`` is our own app: written, built and signed in the Triple-Bot repo (``app/ime/``), committed there
under ``app/ime/dist/``. ``bin/`` is not in git, so a fresh checkout restores the file from that folder.
The pin is the one phones/ime.py checks before it installs anything on a phone.

    .venv\Scripts\python.exe tools\ime_bundle.py                 copy from the Triple-Bot folder beside this repo
    .venv\Scripts\python.exe tools\ime_bundle.py --from <file>   copy that file, when it matches the pin
"""
import argparse
from pathlib import Path
import sys

APP = Path(__file__).resolve().parent.parent
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from phones import ime  # noqa: E402
from tools.adb_bundle import BundleError, _sha256, matches, put  # noqa: E402

DEST = APP / "bin" / "ime"
NAME = ime.APK.name
SOURCE = Path("Triple-Bot") / "app" / "ime" / "dist" / NAME


def installed(dest=DEST):
    return matches(Path(dest) / NAME, ime.APK_SHA256)


def find(app=APP):
    """The committed APK in the Triple-Bot folder beside one of this program's parent folders."""
    return next((p / SOURCE for p in Path(app).resolve().parents if (p / SOURCE).is_file()), None)


def copy(source=None, dest=DEST):
    source = Path(source) if source else find()
    if source is None:
        raise BundleError(f"ไม่พบ {SOURCE.as_posix()} ข้างโปรเจกต์นี้ ระบุไฟล์ด้วย --from")
    data = source.read_bytes()
    if _sha256(data) != ime.APK_SHA256:
        raise BundleError(f"{source} ไม่ตรงกับ APK_SHA256 ใน phones/ime.py ไม่ใช้")
    put(Path(dest), {NAME: data})
    return Path(dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="source", help="tb-ime.apk to copy")
    args = parser.parse_args()
    if installed():
        print("ตัวช่วยพิมพ์ไทยพร้อมแล้ว", DEST)
        return 0
    try:
        print("ใส่ตัวช่วยพิมพ์ไทยแล้ว", copy(args.source))
    except (BundleError, OSError) as exc:
        print("ใส่ตัวช่วยพิมพ์ไทยไม่สำเร็จ ·", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
