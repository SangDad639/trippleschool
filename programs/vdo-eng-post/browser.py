"""Shopee browser session scoped to one video channel per worker thread."""
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, Error as PlaywrightError
from providers import facebook_browser

ROOT = ContextVar("channel")
CONTEXT = ContextVar("context")
SERVICES = {
    "ads": ("facebook-chrome", "https://www.facebook.com/pages/?category=your_pages"),
}


from contextlib import nullcontext
import shared_facebook

ENDPOINT = ContextVar("endpoint")
OWNED = ContextVar("owned")


@contextmanager
def channel(folder, shared=False, publishing=False, profile_folder=None):
    lock = shared_facebook.exclusive() if shared else nullcontext()
    with lock, sync_playwright() as pw:
        profile = shared_facebook.profile() if shared else (profile_folder or folder) / "facebook-chrome"
        endpoint = shared_facebook.remote(profile) if shared else None
        borrowed = bool(endpoint)
        if borrowed:
            client = pw.chromium.connect_over_cdp(endpoint, timeout=30000)
            ctx = client.contexts[0]
        else:
            args = ["--no-first-run"]
            if publishing:
                args.append("--remote-debugging-port=0")
            # Posting opens this profile without Playwright, which would lock a Mac's cookies with a made-up key.
            # Both must use the Keychain's, or the posting Chrome finds the account signed out.
            own = {"ignore_default_args": ["--use-mock-keychain"]} if sys.platform == "darwin" else {}
            ctx = pw.chromium.launch_persistent_context(
                str(profile), executable_path=str(facebook_browser()),
                headless=False, no_viewport=True, args=args, **own)
        owned = []
        root, token = ROOT.set(folder), CONTEXT.set(ctx)
        pages = OWNED.set(owned if borrowed else None)
        try:
            if publishing and not endpoint:
                port, path = (profile / "DevToolsActivePort").read_text().splitlines()[:2]
                endpoint = f"ws://127.0.0.1:{int(port)}{path}"
            ws = ENDPOINT.set(endpoint)
            try:
                yield ctx
            finally:
                ENDPOINT.reset(ws)
        finally:
            ROOT.reset(root)
            CONTEXT.reset(token)
            OWNED.reset(pages)
            if borrowed:
                for tab in owned:
                    if not tab.is_closed():
                        tab.close()
            else:
                ctx.close()


@contextmanager
def session(service, inspect=False, keep_setup=False):
    ctx = CONTEXT.get()
    if OWNED.get() is not None:
        page = ctx.new_page()
        OWNED.get().append(page)
    else:
        page = next((p for p in ctx.pages if p.url == "about:blank"), None) or ctx.new_page()
    if inspect:
        from accounts import visit
        visit(page, SERVICES[service][1], service)
    yield page


def guard(page, service):
    guard_url(page.url, service)


def guard_url(raw, service):
    url = urlsplit(raw)
    allowed = {
        "ads": {"adsmanager.facebook.com", "business.facebook.com", "www.facebook.com"},
        "shopee": {"affiliate.shopee.co.th"},
    }
    if url.scheme != "https" or url.hostname not in allowed[service]:
        raise ValueError("หน้าเว็บไม่ตรงกับบริการที่เลือก กรุณาตรวจการเข้าสู่ระบบ")
