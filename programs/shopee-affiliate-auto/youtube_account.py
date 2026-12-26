"""YouTube in this program's own Chrome profile: the signed-in Google account, its channels, and
whether YouTube Studio opens for the channel this account posts to. Nothing is uploaded or changed.

Ported from TB cdp_login.py (``PROVIDERS["youtube"]``: the ``LOGIN_INFO`` cookie; ``_YOUTUBE_ACCOUNT_JS``:
the signed-in InnerTube call with a SAPISIDHASH header) and TB youtube_session.py (the cookie names).
Google's own sign-in page is never watched by the program (``AWAY_HOSTS``): TB found that Google
refuses a sign-in while a debugger is attached to it.
"""
import re
from urllib.parse import urlsplit

from errors import ServiceError

NAME = "YouTube"
URL = "https://www.youtube.com/"
STUDIO_URL = "https://studio.youtube.com/"
AWAY_HOSTS = ("accounts.google.com",)
SETTLE_MS = 3000
SESSION_COOKIE = "LOGIN_INFO"       # on .youtube.com only while signed in (TB, measured)
SIGNED_OUT = "YouTube ยังไม่ได้เข้าสู่ระบบ กดเข้าสู่ระบบที่การ์ด YouTube แล้วล็อกอินในหน้าต่าง Chrome"
NO_CHANNEL = "บัญชี Google นี้ยังไม่มีช่อง YouTube สร้างช่องก่อน แล้วกดเข้าสู่ระบบอีกครั้ง"
UNREAD = "ยังอ่านรายชื่อช่องไม่ได้ กดเข้าสู่ระบบอีกครั้ง"
NO_STUDIO = "เปิด YouTube Studio ของช่องนี้ไม่ได้ กดเข้าสู่ระบบอีกครั้ง"

# -> {loggedIn, email, channels: [{id, name, handle, selected}]}. Any failure answers what it knows.
CHANNELS_JS = r"""async () => {
  const txt = o => !o ? '' : typeof o === 'string' ? o : o.simpleText ||
    (Array.isArray(o.runs) ? o.runs.map(r => (r && r.text) || '').join('') : '');
  const all = (root, pred) => { const out = []; (function w(n) { if (!n || typeof n !== 'object') return;
    if (pred(n)) out.push(n); for (const k in n) { try { w(n[k]); } catch (e) {} } })(root); return out; };
  const cookie = n => { for (const p of document.cookie.split('; '))
    if (p.indexOf(n + '=') === 0) return decodeURIComponent(p.slice(n.length + 1)); return ''; };
  const cfg = k => window.ytcfg && ytcfg.get ? ytcfg.get(k) : undefined;
  const out = {loggedIn: !!cfg('LOGGED_IN'), email: '', channels: []};
  if (!out.loggedIn) return out;
  try {
    const origin = 'https://www.youtube.com';
    const key = cfg('INNERTUBE_API_KEY'), context = cfg('INNERTUBE_CONTEXT');
    if (!key || !context) return out;
    const headers = {'Content-Type': 'application/json', 'X-Goog-AuthUser': String(cfg('SESSION_INDEX') || 0),
                     'X-Origin': origin};
    const sid = cookie('SAPISID') || cookie('__Secure-3PAPISID') || cookie('__Secure-1PAPISID');
    if (sid) {
      const ts = Math.floor(Date.now() / 1000);
      const buf = await crypto.subtle.digest('SHA-1', new TextEncoder().encode(ts + ' ' + sid + ' ' + origin));
      headers.Authorization = 'SAPISIDHASH ' + ts + '_' +
        [...new Uint8Array(buf)].map(b => ('0' + b.toString(16)).slice(-2)).join('');
    }
    const ask = async (path, body) => {
      const r = await fetch('/youtubei/v1/' + path + '?key=' + encodeURIComponent(key) + '&prettyPrint=false',
        {method: 'POST', credentials: 'include', headers, body: JSON.stringify({context, ...body})});
      return r.ok ? r.json() : null;
    };
    const menu = await ask('account/account_menu', {});
    const header = menu && all(menu, n => n.email && n.accountName)[0];
    if (header) out.email = txt(header.email);
    const list = await ask('account/accounts_list',
      {requestType: 'ACCOUNTS_LIST_REQUEST_TYPE_CHANNEL_SWITCHER', callCircumstance: 'SWITCHING_USERS_FULL'});
    const items = [...(list ? all(list, n => n.accountName && 'isSelected' in n) : []),
                   ...(menu ? all(menu, n => n.accountName) : [])];
    for (const item of items) {
      const browse = all(item, n => typeof n.browseId === 'string' && n.browseId.indexOf('UC') === 0)[0];
      // Not measured: the switcher's entries are said to carry the channel id without its "UC" here.
      const token = all(item, n => /^[\w-]{22}$/.test(n.clientCacheKey || ''))[0];
      out.channels.push({id: browse ? browse.browseId : token ? 'UC' + token.clientCacheKey : '', name: txt(item.accountName),
                         handle: txt(item.channelHandle), selected: item.isSelected === true});
    }
  } catch (e) {}
  return out;
}"""

_CHANNEL_ID = re.compile(r"UC[0-9A-Za-z_-]{20,}")


def _on_youtube(url):
    host = urlsplit(str(url or "")).hostname or ""
    return host == "youtube.com" or host.endswith(".youtube.com")


def signed_in(page):
    if not _on_youtube(page.url):
        return False
    if not any(c["name"] == SESSION_COOKIE for c in page.context.cookies([URL])):
        return False
    return bool(page.evaluate("() => !!(window.ytcfg && ytcfg.get && ytcfg.get('LOGGED_IN'))"))


def channels_from(data):
    """One entry per channel, the selected one marked. Pure, so it is tested without Chrome. A channel listed
    a second time without its id (the menu's own header) is the one with the same handle, not another."""
    found = {}
    for item in sorted(data.get("channels") or [], key=lambda i: not _CHANNEL_ID.fullmatch(str(i.get("id") or ""))):
        name = re.sub(r"\s+", " ", str(item.get("name") or "")).strip()[:80]
        handle = str(item.get("handle") or "").strip()[:80]
        ident = str(item.get("id") or "")
        key = ident if _CHANNEL_ID.fullmatch(ident) else next(
            (k for k, c in found.items() if handle and c["handle"] == handle), handle or name)
        if not key or not name:
            continue
        entry = found.setdefault(key, dict(id=key, name=name, handle=handle, selected=False))
        entry["selected"] = entry["selected"] or item.get("selected") is True
    channels = list(found.values())
    if len(channels) == 1:
        channels[0]["selected"] = True      # a Google account with one channel always posts to it
    return channels


def studio_reason(url):
    """Why Studio did not open for this channel, from where the page ended up ("" when it did)."""
    parts = urlsplit(str(url or ""))
    if (parts.hostname or "") == "accounts.google.com":
        return SIGNED_OUT
    if "create_channel" in parts.path or "channel_switcher" in parts.path:
        return NO_CHANNEL
    return "" if (parts.hostname or "") == "studio.youtube.com" else NO_STUDIO


def inspect(page, progress, cancel=None):
    if not _on_youtube(page.url) or (urlsplit(page.url).hostname or "") == "studio.youtube.com":
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(SETTLE_MS)
    data = page.evaluate(CHANNELS_JS) or {}
    if not data.get("loggedIn"):
        raise ServiceError("login", SIGNED_OUT)
    channels = channels_from(data)
    chosen = next((c for c in channels if c["selected"]), None)
    studio = ""
    if chosen:
        if cancel and cancel.is_set():
            raise InterruptedError()
        page.goto(STUDIO_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(SETTLE_MS)
        studio = studio_reason(page.url)
        if studio == SIGNED_OUT:
            raise ServiceError("login", SIGNED_OUT)
        opened = re.search(r"/channel/(UC[0-9A-Za-z_-]{20,})", urlsplit(page.url).path)
        if opened and not _CHANNEL_ID.fullmatch(chosen["id"]):      # posting asks for a channel by its id
            chosen["id"] = opened[1]
    email = str(data.get("email") or "").strip()[:120]
    return dict(name=chosen["name"] if chosen else email, owner=email, channels=channels,
                studio=studio, checks=dict(signedIn=dict(ok=True, reason="")))


def merge(account, found):
    """The channel this account posts to is the one chosen at the first check. A later check that
    finds it gone, or another channel open, holds posting only; the sign-in itself still counts."""
    values = {k: v for k, v in found.items() if k not in ("channels", "studio")}
    channels = found.get("channels")
    if channels is None:
        return values
    open_now = next((c for c in channels if c["selected"]), None)
    saved = account.get("channel") or {}
    post = dict(ok=True, reason="")
    if not channels:
        post = dict(ok=False, reason=UNREAD if saved else NO_CHANNEL)
    elif not saved:
        if open_now:
            values["channel"] = dict(id=open_now["id"], name=open_now["name"])
        else:
            post = dict(ok=False, reason="เลือกช่องที่จะโพสต์ใน YouTube ก่อน แล้วกดเข้าสู่ระบบอีกครั้ง")
    elif not any(c["id"] == saved["id"] for c in channels):
        post = dict(ok=False, reason=f"ไม่พบช่อง {saved.get('name') or saved['id']} ในบัญชีนี้แล้ว")
    elif not open_now or open_now["id"] != saved["id"]:
        post = dict(ok=False, reason=f"ช่องที่เปิดอยู่ไม่ใช่ {saved.get('name') or saved['id']} สลับช่องใน YouTube "
                                     "แล้วกดเข้าสู่ระบบอีกครั้ง")
    if post["ok"] and found.get("studio"):
        post = dict(ok=False, reason=found["studio"])
    if open_now:
        values["openChannel"] = dict(id=open_now["id"], name=open_now["name"], problem=found.get("studio") or "")
    if channels:
        values["channels"] = [dict(id=c["id"], name=c["name"], handle=c.get("handle", "")) for c in channels]
    values["checks"] = dict(values.get("checks") or {}, post=post)
    return values


def post_problem(account, channel_id):
    """``(reason, kind)`` why the chosen channel cannot be posted to now, or ``("", "")``. Another channel being
    open is not a reason here: youtube_publish.py opens the chosen one in Studio and makes sure of it."""
    if not any(c["id"] == channel_id for c in account.get("channels") or []):
        return "ไม่พบช่องที่เลือกในบัญชีนี้แล้ว เลือกช่องใหม่ในหน้า Flow", "target"
    opened = account.get("openChannel") or {}
    return (opened["problem"], "technical") if opened.get("id") == channel_id and opened.get("problem") else ("", "")
