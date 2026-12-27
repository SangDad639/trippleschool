"""Taking a phone so that nobody else drives it at the same time — Triple Bot included.

Ported from Triple Bot ``triple_bot_app/phone_queue.py`` (``_try_lock``, ``_unlock``, ``_lane_file``,
``try_run`` / ``try_lane``) and ``triple_bot_app/config.py`` (``user_data_base``,
``_frozen_data_root``). Never imported from there: the names, the folder and the byte that is
locked are copied so that the two programs see each other's locks.

THE SAME FILES TRIPLE BOT USES, in the folder Triple Bot keeps them in:

* ``phone_jobs.run.lock`` — the machine's gate. Triple Bot holds it for the instant of a claim, and
  for longer while it needs every phone still (a Facebook post beside them, an adb restart). We take
  it only for our claim and let it go before driving the phone.
* ``phone_jobs.run.<serial>.lock`` — one phone's lane, held for the WHOLE time a post drives that
  handset. ``:`` in a network serial becomes ``~`` (``_lane_file``): Windows refuses ``:`` in a
  file name, and ``~`` is outside the serial alphabet, so two serials never share one file.

Both are OS locks — ``msvcrt.locking`` on byte 0 on Windows, ``flock`` elsewhere — that the kernel
releases when a process dies. A file that merely EXISTS means nothing: the files are never deleted,
by either program. A second handle on the same file is refused even inside one process, so two
worker threads of this program cannot share a phone either.

WHICH FOLDER. Triple Bot keeps them at ``user_data_base()``:

* ``TRIPLE_DATA_DIR`` when that is set (its override for both the installed and the dev build);
* installed: ``%LOCALAPPDATA%\\TripleBot`` (macOS: ``~/TripleBot`` when a legacy one exists, else
  ``~/Library/Application Support/TripleBot``; elsewhere ``~/TripleBot``);
* from source: the Triple-Bot repo root, found next to this repo or at ``SHOPEE_AUTO_TB_REPO``.

We cannot know which of those a running Triple Bot uses, so every one of them that exists is
locked, plus our own data folder (so the rule holds on a computer without Triple Bot too). A
Triple Bot folder that does not exist is never created: Triple Bot makes it when it first runs.
Only Triple Bot itself drives phones (Triple Drama's product has ``phone_enabled=False``).

We never read or write Triple Bot's ``phone_jobs.json``.
"""
import os
from pathlib import Path
import sys
import threading
import time

from .adb import SERIAL

APP = Path(__file__).resolve().parent.parent
STEM = "phone_jobs"
RUN_FILE = STEM + ".run.lock"
TB_DATA_NAME = "TripleBot"        # Triple Bot's ProductProfile.data_dir_name
POLL_S = 3.0
WAIT_S = 300.0

BUSY = "มือถือเครื่องนี้มีงานอื่นใช้อยู่ (อาจเป็น Triple Bot) จะรอให้ว่างแล้วทำต่อเอง"
GATE_SHUT = "Triple Bot กำลังใช้มือถือทุกเครื่องอยู่ชั่วคราว จะรอให้ว่างแล้วทำต่อเอง"


class PhoneBusy(RuntimeError):
    """The phone (or the machine's gate) stayed taken for the whole wait. Nothing was sent."""


def lane_file(serial):
    """``_lane_file`` from Triple Bot: the part of a lane's file name that names its phone."""
    return serial.replace(":", "~")


def lane_name(serial):
    return f"{STEM}.run.{lane_file(serial)}.lock"


def dev_repo(env=None):
    """The Triple-Bot source checkout beside this repo, or None."""
    env = os.environ if env is None else env
    given = (env.get("SHOPEE_AUTO_TB_REPO") or "").strip()
    if not given and len(APP.parents) < 3:      # installed right under a drive: there is nothing beside it
        return None
    repo = Path(given).expanduser() if given else APP.parents[2] / "Triple-Bot"
    return repo if (repo / "app" / "triple_bot_app").is_dir() else None


def installed_folder(env=None, platform=None, home=None):
    """``_frozen_data_root()`` of Triple Bot."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    home = Path(home) if home else Path.home()
    if platform == "darwin":
        legacy = home / TB_DATA_NAME
        return legacy if legacy.exists() else home / "Library" / "Application Support" / TB_DATA_NAME
    return Path(env.get("LOCALAPPDATA") or home) / TB_DATA_NAME


def triple_bot_folders(env=None, platform=None, home=None, repo=None):
    """Every folder a running Triple Bot may keep its phone locks in, that exists now."""
    env = os.environ if env is None else env
    found = []
    override = (env.get("TRIPLE_DATA_DIR") or "").strip()
    if override:
        found.append(Path(override).expanduser())
    found.append(installed_folder(env, platform, home))
    source = repo if repo is not None else dev_repo(env)
    if source:
        found.append(Path(source))
    return [f for f in found if f.is_dir()]


def _key(folder):
    return os.path.normcase(str(Path(folder).resolve()))


def try_lock(path):
    """An exclusive OS lock on ``path`` (created if absent, never deleted), or None when another
    handle holds it. Non-blocking, like Triple Bot's: the waiting is done by the caller."""
    try:
        fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o644)
    except OSError:
        return None
    try:
        if sys.platform == "win32":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def unlock(fd):
    try:
        if sys.platform == "win32":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass        # closing the handle releases it regardless
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def held(path):
    """Does somebody hold this lock right now? Only looks: takes nothing and creates nothing, so a program
    that is about to claim the phone never finds us in its way. (Windows refuses to read a locked byte,
    also inside the same process; elsewhere a shared lock is asked for and dropped at once.)"""
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return False
    try:
        if sys.platform == "win32":
            os.read(fd, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


class Lane:
    """One phone taken in every folder. Release it with ``release()`` or a ``with`` block."""

    def __init__(self, serial, fds):
        self.serial, self._fds = serial, list(fds)
        self._guard = threading.Lock()

    @property
    def held(self):
        return bool(self._fds)

    def release(self):
        with self._guard:
            fds, self._fds = self._fds, []
        for fd in fds:
            unlock(fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


class PhoneLocks:
    """``folders`` decides where the locks live; the default asks ``triple_bot_folders``."""

    def __init__(self, own_folder, folders=None, sleep=time.sleep, clock=time.monotonic):
        self.own = Path(own_folder)
        self._folders, self.sleep, self.clock = folders, sleep, clock

    def folders(self):
        """Every folder to lock in, each once, in one fixed order."""
        self.own.mkdir(parents=True, exist_ok=True)
        return self._places()

    def _places(self):
        listed = list(self._folders() if callable(self._folders) else
                      self._folders if self._folders is not None else triple_bot_folders())
        unique = {}
        for folder in [*listed, self.own]:
            unique.setdefault(_key(folder), Path(folder))
        return [unique[k] for k in sorted(unique)]

    def try_take(self, serial):
        """The lane of ``serial`` in every folder, or ``(None, why)``. The gate is held only while
        the lanes are taken, and every handle is let go on any way out but success."""
        if not SERIAL.match(serial or ""):
            raise ValueError("รหัสเครื่องไม่ถูกต้อง")
        folders = self.folders()
        gates, lanes = [], []
        try:
            for folder in folders:
                fd = try_lock(folder / RUN_FILE)
                if fd is None:
                    return None, GATE_SHUT
                gates.append(fd)
            for folder in folders:
                fd = try_lock(folder / lane_name(serial))
                if fd is None:
                    return None, BUSY
                lanes.append(fd)
            lane, lanes = Lane(serial, lanes), []
            return lane, ""
        finally:
            for fd in lanes:
                unlock(fd)
            for fd in gates:
                unlock(fd)

    def take(self, serial, wait=WAIT_S, cancelled=None):
        """Take the phone, waiting while someone else has it. Raises PhoneBusy when the wait ran out
        or ``cancelled()`` said stop."""
        deadline = self.clock() + max(0.0, wait)
        while True:
            lane, why = self.try_take(serial)
            if lane:
                return lane
            if self.clock() >= deadline or (cancelled and cancelled()):
                raise PhoneBusy(why)
            self.sleep(POLL_S)

    def free(self, serial):
        """Is nobody — this program included — driving ``serial`` right now? Only looks."""
        lane, _ = self.try_take(serial)
        if lane:
            lane.release()
            return True
        return False

    def in_use(self, serial):
        """Is a post driving ``serial`` right now, ours or Triple Bot's? Only looks (``held``)."""
        return any(held(folder / lane_name(serial)) for folder in self._places())

    def gate_held(self):
        """Is Triple Bot keeping every phone still at this moment (a Facebook post, an adb restart)?"""
        return any(held(folder / RUN_FILE) for folder in self._places())
