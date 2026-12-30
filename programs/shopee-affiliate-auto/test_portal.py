"""The portal code in a real Chrome against pretend Shopee pages. Every request is answered here."""
import json
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import urlsplit

import shopee_api as api
import shopee_chrome as chrome
import shopee_portal as portal
from errors import ServiceError

PRODUCT = "https://shopee.co.th/product/7/11"
FORM = """<!doctype html><meta charset="utf-8"><textarea id="box"></textarea>
<button onclick="fetch('/api/v3/gql?q=batchCustomLink',{method:'POST',body:document.getElementById('box').value})">เอา ลิงก์</button>"""


class FakeShop:
    def __init__(self):
        self.signed_in, self.form = True, FORM
        self.lists, self.asked, self.typed = [], [], []      # list answers: (status, body) in turn
        self.forms, self.link_status = 0, 200
        self.link = dict(shortLink="https://s.shopee.co.th/abc", longLink=PRODUCT, failCode=0)

    def handle(self, route):
        url = urlsplit(route.request.url)

        def answer(body, status=200, kind="application/json"):
            route.fulfill(status=status, content_type=kind + "; charset=utf-8",
                          body=body if isinstance(body, str) else json.dumps(body))
        if url.path == "/api/v3/user/profile":
            data = {"code": 0, "data": {"shopee_user_name": "ร้านของฉัน"}}
            answer(data if self.signed_in else {"code": 30002})
        elif url.path == "/api/v3/offer/product/list":
            self.asked.append(url.query)
            status, body = self.lists.pop(0) if self.lists else (200, {"data": {"list": []}})
            answer(body, status)
        elif url.path == "/offer/custom_link":
            self.forms += 1
            answer(self.form, kind="text/html")
        elif url.path == "/api/v3/gql":
            self.typed.append(route.request.post_data)
            answer({"data": {"batchCustomLink": [self.link]}}, self.link_status)
        elif url.hostname.endswith("shopee.co.th"):
            answer("<!doctype html><p>page</p>", kind="text/html")
        else:
            route.abort()


class BrowserCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            path = chrome.chrome_path()
            from playwright.sync_api import sync_playwright
        except (RuntimeError, ImportError) as exc:
            raise unittest.SkipTest(str(exc))
        cls.playwright = sync_playwright().start()
        # Nothing may leave this computer, also not a request the routes do not see.
        cls.browser = cls.playwright.chromium.launch(executable_path=path, headless=True,
                                                     args=["--host-resolver-rules=MAP * ~NOTFOUND"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.shop = FakeShop()
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.context.route("**/*", self.shop.handle)
        self.page = self.context.new_page()

    def go(self, address=portal.OFFER_PAGE):
        self.page.goto(address)
        return self.page


class ScreenTests(BrowserCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(portal, "SETTLE_LINK", 0)
        patch.start()
        self.addCleanup(patch.stop)

    def test_where_the_tab_is(self):
        for address, expected in ((portal.OFFER_PAGE, "ok"),
                                  ("https://shopee.co.th/buyer/login?next=x", "login"),
                                  ("https://shopee.co.th/verify/captcha?x=1", "captcha"),
                                  ("https://shopee.co.th/verify/traffic", "traffic"),
                                  ("https://shopee.co.th/", "other")):
            self.assertEqual(portal.screen(self.go(address)), expected, address)

    def test_signed_in_name(self):
        self.assertEqual(portal.profile_name(self.go()), "ร้านของฉัน")
        self.shop.signed_in = False
        self.assertEqual(portal.profile_name(self.page), "")

    def test_waiting_for_the_person_to_sign_in(self):
        self.go()
        self.assertEqual(portal.wait_signed_in(self.context, seconds=10), ("ร้านของฉัน", ""))
        self.shop.signed_in = False
        with self.assertRaises(ServiceError) as caught:
            portal.wait_signed_in(self.context, seconds=2)
        self.assertEqual(caught.exception.kind, "login")
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            portal.wait_signed_in(self.context, cancel, seconds=10)


    def test_an_account_without_affiliate_access_is_not_called_connected(self):
        self.go()
        self.shop.lists = [(403, {})] * 5
        with self.assertRaises(ServiceError) as caught:
            portal.wait_signed_in(self.context, seconds=30)
        self.assertIn("สมัคร Shopee Affiliate", str(caught.exception))
        self.assertEqual(len(self.shop.asked), 1, "do not keep asking a list that refused access")

    def test_a_refusing_shopee_is_reported_with_the_sign_in(self):
        self.go()
        self.shop.lists = [(429, {})]
        self.assertEqual(portal.wait_signed_in(self.context, seconds=10), ("ร้านของฉัน", "http_429"))

    def test_closing_the_window_ends_the_wait_at_once(self):
        self.page.close()
        with self.assertRaises(ServiceError) as caught:
            portal.wait_signed_in(self.context, seconds=600)
        self.assertIn("ถูกปิด", str(caught.exception))


class ListTests(BrowserCase):
    def fetch(self, groups):
        return portal.fetch_offers(self.go(), groups, pause_ms=0)

    def test_pages_are_walked_until_a_list_runs_out(self):
        row = {"item_id": "1"}
        self.shop.lists = [(200, {"data": {"list": [row, row]}}), (200, {"data": {"list": []}}),
                           (200, {"data": {"list": [row]}})]
        address = api.OFFER_LIST_PATH + "?n="
        rows = self.fetch([[address + "1", address + "2", address + "3"], [address + "4"]])
        self.assertEqual(len(rows), 3)
        self.assertEqual(self.shop.asked, ["n=1", "n=2", "n=4"])

    def test_refusals_stop_the_walk_and_are_named(self):
        url = api.offer_url(keyword="แก้ว")
        for reply, kind in (((401, {}), "login"), ((200, {"error": api.ANTIBOT}), "busy"),
                            ((429, {}), "busy"), ((200, "<html>"), "technical")):
            self.shop.lists, self.shop.asked = [reply], []
            with self.assertRaises((ServiceError, api.ShopeeBusy)) as caught:
                self.fetch([[url, url]])
            self.assertEqual(getattr(caught.exception, "kind", "busy"), kind, reply)
            self.assertEqual(len(self.shop.asked), 1, "nothing more may be asked after a refusal")


class ChallengeTests(BrowserCase):
    CHECK = "https://affiliate.shopee.co.th/verify/captcha?from=list"
    # A list request that Shopee redirects: faked inside the page, since routes miss redirects.
    WALL = """(() => { const real = window.fetch; window.fetch = (u, o) => String(u).includes('offer/product/list')
      ? Promise.resolve({url: '%s', status: 200, json: async () => ({})}) : real(u, o); })()""" % CHECK

    def test_a_list_request_sent_to_the_challenge_asks_the_person(self):
        self.context.add_init_script(self.WALL)
        with self.assertRaises(ServiceError) as caught:
            portal.fetch_offers(self.go(), [[api.offer_url(keyword="x")]], pause_ms=0)
        self.assertEqual(caught.exception.kind, "captcha")
        self.assertEqual(self.page.url, self.CHECK)

    def test_a_visible_challenge_takes_precedence_over_traffic_and_refusal(self):
        self.go("https://shopee.co.th/verify/traffic")
        self.page.set_content('<div id="captcha">ยืนยัน</div>')
        self.assertEqual(portal.screen(self.page), "captcha")
        self.go()
        self.page.set_content('<div id="captcha">ยืนยัน</div>')
        self.shop.lists = [(200, {"error": 90309999})]
        with self.assertRaises(ServiceError) as caught:
            portal.fetch_offers(self.page, [[api.offer_url(keyword="x")]], pause_ms=0)
        self.assertEqual(caught.exception.kind, "captcha")
        self.assertEqual(len(self.shop.asked), 1)

    def test_traffic_redirect_only_prompts_for_a_visible_widget(self):
        self.context.add_init_script(self.WALL.replace("verify/captcha", "verify/traffic"))
        self.context.route("**/verify/traffic*", lambda route: route.fulfill(content_type="text/html",
                           body='<div id="captcha">verify</div>'))
        with self.assertRaises(ServiceError) as caught:
            portal.fetch_offers(self.go(), [[api.offer_url(keyword="x")]], pause_ms=0)
        self.assertEqual(caught.exception.kind, "captcha")
        self.context.unroute("**/verify/traffic*")
        with self.assertRaises(api.ShopeeBusy) as timed:
            portal.fetch_offers(self.go(), [[api.offer_url(keyword="x")]], pause_ms=0)
        self.assertEqual(timed.exception.reason, "verify_traffic")

    def test_an_untrusted_challenge_location_is_never_opened(self):
        self.go()
        portal._show_redirect(self.page, dict(stop="captcha", at="https://shopee.co.th.invalid/verify/test"))
        self.assertEqual(self.page.url, portal.OFFER_PAGE)

    def test_background_tab_is_retained_and_visible_login_reuses_it(self):
        self.go("https://shopee.co.th/verify/captcha")
        with mock.patch.object(chrome, "endpoint", return_value="local"), \
                mock.patch("playwright.sync_api.sync_playwright") as play, \
                mock.patch.object(chrome, "_bring_up") as show, mock.patch.object(chrome, "_record"), \
                mock.patch.object(chrome, "_close"), mock.patch.object(portal, "wait_signed_in",
                      return_value=("ร้าน", "")) as check:
            context = mock.Mock(pages=[self.page])
            context.new_page.return_value = self.page
            play.return_value.__enter__.return_value.chromium.connect_over_cdp.return_value.contexts = [context]
            with self.assertRaises(ServiceError):
                with portal.Portal("mock") as opened:
                    portal.require(opened._open())
            show.assert_called_once_with(self.page)
            self.assertFalse(self.page.is_closed())
            portal.sign_in("mock", lambda _: None)
            self.assertIs(check.call_args.kwargs["challenged"], self.page)
            context.new_page.assert_called_once()

    def test_a_challenge_that_keeps_returning_is_not_hammered(self):
        self.context.add_init_script(self.WALL)
        self.go()
        visits = []
        self.page.on("framenavigated", lambda frame: visits.append(frame.url))

        def back_to_the_portal(route):          # the challenge "passes" but the list still refuses
            route.fulfill(content_type="text/html", body="<script>location='%s'</script>" % portal.OFFER_PAGE)
        self.context.route("**/verify/captcha*", back_to_the_portal)
        with mock.patch.object(portal, "PROBE_GAP", 0), mock.patch.object(portal, "PROFILE_PAUSE_MS", 200):
            self.assertEqual(portal.wait_signed_in(self.context, seconds=60), ("ร้านของฉัน", "captcha"))
        self.assertEqual(visits.count(self.CHECK), 1)

    def test_signing_in_also_shows_a_challenge_on_the_link_form(self):
        self.shop.form = '<!doctype html><div id="captcha">verify</div>' \
                         '<script>setTimeout(() => captcha.remove(), 1500)</script>'
        self.go()
        with mock.patch.object(portal, "SETTLE_LINK", 0), mock.patch.object(portal, "PROFILE_PAUSE_MS", 300):
            self.assertEqual(portal.wait_signed_in(self.context, seconds=30), ("ร้านของฉัน", ""))
        self.assertEqual(self.shop.forms, 1)
        self.assertEqual(self.page.locator("#captcha").count(), 0)


class SignInPolicyTests(unittest.TestCase):
    """The sign-in policy, with no browser or profile."""
    def new_page(self):
        page = mock.Mock(url=portal.OFFER_PAGE)
        page.locator.return_value.count.return_value = 0
        return page, mock.Mock(pages=[page])

    def test_verification_address_is_not_reported_as_a_visible_puzzle(self):
        page, _ = self.new_page()
        page.url = "https://shopee.co.th/verify/captcha"
        events = []
        portal._report_check(page, events.append)
        page.locator.return_value.count.return_value = 1
        portal._report_check(page, events.append)
        self.assertEqual(events, ["checking", "challenge"])

    def test_real_login_page_is_reported_without_typing_or_approving(self):
        page, context = self.new_page()
        events = []
        page.evaluate.return_value = "ร้าน"
        with mock.patch.object(portal, "screen", side_effect=["login", "ok"]), mock.patch.object(portal, "_pause"):
            self.assertEqual(portal.wait_signed_in(context, check_access=False, progress=events.append), ("ร้าน", ""))
        self.assertEqual(events, ["loginRequired", "checking"])
        page.click.assert_not_called()
        page.fill.assert_not_called()

    def test_known_account_looks_only_at_identity(self):
        page, context = self.new_page()
        page.evaluate.return_value = "ร้าน"
        self.assertEqual(portal.wait_signed_in(context, check_access=False), ("ร้าน", ""))
        page.evaluate.assert_called_once_with(portal._PROFILE)
        page.goto.assert_not_called()

    def test_resolved_owner_can_skip_the_probe_during_a_pause(self):
        page, context = self.new_page()
        page.evaluate.return_value = "ร้าน"
        check = mock.Mock(return_value=False)
        self.assertEqual(portal.wait_signed_in(context, probe_allowed=check), ("ร้าน", "profile"))
        check.assert_called_once_with("ร้าน")
        page.evaluate.assert_called_once_with(portal._PROFILE)
        page.goto.assert_not_called()

    def test_profile_challenge_can_be_shown_before_identity_is_known(self):
        page, context = self.new_page()
        address = "https://shopee.co.th/verify/captcha"
        page.evaluate.side_effect = [dict(stop="captcha", at=address), "ร้าน"]
        with mock.patch.object(portal, "PROBE_GAP", 0):
            self.assertEqual(portal.wait_signed_in(context, check_access=False), ("ร้าน", ""))
        page.goto.assert_called_once_with(address)

    def test_a_challenge_can_be_shown_once_and_only_on_shopee(self):
        for host, count in (("shopee.co.th", 1), ("shopee.co.th.example.org", 0)):
            page, context = self.new_page()
            challenge = dict(stop="captcha", at=f"https://{host}/verify/captcha")
            page.evaluate.side_effect = ["ร้าน", challenge, "ร้าน", challenge]
            with mock.patch.object(portal, "PROBE_GAP", 0):
                self.assertEqual(portal.wait_signed_in(context), ("ร้าน", "captcha"))
            self.assertEqual(page.goto.call_count, count)
            self.assertEqual(page.evaluate.call_count, 2 * (count + 1))

    def test_bad_profile_response_is_not_a_lost_login(self):
        page, _ = self.new_page()
        for reason in ("network", "unreadable"):
            page.evaluate.return_value = dict(stop=reason)
            with self.assertRaises(ServiceError) as caught:
                portal.profile_name(page)
            self.assertEqual(caught.exception.kind, "technical")

    def test_form_redirected_to_traffic_check_is_not_a_success(self):
        page, context = self.new_page()
        page.evaluate.side_effect = ["ร้าน", dict(stop="")]
        with mock.patch.object(portal, "screen", side_effect=["ok", "traffic", "traffic"]):
            with self.assertRaises(api.ShopeeBusy) as caught:
                portal.wait_signed_in(context)
        self.assertEqual(caught.exception.step, "link")
        self.assertEqual(caught.exception.checked_owner, "ร้าน")


class LinkTests(BrowserCase):
    def make(self):
        return portal.short_link(self.page, "7", "11", settle=0)

    def test_the_form_is_filled_and_pressed(self):
        self.assertEqual(self.make(), "https://s.shopee.co.th/abc")
        self.assertEqual(self.shop.typed, [PRODUCT])

    def test_a_refused_product_can_be_skipped(self):
        self.shop.link["failCode"] = 3
        with self.assertRaises(api.LinkRejected):
            self.make()

    def test_too_many_requests_on_the_form_is_a_pause(self):
        self.shop.link_status = 429
        with self.assertRaises(api.ShopeeBusy) as caught:
            self.make()
        self.assertEqual(caught.exception.reason, "http_429")

    def test_a_challenge_in_place_of_the_form_asks_the_person(self):
        self.shop.form = '<!doctype html><div id="captcha">verify</div>'
        with self.assertRaises(ServiceError) as caught:
            self.make()
        self.assertEqual(caught.exception.kind, "captcha")
        self.assertEqual(self.shop.typed, [])


class OwnChromeTests(unittest.TestCase):
    """Real Chrome, started off screen on a throwaway profile."""
    def setUp(self):
        try:
            chrome.chrome_path()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.addCleanup(self.quit)          # never leave a hidden Chrome behind, also on failure

    def quit(self):
        address = chrome.endpoint(self.folder)
        if address:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                chrome._quit(pw.chromium.connect_over_cdp(address))
            self.gone()

    def gone(self):
        for _ in range(40):
            if not chrome.endpoint(self.folder):
                return True
            time.sleep(.25)
        return False

    def test_it_is_closed_after_the_work(self):
        with chrome.background_tab(self.folder) as page:
            self.assertEqual(page.evaluate("navigator.webdriver"), False)
        self.assertTrue(self.gone())

    def test_one_left_behind_off_screen_is_closed_too(self):
        chrome.launch(self.folder, "about:blank", hidden=True)     # as a killed program leaves it
        with chrome.background_tab(self.folder):
            pass
        self.assertTrue(self.gone())


class ImageTests(unittest.TestCase):
    def test_only_shopee_pictures_are_fetched(self):
        for address in ("https://example.com/a.jpg", "file:///c:/a.jpg",
                        "https://down-th.img.susercontent.com.evil.test/file/a"):
            with self.assertRaises(ValueError):
                portal.download_image(address)


if __name__ == "__main__":
    unittest.main()
