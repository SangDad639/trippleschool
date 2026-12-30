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
PROBE_GAP = 10                  # minimum wait before confirming a challenge solved by the person
MAX_HOPS, HOP_TIMEOUT = 5, 15   # a short link's redirect walk
_REDIRECTS = {301, 302, 303, 307, 308}
_CHALLENGE = ('#captcha:visible, #captcha-container:visible, #shopee-captcha:visible, '
              '[class*="captcha-slider" i]:visible, [class*="captcha__" i]:visible, '
              'iframe[src*="captcha" i]:not([src*="size=invisible" i]):visible, '
              '[role="dialog"]:visible:has-text("เลื่อนตัวเลื่อน")')
_BUTTON = re.compile(r"^\s*((เอา|รับ)\s*ลิงก์|get link)\s*$", re.I)
_PROFILE = """async () => {
  let r, j;
  try {
    r = await fetch('/api/v3/user/profile', {credentials: 'include', headers: {accept: 'application/json'}});
  } catch (e) { return {stop:'network'}; }
  if (r.status === 429) return {stop:'http_429'};
  if (/\\/verify\\/traffic/i.test(r.url)) return {stop:'verify_traffic', at:r.url};
  if (/\\/verify\\//i.test(r.url)) return {stop:'captcha', at:r.url};
  if (r.status === 401 || r.status === 403) return '';
  if (r.status >= 400) return {stop:'unreadable'};
  try { j = await r.json(); } catch (e) { return {stop:'unreadable'}; }
  if (j && j.error === 90309999) return {stop:'antibot'};
  if (j && j.code === 30002) return '';
  const d = j && j.code === 0 && j.data;
  const name = d && (d.shopee_user_name || d.affiliate_name || d.name);
  return name ? String(name) : {stop:'unreadable'};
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
      if (r.status === 429) return {rows, stop: 'http_429'};
      if (/\\/verify\\/traffic/i.test(r.url)) return {rows, stop: 'verify_traffic', at:r.url};
      if (/\\/verify\\//i.test(r.url)) return {rows, stop: 'captcha', at: r.url};
      if (r.status === 401 || r.status === 403) return {rows, stop: 'login'};
      if (r.status >= 400) return {rows, stop: 'unreadable'};
      try { j = await r.json(); } catch (e) { return {rows, stop: 'unreadable'}; }
      if (j && j.error === 90309999) return {rows, stop: 'antibot'};
      if (j && j.error) return {rows, stop: 'api_' + j.error};
      if (!j || !j.data || !Array.isArray(j.data.list)) return {rows, stop: 'unreadable'};
      const list = j.data.list;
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
    if page.locator(_CHALLENGE).count():
        return "captcha"
    if url.path.startswith("/verify/traffic"):
        return "traffic"
    if url.path.startswith("/verify/"):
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


def _has_challenge(page, result):
    """An in-page puzzle is actionable. A bare rate refusal is not."""
    if not isinstance(result, dict) or result.get("stop") not in ("antibot", "verify_traffic"):
        return False
    if screen(page) == "captcha":
        return True
    if result["stop"] == "verify_traffic" and _challenge_address(result.get("at")):
        from playwright.sync_api import Error as PlaywrightError
        try:
            page.goto(result["at"], wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(1000)
            return screen(page) == "captcha"
        except PlaywrightError:
            return False
    return False


def _show_redirect(page, result):
    """Only navigate to a Shopee verification page explicitly returned by Shopee."""
    if not isinstance(result, dict):
        return
    if result.get("stop") == "captcha" and _challenge_address(result.get("at")):
        from playwright.sync_api import Error as PlaywrightError
        try:
            page.goto(result["at"], wait_until="domcontentloaded", timeout=15000)
        except PlaywrightError:
            pass  # leave the hold in place even when the challenge page failed to load
    if _has_challenge(page, result):
        _stopped("captcha")


def profile_name(page):
    result = page.evaluate(_PROFILE)
    _show_redirect(page, result)
    return _profile_result(result)


def _profile_result(result):
    if isinstance(result, dict):
        reason = result["stop"]
        if reason == "network":
            raise ServiceError("technical", "เชื่อมต่อ Shopee ไม่สำเร็จ ยังตรวจบัญชีไม่ได้")
        if reason == "unreadable":
            raise ServiceError("technical", "อ่านผลตรวจบัญชี Shopee ไม่ได้")
        _stopped(reason)
    return result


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
        _show_redirect(page, found)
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
        if screen(page) == "captcha":
            _stopped("captcha")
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
            if response.status_code == 429:
                raise api.ShopeeBusy("http_429", RATE_PAUSE)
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
            if status == 429:
                raise api.ShopeeBusy("http_429", RATE_PAUSE)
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
            self._tab.__exit__(*error)

    def _open(self):
        if self.page is None:
            tab = chrome.background_tab(self.folder, show_verification=True)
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


def _report_check(page, progress):
    # A redirect can precede the actual puzzle. Only a visible control needs a person.
    if progress:
        progress("challenge" if page.locator(_CHALLENGE).count() else "checking")


def _check_link_form(page, deadline, cancel, progress=None):
    """The link form can be challenged on its own; show it while the person is still here."""
    page.goto(LINK_PAGE, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(SETTLE_LINK * 1000)
    while screen(page) == "captcha":
        _report_check(page, progress)
        if cancel and cancel.is_set():
            raise InterruptedError()
        if time.monotonic() > deadline:
            raise ServiceError("captcha", "Shopee ขอให้ยืนยันตัวตน กรุณาเปิดบัญชี Shopee แล้วยืนยัน")
        page.wait_for_timeout(PROFILE_PAUSE_MS)
    if progress:
        progress("checking")
    try:
        require(page)
    except api.ShopeeBusy as busy:
        busy.step = "link"
        raise


def _challenge_address(url):
    parts = urlsplit(url or "")
    host = parts.hostname or ""
    return (parts.scheme == "https" and (host == "shopee.co.th" or host.endswith(".shopee.co.th"))
            and parts.path.startswith("/verify/"))


def wait_signed_in(context, cancel=None, *, seconds=600, check_access=True, probe_allowed=None, challenged=None,
                   progress=None):
    """Check identity. Only first sign-in or explicit recovery also needs an access check.
    A challenge stays with the user. Confirm once after their return, then stop."""
    from playwright.sync_api import Error as PlaywrightError
    deadline = time.monotonic() + seconds
    without_tab = 0
    waiting = challenged is not None
    login_visible = False
    next_probe = None
    while time.monotonic() < deadline:
        if cancel and cancel.is_set():
            raise InterruptedError()
        without_tab = 0 if context.pages else without_tab + 1
        if without_tab > 3:
            raise ServiceError("login", "หน้าต่าง Shopee ถูกปิดก่อนเข้าสู่ระบบเสร็จ กดเชื่อมต่ออีกครั้ง")
        if challenged is not None and challenged not in context.pages:
            raise ServiceError("captcha", "หน้าต่างยืนยันตัวตน Shopee ถูกปิดก่อนตรวจเสร็จ")
        for page in ([challenged] if challenged is not None else reversed(context.pages)):
            try:
                state = screen(page)
                if state == "captcha":
                    _report_check(page, progress)
                elif progress and state == "login":
                    progress("loginRequired")
                elif progress and (waiting or login_visible):
                    progress("checking")
                login_visible = state == "login"
                if state == "traffic":
                    raise api.ShopeeBusy("verify_traffic", WALL_PAUSE)
                if state == "captcha":
                    waiting = True
                    challenged = page
                    break
                if state != "ok" or (next_probe is not None and time.monotonic() < next_probe):
                    continue
                waiting = False
                identity = page.evaluate(_PROFILE)
                if _has_challenge(page, identity):
                    challenged, waiting = page, True
                    break
                if isinstance(identity, dict) and identity.get("stop") == "captcha":
                    name, probe = "", identity
                else:
                    name = _profile_result(identity)
                    if not name:
                        continue
                    if not check_access:
                        return name, ""
                    if probe_allowed and not probe_allowed(name):
                        return name, "profile"
                    try:
                        probe = page.evaluate(_WALK, dict(groups=[[api.offer_url(list_type=2)]], pause=0))
                    except PlaywrightError:
                        return name, "unreadable"
                stop = probe["stop"]
                if _has_challenge(page, probe):
                    challenged, waiting = page, True
                    break
                if stop == "captcha" and next_probe is None and _challenge_address(probe.get("at")):
                    challenged, waiting = page, True
                    next_probe = time.monotonic() + PROBE_GAP
                    page.goto(probe["at"])      # show the challenge to the person
                    break
                if stop == "captcha" and not name:
                    _stopped(stop)
                if stop == "login":
                    raise ServiceError("login", api.LIST_DENIED)
                if not stop:
                    try:
                        _check_link_form(page, deadline, cancel, progress)
                    except api.ShopeeBusy as busy:
                        # The profile and list succeeded. Preserve their identity so the
                        # subsequent link-form refusal also covers any existing aliases.
                        busy.checked_owner = name
                        raise
                    except PlaywrightError as exc:
                        raise ServiceError("technical", "เปิดหน้าสร้างลิงก์ของ Shopee ไม่สำเร็จ") from exc
                return name, stop
            except PlaywrightError:
                continue                        # the page is still moving
        _pause(context)
    if waiting:
        raise ServiceError("captcha", "Shopee ขอให้ยืนยันตัวตน กรุณาเปิดบัญชี Shopee แล้วยืนยัน")
    raise ServiceError("login", "ยังไม่พบการเข้าสู่ระบบ Shopee Affiliate กดเชื่อมต่ออีกครั้ง")


def sign_in(folder, progress, cancel=None, *, check_access=True, probe_allowed=None):
    original = None

    def resume(page):
        nonlocal original
        if not page.is_closed() and screen(page) == "captcha":
            original = page
            return True
        return False

    with chrome.sign_in_window(folder, OFFER_PAGE, resume=resume) as context:
        progress("login")
        result = wait_signed_in(context, cancel, check_access=check_access, probe_allowed=probe_allowed,
                                challenged=original, progress=progress)
        progress("checking")
        return result
