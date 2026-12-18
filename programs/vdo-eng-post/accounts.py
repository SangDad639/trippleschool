import json, re
from urllib.parse import urlsplit
import browser
from triple_bot_app.facebook_cdp_dom import discover_js as discovery_script

def visit(page, url, service):
    page.goto(url, wait_until="domcontentloaded", timeout=40000)
    browser.guard(page, service)
    page.wait_for_timeout(2400)
    if (
        "/login" in page.url
        or "/verify" in page.url
        or page.locator("input[type=password]:visible").count()
    ):
        raise ValueError("กรุณาเข้าสู่ระบบและยืนยันบัญชีก่อน")



def resolve_profile(page, slug, owner):
    from triple_bot_app.facebook_cdp_dom import page_identity_js, pick_page_profile_id, vanity_url
    url = vanity_url(slug)
    if not url:
        return ""
    tab = page.context.new_page()
    try:
        visit(tab, url, "ads")
        evidence = json.loads(tab.evaluate(page_identity_js()))
        return pick_page_profile_id(evidence, slug, viewer=owner)[0]
    except (ValueError, browser.PlaywrightError):
        return ""
    finally:
        tab.close()


def page_rows(page):
    # The bundled discovery helper truncates at 200 across all types.
    script = discovery_script().replace(" && out.length<200", "")
    return json.loads(page.evaluate(script))


def read_pages(page, resolved=None, target=None):
    if resolved is None:
        resolved = {}
    owner = next((c["value"] for c in page.context.cookies([page.url]) if c["name"] == "c_user"), "")
    pictures = page.evaluate(r"""() => {
        const images = {}
        for (const a of document.querySelectorAll('a[href]')) {
            const img = a.querySelector('img, image')
            const src = img?.currentSrc || img?.src || img?.getAttribute('xlink:href') || img?.getAttribute('href')
            if (typeof src !== 'string') continue
            const u = new URL(a.href,location.href)
            const key = u.searchParams.get('id') || u.pathname.match(/(?:-|\/)(\d{6,})\/?$/)?.[1] || u.pathname.split('/')[1]
            if(key) images[key] = src
        }
        return images
    }""")
    rows = page_rows(page)
    if target and any(str(row.get("id"))==target for row in rows):
        rows=[row for row in rows if str(row.get("id"))==target]
    found = {}
    for row in rows:
        key = row.get("id")
        slug = row.get("vanity")
        if not key and slug and row.get("kind") == "page":
            if slug not in resolved:
                resolved[slug] = resolve_profile(page, slug, owner)
            key = resolved[slug]
        if key == owner:
            continue
        if str(key).isdigit() and row.get("kind") == "page" and row.get("name"):
            found[str(key)] = {"id": str(key), "name": row["name"][:120]}
            picture = row.get("picture") or pictures.get(key) or pictures.get(slug)
            if isinstance(picture, str) and re.match(
                r"^https://(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)/", picture, re.I
            ):
                found[str(key)]["picture"] = picture
    return list(found.values())


def expand_pages(page, target=None):
    # Facebook now appends batches only on an explicit "Load more".
    if urlsplit(page.url).path.rstrip("/") != "/pages":
        return
    more=page.get_by_role("button",name=re.compile(r"^(โหลดเพิ่มเติม|โหลดเพจเพิ่มเติม|Load more|Load more pages)$",re.I))
    previous=-1
    stalls=0
    for _ in range(150):
        if target and any(str(r.get("id"))==target for r in page_rows(page)):
            return
        if not more.count():
            page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            page.wait_for_timeout(1400)
            if not more.count():
                return
        if more.count()!=1:
            raise ValueError("พบปุ่มโหลดหลายจุด กรุณาตรวจหน้ารายการเพจ Facebook")
        count=page.locator("a[href]").count()
        stalls=stalls+1 if count<=previous else 0
        if stalls>=3:
            raise ValueError("Facebook หยุดโหลดรายการเพจ กรุณาโหลดเพจใหม่")
        previous=count
        more.click(timeout=9000)
        for _ in range(20):
            page.wait_for_timeout(350)
            if page.locator("a[href]").count()>count:
                break
            if not more.count() and _>=6:
                break
    raise ValueError("Facebook ยังมีหน้าถัดไป รายการเพจยังไม่ครบ")


def facebook_assets(page, target=None):
    expand_pages(page,target)
    found = {}
    resolved = {}
    stable=0
    for _ in range(60):
        previous=len(found)
        for item in read_pages(page, resolved, target):
            found.setdefault(item["id"], {}).update(item)
        if target and target in found:
            break
        stable=stable+1 if len(found)==previous else 0
        if stable>=5:
            break
        page.evaluate("""()=>{for(const e of document.querySelectorAll('[role=main], [role=main] div, [role=dialog] div')){
            const s=getComputedStyle(e);if(e.scrollHeight>e.clientHeight+100 && /auto|scroll/.test(s.overflowY)) e.scrollTop+=Math.max(600,e.clientHeight-100)
        }window.scrollBy(0,900)}""")
        page.wait_for_timeout(900)
    return list(found.values())


def assert_connected(page, service):
    """Require both signed-in page content and the service's session cookies."""
    host = urlsplit(page.url).hostname or ""
    allowed = {
        "ads": ("www.facebook.com", "business.facebook.com", "adsmanager.facebook.com"),
    }
    if host not in allowed[service] or any(
        x in urlsplit(page.url).path for x in ("/login", "/verify", "/checkpoint")
    ):
        raise ValueError("รอเข้าสู่ระบบ")
    if page.locator('input[type="password"]:visible').count():
        raise ValueError("รอเข้าสู่ระบบ")
    cookies = page.context.cookies([page.url])
    valid = {c["name"] for c in cookies if c["value"] not in ("", "-", "0")}
    if "c_user" not in valid:
        raise ValueError("รอเข้าสู่ระบบ Facebook")


def connect(folder, action, data, profile_folder=None):
    import page_setup
    shared = data.get("shared") is True and action != "facebookLogin"
    if shared and action.startswith("disconnect"):
        return {"shared": False, "pages": [], "person": ""}
    with browser.channel(folder, shared=shared, profile_folder=profile_folder) as ctx:
        if action.startswith("disconnect"):
            ctx.clear_cookies(domain=re.compile(r"(^|.*\.)facebook\.com$"))
            return {"shared": False, "pages": [], "person": ""}
        service = "ads"
        url = browser.SERVICES[service][1]
        with browser.session(service) as page:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            for _ in range(600 if action.endswith("Login") else 12):
                if page.is_closed():
                    raise ValueError("ปิดหน้าต่างก่อนเชื่อมต่อสำเร็จ")
                try:
                    assert_connected(page, service)
                    break
                except (browser.PlaywrightError, ValueError):
                    page.wait_for_timeout(1000)
            else:
                raise ValueError("กรุณาเข้าสู่ระบบอีกครั้ง")

            cookies = {c["name"]: c["value"] for c in ctx.cookies([url])}
            owner = cookies.get("c_user", "")
            if not owner.isdigit():
                raise ValueError("ไม่พบบัญชี Facebook")
            if data.get("owner") and owner != data["owner"]:
                raise ValueError("บัญชี Facebook เปลี่ยน กรุณาตรวจบัญชีก่อนทำงาน")
            # The shared profile is already on the managed pages list. Avoid a
            # round trip to an unrelated profile heading for a run preflight.
            if action == "facebookPages" and data.get("verify_target") and shared:
                target = data["verify_target"]
                pages = facebook_assets(page, target)
                if not any(p["id"] == target for p in pages):
                    visit(page, url, service)
                    pages = facebook_assets(page, target)
                return {"shared": True, "person": data["person"], "owner": owner, "pages": pages}
            if action == "facebookPages" and shared:
                pages = facebook_assets(page)
                return {"shared":True,"person":"บัญชี Facebook ที่เชื่อมไว้","owner":owner,"pages":pages}
            created = None
            if action == "makePage":
                if data.get("confirm") is not True:
                    raise ValueError("กรุณายืนยันการสร้างเพจ")
                created = page_setup.setup(data["name"], data["bio"], data["category"], lambda status: None)
            visit(page, "https://www.facebook.com/profile.php?id=" + owner, "ads")
            heading = page.locator("h1:visible").first
            heading.wait_for(timeout=15000)
            person = heading.inner_text().strip().splitlines()[0][:140]
            visit(page, url, "ads")
            pages = facebook_assets(page)
            if created and not any(p["id"] == created["id"] for p in pages):
                pages.insert(0, created)
            return {"shared": shared, "person": person, "owner": owner, "pages": pages, "created": created}
