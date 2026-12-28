"""Read back Facebook posts and retain create-response hints without resubmitting."""
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import re
import time
import unicodedata
from urllib.parse import parse_qs, parse_qsl, urlsplit, urlunsplit


HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com"}
RESERVED_PAGES = {"profile.php", "home.php", "home", "watch", "reel", "reels", "groups",
                  "pages", "search", "settings", "stories", "photo", "photo.php",
                  "permalink.php", "story.php", "notifications", "marketplace"}


def normalize(value):
    return " ".join(unicodedata.normalize("NFC", str(value or "")).split())


def affiliate_link_matches(href, expected):
    """Ignore Facebook's click id, while retaining product and affiliate identity."""
    from thaimart_affiliate import valid_affiliate_link

    if not isinstance(href, str) or not valid_affiliate_link(expected):
        return False
    try:
        target = urlsplit(href)
        if target.hostname in HOSTS | {"l.facebook.com", "lm.facebook.com"}:
            if (target.scheme != "https" or target.username or target.password
                    or target.port not in (None, 443) or target.path != "/l.php"):
                return False
            destinations = parse_qs(target.query, keep_blank_values=True).get("u", [])
            if len(destinations) != 1:
                return False
            href = destinations[0]
        if not valid_affiliate_link(href):
            return False

        def identity(value):
            parsed = urlsplit(value.strip())
            query = sorted((key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                           if key != "fbclid")
            return parsed.hostname, parsed.path, query, parsed.fragment

        return identity(href) == identity(expected)
    except ValueError:
        return False


def profile_aliases(page, page_id):
    """Bind aliases only from the Page profile deliberately opened by the caller."""
    urls = page.evaluate("""() => [location.href,
        document.querySelector('link[rel="canonical"]')?.href,
        document.querySelector('meta[property="og:url"]')?.content].filter(Boolean)""")
    aliases = {str(page_id)}
    if not isinstance(urls, list):
        return sorted(aliases)
    for value in urls:
        if not isinstance(value, str):
            continue
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.hostname not in HOSTS or parsed.username
                or parsed.password or parsed.port not in (None, 443)):
            continue
        alias = parsed.path.strip("/")
        if (re.fullmatch(r"[A-Za-z0-9.]+", alias) and alias.lower() not in RESERVED_PAGES
                and (not alias.isdigit() or alias == str(page_id))):
            aliases.add(alias)
    return sorted(aliases)


def post_url(value, page_id=None, *, post_only=False, video=False):
    if not isinstance(value, str):
        raise ValueError("ยังอ่านลิงก์โพสต์ไม่ได้")
    if value.startswith("/") and not value.startswith("//"):
        value = "https://www.facebook.com" + value
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS
            or parsed.username or parsed.password or parsed.port not in (None, 443)):
        raise ValueError("ลิงก์โพสต์ไม่ถูกต้อง")
    query = parse_qs(parsed.query)
    match = re.fullmatch(r"/([^/]+)/(?:posts|permalink)/([A-Za-z0-9_]+)/?", parsed.path)
    if video and re.fullmatch(r"/reels?/[0-9]+/?", parsed.path):
        return "https://www.facebook.com/reel/" + parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if video and not match:
        match = re.fullmatch(r"/([^/]+)/videos/([0-9]+)/?", parsed.path)
    if match:
        if page_id and match[1].isdigit() and match[1] != str(page_id):
            raise ValueError("ลิงก์โพสต์เป็นของเพจอื่น")
    elif parsed.path.rstrip("/") in {"/permalink.php", "/story.php"}:
        if len(query.get("story_fbid", [])) != 1 or not re.fullmatch(r"[A-Za-z0-9_]+", query["story_fbid"][0]):
            raise ValueError("ยังยืนยันลิงก์โพสต์ไม่ได้")
        if page_id and query.get("id") != [str(page_id)]:
            raise ValueError("ลิงก์โพสต์เป็นของเพจอื่น")
    elif parsed.path.rstrip("/") in {"/photo.php", "/photo"} and not post_only:
        if len(query.get("fbid", [])) != 1 or not query["fbid"][0].isdigit():
            raise ValueError("ยังยืนยันลิงก์ภาพโพสต์ไม่ได้")
    else:
        raise ValueError("ยังยืนยันลิงก์โพสต์ไม่ได้")
    # Fragments and tracking values do not distinguish a post.
    if match:
        return urlunsplit(("https", "www.facebook.com", parsed.path.rstrip("/"), "", ""))
    keep = ("story_fbid", "id") if "story_fbid" in query else ("fbid",)
    from urllib.parse import urlencode
    return "https://www.facebook.com" + parsed.path + "?" + urlencode({key: query[key][0] for key in keep if key in query})


def choose_candidate(items, page_id, marker, caption, *, post_only=False, video=False):
    """No match and ambiguous matches both fail closed."""
    if not isinstance(items, list):
        return None
    found = {}
    evidence = "hasVideo" if video else "hasImage"
    for item in items:
        if not isinstance(item, dict) or item.get("author") != str(page_id) or item.get(evidence) is not True:
            continue
        text = normalize(item.get("text"))
        if not re.search(r"(?<![A-Za-z0-9_])" + re.escape(marker) + r"(?![A-Za-z0-9_])", text):
            continue
        if normalize(caption) not in text:
            continue
        try:
            url = post_url(item.get("url"), page_id, post_only=post_only, video=video)
        except ValueError:
            continue
        found.setdefault(url, {**item, "url": url})
    if len(found) > 1:
        raise RuntimeError("พบโพสต์ที่ตรงกับงานมากกว่าหนึ่งรายการ จึงรอตรวจสอบก่อน")
    return next(iter(found.values()), None)


# The message, its author and photo must share the same post container. A comment's
# nested role=article cannot stand in for the post, and the navigation is excluded.
_VISIBLE_TEXT_JS = r"""
 const richText=node=>{
  if(node.nodeType===Node.TEXT_NODE)return node.nodeValue||'';
  if(node.nodeType!==Node.ELEMENT_NODE)return '';
  const style=getComputedStyle(node);
  if(style.display==='none'||style.visibility==='hidden'||style.visibility==='collapse')return '';
  if(node.tagName==='IMG')return node.getAttribute('alt')||'';
  if(node.tagName==='BR')return '\n';
  if(node.getAttribute('role')==='img'&&!node.textContent)return node.getAttribute('aria-label')||'';
  const value=[...node.childNodes].map(richText).join('');
  return value+(/^(block|flex|grid|list-item|table-row)$/.test(style.display)?'\n':'');
 };
"""

READ_POSTS = r"""({marker,pageId,aliases=[],postOnly=false,video=false}) => {
 __VISIBLE_TEXT__
 const shown=e=>!!e&&e.getClientRects().length&&!e.closest('[role="navigation"],[role="banner"]');
 const idFrom=a=>{
  try{const u=new URL(a.href);if(!['facebook.com','www.facebook.com','m.facebook.com'].includes(u.hostname))return '';
   return u.pathname==='/profile.php'?u.searchParams.get('id')||'':u.pathname.replace(/^\/|\/$/g,'');
  }catch{return ''}
 };
 const isPost=a=>/\/(posts|permalink)\/|[?&](story_fbid|fbid)=/.test(a.href);
 const messages=[...document.querySelectorAll('[data-ad-preview="message"],[data-ad-comet-preview="message"],[data-testid="post_message"]')];
 const candidates=[];
 for(const message of messages){
  const messageText=richText(message);
  if(!shown(message)||messageText.indexOf(marker)<0)continue;
  const comment=message.closest('[aria-label^="Comment by"],[aria-label^="ความคิดเห็นโดย"]');
  if(comment)continue;
  let root=message;
  for(let level=0;root&&level<15;level++,root=root.parentElement){
   if(root===document.body||root.querySelector('[role="navigation"],[role="banner"]'))break;
   const nested=a=>{const article=a.closest('[role="article"]');return article&&article!==root&&!article.contains(message)};
   const links=[...root.querySelectorAll('a[href]')].filter(a=>shown(a)&&!nested(a));
   const author=links.find(a=>[pageId,...aliases].includes(idFrom(a)));
   const photos=[...root.querySelectorAll('img')].filter(img=>shown(img)&&!nested(img)&&img.naturalWidth>=100&&img.naturalHeight>=100&&img.getBoundingClientRect().width>=100);
   const storyLinks=links.filter(a=>/\/(posts|permalink)\/|[?&]story_fbid=/.test(a.href));
   const mediaLinks=video?links.filter(a=>!message.contains(a)&&/^https:\/\/(?:www\.|m\.)?facebook\.com\/(?:[A-Za-z0-9.]+\/)?(?:reels?|videos)\/\d+(?:[/?#]|$)/i.test(a.href)):[];
   const hasVideo=video&&([...root.querySelectorAll('video')].some(v=>shown(v)&&!nested(v)&&v.getBoundingClientRect().width>=100)
     ||mediaLinks.some(a=>[...a.querySelectorAll('img')].some(img=>shown(img)&&img.getBoundingClientRect().width>=100)));
   const options=storyLinks.length||postOnly?storyLinks:video?mediaLinks:links.filter(isPost);
   const urls=[...new Set(options.map(a=>a.href))];
   if(!author||!(video?hasVideo:photos.length)||!urls.length)continue;
   const enclosing=root.closest('[role="article"],[role="dialog"]');
   if(enclosing&&!enclosing.querySelector('[role="navigation"],[role="banner"]'))root=enclosing;
   else if(!enclosing){
    const main=root.closest('[role="main"]');
    if(main&&main.querySelectorAll('[data-ad-preview="message"],[data-ad-comet-preview="message"],[data-testid="post_message"]').length===1)root=main;
   }
   const tag=marker.replace('#','')+'-'+candidates.length;
   root.setAttribute('data-affiliate-receipt-root',tag);
   for(const url of urls)candidates.push({url,text:messageText,author:pageId,hasImage:!!photos.length,hasVideo:!!hasVideo,tag});
   break;
  }
 }
 return candidates;
}""".replace("__VISIBLE_TEXT__", _VISIBLE_TEXT_JS)

# The selected Reel's id binds the video, its caption and its author on the permalink.
READ_REEL = r"""({marker,pageId,aliases=[]})=>{
 __VISIBLE_TEXT__
 const id=location.pathname.match(/^\/reels?\/(\d+)\/?$/)?.[1];
 if(!id)return [];
 const shown=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
 const reels=[...document.querySelectorAll('[data-video-id="'+id+'"]')].filter(e=>shown(e)&&
   [...e.querySelectorAll('video')].filter(shown).length===1);
 if(reels.length!==1)return [];
 const reel=reels[0];
 const own=e=>{
   const excluded=e.closest('[role="article"],[role="textbox"],[role="navigation"],[role="banner"],[aria-label^="Comment by"],[aria-label^="ความคิดเห็นโดย"]');
   return shown(e)&&(!excluded||!reel.contains(excluded));
 };
 const key=a=>{
   const u=new URL(a.href);
   if(u.protocol!=='https:'||!['facebook.com','www.facebook.com','m.facebook.com'].includes(u.hostname))return '';
   if(u.pathname==='/profile.php')return u.searchParams.get('id');
   return u.pathname.match(/^\/([a-z0-9.]+)\/?$/i)?.[1]||'';
 };
 const owners=[...reel.querySelectorAll('a[href]')].filter(a=>own(a)&&richText(a).trim()&&key(a));
 if(!owners.length||![pageId,...aliases].includes(key(owners[0])))return [];
 const text=[...reel.querySelectorAll('[dir="auto"]')].filter(e=>own(e)&&richText(e).includes(marker))
   .map(richText).sort((a,b)=>b.length-a.length)[0]||'';
 if(!text)return [];
 const tag=marker.replace('#','')+'-reel';
 reel.setAttribute('data-affiliate-receipt-root',tag);
 return [{url:'https://www.facebook.com/reel/'+id,text,author:pageId,hasVideo:true,tag}];
}""".replace("__VISIBLE_TEXT__", _VISIBLE_TEXT_JS)

# One tile per photo: tiles link to distinct fbids. Avatars and nested comments are excluded.
COUNT_PHOTOS = r"""root => {
 const own=e=>{const article=e.closest('[role="article"]');return !article||article===root||article.contains(root)};
 const large=img=>img.naturalWidth>=100&&img.naturalHeight>=100&&img.getBoundingClientRect().width>=60;
 const ids=new Set();
 for(const a of root.querySelectorAll('a[href]')){
  if(!own(a)||![...a.querySelectorAll('img')].some(large))continue;
  try{const id=new URL(a.href).searchParams.get('fbid');if(id)ids.add(id)}catch{}
 }
 return ids.size;
}"""


def require_post_photos(page, root, expected, timeout=15):
    """The post must show every photo before its receipt or comment may exist."""
    deadline = time.monotonic() + timeout
    count = root.evaluate(COUNT_PHOTOS)
    while count != expected and time.monotonic() < deadline:
        page.wait_for_timeout(500)
        count = root.evaluate(COUNT_PHOTOS)
    if count != expected:
        raise RuntimeError(f"พบโพสต์แล้วแต่เห็นรูป {count} จาก {expected} รูป จึงยังไม่แปะลิงก์และจะไม่โพสต์ซ้ำ")
    return count


DIAGNOSTIC_JS = r"""({marker}) => {
 __VISIBLE_TEXT__
 const shown=e=>!!e&&e.getClientRects().length;
 const text=e=>(e.innerText||e.textContent||'').replace(/\s+/g,' ').trim();
 const cut=(s,n)=>String(s||'').slice(0,n);
 const messageSelector='[data-ad-preview="message"],[data-ad-comet-preview="message"],[data-testid="post_message"]';
 const messages=[...document.querySelectorAll(messageSelector)];
 const visibleMessages=messages.filter(shown);
 const links=[...document.querySelectorAll('a[href]')].filter(shown);
 const postLinks=links.filter(a=>/\/(posts|permalink)\/|[?&](story_fbid|fbid)=/.test(a.href));
 const more=[...document.querySelectorAll('button,[role="button"]')].filter(e=>shown(e)&&/^(See more|ดูเพิ่มเติม)$/i.test(text(e)));
 const markerNodes=[...document.querySelectorAll('div,span,p')].slice(0,12000)
  .filter(e=>shown(e)&&text(e).includes(marker)&&![...e.children].some(c=>shown(c)&&text(c).includes(marker)));
 return {
  url:location.href,title:document.title,scrollY:Math.round(window.scrollY),viewportHeight:innerHeight,
  counts:{message:messages.length,visibleMessage:visibleMessages.length,visibleArticle:[...document.querySelectorAll('[role="article"]')].filter(shown).length,
   postLinks:postLinks.length,expandButtons:more.length,markerNodes:markerNodes.length},
  messages:visibleMessages.slice(0,20).map(e=>({text:cut(text(e),1400),textWithImages:cut(richText(e),1400),hasMarker:text(e).includes(marker),
   inlineImages:[...e.querySelectorAll('img[alt]')].slice(0,12).map(img=>({alt:cut(img.alt,100),width:Math.round(img.getBoundingClientRect().width)})),
   attributes:{adPreview:e.getAttribute('data-ad-preview'),adCometPreview:e.getAttribute('data-ad-comet-preview'),testId:e.getAttribute('data-testid')},
   parentRole:e.parentElement?.getAttribute('role')||'',nearbyLinks:[...e.parentElement.querySelectorAll('a[href]')].slice(0,12).map(a=>({text:cut(text(a),120),href:cut(a.href,600)}))})),
  markerNodes:markerNodes.slice(0,8).map(e=>({tag:e.tagName,text:cut(text(e),1600),insideMessage:!!e.closest(messageSelector),
   closestRole:e.closest('[role]')?.getAttribute('role')||''})),
  expandButtons:more.slice(0,12).map(e=>({tag:e.tagName,role:e.getAttribute('role')||'',text:cut(text(e),120),
   insideMessage:!!e.closest(messageSelector)})),
  postLinks:postLinks.slice(0,30).map(a=>({text:cut(text(a),120),href:cut(a.href,600)})),
  articles:[...document.querySelectorAll('[role="article"]')].filter(shown).slice(0,8).map(e=>({label:cut(e.getAttribute('aria-label'),180),text:cut(text(e),1200)})),
  dialogs:[...document.querySelectorAll('[role="dialog"]')].filter(shown).slice(0,3).map(e=>({
   label:cut(e.getAttribute('aria-label'),180),text:cut(text(e),2400),textboxes:e.querySelectorAll('[role="textbox"],textarea').length,
   buttons:[...e.querySelectorAll('button,[role="button"]')].filter(shown).slice(0,18).map(b=>cut(text(b),100))}))
 };
}""".replace("__VISIBLE_TEXT__", _VISIBLE_TEXT_JS)


def record_scan(page, folder, task_id, marker, phase, actions=None, reason=None):
    """Store bounded UI facts for debugging. This cannot authorize publication."""
    if folder is None:
        return
    try:
        path = Path(folder) / "publication-check.json"
        detail = (json.loads(path.read_text(encoding="utf-8"))
                  if phase != "start" and path.is_file() else {})
        if detail.get("taskId") != task_id:
            detail = {}
        snapshot = page.evaluate(DIAGNOSTIC_JS, {"marker": marker})
        if not isinstance(snapshot, dict):
            snapshot = {"readError": "ตัวอ่านหน้าจอไม่ได้คืนข้อมูล"}
        detail.update(version=2, taskId=task_id, marker=marker, url=page.url, at=time.time())
        if reason:
            detail["reason"] = reason
        snapshot.update(phase=phase, at=time.time())
        if actions is not None:
            snapshot["actions"] = actions
        detail["snapshots"] = (detail.get("snapshots", []) + [snapshot])[-16:]
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(detail, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
        if phase in {"start", "final", "submit-end"}:
            filename = {"start": "publication-check-start.png", "final": "publication-check.png",
                        "submit-end": "publication-submit.png"}[phase]
            page.screenshot(path=str(Path(folder) / filename), full_page=False, timeout=10000)
    except Exception:
        # Diagnostic failure must not replace or weaken the actual receipt check.
        return


def _read(page, page_id, marker, caption, aliases, post_only=False, video=False):
    query = {"pageId": str(page_id), "marker": marker, "aliases": aliases}
    if post_only:
        query["postOnly"] = True
    if video:
        query["video"] = True
    script = READ_REEL if video and re.fullmatch(r"/reels?/\d+/?", urlsplit(page.url).path) else READ_POSTS
    return choose_candidate(page.evaluate(script, query), page_id, marker, caption, post_only=post_only, video=video)


def _recent_reels(page, page_id, check, read_current):
    page.goto(f"https://www.facebook.com/profile.php?id={page_id}&sk=reels_tab", wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    check(page)
    location = urlsplit(page.url)
    if location.hostname not in HOSTS or location.path != "/profile.php" or parse_qs(location.query).get("id") != [str(page_id)]:
        return None
    links = page.locator('[role="main"] a[href*="/reel/"]:visible').evaluate_all(
        "(links) => [...new Set(links.map(a => a.href))].slice(0, 6)")
    found = {}
    for link in links:
        try:
            url = post_url(link, page_id, video=True)
        except ValueError:
            continue
        if not url.startswith("https://www.facebook.com/reel/"):
            continue
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        check(page)
        _expand_reel_caption(page)
        candidate = read_current()
        if candidate and candidate["url"] == url:
            found[url] = candidate
    if len(found) > 1:
        raise RuntimeError("พบโพสต์ที่ตรงกับงานมากกว่าหนึ่งรายการ จึงรอตรวจสอบก่อน")
    return next(iter(found.values()), None)


def _expand_reel_caption(page):
    match = re.fullmatch(r"/reels?/(\d+)/?", urlsplit(page.url).path)
    if not match:
        return
    reel = page.locator('[data-video-id="' + match[1] + '"]:visible')
    more = reel.get_by_role("button", name=re.compile(r"^(?:…\s*)?(See more|ดูเพิ่มเติม)$", re.I))
    if more.count() == 1:
        more.click(timeout=2000)


def find_existing_post(page, page_id, marker, caption, check, hint=None, aliases=(),
                       *, diagnostic_folder=None, task_id=None, post_only=False, video=False):
    """Expand/scroll a bounded feed, then independently read its permalink."""
    if hint:
        page.goto(post_url(hint, page_id, post_only=post_only, video=video), wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        check(page)
    record_scan(page, diagnostic_folder, task_id, marker, "start")
    def read_current():
        return _read(page, page_id, marker, caption, aliases, post_only, video)

    candidate = None
    for scan in range(4):
        candidate = read_current()
        if candidate:
            break
        record_scan(page, diagnostic_folder, task_id, marker, "before-expand-" + str(scan + 1))
        more = page.locator('[role="main"],[role="dialog"]').get_by_role(
            "button", name=re.compile(r"^(See more|ดูเพิ่มเติม)$", re.I))
        actions = {"expandButtons": min(more.count(), 6), "clicked": 0, "errors": []}
        # Re-resolve the first visible control after each expansion. Expanding a
        # DIV button removes it from the locator and shifts all later indexes.
        for _ in range(actions["expandButtons"]):
            if not more.count():
                break
            try:
                more.first.click(timeout=2000)
                actions["clicked"] += 1
            except Exception as error:
                actions["errors"].append(type(error).__name__)
                break
        actions["remainingButtons"] = more.count()
        record_scan(page, diagnostic_folder, task_id, marker, "after-expand-" + str(scan + 1), actions)
        candidate = read_current()
        if candidate:
            break
        page.evaluate("() => window.scrollBy(0, Math.min(window.innerHeight, 900))")
        page.wait_for_timeout(700)
        check(page)
    if not candidate and video and diagnostic_folder and (Path(diagnostic_folder) / "publish-attempt.json").is_file():
        previous = page.url
        candidate = _recent_reels(page, page_id, check, read_current)
        if not candidate:
            page.goto(previous, wait_until="domcontentloaded")
            check(page)
    if not candidate:
        record_scan(page, diagnostic_folder, task_id, marker, "final",
                    reason="ยังอ่านโพสต์เดิมที่ยืนยันได้ไม่พบ")
        return None
    page.goto(candidate["url"], wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    check(page)
    if video:
        _expand_reel_caption(page)
    verified = read_current()
    if not verified or verified["url"] != candidate["url"]:
        raise RuntimeError("พบโพสต์ในรายการแล้ว แต่ยังยืนยันเนื้อหาที่ลิงก์โพสต์ไม่ได้")
    root = page.locator('[data-affiliate-receipt-root="' + verified["tag"] + '"]')
    if root.count() != 1:
        raise RuntimeError("ยังระบุขอบเขตโพสต์เดิมไม่ได้")
    return root, candidate["url"]


def save_diagnostic(page, folder, task_id, marker):
    """Diagnostics are evidence of a failed read, never publication receipts."""
    record_scan(page, folder, task_id, marker, "final", reason="ยังอ่านโพสต์เดิมที่ยืนยันได้ไม่พบ")


def comment_textbox(post):
    """A permalink dialog can keep its composer beside the verified post article."""
    name = re.compile("Write a comment|เขียนความคิดเห็น|Comment as|แสดงความคิดเห็น", re.I)
    boxes = post.get_by_role("textbox", name=name)
    count = boxes.count()
    if count == 1:
        return boxes.first
    if count > 1:
        raise RuntimeError("พบช่องความคิดเห็นมากกว่าหนึ่งช่องในโพสต์ จึงรอตรวจสอบก่อน")
    dialog = post.locator("xpath=ancestor-or-self::*[@role='dialog'][1]")
    if dialog.count() != 1 or dialog.locator("[data-affiliate-receipt-root]").count() != 1:
        raise RuntimeError("ยังระบุช่องความคิดเห็นของโพสต์ที่ยืนยันแล้วไม่ได้")
    boxes = dialog.get_by_role("textbox", name=name)
    if boxes.count() != 1:
        raise RuntimeError("ยังระบุช่องความคิดเห็นที่แน่นอนในหน้าต่างโพสต์ไม่ได้")
    return boxes.first


REEL_COMMENT_BOX = re.compile(r"^(Write a comment|Comment as|เขียนความคิดเห็น|แสดงความคิดเห็น)", re.I)
REEL_COMMENT_TOGGLE = r"""reel=>{
 const shown=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
 const label=/^(?:Comment|ความคิดเห็น|แสดงความคิดเห็น)(?:,.*)?$/i;
 for(let n=reel.parentElement;n&&n!==document.body;n=n.parentElement){
  const reels=[...n.querySelectorAll('[data-video-id]')];
  if(reels.length!==1||reels[0]!==reel)break;
  const buttons=[...n.querySelectorAll('[data-pagelet="ReelsUFIBar"] [role="button"],[data-pagelet="ReelsUFIBar"] button')]
    .filter(e=>shown(e)&&label.test((e.getAttribute('aria-label')||e.innerText||'').trim()));
  if(buttons.length===1){
   buttons[0].setAttribute('data-affiliate-reel-comments',reel.getAttribute('data-video-id'));
   return true;
  }
  if(buttons.length>1)break;
 }
 return false;
}"""


def reel_comment_panel(page, reel):
    """Open the comment panel using the control belonging to the verified Reel."""
    video_id = reel.get_attribute("data-video-id")
    if not video_id or not video_id.isdigit() or urlsplit(page.url).path.rstrip("/") != "/reel/" + video_id:
        raise RuntimeError("เปิดความคิดเห็นของ Reel ไม่ตรงกับงาน")
    if not reel.evaluate(REEL_COMMENT_TOGGLE):
        raise RuntimeError("ยังระบุปุ่มความคิดเห็นของ Reel ที่ยืนยันแล้วไม่ได้")
    toggle = page.locator('[data-affiliate-reel-comments="' + video_id + '"]')
    panel = page.locator('[role="complementary"] [data-pagelet="ReelsCommentSection"]:visible')
    if panel.count():
        toggle.click(timeout=5000)
        panel.wait_for(state="hidden", timeout=5000)
    toggle.click(timeout=5000)
    box = panel.get_by_role("textbox", name=REEL_COMMENT_BOX)
    box.wait_for(state="visible", timeout=10000)
    if urlsplit(page.url).path.rstrip("/") != "/reel/" + video_id:
        raise RuntimeError("Facebook เปลี่ยน Reel ระหว่างเปิดความคิดเห็น จึงยังไม่ส่งข้อความ")
    return panel, box


def reel_comment_links(panel, aliases):
    """Read links from visible comments by the guarded Page, excluding pending items."""
    return panel.evaluate(r"""(panel,aliases)=>{
      const owner=a=>{
        const u=new URL(a.href);
        if(u.protocol!=='https:'||!['facebook.com','www.facebook.com','m.facebook.com'].includes(u.hostname))return false;
        return aliases.includes(u.pathname==='/profile.php'?u.searchParams.get('id'):u.pathname.replace(/^\/|\/$/g,''));
      };
      return [...panel.querySelectorAll('[role="article"]')].filter(e=>e.getClientRects().length).flatMap(e=>{
        const links=[...e.querySelectorAll('a[href]')].filter(a=>a.closest('[role="article"]')===e&&a.getClientRects().length);
        const author=links.find(a=>a.innerText.trim());
        if(!author||!owner(author)||links.some(a=>/comment_id=client(:|%3a)/i.test(a.href)))return [];
        return links.map(a=>a.href);
      });
    }""", aliases)


def _write_hint(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value), encoding="utf-8")
    temporary.replace(path)


def read_hint(folder, task_id, page_id, marker, *, video=False):
    path = Path(folder) / "publication-hint.json"
    if not path.is_file():
        return None
    hint = json.loads(path.read_text(encoding="utf-8"))
    if hint.get("taskId") != task_id or hint.get("pageId") != str(page_id) or hint.get("marker") != marker:
        raise RuntimeError("ข้อมูลลิงก์โพสต์ที่รับจากบริการไม่ตรงกับงาน")
    if hint.get("ambiguous"):
        raise RuntimeError("บริการตอบลิงก์โพสต์มากกว่าหนึ่งรายการ จึงรอตรวจสอบก่อน")
    return post_url(hint.get("post_url"), page_id, video=video)


def create_response_url(body, page_id):
    """Read only story_create's authoritative id, including its encoded story id."""
    urls = set()
    for line in body.splitlines():
        try:
            data = json.loads(line.removeprefix("for (;;);").strip())
        except ValueError:
            continue
        create = (data.get("data") or {}).get("story_create") if isinstance(data, dict) else None
        if not isinstance(create, dict):
            continue
        identity = create.get("post_id")
        if isinstance(identity, (str, int)):
            identity = str(identity)
            if "_" in identity:
                author, _, identity = identity.partition("_")
                if author != str(page_id):
                    continue
            if re.fullmatch(r"[0-9]{9,}", identity):
                urls.add("https://www.facebook.com/" + str(page_id) + "/posts/" + identity)
        token = create.get("story_id")
        if isinstance(token, str) and len(token) <= 512:
            try:
                decoded = base64.b64decode(token + "=" * (-len(token) % 4)).decode("utf-8")
                match = re.fullmatch(r"S:_I" + re.escape(str(page_id)) + r":([0-9]{9,})", decoded)
                if match:
                    urls.add("https://www.facebook.com/" + str(page_id) + "/posts/" + match[1])
            except (ValueError, UnicodeError):
                pass
    if len(urls) > 1:
        raise ValueError("บริการตอบรหัสโพสต์มากกว่าหนึ่งรายการ")
    return next(iter(urls), None)


def wait_for_create_response(page, state, timeout=45):
    """Keep the observer attached across delayed create responses and redirects."""
    deadline = time.monotonic() + timeout
    while not state.get("scopedResponse") and time.monotonic() < deadline:
        page.wait_for_timeout(500)


@contextmanager
def capture_publication_hint(page, folder, task_id, page_id, marker, caption):
    """A response hint only narrows read-back. It cannot confirm a receipt."""
    state = {"scopedResponse": False, "events": [], "friendlyNames": []}

    def request_info(request):
        parsed = urlsplit(request.url)
        if (parsed.scheme != "https" or parsed.hostname not in HOSTS
                or not parsed.path.rstrip("/").endswith("/graphql")):
            return None
        form = parse_qs(request.post_data or "")
        headers = request.headers
        named = next((str(value) for key, value in headers.items()
                      if str(key).lower() == "x-fb-friendly-name"), "") if isinstance(headers, dict) else ""
        friendly = " ".join(form.get("fb_api_req_friendly_name", [])) or named
        if friendly:
            state["friendlyNames"] = sorted(set(state["friendlyNames"] + [friendly[:160]]))[:60]
        if "storycreate" not in friendly.lower():
            return None
        variables = json.loads(form.get("variables", ["{}"])[0])
        data = variables.get("input", {}) if isinstance(variables, dict) else {}
        if not isinstance(data, dict):
            data = {}
        message = data.get("message", {})
        text = message.get("text") if isinstance(message, dict) else ""
        info = {"friendlyName": friendly[:160], "actorMatches": str(data.get("actor_id")) == str(page_id),
                "markerMatches": marker in normalize(text), "captionMatches": normalize(caption) in normalize(text)}
        info["scopeMatches"] = all(info[key] for key in ("actorMatches", "markerMatches", "captionMatches"))
        return info

    def request_sent(request):
        try:
            info = request_info(request)
            if info:
                state["events"] = (state["events"] + [{**info, "phase": "request", "at": time.time()}])[-30:]
        except Exception:
            return

    def observe(response):
        try:
            request = response.request
            info = request_info(request)
            if not info:
                return
            event = {**info, "phase": "response", "status": response.status, "at": time.time()}
            state["events"] = (state["events"] + [event])[-30:]
            if not info["scopeMatches"]:
                return
            body = response.text()
            if len(body) > 5 * 1024 * 1024:
                event["readError"] = "response_too_large"
                return
            state["scopedResponse"] = True
            errors = []
            for line in body.splitlines():
                try:
                    payload = json.loads(line.removeprefix("for (;;);").strip())
                except ValueError:
                    continue
                if not isinstance(payload, dict):
                    continue
                for error in payload.get("errors", [])[:6]:
                    if isinstance(error, dict):
                        errors.append({key: str(error[key])[:500] for key in ("code", "summary", "message")
                                       if key in error})
            if errors:
                event["serviceErrors"] = errors
            url = create_response_url(body, page_id)
            if url:
                path = Path(folder) / "publication-hint.json"
                hint = {"taskId": task_id, "pageId": str(page_id), "marker": marker,
                        "post_url": url, "source": "story_create_response", "at": time.time()}
                if path.is_file():
                    previous = json.loads(path.read_text(encoding="utf-8"))
                    if any(previous.get(key) != hint[key] for key in ("taskId", "pageId", "marker")):
                        return
                    if previous.get("post_url") != url or previous.get("ambiguous"):
                        hint = {**previous, "ambiguous": True,
                                "post_urls": sorted(set(previous.get("post_urls", []) + [previous["post_url"], url]))}
                _write_hint(path, hint)
                event["hintSaved"] = True
        except Exception:
            # The submit may already be remote. Failure here must never repeat it.
            return
    page.on("request", request_sent)
    page.on("response", observe)
    try:
        yield state
    finally:
        try:
            _write_hint(Path(folder) / "publication-network.json",
                        {"taskId": task_id, "pageId": str(page_id), "marker": marker,
                         "at": time.time(), "scopedResponse": state["scopedResponse"],
                         "events": state["events"], "friendlyNames": state["friendlyNames"]})
        except Exception:
            pass
        try:
            page.remove_listener("request", request_sent)
            page.remove_listener("response", observe)
        except Exception:
            pass
