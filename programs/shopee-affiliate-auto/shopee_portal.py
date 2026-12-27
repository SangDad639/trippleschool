"""The Shopee Affiliate web portal, used the way its own page uses it.

The product list is read by the signed-in page itself. A short link is made by typing into the
custom link form and pressing its button: Shopee refuses requests injected by a script.
"""
import re
import time
from urllib.parse import urljoin, urlsplit

import shopee_api as api
import shopee_chrome as chrome
from errors import ServiceError

AFFILIATE = "https://affiliate.shopee.co.th"
OFFER_PAGE = AFFILIATE + "/offer/product_offer"
LINK_PAGE = AFFILIATE + "/offer/custom_link"
WALL_PAUSE, RATE_PAUSE = 20 * 60, 5 * 60
# The portal's own protection script has to be running before anything is asked of it.
SETTLE_LIST, SETTLE_LINK = 6, 14
CALL_PAUSE_MS = 1500
PROFILE_PAUSE_MS = 3000         # how often the sign-in window is looked at
PROBES, PROBE_GAP = 3, 10       # list checks during one sign-in, and the seconds between them
MAX_HOPS, HOP_TIMEOUT = 5, 15   # a short link's redirect walk
_REDIRECTS = {301, 302, 303, 307, 308}
_CHALLENGE = ('#captcha:visible, #captcha-container:visible, #shopee-captcha:visible, '
              '[class*="captcha-slider" i]:visible, [class*="captcha__" i]:visible, '
              'iframe[src*="captcha" i]:not([src*="size=invisible" i]):visible, '
              '[role="dialog"]:visible:has-text("เลื่อนตัวเลื่อน")')
_BUTTON = re.compile(r"^\s*((เอา|รับ)\s*ลิงก์|get link)\s*$", re.I)
_PROFILE = """async () => {
  try {
    const r = await fetch('/api/v3/user/profile', {credentials: 'include', headers: {accept: 'application/json'}});
    const j = await r.json();
    const d = j && j.code === 0 && j.data;
    return d ? String(d.shopee_user_name || d.affiliate_name || d.name || '') : '';
  } catch (e) { return ''; }
}"""
_WALK = """async ({groups, pause}) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const rows = [];
  let asked = 0;
  for (const urls of groups) {
    for (const url of urls) {
      if (asked++) await sleep(pause);
      let r, j;
      try { r = await fetch(url, {credentials: 'include', headers: {accept: 'application/json'}}); }
      catch (e) { return {rows, stop: 'network'}; }
      if (/\\/verify\\/traffic/i.test(r.url)) return {rows, stop: 'verify_traffic'};
      if (/\\/verify\\//i.test(r.url)) return {rows, stop: 'captcha', at: r.url};
      if (r.status === 401 || r.status === 403) return {rows, stop: 'login'};
      if (r.status === 429) return {rows, stop: 'http_429'};
      try { j = await r.json(); } catch (e) { return {rows, stop: 'unreadable'}; }
      if (j && j.error === 90309999) return {rows, stop: 'antibot'};
      if (j && j.error) return {rows, stop: 'api_' + j.error};
      const list = j && j.data && Array.isArray(j.data.list) ? j.data.list : [];
      if (!list.length) break;
      rows.push(...list);
    }
  }
  return {rows, stop: ''};
}"""


def screen(page):
    """``ok`` (signed-in portal), ``login``, ``captcha``, ``traffic`` or ``other``."""
    url = urlsplit(page.url)
    host = url.hostname or ""
    if url.scheme != "https" or not (host == "shopee.co.th" or host.endswith(".shopee.co.th")):
        return "other"
    if url.path.startswith("/verify/traffic"):
        return "traffic"
    if url.path.startswith("/verify/") or page.locator(_CHALLENGE).count():
        return "captcha"
    if "/login" in url.path:
        return "login"
    return "ok" if host == urlsplit(AFFILIATE).hostname else "other"


def require(page):
    state = screen(page)
    if state == "captcha":
        raise ServiceError("captcha", "Shopee ขอให้ยืนยันตัวตน กรุณาเปิดบัญชี Shopee แล้วยืนยัน")
    if state == "login":
        raise ServiceError("login", "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้ง")
    if state == "traffic":
        raise api.ShopeeBusy("verify_traffic", WALL_PAUSE)
    if state != "ok":
        raise ServiceError("technical", "เปิดหน้า Shopee Affiliate ไม่สำเร็จ")


def profile_name(page):
    return page.evaluate(_PROFILE)


def _stopped(reason):
    if reason == "login":
        raise ServiceError("login", "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้ง")
    if reason == "captcha":
        raise ServiceError("captcha", "Shopee ขอให้ยืนยันตัวตน กรุณาเปิดบัญชี Shopee แล้วยืนยัน")
    if reason in ("verify_traffic", "antibot"):
        raise api.ShopeeBusy(reason, WALL_PAUSE)
    if reason == "http_429":
        raise api.ShopeeBusy(reason, RATE_PAUSE)
    raise ServiceError("technical", "อ่านรายการสินค้า Shopee ไม่สำเร็จ · " + reason)


def fetch_offers(page, groups, *, pause_ms=CALL_PAUSE_MS):
    found = page.evaluate(_WALK, dict(groups=groups, pause=pause_ms))
    if found["stop"]:
        _stopped(found["stop"])
    return found["rows"]


def short_link(page, shop_id, item_id, *, settle=SETTLE_LINK):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    page.goto(LINK_PAGE, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(settle * 1000)
    require(page)
    try:
        box = page.locator("textarea:visible").first
        box.fill(api.product_url(shop_id, item_id), timeout=25000)
        with page.expect_response(lambda r: "q=batchCustomLink" in r.url, timeout=25000) as reply:
            page.get_by_role("button", name=_BUTTON).first.click(timeout=15000)
        if reply.value.status == 429:
            raise api.ShopeeBusy("http_429", RATE_PAUSE)
        body = reply.value.text()
    except PlaywrightTimeout:
        require(page)           # a challenge or a lost sign-in explains it better
        raise ServiceError("technical", "หน้าสร้างลิงก์ของ Shopee ไม่ตอบสนอง")
    link, why = api.link_from_reply(body, shop_id, item_id)
    if link:
        return link
    if why == "antibot":
        raise api.ShopeeBusy(why, WALL_PAUSE)
    if why == "login":
        raise ServiceError("login", "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้ง")
    if why in ("rejected", "other_product"):
        raise api.LinkRejected("Shopee ไม่ออกลิงก์ให้สินค้านี้")
    require(page)
    raise ServiceError("technical", "อ่านลิงก์จาก Shopee ไม่สำเร็จ")


def download_image(url):
    """The product picture from Shopee's image server only; ``(bytes, suffix)``."""
    import httpx
    if not url.startswith(api.IMG_HOST):
        raise ValueError("ที่อยู่รูปสินค้าไม่ถูกต้อง")
    try:
        with httpx.stream("GET", url, timeout=30, follow_redirects=False) as response:
            response.raise_for_status()
            data = b""
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > 10_000_000:
                    raise ValueError("รูปสินค้าใหญ่เกินไป")
    except httpx.HTTPError as exc:
        raise ValueError("โหลดรูปสินค้าไม่สำเร็จ") from exc
    for magic, suffix in ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG", ".png"), (b"RIFF", ".webp")):
        if data.startswith(magic):
            return data, suffix
    raise ValueError("ไฟล์รูปสินค้าไม่ถูกต้อง")


def resolve_short_link(url, client=None):
    """``(shopId, itemId)`` a short link leads to, read off its ``Location`` hops, or None.

    Ported from Triple Bot ``shopee_links.resolve_short_link``: redirects are walked by hand so
    each hop is checked before it is requested, the walk stops at the first hop that names a
    product (the landing page is never downloaded) and leaves Shopee's hosts unrequested. No
    cookies are sent; it costs one click on the link. ``httpx.HTTPError`` reaches the caller."""
    import httpx
    if not api.is_short_link(url):
        return None
    current = url
    own = client is None
    client = client or httpx.Client(timeout=HOP_TIMEOUT, follow_redirects=False)
    try:
        for _ in range(MAX_HOPS):
            with client.stream("GET", current) as response:
                status, location = response.status_code, response.headers.get("location") or ""
            if status not in _REDIRECTS or not location:
                return None
            current = urljoin(current, location.strip())
            ids = api.item_ids(current)
            if ids:
                return ids
            if not api.may_follow(current):
                return None
        return None
    finally:
        if own:
            client.close()


class Portal:
    """What a product search needs from one account. Chrome opens only if something is asked."""
    def __init__(self, folder):
        self.folder, self.page, self._tab = folder, None, None

    def __enter__(self):
        return self

    def __exit__(self, *error):
        if self._tab:
            self._tab.__exit__(None, None, None)

    def _open(self):
        if self.page is None:
            tab = chrome.background_tab(self.folder)
            self.page, self._tab = tab.__enter__(), tab
        return self.page

    def fetch(self, groups):
        page = self._open()
        page.goto(OFFER_PAGE, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(SETTLE_LIST * 1000)
        require(page)
        return fetch_offers(page, groups)

    def link(self, shop_id, item_id):
        return short_link(self._open(), shop_id, item_id)     # opens its own page

    def image(self, url):
        return download_image(url)

    def resolve(self, link):
        return resolve_short_link(link)


def _pause(context):
    """Wait inside Playwright, so it notices tabs opening, moving and closing."""
    from playwright.sync_api import Error as PlaywrightError
    try:
        if context.pages:
            context.pages[0].wait_for_timeout(PROFILE_PAUSE_MS)
        else:
            context.wait_for_event("page", timeout=1000)
    except PlaywrightError:
        time.sleep(.5)          # that tab closed, or none appeared; the next round notices


def _check_link_form(page, deadline, cancel):
    """The link form can be challenged on its own; show it while the person is still here."""
    page.goto(LINK_PAGE, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(SETTLE_LINK * 1000)
    while screen(page) == "captcha":
        if cancel and cancel.is_set():
            raise InterruptedError()
        if time.monotonic() > deadline:
            raise ServiceError("captcha", "Shopee ขอให้ยืนยันตัวตน กรุณาเปิดบัญชี Shopee แล้วยืนยัน")
        page.wait_for_timeout(PROFILE_PAUSE_MS)


def wait_signed_in(context, cancel=None, *, seconds=600):
    """``(account name, refusal)`` once a tab is signed in; ``refusal`` is empty when the product
    list answers, else why Shopee is refusing it for now. Raises when nobody signs in."""
    from playwright.sync_api import Error as PlaywrightError
    deadline = time.monotonic() + seconds
    without_tab = probes = 0
    next_probe = 0
    while time.monotonic() < deadline:
        if cancel and cancel.is_set():
            raise InterruptedError()
        without_tab = 0 if context.pages else without_tab + 1
        if without_tab > 3:
            raise ServiceError("login", "หน้าต่าง Shopee ถูกปิดก่อนเข้าสู่ระบบเสร็จ กดเชื่อมต่ออีกครั้ง")
        for page in list(context.pages):
            try:
                if screen(page) != "ok" or not (name := profile_name(page)):
                    continue
                if time.monotonic() < next_probe:
                    continue
                probe = page.evaluate(_WALK, dict(groups=[[api.offer_url(list_type=2)]], pause=0))
                probes, next_probe = probes + 1, time.monotonic() + PROBE_GAP
                stop = probe["stop"]
                if stop in ("captcha", "login") and probes < PROBES:
                    if stop == "captcha":
                        page.goto(probe["at"])      # show the challenge to the person
                    continue
                if stop == "login":
                    raise ServiceError("login", "เข้าสู่ระบบแล้วแต่ยังอ่านรายการสินค้าไม่ได้ "
                                                "ตรวจว่าบัญชีนี้สมัคร Shopee Affiliate แล้ว")
                if not stop:
                    _check_link_form(page, deadline, cancel)
                return name, stop
            except PlaywrightError:
                continue                        # the page is still moving
        _pause(context)
    raise ServiceError("login", "ยังไม่พบการเข้าสู่ระบบ Shopee Affiliate กดเชื่อมต่ออีกครั้ง")


def sign_in(folder, progress, cancel=None):
    with chrome.sign_in_window(folder, OFFER_PAGE) as context:
        progress("login")
        result = wait_signed_in(context, cancel)
        progress("checking")
        return result
