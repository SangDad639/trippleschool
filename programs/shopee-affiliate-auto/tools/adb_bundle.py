r"""Put the pinned adb into ``bin/adb``. Ported from Triple Bot ``app/adb_bundle.py`` (2026-09-18 pin).

The pin is a SHA-256. The address names the version too: ``platform-tools-latest`` moved to a newer build
on 19 November 2026 and no longer matches, while ``platform-tools_r37.0.1-win.zip`` stays the same bytes.
The pin is the same build Triple Bot ships (adb 1.0.41 / 37.0.1-15733141), which is what lets the two
programs share one adb server without either one restarting it.

On Windows adb needs ``AdbWinApi.dll`` and ``AdbWinUsbApi.dll`` beside it; a lone adb.exe starts and
then sees no phone at all, which reads to a person as a bad cable. ``NOTICE.txt`` (Google's licence notices
for adb, docs/THIRD-PARTY.md) travels with them; it is not in ``FILES`` because phones/adb.py compares those.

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
URL = "https://dl.google.com/android/repository/platform-tools_r37.0.1-win.zip"
ZIP_SHA256 = "45f4d63113e895ebde0c90f194099a4676b6ac653bd28d54314a9e022bbc1a99"
FILES = {
    "adb.exe": "b4a6b455702684652cccf7b46258b29e653538904359a58fd4931cf3ef286b3f",
    "AdbWinApi.dll": "c1d653030b4bde65d3e07e4d0b0979e17be56df1436cdd15528630f27808050d",
    "AdbWinUsbApi.dll": "0710e894d9b40f71a670c13c694079d564c92c1279da382cfe4850983aaebe1b",
}
NOTICE = "NOTICE.txt"
NOTICE_SHA256 = "38ec8c6f5b7799c223ffeab1f9e81c2d5fc67b5e56d6424f649630ca1ee1a811"
STAMP = "bundle.json"


class BundleError(RuntimeError):
    pass


def pinned_files():
    return dict(FILES)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def matches(path, digest):
    try:
        return _sha256(Path(path).read_bytes()) == digest
    except OSError:
        return False


def put(dest, blobs):
    """Write the files that differ. One that is already right stays: Windows refuses to replace a running adb.exe."""
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in blobs.items():
        if matches(dest / name, _sha256(data)):
            continue
        temp = dest / (name + ".tmp")
        temp.write_bytes(data)
        temp.replace(dest / name)


def _write(dest, blobs):
    put(dest, blobs)
    (dest / STAMP).write_text(json.dumps(dict(zip_sha256=ZIP_SHA256, files=FILES), indent=2), "utf-8")
    return dest


def _checked(blobs):
    for name, digest in FILES.items():
        if name not in blobs or _sha256(blobs[name]) != digest:
            raise BundleError(f"{name} ไม่ตรงกับรุ่นที่รับรอง ไม่ติดตั้ง")
    return blobs


def installed(dest=DEST):
    try:
        return all(matches(dest / n, d) for n, d in FILES.items()) and \
            json.loads((dest / STAMP).read_text("utf-8")).get("files") == FILES
    except (OSError, ValueError):
        return False


def has_notice(dest=DEST):
    """A copy that is sold must carry the licence notices; a customer's own adb works without them."""
    return matches(dest / NOTICE, NOTICE_SHA256)


def from_folder(source, dest=DEST):
    """Copy adb from a folder whose files hash exactly as pinned. Anything else is refused."""
    source = Path(source)
    blobs = _checked({n: (source / n).read_bytes() for n in FILES if (source / n).is_file()})
    if has_notice(source):
        blobs[NOTICE] = (source / NOTICE).read_bytes()
    return _write(dest, blobs)


def download(dest=DEST, fetch=None):
    blob = (fetch or _fetch)(URL)
    if _sha256(blob) != ZIP_SHA256:
        raise BundleError("platform-tools ที่ดาวน์โหลดไม่ตรงรุ่นที่รับรอง "
                          "ตรวจรุ่นใหม่แล้วแก้ค่า pin ใน tools/adb_bundle.py หรือใช้ --from")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        blobs = {n: archive.read("platform-tools/" + n) for n in [*FILES, NOTICE]}
    return _write(dest, _checked(blobs))


def _fetch(url):
    import httpx
    try:
        response = httpx.get(url, timeout=300, follow_redirects=True)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise BundleError(f"ดาวน์โหลดไม่สำเร็จ · {exc}") from exc
    return response.content


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="source", help="folder holding the pinned adb.exe and its DLLs")
    args = parser.parse_args()
    if installed() and (has_notice() or not args.source):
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
