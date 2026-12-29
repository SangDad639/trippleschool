"""Exercise the built storefront with local fixtures. Requires Python Playwright and Chrome."""

import argparse
import json
import mimetypes
from pathlib import Path
import re
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
BASE = "http://localhost"
SLUG = "shopee-affiliate-auto"
SALE = f"/programs/{SLUG}"
FIXTURE_COURSE = 987
FLAG = re.compile(r'(slug:"shopee-affiliate-auto",name:"Shopee Affiliate Auto",access:"paid",comingSoon:)![01]')


def check(browser, mode, evidence):
    mobile = mode in {"soon-mobile", "guest", "approved", "annual"}
    page = browser.new_page(viewport={"width": 390 if mobile else 1366, "height": 850}, service_workers="block")
    page.set_default_timeout(7000)
    errors, calls = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    coming_soon = mode.startswith("soon")
    decision = mode if mode in {"pending", "rejected", "owned"} else None
    user = {"id": 42, "email": "buyer@example.invalid", "isApproved": True, "isYearlyMember": mode == "annual"}
    if mode not in {"guest", "google", "soon-mobile", "soon-desktop"}:
        page.add_init_script("localStorage.setItem('auth_token', 'test')")

    def intercept(route):
        nonlocal decision
        request = route.request
        url = urlparse(request.url)
        if url.netloc == "accounts.google.com" and url.path == "/gsi/client":
            return route.fulfill(content_type="text/javascript", body="""
                window.google = {accounts: {id: {
                    initialize(options) { this.login = options.callback },
                    renderButton(container) {
                        const btn = document.createElement('button');
                        btn.innerText = 'Google fixture';
                        btn.onclick = () => this.login({credential: 'fixture'});
                        container.replaceChildren(btn);
                    },
                    cancel() {}
                }}};
            """)
        if url.netloc != "localhost":
            return route.abort()
        path = unquote(url.path)
        if path.startswith("/api/"):
            result = {}
            if path in {"/api/auth/login", "/api/auth/google"}:
                calls.append(path.split("/")[-1])
                result = {"token": "test", "user": user}
            elif path == "/api/auth/me":
                result = user
            elif path == f"/api/programs/{SLUG}/product":
                calls.append("product")
                if mode == "offline":
                    return route.fulfill(status=404, json={"error": "unavailable"})
                result = {
                    "slug": SLUG, "name": "Shopee Affiliate Auto", "courseId": FIXTURE_COURSE,
                    "price": 990, "discountPrice": None, "isFree": False, "autoApprove": True,
                    "downloadReady": mode != "missing", "owned": mode == "annual" or decision in {"approved", "owned"},
                    "enrollment": {"status": decision} if decision in {"pending", "rejected"} else None,
                }
            elif path == f"/api/programs/{SLUG}/download":
                calls.append("download")
                result = {"url": BASE + "/fixture-download"}
            elif path == f"/api/enrollments/{FIXTURE_COURSE}/enroll" and request.method == "POST":
                if b'name="slip"' not in (request.post_data_buffer or b""):
                    return route.fulfill(status=400, json={"error": "missing slip"})
                calls.append("slip")
                decision = "approved" if mode == "approved" else "pending"
                result = {"status": decision}
            elif path.startswith("/api/enrollments/") and request.method == "POST":
                return route.fulfill(status=404, json={"error": "wrong program"})
            elif path == "/api/courses" or path.endswith("/videos"):
                result = []
            elif path.endswith("/subscription/plans"):
                result = {"plans": [
                    {"slug": "monthly", "is_active": True, "subtotal": 695, "total": 743.65},
                    {"slug": "yearly", "is_active": True, "subtotal": 3945, "total": 4221.15},
                ]}
            return route.fulfill(json=result)
        if path == "/fixture-download":
            return route.fulfill(body="Installer fixture")
        file = (DIST / path.lstrip("/")).resolve()
        if path in {"/", "/login", "/register", "/programs", SALE}:
            file = DIST / "index.html"
        if not file.is_relative_to(DIST) or not file.is_file():
            return route.abort()
        if not coming_soon and file.suffix == ".js" and file.name.startswith("index-"):
            source = FLAG.sub(r"\g<1>!1", file.read_text(encoding="utf-8"))
            return route.fulfill(body=source, content_type="text/javascript")
        return route.fulfill(path=file, content_type=mimetypes.guess_type(file)[0])

    try:
        page.route("**/*", intercept)
        if mode in {"guest", "soon-desktop"}:
            page.goto(BASE + "/", wait_until="domcontentloaded")
            expect(page.locator(f'main a[href="{SALE}"]')).to_have_count(2)
            page.get_by_role("button", name="ค้นหา", exact=True).click()
            page.locator("input[aria-label*=โปรแกรม]:visible").first.fill("Shopee")
            expect(page.locator(f'a[href="{SALE}"]').first).to_be_visible()
            page.goto(BASE + "/programs", wait_until="domcontentloaded")
            expect(page.locator(f'a[href="{SALE}"]').first).to_be_visible()
            page.goto(BASE + "/", wait_until="domcontentloaded")
            hero = page.locator("main > section").first
            expect(hero.get_by_text("Shopee Affiliate Auto", exact=True)).to_be_visible()
            hero.get_by_role("button", name="Thaimart").click()
            expect(hero.get_by_text("Thaimart Affiliate Auto", exact=True)).to_be_visible()
            hero.get_by_role("button", name="Shopee").click()
            hero.locator(f'a[href="{SALE}"]').click()
            page.wait_for_url(BASE + SALE)
            program = ROOT / "programs" / SLUG
            catalog = json.loads((program / "catalog.json").read_text(encoding="utf-8"))["templates"]
            gallery = page.locator("#templates")
            choices = gallery.get_by_role("group").get_by_role("button")
            expect(choices).to_have_count(8)
            for index in range(8):
                source = program / catalog[index]["preview"]
                button = choices.nth(index)
                expect(button).to_have_attribute("aria-label", catalog[index]["name"])
                image = button.locator("img").get_attribute("src")
                assert (DIST / image.lstrip("/")).read_bytes() == source.read_bytes()
                button.click()
                expect(choices.nth(index)).to_have_attribute("aria-pressed", "true")
                assert gallery.locator("figure img").get_attribute("src") == choices.nth(index).locator("img").get_attribute("src")
            if mode == "guest":
                hero = page.locator("main > section").first
                expect(hero.get_by_text(re.compile(r"1,059\.30"))).to_be_visible()
                hero.get_by_role("link", name="ดูแพ็กเกจ").click()
                page.wait_for_url(BASE + SALE + "#pricing")
        else:
            page.goto(BASE + SALE + "#pricing", wait_until="domcontentloaded")
        pricing = page.locator("#pricing")
        buy = pricing.get_by_role("button", name="ซื้อขาด 990 บาท")
        download = pricing.get_by_role("button", name="ดาวน์โหลดสำหรับ Windows")
        if coming_soon:
            expect(pricing.get_by_text("ยังไม่เปิดให้ซื้อหรือดาวน์โหลด", exact=False)).to_be_visible()
            expect(pricing.get_by_role("button")).to_have_count(0)
            assert "product" not in calls
        elif mode in {"offline", "missing"}:
            expect(pricing.get_by_text("ยังไม่เปิดรับชำระเงิน")).to_be_visible()
            expect(buy).to_have_count(0)
        elif mode in {"owned", "annual"}:
            expect(download).to_be_visible()
        else:
            expect(pricing.get_by_text(re.compile(r"1,059\.30"))).to_be_visible()
            expect(pricing.get_by_text("฿3,945", exact=True)).to_be_visible()
            expect(pricing.get_by_text("เฉลี่ย ฿328.75 ต่อเดือน เมื่อชำระรายปี", exact=True)).to_be_visible()
            expect(pricing.get_by_text("ประหยัด ฿4,395 ต่อปี เทียบจ่ายรายเดือน")).to_be_visible()
            expect(pricing.locator('img[src$="/shopee.svg"]')).to_be_visible()
            expect(pricing.get_by_text("รวม VAT ฿4,221.15")).to_be_visible()
            if mode in {"pending", "rejected"}:
                pricing.get_by_role("button", name="ส่งสลิปใหม่").click()
            else:
                buy.click()
            if mode == "google":
                page.wait_for_url("**/login?redirect=**")
                page.get_by_role("button", name="Google fixture").click()
                page.wait_for_url(BASE + SALE)
                assert "google" in calls
                buy.click()
            if mode == "guest":
                page.wait_for_url("**/login?redirect=**")
                login_url = page.url
                if evidence:
                    page.screenshot(path=evidence / "shopee-web-login.png")
                page.get_by_role("button", name="สมัครสมาชิก", exact=True).click()
                page.wait_for_url("**/register?redirect=**")
                page.get_by_role("button", name="เข้าสู่ระบบ", exact=True).click()
                page.wait_for_url(login_url)
                page.locator("input[type=email]").fill(user["email"])
                page.locator("input[type=password]").fill("fixture-password")
                page.locator("form button[type=submit]").click()
                page.wait_for_url(BASE + SALE)
                assert "login" in calls
                buy.click()
            dialog = page.get_by_role("dialog")
            expect(dialog.get_by_role("heading", name="ซื้อ Shopee Affiliate Auto")).to_be_visible()
            expect(dialog.get_by_text(re.compile(r"1,059\.30"))).to_be_visible()
            dialog.locator("input[type=file]").set_input_files(DIST / "programs/affiliate-link-post/thaimart-icon.png")
            dialog.get_by_role("button", name="ยืนยัน", exact=True).click()
            expect(dialog).not_to_be_visible()
            if mode == "approved":
                expect(download).to_be_visible()
            else:
                expect(pricing.get_by_text("ส่งสลิปแล้ว รอตรวจสอบ", exact=True)).to_be_visible()
            assert calls.count("slip") == 1
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
        if evidence:
            pricing.scroll_into_view_if_needed()
            page.screenshot(path=evidence / f"shopee-{mode}.png")
        if mode in {"owned", "annual", "approved"}:
            download.click()
            page.wait_for_url("**/fixture-download")
            assert calls.count("download") == 1
        assert not errors, errors
        print(f"PASS {mode}")
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    if args.evidence:
        args.evidence.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        for mode in ("soon-mobile", "soon-desktop", "guest", "google", "approved", "owned", "annual", "missing", "offline", "pending", "rejected"):
            check(browser, mode, args.evidence)
        browser.close()


if __name__ == "__main__":
    main()
