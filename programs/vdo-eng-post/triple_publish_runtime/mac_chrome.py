"""Starting Chrome on macOS the way the Mac starts apps: through LaunchServices (``open``).

Every Chrome the app drives (sign-in, publish, mint, Shopee, Meta, grok …) used to be exec'd
straight from the app's own process. On a customer's Mac (2026-11-26) each of those Chromes died
the instant it started — "Google Chrome quit unexpectedly", no window ever — while the very same
Chrome opened by the customer ran fine, and the sign-in fell back to the extension's capture (a
"google_labs account" row with no e-mail, at once ``expired``). The flags are the ones Windows
runs every day and none of them is Mac-specific; what differs is the parent. A Chrome exec'd by
the app is the app's child: it inherits the app's environment, the architecture the app runs as
(an Intel build under Rosetta starts Chrome under Rosetta too) and the app as its "responsible"
process for macOS's checks — all of it from a build that is ad-hoc signed and not notarized.
``open -n -a <Chrome.app> --args …`` hands the start to LaunchServices instead, so Chrome starts
exactly as a double-click starts it, with our flags.

LaunchServices does not hand back a child, so :class:`MacChrome` stands in for the
``subprocess.Popen`` the callers keep: it finds the browser's pid in the profile's
``SingletonLock`` (Chrome links ``<host>-<pid>`` there as it starts, the lock ``chrome_holds_profile``
already reads) and answers ``poll``/``wait``/``terminate``/``kill`` from it. ``kill_tree`` (what
``cdp_login._kill_tree`` uses) ends the browser and anything still running on its profile.

What LaunchServices does not carry: ``env=`` (Chrome gets the session's own environment, which is
what the callers that pass one want anyway: no PyInstaller variables) and the Popen stdio/session
options. A start ``open`` refuses returns None, and the caller starts Chrome the old way.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

log = logging.getLogger("triple_bot.chrome")

# A Chrome that has not linked its SingletonLock by then never started (it crashed, or handed its
# command line to a Chrome already running on the profile and left). Chrome links it within the
# first second of its start, and this must stay well under every caller's debug-port wait
# (cdp_login LAUNCH_TIMEOUT_S, 15 s): a Chrome dead at launch has to read dead by then, or the
# sign-in calls it "debug port blocked" and stops instead of trying again.
START_GRACE_S = 8.0
# How long open_chrome waits for the pid before it hands the Chrome back, so `.pid` is known from
# the first look (LIVE Manager's window identity is (pid, port): a None that turns into a pid a
# moment later reads as another window and stops the comment reader).
LAUNCH_PID_WAIT_S = 5.0
# How long a terminate/kill waits for the pid of a Chrome that is still starting.
PID_WAIT_S = 3.0
# After SIGTERM, how long the browser gets before SIGKILL.
KILL_WAIT_S = 5.0
OPEN_TIMEOUT_S = 20.0
POLL_S = 0.1
_LOCK = "SingletonLock"
# POSIX's 9; Windows' signal module has no SIGKILL, and these tests run there too.
_SIGKILL = getattr(signal, "SIGKILL", 9)
# MacChrome.returncode of a Chrome whose lock never showed (any death we see is reported as 0).
_NEVER_STARTED = 1
# The flags of a Chrome nobody should see: started in the background (``open -g``), never in front.
_OFF_SCREEN = "--window-position=-32000,-32000"


def chrome_app_bundle(exe: str) -> Path | None:
    """The ``.app`` that holds Chrome's executable (``…/Google Chrome.app/Contents/MacOS/Google
    Chrome`` → ``…/Google Chrome.app``), or None when ``exe`` is not inside a bundle."""
    p = PurePosixPath(exe)
    if len(p.parts) >= 4 and p.parent.name == "MacOS" and p.parent.parent.name == "Contents":
        app = p.parent.parent.parent
        if app.name.endswith(".app"):
            return Path(str(app))
    return None


# Module level, not inside the reader: test_chrome_clean_exit counts every function holding this
# string as a Chrome LAUNCH (one that must mark its profile), and reading the flag starts nothing.
_USER_DATA_DIR_FLAG = "--user-data-dir="


def user_data_dir_of(args: Sequence[str]) -> Path | None:
    for a in args:
        if a.startswith(_USER_DATA_DIR_FLAG):
            value = a[len(_USER_DATA_DIR_FLAG):]
            return Path(value) if value else None
    return None


def wants_background(args: Sequence[str]) -> bool:
    """A headless or off-screen Chrome must not take the front (``open -g``)."""
    return any(a.startswith("--headless") or a == _OFF_SCREEN for a in args)


def _lock_target(user_data_dir: Path) -> str | None:
    try:
        return os.readlink(user_data_dir / _LOCK)
    except OSError:
        return None


def _pid_from(target: str | None) -> int | None:
    """``"<host>-<pid>"`` → pid. Never 0 or 1: a pid that low would signal a process group or
    init, never a Chrome."""
    if not target or "-" not in target:
        return None
    try:
        pid = int(target.rsplit("-", 1)[1])
    except ValueError:
        return None
    return pid if pid > 1 else None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    except OSError:
        return False
    return True


def ere_escape(text: str) -> str:
    """``text`` as a literal POSIX extended regular expression (what ``pkill -f`` takes)."""
    return "".join("\\" + c if c in ".[]()*+?{}|^$\\" else c for c in text)


def _profile_pattern(user_data_dir: Path) -> str:
    """The ``pkill -f`` pattern of a Chrome on ``user_data_dir``. Only a command line that carries
    ``user-data-dir=<that path>`` matches (the customer's own Chrome runs on Google's folder, and a
    tool merely handed a file inside the profile carries no such flag), and the path must end
    there, so a profile never takes down another whose name it begins (``login-ab`` /
    ``login-abc``). No leading dash: pkill would read the pattern as an option."""
    return "user-data-dir=" + ere_escape(str(user_data_dir)) + "( |$)"


def _pkill(user_data_dir: Path, sig: str, run: Callable = subprocess.run) -> bool:
    try:
        run(["pkill", sig, "-f", _profile_pattern(user_data_dir)], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=8)
    except (OSError, subprocess.SubprocessError) as e:
        log.debug("pkill %s on %s failed: %s", sig, user_data_dir, e)
        return False
    return True


def _reap_profile(user_data_dir: Path, run: Callable = subprocess.run) -> None:
    """End any Chrome still running on ``user_data_dir``: helpers of a killed browser, or a browser
    that started after we stopped waiting for it."""
    for sig in ("-TERM", "-KILL"):
        if not _pkill(user_data_dir, sig, run):
            return
        time.sleep(0.3)


def _signal_profile(user_data_dir: Path, sig: int) -> None:
    """``sig`` to the Chrome on ``user_data_dir`` whose pid is not known yet. Never waits."""
    _pkill(user_data_dir, f"-{int(sig)}")


class MacChrome:
    """The ``subprocess.Popen`` surface the callers use, for a Chrome LaunchServices started."""

    def __init__(
        self, args: Sequence[str], user_data_dir: Path, stale_lock: str | None, *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.args = list(args)
        self.user_data_dir = Path(user_data_dir)
        self.returncode: int | None = None
        self._stale = stale_lock
        self._clock = clock
        self._started = clock()
        self._pid: int | None = None
        self._target: str | None = None  # the lock OUR browser linked

    def __repr__(self) -> str:
        return f"<MacChrome pid={self._pid} profile={self.user_data_dir.name!r}>"

    def _find_pid(self) -> int | None:
        """The browser's pid, once it linked a NEW lock (the one before the start was a dead
        Chrome's, or a live one ours handed its command line to)."""
        if self._pid is None:
            target = _lock_target(self.user_data_dir)
            if target is not None and target != self._stale:
                self._pid = _pid_from(target)
                if self._pid is not None:
                    self._target = target
        return self._pid

    def _resolve(self, wait_s: float) -> int | None:
        deadline = self._clock() + wait_s
        while True:
            pid = self._find_pid()
            if pid is not None or self.returncode is not None or self._clock() >= deadline:
                return pid
            time.sleep(POLL_S)

    @property
    def pid(self) -> int | None:
        """Never waits (open_chrome already did): ``.pid`` is read on the event loop."""
        return self._find_pid()

    def poll(self) -> int | None:
        pid = self._find_pid()
        if self.returncode is not None:
            # "Never started" is the one verdict a late lock overturns: a cold start slower than
            # START_GRACE_S, or a hand-off that resolved late, is a Chrome of ours after all.
            if not (self.returncode == _NEVER_STARTED and pid is not None and _alive(pid)):
                return self.returncode
            self.returncode = None
        if pid is None:
            if self._clock() - self._started < START_GRACE_S:
                return None  # still starting
            self.returncode = _NEVER_STARTED
        elif not _alive(pid):
            self.returncode = 0
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        deadline = None if timeout is None else self._clock() + timeout
        while True:
            code = self.poll()
            if code is not None:
                return code
            if deadline is not None and self._clock() >= deadline:
                raise subprocess.TimeoutExpired(self.args, timeout)
            time.sleep(POLL_S)

    def send_signal(self, sig: int) -> None:
        """Never waits (callers stop a Chrome from the event loop too): a Chrome still starting,
        its pid not linked yet, gets the signal by its profile instead."""
        if self.poll() is not None:
            return
        pid = self._find_pid()
        if pid is None:
            _signal_profile(self.user_data_dir, sig)
            return
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass

    def terminate(self) -> None:
        self.send_signal(signal.SIGTERM)

    def kill(self) -> None:
        self.send_signal(_SIGKILL)

    def kill_tree(self) -> None:
        """End the browser (SIGTERM, then SIGKILL past KILL_WAIT_S) and everything left on its
        profile — the macOS twin of ``taskkill /T /F``. Never waits out START_GRACE_S.

        The profile is swept only while no NEWER Chrome holds it: a kill_tree that comes late,
        after the profile was started again, must not take that next Chrome down with it. That
        needs our own lock to tell the two apart; for a Chrome whose lock never showed, whatever
        runs on the profile is taken for ours, late (every caller ends a launch before it starts
        the next one on the same profile)."""
        pid = self._find_pid() or self._resolve(PID_WAIT_S)
        if pid is not None and _alive(pid):
            try:
                os.kill(pid, signal.SIGTERM)
                deadline = self._clock() + KILL_WAIT_S
                while _alive(pid) and self._clock() < deadline:
                    time.sleep(POLL_S)
                if _alive(pid):
                    os.kill(pid, _SIGKILL)
            except ProcessLookupError:
                pass
        if not self._taken_over():
            _reap_profile(self.user_data_dir)
        if self.returncode is None:
            self.returncode = 0 if pid is not None else _NEVER_STARTED

    def _taken_over(self) -> bool:
        """True when another live Chrome (not ours, not the stale one) now holds the profile."""
        if self._target is None:
            return False  # ours never showed up: whatever starts now on it is ours, late
        now = _lock_target(self.user_data_dir)
        if now is None or now in (self._target, self._stale):
            return False
        other = _pid_from(now)
        return other is not None and _alive(other)


def open_chrome(args: Sequence[str], *, run: Callable = subprocess.run) -> MacChrome | None:
    """Start ``args`` (Chrome's executable, then its flags) through LaunchServices. None when this
    is not a Chrome in a ``.app`` with its own ``--user-data-dir`` (the pid could not be found),
    or when ``open`` refused: the caller then starts it directly, as before."""
    if not args:
        return None
    bundle = chrome_app_bundle(args[0])
    profile = user_data_dir_of(args)
    if bundle is None or profile is None:
        return None
    stale = _lock_target(profile)
    cmd = ["open", "-n", *(["-g"] if wants_background(args) else []), "-a", str(bundle),
           "--args", *args[1:]]
    try:
        done = run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=OPEN_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("open could not start Chrome (%s) — starting it directly", e)
        return None
    if done.returncode != 0:
        log.warning("open refused to start Chrome (exit %s) — starting it directly",
                    done.returncode)
        return None
    proc = MacChrome(args, profile, stale)
    pid = proc._resolve(LAUNCH_PID_WAIT_S)  # the caller runs this on a worker thread
    log.info("started Chrome through LaunchServices on %s (pid %s)", profile.name, pid)
    return proc
