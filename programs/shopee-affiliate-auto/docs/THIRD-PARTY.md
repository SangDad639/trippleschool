# โปรแกรมของผู้อื่นที่มากับ Shopee Affiliate Auto

Shopee Affiliate Auto ใช้โปรแกรมและไฟล์ของผู้สร้างรายอื่นตามสิทธิ์ที่แต่ละรายให้ไว้ เอกสารสิทธิ์ฉบับเต็มอยู่ข้างไฟล์นั้นในโฟลเดอร์โปรแกรม

Checked against the makers' own pages on 26 December 2026.

## Shipped inside the package

### FFmpeg (`bin/ffmpeg/`)

This software uses code of [FFmpeg](https://ffmpeg.org) licensed under the LGPL version 3 or later.

| | |
|---|---|
| Version | n9.1-7-gb19b76de55, `win64-lgpl-shared` build by BtbN, unmodified |
| Binary | https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-shared-9.1.zip |
| SHA-256 of the zip | `6a8af335105d39a89a4314b03d913e5e2d37a54301ba3c88e9d4a02b04fdced7` |
| Source | https://github.com/FFmpeg/FFmpeg/archive/b19b76de5528db185d0887a931957afbb16d3194.tar.gz |
| Build scripts and versions of the libraries inside the DLLs | https://github.com/BtbN/FFmpeg-Builds/tree/autobuild-2026-11-30-12-45 |
| Licence | LGPL-3.0-or-later (built with `--enable-version3`, without `--enable-gpl` and `--enable-nonfree`) |
| Texts beside the files | `LICENSE.LGPLv3.txt`, `COPYING.GPLv3.txt` (LGPL 3 refers to it), `SOURCE.txt` |
| Terms | https://ffmpeg.org/legal.html |

What the licence asks of a product that ships it, and how it is met:

- Say that FFmpeg is used and under which licence: this page and `bin/ffmpeg/SOURCE.txt`.
- Ship the licence texts: they are beside the files.
- Offer the exact source of the shipped binary: `SOURCE.txt` names the commit and the build scripts.
- Let people replace it: the program starts `ffmpeg.exe` and `ffprobe.exe` as separate programs with shared DLLs, so
  any compatible build may be put into `bin/ffmpeg/`. Nothing in our terms may forbid reverse engineering of FFmpeg.
- Do not claim FFmpeg as ours and do not use its name for our product. FFmpeg is a trademark of Fabrice Bellard.

The DLLs contain other libraries, each under its own licence (among them dav1d, libaom, SVT-AV1, libvpx, OpenH264,
Opus, Vorbis, LAME, libass, FreeType, HarfBuzz, fontconfig, libwebp, libjxl, zlib). `ffmpeg.exe -version` prints the
full list. H.264 and AAC may be covered by patents in some countries; a software licence does not grant those. H.264
clips are made with the encoder that is part of Windows (`h264_mf`).

### Android Debug Bridge (`bin/adb/`)

| | |
|---|---|
| Files | `adb.exe`, `AdbWinApi.dll`, `AdbWinUsbApi.dll` from Android SDK Platform-Tools r37.0.1 for Windows, unmodified |
| Binary | https://dl.google.com/android/repository/platform-tools_r37.0.1-win.zip |
| SHA-256 of the zip | `45f4d63113e895ebde0c90f194099a4676b6ac653bd28d54314a9e022bbc1a99` |
| Licence | Apache License 2.0 for adb (https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/NOTICE); other parts as listed in the notice file |
| Text beside the files | `NOTICE.txt`, taken from the same zip |
| Terms of the download | https://developer.android.com/studio/terms |

The Android SDK terms do not allow the SDK itself to be redistributed, except as far as the licence of a third-party
part requires it (3.4), and say that open-source parts are governed by their own licence (3.5). Only the open-source
adb files above are shipped, with their notice, and not the SDK. Android is a trademark of Google LLC. This program is
not made or approved by Google.

### Thai typing helper (`bin/ime/tb-ime.apk`)

Written, built and signed by Triple School. It is installed on a phone only when the person presses the button for it.

### Fonts and icons (`assets/`)

- Kanit: SIL Open Font License 1.1, text in `assets/Kanit-OFL.txt`
- Lucide icons: ISC License, text in `assets/Lucide-LICENSE.txt`

### Installer

Made with [Inno Setup](https://jrsoftware.org/isinfo.php), copyright Jordan Russell and Martijn Laan. Its licence
(https://jrsoftware.org/files/is/license.txt) allows installers for commercial products.

## Downloaded from the makers during installation

These are not in the package. The installer fetches them to the customer's computer.

| What | From | Licence |
|---|---|---|
| Python 3.13.17, only when the computer has no suitable Python | https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.zip (checked by SHA-256) | PSF License |
| Playwright for Python | https://pypi.org/project/playwright/ | Apache-2.0 |
| HTTPX, HTTP Core, idna | https://pypi.org/project/httpx/ | BSD-3-Clause |
| Pillow | https://pypi.org/project/pillow/ | MIT-CMU |
| greenlet | https://pypi.org/project/greenlet/ | MIT and PSF-2.0 |
| h11, anyio | https://pypi.org/ | MIT |
| certifi | https://pypi.org/project/certifi/ | MPL-2.0 |
| typing_extensions | https://pypi.org/project/typing-extensions/ | PSF-2.0 |

Google Chrome and the Codex CLI are installed by the customer from Google and OpenAI under their own terms.
