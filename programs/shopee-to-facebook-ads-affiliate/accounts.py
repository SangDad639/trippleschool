"""Read readiness from signed-in web pages. Never receive credentials in the app."""

import json
import re
import subprocess
from functools import lru_cache
from urllib.parse import urlsplit, parse_qs
import browser
from core import APP_ROOT
from core import ROOT
from triple_bridge import PROFILES, python_runtime


def visit(page, url, service):
    page.goto(url, wait_until="domcontentloaded", timeout=40000)
    if service == "meta":
        if urlsplit(page.url).hostname not in ("www.meta.ai", "meta.ai"):
            raise ValueError("กรุณาเข้าสู่ระบบ Meta AI")
    else:
        browser.guard(page, service)
    page.wait_for_timeout(2400)
    if (
        "/login" in page.url
        or "/verify" in page.url
        or page.locator("input[type=password]:visible").count()
    ):
        raise ValueError("กรุณาเข้าสู่ระบบและยืนยันบัญชีก่อน")


def scan(service, on_authenticated=None):
    folder, _ = browser.SERVICES[service]
    if not (PROFILES / folder / "Default").exists():
        raise ValueError("ยังไม่ได้เข้าสู่ระบบ")
    with browser.session(service, inspect=True) as page:
        assert_connected(page, service)
        if on_authenticated:
            on_authenticated()
        if service == "shopee":
            return dict(label="เชื่อมแล้ว")
        if service == "meta":
            return dict(label="เชื่อมแล้ว")
        try:
            return dict(label="เชื่อมแล้ว", **facebook_assets(page))
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
            browser.PlaywrightError,
        ):
            return dict(label="เชื่อมแล้ว", note="ยังอ่านรายชื่อเพจ Facebook ไม่สำเร็จ")


@lru_cache(maxsize=1)
def discovery_script():
    return subprocess.check_output(
        [
            str(python_runtime()),
            "-B",
            str(APP_ROOT / "triple_bridge.py"),
            "pages",
            ".",
        ],
        timeout=25,
    ).decode("utf8")


# Facebook shows about 20 Pages, then waits for a button. Its exact label keeps us away from the row
# menus ("เพิ่มเติม") and from the list of disabled Pages ("ดูทั้งหมด").
NEXT_PAGES_JS = """()=>{
    const more=[...document.querySelectorAll('[role=main] [role=button],[role=main] button')].find(e=>
        /^(โหลดเพิ่มเติม|Load more)$/i.test((e.innerText||e.getAttribute('aria-label')||'').trim())
        && e.offsetParent!==null && e.getAttribute('aria-disabled')!=='true')
    if(more)more.click()
    for(const e of document.querySelectorAll('[role=main], [role=main] div, [role=dialog] div')){
        const s=getComputedStyle(e);if(e.scrollHeight>e.clientHeight+100 && /auto|scroll/.test(s.overflowY)) e.scrollTop+=Math.max(600,e.clientHeight-100)
    }window.scrollBy(0,900)}"""
NOTIFICATION = re.compile(r"ยังไม่ได้อ่าน.*ติดตามคุณ|unread.*follow(?:ed|ing)? you", re.I)


def on_page_list(page):
    """Other Facebook screens also show profiles that this person does not manage."""
    url = urlsplit(page.url)
    return url.path.rstrip("/") == "/pages" and "your_pages" in parse_qs(url.query).get("category", [])


def read_pages(page):
    rows = json.loads(page.evaluate(discovery_script()))
    found = {}
    for row in rows:
        key = row.get("id") or row.get("assetId") or row.get("vanity")
        if (
            key
            and row.get("kind") == "page"
            and row.get("name")
            and not NOTIFICATION.search(row["name"])
        ):
            found[str(key)] = {"id": str(key), "name": row["name"][:120]}
            picture = row.get("picture", "")
            if isinstance(picture, str) and re.match(
                r"^https://(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)/", picture, re.I
            ):
                found[str(key)]["picture"] = picture
    return list(found.values())


def facebook_assets(page):
    found = {}
    stable=0
    for _ in range(60):
        previous=len(found)
        for item in read_pages(page):
            found[item["id"]] = item
        stable=stable+1 if len(found)==previous else 0
        if stable>=5:
            break
        page.evaluate(NEXT_PAGES_JS)
        page.wait_for_timeout(900)
    accounts = []
    note = ""
    report = page.context.new_page()
    try:
        visit(
            report,
            "https://adsmanager.facebook.com/adsmanager/manage/adsets",
            "ads",
        )
        urls = [report.url] + report.locator('a[href*="act="]').evaluate_all(
            "els=>els.map(e=>e.href)"
        )
        for u in urls:
            n = parse_qs(urlsplit(u).query).get("act", [""])[0]
            if n.isdigit() and n not in accounts:
                accounts.append(n)
    except (ValueError, browser.PlaywrightError):
        note = "เชื่อม Facebook แล้ว แต่ยังอ่านบัญชีโฆษณาไม่ได้"
    finally:
        if not report.is_closed():
            report.close()
    return dict(
        pages=list(found.values()),
        accounts=accounts,
        note=note,
    )


def assert_connected(page, service):
    """Require both signed-in page content and the service's session cookies."""
    host = urlsplit(page.url).hostname or ""
    allowed = {
        "shopee": ("affiliate.shopee.co.th",),
        "ads": ("www.facebook.com", "business.facebook.com", "adsmanager.facebook.com"),
        "meta": ("www.meta.ai", "meta.ai"),
    }
    if host not in allowed[service] or any(
        x in urlsplit(page.url).path for x in ("/login", "/verify", "/checkpoint")
    ):
        raise ValueError("รอเข้าสู่ระบบ")
    if page.locator('input[type="password"]:visible').count():
        raise ValueError("รอเข้าสู่ระบบ")
    cookies = page.context.cookies([page.url])
    valid = {c["name"] for c in cookies if c["value"] not in ("", "-", "0")}
    if service == "shopee":
        if (
            not valid.intersection({"SPC_EC", "SPC_ST", "SPC_U"})
            or not page.get_by_text(
                re.compile("ข้อเสนอ|Product Offer|ค่าคอม"), exact=False
            ).count()
        ):
            raise ValueError("รอเข้าสู่ระบบ Shopee")
    elif service == "ads":
        if "c_user" not in valid:
            raise ValueError("รอเข้าสู่ระบบ Facebook")
    else:
        composer = page.locator(
            '[data-testid="composer-input"][contenteditable=true], [role="textbox"][contenteditable=true], textarea[placeholder*="Ask Meta AI" i]'
        )
        if (
            not composer.count()
            or not any(composer.nth(i).is_visible() for i in range(composer.count()))
            or page.get_by_role(
                "button", name=re.compile("^(Log in|เข้าสู่ระบบ)$", re.I)
            ).count()
        ):
            raise ValueError("รอเข้าสู่ระบบ Meta AI")


def brand(topic):
    with browser.session("meta") as page:
        visit(page, browser.SERVICES["meta"][1], "meta")
        box = page.locator(
            '[data-testid="composer-input"][contenteditable=true]:visible'
        ).first
        box.fill(
            'ตั้งชื่อเพจ Facebook ภาษาไทยและคำอธิบายเพจสั้น ๆ เกี่ยวกับหัวข้อนี้ ตอบแค่ JSON รูปแบบ {"name":"...","bio":"..."} ไม่ต้องใส่ URL หัวข้อ '
            + topic[:100]
        )
        page.locator('[data-testid="composer-send-button"]:visible').first.click()
        answer = page.locator('[data-testid="assistant-message"]').last
        answer.wait_for(timeout=45000)
        for _ in range(75):
            match = re.search(r"\{[^{}]+\}", answer.inner_text())
            if match:
                try:
                    obj = json.loads(match.group())
                    return {"name": str(obj["name"])[:75], "bio": str(obj["bio"])[:220]}
                except (ValueError, KeyError):
                    pass
            page.wait_for_timeout(800)
        raise ValueError("ยังไม่ได้รับชื่อเพจ ลองระบุเอง")
