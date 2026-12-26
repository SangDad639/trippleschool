"""Update Thaimart Affiliate Auto in place, from the ⟳ อัปเดต button (ported from Auto Motion Post's launch.py).

1. start.py asks GET /api/programs/affiliate-link-post/version with the signed-in desktop token
   -> {latest, url (presigned zip), sha256, notes}. Only a paid account gets an answer.
2. Newer than VERSION and the customer agrees: start.py downloads it, checks sha256 and unpacks it into
   build/staging (zip entries "affiliate-link-post/...", every name checked; data/, .venv and build/
   are never shipped over). The staged VERSION must equal the announced one. Nothing live changes yet.
3. start.py starts `updater.py --apply <version> --pid <its pid> -- <its own arguments>` outside its
   window and exits. This helper waits for that process to end, pip installs the staged requirements
   only when they changed, then moves the files in, VERSION last, and opens start.py again in a new
   window with the same arguments. It holds the data folder's lock (data/app.lock, like start.py)
   the whole time, so the program cannot be opened half-updated. A failure before the move leaves the
   installed version as it was; one during the move puts every replaced file back from build/backup.
   The result goes to build/update-result.json, which the page shows after it reloads.

Customer data (data/, the Chrome profiles it points to) is never touched. A source checkout (build.py
beside this file) never updates itself; neither does THAIMART_NO_UPDATE=1.
This file imports no program module: the files it replaces must not be loaded by it.
"""
import argparse
import ctypes as ct
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
API = (os.getenv("THAIMART_API", "https://be-production-0eef4.up.railway.app").rstrip("/")
       + "/api/programs/affiliate-link-post/version")
PREFIX = "affiliate-link-post/"
KEEP = {".venv", ".deps", "build", "data", "install.log", "__pycache__"}  # compared lower-case (NTFS)
# cmd.exe reads a running .cmd lazily: a new one waits beside it and is swapped in at the next open.
CMDS = ("เปิด Thaimart Affiliate Auto.cmd", "เปิด Affiliate Link Post.cmd")
REQUIRED = {"VERSION", "start.py", "updater.py"}
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
CHECK_TIMEOUT = 10
DOWNLOAD_TIMEOUT = 300
PIP_TIMEOUT = 900
SHA256_HEX = 64
EXIT_WAIT_S = 10 * 60  # the old program finishes closing (a step it was in) before files move
LOCK_WAIT_S = 10  # Windows frees data/app.lock a moment after the old process ends
REPLACE_TRIES = 6  # antivirus or an indexer can hold a file for a moment
LOCK_STALE_S = 60 * 60
BUILD = HERE / "build"
STAGING = BUILD / "staging"
RESULT = BUILD / "update-result.json"
LOG = BUILD / "update.log"


class UpdateError(Exception):
    pass


def version_tuple(text):
    try:
        return tuple(int(x) for x in str(text).strip().split("."))
    except ValueError:
        return ()


def is_newer(latest, current):
    return bool(version_tuple(latest)) and version_tuple(latest) > version_tuple(current)


def current_version(folder=HERE):
    return (Path(folder) / "VERSION").read_text(encoding="utf-8-sig").strip()


def updates_enabled():
    return os.getenv("THAIMART_NO_UPDATE") != "1" and not (HERE / "build.py").exists()


def check(token, device, current, api=API):
    """Release info, or None when this account gets no update (not bought / none published)."""
    if not api.startswith("https://"):
        raise UpdateError("ที่อยู่ตรวจรุ่นใหม่ต้องเป็น https")
    req = urllib.request.Request(api, headers={
        "Authorization": "Bearer " + token, "X-App-Version": current,
        "X-App-Platform": "win-x64", "X-Device-Id": device})
    try:
        with urllib.request.urlopen(req, timeout=CHECK_TIMEOUT) as r:
            info = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):  # not bought, or a server without this feed yet: no update
            return None
        raise UpdateError(f"Triple School ตอบรหัส {e.code}") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise UpdateError("ติดต่อ Triple School ไม่ได้") from None
    return info if isinstance(info, dict) and isinstance(info.get("latest"), str) and info["latest"] else None


def download(info, target):
    url, expected = info.get("url"), str(info.get("sha256") or "").lower()
    if not isinstance(url, str) or not url.startswith("https://"):
        raise UpdateError("ลิงก์รุ่นใหม่ไม่ถูกต้อง")
    if len(expected) != SHA256_HEX:
        raise UpdateError("รุ่นใหม่ไม่มีรหัสตรวจไฟล์")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT) as r, open(target, "wb") as out:
            for chunk in iter(lambda: r.read(1 << 20), b""):
                digest.update(chunk)
                out.write(chunk)
    except (urllib.error.URLError, OSError):
        target.unlink(missing_ok=True)
        raise UpdateError("ดาวน์โหลดรุ่นใหม่ไม่สำเร็จ") from None
    if digest.hexdigest() != expected:
        target.unlink(missing_ok=True)
        raise UpdateError("ไฟล์รุ่นใหม่เสียระหว่างดาวน์โหลด (sha256 ไม่ตรง)")


def safe_name(name):
    """A plain relative path: no backslash, drive or stream colon, empty/'.'/'..' part or device name."""
    parts = name.split("/")
    return ("\\" not in name and ":" not in name and not name.startswith("/")
            and all(p not in ("", ".", "..") and p.split(".")[0].upper() not in RESERVED
                    and not p.endswith((".", " ")) for p in parts))  # Windows drops those: "data." is data


def members(z):
    """(member, relative path) of every file under PREFIX; refuses anything that could land outside (zip-slip)."""
    out = []
    for m in z.infolist():
        if m.is_dir() or not m.filename.startswith(PREFIX):
            continue
        name = m.filename[len(PREFIX):]
        if not safe_name(name):
            raise UpdateError("ไฟล์รุ่นใหม่ผิดรูปแบบ")
        out.append((m, PurePosixPath(name)))
    if not REQUIRED <= {str(rel) for _, rel in out}:
        raise UpdateError("ไฟล์รุ่นใหม่ไม่ครบ")
    return out


def stage(zip_path, staging, latest):
    """Unpack the release into staging (never the live folder). Its VERSION must be the one announced."""
    shutil.rmtree(staging, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_path) as z:
            files = members(z)
            if z.testzip() is not None:
                raise UpdateError("ไฟล์รุ่นใหม่เสีย")
            for m, rel in files:
                if rel.parts[0].lower() in KEEP:
                    continue
                target = staging / Path(*rel.parts)
                if not target.resolve().is_relative_to(staging.resolve()):
                    raise UpdateError("ไฟล์รุ่นใหม่ผิดรูปแบบ")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(m))
    except zipfile.BadZipFile:
        raise UpdateError("ไฟล์รุ่นใหม่เสีย") from None
    if current_version(staging) != latest:
        raise UpdateError("รุ่นในไฟล์ไม่ตรงกับที่ประกาศ")


def prepare(info, build=BUILD):
    """Download and stage a release while the program still runs. Returns the staging folder."""
    zip_path, staging = build / "update.zip", build / "staging"
    try:
        download(info, zip_path)
        stage(zip_path, staging, info["latest"])
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        zip_path.unlink(missing_ok=True)
    return staging


def requirements_changed(staging, dest):
    new, old = staging / "requirements.txt", dest / "requirements.txt"
    try:
        return not new.is_file() or not old.is_file() or new.read_bytes() != old.read_bytes()
    except OSError:
        return True


def install_requirements(requirements, python=sys.executable):
    """New packages go in BEFORE the new code does: a failure here leaves the installed version untouched."""
    try:
        r = subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                            "-r", str(requirements)], cwd=HERE, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=PIP_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise UpdateError("ติดตั้งส่วนเสริมของรุ่นใหม่นานเกินไป") from None
    if r.returncode != 0:
        raise UpdateError("ติดตั้งส่วนเสริมของรุ่นใหม่ไม่สำเร็จ")


def replace(src, target, tries=REPLACE_TRIES, sleep=time.sleep):
    for attempt in range(tries):
        try:
            return os.replace(src, target)
        except PermissionError:
            if attempt == tries - 1:
                raise
            sleep(0.5)


def swap(staging, dest, backup=None):
    """Move every staged file into dest, VERSION last. Each file it replaces is first moved to
    build/backup; on any failure they all go back, so the installed version still opens.
    A launcher .cmd waits beside itself as .cmd.next (see CMDS)."""
    backup = backup or dest / "build" / "backup"
    shutil.rmtree(backup, ignore_errors=True)
    files = sorted((p for p in staging.rglob("*") if p.is_file()), key=lambda p: p.name == "VERSION")
    done = []  # (installed path, its previous copy in backup or None when it is new)
    try:
        for src in files:
            rel = src.relative_to(staging)
            target = dest / rel
            if rel.as_posix() in CMDS:
                target = target.with_name(target.name + ".next")
            saved = None
            if target.exists():
                saved = backup / target.relative_to(dest)
                saved.parent.mkdir(parents=True, exist_ok=True)
                replace(target, saved)
            done.append((target, saved))
            target.parent.mkdir(parents=True, exist_ok=True)
            replace(src, target)
    except BaseException:
        restored = True
        for target, saved in reversed(done):
            try:
                if saved:
                    replace(saved, target)
                else:
                    target.unlink(missing_ok=True)
            except OSError:
                restored = False
        if restored:  # otherwise build/backup is the only copy left: keep it
            shutil.rmtree(backup, ignore_errors=True)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def settle_cmds(dest):
    """The old window has closed by now: put a waiting launcher in place (the .cmd retries at its next open)."""
    for name in CMDS:
        nxt = dest / (name + ".next")
        if nxt.is_file():
            try:
                os.replace(nxt, dest / name)
            except OSError:
                pass


def process_alive(pid):
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    SYNCHRONIZE, STILL_ACTIVE = 0x00100000, 259
    k = ct.windll.kernel32
    handle = k.OpenProcess(SYNCHRONIZE | 0x1000, False, pid)  # | PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ct.c_ulong()
        return bool(k.GetExitCodeProcess(handle, ct.byref(code))) and code.value == STILL_ACTIVE
    finally:
        k.CloseHandle(handle)


def wait_for_exit(pid, seconds=EXIT_WAIT_S, sleep=time.sleep, alive=process_alive):
    for _ in range(int(seconds * 2)):
        if not alive(pid):
            return True
        sleep(0.5)
    return False


def data_folder(start_args):
    """The folder start.py is told to use (--data), else its default data/ beside it."""
    folder = HERE / "data"
    for i, arg in enumerate(start_args):
        if arg == "--data" and i + 1 < len(start_args):
            folder = Path(start_args[i + 1])
        elif arg.startswith("--data="):
            folder = Path(arg.split("=", 1)[1])
    return folder if folder.is_absolute() else HERE / folder


def lock_data(folder, wait=LOCK_WAIT_S, sleep=time.sleep):
    """Take start.py's own lock on the data folder (see folder_lock.py; copied, not imported).
    Returns the handle, or None when a copy of the program holds it (opened again meanwhile)."""
    import msvcrt
    Path(folder).mkdir(parents=True, exist_ok=True)
    for _ in range(int(wait * 2) + 1):
        handle = os.open(Path(folder) / "app.lock", os.O_RDWR | os.O_CREAT)
        try:
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
            return handle
        except OSError:
            os.close(handle)
            sleep(0.5)
    return None


class update_lock:
    """Two clicks (or two windows) must not swap the same folder at once."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if time.time() - self.path.stat().st_mtime > LOCK_STALE_S:
                self.path.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise UpdateError("มีการอัปเดตอีกตัวค้างอยู่") from None
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)
        return False


def write_result(ok, version, message="", result=RESULT):
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text(json.dumps({"ok": ok, "version": version, "message": message, "at": time.time()},
                                 ensure_ascii=False), encoding="utf-8")


def read_result(result=RESULT):
    """The last update's outcome, once: the page shows it after reloading, then it is gone."""
    try:
        data = json.loads(result.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    result.unlink(missing_ok=True)
    return data if isinstance(data, dict) else None


def apply(version, dest=HERE, staging=STAGING, python=sys.executable, pip=install_requirements):
    """Put a staged release in place. The old program has already exited."""
    with update_lock(dest / "build" / "update.lock"):
        try:
            if not staging.is_dir() or current_version(staging) != version:
                raise UpdateError("ไม่พบไฟล์รุ่นใหม่ที่เตรียมไว้")
            if requirements_changed(staging, dest):
                pip(staging / "requirements.txt", python)
            swap(staging, dest)
            settle_cmds(dest)
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def start_detached(args, cwd, new_console=False, env=None):
    """A process that outlives the one starting it (the old program's window closes right after)."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | (
            subprocess.CREATE_NEW_CONSOLE if new_console else subprocess.DETACHED_PROCESS)
    opts = dict(cwd=str(cwd), env=env)
    if not new_console:  # a new console gets no std handles at all, so its own window shows the output
        opts.update(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:  # a terminal or agent may run us inside a job that is closed with it
        return subprocess.Popen(args, creationflags=flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), **opts)
    except OSError:
        return subprocess.Popen(args, creationflags=flags, **opts)


def hand_over(version, start_args, pid=None):
    """Called by start.py once staging is ready: start this file as the helper, outside our window."""
    args = [sys.executable, str(HERE / "updater.py"), "--apply", version, "--pid", str(pid or os.getpid()),
            "--", *start_args]
    return start_detached(args, HERE)


def log(message):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + message + "\n")
    except OSError:
        pass


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("start_args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    start_args = [a for a in args.start_args if a != "--"]
    before = current_version()
    if not wait_for_exit(args.pid):  # still running: it keeps working as it is
        write_result(False, before, "โปรแกรมเดิมยังไม่ปิด จึงยังอัปเดตไม่ได้ ลองกดอัปเดตอีกครั้ง")
        log(f"old program {args.pid} did not exit")
        return 1
    handle = lock_data(data_folder(start_args))
    if handle is None:  # the customer opened it again meanwhile: leave that copy alone
        write_result(False, before, "ยังไม่ได้อัปเดต เพราะโปรแกรมถูกเปิดขึ้นมาก่อน กดอัปเดตอีกครั้งได้เลย")
        log("data folder in use: update skipped")
        return 1
    try:
        apply(args.apply)
        write_result(True, args.apply)
        log(f"updated {before} -> {args.apply}")
    except Exception as e:  # the installed version must always open again
        write_result(False, before, f"อัปเดตไม่สำเร็จ ({e}) ใช้รุ่นเดิมต่อ")
        log(f"update to {args.apply} failed: {e!r}")
    finally:
        os.close(handle)  # released just before the program takes it again
    env = {**os.environ, "THAIMART_REOPEN": "1"}  # the page is already open: start.py opens no new tab
    start_detached([sys.executable, str(HERE / "start.py"), *start_args], HERE, new_console=True, env=env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
