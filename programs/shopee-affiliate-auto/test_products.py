"""The "สินค้า Shopee" page: search apart from link making, with a pretend Shopee and a pretend AI.
Nothing leaves this process: no Chrome, no Codex, no network, temporary folders only."""
from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import capabilities
import features.products as products
import shopee_api as api
import shopee_portal
import shopee_search as search
import simulate
from errors import ServiceError
from product_rules import validate_product_rules
from providers import Provider
from start import build_server
from test_shopee import CUP, FakePortal, offer, relevant_if_cup
from test_ui_phones import WAIT, BrowserCase


class CheckingPortal(FakePortal):
    """A pretend portal whose links can be followed; ``elsewhere`` makes a link open another product."""
    def __init__(self, rows, broken=(), elsewhere=None, offline=False):
        super().__init__(rows, broken)
        self.elsewhere, self.offline, self.followed = elsewhere, offline, []

    def resolve(self, link):
        self.followed.append(link)
        if self.offline:
            raise OSError("ไม่มีเน็ต")
        item = link.rsplit("x", 1)[-1]
        return self.elsewhere or ("7", item)


def item(n=1, **changes):
    return {**api.product(offer(n, **changes), extra=False), "reason": ""}


# ----- addresses and link checks ----------------------------------------------------------------

class AddressTests(unittest.TestCase):
    def test_product_ids_only_from_shopee_itself(self):
        self.assertEqual(api.item_ids("https://shopee.co.th/opaanlp/7/11?mmp_pid=an_1"), ("7", "11"))
        self.assertEqual(api.item_ids("https://shopee.co.th/แก้ว-i.7.11"), ("7", "11"))
        self.assertEqual(api.item_ids("https://shopee.co.th/x?redir=https%3A%2F%2Fshopee.co.th%2Fproduct%2F7%2F11"),
                         ("7", "11"))
        self.assertIsNone(api.item_ids("https://evil.example/product/7/11"))
        self.assertIsNone(api.item_ids("ftp://shopee.co.th/product/7/11"))

    def test_redirects_stay_on_shopee(self):
        self.assertTrue(api.may_follow("https://s.shopee.co.th/abc"))
        self.assertFalse(api.may_follow("https://shopee.evil.example/abc"))


class FakeResponse:
    def __init__(self, status, location=""):
        self.status_code, self.headers = status, {"location": location} if location else {}


class FakeClient:
    def __init__(self, hops):
        self.hops, self.asked = dict(hops), []

    @contextmanager
    def stream(self, method, url):
        self.asked.append(url)
        yield self.hops.get(url, FakeResponse(404))


class ResolveTests(unittest.TestCase):
    def test_rate_limited_hop_signals_a_pause(self):
        client = FakeClient({"https://s.shopee.co.th/abc": FakeResponse(429)})
        with self.assertRaises(api.ShopeeBusy) as caught:
            shopee_portal.resolve_short_link("https://s.shopee.co.th/abc", client)
        self.assertEqual(caught.exception.reason, "http_429")

    def test_first_hop_naming_the_product_ends_the_walk(self):
        client = FakeClient({"https://s.shopee.co.th/abc": FakeResponse(301, "https://shopee.co.th/opaanlp/7/11?x=1")})
        self.assertEqual(shopee_portal.resolve_short_link("https://s.shopee.co.th/abc", client), ("7", "11"))
        self.assertEqual(client.asked, ["https://s.shopee.co.th/abc"], "the product page is never downloaded")

    def test_a_hop_off_shopee_is_not_requested(self):
        client = FakeClient({"https://s.shopee.co.th/abc": FakeResponse(302, "https://evil.example/next")})
        self.assertIsNone(shopee_portal.resolve_short_link("https://s.shopee.co.th/abc", client))
        self.assertEqual(len(client.asked), 1)

    def test_only_short_links_are_followed(self):
        client = FakeClient({})
        self.assertIsNone(shopee_portal.resolve_short_link("https://example.com/abc", client))
        self.assertEqual(client.asked, [])


class MakeLinkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.memory = search.LinkMemory(temp.name)

    def make(self, portal, owner="shopA", n=1):
        return search.make_link(portal, item(n), memory=self.memory, sp="sp1", owner=owner)

    def test_the_link_is_for_exactly_the_chosen_product_and_checked(self):
        portal = CheckingPortal([])
        made = self.make(portal)
        self.assertEqual((made["link"], made["checked"]), ("https://s.shopee.co.th/x1", "same"))
        self.assertEqual(made["productUrl"], "https://shopee.co.th/product/7/1")
        self.assertEqual(portal.linked, ["1"])

    def test_a_link_that_opens_another_product_is_refused_and_not_kept(self):
        with self.assertRaises(api.LinkRejected) as caught:
            self.make(CheckingPortal([], elsewhere=("7", "999")))
        self.assertIn("ไม่ได้เปิดไปที่สินค้านี้", str(caught.exception))
        self.assertIsNone(self.memory.get("sp1", "shopA", item(1)))

    def test_a_link_that_cannot_be_followed_is_marked_unchecked(self):
        self.assertEqual(self.make(CheckingPortal([], offline=True))["checked"], "unknown")
        again = CheckingPortal([])
        self.assertEqual(self.make(again)["checked"], "same")
        self.assertEqual(again.linked, [], "the remembered link is checked again, not made again")

    def test_a_remembered_link_is_used_again_only_by_the_same_shopee_user(self):
        self.make(CheckingPortal([]))
        same, other = CheckingPortal([]), CheckingPortal([])
        self.make(same)
        self.make(other, owner="shopB")
        self.assertEqual((same.linked, other.linked), ([], ["1"]))


class FindTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = search.SearchCache(self.root)

    def test_finding_asks_for_no_link(self):
        portal = CheckingPortal([offer(1), offer(2, "กระทะ"), offer(3, stock=0)])
        found = search.find("sp1", "a", validate_product_rules({"terms": "แก้ว"}), portal, relevant_if_cup, self.cache)
        self.assertEqual([p["itemId"] for p in found["candidates"]], ["1"])
        reasons = {p["itemId"]: p["reason"] for p in found["items"]}
        self.assertIn("ไม่ตรงคำค้น", reasons["2"])
        self.assertIn("หมด", reasons["3"])
        self.assertEqual(portal.linked, [])

    def test_list_walks_of_one_account_stay_spaced(self):
        pace = search.Cooldown(self.root, name="walks.json")
        rules = validate_product_rules({})
        search.find("sp1", "a", rules, CheckingPortal([offer(1)]), relevant_if_cup, self.cache, pace=pace)
        portal = CheckingPortal([offer(1)])
        waited = search.find("sp1", "a", validate_product_rules({"terms": "ถ้วย"}), portal, relevant_if_cup,
                             self.cache, pace=pace)
        self.assertGreater(waited["wait"], 0)
        self.assertEqual(portal.fetched, [])
        again = search.find("sp1", "a", rules, portal, relevant_if_cup, self.cache, pace=pace)
        self.assertEqual((len(again["items"]), portal.fetched), (1, []), "the same rules within the hour reuse results")


class PreviewStoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = search.Previews(temp.name)

    def found(self, *items):
        return {"items": list(items), "candidates": [i for i in items if not i["reason"]]}

    def test_ids_are_stable_per_account_rules_and_product(self):
        rules = validate_product_rules({})
        one = self.store.put("sp1", "a", rules, self.found(item(1)), at="2026-12-25T10:00:00+07:00")
        two = self.store.put("sp1", "a", rules, self.found(item(1)), at="2026-12-25T11:00:00+07:00")
        other = self.store.put("sp2", "a", rules, self.found(item(1)), at="2026-12-25T11:00:00+07:00")
        self.assertEqual(one["items"][0]["id"], two["items"][0]["id"])
        self.assertNotEqual(one["items"][0]["id"], other["items"][0]["id"])
        self.assertEqual(self.store.find(other["items"][0]["id"])[0]["account"], "sp2")
        self.assertEqual(len(self.store.summaries()), 2)

    def test_passing_products_come_first_in_rank_order(self):
        out = dict(item(3), reason="สินค้าหมด")
        kept = self.store.put("sp1", "a", validate_product_rules({}),
                              {"items": [out, item(1), item(2)], "candidates": [item(2), item(1)]},
                              at="2026-12-25T10:00:00+07:00")
        self.assertEqual([i["itemId"] for i in kept["items"]], ["2", "1", "3"])
        self.assertEqual([i["rank"] for i in kept["items"]], [0, 1, None])

    def test_old_result_sets_are_dropped(self):
        for n in range(search.Previews.KEEP + 3):
            self.store.put("sp1", "a", validate_product_rules({"terms": f"คำ{n}"}), self.found(item(1)),
                           at=f"2026-12-25T10:{n:02}:00+07:00")
        self.assertEqual(len(self.store.summaries()), search.Previews.KEEP)

    def test_five_failures_in_a_row_stop_until_signed_in_again(self):
        for _ in range(5):
            self.store.failed("sp1", "t1")
        self.assertTrue(self.store.given_up("sp1", "t1"))
        self.assertFalse(self.store.given_up("sp1", "t2"))
        self.store.succeeded("sp1")
        self.assertFalse(self.store.given_up("sp1", "t1"))


# ----- the page's commands through the server ------------------------------------------------------

class PageCase(unittest.TestCase):
    caps = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.portal = CheckingPortal([offer(1, price=100), offer(2, price=300), offer(3, "กระทะ"), offer(4, stock=0)])
        case = self

        class Pretend(Provider):
            opened = 0

            def capabilities(self):
                return case.caps

            def open_portal(self, account):
                Pretend.opened += 1
                return nullcontext(case.portal)

            def classify(self, folder):
                return relevant_if_cup

        self.opened = lambda: Pretend.opened
        inline = patch.object(products, "_background", lambda work: work())
        inline.start()
        self.addCleanup(inline.stop)
        self.server = build_server(0, temp.name, account_factory=lambda data, port: Mock(), provider_factory=Pretend)
        self.server.account.allowed.return_value = True
        self.engine = self.server.engine
        self.sp = self.add_shopee("ร้าน A", "shopA")
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.phones.close()
        self.engine.close()

    def add_shopee(self, name, user):
        account = self.engine.action(dict(action="account", service="sp", name=name))
        self.engine.set_account(account["id"], connected=True, email=user)
        return account["id"]

    def post(self, value):
        request = Request(self.base + "/api/action", json.dumps(value).encode(), {"X-App-Token": self.server.token})
        try:
            with urlopen(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def get(self, path):
        with urlopen(self.base + path) as response:
            return json.loads(response.read())

    def look(self, account=None, **rules):
        return self.post({"action": "productPreview", "account": account or self.sp, "rules": {"terms": "แก้ว", **rules}})

    def job(self, account=None):
        return self.server.product_jobs[account or self.sp]

    def results(self, account=None):
        return self.get("/api/products?account=" + (account or self.sp))["preview"]

    def result_id(self, item_id, account=None):
        return next(i["id"] for i in self.results(account)["items"] if i["itemId"] == item_id)


class PreviewTests(PageCase):
    def test_a_search_needs_only_a_shopee_account_and_rules(self):
        self.assertEqual(self.engine.snapshot()["rows"], [], "no Flow, no Meta AI")
        status, answer = self.look()
        self.assertEqual(status, 200)
        self.assertEqual(self.job()["status"], "done")
        found = self.results()
        self.assertEqual(found["key"], answer["key"])
        passed = [i["itemId"] for i in found["items"] if not i["reason"]]
        self.assertEqual(passed, ["2", "1"], "best first by commission")
        reasons = {i["itemId"]: i["reason"] for i in found["items"]}
        self.assertIn("ไม่ตรงคำค้น", reasons["3"])
        self.assertIn("หมด", reasons["4"])
        self.assertEqual(self.portal.linked, [], "looking makes no link")
        self.assertEqual(self.engine.snapshot()["tasks"], [], "looking does not count as using a product")
        shown = found["items"][0]
        for key in ("image", "price", "sold", "extra", "payout", "rate", "url"):
            self.assertIn(key, shown)

    def test_nothing_found_says_so(self):
        self.portal.rows = []
        self.look()
        self.assertIn("ไม่พบสินค้า", self.job()["message"])
        self.assertEqual(self.results()["items"], [])

    def test_a_wall_pauses_the_account_and_later_searches(self):
        def walled(pages):
            raise api.ShopeeBusy("verify_traffic", 1200)
        self.portal.fetch = walled
        self.look()
        self.assertEqual(self.job()["status"], "wait")
        self.assertGreater(self.engine.provider.cooldown.remaining(self.sp), 1100)
        status, answer = self.look(terms="ถ้วย")
        self.assertEqual(status, 400)
        self.assertIn("จำกัดการใช้งาน", answer["error"])

    def test_a_verification_wall_holds_the_account_and_tells_the_person(self):
        def challenged(pages):
            raise ServiceError("captcha", "Shopee ขอให้ยืนยันตัวตน")
        self.portal.fetch = challenged
        self.look()
        self.assertEqual(self.job()["status"], "hold")
        self.assertIn("ยืนยันตัวตน", self.job()["message"])
        self.assertEqual(self.engine.snapshot()["holds"], {self.sp: "captcha"}, "the Flow pauses too")
        status, answer = self.look(terms="ถ้วย")
        self.assertEqual(status, 400)
        self.assertIn("ยืนยัน", answer["error"])

    def test_five_technical_errors_stop_searching_until_signed_in_again(self):
        def broken(pages):
            raise RuntimeError("หน้าเปลี่ยน")
        self.portal.fetch = broken
        self.engine.provider.pace = None        # the 2-minute spacing is tested on its own
        for n in range(5):
            self.assertEqual(self.look(terms=f"คำ{n}")[0], 200)
        self.assertIn("5 ครั้ง", self.job()["message"])
        status, answer = self.look(terms="อีก")
        self.assertEqual((status, "5 ครั้ง" in answer["error"]), (400, True))
        self.assertEqual(self.opened(), 5)
        self.engine.set_account(self.sp, connected=True)       # signed in again: checkedAt changes
        self.portal.fetch = FakePortal.fetch.__get__(self.portal)
        self.assertEqual(self.look(terms="อีก")[0], 200)

    def test_a_busy_account_is_not_used_twice(self):
        with self.engine.lock:
            self.engine.busy.add(self.sp)
        status, answer = self.look()
        self.assertEqual(status, 400)
        self.assertIn("กำลังทำงาน", answer["error"])
        self.assertEqual(self.opened(), 0)

    def test_an_unconnected_account_or_bad_rules_are_refused(self):
        self.engine.set_account(self.sp, connected=False)
        self.assertIn("ยังไม่ได้เชื่อม", self.look()[1]["error"])
        self.engine.set_account(self.sp, connected=True)
        self.assertIn("ราคาสูงสุด", self.look(min=50, max=10)[1]["error"])

    def test_results_belong_to_each_account(self):
        other = self.add_shopee("ร้าน B", "shopB")
        self.look()
        self.portal.rows = [offer(9)]
        self.look(account=other)
        self.assertEqual([i["itemId"] for i in self.results(other)["items"]], ["9"])
        self.assertEqual(len(self.results()["items"]), 4)


class LinkTests(PageCase):
    def setUp(self):
        super().setUp()
        self.look()

    def link(self, item_id, account=None):
        return self.post({"action": "createLink", "resultId": self.result_id(item_id, account)})

    def test_the_link_is_made_for_exactly_the_chosen_product(self):
        self.assertEqual(self.link("1")[0], 200)
        self.assertEqual(self.portal.linked, ["1"], "the second-best product, as chosen, not the top one")
        shown = next(i for i in self.results()["items"] if i["itemId"] == "1")
        self.assertEqual(shown["link"], {"link": "https://s.shopee.co.th/x1", "checked": "same"})
        self.assertEqual(shown["url"], "https://shopee.co.th/product/7/1", "product address kept apart from the link")
        self.assertEqual(self.link("1")[1]["link"], "https://s.shopee.co.th/x1")
        self.assertEqual(self.portal.linked, ["1"], "a made link is reused, not made again")

    def test_a_refused_link_pauses_that_product_for_a_day(self):
        self.portal.broken = {"2"}
        self.link("2")
        self.assertIn("พักสินค้านี้ 1 วัน", self.job()["message"])
        self.assertGreater(self.engine.provider.refused.remaining(self.sp + ":2"), 86000)
        status, answer = self.link("2")
        self.assertEqual(status, 400)
        self.assertIn("ไม่ออกลิงก์", answer["error"])
        self.assertEqual(self.portal.linked, ["2"])
        self.assertGreater(next(i for i in self.results()["items"] if i["itemId"] == "2")["pausedFor"], 0)

    def test_a_link_to_another_product_is_never_kept(self):
        self.portal.elsewhere = ("7", "999")
        self.link("1")
        self.assertEqual(self.job()["status"], "error")
        self.assertIsNone(next(i for i in self.results()["items"] if i["itemId"] == "1")["link"])

    def test_a_product_that_failed_the_rules_gets_no_link(self):
        status, answer = self.link("3")
        self.assertEqual(status, 400)
        self.assertIn("ไม่ผ่านกฎ", answer["error"])
        self.assertEqual(self.portal.linked, [])

    def test_a_result_from_another_shopee_user_is_not_linked(self):
        result = self.result_id("1")
        self.engine.set_account(self.sp, email="someone-else")
        status, answer = self.post({"action": "createLink", "resultId": result})
        self.assertEqual(status, 400)
        self.assertIn("เปลี่ยนไป", answer["error"])
        self.assertEqual(self.portal.linked, [])

    def test_ids_the_server_did_not_issue_are_refused(self):
        for bad in ("../x", "f" * 32, 5):
            self.assertEqual(self.post({"action": "createLink", "resultId": bad})[0], 400, bad)

    def test_the_flow_uses_the_link_made_on_this_page(self):
        self.link("2")
        task = dict(id="t1", row="r1", at="2026-12-25T10:00:00+07:00", test=False, publish=False, stage="search",
                    legs={}, config={"sp": self.sp, "productRules": validate_product_rules({"terms": "แก้ว"}),
                                     "dest": {k: {"on": False, "account": ""} for k in ("fb", "yt", "ph")}})
        provider = self.engine.provider
        from datetime import datetime
        result = search.run(task, self.engine.snapshot() | {"tasks": [task]}, self.engine.root / "tasks" / "t1",
                            self.portal, relevant_if_cup, provider.cache, now=datetime.fromisoformat(task["at"]),
                            links=search.LinkMemory(self.engine.root))
        self.assertEqual(result["affiliate"], "https://s.shopee.co.th/x2")
        self.assertEqual(result["product"]["linkCheck"], "same")
        self.assertEqual(self.portal.linked, ["2"], "no second link for the same product and user")

    def test_a_chosen_product_is_handed_to_the_clip_page(self):
        result = self.result_id("1")
        self.post({"action": "selectProduct", "resultId": result})
        chosen = self.get("/api/state")["state"]["selectedProduct"]
        self.assertEqual((chosen["itemId"], chosen["affiliate"], chosen["ready"]), ("1", "", False))
        self.assertIn("ยังไม่มีลิงก์", chosen["note"])
        self.link("1")
        chosen = products.selected(self.server)
        self.assertEqual((chosen["affiliate"], chosen["linkCheck"], chosen["ready"]), ("https://s.shopee.co.th/x1", "same", True))
        self.assertEqual((chosen["productUrl"], chosen["name"], chosen["account"]),
                         ("https://shopee.co.th/product/7/1", CUP, self.sp))
        self.post({"action": "clearProduct"})
        self.assertIsNone(products.selected(self.server))


class RefusalTests(PageCase):
    caps = dict(capabilities.production(), search=dict(on=False, reason="ปิดการค้นหา", note=""),
                makeLink=dict(on=False, reason="ปิดการสร้างลิงก์", note=""))

    def test_the_server_refuses_what_this_build_cannot_do(self):
        status, answer = self.look()
        self.assertEqual((status, answer["error"]), (409, "ปิดการค้นหา"))
        self.assertEqual(self.post({"action": "createLink", "resultId": "a" * 32})[0], 409)
        self.assertEqual(self.opened(), 0)


class SimulationTests(unittest.TestCase):
    def test_simulation_never_opens_shopee(self):
        with tempfile.TemporaryDirectory() as root, patch.object(products, "_background", lambda work: work()):
            class Sim(simulate.SimProvider):
                def open_portal(self, account):
                    raise AssertionError("simulation must not open Chrome")

                def classify(self, folder):
                    raise AssertionError("simulation must not ask Codex")
            server = build_server(0, root, account_factory=simulate.LocalAccount, provider_factory=Sim,
                                  scanner_factory=simulate.SimScanner)
            try:
                account = server.engine.action(dict(action="account", service="sp", name="ร้านจำลอง"))
                server.engine.set_account(account["id"], connected=True)
                products.preview(server, {"account": account["id"], "rules": {}})
                found = search.Previews(server.engine.root).summaries()[0]
                self.assertTrue(found["simulated"])
                first = search.Previews(server.engine.root).get(found["key"])["items"][0]
                products.create_link(server, {"resultId": first["id"]})
                made = search.LinkMemory(server.engine.root).get(account["id"], None, first)
                self.assertTrue(made["link"].startswith("https://s.shopee.co.th/sim"))
            finally:
                server.server_close()
                server.phones.close()
                server.engine.close()


class ProductPageBrowserTests(BrowserCase):
    """The page itself in a real Chrome, on simulate.py's pretend Shopee (no network, no Codex)."""
    provider, simulated = simulate.SimProvider, True

    def test_search_make_a_link_and_choose_a_product(self):
        errors = []
        self.page.on("pageerror", lambda exc: errors.append(str(exc)))
        self.open("products")
        self.text("Flow", "nav .active")
        self.text("สินค้า Shopee", "main h1")
        self.text("ค้นด้วยบัญชี Shopee และกฎสินค้า")
        self.page.fill("#pp-terms", "แก้ว")
        self.page.locator('[data-action="ppSearch"]').click()
        self.text("ผลค้นหา")
        self.text("จำลอง", "#ppResults")
        self.text("สินค้าจำลอง 1", "#ppResults")
        self.assertEqual(self.page.input_value("#pp-terms"), "แก้ว", "the rules survive the redraw")
        self.page.locator('[data-action^="ppLink:"]').first.click()
        self.page.locator("#ppResults .pp-link code").first.wait_for(timeout=WAIT)
        self.assertTrue(self.page.locator("#ppResults .pp-link code").first.inner_text().startswith("https://s.shopee.co.th/sim"))
        self.page.locator('[data-action="ppFilter:out"]').click()
        self.text("สินค้าหมด", "#ppResults")
        self.page.locator('[data-action="ppFilter:pass"]').click()
        self.page.locator('[data-action^="ppSelect:"]').first.click()
        self.text("สินค้าที่เลือกไว้ทำคลิป")
        self.shot("products-page.png")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
