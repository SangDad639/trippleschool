"""Managed-page discovery adapted from Auto Motion Post's accounts.py.

Keep the same vanity-ID resolver and scrolling approach. Load Auto Motion Post's
configured DOM helper, and keep collecting while a list can still scroll.
"""
import hashlib
import importlib
from importlib.machinery import ModuleSpec
import json
import os
from pathlib import Path
import re
import sys
from types import ModuleType
from urllib.parse import parse_qs, urlsplit

APP=Path(__file__).resolve().parent
SCROLL_JS="""() => {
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
  // Facebook shows about 20 Pages, then waits for this button. The exact label keeps us away from
  // the row menus ("เพิ่มเติม") and from the list of disabled Pages ("ดูทั้งหมด").
  const more=[...document.querySelectorAll('[role=main] [role=button],[role=main] button')].find(e=>
    /^(โหลดเพิ่มเติม|Load more)$/i.test((e.innerText||e.getAttribute('aria-label')||'').trim())
    && e.offsetParent!==null && e.getAttribute('aria-disabled')!=='true');
  if(more)more.click();
  return {moved:moved||window.scrollY>before,more:!!more,
    loading:!!document.querySelector('[role=main] [role=progressbar],[role=main] [aria-busy=true],[role=dialog] [role=progressbar]')};
}"""
PICTURES_JS=r"""() => {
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

MORE_ROUNDS=12

def auto_dom():
    if (APP/"runtime").is_dir():
        from runtime.facebook import facebook_cdp_dom
        return facebook_cdp_dom
    auto=APP.parent/"vdo-eng-post"
    pointer=auto/"triple-viral-app.local.txt"
    runtime=Path(os.environ["TRIPLE_VIRAL_APP"]) if os.environ.get("TRIPLE_VIRAL_APP") else (
        Path(pointer.read_text("utf-8-sig").strip()) if pointer.is_file()
        else auto.parent.parent.parent/"trippleviral"/"app")
    if (auto/"runtime"/"app"/"triple_bot_app").is_dir():
        runtime=auto/"runtime"/"app"
    package=runtime/"triple_bot_app"
    if not (package/"facebook_cdp_dom.py").is_file():
        package=next((p/"Triple-Bot"/"app"/"triple_bot_app" for p in APP.parents
            if (p/"Triple-Bot"/"app"/"triple_bot_app"/"facebook_cdp_dom.py").is_file()),None)
    if package is None:raise RuntimeError("ไม่พบตัวอ่านเพจของ Auto Motion Post")
    # A separate package name avoids changing the Meta AI worker's imports.
    alias="_affiliate_facebook_"+hashlib.sha256(str(package.resolve()).encode()).hexdigest()[:12]
    if alias not in sys.modules:
        module=ModuleType(alias)
        module.__path__=[str(package)]
        module.__spec__=ModuleSpec(alias,loader=None,is_package=True)
        sys.modules[alias]=module
    return importlib.import_module(alias+".facebook_cdp_dom")

def clean_name(name):
    if not isinstance(name,str):return ""
    name=re.sub(r"\s+"," ",name).strip()
    # A notification's recipient link is not a managed Page.
    if re.search(r"ยังไม่ได้อ่าน.*ติดตามคุณ|unread.*follow(?:ed|ing)? you",name,re.I):return ""
    return name[:120]

def normalize_pages(rows,owner=""):
    found={}
    for row in rows:
        identifier=str(row.get("id",""))
        name=clean_name(row.get("name"))
        if not identifier.isdigit() or identifier==owner or not name:continue
        item=dict(id=identifier,name=name)
        picture=row.get("picture","")
        if isinstance(picture,str) and re.match(r"^https://(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)/",picture,re.I):
            item["picture"]=picture
        found[identifier]=item
    return list(found.values())

def switch_page(page, pages, page_id, is_target, check):
    """Select via Facebook controls. Only the caller's session check proves identity."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    def click(scope, label, timeout, *, menu=False, profile_switch=False):
        # Never select controls inside feed items, even if their text matches.
        surface = page.locator(scope).locator(
            ':visible:not(:is(article,[role=article],[role=feed]) *)')
        controls = page.get_by_role("button", name=label)
        if menu:
            for role in ("menuitem", "menuitemradio", "link"):
                controls = controls.or_(page.get_by_role(role, name=label))
        match = controls.and_(surface)
        try:
            match.first.wait_for(state="visible", timeout=timeout)
        except PlaywrightTimeout:
            return False
        url = urlsplit(page.url)
        if url.scheme != "https" or url.hostname != "www.facebook.com":
            raise RuntimeError("ยังยืนยันหน้า Facebook สำหรับสลับเพจไม่ได้")
        if url.path == "/profile.php" and parse_qs(url.query, keep_blank_values=True).get("id") != [page_id]:
            raise RuntimeError("รหัสเพจในหน้า Facebook ไม่ตรงกับเพจที่เลือก")
        if match.count() != 1:
            # Facebook can show both a sidebar Switch and a Switch now banner.
            # Only resolve this pair on the requested numeric profile, never in menus.
            ambiguous = "พบตัวเลือกสลับเพจซ้ำ จึงยังไม่ส่งงาน"
            if (not profile_switch or url.path != "/profile.php" or match.count() != 2
                    or page.locator('[role=dialog]:visible').count()):
                raise RuntimeError(ambiguous)
            banner = match.and_(page.locator('main,[role=main]').get_by_role(
                "button", name=re.compile(r"^(Switch now|สลับเลย|สลับตอนนี้)$", re.I)))
            sidebar = match.and_(page.locator('nav,[role=navigation],aside,[role=complementary]').get_by_role(
                "button", name=re.compile(r"^(Switch|สลับ)$", re.I)))
            if banner.count() != 1 or sidebar.count() != 1:
                raise RuntimeError(ambiguous)
            match = banner
        match.click(timeout=4000)
        return True

    dialog = '[role=dialog]'
    popover = '[role=menu],[role=dialog],[role=listbox]'
    direct = re.compile(r"^(Switch now|Switch|สลับเลย|สลับตอนนี้|สลับ)$", re.I)
    confirm = re.compile(r"^(Switch|สลับ|เปลี่ยนไปใช้)$", re.I)
    # Managed Pages can put a plain "Switch" button in their left sidebar.
    # It is still subject to the same session identity check after clicking.
    switch_surface = 'main,[role=main],nav,[role=navigation],aside,[role=complementary],[role=dialog]'
    if not click(switch_surface, direct, 4000, profile_switch=True):
        check(page)
        if is_target():
            return
        # Names are only a navigation aid. Do not guess between identical rows.
        known = normalize_pages(pages)
        name = next((p["name"] for p in known if p["id"] == page_id), "")
        if not name or sum(p["name"].casefold() == name.casefold() for p in known) != 1:
            raise RuntimeError("ยังสลับเพจไม่ได้ เพราะไม่พบชื่อเพจที่ระบุได้เพียงเพจเดียว")
        account = re.compile(r"^(Your profile|Your account|Account|โปรไฟล์ของคุณ|บัญชีของคุณ|บัญชี)$", re.I)
        if not click('header,[role=banner],[role=navigation]', account, 3000):
            raise RuntimeError("ยังสลับเพจไม่ได้ เพราะไม่พบเมนูบัญชี Facebook")
        shortcut = re.compile(r"^(Switch to|สลับไปใช้|เปลี่ยนไปใช้)\s+" + re.escape(name) + "$", re.I)
        if not click(popover, shortcut, 2000, menu=True):
            all_profiles = re.compile(r"^(See all profiles|ดูโปรไฟล์ทั้งหมด)$", re.I)
            if not click(popover, all_profiles, 4000, menu=True):
                raise RuntimeError("ยังเปิดรายการโปรไฟล์ Facebook ไม่ได้")
            row = re.compile("^" + re.escape(name) + r"(?:,\s*\d+[^,]*)?$", re.I)
            more = re.compile(r"^(See more profiles|ดูโปรไฟล์เพิ่ม)$", re.I)
            for batch in range(21):
                if click(popover, row, 3000 if batch == 0 else 1500, menu=True):
                    break
                if batch == 20 or not click(popover, more, 1500, menu=True):
                    raise RuntimeError("ยังไม่พบเพจที่เลือกในรายการโปรไฟล์ Facebook")

    # Some accounts need a second confirmation. Never repeat a switch click
    # just because the session cookie has not caught up with navigation yet.
    confirmed = False
    for _ in range(24):
        page.wait_for_timeout(500)
        if is_target():
            return
        if not confirmed and page.locator('[role=dialog]:visible').count():
            confirmed = click(dialog, confirm, 250)
    check(page)
    raise RuntimeError("กดสลับเพจแล้ว แต่ยังยืนยันรหัสเพจที่เลือกไม่ได้")

def resolve_profile(page,slug,owner,dom):
    from playwright.sync_api import Error as PlaywrightError
    url=dom.vanity_url(slug)
    if not url:return ""
    tab=page.context.new_page()
    try:
        tab.goto(url,wait_until="domcontentloaded",timeout=40000)
        tab.wait_for_timeout(1600)
        parsed=urlsplit(tab.url)
        if parsed.hostname not in {"www.facebook.com","facebook.com"} or parsed.path.startswith(("/login","/checkpoint")):
            return ""
        evidence=json.loads(tab.evaluate(dom.page_identity_js()))
        return dom.pick_page_profile_id(evidence,slug,viewer=owner)[0]
    except (ValueError,PlaywrightError):
        return ""
    finally:
        if not tab.is_closed():tab.close()

def read_pages(page,owner,resolved,dom,resolver=resolve_profile):
    pictures=page.evaluate(PICTURES_JS) or {}
    rows=json.loads(page.evaluate(dom.discover_js()))
    found=[]
    for row in rows:
        if row.get("kind")!="page":continue
        identifier=row.get("id")
        slug=row.get("vanity")
        if not identifier and slug:
            if slug not in resolved:resolved[slug]=resolver(page,slug,owner,dom)
            identifier=resolved[slug]
        found.append(dict(id=str(identifier or ""),name=row.get("name",""),
            picture=row.get("picture") or pictures.get(str(identifier)) or pictures.get(slug,"")))
    return normalize_pages(found,owner)

def note_vanity(page,slug,owner,dom):
    """List first: looking up an id opens a tab, which would hold up the scrolling every time."""
    return ""

def collect_pages(page,owner,progress=lambda status:None,cancel=None,dom=None,max_rounds=90):
    dom=dom or auto_dom()
    found={}
    resolved={}
    stable=0
    ended=False
    for _ in range(max_rounds):
        if cancel and cancel.is_set():raise InterruptedError()
        previous=len(found)
        for item in read_pages(page,owner,resolved,dom,note_vanity):
            found.setdefault(item["id"],{}).update(item)
        progress("pages:"+str(len(found)))
        scroll=page.evaluate(SCROLL_JS)
        stable=stable+1 if len(found)==previous else 0
        if stable>=5 and not scroll["moved"] and not scroll["loading"]:
            if not scroll.get("more"):
                ended=True
                break
            if stable>=MORE_ROUNDS:break  # the button stays but brings nothing: not proven complete
        page.wait_for_timeout(900)
    for slug in list(resolved):
        if cancel and cancel.is_set():raise InterruptedError()
        resolved[slug]=resolve_profile(page,slug,owner,dom)
        if resolved[slug]:progress("pages:"+str(len(found)+sum(bool(v) for v in resolved.values())))
    if resolved:
        for item in read_pages(page,owner,resolved,dom,note_vanity):
            found.setdefault(item["id"],{}).update(item)
    if not found:raise RuntimeError("ยังอ่านเพจที่คุณดูแลไม่ได้ กำลังรอตรวจอีกครั้ง")
    return dict(pages=list(found.values()),pagesScanComplete=ended,
        pagesUnresolved=sum(not value for value in resolved.values()))
