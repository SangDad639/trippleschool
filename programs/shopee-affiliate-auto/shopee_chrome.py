"""The computer's own Chrome, one profile per Shopee account.

Started without automation flags and controlled over a local debugging port. The person signs in
by hand; the program never types a password.
"""
from contextlib import contextmanager, suppress
from errors import ServiceError
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.request import ProxyHandler, build_opener

_HIDDEN = ["--window-position=-32000,-32000", "--disable-background-timer-throttling",
           "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"]


def chrome_path():
    homes = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    found = [os.environ.get("STUDIO_CHROME")]
    found += [str(Path(home) / "Google/Chrome/Application/chrome.exe") for home in homes if home]
    path = next((p for p in found if p and Path(p).is_file()), None)
    if not path:
        raise RuntimeError("ไม่พบ Google Chrome กรุณาติดตั้งก่อน")
    return path


def _probe(port, expected=None):
    """The debugging address when a browser answers on ``port`` (and it is the one recorded)."""
    try:
        if type(port) is not int or not 0 < port < 65536:
            return None
        address = f"http://127.0.0.1:{port}"
        with build_opener(ProxyHandler({})).open(address + "/json/version", timeout=.7) as response:
            browser = json.load(response)["webSocketDebuggerUrl"]
    except (OSError, ValueError, KeyError):
        return None
    if not browser.startswith(f"ws://127.0.0.1:{port}/devtools/browser/") or expected not in (None, browser):
        return None
    return address, browser


def _saved(folder):
    try:
        saved = json.loads((Path(folder) / "browser.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _record(folder, **values):
    (Path(folder) / "browser.json").write_text(json.dumps({**_saved(folder), **values}), "utf-8")


def endpoint(folder):
    """The address of the Chrome already open on this profile, if any."""
    saved = _saved(folder)
    live = _probe(saved.get("port"), saved.get("browser")) if saved.get("browser") else None
    return live[0] if live else None


def launch(folder, url, *, hidden):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    process = subprocess.Popen(
        [chrome_path(), f"--user-data-dir={folder}", "--no-first-run", "--no-default-browser-check",
         "--disable-background-mode", "--hide-crash-restore-bubble", "--window-size=1280,900",
         "--remote-debugging-address=127.0.0.1", f"--remote-debugging-port={port}",
         # The profile remembers where its window was, so a visible start must say where to be.
         *(_HIDDEN if hidden else ["--window-position=80,60"]), url])
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        live = _probe(port)
        if live:
            _record(folder, port=port, browser=live[1], hidden=hidden)
            return live[0]
        if process.poll() is not None:
            raise RuntimeError("Chrome ของบัญชีนี้เปิดค้างอยู่ ปิดหน้าต่างนั้นแล้วลองใหม่")
        time.sleep(.3)
    process.kill()          # it may be off screen, where nobody could close it
    raise RuntimeError("เปิด Chrome ไม่สำเร็จ กรุณาลองอีกครั้ง")


def _quit(browser):
    """Close Chrome the normal way so the sign-in is saved."""
    browser.new_browser_cdp_session().send("Browser.close")


def _close(browser, folder):
    """Quit and wait until it is gone, so the next start does not meet a closing Chrome."""
    _quit(browser)
    deadline = time.monotonic() + 5
    while endpoint(folder) and time.monotonic() < deadline:
        time.sleep(.2)


def _bring_up(page):
    """A window left off screen by an earlier run must be reachable by the person."""
    session = page.context.new_cdp_session(page)
    window = session.send("Browser.getWindowForTarget")["windowId"]
    session.send("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "normal"}})
    session.send("Browser.setWindowBounds", {"windowId": window,
                                             "bounds": {"left": 80, "top": 60, "width": 1280, "height": 900}})
    page.bring_to_front()


@contextmanager
def background_tab(folder, *, show_verification=False):
    """A tab for unattended work. Chrome opens off screen and closes again afterwards; a visible
    window the person is still using is left open."""
    from playwright.sync_api import sync_playwright
    address = endpoint(folder) or launch(folder, "about:blank", hidden=True)
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(address)
        page = browser.contexts[0].new_page()
        keep = False
        try:
            yield page
        except ServiceError as exc:
            # Let the person use the original challenge tab, including its current page state.
            # No challenge URL is written to the profile metadata or forwarded to the dashboard.
            if show_verification and exc.kind == "captcha" and not page.is_closed():
                with suppress(Exception):
                    _bring_up(page)
                    _record(folder, hidden=False)
                    keep = True
            raise
        finally:
            if not keep and not page.is_closed():
                page.close()
            if not keep and _saved(folder).get("hidden"):    # ours, also one a killed program left running
                _close(browser, folder)


@contextmanager
def sign_in_window(folder, url, *, resume=None):
    """A visible window for the person. It closes after success (or when the account is removed);
    an unfinished sign-in stays open. The profile is this program's own, so so is the window."""
    from playwright.sync_api import sync_playwright
    address = endpoint(folder)
    started = address is None
    if started:
        address = launch(folder, url, hidden=False)
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(address)
        context = browser.contexts[0]
        if not started:
            _record(folder, hidden=False)
            page = next((p for p in reversed(context.pages) if resume and resume(p)), None)
            if page is None:
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded")
            _bring_up(page)
        try:
            yield context
        except InterruptedError:
            _close(browser, folder)
            raise
        _close(browser, folder)
