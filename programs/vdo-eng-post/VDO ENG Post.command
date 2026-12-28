#!/bin/bash
# Open Auto Motion Post on a Mac. The first time it installs itself. In Terminal:  bash "VDO ENG Post.command"
# --no-browser: for an AI that shows the page in its own window (AGENTS.md).
cd "$(dirname "$0")" || exit 1

stop() {
  echo
  echo "เปิด Auto Motion Post ไม่สำเร็จ ดูข้อความด้านบน"
  if [ -t 0 ]; then read -r -t 120 -p "กด Enter เพื่อปิดหน้าต่างนี้ " _; fi
  exit "$1"
}

ready=2
updated=
if [ -x .venv/bin/python ]; then
  # Before the check, which loads the program: a release that cannot start must not keep the next one out.
  .venv/bin/python -X utf8 launch.py --update || stop $?
  updated=--no-update
  .venv/bin/python -X utf8 mac_setup.py --check
  ready=$?
fi
if [ "$ready" -eq 2 ]; then
  bash install.command || exit $?
elif [ "$ready" -ne 0 ]; then
  stop "$ready"
fi
.venv/bin/python -X utf8 launch.py --open ${updated:+"$updated"} "$@" || stop $?
echo "เปิดโปรแกรมแล้ว ปิดหน้าต่างนี้ได้"
