import json, re
from urllib.parse import urlsplit
import browser
from playwright.sync_api import TimeoutError as BrowserTimeout
import facebook_accounts as fb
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
        tab.goto(url, wait_until="domcontentloaded", timeout=40000)
        # Identity metadata is often available at DOMContentLoaded. Allow slow
        # pages to hydrate, without a fixed multi-second wait for every slug.
        for _ in range(12):
            browser.guard(tab, "ads")
            assert_connected(tab, "ads")
            evidence = json.loads(tab.evaluate(page_identity_js()))
            key, reason = pick_page_profile_id(evidence, slug, viewer=owner)
            if reason != "none":
                return key
            tab.wait_for_timeout(300)
        return ""
    except (ValueError, browser.PlaywrightError):
        return ""
    finally:
        tab.close()


def page_rows(page):
    # The bundled discovery helper truncates at 200 across all types.
    script = discovery_script().replace(" && out.length<200", "")
    return json.loads(page.evaluate(script))


def read_pages(page, resolved=None, target=None, rows=None):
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
    if rows is None:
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
    """Keep earlier rows even when Facebook replaces a batch in the DOM."""
    more = page.get_by_role("button", name=re.compile(
        r"^(โหลดเพิ่มเติม|โหลดเพจเพิ่มเติม|ดูเพจเพิ่มเติม|Load more(?: pages)?|See more pages)$", re.I))
    collected = {}
    quiet = stalls = 0
    for _ in range(300):
        if urlsplit(page.url).path.rstrip("/") != "/pages":
            raise ValueError("กรุณาตรวจการเข้าสู่ระบบ Facebook แล้วโหลดเพจใหม่")
        previous = len(collected)
        for row in page_rows(page):
            if row.get("kind") != "page":
                continue
            key = row.get("id") or row.get("vanity")
            if key and (row.get("name") or key not in collected):
                collected[key] = row
        if target and target in collected:
            return list(collected.values())
        if len(collected) > previous:
            quiet = stalls = 0
        buttons = more.count()
        if buttons > 1:
            raise ValueError("พบปุ่มโหลดหลายจุด กรุณาตรวจหน้ารายการเพจ Facebook")
        if buttons:
            quiet = 0
            if stalls >= 3:
                raise ValueError("Facebook หยุดโหลดรายการเพจ กรุณาโหลดเพจใหม่")
            stalls += 1
            try:
                more.click(timeout=6000)
            except browser.PlaywrightError:
                # React may replace the button between locating and clicking it.
                if page.is_closed():
                    raise ValueError("ปิดหน้าต่างก่อนโหลดเพจครบ")
                page.wait_for_timeout(500)
                continue
            for _ in range(16):
                page.wait_for_timeout(350)
                if any((r.get("id") or r.get("vanity")) not in collected
                       for r in page_rows(page) if r.get("kind") == "page"):
                    break
        else:
            if page.locator('[role="main"] [role="progressbar"]:visible').count():
                quiet = 0
            else:
                quiet += 1
            if quiet >= 6 and collected and not stalls:
                return list(collected.values())
            if quiet >= 15:
                raise ValueError("Facebook ยังโหลดรายการเพจไม่ครบ กรุณาโหลดเพจใหม่")
            page.evaluate("""()=>{for(const e of document.querySelectorAll('[role=main], [role=main] div')){
                const s=getComputedStyle(e);if(e.scrollHeight>e.clientHeight+100 && /auto|scroll/.test(s.overflowY)) e.scrollTop+=Math.max(600,e.clientHeight-100)
            }window.scrollTo(0, document.documentElement.scrollHeight)}""")
            page.wait_for_timeout(750)
    raise ValueError("Facebook ยังมีหน้าถัดไป รายการเพจยังไม่ครบ")


def facebook_assets(page, target=None, warnings=None):
    rows = expand_pages(page, target)
    resolved = {}
    pages = read_pages(page, resolved, target, rows)
    if not target and any(not value for value in resolved.values()):
        # A failed vanity lookup must never turn into a permanently missing page.
        retry = {slug: key for slug, key in resolved.items() if key}
        pages = read_pages(page, retry, rows=rows)
        if not all(retry.values()):
            if warnings is None:
                raise ValueError("ตรวจรหัสเพจยังไม่ครบ เก็บรายการเดิมไว้ กรุณาโหลดเพจใหม่")
            warnings.append(f"ยืนยันได้ {len(pages)} เพจ · ยังตรวจรหัสไม่ได้ {sum(not k for k in retry.values())} รายการ กดโหลดเพจใหม่เพื่อลองอีกครั้ง")
    assert_connected(page, "ads")
    return pages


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


def profile_name(ctx, owner, fallback):
    """Read the signed-in user's own profile without navigating away from Pages."""
    tab = None
    try:
        tab = ctx.new_page()
        tab.goto("https://www.facebook.com/", wait_until="commit", timeout=20000)
        # Match the owner's own profile link, never a page, post, or notifications.
        link = tab.wait_for_function("""owner => {
            const names = new Set(), labels = [];
            for(const a of document.querySelectorAll('a[href]')){
                const u = new URL(a.href);
                if(u.origin !== 'https://www.facebook.com') continue;
                if(!(u.pathname==='/profile.php' && u.searchParams.get('id')===owner &&
                     [...u.searchParams.keys()].every(k=>k==='id' || k==='ref')) &&
                   u.pathname!=='/'+owner && u.pathname!=='/'+owner+'/') continue;
                if(a.ariaLabel) labels.push(a.ariaLabel);
                const label=a.innerText.trim();
                if(label && label.length<=140 && !label.includes('\\n'))
                    names.add(label);
            }
            const matches=[...names].filter(n=>labels.some(label=>label.includes(n)));
            return matches.length===1 ? matches[0] : names.size===1 && !labels.length ? [...names][0] : false;
        }""", arg=owner, timeout=12000)
        name = link.json_value()
        browser.guard(tab, "ads")
        assert_connected(tab, "ads")
        if any(c["name"] == "c_user" and c["value"] == owner for c in ctx.cookies([tab.url])):
            return name
    except (browser.PlaywrightError, ValueError, IndexError):
        pass
    finally:
        if tab is not None:
            try:
                tab.close()
            except browser.PlaywrightError:
                pass
    return fallback


def load_local_pages(page, url, owner, person):
    # Reuse the managed pages view after login. A profile heading is optional.
    for attempt in range(2):
        try:
            if attempt or urlsplit(page.url).path.rstrip("/") != "/pages":
                page.goto(url, wait_until="domcontentloaded", timeout=90000)
            browser.guard(page, "ads")
            assert_connected(page, "ads")
            warnings = []
            pages = facebook_assets(page, warnings=warnings)
            if not any(c["name"] == "c_user" and c["value"] == owner
                       for c in page.context.cookies([url])):
                raise ValueError("บัญชี Facebook เปลี่ยน กรุณาตรวจบัญชีอีกครั้ง")
            return dict(shared=False, person=person, owner=owner, pages=pages, warning=' '.join(warnings))
        except BrowserTimeout:
            if attempt or page.is_closed():
                raise ValueError("โหลดเพจ Facebook หมดเวลา กดโหลดเพจใหม่อีกครั้ง") from None


def connect(folder, action, data, profile_folder=None):
    if action != "facebookPages" or data.get("verify_target"):
        return _connect(folder, action, data, profile_folder)
    # Only a read-only page refresh may be retried. Never replay a login,
    # page creation, or publishing operation.
    for attempt in range(2):
        try:
            return _connect(folder, action, data, profile_folder)
        except browser.PlaywrightError as exc:
            if attempt:
                raise ValueError("เชื่อมต่อ Facebook ไม่สำเร็จ เก็บรายการเพจเดิมไว้ กรุณาโหลดเพจใหม่") from exc


def _connect(folder, action, data, profile_folder=None):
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
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=90000)
            except BrowserTimeout:
                if action != "facebookLogin" or page.is_closed():
                    raise
                # Facebook may still be redirecting after sign-in.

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
            if action == "facebookLogin":
                browser.guard(page, service)
                assert_connected(page, service)
                if not any(c["name"] == "c_user" and c["value"] == owner for c in ctx.cookies([url])):
                    raise ValueError("บัญชี Facebook เปลี่ยน กรุณาตรวจบัญชีอีกครั้ง")
                person = "Facebook · " + owner[-4:]
                saved = dict(shared=False, person=person, owner=owner, pages=[])
                fb.remember(folder, saved)
                person = profile_name(ctx, owner, person)
                saved["person"] = person
                fb.remember(folder, saved)
                try:
                    return load_local_pages(page, url, owner, person)
                except (ValueError, browser.PlaywrightError) as exc:
                    note = str(exc) if isinstance(exc, ValueError) else "โหลดเพจไม่สำเร็จ"
                    return dict(saved, warning="บันทึกบัญชีแล้ว · " + note + " · กดโหลดเพจใหม่")
            if action == "facebookPages" and not shared and (data.get("inventory_refresh") or data.get("owner")):
                person = data.get("person") or "Facebook · " + owner[-4:]
                if data.get("inventory_refresh") or person == "Facebook · " + owner[-4:]:
                    person = profile_name(ctx, owner, person)
                return load_local_pages(page, url, owner, person)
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
                if not any(c["name"] == "c_user" and c["value"] == owner for c in ctx.cookies([url])):
                    raise ValueError("บัญชี Facebook เปลี่ยน กรุณาตรวจบัญชีก่อนทำงาน")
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
