r"""Put the pinned adb into ``bin/adb``. Ported from Triple Bot ``app/adb_bundle.py`` (2026-09-18 pin).

The pin is a SHA-256, not the URL: Google publishes ``platform-tools-latest`` as a moving target, so a
new upstream build fails loudly here until someone checks it and pins it on purpose. The pin is the
same build Triple Bot ships (adb 1.0.41 / 37.0.1-15733141), which is what lets the two programs share
one adb server without either one restarting it.

On Windows adb needs ``AdbWinApi.dll`` and ``AdbWinUsbApi.dll`` beside it; a lone adb.exe starts and
then sees no phone at all, which reads to a person as a bad cable.

    .venv\Scripts\python.exe tools\adb_bundle.py                 download and check
    .venv\Scripts\python.exe tools\adb_bundle.py --from <folder>  copy files that already match the pin
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

APP = Path(__file__).resolve().parent.parent
DEST = APP / "bin" / "adb"
URL = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"
ZIP_SHA256 = "45f4d63113e895ebde0c90f194099a4676b6ac653bd28d54314a9e022bbc1a99"
FILES = {
    "adb.exe": "b4a6b455702684652cccf7b46258b29e653538904359a58fd4931cf3ef286b3f",
    "AdbWinApi.dll": "c1d653030b4bde65d3e07e4d0b0979e17be56df1436cdd15528630f27808050d",
    "AdbWinUsbApi.dll": "0710e894d9b40f71a670c13c694079d564c92c1279da382cfe4850983aaebe1b",
}
STAMP = "bundle.json"


class BundleError(RuntimeError):
    pass


def pinned_files():
    return dict(FILES)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _write(dest, blobs):
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in blobs.items():
        temp = dest / (name + ".tmp")
        temp.write_bytes(data)
        temp.replace(dest / name)
    (dest / STAMP).write_text(json.dumps(dict(zip_sha256=ZIP_SHA256, files=FILES), indent=2), "utf-8")
    return dest


def _checked(blobs):
    for name, digest in FILES.items():
        if name not in blobs or _sha256(blobs[name]) != digest:
            raise BundleError(f"{name} ไม่ตรงกับรุ่นที่รับรอง ไม่ติดตั้ง")
    return blobs


def installed(dest=DEST):
    try:
        return all(_sha256((dest / n).read_bytes()) == d for n, d in FILES.items()) and \
            json.loads((dest / STAMP).read_text("utf-8")).get("files") == FILES
    except (OSError, ValueError):
        return False


def from_folder(source, dest=DEST):
    """Copy adb from a folder whose files hash exactly as pinned. Anything else is refused."""
    source = Path(source)
    return _write(dest, _checked({n: (source / n).read_bytes() for n in FILES if (source / n).is_file()}))


def download(dest=DEST, fetch=None):
    blob = (fetch or _fetch)(URL)
    if _sha256(blob) != ZIP_SHA256:
        raise BundleError("platform-tools ที่ดาวน์โหลดไม่ตรงรุ่นที่รับรอง (Google อาจออกรุ่นใหม่) "
                          "ตรวจรุ่นใหม่แล้วแก้ค่า pin ใน tools/adb_bundle.py หรือใช้ --from")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        blobs = {n: archive.read("platform-tools/" + n) for n in FILES}
    return _write(dest, _checked(blobs))


def _fetch(url):
    import httpx
    response = httpx.get(url, timeout=300, follow_redirects=True)
    response.raise_for_status()
    return response.content


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="source", help="folder holding the pinned adb.exe and its DLLs")
    args = parser.parse_args()
    if installed():
        print("ADB พร้อมแล้ว", DEST)
        return 0
    try:
        where = from_folder(args.source) if args.source else download()
    except (BundleError, OSError) as exc:
        print("ติดตั้ง ADB ไม่สำเร็จ ·", exc, file=sys.stderr)
        return 1
    print("ติดตั้ง ADB แล้ว", where)
    return 0


if __name__ == "__main__":
    sys.exit(main())
