#!/bin/bash
# MV Studio installer for macOS — double-click (first time: right-click > Open), or run: bash install.command
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  python3 install.py
else
  echo "ไม่พบ Python 3 — ติดตั้งจาก https://www.python.org/downloads/macos/ แล้วดับเบิลคลิก install.command ใหม่"
fi
echo
read -r -p "กด Enter เพื่อปิดหน้าต่างนี้" _
