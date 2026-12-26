"""One tab in an account's Chrome profile, also when another program signed that profile in.

``endpoint`` is ported from Thaimart Affiliate Auto 0.1.5 (programs/affiliate-link-post/chrome_session.py),
with this program's own record and Chrome's ``DevToolsActivePort`` added.

A profile folder can be open in one Chrome only. This program's own profiles (``<data>/profiles/<id>``) are
nobody else's, so they go through shopee_chrome.background_tab. A profile that "Shopee to Facebook Ads" or
"Auto Motion Post" signed in may already be open there: then one tab is added to that Chrome and only that
tab is closed. When it is not open it is started off screen, and recorded where "Shopee to Facebook Ads"
looks, so that program can join in instead of starting it again.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import time

import shopee_chrome
from errors import ServiceError
from storage import write

RECORDS = ("browser.json", "affiliate-cdp.json", "studio-browser.json")
ADS_RECORD = "studio-browser.json"      # where Shopee to Facebook Ads and Auto Motion Post look
WAIT_SECONDS = 60
SETTLE_SECONDS = 8      # a Chrome told to quit still owns the folder for a moment
UNREACHABLE = ("Chrome ของบัญชีนี้เปิดอยู่ในอีกโปรแกรมหนึ่งและต่อเข้าไม่ได้ รอให้งานนั้นจบ "
               "หรือปิดหน้าต่างนั้นแล้วลองใหม่")
_OWN = re.compile("[a-f0-9]{32}")       # providers.Provider.profile names the folder after the account
_BLANK = ("", "about:blank", "chrome://newtab/", "chrome://new-tab-page/")
_ON_SCREEN = dict(left=80, top=60, width=1280, height=900)


class ProfileBusy(ServiceError):
    """Another job or program has this profile. Nothing was sent, and waiting is not a failed try (legs.py)."""

    def __init__(self, message, wait=WAIT_SECONDS):
        super().__init__("technical", message, nothing_sent=True)
        self.wait = wait


def endpoint(folder):
    """The debugging address of the Chrome open on this profile, whoever started it, if any."""
    folder = Path(folder)
    for name in RECORDS:
        try:
            saved = json.loads((folder / name).read_text("utf-8-sig"))
            live = shopee_chrome._probe(saved["port"], saved["browser"]) if saved.get("browser") else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if live:
            return live[0]
    try:
        port, browser = (folder / "DevToolsActivePort").read_text("utf-8").split()[:2]
        # The browser id guards against a leftover file whose port another Chrome has taken since.
        live = shopee_chrome._probe(int(port), f"ws://127.0.0.1:{int(port)}{browser}")
    except (OSError, ValueError):
        return None
    return live[0] if live else None


def in_use(folder):
    """A running Chrome keeps ``lockfile`` open for itself alone; Windows removes it when Chrome ends."""
    try:
        with open(Path(folder) / "lockfile", "r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _settled(folder):
    """True once no Chrome owns the folder, waiting a little for one that is closing."""
    deadline = time.monotonic() + SETTLE_SECONDS
    while in_use(folder):
        if time.monotonic() >= deadline:
            return False
        time.sleep(.2)
    return True


def _start(folder):
    if not _settled(folder):    # starting it anyway would only push a tab into the other program's window
        raise ProfileBusy(UNREACHABLE)
    address = shopee_chrome.launch(folder, "about:blank", hidden=True)
    saved = shopee_chrome._saved(folder)
    write(Path(folder) / ADS_RECORD, dict(port=saved["port"], browser=saved["browser"]))
    return address


def _started_here(folder, address):
    """Ours to close: this program started it off screen, now or in a run that was cut off."""
    return shopee_chrome.endpoint(folder) == address and bool(shopee_chrome._saved(folder).get("hidden"))


def _window_of(page):
    session = page.context.new_cdp_session(page)
    try:
        return session.send("Browser.getWindowForTarget")["windowId"]
    finally:
        session.detach()


def _leave(browser, folder, window):
    """Close what this program started, unless the other program has joined in meanwhile. Chrome remembers
    where its window was, so it is put back on screen first or the other program would open it out of sight."""
    browser.new_browser_cdp_session().send("Browser.setWindowBounds", dict(windowId=window, bounds=_ON_SCREEN))
    if any(p.url not in _BLANK for context in browser.contexts for p in context.pages):
        shopee_chrome._record(folder, hidden=False)
    else:
        shopee_chrome._close(browser, folder)


@contextmanager
def _shared_tab(folder):
    from playwright.sync_api import Error as PlaywrightError, sync_playwright
    address = endpoint(folder) or _start(folder)
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(address)
        page = browser.contexts[0].new_page()
        mine, window = [page], _window_of(page)
        page.on("popup", mine.append)
        try:
            yield page
        finally:
            try:
                for opened in mine:
                    if not opened.is_closed():
                        opened.close()
                if _started_here(folder, address):
                    _leave(browser, folder, window)
            except PlaywrightError:
                pass        # the other program closed that Chrome meanwhile; the work itself is not undone


@contextmanager
def tab(folder):
    """One tab for unattended work in the profile at ``folder``."""
    own = _OWN.fullmatch(Path(folder).name)
    if own and in_use(folder) and not shopee_chrome.endpoint(folder):
        _settled(folder)
    with (shopee_chrome.background_tab if own else _shared_tab)(folder) as page:
        yield page
