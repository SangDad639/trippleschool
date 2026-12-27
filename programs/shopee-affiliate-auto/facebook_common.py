"""Small pieces shared by the posting rules (facebook_publish.py) and the two browser layers that carry them
out (facebook_site.py, youtube_site.py): the product link, a proof that nothing left the page, and the small
file kept when a step fails.

``never_clicked`` follows Thaimart Affiliate Auto 0.1.5 (programs/affiliate-link-post/providers.py,
``record_unsubmitted_publish``): Playwright's own log says whether the click was really made.
"""
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlsplit

from errors import ServiceError
from storage import write

SHORT_LINK = re.compile(r"https://s\.shopee\.co\.th/[A-Za-z0-9_-]+")
_REDIRECTS = {("l.facebook.com", "/l.php"): "u", ("lm.facebook.com", "/l.php"): "u",
              ("www.youtube.com", "/redirect"): "q"}
SHOT_QUALITY = 45           # of a JPEG of the visible part of the window: tens of kilobytes


def same_link(href, expected):
    """True when ``href`` opens ``expected``, also through Facebook's l.php or YouTube's redirect."""
    if not isinstance(href, str) or not SHORT_LINK.fullmatch(expected or ""):
        return False
    try:
        parsed = urlsplit(href.strip())
        key = _REDIRECTS.get((parsed.hostname, parsed.path))
        if key:
            targets = parse_qs(parsed.query).get(key, [])
            if len(targets) != 1:
                return False
            parsed = urlsplit(targets[0])
    except ValueError:
        return False
    wanted = urlsplit(expected)
    return (parsed.scheme, parsed.hostname, parsed.path.rstrip("/")) == ("https", wanted.hostname, wanted.path)


def link_in(text, hrefs, expected):
    """The product link is on the page: as an address that opens it, or written out in the text."""
    return any(same_link(href, expected) for href in list(hrefs or []) + SHORT_LINK.findall(text or ""))


def letters(text):
    """Only letters and digits, to compare a text with what a page shows of it: Facebook draws emoji as
    pictures, and both services change the spaces."""
    return re.sub(r"[\W_]+", "", text or "").casefold()


def typed_well(shown, wanted, parts):
    """``shown`` (read back from the box) holds the whole ``wanted`` text, and each of ``parts`` as often as
    it was typed: not cut off, and not there twice."""
    return letters(wanted) in letters(shown) and all(shown.count(p) == wanted.count(p) > 0 for p in parts)


def hold(text, kind="login"):
    """A problem a person must fix on this one account: sign in again, or (``target``) choose the Page or
    channel. Nothing was sent."""
    return ServiceError(kind, text, nothing_sent=True)


class NotSent(ServiceError):
    """Proven: although its intent was already written, the step that sends never reached the service, or the
    service refused it and kept nothing. Only this lets ``publish`` take the intent back, so that a later try
    may send."""

    def __init__(self, message, *, kind="technical", wait=None):
        super().__init__(kind, message, nothing_sent=True, wait=wait)


def never_clicked(exc):
    """Playwright gave up while still waiting for the button: its log has no "performing click action"."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    text = str(exc)
    return isinstance(exc, PlaywrightTimeout) and "Call log" in text and "performing click action" not in text


def go(page, url):
    """Open ``url``. The site may be opening a page of its own at that moment (Facebook does after a post), which
    cuts ours off: then it is asked for again."""
    from playwright.sync_api import Error as PlaywrightError
    for last in (False, False, True):
        try:
            return page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except PlaywrightError as exc:
            cut_off = "ERR_ABORTED" in str(exc) or "interrupted by another navigation" in str(exc)
            if last or not cut_off:
                raise
            page.wait_for_timeout(500)


def until(page, seconds, look, every):
    """Ask ``look()`` again every ``every`` ms until it answers something true. None when time is up."""
    deadline = time.monotonic() + seconds
    while True:
        found = look()
        if found:
            return found
        if time.monotonic() >= deadline:
            return None
        page.wait_for_timeout(every)


class Wire:
    """Requests for which ``match(request)`` holds, from the moment this is armed."""

    def __init__(self, page, match):
        self.page, self.match, self.seen = page, match, []

    def __enter__(self):
        self.page.on("request", self._request)
        return self

    def __exit__(self, *_):
        self.page.remove_listener("request", self._request)

    def _request(self, request):
        try:
            hit = self.match(request)
        except Exception:           # noqa: BLE001 - unreadable: it may be the one that sends
            hit = True
        if hit:
            self.seen = (self.seen + [request])[-20:]


# Facts about the controls on screen, bounded: enough to see which label the site used this time.
# Never the page's HTML, a cookie or what other people wrote.
CONTROLS_JS = r"""() => {
  const shown = e => !!e && e.getClientRects().length > 0;
  const cut = (s, n) => String(s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const name = e => cut(e.getAttribute('aria-label') || e.innerText || e.textContent, 100);
  const inPost = e => !!e.closest('article,[role=article],[role=feed]');
  const controls = (root, max) => [...root.querySelectorAll('button,[role=button],[role=menuitem],[role=menuitemradio]')]
    .filter(e => shown(e) && !inPost(e)).slice(0, max)
    .map(e => ({role: e.getAttribute('role') || e.tagName.toLowerCase(), name: name(e)})).filter(c => c.name);
  const area = (selector, max) => [...document.querySelectorAll(selector)].filter(shown).slice(0, max);
  return {
    title: cut(document.title, 160),
    header: area('header,[role=banner]', 2).flatMap(e => controls(e, 20)),
    side: area('nav,[role=navigation],aside,[role=complementary]', 6).flatMap(e => controls(e, 20)).slice(0, 60),
    main: area('main,[role=main]', 1).flatMap(e => controls(e, 30)),
    popups: area('[role=dialog],[role=menu],[role=listbox]', 4).map(e => ({
      role: e.getAttribute('role'), name: cut(e.getAttribute('aria-label'), 100), controls: controls(e, 40)})),
    boxes: area('[role=textbox]', 6).map(e => cut(e.getAttribute('aria-label') || e.getAttribute('aria-placeholder'), 100)),
  };
}"""


def save_screen(page, folder, name, reason, /, **facts):
    """Keep what the screen looked like when a step failed: ``<name>.json`` and ``<name>.jpg`` in the task's
    folder, replaced by the next failure. Never raises: it must not hide why the step failed."""
    if not folder:
        return
    folder = Path(folder)
    detail = dict(version=1, reason=str(reason)[:400], at=time.time(), **facts)
    try:
        address = urlsplit(str(page.url or ""))
        detail["url"] = f"{address.scheme}://{address.netloc}{address.path}"
        detail["screen"] = page.evaluate(CONTROLS_JS)
    except Exception as exc:        # noqa: BLE001
        detail["readError"] = str(exc)[:200]
    try:
        page.screenshot(path=str(folder / (name + ".jpg")), type="jpeg", quality=SHOT_QUALITY, full_page=False,
                        timeout=10000)
    except Exception as exc:        # noqa: BLE001
        detail["screenshotError"] = str(exc)[:200]
    try:
        write(folder / (name + ".json"), detail)
    except (OSError, TypeError, ValueError):
        pass
