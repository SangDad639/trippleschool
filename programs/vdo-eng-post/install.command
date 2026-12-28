#!/bin/bash
# Install Auto Motion Post on a Mac. In Terminal:  bash install.command
# Add --start-at-login to open the service after signing in to this Mac.
# No password is needed: Python, FFmpeg and the packages go into this user's own folders.
# Written for the bash that macOS has (3.2).
cd "$(dirname "$0")" || exit 1
PATH="$PATH:/usr/bin:/bin:/usr/sbin:/sbin"

PYTHON_VERSION=3.13.18
PYTHON_RELEASE=20261215
PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_RELEASE"
SHA256_APPLE=d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8
SHA256_INTEL=f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0
TOOLS="$HOME/Library/Application Support/TripleSchool/tools"

stop() {
  echo
  echo "ติดตั้งไม่สำเร็จ: $1"
  # Keep the window of a double-click open. An AI has no keyboard to answer with.
  if [ -t 0 ]; then read -r -t 120 -p "กด Enter เพื่อปิดหน้าต่างนี้ " _; fi
  exit 1
}

if [ -n "$CODEX_SANDBOX" ]; then
  echo "This installer cannot run inside the AI's sandbox: it downloads Python and FFmpeg and writes to"
  echo "~/Library/Application Support. Ask the customer for permission, then run it again outside the sandbox."
  echo "ตัวติดตั้งต้องรันนอก sandbox ของ AI ให้ขออนุญาตผู้ใช้ก่อน แล้วรันคำสั่งเดิมอีกครั้ง"
  exit 3
fi
[ "$(uname -s)" = "Darwin" ] || stop "ไฟล์นี้ใช้กับ Mac เท่านั้น บน Windows ให้เปิด VDO ENG Post.cmd"
case "$(sw_vers -productVersion)" in
  "" | 10.* | 11.* | 12.* | 13.[0-4] | 13.[0-4].*)  # Node, inside Playwright, is made for 13.5 and later
    stop "ต้องใช้ macOS 13.5 (Ventura) ขึ้นไป อัปเดต macOS แล้วลองใหม่" ;;
esac

chip=x86_64
sha256=$SHA256_INTEL
# Ask the hardware: an app made for Intel chips is told x86_64 even on an Apple chip.
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ]; then
  chip=aarch64
  sha256=$SHA256_APPLE
fi

python="$TOOLS/python-$PYTHON_VERSION/bin/python3.13"
# Ask pip: it goes in last, so an environment whose making was cut short has none.
if ! .venv/bin/python -m pip --version 2>/dev/null | grep -q '(python 3\.13)'; then
  if ! "$python" -c 'pass' 2>/dev/null; then
    echo "กำลังดาวน์โหลด Python $PYTHON_VERSION"
    mkdir -p "$TOOLS" && work="$(mktemp -d "$TOOLS/download.XXXXXX")" || stop "สร้างโฟลเดอร์ใน Application Support ไม่ได้"
    trap 'rm -rf "$work"' EXIT
    curl -fL --retry 3 --progress-bar -o "$work/python.tar.gz" \
      "$PYTHON_URL/cpython-$PYTHON_VERSION%2B$PYTHON_RELEASE-$chip-apple-darwin-install_only_stripped.tar.gz" \
      || stop "ดาวน์โหลด Python ไม่ได้ ตรวจอินเทอร์เน็ตแล้วลองใหม่"
    [ "$(shasum -a 256 "$work/python.tar.gz" | cut -d' ' -f1)" = "$sha256" ] \
      || stop "ไฟล์ Python ที่ดาวน์โหลดมาไม่ตรงกับที่ตรวจไว้ ลองใหม่อีกครั้ง"
    tar -xzf "$work/python.tar.gz" -C "$work" || stop "แตกไฟล์ Python ไม่ได้"
    rm -rf "$TOOLS/python-$PYTHON_VERSION"
    mv "$work/python" "$TOOLS/python-$PYTHON_VERSION" || stop "วาง Python ไม่ได้"
  fi
  "$python" -m venv --clear .venv || stop "สร้างสภาพแวดล้อม Python ของโปรแกรมไม่ได้"
fi

.venv/bin/python -X utf8 mac_setup.py "$@" || stop "ดูข้อความด้านบน"
