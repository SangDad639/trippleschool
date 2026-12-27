"""Auth detection uses intercepted pages and app-owned temporary Chrome profiles."""

from pathlib import Path
from contextlib import nullcontext
from tempfile import TemporaryDirectory
from unittest.mock import patch, MagicMock
import unittest
import accounts
import browser
import connections


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        cache=patch.object(connections,"CACHE",Path(temp.name)/"connections.json")
        cache.start()
        self.addCleanup(cache.stop)

    def test_page_picture_is_preserved_and_untrusted_urls_are_omitted(self):
        page = MagicMock()
        page.evaluate.return_value = '[{"id":"one","kind":"page","name":"Page","picture":"https://static.xx.fbcdn.net/picture.jpg"},{"id":"two","kind":"page","name":"Other","picture":"https://fbcdn.net.evil.example/x"}]'
        with patch.object(accounts, "discovery_script", return_value="script"):
            rows = accounts.read_pages(page)
        self.assertEqual(rows[0]["picture"], "https://static.xx.fbcdn.net/picture.jpg")
        self.assertNotIn("picture", rows[1])

    def test_pages_arriving_after_login_are_added_without_navigation(self):
        class StopObserver(Exception):
            pass

        with TemporaryDirectory() as temp:
            (Path(temp) / browser.SERVICES["ads"][0] / "Default").mkdir(parents=True)
            states = {
                "ads": dict(
                    connected=True,
                    label="เชื่อมแล้ว",
                    pages=[],
                    accounts=["existing-account"],
                )
            }
            wake = MagicMock()
            wake.wait.side_effect = [None, StopObserver()]
            with (
                patch.object(connections, "PROFILES", Path(temp)),
                patch.object(connections, "STATES", states),
                patch.dict(connections.WAKE, {"ads": wake}),
                patch.object(browser, "remote", return_value="http://127.0.0.1:1234"),
                patch.object(browser, "session") as session,
                patch.object(accounts, "assert_connected"),
                patch.object(accounts, "scan") as scan,
                patch.object(
                    accounts,
                    "read_pages",
                    side_effect=[[], [dict(id="one", name="เพจที่โหลดช้า")]],
                ),
            ):
                session.return_value.__enter__.return_value.url = browser.SERVICES["ads"][1]
                with self.assertRaises(StopObserver):
                    connections.observe("ads")
                self.assertEqual(
                    states["ads"]["pages"], [dict(id="one", name="เพจที่โหลดช้า")]
                )
                self.assertEqual(states["ads"]["accounts"], ["existing-account"])
                scan.assert_not_called()
                session.assert_called_with("ads", inspect=True)
                session.return_value.__enter__.return_value.goto.assert_not_called()
                session.return_value.__enter__.return_value.context.new_page.assert_not_called()

    def test_observer_never_opens_a_browser_or_tab(self):
        for endpoint in (None, "http://127.0.0.1:1234"):
            playwright = MagicMock()
            context = playwright.chromium.connect_over_cdp.return_value.contexts[0]
            context.pages = []
            with (
                patch.object(browser, "remote", return_value=endpoint),
                patch.object(browser, "sync_playwright") as driver,
            ):
                driver.return_value.__enter__.return_value = playwright
                with self.assertRaises(ValueError):
                    with browser.session("meta", inspect=True):
                        self.fail("No Meta AI tab is open")
                context.new_page.assert_not_called()
                playwright.chromium.launch_persistent_context.assert_not_called()
                playwright.chromium.launch.assert_not_called()

    def test_disconnect_stays_disabled_and_reconnect_clears_session(self):
        states={key:dict(connected=True,pages=[{"id":"old"}]) for key in browser.SERVICES}
        with patch.object(connections,"STATES",states), patch.object(connections,"status"), patch.object(browser,"login") as login:
            result=connections.disconnect("ads")
            self.assertIn("ads",result["services"])
            self.assertIn("meta",result["services"])
            self.assertTrue(states["ads"]["disabled"])
            self.assertNotIn("pages",states["ads"])
            self.assertTrue(states["shopee"]["connected"])
            connections.login("ads")
            login.assert_called_once_with("ads",reset=True)
            self.assertNotIn("disabled",states["ads"])

    def test_a_notification_is_not_a_page(self):
        page = MagicMock()
        page.evaluate.return_value = '[{"id":"1","kind":"page","name":"ยังไม่ได้อ่าน ก และอีก 12 คน ติดตามคุณ5 ชั่วโมง"},{"id":"2","kind":"page","name":"Page"}]'
        with patch.object(accounts, "discovery_script", return_value="script"):
            self.assertEqual([p["id"] for p in accounts.read_pages(page)], ["2"])

    def test_only_the_managed_list_is_a_source_of_pages(self):
        for url, expected in (
            (browser.SERVICES["ads"][1], True),
            ("https://www.facebook.com/", False),
            ("https://www.facebook.com/pages/?category=liked", False),
            ("https://www.facebook.com/profile.php?id=1", False),
        ):
            self.assertEqual(accounts.on_page_list(MagicMock(url=url)), expected, url)

    def test_load_more_button_is_pressed_until_every_page_is_listed(self):
        html = """<div role=main><div id=list></div><div role=button id=more>โหลดเพิ่มเติม</div>
            <div role=button onclick="window.wrong=1">ดูทั้งหมด</div><div role=button onclick="window.wrong=1">เพิ่มเติม</div></div>
            <script>let n=0;const add=()=>{for(let i=0;i<10&&n<45;i++)list.insertAdjacentHTML('beforeend','<p>'+(++n)+'</p>');
            if(n>=45)more.remove()};add();more.onclick=add</script>"""
        found = "()=>JSON.stringify([...document.querySelectorAll('#list p')].map(e=>({id:e.innerText,kind:'page',name:'Page '+e.innerText})))"
        with browser.session() as page:
            page.set_content(html)
            report = MagicMock(url="https://adsmanager.facebook.com/?act=1")
            report.locator.return_value.evaluate_all.return_value = []
            with (
                patch.object(accounts, "discovery_script", return_value=found),
                patch.object(accounts, "visit"),
                patch.object(type(page.context), "new_page", return_value=report),
            ):
                result = accounts.facebook_assets(page)
            self.assertEqual(len(result["pages"]), 45)
            self.assertIsNone(page.evaluate("window.wrong ?? null"))

    def test_more_than_three_page_batches(self):
        page=MagicMock()
        page.context.new_page.return_value.url="https://adsmanager.facebook.com/adsmanager/manage/adsets?act=123"
        page.context.new_page.return_value.locator.return_value.evaluate_all.return_value=[]
        pages=[[dict(id=str(i),name="Page "+str(i))] for i in range(8)]+[[]]*5
        with patch.object(accounts,"read_pages",side_effect=pages), patch.object(accounts,"visit"):
            result=accounts.facebook_assets(page)
        self.assertEqual(len(result["pages"]),8)
        self.assertEqual(result["accounts"],["123"])

    def test_meta_login_requires_facebook(self):
        states = {key: dict(connected=False) for key in browser.SERVICES}
        with (
            patch.object(connections, "STATES", states),
            patch.object(browser, "login") as login,
            patch.object(connections, "status"),
        ):
            with self.assertRaises(ValueError):
                connections.login("meta")
            login.assert_not_called()
            states["ads"]["connected"] = True
            connections.login("meta")
            login.assert_called_once_with("meta")

    def test_scan_never_relaunches_login(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp) / browser.SERVICES["meta"][0] / "Default"
            folder.mkdir(parents=True)
            with (
                patch.object(accounts, "PROFILES", Path(temp)),
                patch.object(browser, "managed") as launch,
                patch.object(browser, "session", side_effect=ValueError("รอเข้าสู่ระบบ")),
            ):
                with self.assertRaises(ValueError):
                    accounts.scan("meta")
                launch.assert_not_called()

    def test_signed_in_content_and_logout(self):
        with browser.session() as page:
            page.route(
                "**/*",
                lambda route: route.fulfill(
                    content_type="text/html; charset=utf-8",
                    body="<h1>ข้อเสนอ ผลิตภัณฑ์</h1><input placeholder=ค้นหาสินค้า>",
                ),
            )
            page.goto("https://affiliate.shopee.co.th/offer/product_offer")
            with self.assertRaises(ValueError):
                accounts.assert_connected(page, "shopee")
            page.context.add_cookies(
                [
                    dict(
                        name="SPC_EC",
                        value="test-session",
                        domain="affiliate.shopee.co.th",
                        path="/",
                    )
                ]
            )
            accounts.assert_connected(page, "shopee")
            page.set_content("<input type=password>")
            with self.assertRaises(ValueError):
                accounts.assert_connected(page, "shopee")
            page.goto("https://affiliate.shopee.co.th/login")
            with self.assertRaises(ValueError):
                accounts.assert_connected(page, "shopee")

    def test_borrowed_chrome_remains_open(self):
        original = browser.subprocess.Popen
        processes = []

        def headless(args, **kwargs):
            process = original([*args, "--headless=new", "--disable-gpu"], **kwargs)
            processes.append(process)
            return process

        with TemporaryDirectory() as temp:
            with (
                patch.object(browser, "PROFILES", Path(temp)),
                patch.object(browser, "SERVICES", {"shopee": ("test", "about:blank")}),
                patch.object(browser, "close_legacy"),
                patch.object(browser.subprocess, "Popen", side_effect=headless),
            ):
                endpoint = browser.managed("shopee")
                try:
                    browser.login("shopee")
                    with browser.session("shopee", inspect=True) as inspected:
                        self.assertEqual(len(inspected.context.pages), 1)
                        inspected.set_content("<h1>Existing login window</h1>")
                    with browser.session("shopee") as task_page:
                        self.assertEqual(len(task_page.context.pages), 2)
                        task_page.set_content("<h1>Task</h1>")
                    with browser.session("shopee", inspect=True) as inspected:
                        self.assertEqual(len(inspected.context.pages), 1)
                        self.assertIn(
                            "Existing login window", inspected.inner_text("body")
                        )
                        context = inspected.context
                        context.route("https://**/*", lambda r:r.fulfill(
                            content_type="text/html", body="<h1>Fixture</h1>"))
                        other = context.new_page()
                        other.goto("https://affiliate.shopee.co.th/offer/custom_link")
                        inspected.goto("https://shopee.co.th/verify/captcha")
                        self.assertEqual(browser.close_setup_tab("shopee", context), 0)
                        self.assertFalse(inspected.is_closed())
                        self.assertFalse(other.is_closed())
                        inspected.goto("https://affiliate.shopee.co.th/offer/custom_link")
                        self.assertEqual(browser.close_setup_tab("shopee", context), 1)
                        self.assertTrue(inspected.is_closed())
                        self.assertFalse(other.is_closed())
                        self.assertEqual(browser.close_setup_tab("shopee", context), 0)
                        driver = MagicMock()
                        driver.chromium.connect_over_cdp.return_value.contexts = [context]
                        with patch.dict(browser.SERVICES, {"shopee": ("test", browser.LINK_FORM)}), patch.object(
                            browser, "sync_playwright", return_value=nullcontext(driver)
                        ):
                            browser.login("shopee", keep_open=True)
                            self.assertEqual(len(context.pages), 2)
                            browser.login("shopee", keep_open=True)
                            self.assertEqual(len(context.pages), 2)
                            self.assertEqual(browser.close_setup_tab("shopee", context), 0)
                            browser.finish_repair("shopee")
                            self.assertEqual(len(context.pages), 1)
                            self.assertFalse(other.is_closed())
                finally:
                    with browser.sync_playwright() as pw:
                        owned = pw.chromium.connect_over_cdp(endpoint)
                        owned.new_browser_cdp_session().send("Browser.close")
                    for process in processes:
                        process.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
