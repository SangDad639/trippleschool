"""UI-only Facebook actions. Requires a locally verified mapping for the account."""

import os
import re
import subprocess
import json
import socket
import threading
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler
from core import BKK, ROOT, read, write, now, money, update, verification_request, clear_verification

sys.path.insert(0, str(ROOT / ".deps"))
from playwright.sync_api import sync_playwright, expect, Error
from triple_bridge import PROFILES

PlaywrightError = Error

CHROME = os.getenv(
    "STUDIO_CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe"
)
SERVICES = {
    "shopee": ("shopee", "https://affiliate.shopee.co.th/offer/product_offer"),
    "meta": ("persist-meta_ai-studio", "https://www.meta.ai/"),
    "ads": (
        "ads" if (PROFILES / "ads" / "Default").exists() else "persist-meta_ai-studio",
        "https://www.facebook.com/pages/?category=your_pages",
    ),
}
LAUNCH_LOCK = threading.Lock()


def remote(service):
    """Find only the debugging endpoint recorded for this app's profile."""
    path = PROFILES / SERVICES[service][0] / "studio-browser.json"
    if not path.exists():
        return None
    try:
        saved = read(path)
        url = f"http://127.0.0.1:{int(saved['port'])}"
        with build_opener(ProxyHandler({})).open(
            url + "/json/version", timeout=0.7
        ) as res:
            data = json.load(res)
        if data["webSocketDebuggerUrl"] == saved["browser"]:
            return url
    except (OSError, ValueError, KeyError):
        pass
    return None


def close_legacy(profile):
    """Gracefully reopen the app-owned login window, keeping its saved session."""
    if os.name != "nt":
        return
    script = r"""
$target='--user-data-dir='+$env:STUDIO_LOGIN_PROFILE
$owned=@(Get-CimInstance Win32_Process -Filter "Name = 'chrome.exe'" | Where-Object {
    $_.CommandLine -and $_.CommandLine -match ([regex]::Escape($target)+'(?=["\s]|$)') -and $_.CommandLine -notlike '*--type=*'
})
foreach($item in $owned) {
    $p=Get-Process -Id $item.ProcessId -ErrorAction Stop
    if (!$p.CloseMainWindow()) { throw 'Cannot reopen login window' }
    if (!$p.WaitForExit(12000)) { throw 'Login window is still open' }
}
"""
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "STUDIO_LOGIN_PROFILE": str(profile)},
        capture_output=True,
        timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode:
        raise ValueError("ปิดหน้าต่างล็อกอินเดิมหนึ่งครั้งเพื่อใช้การเชื่อมต่ออัตโนมัติ")


def managed(service):
    with LAUNCH_LOCK:
        endpoint = remote(service)
        if endpoint:
            return endpoint
        folder, _ = SERVICES[service]
        profile = PROFILES / folder
        profile.mkdir(parents=True, exist_ok=True)
        close_legacy(profile)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        subprocess.Popen(
            [
                CHROME,
                "--user-data-dir=" + str(profile),
                "--no-first-run",
                "--remote-debugging-address=127.0.0.1",
                f"--remote-debugging-port={port}",
                "about:blank",
            ]
        )
        endpoint = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                with build_opener(ProxyHandler({})).open(
                    endpoint + "/json/version", timeout=0.5
                ) as res:
                    data = json.load(res)
                write(
                    profile / "studio-browser.json",
                    {"port": port, "browser": data["webSocketDebuggerUrl"]},
                )
                return endpoint
            except (OSError, ValueError, KeyError):
                time.sleep(0.25)
        raise ValueError("เปิดหน้าต่างเข้าสู่ระบบไม่สำเร็จ ลองอีกครั้ง")


def target_id(context, page):
    cdp = context.new_cdp_session(page)
    try:
        return cdp.send("Target.getTargetInfo")["targetInfo"]["targetId"]
    finally:
        cdp.detach()


def foreground(page):
    """Select the requested tab and restore only its browser's Windows window."""
    page.bring_to_front()
    if sys.platform != "win32" or not page.context.browser:
        return
    try:
        session = page.context.browser.new_browser_cdp_session()
        try:
            processes = session.send("SystemInfo.getProcessInfo")["processInfo"]
            pid = next(p["id"] for p in processes if p["type"] == "browser")
        finally:
            session.detach()
        raise_window(pid, page.title())
    except (PlaywrightError, StopIteration, KeyError, OSError):
        # The selected tab is still available if the operating system denies focus.
        return


def raise_window(pid, title):
    import ctypes
    from ctypes import wintypes as wt
    win = ctypes.WinDLL("user32", use_last_error=True)
    callback = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    windows = []

    @callback
    def collect(hwnd, _):
        owner = wt.DWORD()
        hwnd = wt.HWND(hwnd)
        win.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and win.IsWindowVisible(hwnd) and not win.GetWindow(hwnd, 4):
            label = ctypes.create_unicode_buffer(1024)
            win.GetWindowTextW(hwnd, label, len(label))
            if label.value:
                windows.append((hwnd.value, label.value))
        return True

    win.EnumWindows(collect, 0)
    matches = [h for h, label in windows if title and title in label]
    if len(windows) == 1:
        matches = [windows[0][0]]
    if len(matches) != 1:
        return
    hwnd = wt.HWND(matches[0])
    if win.IsIconic(hwnd):
        win.ShowWindow(hwnd, 9)
    if not win.SetForegroundWindow(hwnd):
        # Windows can decline a focus request from a background server.
        # Briefly raise the window without leaving it pinned above other apps.
        flags = 0x0001 | 0x0002 | 0x0040
        win.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)
        win.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)
        win.SetForegroundWindow(hwnd)


def login(service, keep_open=False, reset=False):
    managed(service)
    with sync_playwright() as pw:
        connected = pw.chromium.connect_over_cdp(remote(service))
        context = connected.contexts[0]
        if reset:
            domain = r"(^|\.)shopee\.co\.th$" if service == "shopee" else r"(^|\.)(facebook\.com|meta\.ai|meta\.com)$"
            context.clear_cookies(domain=re.compile(domain))
        marker = PROFILES / SERVICES[service][0] / ("studio-setup-" + service + ".json")
        if keep_open and marker.exists():
            setup = read(marker)
            if setup.get("keep_open") and setup.get("endpoint") == remote(service):
                for tab in context.pages:
                    if target_id(context, tab) == setup.get("target"):
                        foreground(tab)
                        return
        page = next((p for p in context.pages if p.url == "about:blank"), None)
        if page is None:
            page = context.new_page()
        write(marker, dict(target=target_id(context, page), endpoint=remote(service), keep_open=keep_open))
        if keep_open:
            foreground(page)
        page.goto(SERVICES[service][1], wait_until="domcontentloaded")
        foreground(page)


def close_setup_tab(service, context=None):
    """Close only the recorded Studio login tab after its service has finished."""
    marker = PROFILES / SERVICES[service][0] / ("studio-setup-" + service + ".json")
    if not marker.exists():
        return 0
    try:
        setup = read(marker)
        if setup.get("keep_open"):
            return 0
        endpoint = remote(service)
        if not endpoint or setup["endpoint"] != endpoint:
            return 0
        if context is None:
            with sync_playwright() as pw:
                client = pw.chromium.connect_over_cdp(endpoint)
                return close_setup_tab(service, client.contexts[0])
        for page in list(context.pages):
            target = target_id(context, page)
            if target != setup["target"]:
                continue
            url = urlsplit(page.url)
            allowed = {
                "shopee": ({"affiliate.shopee.co.th"}, {"/offer/product_offer", "/offer/custom_link"}),
                "ads": ({"www.facebook.com", "business.facebook.com"}, {"/pages"}),
                "meta": ({"www.meta.ai", "meta.ai"}, {""}),
            }
            hosts, paths = allowed[service]
            if url.scheme != "https" or url.hostname not in hosts or url.path.rstrip("/") not in paths:
                return 0
            # Keep input the user may still be editing, including an unfinished prompt.
            if service == "meta" and page.locator(
                'textarea:visible,[contenteditable="true"]:visible'
            ).evaluate_all("xs=>xs.some(x=>(x.value||x.innerText||'').trim())"):
                return 0
            page.close()
            marker.unlink(missing_ok=True)
            return 1
        marker.unlink(missing_ok=True)
    except (OSError, PlaywrightError, ValueError, KeyError):
        # Cleanup must not turn a completed job into a failed job.
        return 0
    return 0


def finish_repair(service):
    marker = PROFILES / SERVICES[service][0] / ("studio-setup-" + service + ".json")
    if marker.exists():
        setup = read(marker)
        setup["keep_open"] = False
        write(marker, setup)
        close_setup_tab(service)


class MissingTab(ValueError):
    """No open tab to check. Closing the tab does not revoke the session."""


@contextmanager
def session(service=None, inspect=False, keep_setup=False):
    with sync_playwright() as pw:
        endpoint = remote(service) if service else None
        if endpoint:
            connected = pw.chromium.connect_over_cdp(endpoint)
            context = connected.contexts[0]
            host = urlsplit(SERVICES[service][1]).hostname
            existing = next(
                (
                    p
                    for p in context.pages
                    if (urlsplit(p.url).hostname or "").removeprefix("www.")
                    == (host or "").removeprefix("www.")
                ),
                None,
            )
            if inspect and existing is None:
                raise MissingTab("รอเข้าสู่ระบบ")
            page = existing if inspect and existing else context.new_page()
            owned = page is not existing
            completed = False
            page.set_default_timeout(12000)
            try:
                yield page
                completed = True
            except Exception:
                if (
                    keep_setup
                    and not page.is_closed()
                    and page.url.startswith("https://www.facebook.com/pages/create")
                    and page.get_by_text(
                        re.compile(r"ขั้นตอนที่\s*[1-5]|Step [1-5] of 5")
                    ).count()
                ):
                    owned = False
                raise
            finally:
                if owned and not page.is_closed():
                    page.close()
                if completed and not inspect:
                    close_setup_tab(service, context)
            return
        if inspect:
            raise MissingTab("รอเข้าสู่ระบบ")
        if service:
            browser = pw.chromium.launch_persistent_context(
                str(PROFILES / SERVICES[service][0]),
                executable_path=CHROME,
                headless=False,
            )
            page = browser.pages[0] if browser.pages else browser.new_page()
        else:
            browser = pw.chromium.launch(executable_path=CHROME)
            page = browser.new_page(viewport={"width": 1080, "height": 1080})
        page.set_default_timeout(12000)
        try:
            yield page
        finally:
            browser.close()


LINK_FORM = "https://affiliate.shopee.co.th/offer/custom_link"


class ShopeeLimited(ValueError):
    code = "shopee_traffic"

    def __init__(self):
        super().__init__("Shopee จำกัดการสร้างลิงก์ชั่วคราว ยังไม่มี CAPTCHA ให้กด")


def has_challenge(page):
    # Some redirects render a challenge before changing the address bar.
    return page.locator(
        '#captcha:visible, #captcha-container:visible, #shopee-captcha:visible, '
        '[class*="captcha-slider" i]:visible, [class*="captcha__" i]:visible, '
        'iframe[src*="captcha" i]:not([src*="size=invisible" i]):visible, '
        'iframe[title*="captcha" i]:not([src*="size=invisible" i]):visible, '
        '[role="dialog"]:visible:has-text("เลื่อนตัวเลื่อน"), '
        '[role="dialog"]:visible:has-text("ยืนยันว่าคุณเป็นมนุษย์")'
    ).count() > 0


def shopee_screen(page, *, settle=True, product=False):
    if page.is_closed():
        raise ValueError("หน้าต่าง Shopee ถูกปิด กดทำต่อเพื่อเปิดใหม่")
    address = page.url
    url = urlsplit(address)
    if url.scheme == "https" and (url.hostname == "shopee.co.th" or (url.hostname or "").endswith(".shopee.co.th")):
        if has_challenge(page):
            return "captcha"
        if url.path.startswith("/verify/traffic"):
            # Give the page a chance to finish rendering, without reloading it.
            for _ in range(6 if settle else 0):
                page.wait_for_timeout(250)
                if page.url != address:
                    return shopee_screen(page,settle=False,product=product)
                if has_challenge(page):
                    return "captcha"
            raise ShopeeLimited()
        if url.path.startswith("/verify/"):
            return "captcha"
        if "/login" in url.path:
            raise ValueError("กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้ง แล้วกดทำต่อ")
        if product and url.hostname in ("shopee.co.th","www.shopee.co.th","m.shopee.co.th","s.shopee.co.th"):
            return "product"
    guard(page, "shopee")
    return "affiliate"


def wait_for_shopee(page, folder, source="links"):
    """Keep the same tab open for the operator. Do not interact with the challenge."""
    if shopee_screen(page,product=source=="products") != "captcha":
        return False
    if folder is None:
        raise ValueError("Shopee ขอให้ยืนยัน CAPTCHA")
    request = verification_request(folder, source)
    focus = folder / "shopee-focus.json"
    try:
        update(folder, message="กรุณายืนยัน CAPTCHA ในหน้าต่าง Shopee แล้วระบบจะทำต่อเอง")
        foreground(page)
        while shopee_screen(page,product=source=="products") == "captcha":
            if (folder / "pause").exists():
                raise LinkPaused()
            if focus.exists():
                if read(focus) == request["id"]:
                    foreground(page)
                focus.unlink(missing_ok=True)
            page.wait_for_timeout(500)
        update(folder, message="ยืนยันแล้ว กำลังตรวจสินค้า Shopee ต่อ" if source in ("offers","products")
               else "กลับจากหน้ายืนยันแล้ว กำลังตรวจฟอร์ม Shopee")
        return True
    finally:
        clear_verification(folder)


class LinkPaused(Exception):
    pass


class MissingAffiliateLink(ValueError):
    """The form was available, but no unique link was returned for this product."""


def custom_link(page, p, folder=None):
    step = "เปิดหน้าสร้างลิงก์"
    try:
        page.goto(LINK_FORM, wait_until="domcontentloaded", timeout=30000)
        step = "หาช่องใส่ลิงก์สินค้า"
        box = page.locator("textarea:visible")
        for _ in range(100):
            if wait_for_shopee(page, folder) and not page.url.startswith(LINK_FORM):
                page.goto(LINK_FORM, wait_until="domcontentloaded", timeout=30000)
                continue
            if box.count():
                break
            page.wait_for_timeout(250)
        else:
            raise ValueError("Shopee ไม่แสดงช่องใส่ลิงก์สินค้า กดทำต่อเพื่อลองใหม่")
        shop, item = p["key"].split("-")
        box.fill(f"https://shopee.co.th/product/{shop}/{item}")
        step = "กรอก Sub ID 1"
        mapping = ROOT / "account.local.json"
        override = read(mapping).get("shopee", {}).get("sub_id") if mapping.exists() else None
        sub = page.locator(override or (
            '#customLink_sub_id1:visible,input[placeholder*="Sub ID 1" i]:visible,'
            'input[placeholder*="Sub_id1" i]:visible,input[placeholder*="sub_id_1" i]:visible'
        ))
        if not override and not sub.count():
            sub = page.get_by_role("textbox", name=re.compile(r"^sub[ _-]?id[ _-]?1\b", re.I))
        sub.fill(p["tag"])
        if sub.input_value() != p["tag"]:
            raise ValueError("Shopee ไม่ได้บันทึก Sub ID")
        pattern = r"https://s\.shopee\.co\.th/[A-Za-z0-9_-]+"

        def links():
            body = page.locator("body").inner_text()
            values = page.locator("input:visible,textarea:visible").evaluate_all(
                "els=>els.map(e=>e.value)"
            )
            return set(re.findall(pattern, body + "\n" + "\n".join(values)))

        before = links()
        step = "กดปุ่มรับลิงก์"
        button = page.get_by_role("button", name="เอา ลิงก์", exact=True)
        if not button.count():
            button = page.get_by_role("button", name=re.compile(r"^((เอา|รับ)\s*ลิงก์|get link)$", re.I))
        button.click()
        step = "อ่านลิงก์ติดตาม"
        for _ in range(50):
            wait_for_shopee(page, folder)
            new = links() - before
            if len(new) == 1:
                return new.pop()
            page.wait_for_timeout(500)
        raise MissingAffiliateLink("Shopee ยังไม่แสดงลิงก์ใหม่พร้อม Sub ID กรุณาตรวจผลก่อนกดทำต่อ")
    except PlaywrightError as exc:
        if page.is_closed():
            raise ValueError("หน้าต่าง Shopee ถูกปิด กดทำต่อเพื่อเปิดใหม่") from exc
        if wait_for_shopee(page, folder):
            if step in ("เปิดหน้าสร้างลิงก์", "หาช่องใส่ลิงก์สินค้า", "กรอก Sub ID 1"):
                return custom_link(page, p, folder)
            raise ValueError("กลับจากหน้ายืนยันแล้ว กรุณาตรวจผลการสร้างลิงก์ก่อนกดทำต่อ") from exc
        raise ValueError(f"Shopee ติดขั้นตอน{step} กรุณาตรวจหน้าสร้างลิงก์แล้วกดทำต่อ") from exc


def config():
    file = ROOT / "account.local.json"
    if not file.exists():
        raise ValueError("ยังไม่ได้จับคู่ช่องรายงานและปุ่ม Ads Manager ของบัญชีนี้")
    return read(file)


def guard(page, service):
    guard_url(page.url, service)


def guard_url(raw, service):
    url = urlsplit(raw)
    allowed = {
        "ads": {"adsmanager.facebook.com", "business.facebook.com", "www.facebook.com"},
        "shopee": {"affiliate.shopee.co.th"},
    }
    if url.scheme != "https" or url.hostname not in allowed[service]:
        raise ValueError("หน้าเว็บไม่ตรงกับบริการที่เลือก กรุณาตรวจการเข้าสู่ระบบ")


def open_view(page, cfg, service):
    guard_url(cfg["url"], service)
    page.goto(cfg["url"], wait_until="domcontentloaded")
    guard(page, service)
    page.get_by_text(cfg["account"], exact=True).wait_for()
    expect(page.locator(cfg["date"])).to_have_text(now().date().isoformat())
    page.locator(cfg["complete"]).wait_for()


def assert_text(node, value):
    if node.inner_text().strip() != str(value):
        raise ValueError("ค่าในหน้าเว็บไม่ตรงกับที่กำหนด")


def table(page, cfg):
    return [
        {k: row.locator(sel).inner_text().strip() for k, sel in cfg["columns"].items()}
        for row in page.locator(cfg["row"]).all()
    ]


def active_budget(rows, cfg):
    total = money(0)
    for row in rows:
        if row["active"] == cfg["off"]:
            continue
        if row["active"] != cfg["on"] or row["currency"] != "THB":
            raise ValueError("มีชุดที่ตรวจสถานะหรือสกุลเงินไม่ได้")
        try:
            total += money(row["budget"])
        except ArithmeticError as exc:
            raise ValueError("อ่านงบรายวันของบางชุดไม่ได้") from exc
    return total


def verify_capacity(page, cfg, increase):
    limit = cfg.get("account_daily_limit")
    if limit is None and cfg.get("allow_unlimited_account") is not True:
        raise ValueError("ยังไม่กำหนดเพดานงบรวมบัญชีใน account.local.json")
    page.locator(cfg["complete"]).wait_for()
    total = active_budget(table(page, cfg), cfg)
    if limit is not None and total + money(increase) > money(limit):
        raise ValueError("งบรวมชุดที่เปิดและงบใหม่เกินเพดานบัญชี")


def budget_preview(account):
    cfg = config()["ads"]
    if cfg["account"] != account:
        raise ValueError("บัญชีไม่ตรงกับการตั้งค่า")
    with session("ads") as page:
        open_view(page, cfg, "ads")
        total = active_budget(table(page, cfg), cfg)
    return dict(
        account=account,
        total=float(total),
        limit=cfg.get("account_daily_limit"),
        stamp=now().isoformat(),
    )


def snapshot(plan, *, ads_only=False):
    cfg = config()
    if plan.get("account", cfg["ads"]["account"]) != cfg["ads"]["account"]:
        raise ValueError("บัญชีโฆษณาไม่ตรงกับแผน")
    day = now().date().isoformat()
    stamp, orders = None, []
    if not ads_only:
        with session("shopee") as page:
            c = cfg["shopee"]
            open_view(page, c, "shopee")
            stamp = page.locator(c["as_of"]).inner_text().strip()
            orders = table(page, c)
            for r in orders:
                r["quantity"] = int(r["quantity"])
                r["state"] = c["states"].get(r["state"], "unknown")
    with session("ads") as page:
        c = cfg["ads"]
        open_view(page, c, "ads")
        sets = {}
        tags = {p["tag"] for p in plan["sets"]}
        for row in table(page, c):
            tag = row["tag"]
            if tag not in tags:
                continue
            if tag in sets:
                raise ValueError("ชื่อชุดโฆษณาซ้ำ")
            if row["active"] not in (c["on"], c["off"]):
                raise ValueError("อ่านสถานะชุดโฆษณาไม่ได้")
            sets[tag] = dict(
                budget=float(money(row["budget"])),
                spent=float(money(row["spent"])),
                active=row["active"] == c["on"],
                currency=row["currency"],
            )
    return dict(
        sets=sets, orders=orders, day=day, as_of=stamp, complete=tags == sets.keys()
    )


def steps(page, actions, values, files=()):
    # Local mapping contains selectors and fixed actions only. Product text is never a selector.
    for action in actions:
        guard(page, "ads")
        op, selector, *args = action
        node = page.locator(selector)
        value = values[args[0]] if args else ""
        if op == "click":
            node.click()
        elif op == "fill":
            node.fill(str(value))
            if node.input_value() != str(value):
                raise ValueError("กรอกข้อมูลไม่สำเร็จ")
        elif op == "files":
            node.set_input_files([str(x) for x in files])
        elif op == "verify":
            expect(node).to_have_text(str(value))
        elif op == "wait":
            node.wait_for()
        else:
            raise ValueError("ไม่รู้จักคำสั่งหน้าเว็บ")


def publish(d, plan, cfg):
    """A one-shot UI sequence. Uncertain results keep the lock for operator reconciliation."""
    if cfg.get("driver") == "meta-ui":
        import facebook_ads
        return facebook_ads.publish(d, plan)
    flow = cfg["create"]
    for key in (
        "campaign",
        "set",
        *{ad["kind"] for p in plan["sets"] for ad in p["ads"]},
        "publish",
        "receipt",
    ):
        if not flow.get(key):
            raise ValueError("ยังบันทึกขั้นตอนสร้างแคมเปญไม่ครบ")
    values = {"campaign": plan["name"], "currency": "THB", "total": plan["initial"]}
    for product in plan["sets"]:
        for ad in product["ads"]:
            if ad["kind"] == "carousel":
                uploads = sum(step[0] == "files" for step in flow["carousel"])
                if uploads != 1 or len(ad["files"]) != 4 or len(set(ad["files"])) != 4:
                    raise ValueError("ต้องอัปโหลดรูป 4 ไฟล์พร้อมกันในโฆษณาเดียว")
    timing, review, at = [], [], None
    if "start_at" in plan or "start_mode" in plan:
        if cfg.get("timezone") != "Asia/Bangkok" or plan["account"] != cfg["account"]:
            raise ValueError("ตรวจบัญชีและเขตเวลาก่อนเผยแพร่")
        values.update(page=plan["page"], objective=plan["objective"])
        mode = plan.get("start_mode", "scheduled")
        timing = flow.get(mode, [])
        if mode == "immediate" and plan.get("start_at") is None:
            if not timing or not cfg.get("immediate_label"):
                raise ValueError("ยังไม่ได้ตั้งขั้นตอนเริ่มทันทีใน Ads Manager")
            values["timing"] = cfg["immediate_label"]
            review = flow.get("review_immediate", [])
            time_fields = ("timing",)
        elif mode == "scheduled" and plan.get("start_at"):
            at = datetime.fromisoformat(plan["start_at"])
            if at.tzinfo is None or at <= now():
                raise ValueError("พ้นเวลาเริ่มยิงแอด กรุณาเลือกเวลาใหม่")
            at = at.astimezone(BKK)
            values.update(date=at.date().isoformat(), time=at.strftime("%H:%M"))
            review = flow.get("review", [])
            time_fields = ("date", "time")
        else:
            raise ValueError("เวลาเริ่มยิงแอดในแผนไม่ถูกต้อง")
        for name in ("objective", "page", *time_fields, "total", "campaign", "currency"):
            if not any(
                len(step) == 3 and step[0] == "verify" and step[2] == name
                for step in review
            ):
                raise ValueError("ยังไม่ตั้งจุดตรวจข้อมูลก่อนเผยแพร่ • " + name)
    with session("ads") as page:
        open_view(page, cfg, "ads")
        verify_capacity(page, cfg, plan["initial"])
        with (d / "publishing.lock").open("x") as f:
            f.write(now().isoformat())
        steps(page, flow["campaign"], values)
        for p in plan["sets"]:
            values.update(
                tag=p["tag"], budget=p["budget"], link=p["link"], caption=p["caption"]
            )
            steps(page, flow["set"], values)
            steps(page, timing, values)
            for ad in p["ads"]:
                values["name"] = ad["name"]
                values.update(
                    link=ad.get("link", p["link"]),
                    caption=ad.get("caption", p["caption"]),
                )
                steps(page, flow[ad["kind"]], values, [d / f for f in ad["files"]])
        if review:
            steps(page, review, values)
            if at is not None and at <= now():
                raise ValueError("พ้นเวลาตั้งแคมเปญแล้ว")
        steps(page, flow["publish"], values)
        steps(page, flow["receipt"], values)
        write(
            d / "published.json", {"campaign": plan["name"], "time": now().isoformat()}
        )


def change(page, cfg, tag, decision):
    guard(page, "ads")

    def row():
        return page.locator(cfg["row"]).filter(has=page.get_by_text(tag, exact=True))

    c = cfg["columns"]
    assert_text(row().locator(c["tag"]), tag)
    assert_text(row().locator(c["currency"]), "THB")
    resume = decision["action"] == "reset" and decision.get("resume")
    assert_text(row().locator(c["active"]), cfg["off"] if resume else cfg["on"])
    if money(row().locator(c["budget"]).inner_text()) != money(decision["budget"]):
        raise ValueError("งบชุดนี้เปลี่ยนไปแล้ว")
    if decision["action"] == "pause":
        row().locator(cfg["toggle"]).click()
        expect(row().locator(c["active"])).to_have_text(cfg["off"])
    elif decision["action"] not in ("scale", "reset"):
        raise ValueError("ไม่รู้จักคำสั่งปรับงบ")
    elif money(decision["target"]) != money(decision["budget"]):
        delta = money(decision["target"]) - money(decision["budget"])
        if decision["action"] == "reset" and delta > 0:
            raise ValueError("งบก่อนรีเซ็ตต่ำกว่างบตั้งต้น")
        if delta > 0:
            verify_capacity(page, cfg, delta)
        row().locator(cfg["edit"]).click()
        field = page.locator(cfg["budget_input"])
        field.fill(str(decision["target"]))
        if money(field.input_value()) != money(decision["target"]):
            raise ValueError("งบไม่ตรง")
        guard(page, "ads")
        page.locator(cfg["save"]).click()
        for _ in range(20):
            if money(row().locator(c["budget"]).inner_text()) == money(
                decision["target"]
            ):
                break
            time.sleep(0.5)
        else:
            raise ValueError("ยังยืนยันงบใหม่ไม่ได้")
    if resume:
        verify_capacity(page, cfg, decision["target"])
        assert_text(row().locator(c["active"]), cfg["off"])
        guard(page, "ads")
        row().locator(cfg["toggle"]).click()
        expect(row().locator(c["active"])).to_have_text(cfg["on"])
