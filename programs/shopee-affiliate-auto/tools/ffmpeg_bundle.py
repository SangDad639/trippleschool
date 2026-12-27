r"""Put the pinned FFmpeg into ``bin/ffmpeg`` for the sold package. Development only, never sold itself.

Build: BtbN/FFmpeg-Builds, linked from https://ffmpeg.org/download.html, variant ``win64-lgpl-shared`` of the
9.1 release branch. LGPL means no libx264: H.264 is made by Windows' own encoder (``h264_mf``), AAC by FFmpeg.
"shared" keeps one copy of the big libraries for ffmpeg.exe and ffprobe.exe, and lets anyone replace them.
The address is a month-end build, which BtbN keeps for two years; daily ones disappear after 14 days.

The licence texts and ``SOURCE.txt`` (where the matching source is) must stay beside the program files:
docs/THIRD-PARTY.md says what selling this copy asks of us.

    .venv\Scripts\python.exe tools\ffmpeg_bundle.py               download and check
    .venv\Scripts\python.exe tools\ffmpeg_bundle.py --zip <file>  use a zip downloaded earlier
"""
import argparse
import io
import json
from pathlib import Path
import sys
import zipfile

APP = Path(__file__).resolve().parent.parent
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from tools.adb_bundle import BundleError, _fetch, _sha256, matches, put  # noqa: E402

DEST = APP / "bin" / "ffmpeg"
VERSION = "n9.1-7-gb19b76de55"
COMMIT = "b19b76de5528db185d0887a931957afbb16d3194"
RELEASE = "autobuild-2026-11-30-12-45"
FOLDER = f"ffmpeg-{VERSION}-win64-lgpl-shared-9.1"
URL = f"https://github.com/BtbN/FFmpeg-Builds/releases/download/{RELEASE}/{FOLDER}.zip"
ZIP_SHA256 = "6a8af335105d39a89a4314b03d913e5e2d37a54301ba3c88e9d4a02b04fdced7"
GPL_URL = f"https://raw.githubusercontent.com/FFmpeg/FFmpeg/{COMMIT}/COPYING.GPLv3"
PROGRAMS = {
    "ffmpeg.exe": "dad2a1d12c583d300302b7ae800b18c862272023e1e8e1530df9e9ed02191a44",
    "ffprobe.exe": "5197b2ea04338057856e05115f3a2a4f50d598bc860beb488baef559bc4f224e",
    "avcodec-63.dll": "5d63eaf7bf12296f446f312941913a77ca8b8d70e306a2fdeeddac1a44d9c901",
    "avdevice-63.dll": "4fe17f51949dbde9fc08e3d8c695e0fa3429c260241e3aae51a16d2295ac4390",
    "avfilter-12.dll": "28b43e91112e5b1ecbb158cdcefa680b29f349686dad907ff1b94ee8b870d854",
    "avformat-63.dll": "f77d4dd6336ff681dc06dc59fb2614ab509b74ad7868fccd7d29f04c1fbd28c9",
    "avutil-61.dll": "fba5a5e5ece08519a1b6709e91684752a42d360fcca48c0d32b232a65c7d6622",
    "swresample-7.dll": "58e17294bf566bb83948688b8209432c0a6f1c6a79d11cf51c11f7b648872159",
    "swscale-10.dll": "061ea3bb6bdcb01349e38f4040a9539585102bc629d76f480bf4989e8658fa27",
}
LICENCES = {
    "LICENSE.LGPLv3.txt": "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768",
    "COPYING.GPLv3.txt": "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
}
FILES = {**PROGRAMS, **LICENCES}
SOURCE = "SOURCE.txt"
STAMP = "bundle.json"
SOURCE_TEXT = f"""This folder holds an unmodified build of FFmpeg {VERSION}, https://ffmpeg.org
FFmpeg is licensed under the GNU Lesser General Public License version 3 or later (this build was made
with --enable-version3). See LICENSE.LGPLv3.txt and COPYING.GPLv3.txt. FFmpeg is a trademark of
Fabrice Bellard, originator of the FFmpeg project. Shopee Affiliate Auto runs ffmpeg.exe and ffprobe.exe
as separate programs. You may replace the files in this folder with your own build.

Binary   {URL}
Source   https://github.com/FFmpeg/FFmpeg/archive/{COMMIT}.tar.gz
Build    https://github.com/BtbN/FFmpeg-Builds/tree/{RELEASE}  (scripts, patches and versions of
         every library inside the DLLs; run "ffmpeg -version" for the exact configuration)
"""


def installed(dest=DEST):
    """Every file is the pinned one and the source note is there."""
    dest = Path(dest)
    return all(matches(dest / n, d) for n, d in FILES.items()) and matches(dest / SOURCE, _sha256(SOURCE_TEXT.encode()))


def names():
    return [*FILES, SOURCE, STAMP]


def _checked(blobs):
    for name, digest in FILES.items():
        if name not in blobs or _sha256(blobs[name]) != digest:
            raise BundleError(f"FFmpeg: {name} ไม่ตรงกับรุ่นที่รับรอง ไม่ใช้")
    return blobs


def unpack(blob, gpl, dest=DEST):
    """Install from the bytes of the pinned zip and of the GPL text. Anything else is refused."""
    if _sha256(blob) != ZIP_SHA256:
        raise BundleError("ไฟล์ FFmpeg ไม่ตรงรุ่นที่รับรองใน tools/ffmpeg_bundle.py")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        blobs = {n: archive.read(f"{FOLDER}/bin/{n}") for n in PROGRAMS}
        blobs["LICENSE.LGPLv3.txt"] = archive.read(f"{FOLDER}/LICENSE.txt")
    blobs["COPYING.GPLv3.txt"] = gpl
    dest = Path(dest)
    put(dest, _checked(blobs))
    (dest / SOURCE).write_bytes(SOURCE_TEXT.encode())
    (dest / STAMP).write_text(json.dumps(dict(version=VERSION, zip_sha256=ZIP_SHA256, files=FILES), indent=2), "utf-8")
    return dest


def download(dest=DEST, fetch=None, zip_file=None):
    fetch = fetch or _fetch
    return unpack(Path(zip_file).read_bytes() if zip_file else fetch(URL), fetch(GPL_URL), dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", help="the pinned zip, downloaded earlier")
    args = parser.parse_args()
    if installed():
        print("FFmpeg พร้อมแล้ว", DEST)
        return 0
    try:
        print("ใส่ FFmpeg แล้ว", download(zip_file=args.zip))
    except (BundleError, OSError) as exc:
        print("ใส่ FFmpeg ไม่สำเร็จ ·", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
