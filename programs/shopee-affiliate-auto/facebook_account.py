"""Facebook in this program's own Chrome profile: the real account name and the Pages it manages.
Only reads pages; nothing is posted, liked or switched.

Ported from TB cdp_login.py (``PROVIDERS["facebook"]``: the ``c_user`` cookie, ``_FACEBOOK_ACCOUNT_JS``),
TB facebook_cdp_dom.py (``_DISCOVER_JS``, ``_PAGE_IDENTITY_JS``, ``pick_page_profile_id``, ``vanity_*``)
and Thaimart affiliate-link-post/facebook_pages.py (scrolling the Page list, ``normalize_pages``).
TB's password capture is deliberately not ported: this program never reads a password.
"""
import json
import re
from urllib.parse import urlsplit

from errors import ServiceError

NAME = "Facebook"
URL = "https://www.facebook.com/"
PAGES_URL = "https://www.facebook.com/pages/?category=your_pages"
AWAY_HOSTS = ()
SETTLE_MS = 2500
SIGNED_OUT = "Facebook ยังไม่ได้เข้าสู่ระบบ กดเข้าสู่ระบบที่การ์ด Facebook แล้วล็อกอินในหน้าต่าง Chrome"
NO_PAGES = "บัญชีนี้ยังไม่มีเพจที่ดูแล สร้างหรือขอสิทธิ์เพจก่อน แล้วกดอัปเดตเพจ"
UNREAD = "ยังอ่านรายชื่อเพจไม่ได้ กดอัปเดตเพจอีกครั้ง"
MORE_ROUNDS, MAX_ROUNDS = 12, 90
_LOGIN_URL = re.compile(r"/(?:login|checkpoint|signin)(?:[/?.]|$)")
_FB_HOSTS = {"www.facebook.com", "facebook.com", "web.facebook.com", "m.facebook.com"}

ACCOUNT_JS = r"""() => {
  const clean = s => String(s || '').replace(/\s+/g, ' ').trim();
  try {
    for (const s of document.querySelectorAll('script')) {
      const t = s.textContent || '';
      if (t.indexOf('CurrentUserInitialData') < 0) continue;
      const m = t.match(/"NAME"\s*:\s*"((?:[^"\\]|\\.)*)"/) || t.match(/"SHORT_NAME"\s*:\s*"((?:[^"\\]|\\.)*)"/);
      if (m && m[1]) { const n = clean(JSON.parse('"' + m[1] + '"')); if (n) return n; }
    }
  } catch (e) {}
  const a = document.querySelector('a[href*="/me/"],a[href*="profile.php"]');
  const label = a ? clean(a.getAttribute('aria-label') || a.textContent) : '';
  return label.length <= 80 ? label : '';
}"""

SCROLL_JS = """() => {
  let moved=false;
  for(const e of document.querySelectorAll('[role=main], [role=main] div, [role=dialog] div')){
    const s=getComputedStyle(e);
    if(e.scrollHeight>e.clientHeight+100 && /auto|scroll/.test(s.overflowY)){
      const before=e.scrollTop;
      e.scrollTop+=Math.max(600,e.clientHeight-100);
      moved=moved||e.scrollTop>before;
    }
  }
  const before=window.scrollY;
  window.scrollBy(0,900);
  const more=[...document.querySelectorAll('[role=main] [role=button],[role=main] button')].find(e=>
    /^(โหลดเพิ่มเติม|Load more)$/i.test((e.innerText||e.getAttribute('aria-label')||'').trim())
    && e.offsetParent!==null && e.getAttribute('aria-disabled')!=='true');
  if(more)more.click();
  return {moved:moved||window.scrollY>before,more:!!more,
    loading:!!document.querySelector('[role=main] [role=progressbar],[role=main] [aria-busy=true],[role=dialog] [role=progressbar]')};
}"""

PICTURES_JS = r"""() => {
  const images={};
  for(const a of document.querySelectorAll('a[href]')){
    const img=a.querySelector('img,image');
    const src=img?.currentSrc||img?.src||img?.getAttribute('xlink:href')||img?.getAttribute('href');
    if(typeof src!=='string')continue;
    const u=new URL(a.href,location.href);
    const key=u.searchParams.get('id')||u.pathname.match(/(?:-|\/)(\d{6,})\/?$/)?.[1]||u.pathname.split('/')[1];
    if(key)images[key]=src;
  }
  return images;
}"""

# Every anchor classified by its URL shape, the one thing Facebook cannot casually change (TB).
_DISCOVER_JS = r"""(function(){
  var out = [], idx = {};
  var picOf = function(a){
    if(!a || !a.querySelector) return '';
    var img = a.querySelector('img[src]');
    var src = img ? img.getAttribute('src') : '';
    if(!src){
      var im = a.querySelector('image');
      if(im) src = im.getAttribute('xlink:href') || im.getAttribute('href') || '';
    }
    return /^https:\/\/[^\/?#]*(fbcdn\.net|facebook\.com)\//i.test(src || '') ? src : '';
  };
  var add = function(kind, id, name, pic){
    if(!id) return;
    var key = kind + ':' + id;
    var have = idx[key];
    if(have){
      if(!have.name && name) have.name = name;
      if(!have.picture && pic) have.picture = pic;
      return;
    }
    var item = {kind: kind, id: String(id), name: name};
    if(pic) item.picture = pic;
    idx[key] = item;
    out.push(item);
  };
  var nameOf = function(a){
    var t = (a.innerText || '').trim();
    t = String(t).split('\n')[0];                              // rows put status on line 2
    t = t.replace(/\s*[·|-]?\s*Last active.*$/i, '');           // EN activity suffix
    t = t.replace(/\s*[·|-]?\s*(ใช้งานล่าสุด|ออนไลน์อยู่).*$/, '');  // TH
    t = t.replace(/\s*[·|-]?\s*\d+\s*(members|สมาชิก).*$/i, '');
    t = t.replace(/\s+/g,' ').trim().slice(0,80);
    if(!t) return '';
    if(/^\d+$/.test(t)) return '';
    if(/^\d+\s*(notifications?|unread|messages?|การแจ้งเตือน|ข้อความ)/i.test(t)) return '';
    if(/^(notifications?|messages?|inbox|home|edit|settings|menu|see all|view group|view page|join|joined|ดูทั้งหมด|หน้าแรก|แก้ไข|ตั้งค่า|กล่องข้อความ|การแจ้งเตือน|ดูกลุ่ม|เข้าร่วม)$/i.test(t)) return '';
    return t;
  };
  var lastPageKey = '';
  var RESERVED = __RESERVED__;
  var usernameOf = function(href){
    var m = href.match(/^(?:https?:\/\/(?:www\.|web\.|m\.)?facebook\.com)?\/([^\/?#]+)\/?(?:[?#]|$)/i);
    if(!m) return '';
    var slug = m[1];
    if(!/^[A-Za-z0-9.\-]{2,80}$/.test(slug) || !/[A-Za-z]/.test(slug)) return '';
    if(/\.php$/i.test(slug) || RESERVED.indexOf(slug.toLowerCase()) >= 0) return '';
    return slug;
  };
  var slugKey = function(s){ return s.toLowerCase().replace(/[^0-9a-z]/g, ''); };  // = vanity_key
  var pending = null;  // {slug, key, name}: a username link waiting for its row's asset_id link
  var links = document.querySelectorAll('a[href]');
  for(var i=0;i<links.length && out.length<200;i++){
    var a = links[i];
    var href = a.getAttribute('href') || '';
    var label = nameOf(a);
    var m;
    if((m = href.match(/\/groups\/(\d{6,})/))) {
      add('group', m[1], label, picOf(a)); lastPageKey=''; pending=null; continue;
    }
    if((m = href.match(/profile\.php\?id=(\d{6,})/))
       || (m = href.match(/\/pages\/[^\/]+\/(\d{6,})/))
       || (m = href.match(/^(?:https?:\/\/(?:www\.|web\.|m\.)?facebook\.com)?\/p\/[^\/?#]*-(\d{6,})\/?(?:[?#]|$)/i))) {
      add('page', m[1], label, picOf(a));
      lastPageKey = 'page:' + m[1];
      pending = null;
      continue;
    }
    if((m = href.match(/[?&]asset_id=(\d{6,})/))) {
      var cur = lastPageKey ? idx[lastPageKey] : null;
      if(cur) {
        if(!cur.assetId) cur.assetId = m[1];
      } else if(pending) {
        var key = 'page:@' + pending.key;
        if(!idx[key]) {
          var item = {kind: 'page', id: '', vanity: pending.slug, name: pending.name, assetId: m[1]};
          if(pending.pic) item.picture = pending.pic;
          idx[key] = item;
          out.push(item);
        }
        lastPageKey = key;
        pending = null;
      }
      continue;
    }
    var slug = usernameOf(href);
    if(slug) {
      var k = slugKey(slug);
      var seen = idx['page:@' + k];
      if(seen) {
        if(!seen.name && label) seen.name = label;
        if(!seen.picture && picOf(a)) seen.picture = picOf(a);
        lastPageKey = 'page:@' + k;
        pending = null;
        continue;
      }
      if(pending && pending.key === k) {
        if(!pending.name && label) pending.name = label;
        if(!pending.pic) pending.pic = picOf(a);
      }
      else pending = {slug: slug, key: k, name: label, pic: picOf(a)};
      lastPageKey = '';
    }
  }
  return JSON.stringify(out);
})()"""

_RESERVED_ROUTES = (
    "about", "ads", "adsmanager", "apps", "bookmarks", "business", "careers", "checkpoint",
    "community", "composer", "creatorstudio", "dating", "developers", "dialog", "events",
    "feeds", "friends", "fundraisers", "games", "gaming", "groups", "hashtag", "help", "home",
    "insights", "jobs", "latest", "legal", "lite", "live", "login", "logout", "marketplace",
    "me", "media", "memories", "messages", "notifications", "offers", "page", "pages",
    "payments", "people", "permalink", "photo", "photos", "places", "plugins", "policies",
    "privacy", "profile", "recover", "reel", "reels", "saved", "search", "settings", "share",
    "sharer", "stories", "story", "terms", "video", "videos", "watch",
)
DISCOVER_JS = _DISCOVER_JS.replace("__RESERVED__", json.dumps(list(_RESERVED_ROUTES)))

PAGE_IDENTITY_JS = r"""() => {
  const out = {href: String(location.href || ''), canonical: '', meta: [], route: []};
  const c = document.querySelector('link[rel="canonical"]');
  if (c) out.canonical = c.getAttribute('href') || '';
  if (!out.canonical) {
    const og = document.querySelector('meta[property="og:url"]');
    if (og) out.canonical = og.getAttribute('content') || '';
  }
  for (const m of document.querySelectorAll('meta[property="al:android:url"],meta[property="al:ios:url"]')) {
    const id = (m.getAttribute('content') || '').match(/^fb:\/\/profile\/(\d{6,})/);
    if (id && out.meta.indexOf(id[1]) < 0) out.meta.push(id[1]);
  }
  const h = document.documentElement ? (document.documentElement.innerHTML || '') : '';
  const seen = {};
  const keep = (id, vanity) => {
    if (seen[id + '|' + vanity] || out.route.length >= 20) return;
    seen[id + '|' + vanity] = 1; out.route.push([id, vanity]);
  };
  let r;
  const idFirst = /"userID":"(\d{6,})","userVanity":"((?:[^"\\]|\\.)*)"/g;
  while ((r = idFirst.exec(h))) keep(r[1], r[2]);
  const vanityFirst = /"userVanity":"((?:[^"\\]|\\.)*)","userID":"(\d{6,})"/g;
  while ((r = vanityFirst.exec(h))) keep(r[2], r[1]);
  return JSON.stringify(out);
}"""

_USERNAME_RE = re.compile(r"[A-Za-z0-9.\-]{2,80}")
_PROFILE_ID_RE = re.compile(r"[0-9]{6,}")
_PICTURE = re.compile(r"^https://(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)/", re.I)


def vanity_key(slug):
    return re.sub(r"[^0-9a-z]", "", str(slug or "").lower())


def vanity_url(slug):
    slug = str(slug or "")
    return f"https://www.facebook.com/{slug}/" if _USERNAME_RE.fullmatch(slug) else ""


def _address_key(url):
    path = urlsplit(str(url or "")).path
    return vanity_key(next((p for p in path.split("/") if p), ""))


def pick_page_profile_id(evidence, slug, *, viewer=""):
    """The numeric profile id of the page ``slug`` names, or "" when the evidence is not certain.
    Two different ids mean no id: a guessed one would put a post under the wrong page."""
    want = vanity_key(slug)
    if not want or not isinstance(evidence, dict):
        return ""
    ids = set()
    for pair in evidence.get("route") if isinstance(evidence.get("route"), list) else []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and vanity_key(pair[1]) == want:
            ids.add(str(pair[0]))
    if want in (_address_key(evidence.get("href")), _address_key(evidence.get("canonical"))):
        meta = evidence.get("meta")
        ids.update(str(x) for x in (meta if isinstance(meta, list) else []))
    ids = {i for i in ids if _PROFILE_ID_RE.fullmatch(i) and i.strip("0")}
    if (viewer and viewer in ids) or len(ids) != 1:
        return ""
    return ids.pop()


def clean_name(name):
    if not isinstance(name, str):
        return ""
    name = re.sub(r"\s+", " ", name).strip()
    if re.search(r"ยังไม่ได้อ่าน.*ติดตามคุณ|unread.*follow(?:ed|ing)? you", name, re.I):
        return ""           # a notification's recipient link is not a managed Page
    return name[:120]


def normalize_pages(rows, owner=""):
    found = {}
    for row in rows:
        identifier, name = str(row.get("id", "")), clean_name(row.get("name"))
        if not identifier.isdigit() or identifier == owner or not name:
            continue
        item = dict(id=identifier, name=name)
        picture = row.get("picture", "")
        if isinstance(picture, str) and _PICTURE.match(picture):
            item["picture"] = picture
        found[identifier] = item
    return list(found.values())


def owner_of(page):
    """The signed-in person's user id, from the ``c_user`` cookie ("" when signed out)."""
    return next((c["value"] for c in page.context.cookies([URL]) if c["name"] == "c_user"), "")


def _on_facebook(url):
    return (urlsplit(str(url or "")).hostname or "") in _FB_HOSTS


def signed_in(page):
    if not _on_facebook(page.url) or _LOGIN_URL.search(urlsplit(page.url).path) or not owner_of(page):
        return False
    return not page.locator('input[type="password"]:visible').count()


def _resolve(page, slug, owner):
    """Open a page known only by its username, to read its numeric id. "" when not certain."""
    from playwright.sync_api import Error as PlaywrightError
    url = vanity_url(slug)
    if not url:
        return ""
    tab = page.context.new_page()
    try:
        tab.goto(url, wait_until="domcontentloaded", timeout=40000)
        tab.wait_for_timeout(1600)
        if not _on_facebook(tab.url) or _LOGIN_URL.search(urlsplit(tab.url).path):
            return ""
        return pick_page_profile_id(json.loads(tab.evaluate(PAGE_IDENTITY_JS)), slug, viewer=owner)
    except (ValueError, PlaywrightError):
        return ""
    finally:
        if not tab.is_closed():
            tab.close()


def read_pages(page, owner, resolved):
    pictures = page.evaluate(PICTURES_JS) or {}
    found = []
    for row in json.loads(page.evaluate(DISCOVER_JS)):
        if row.get("kind") != "page":
            continue
        identifier, slug = row.get("id"), row.get("vanity")
        if not identifier and slug:
            identifier = resolved.setdefault(slug, "")     # looked up after the list, not while scrolling
        found.append(dict(id=str(identifier or ""), name=row.get("name", ""),
                          picture=row.get("picture") or pictures.get(str(identifier)) or pictures.get(slug, "")))
    return normalize_pages(found, owner)


def collect_pages(page, owner, progress=lambda status: None, cancel=None, *, resolve=_resolve):
    """Scroll the "your Pages" list until it stops growing. -> pages, whether the list ended, how many
    usernames could not be turned into an id. An empty result is returned, never raised."""
    found, resolved, stable, ended = {}, {}, 0, False
    for _ in range(MAX_ROUNDS):
        if cancel and cancel.is_set():
            raise InterruptedError()
        before = len(found)
        for item in read_pages(page, owner, resolved):
            found.setdefault(item["id"], {}).update(item)
        progress("pages:" + str(len(found)))
        scroll = page.evaluate(SCROLL_JS)
        stable = stable + 1 if len(found) == before else 0
        if stable >= 5 and not scroll["moved"] and not scroll["loading"]:
            if not scroll.get("more"):
                ended = True
                break
            if stable >= MORE_ROUNDS:
                break       # the button stays but brings nothing: not proven complete
        page.wait_for_timeout(900)
    for slug in list(resolved):
        if cancel and cancel.is_set():
            raise InterruptedError()
        resolved[slug] = resolve(page, slug, owner)
    if any(resolved.values()):
        for item in read_pages(page, owner, resolved):
            found.setdefault(item["id"], {}).update(item)
    return dict(pages=list(found.values()), pagesScanComplete=ended,
                pagesUnresolved=sum(not v for v in resolved.values()))


def inspect(page, progress, cancel=None):
    owner = owner_of(page)
    if not owner:
        raise ServiceError("login", SIGNED_OUT)
    if not _on_facebook(page.url) or urlsplit(page.url).path not in ("", "/"):
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(SETTLE_MS)
    name = clean_name(page.evaluate(ACCOUNT_JS))[:80]
    page.goto(PAGES_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(SETTLE_MS)
    if _LOGIN_URL.search(urlsplit(page.url).path):
        raise ServiceError("login", SIGNED_OUT)
    listed = collect_pages(page, owner, progress, cancel)
    return dict(name=name, owner=owner, checks=dict(signedIn=dict(ok=True, reason="")), **listed)


def merge(account, found):
    """What to save after a check. A list that could not be read keeps the Pages known before; a list
    read to its end also says which Pages are gone, so only Rows using those are held."""
    values = {k: v for k, v in found.items() if k != "pages"}
    before = account.get("pages") or []
    pages = found.get("pages")
    if pages is None:                   # an older connector that does not list Pages at all
        return values
    if not pages:
        values["checks"] = dict(values.get("checks") or {}, post=dict(ok=False, reason=UNREAD if before else NO_PAGES))
        return values
    listed = {p["id"] for p in pages}
    if found.get("pagesScanComplete") is False:    # not proven complete: nothing is called gone
        values["pages"] = [p for p in before if p["id"] not in listed] + pages
    else:
        values["pages"] = pages
        gone = {p["id"]: p for p in (account.get("pagesGone") or []) + before if p["id"] not in listed}
        values["pagesGone"] = [dict(id=p["id"], name=p.get("name", "")) for p in gone.values()][-100:]
    values["checks"] = dict(values.get("checks") or {}, post=dict(ok=True, reason=""))
    return values


def page_reason(account, page_id):
    """Why a Row's Page cannot be posted to right now ("" when it can)."""
    if not page_id:
        return "ยังไม่ได้เลือกเพจ"
    gone = next((p for p in account.get("pagesGone") or [] if p["id"] == page_id), None)
    if gone:
        return f"ไม่พบเพจ {gone.get('name') or page_id} ในบัญชีนี้แล้ว เลือกเพจใหม่ในหน้า Flow"
    if not any(p["id"] == page_id for p in account.get("pages") or []):
        return "เพจที่เลือกไม่อยู่ในบัญชีนี้ เลือกเพจใหม่ในหน้า Flow"
    return ""
