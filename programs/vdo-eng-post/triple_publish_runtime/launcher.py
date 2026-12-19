"""Locate and launch Google Chrome (optionally with the unpacked extension)."""
from __future__ import annotations

import logging
import os
import plistlib
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from .chrome_clean_exit import HIDE_CRASH_RESTORE_BUBBLE, mark_exited_cleanly

log = logging.getLogger("triple_bot.launcher")

# The ids macOS knows Chrome by, stable first. An app keeps its id whatever its folder is called
# and wherever it was put, so this finds a Chrome the fixed paths below miss.
_MAC_CHROME_BUNDLE_IDS = (
    "com.google.Chrome",
    "com.google.Chrome.beta",
    "com.google.Chrome.dev",
    "com.google.Chrome.canary",
    "org.chromium.Chromium",
)

# Names to probe on $PATH first (Linux mostly; harmless on Windows/macOS where
# Chrome usually isn't on PATH and we fall through to the well-known locations).
_PATH_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chrome",
    "chrome.exe",
    "chromium",
    "chromium-browser",
)


def _chrome_candidates() -> list[str]:
    """Well-known Chrome install locations for the current OS (preferred first)."""
    if sys.platform == "win32":
        return [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ]
    if sys.platform == "darwin":
        home = Path.home()
        return [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            str(home / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            "/Applications/Google Chrome Beta.app/Contents/MacOS/Google Chrome Beta",
            "/Applications/Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
    return []  # Linux / other Unix → rely on $PATH below


def _chrome_from_registry() -> str | None:
    """Chrome's real install path from the Windows ``App Paths`` registry — the same source
    the shell's ``start chrome`` uses. Absolute and authoritative, so it is IMMUNE to a rogue
    ``chrome.exe`` sitting in the process's current directory (e.g. the user ran the app out of
    a Downloads folder that happens to contain a broken ``chrome.EXE``), which ``shutil.which``
    would otherwise return first. Launching that stray binary is the real-world cause of an
    app-spawned Chrome dying with SxS ``[WinError 14001]`` — its manifest is broken, so it
    fails before it ever starts. [[sxs-14001]]"""
    if sys.platform != "win32":
        return None
    import winreg

    sub = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
    for root, extra in (
        (winreg.HKEY_CURRENT_USER, 0),
        (winreg.HKEY_LOCAL_MACHINE, 0),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
    ):
        try:
            with winreg.OpenKey(root, sub, 0, winreg.KEY_READ | extra) as key:
                raw, _ = winreg.QueryValueEx(key, None)  # default value = full exe path
        except OSError:
            continue
        if raw:
            p = Path(os.path.expandvars(str(raw).strip().strip('"')))
            if p.is_file():
                return str(p.resolve())
    return None


def _mac_app_for_bundle_id(bundle_id: str) -> str | None:
    """The ``.app`` folder macOS has on record for ``bundle_id``, or ``None``.

    Asks LaunchServices, the same lookup ``open -b <id>`` makes, through AppKit. The Mac build
    already carries AppKit for its window (application.spec collects it); without it the fixed
    paths still apply."""
    try:
        from AppKit import NSWorkspace
    except Exception:  # noqa: BLE001 — no pyobjc here (Windows, a bare venv)
        return None
    try:
        url = NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(bundle_id)
        path = url.path() if url is not None else None
    except Exception as e:  # noqa: BLE001 — a failed lookup only means "not found here"
        log.debug("LaunchServices lookup for %s failed: %s", bundle_id, e)
        return None
    return str(path) if path else None


def _mac_bundle_executable(app: Path) -> str | None:
    """The program inside a macOS ``.app``, named by its Info.plist rather than by the folder,
    so a renamed copy such as "Google Chrome 2.app" still resolves."""
    try:
        with open(app / "Contents" / "Info.plist", "rb") as fh:
            name = plistlib.load(fh).get("CFBundleExecutable")
    except Exception:  # noqa: BLE001 — missing or unreadable plist: not a usable app
        return None
    if not isinstance(name, str) or not name:
        return None
    exe = app / "Contents" / "MacOS" / name
    return str(exe.resolve()) if exe.is_file() else None


def _chrome_from_launch_services() -> str | None:
    """Chrome wherever macOS has it, the Mac twin of :func:`_chrome_from_registry`.

    The fixed paths cover only /Applications and ~/Applications under Chrome's default name. A
    Mac customer whose Chrome was anywhere else got "หา Chrome ไม่เจอ" from every button that
    opens Chrome, while the extension was connected from that very Chrome (2026-11-09)."""
    if sys.platform != "darwin":
        return None
    for bundle_id in _MAC_CHROME_BUNDLE_IDS:
        app = _mac_app_for_bundle_id(bundle_id)
        exe = _mac_bundle_executable(Path(app)) if app else None
        if exe:
            return exe
    return None


def find_chrome() -> str | None:
    """Absolute path to a real Chrome/Chromium, or ``None``.

    Resolution order is deliberate: the App Paths registry, well-known ABSOLUTE install
    locations and macOS's own record come BEFORE any ``$PATH``/``which`` lookup, and a ``which``
    hit is accepted only if it is an absolute path OUTSIDE the current directory. Windows
    searches the CWD before ``$PATH``, so a stray ``chrome.EXE`` in the folder the app was
    launched from (a Downloads folder, say) would otherwise win and be launched in place of
    Chrome — and a broken one dies with SxS ``[WinError 14001]``. [[sxs-14001]]"""
    # 1. App Paths registry (Windows) — authoritative and absolute.
    reg = _chrome_from_registry()
    if reg:
        return reg
    # 2. Well-known absolute install locations.
    for candidate in _chrome_candidates():
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    # 3. macOS: wherever LaunchServices has Chrome. After the fixed paths, so a Mac that
    #    already finds Chrome keeps the same one.
    mac = _chrome_from_launch_services()
    if mac:
        return mac
    # 4. $PATH lookup LAST — never a relative / current-directory hit.
    try:
        cwd = Path.cwd().resolve()
    except OSError:
        cwd = None
    for name in _PATH_NAMES:
        found = shutil.which(name)
        if not found or not os.path.isabs(found):
            continue  # reject a cwd-relative ".\\chrome.EXE" (the 14001 trap)
        rp = Path(found).resolve()
        if rp.is_file() and rp.parent != cwd:
            return str(rp)
    return None


# Serialises the brief SetDllDirectory clear/restore window in spawn_clean_dll_dir so two
# concurrent launches can't leave the parent's DLL search dir cleared (process-global state).
_DLL_DIR_LOCK = threading.Lock()


def _frozen_meipass() -> str | None:
    """The PyInstaller one-file DLL directory when frozen on Windows, else ``None``.

    PyInstaller's one-file bootloader calls ``SetDllDirectoryW(sys._MEIPASS)`` so the frozen
    app can find its bundled DLLs — and Windows INHERITS that directory into child processes.
    Only meaningful on a frozen Windows build; dev runs and non-Windows return ``None``."""
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        return getattr(sys, "_MEIPASS", None)
    return None


def _set_dll_directory(path: str | None) -> None:
    """Win32 ``SetDllDirectoryW`` wrapper. ``None`` restores the DEFAULT DLL search order."""
    import ctypes

    ctypes.windll.kernel32.SetDllDirectoryW(path)


def spawn_clean_dll_dir(make_proc):
    """Run ``make_proc()`` (a ``subprocess.Popen`` factory) with the inherited PyInstaller
    DLL-search directory temporarily cleared, and return whatever it returns.

    Root cause this fixes — ``OSError [WinError 14001] The application has failed to start
    because its side-by-side configuration is incorrect``: PyInstaller's one-file bootloader
    calls ``SetDllDirectoryW(_MEIPASS)`` so the frozen app finds its OWN bundled DLLs, and that
    directory is INHERITED by every child process we spawn. A Chrome we launch then resolves a
    DLL out of ``_MEIPASS`` (our bundled, possibly UPX-compressed runtime) whose manifest/SxS
    identity doesn't match, and Windows fails to build Chrome's side-by-side activation context
    → 14001. A Chrome the USER launches never inherits this — which is exactly why a normal
    browser opens fine and Google Flow (driven through the extension's user-opened Chrome)
    works, while the app's own sign-in/publish Chrome fails. We clear the directory only for
    the instant of ``CreateProcess`` (the child snapshots the search order at creation), then
    restore ``_MEIPASS`` so OUR later bundled-DLL loads keep working. This is the workaround
    documented in PyInstaller's "Advanced Topics" guide. No-op in dev / off Windows."""
    meipass = _frozen_meipass()
    if not meipass:
        return make_proc()  # not a frozen Windows build: nothing was inherited, nothing to do
    with _DLL_DIR_LOCK:
        _set_dll_directory(None)  # restore the OS default search order for the child
        try:
            return make_proc()
        finally:
            _set_dll_directory(meipass)  # re-arm our own process's bundled-DLL search


async def aspawn_clean_dll_dir(make_proc):
    """``spawn_clean_dll_dir`` for an async caller, without silently disarming the guard.

    THE TRAP THIS EXISTS TO CLOSE. ``spawn_clean_dll_dir`` is synchronous and restores the DLL
    directory in a ``finally``. Handing it an async factory —
    ``spawn_clean_dll_dir(lambda: asyncio.create_subprocess_exec(...))`` — reads as correct and
    is not: ``create_subprocess_exec`` returns a COROUTINE immediately, no ``CreateProcess`` has
    happened, so the factory returns, the ``finally`` re-arms ``_MEIPASS``, and the real spawn
    happens later with the directory inherited again. The guard becomes a no-op that passes
    review. Every existing caller happens to pass a ``subprocess.Popen`` factory, so nothing
    has hit this yet — and ffmpeg, the one async console child in the repo, does not use the
    guard at all, which is why the combination has never been solved here.

    The fix is to keep clear → spawn → restore on ONE thread: run the whole synchronous window
    in a worker via ``to_thread``. ``_DLL_DIR_LOCK`` is a ``threading.Lock``, so it still
    serialises correctly against the sync callers on other threads.

    ``make_proc`` must therefore build a real ``subprocess.Popen`` (not a coroutine). Read and
    wait on it with ``asyncio.to_thread`` as well, so the event loop is never blocked.
    """
    import asyncio

    return await asyncio.to_thread(spawn_clean_dll_dir, make_proc)


def _on_mac() -> bool:
    return sys.platform == "darwin"


def popen_chrome(args: list[str], *, dll_guard: bool = True, **popen_kwargs):
    """Start a Chrome the app drives (``args``: its executable, then its flags).

    macOS: through LaunchServices, as a double-click starts it (see mac_chrome — a Chrome exec'd
    by the app died at once on a customer's Mac). It returns a ``mac_chrome.MacChrome``, which
    answers what callers ask of a Popen; ``popen_kwargs`` do not travel that way. A start
    LaunchServices refuses falls back to the direct start below.

    Everywhere else, exactly as before: ``subprocess.Popen(args, **popen_kwargs)``, behind the
    Windows DLL-directory guard (``spawn_clean_dll_dir``) unless ``dll_guard`` is False — kept for
    the few callers that never had it, so their Windows start stays what it was.

    Blocks for ``open`` on macOS (well under a second): call it from a worker thread."""
    if _on_mac():
        from .mac_chrome import open_chrome

        started = open_chrome(args)
        if started is not None:
            return started

    def start_directly() -> subprocess.Popen:
        return subprocess.Popen(args, **popen_kwargs)

    return spawn_clean_dll_dir(start_directly) if dll_guard else start_directly()


def launch_chrome(
    url: str,
    *,
    extension_dir: Path | None = None,
    profile_dir: Path | None = None,
    profile_directory: str | None = None,
) -> subprocess.Popen:
    exe = find_chrome()
    if not exe:
        raise FileNotFoundError("Google Chrome was not found on this machine")

    args = [exe]
    if profile_dir is not None:
        Path(profile_dir).mkdir(parents=True, exist_ok=True)
        # The app's own profile only — never the operator's Chrome (chrome_clean_exit).
        mark_exited_cleanly(profile_dir)
        args.append(f"--user-data-dir={profile_dir}")
        args.append(HIDE_CRASH_RESTORE_BUBBLE)
    # Select a profile WITHIN the user's normal Chrome (NOT a separate --user-data-dir): this is
    # how the "เชื่อมต่อ Extension" button opens the exact profile that holds the unpacked
    # extension, skipping Chrome's "Who's using Chrome?" picker. Mutually exclusive in practice
    # with profile_dir (a throwaway data-dir has only its own Default profile).
    if profile_directory is not None:
        args.append(f"--profile-directory={profile_directory}")
    if extension_dir is not None:
        ext = str(Path(extension_dir).resolve())
        args.append(f"--load-extension={ext}")
        args.append(f"--disable-extensions-except={ext}")
    args.append(url)

    log.info("Launching Chrome: %s", " ".join(args))
    # Detach the child's stdio — the windowed exe has no real streams to inherit. Clear the
    # inherited PyInstaller DLL dir so Chrome doesn't fail with SxS [WinError 14001]. On macOS
    # the app's own profile starts through LaunchServices; the customer's own Chrome profile (no
    # --user-data-dir) still starts directly, as before.
    proc = popen_chrome(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # Brand the windows the app opens with its OWN profile (the Flow workspace browser) with
    # the Triple Bot taskbar/title-bar icon. SKIP when opening one of the user's real Chrome
    # profiles (profile_directory= → the "เชื่อมต่อ Extension" path): that's their everyday
    # browser, it should keep its normal icon, and its window often belongs to an
    # already-running Chrome (a different pid we couldn't find anyway). Best-effort/Windows.
    if profile_directory is None:
        try:
            from .chrome_window_icon import apply_async

            apply_async(proc.pid)
        except Exception as e:  # noqa: BLE001 — cosmetic only, never block the launch
            log.debug("could not brand Chrome window: %s", e)
    return proc


def stage_extension(bundled_dir: Path | str, dest_root: Path | str) -> Path:
    """Return a stable directory Chrome can --load-extension from.

    When frozen, the bundled extension lives in _MEIPASS, which PyInstaller deletes
    on exit — so Chrome would lose it. Copy it to a persistent per-user dir first.
    In dev the source is already a stable repo path and is used as-is.
    """
    bundled = Path(bundled_dir)
    if not getattr(sys, "frozen", False):
        return bundled

    dest = Path(dest_root) / "extension"
    try:
        dest.mkdir(parents=True, exist_ok=True)
        # Overwrite in place (no destructive rmtree) so a refresh works even while
        # Chrome has the folder loaded; picks up new files like an updated manifest.
        shutil.copytree(bundled, dest, dirs_exist_ok=True)
        return dest
    except Exception as e:
        log.warning("could not refresh staged extension (%s)", e)
        return dest if dest.exists() else bundled
