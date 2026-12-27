"""Facebook's answer to the last button, read off the wire. A hint only: it never confirms a post.

Ported from Triple Bot (read only, never imported): ``facebook_cdp_dom.extract_post_id`` (measured: ``post_id``
is null and the id sits base64-encoded in ``story_id``) and ``facebook_verify.py`` (the names of the requests).
The id is a story id. It opens at https://www.facebook.com/<id>, never at /reel/<id>.
"""
import base64
import binascii
import json
import re
from urllib.parse import unquote_plus, urlsplit

from facebook_common import Wire

CREATE = ("reelscreation", "reelsuploads", "usecometreelsupload", "storycreate", "videocreate", "createvideo",
          "publishpost", "reelspublish")
COMMENT = ("cometuficreatecommentmutation", "createcomment")
_ID_KEYS = ("story_fbid", "post_id", "video_id", "creation_story_id", "legacy_story_hideable_id")
_MIN_DIGITS = 9
_BODY_MAX = 5 * 1024 * 1024


def _plain_id(value):
    text = str(value).strip() if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    text = text.rpartition("_")[2]              # "<page>_<post>"
    return text if text.isdigit() and len(text) >= _MIN_DIGITS else ""


def _token_id(value):
    """The post id inside a base64 ``story_id``: ``S:_I<author>:<post>``."""
    if not isinstance(value, str) or len(value) < 16:
        return ""
    try:
        text = base64.b64decode(value + "=" * (-len(value) % 4)).decode("utf-8", "replace")
    except (binascii.Error, ValueError):
        return ""
    numbers = [n for n in re.findall(r"\d+", text) if len(n) >= _MIN_DIGITS]
    return numbers[-1] if len(numbers) > 1 else ""


def post_id_in(payload, depth=0):
    """The first plausible post id in a decoded answer, or ""."""
    if depth > 12:
        return ""
    if isinstance(payload, dict):
        found = next((i for key in _ID_KEYS if (i := _plain_id(payload.get(key)))), "") or _token_id(payload.get("story_id"))
        children = payload.values()
    elif isinstance(payload, list):
        found, children = "", payload[:200]
    else:
        return ""
    return found or next((i for child in children if (i := post_id_in(child, depth + 1))), "")


def answers_in(body):
    """The JSON objects of an answer: one per line, sometimes behind ``for (;;);``."""
    found = []
    for line in str(body or "").splitlines()[:200]:
        try:
            found.append(json.loads(line.strip().removeprefix("for (;;);")))
        except ValueError:
            continue
    return found


def _on_facebook(url):
    host = urlsplit(url).hostname or ""
    return host == "facebook.com" or host.endswith(".facebook.com")


def _sent_text(request):
    data = (request.post_data_buffer or b"")[:_BODY_MAX].decode("utf-8", "ignore")
    return unquote_plus(data).replace("\\/", "/")


def creates(names, needles):
    """-> match(request): it is named like the one that sends, or it carries our own text."""
    def match(request):
        if request.method != "POST" or not _on_facebook(request.url):
            return False
        text = _sent_text(request)
        named = re.search(r"fb_api_req_friendly_name=([^&\s]+)", text)
        friendly = (named[1] if named else request.headers.get("x-fb-friendly-name", "")).lower()
        if any(name in friendly for name in names) or any(needle in text for needle in needles):
            return True
        return "/graphql" in request.url and not friendly      # nameless: it could be anything, so it counts
    return match


class Tap(Wire):
    """What leaves the page while posting, and the id Facebook answers with (``hint``)."""

    def __init__(self, page, names, needles):
        super().__init__(page, creates(names, needles))
        self.hint, self.answers = "", []
        self.finished, self.uploads = 0, []         # uploads: the ones still on their way

    def _events(self):
        return (("request", self._started), ("requestfinished", self._finished), ("requestfailed", self._failed))

    def __enter__(self):
        super().__enter__()
        for name, handler in self._events():
            self.page.on(name, handler)
        return self

    def __exit__(self, *_):
        super().__exit__()
        for name, handler in self._events():
            self.page.remove_listener(name, handler)

    @staticmethod
    def _is_upload(request):
        return request.method == "POST" and _on_facebook(request.url) and "upload" in request.url

    def _started(self, request):
        if self._is_upload(request):
            self.uploads.append(request)

    def _landed(self, request):
        self.uploads = [r for r in self.uploads if r != request]

    def _finished(self, request):
        """Read at once: when Facebook opens the next page, the answer is gone with this one."""
        self._landed(request)
        if request not in self.seen:
            return
        try:
            said = self._read(request.response().text())
        except Exception as exc:        # noqa: BLE001 - only a hint: the post is looked for either way
            said = "unread: " + str(exc)[:100]
        self.answers = (self.answers + [said])[-20:]        # Facebook's own complaint, or ""
        self.finished += 1

    def _read(self, body):
        payloads = answers_in(body) if len(body) <= _BODY_MAX else []
        self.hint = self.hint or next((i for p in payloads if (i := post_id_in(p))), "")
        return next((str(e.get("summary") or e.get("message") or "")[:200] for p in payloads
                     if isinstance(p, dict) for e in p.get("errors") or [] if isinstance(e, dict)), "")

    def _failed(self, request):
        self._landed(request)
        self.finished += request in self.seen

    @property
    def busy(self):
        """Something is still on its way: leaving the page now could cut it off."""
        return bool(self.uploads) or self.finished < len(self.seen)
