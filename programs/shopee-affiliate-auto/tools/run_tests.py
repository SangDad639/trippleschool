"""Run the offline tests in parallel, each unit in its own process. Development only, never sold.

    .venv\\Scripts\\python.exe tools\\run_tests.py                      everything, about a minute
    .venv\\Scripts\\python.exe tools\\run_tests.py test_engine test_ui_rows.StylePickerTests

Uses temporary folders and free ports only. Files that drive a browser are split by class and start first.
A unit that runs longer than ``--limit`` seconds counts as failed (a hung test never looks like a slow one).
"""
import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

APP = Path(__file__).resolve().parent.parent
SLOW = ("test_ui_rows", "test_ui_phones", "test_portal", "test_products", "test_render", "test_facebook_site", "test_youtube_site")
# One test each: their classes alone would take longer than everything else together.
LONG = ("test_portal.ScreenTests", "test_ui_phones.PhonePageTests")
WORKERS = max(2, min(8, (os.cpu_count() or 4) * 2 // 3))


def classes(path):
    """Test classes that define tests themselves (shared base classes are skipped), the long ones test by test."""
    tree, found = ast.parse(path.read_text("utf-8")), []
    for node in tree.body:
        tests = [f.name for f in getattr(node, "body", []) if isinstance(f, ast.FunctionDef) and f.name.startswith("test")]
        if isinstance(node, ast.ClassDef) and tests:
            long = f"{path.stem}.{node.name}" in LONG
            found += [f"{node.name}.{t}" for t in tests] if long else [node.name]
    return found


def units(app=APP, only=()):
    """What to run at the same time. A file named in ``only`` is split like in a full run; a class or test is not."""
    names = [n for n in sorted(p.stem for p in app.glob("test_*.py")) if not only or n in only]
    slow = [n for n in names if n in SLOW or n.startswith("test_ui_")]
    found = [f"{n}.{c}" for n in slow for c in classes(app / f"{n}.py")] + [n for n in names if n not in slow]
    found += [u for u in only if u not in names]
    return sorted(found, key=lambda u: not u.startswith(LONG))


def run(unit, limit, folder):
    started, log = time.monotonic(), folder / f"{unit}.log"
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    with open(log, "wb") as out:
        try:
            code = subprocess.run([sys.executable, "-m", "unittest", "-v", unit], cwd=APP, env=env, timeout=limit,
                                  stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    text = log.read_text("utf-8", errors="replace")
    ran = re.findall(r"^Ran (\d+) test", text, re.M)
    skipped = re.findall(r"skipped=(\d+)", text)
    return dict(unit=unit, code=code, tests=int(ran[-1]) if ran else 0, skipped=int(skipped[-1]) if skipped else 0,
                seconds=time.monotonic() - started, failed=re.findall(r"^(?:ERROR|FAIL): .*$", text, re.M), log=log)


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="ชุดทดสอบออฟไลน์")
    parser.add_argument("units", nargs="*")
    parser.add_argument("--limit", type=int, default=120)
    parser.add_argument("--logs", help="folder for the logs (default: a temporary one)")
    args = parser.parse_args(argv)
    folder = Path(args.logs or tempfile.mkdtemp(prefix="shopee-tests-"))
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with ThreadPoolExecutor(WORKERS) as pool:
        done = list(pool.map(lambda u: run(u, args.limit, folder), units(only=args.units)))
    bad = [d for d in done if d["code"] != 0 or not d["tests"]]
    for d in bad:
        print(f"FAIL {d['unit']} ({d['code']}) {d['seconds']:.0f}s · {d['log']}", *d["failed"], sep="\n  ")
    print(f"{sum(d['tests'] for d in done)} tests, {sum(d['skipped'] for d in done)} skipped, "
          f"{len(bad)} of {len(done)} units failed, {time.monotonic() - started:.0f}s · {folder}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
