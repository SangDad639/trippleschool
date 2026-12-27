"""Update Shopee Affiliate Auto in place, from the ⟳ อัปเดต button (ported from Thaimart Affiliate Auto 0.1.5's updater.py).

1. start.py asks GET /api/programs/shopee-affiliate-auto/version with the signed-in desktop token
   -> {latest, url (presigned zip), sha256, notes}. Only a paid account gets an answer.
2. Newer than VERSION and the customer agrees: start.py downloads it, checks sha256 and unpacks it into
   build/staging (zip entries "shopee-affiliate-auto/...", every name checked; data/, .venv, python/ and build/
   are never shipped over, bin/ime only by a file the release lists by hash). The staged VERSION must equal
   the announced one. Nothing live changes yet.
3. start.py starts `updater.py --apply <version> --pid <its pid> -- <its own arguments>` outside its
   window and exits. This helper waits for that process to end, pip installs the staged requirements
   only when they changed, then moves the files in, VERSION last, and opens start.py again in a new
   window with the same arguments. It holds the data folder's lock (data/app.lock, like start.py)
   the whole time, so the program cannot be opened half-updated. A failure before the move leaves the
   installed version as it was; one during the move puts every replaced file back from build/backup.
   When the computer goes off during the move, build/update.incomplete is still there: the launcher then runs
   `updater.py --recover`, which puts them back before anything else is started.
   The result goes to build/update-result.json, which the page shows after it reloads.

Customer data (data/, the Chrome profiles in it) is never touched. A development checkout (dev.py
beside this file) never updates itself; neither does SHOPEE_AUTO_NO_UPDATE=1.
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
API = (os.getenv("SHOPEE_AUTO_API", "https://be-production-0eef4.up.railway.app").rstrip("/")
       + "/api/programs/shopee-affiliate-auto/version")
PREFIX = "shopee-affiliate-auto/"
# Compared lower-case (NTFS): what belongs to this computer, not to a release.
KEEP = {".venv", ".deps", "python", "build", "data", "dev-data", ".test-data", "install.log", "__pycache__"}
KEEP_INSIDE = (("bin", "ime"),)  # the typing helper: only a release that lists its hash replaces it, see vouched()
RELEASE_LIST = "build.json"  # tools/package.py writes {"files": {path: sha256}} into it
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ShopeeAffiliateAuto_is1"  # made by the installer
# cmd.exe reads a running .cmd lazily: a new one waits beside it and is swapped in at the next open.
CMDS = ("เปิด Shopee Affiliate Auto.cmd",)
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
INCOMPLETE = "update.incomplete"  # in build/ while files are being moved: what recover() needs to undo it
IMPORTS = "import httpx, PIL.Image, playwright.sync_api"  # install.ps1 checks the same
PIP_STAMP = Path(".venv") / "requirements.installed"  # the launcher compares it with requirements.txt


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
    return os.getenv("SHOPEE_AUTO_NO_UPDATE") != "1" and not (HERE / "dev.py").exists()


class _StayThere(urllib.request.HTTPRedirectHandler):
    """The sign-in goes to Triple School and nowhere else: an answer that sends us on is not followed."""
    def redirect_request(self, *args):
        return None


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise urllib.error.URLError("not https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request, timeout, redirects):
    return urllib.request.build_opener(redirects).open(request, timeout=timeout)


def check(token, device, current, api=API):
    """Release info, or None when this account gets no update (not bought / none published)."""
    if not api.startswith("https://"):
        raise UpdateError("ที่อยู่ตรวจรุ่นใหม่ต้องเป็น https")
    req = urllib.request.Request(api, headers={
        "Authorization": "Bearer " + token, "X-App-Version": current,
        "X-App-Platform": "win-x64", "X-Device-Id": device})
    try:
        with _open(req, CHECK_TIMEOUT, _StayThere) as r:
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
        with _open(url, DOWNLOAD_TIMEOUT, _HttpsOnly) as r, open(target, "wb") as out:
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


def stays(rel):
    """True for a path an update must leave alone, whatever the zip holds."""
    return rel.parts[0].lower() in KEEP or replaceable(rel)


def replaceable(rel):
    """True for a path that stays unless the release vouches for its new file."""
    parts = tuple(p.lower() for p in rel.parts)
    return any(parts[:len(kept)] == kept for kept in KEEP_INSIDE)


def vouched(rel, data, listed):
    """The release lists exactly this file, by hash. phones/ime.py pins the same one before using it."""
    return replaceable(rel) and listed.get(rel.as_posix()) == hashlib.sha256(data).hexdigest()


def listed_hashes(z):
    """{path: sha256} the release wrote about itself; {} when it has none that can be read."""
    try:
        files = json.loads(z.read(PREFIX + RELEASE_LIST))["files"]
        return files if isinstance(files, dict) else {}
    except (KeyError, ValueError, TypeError):
        return {}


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
            listed = listed_hashes(z)
            for m, rel in files:
                data = z.read(m)
                if stays(rel) and not vouched(rel, data, listed):
                    continue
                target = staging / Path(*rel.parts)
                if not target.resolve().is_relative_to(staging.resolve()):
                    raise UpdateError("ไฟล์รุ่นใหม่ผิดรูปแบบ")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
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


def packages_work(python=sys.executable):
    try:
        return subprocess.run([python, "-c", IMPORTS], cwd=HERE, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def update_packages(requirements, dest, python, pip):
    """Run pip. While it works, and when it left something broken, the launcher's note is blank, so the next open
    repairs the packages with install.ps1."""
    stamp = dest / PIP_STAMP
    before = stamp.read_bytes() if stamp.is_file() else None
    if before is not None:
        stamp.write_bytes(b"")
    try:
        pip(requirements, python)
    except UpdateError:
        if before is not None and packages_work(python):
            stamp.write_bytes(before)
        raise


def remember_requirements(dest):
    """Tell the launcher these packages are in, or it would run the installer again at the next open."""
    try:
        if (dest / ".venv").is_dir():
            shutil.copyfile(dest / "requirements.txt", dest / PIP_STAMP)
    except OSError:
        pass  # the launcher then only installs once more


def remember_version(dest, version, key=UNINSTALL_KEY):
    """Windows' list of installed programs shows the new version. Only the entry of this very folder is changed."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as entry:
            place = winreg.QueryValueEx(entry, "InstallLocation")[0]
            if not Path(place).exists() or not os.path.samefile(place, dest):
                return False
            winreg.SetValueEx(entry, "DisplayVersion", 0, winreg.REG_SZ, version)
            return True
    except OSError:  # a copy unpacked from the zip has no entry
        return False


def replace(src, target, tries=REPLACE_TRIES, sleep=time.sleep):
    for attempt in range(tries):
        try:
            return os.replace(src, target)
        except PermissionError:
            if attempt == tries - 1:
                raise
            sleep(0.5)


def same_file(a, b):
    return b.is_file() and a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()


def fresh_backup(build):
    """An empty backup folder. An adb.exe still running from an old backup cannot be deleted, so step past it."""
    for n in range(100):
        folder = build / ("backup" + (f"-{n}" if n else ""))
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return folder
    raise UpdateError("ล้างไฟล์สำรองของการอัปเดตก่อนหน้าไม่ได้ เปิดเครื่องใหม่แล้วลองอีกครั้ง")


def swap_plan(staging, dest):
    """[(staged file, where it goes)], VERSION last. A file that is already the same stays where it is
    (bin/adb may be running). A launcher .cmd waits beside itself as .cmd.next (see CMDS)."""
    plan = []
    for src in sorted((p for p in staging.rglob("*") if p.is_file()), key=lambda p: p.name == "VERSION"):
        rel = src.relative_to(staging)
        target = dest / rel
        if rel.name != "VERSION" and same_file(src, target):
            continue
        plan.append((src, target.with_name(target.name + ".next") if rel.as_posix() in CMDS else target))
    return plan


def begin(dest, backup, plan):
    """Write down, safely on the disk, how to undo the move that starts now."""
    note = {"backup": backup.name, "new": [t.relative_to(dest).as_posix() for _, t in plan if not t.exists()]}
    mark = dest / "build" / INCOMPLETE
    mark.parent.mkdir(parents=True, exist_ok=True)
    temp = mark.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(note, f)
        f.flush()
        os.fsync(f.fileno())
    replace(temp, mark)
    return mark


def recover(dest=HERE):
    """Undo a move that did not finish: the files it replaced come back, the ones it added go.
    True when the folder holds one whole version. When it cannot, the note and the backup stay for the next try."""
    mark = dest / "build" / INCOMPLETE
    if not mark.exists():
        return True
    try:
        note = json.loads(mark.read_text(encoding="utf-8"))
        backup = dest / "build" / note["backup"]
        for rel in note["new"]:
            (dest / rel).unlink(missing_ok=True)
        for saved in [p for p in backup.rglob("*") if p.is_file()]:
            replace(saved, dest / saved.relative_to(backup))
        mark.unlink()
    except (OSError, ValueError, KeyError, TypeError) as e:
        log(f"recover failed: {e!r}")
        return False
    shutil.rmtree(backup, ignore_errors=True)
    return True


def swap(staging, dest):
    """Move every staged file into dest. Each file it replaces is first moved to build/backup; on any failure
    they all go back, so the installed version still opens."""
    if not recover(dest):  # the backup of an earlier move is the only whole version: never clear it
        raise UpdateError("การอัปเดตครั้งก่อนค้างอยู่ เปิดไฟล์ติดตั้งแล้วติดตั้งทับ")
    backup, plan = fresh_backup(dest / "build"), swap_plan(staging, dest)
    mark = begin(dest, backup, plan)
    try:
        for src, target in plan:
            if target.exists():
                saved = backup / target.relative_to(dest)
                saved.parent.mkdir(parents=True, exist_ok=True)
                replace(target, saved)
            target.parent.mkdir(parents=True, exist_ok=True)
            replace(src, target)
        mark.unlink()
    except BaseException:
        recover(dest)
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


def lock_data(folder, wait=None, sleep=time.sleep):
    """Take start.py's own lock on the data folder (see storage.lock_folder; copied, not imported).
    Returns the handle, or None when a copy of the program holds it (opened again meanwhile)."""
    import msvcrt
    Path(folder).mkdir(parents=True, exist_ok=True)
    for _ in range(int((LOCK_WAIT_S if wait is None else wait) * 2) + 1):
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
            installed = requirements_changed(staging, dest)
            if installed:
                update_packages(staging / "requirements.txt", dest, python, pip)
            swap(staging, dest)
            settle_cmds(dest)
            if installed:
                remember_requirements(dest)
            remember_version(dest, version)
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


def recover_now():
    """--recover, from the launcher. The console is the customer's, so the answer is in Thai there."""
    handle = lock_data(HERE / "data", wait=0)
    if handle is None:
        print("กำลังอัปเดตอยู่ รอสักครู่แล้วเปิดใหม่", file=sys.stderr)
        return 1
    try:
        whole = recover(HERE)
        (BUILD / "update.lock").unlink(missing_ok=True)     # nobody else is updating: this lock is held
    finally:
        os.close(handle)
    if whole:
        write_result(False, current_version(), "การอัปเดตครั้งก่อนหยุดกลางทาง จึงกลับมาใช้รุ่นเดิม ข้อมูลอยู่ครบ กดอัปเดตอีกครั้งได้เลย")
        return 0
    print("การอัปเดตครั้งก่อนหยุดกลางทางและแก้เองไม่ได้ เปิดไฟล์ติดตั้งแล้วติดตั้งทับ ข้อมูลของคุณอยู่ครบ", file=sys.stderr)
    return 1


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv) == ["--recover"]:
        return recover_now()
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
        whole = recover(HERE)
        write_result(False, before, f"อัปเดตไม่สำเร็จ ({e}) " + (
            "ใช้รุ่นเดิมต่อ" if whole else "ไฟล์โปรแกรมไม่ครบ ปิดโปรแกรม เปิดไฟล์ติดตั้งแล้วติดตั้งทับ ข้อมูลอยู่ครบ"))
        log(f"update to {args.apply} failed: {e!r}")
    finally:
        os.close(handle)  # released just before the program takes it again
    env = {**os.environ, "SHOPEE_AUTO_REOPEN": "1"}  # the page is already open: start.py opens no new tab
    start_detached([sys.executable, str(HERE / "start.py"), *start_args], HERE, new_console=True, env=env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
