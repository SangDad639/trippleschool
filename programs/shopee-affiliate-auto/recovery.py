"""One Windows helper per running server. No startup registration and no queue access."""
from pathlib import Path
import os
import sys
import time

import updater

HERE = Path(__file__).resolve().parent
WATCHED = "SHOPEE_AUTO_WATCHED"
WINDOW = 15 * 60
DELAYS = (5, 15, 45)
CONTROL_EXIT = 0xC000013A  # closing the console, Ctrl+C or Ctrl+Break


def _wait_for_pid(pid):
    # A handle refers to this process even if Windows later reuses the PID.
    import _winapi
    handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE | 0x1000, False, pid)
    try:
        _winapi.WaitForSingleObject(handle, _winapi.INFINITE)
        return _winapi.GetExitCodeProcess(handle)
    finally:
        _winapi.CloseHandle(handle)


def arm(entry, arguments):
    """Run only after the server owns its port and storage lock."""
    if (os.environ.pop(WATCHED, "") == "1" or sys.platform != "win32"
            or entry not in ("start.py", "dev.py")):
        return
    import ctypes
    try:
        window = ctypes.windll.kernel32.GetConsoleWindow()
        visible = bool(window and ctypes.windll.user32.IsWindowVisible(window))
        updater.start_detached([sys.executable, str(HERE / "recovery.py"), str(os.getpid()),
                                str(int(visible)), entry, *arguments], HERE)
    except OSError as exc:
        updater.log(f"Recovery monitor unavailable: {type(exc).__name__}")


def watch(pid, visible, entry, arguments):
    if entry not in ("start.py", "dev.py"):
        raise ValueError("Unknown server")
    code = _wait_for_pid(pid)
    failures = []
    while (code & 0xFFFFFFFF) not in (0, CONTROL_EXIT):
        now = time.monotonic()
        failures = [stamp for stamp in failures if now - stamp < WINDOW]
        if len(failures) >= len(DELAYS):
            updater.log("Recovery stopped after three restarts in fifteen minutes")
            return
        delay = DELAYS[len(failures)]
        failures.append(now)
        updater.log(f"Server exited with code {code}, restarting in {delay}s")
        time.sleep(delay)
        # The updater owns the restart during a version change. A manual launch
        # in the meantime also wins through the existing single-instance lock.
        if (HERE / "build" / "update.lock").exists() or not (HERE / entry).is_file():
            return
        env = {**os.environ, WATCHED: "1", "SHOPEE_AUTO_REOPEN": "1"}
        try:
            child = updater.start_detached([sys.executable, str(HERE / entry), *arguments],
                                           HERE, new_console=visible, env=env)
        except OSError as exc:
            updater.log(f"Recovery failed to launch: {type(exc).__name__}")
            continue
        code = child.wait()


if __name__ == "__main__":
    watch(int(sys.argv[1]), sys.argv[2] == "1", sys.argv[3], sys.argv[4:])
