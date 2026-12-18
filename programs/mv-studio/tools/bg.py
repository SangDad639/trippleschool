"""Run a long command in the background and check on it in short steps — for agent CLIs that cut long commands.

  py tools/bg.py start <name> -- <command ...>   start detached; log -> work/bg/<name>.log (relative to cwd)
  py tools/bg.py wait <name> [--timeout 240]     wait up to --timeout s; prints RUNNING|DONE|FAILED + log tail
  py tools/bg.py status <name>                   same as wait with no waiting
Run it from the job folder (projects/<id>) like every other job command. Exit code of the job is saved in
work/bg/<name>.exit when it finishes.
"""
import argparse
import os
import processutil as subprocess
import sys
import time
from pathlib import Path

BG = Path("work") / "bg"
TAIL = 15
POLL = 3


def paths(name):
    return BG / f"{name}.log", BG / f"{name}.exit"


def start(name, cmd):
    BG.mkdir(parents=True, exist_ok=True)
    log, exit_file = paths(name)
    exit_file.unlink(missing_ok=True)
    # a tiny runner records the exit code when the command ends
    runner = [sys.executable, "-c",
              "import subprocess,sys,os;"
              "r=subprocess.call(sys.argv[2:],stdout=open(sys.argv[1]+'.log','ab'),stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0);"
              "open(sys.argv[1]+'.exit','w').write(str(r))",
              str(BG / name), *cmd]
    flags = {}
    if os.name == "nt":
        flags["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        flags["start_new_session"] = True
    subprocess.Popen(runner, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
    print(f"STARTED {name} — check with: bg.py wait {name}", flush=True)


def report(name, timeout):
    log, exit_file = paths(name)
    deadline = time.time() + timeout
    while not exit_file.exists() and time.time() < deadline:
        time.sleep(POLL)
    tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-TAIL:] if log.exists() else []
    if exit_file.exists():
        code = exit_file.read_text().strip()
        print(f"{'DONE' if code == '0' else 'FAILED'} {name} (exit {code})")
    else:
        print(f"RUNNING {name} — run bg.py wait {name} again")
    print("\n".join(tail), flush=True)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("name"); s.add_argument("command", nargs=argparse.REMAINDER)
    w = sub.add_parser("wait"); w.add_argument("name"); w.add_argument("--timeout", type=float, default=240)
    t = sub.add_parser("status"); t.add_argument("name")
    a = ap.parse_args()
    if a.cmd == "start":
        cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
        if not cmd:
            sys.exit("usage: bg.py start <name> -- <command ...>")
        start(a.name, cmd)
    else:
        report(a.name, a.timeout if a.cmd == "wait" else 0)


if __name__ == "__main__":
    main()
