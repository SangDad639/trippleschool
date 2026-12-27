"""Meta AI in this program's own Chrome profile: who is signed in, and whether the box that makes
clips is there. Nothing is typed and nothing is sent, so no quota is used.

Ported from TB cdp_meta_ai.py (``_COMPOSER``, ``_STATE_JS``: the composer and the sign-in wall) and
TB cdp_login.py (``PROVIDERS["meta_ai"]``: the ``ecto_1_sess`` cookie, ``_META_AI_ACCOUNT_JS``).
"""
import re
from urllib.parse import urlsplit

from errors import ServiceError

NAME = "Meta AI"
URL = "https://www.meta.ai/"
AWAY_HOSTS = ()             # signing in through facebook.com / instagram.com may be watched
SETTLE_MS = 2500
SESSION_COOKIE = "ecto_1_sess"      # set only once a person has really signed in (TB, measured)
SIGNED_OUT = "Meta AI ยังไม่ได้เข้าสู่ระบบ กดเข้าสู่ระบบที่การ์ด Meta AI แล้วล็อกอินในหน้าต่าง Chrome"
NO_COMPOSER = "ไม่พบช่องพิมพ์ของ Meta AI ในบัญชีนี้ ลองเปิด meta.ai ในหน้าต่างของบัญชีนี้"
LIMIT = "Meta AI แจ้งว่าบัญชีนี้ใช้ครบโควตาแล้ว รอให้ Meta เปิดใหม่ หรือใช้บัญชีอื่น"
_LIMIT_WORDS = re.compile(r"out of credits|reached (?:your|the) (?:daily )?limit|limit reached|"
                          r"ถึงขีดจำกัด|ใช้ครบโควตา|เครดิตหมด", re.I)

_STATE_JS = r"""() => {
  const vis = el => { if (!el) return false; const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0; };
  const composer = document.querySelector('[data-testid="composer-input"][contenteditable="true"]');
  const loginish = [...document.querySelectorAll('a,button,[role="button"]')].some(b =>
    vis(b) && /^(log in|sign in|continue with (facebook|instagram)|เข้าสู่ระบบ)$/i
      .test((b.innerText || b.getAttribute('aria-label') || '').trim()));
  let name = '';
  const menu = document.querySelector('[data-testid="user-menu-button"]');
  if (menu) {
    for (const s of menu.querySelectorAll('span')) {
      const t = (s.innerText || s.textContent || '').replace(/\s+/g, ' ').trim();
      if (t && t.length <= 80) { name = t; break; }
    }
  }
  const banner = [...document.querySelectorAll('[role="alert"],[role="status"],[role="dialog"]')]
    .filter(vis).map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()).join(' ').slice(0, 600);
  return {url: location.href, composer: vis(composer), loginish, name, banner};
}"""


def _on_meta(url):
    host = urlsplit(str(url or "")).hostname or ""
    return host == "meta.ai" or host.endswith(".meta.ai")


def _has_session(page):
    return any(c["name"] == SESSION_COOKIE for c in page.context.cookies([URL]))


def signed_in(page):
    """True once this tab is meta.ai, signed in, with its composer showing."""
    if not _on_meta(page.url) or not _has_session(page):
        return False
    state = page.evaluate(_STATE_JS)
    return bool(state.get("composer")) and not state.get("loginish")


def verdict(state, has_session):
    """What one look at meta.ai says. Pure, so it is tested without Chrome."""
    if not _on_meta(state.get("url")) or not has_session or state.get("loginish"):
        raise ServiceError("login", SIGNED_OUT)
    name = re.sub(r"\s+", " ", str(state.get("name") or "")).strip()[:80]
    if not state.get("composer"):
        make = dict(ok=False, reason=NO_COMPOSER)
    elif _LIMIT_WORDS.search(str(state.get("banner") or "")):
        make = dict(ok=False, reason=LIMIT, kind="credit")
    else:
        make = dict(ok=True, reason="")
    # No owner: the shown name is too weak an identity to hold an account on (it can be renamed).
    return dict(name=name, checks=dict(signedIn=dict(ok=True, reason=""), make=make))


def inspect(page, progress, cancel=None):
    if not _on_meta(page.url):
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(SETTLE_MS)
    return verdict(page.evaluate(_STATE_JS), _has_session(page))


def merge(account, found):
    return dict(found)
