"""Product search, choice and short links with a pretend Shopee. Nothing leaves this process."""
from datetime import timedelta
import json
from pathlib import Path
import random
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from errors import ServiceError
from product_rules import validate_product_rules
import shopee_api as api
import shopee_search as search
from test_engine import NOW, QueueCase

CUP = "แก้วน้ำเก็บความเย็น"


def offer(item, name=CUP, price=100, rate="10%", sold=50, shop=7, price_max=None, stock=10, image="abc"):
    """One row as /api/v3/offer/product/list answers it (fields measured 2026-09-25)."""
    low, high = price * api.PRICE_SCALE, (price_max or price) * api.PRICE_SCALE
    return {"item_id": str(item), "default_commission_rate": rate, "seller_commission_rate": rate,
            "batch_item_for_item_card_full": {
                "itemid": str(item), "shopid": str(shop), "name": name, "price": low, "price_min": low,
                "price_max": high, "historical_sold": sold, "stock": stock, "image": image,
                "shop_name": "ร้านทดสอบ", "item_rating": {"rating_star": 4.8}}}


def rules(**changes):
    return validate_product_rules({"terms": "แก้ว", **changes})


def relevant_if_cup(products, terms):
    """Stands in for the AI: anything whose name says แก้ว is on topic."""
    return {p["url"]: {"version": 1, "terms": ["แก้ว"], "matched": "แก้ว" in p["name"], "reason": "จากชื่อสินค้า"}
            for p in products}


class FakePortal:
    def __init__(self, rows, broken=()):
        self.rows, self.broken = rows, set(broken)
        self.fetched, self.linked = [], []

    def fetch(self, pages):
        self.fetched.append(pages)
        return list(self.rows)

    def link(self, shop_id, item_id):
        self.linked.append(item_id)
        if item_id in self.broken:
            raise api.LinkRejected("Shopee ไม่ออกลิงก์ให้สินค้านี้")
        return "https://s.shopee.co.th/x" + item_id

    def image(self, url):
        return b"\xff\xd8\xff-picture", ".jpg"


class AddressTests(unittest.TestCase):
    def query(self, address):
        self.assertTrue(address.startswith("/api/v3/offer/product/list?"))
        return {k: v[0] for k, v in parse_qs(urlsplit(address).query).items()}

    def test_keyword_search_omits_client_type(self):
        q = self.query(api.offer_url(keyword="แก้ว", page=2, extra=True))
        self.assertEqual((q["keyword"], q["sort_type"], q["page_offset"], q["page_limit"]), ("แก้ว", "1", "40", "20"))
        self.assertEqual(q["filter_types"], "2")
        self.assertNotIn("client_type", q)

    def test_feed_keeps_client_type(self):
        q = self.query(api.offer_url(list_type=7, sort_type=5))
        self.assertEqual((q["list_type"], q["client_type"], q["sort_type"]), ("7", "1", "5"))
        self.assertNotIn("filter_types", q)

    def test_searches_stay_within_the_measured_safe_number_of_calls(self):
        one = api.search_pages(["แก้ว"], "payout", False)
        self.assertEqual([len(group) for group in one], [3, 1])
        self.assertEqual(self.query(one[1][0])["sort_type"], "5")
        for count in range(1, 9):
            words = [f"คำ{i}" for i in range(count)]
            groups = api.search_pages(words, "sold", False)
            self.assertLessEqual(sum(map(len, groups)), api.MAX_CALLS)
            searched = {self.query(url)["keyword"] for group in groups for url in group}
            self.assertEqual(searched, set(words))

    def test_no_keyword_walks_shopee_feeds(self):
        groups = api.search_pages([], "sold", False)
        self.assertEqual([self.query(g[0])["list_type"] for g in groups], ["2", "7", "0"])
        self.assertLessEqual(sum(map(len, groups)), api.MAX_CALLS)


class OfferTests(unittest.TestCase):
    def test_offer_becomes_a_product_with_baht_commission(self):
        p = api.product(offer(11, price=250, rate="12%", price_max=300), extra=False)
        self.assertEqual(p["url"], "https://shopee.co.th/product/7/11")
        self.assertEqual((p["price"], p["priceMax"], p["rate"], p["payout"], p["sold"]), (250, 300, 12, 30, 50))
        self.assertEqual(p["image"], "https://down-th.img.susercontent.com/file/abc")

    def test_rows_without_ids_are_dropped_and_repeats_merged(self):
        rows = [offer(11), offer(11), {"batch_item_for_item_card_full": {}}, offer(12)]
        self.assertEqual([p["itemId"] for p in api.products(rows, extra=True)], ["11", "12"])
        self.assertTrue(all(p["extra"] for p in api.products(rows, extra=True)))


class LinkReplyTests(unittest.TestCase):
    def reply(self, **row):
        base = dict(shortLink="https://s.shopee.co.th/abc", longLink="https://shopee.co.th/product/7/11", failCode=0)
        return json.dumps({"data": {"batchCustomLink": [{**base, **row}]}})

    def test_link_for_the_asked_product(self):
        self.assertEqual(api.link_from_reply(self.reply(), "7", "11"), ("https://s.shopee.co.th/abc", ""))

    def test_refusals_are_named_and_never_return_a_link(self):
        cases = {
            self.reply(failCode=5): "rejected",
            self.reply(longLink="https://shopee.co.th/product/7/99"): "other_product",
            self.reply(shortLink="https://example.com/abc"): "rejected",
            json.dumps({"error": api.ANTIBOT, "is_login": True}): "antibot",
            json.dumps({"error": api.ANTIBOT, "is_login": False}): "login",
            "<html>": "unreadable",
        }
        for body, kind in cases.items():
            self.assertEqual(api.link_from_reply(body, "7", "11"), ("", kind), body)


class ChoiceTests(unittest.TestCase):
    def reason(self, seen=(), rule=None, **changes):
        product = api.product(offer(11, **changes), extra=False)
        return search.reason(product, rule or rules(), seen)

    def test_each_rule_names_why_a_product_is_out(self):
        self.assertEqual(self.reason(), "")
        self.assertIn("ไม่ต้องการ", self.reason(rule=rules(avoid="เก็บความเย็น")))
        self.assertIn("ราคาต่ำ", self.reason(rule=rules(min=150)))
        self.assertIn("ราคาสูง", self.reason(rule=rules(max=150), price_max=200))
        self.assertIn("ค่าคอม (%)", self.reason(rule=rules(rate=15)))
        self.assertIn("ค่าคอม (บาท)", self.reason(rule=rules(payout=20)))
        self.assertIn("ค่าคอมพิเศษ", self.reason(rule=rules(extra=True)))
        self.assertIn("หมด", self.reason(stock=0))
        self.assertIn("รูป", self.reason(image=""))
        self.assertIn("ซ้ำ", self.reason(seen={"https://shopee.co.th/product/7/11"}))

    def test_order_of_candidates(self):
        items = [api.product(offer(1, price=100, rate="30%", sold=5), extra=False),
                 api.product(offer(2, price=500, rate="10%", sold=900), extra=False)]
        first = {key: search.rank(items, key)[0]["itemId"] for key in ("payout", "rate", "sold", "low", "high")}
        self.assertEqual(first, {"payout": "2", "rate": "1", "sold": "2", "low": "1", "high": "2"})


class RepeatTests(unittest.TestCase):
    def other(self, item, *, days=1, row="r1", page="123", **changes):
        task = dict(id=item, row=row, at=(NOW - timedelta(days=days)).isoformat(), test=False, publish=False,
                    stage="done", product={"url": "u" + item}, legs={},
                    config={"dest": {"fb": {"on": True, "account": "fb1", "page": page},
                                     "yt": {"on": False, "account": ""}, "ph": {"on": False, "account": ""}}})
        task.update(changes)
        return task

    def used(self, *tasks):
        mine = self.other("me", days=0)
        return search.recent_products({"tasks": [mine, *tasks]}, mine, NOW)

    def test_same_row_or_same_page_counts(self):
        self.assertEqual(self.used(self.other("a", days=2), self.other("b", row="r2", page="999")), {"ua": 2})
        self.assertIn("ub", self.used(self.other("b", row="r2")))

    def test_looks_and_unposted_cancellations_do_not_count(self):
        look = self.other("a", test=True)
        dropped = self.other("b", stage="cancelled")
        posted = self.other("c", stage="cancelled", legs={"fb": {"state": "done", "receipt": "x"}})
        self.assertEqual(list(self.used(look, dropped, posted)), ["uc"])

    def test_a_clip_that_was_skipped_unposted_does_not_count(self):
        self.assertEqual(self.used(self.other("a", stage="missed")), {})

    def test_a_product_waiting_to_be_posted_is_already_used(self):
        self.assertEqual(self.used(self.other("a", days=-1, stage="publish")), {"ua": 0})


class SearchCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = search.SearchCache(self.root)

    def task(self, task_id="t1", **rule_changes):
        return dict(id=task_id, row="r1", at=NOW.isoformat(), test=False, publish=False, stage="search",
                    legs={}, config={"sp": "sp1", "productRules": rules(**rule_changes),
                                     "dest": {k: {"on": False, "account": ""} for k in ("fb", "yt", "ph")}})

    def run_search(self, portal, task=None, state=None, classify=relevant_if_cup, **extra):
        task = task or self.task()
        folder = self.root / "tasks" / task["id"]
        return search.run(task, state or {"tasks": [task]}, folder, portal, classify, self.cache,
                          now=NOW, rng=random.Random(1), **extra)

    def preview(self, task_id="t1"):
        return json.loads((self.root / "tasks" / task_id / "product-preview.json").read_text("utf8"))

class SearchTests(SearchCase):
    def test_best_relevant_product_gets_a_link(self):
        portal = FakePortal([offer(1, price=100), offer(2, price=300), offer(3, "กระทะ", price=900)])
        result = self.run_search(portal)
        self.assertEqual(result["product"]["itemId"], "2")
        self.assertEqual(result["affiliate"], "https://s.shopee.co.th/x2")
        self.assertEqual(portal.linked, ["2"])
        self.assertEqual((self.root / "tasks" / "t1" / result["product"]["reference"]).read_bytes()[:3], b"\xff\xd8\xff")
        items = {p["itemId"]: p for p in self.preview()["items"]}
        self.assertIn("ไม่ตรงคำค้น", items["3"]["immutableReason"])
        self.assertEqual(self.preview()["selectedUrl"], result["product"]["url"])

    def test_reasons_that_depend_on_editable_rules_are_left_to_the_screen(self):
        portal = FakePortal([offer(1, price=100), offer(2, price=900), offer(3, stock=0)])
        self.run_search(portal, self.task(max=500))
        items = {p["itemId"]: p for p in self.preview()["items"]}
        self.assertEqual(items["2"]["immutableReason"], "")
        self.assertIn("ราคาสูง", items["2"]["reason"])
        self.assertIn("หมด", items["3"]["immutableReason"])

    def test_a_refused_link_stays_visible_on_the_screen(self):
        self.run_search(FakePortal([offer(1, price=100), offer(2, price=300)], broken=["2"]))
        items = {p["itemId"]: p for p in self.preview()["items"]}
        self.assertIn("ไม่ออกลิงก์", items["2"]["immutableReason"])

    def test_a_link_is_never_reused_for_another_shopee_account(self):
        self.run_search(FakePortal([offer(1)]))
        task = self.task()
        task["config"]["sp"] = "sp2"
        portal = FakePortal([offer(1)])
        self.run_search(portal, task)
        self.assertEqual(portal.linked, ["1"])

    def test_a_failed_search_leaves_no_empty_preview_behind(self):
        portal = FakePortal([])

        def walled(pages):
            raise api.ShopeeBusy("antibot", 60)
        portal.fetch = walled
        with self.assertRaises(api.ShopeeBusy):
            self.run_search(portal)
        self.assertFalse((self.root / "tasks" / "t1" / "product-preview.json").exists())

    def test_next_candidate_when_shopee_refuses_a_link(self):
        portal = FakePortal([offer(1, price=100), offer(2, price=300)], broken=["2"])
        self.assertEqual(self.run_search(portal)["product"]["itemId"], "1")

    def test_every_link_refused_is_a_technical_problem(self):
        portal = FakePortal([offer(1), offer(2)], broken=["1", "2"])
        with self.assertRaises(ServiceError) as caught:
            self.run_search(portal)
        self.assertEqual(caught.exception.kind, "technical")

    def test_rerunning_a_task_keeps_its_product_and_link(self):
        first = self.run_search(FakePortal([offer(1)]))
        again = FakePortal([offer(2)])
        self.assertEqual(self.run_search(again), first)
        self.assertEqual((again.fetched, again.linked), ([], []))

    def test_search_results_are_reused_between_clips(self):
        portal = FakePortal([offer(1), offer(2, price=300)])
        self.run_search(portal, self.task("t1"))
        state = {"tasks": [dict(self.task("t1"), stage="publish", product={"url": "https://shopee.co.th/product/7/2"}),
                           self.task("t2")]}
        second = self.run_search(portal, state["tasks"][1], state)
        self.assertEqual(second["product"]["itemId"], "1")
        self.assertEqual(len(portal.fetched), 1)

    def test_nothing_suitable_waits_and_says_why(self):
        portal = FakePortal([offer(1, "กระทะ")])
        result = self.run_search(portal)
        self.assertEqual(result["wait"], search.NOTHING_FOUND_WAIT)
        self.assertIn("กฎสินค้า", result["note"])
        self.assertEqual(portal.linked, [])
        self.assertEqual(len(self.preview()["items"]), 1)

    def test_old_results_are_refreshed_before_giving_up(self):
        now = [1000.0]
        self.cache = search.SearchCache(self.root, clock=lambda: now[0])
        self.run_search(FakePortal([offer(1, "กระทะ")]), self.task("t1"))
        portal = FakePortal([offer(2)])
        self.assertIn("wait", self.run_search(portal, self.task("t2")))
        self.assertEqual(portal.fetched, [], "results seconds old are not worth another search")
        now[0] += search.REFRESH_AFTER + 1
        self.assertEqual(self.run_search(portal, self.task("t3"))["product"]["itemId"], "2")


class HardeningTests(SearchCase):
    """Found on review: nothing may hammer Shopee or credit the wrong account."""
    def test_refused_products_are_set_aside_so_the_next_ones_get_a_turn(self):
        rows = [offer(i, price=100 * i) for i in range(1, 6)]
        refused = search.Cooldown(self.root, name="refused.json")
        portal = FakePortal(rows, broken=["5", "4", "3"])
        with self.assertRaises(ServiceError):
            self.run_search(portal, refused=refused)
        again = FakePortal(rows, broken=["5", "4", "3"])
        self.assertEqual(self.run_search(again, refused=refused)["product"]["itemId"], "2")
        self.assertEqual(again.linked, ["2"])

    def test_list_walks_of_one_account_are_spaced(self):
        pace = search.Cooldown(self.root, name="walks.json")
        self.run_search(FakePortal([offer(1)]), pace=pace)
        portal = FakePortal([offer(2)])
        other = self.task("t2", terms="ถ้วย")
        result = self.run_search(portal, other, pace=pace)
        self.assertEqual(portal.fetched, [])
        self.assertGreater(result["wait"], 0)
        self.assertNotIn("empty", result)

    def test_another_shopee_user_on_the_same_card_gets_its_own_results_and_link(self):
        def state(email):
            return {"tasks": [self.task()], "accounts": [{"id": "sp1", "email": email}]}
        self.run_search(FakePortal([offer(1)]), state=state("first"))
        portal = FakePortal([offer(1)])
        self.run_search(portal, state=state("second"))
        self.assertEqual((len(portal.fetched), portal.linked), (1, ["1"]))

    def test_a_clip_stopped_before_posting_does_not_use_up_its_product(self):
        done = RepeatTests()
        self.assertEqual(done.used(done.other("a", stage="review", publish=True)), {})


class PauseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = [1000.0]
        self.pause = search.Cooldown(temp.name, clock=lambda: self.now[0])

    def test_a_shorter_pause_never_cuts_a_longer_one(self):
        self.pause.start("sp1", 1200)
        self.pause.start("sp1", 300)
        self.assertEqual(self.pause.remaining("sp1"), 1200)

    def test_walls_in_a_row_pause_longer_each_time(self):
        lengths = []
        for _ in range(4):
            self.pause.wall("sp1", 1200)
            lengths.append(self.pause.remaining("sp1"))
            self.now[0] += lengths[-1] + 1
        self.assertEqual(lengths, [1200, 3600, 21600, 21600])
        self.pause.calm("sp1")
        self.pause.wall("sp1", 1200)
        self.assertEqual(self.pause.remaining("sp1"), 1200)


class OddRowTests(unittest.TestCase):
    def test_odd_values_do_not_fail_the_whole_search(self):
        row = offer(1)
        row["batch_item_for_item_card_full"]["item_rating"] = 4.5
        self.assertEqual(api.product(row, extra=False)["rating"], 4.5)
        row = offer(1)
        row["batch_item_for_item_card_full"].update(price=-1, price_min=-1)
        self.assertIsNone(api.product(row, extra=False)["price"])


class CooldownTests(unittest.TestCase):
    def test_pause_after_a_wall_is_remembered_between_runs(self):
        with tempfile.TemporaryDirectory() as root:
            clock = [1000.0]
            search.Cooldown(root, clock=lambda: clock[0]).start("sp1", 600)
            again = search.Cooldown(root, clock=lambda: clock[0])
            self.assertEqual(again.remaining("sp1"), 600)
            self.assertEqual(again.remaining("sp2"), 0)
            clock[0] += 601
            self.assertEqual(again.remaining("sp1"), 0)


class QueueRuleTests(QueueCase):
    def event(self):
        return self.engine.snapshot()["rows"][0]["events"][0]["text"]

    def test_a_step_can_ask_to_be_retried_later_with_a_reason(self):
        self.provider.results["search"] = {"wait": 600, "note": "Shopee พักการค้นหา"}
        self.run_row()
        self.drain()
        self.assertEqual(self.task()["stage"], "search")
        self.assertEqual(self.task()["retryAt"], NOW.timestamp() + 600)
        self.assertEqual(self.event(), "Shopee พักการค้นหา")

    def test_a_step_can_stop_the_task_for_review(self):
        self.provider.results["creative"] = {"stop": True, "note": "ช่วงนี้จบที่ลิงก์"}
        self.run_row()
        self.drain()
        self.assertEqual(self.task()["stage"], "review")
        self.assertEqual(self.event(), "ช่วงนี้จบที่ลิงก์")
        self.assertEqual(self.provider.steps(), ["search", "creative"])

    def test_codex_problems_hold_codex_not_the_shopee_account(self):
        self.provider.errors["search"] = ServiceError("login", "Codex ต้องเข้าสู่ระบบ", account="codex")
        self.run_row()
        self.drain()
        self.assertEqual(self.engine.snapshot()["holds"], {"codex": "login"})
        self.assertEqual(self.provider.steps(), ["search"])
        self.assertEqual(self.engine.snapshot()["rows"][0]["hold"], "login")


class ProviderTests(QueueCase):
    """The real connector with Shopee and the AI swapped out."""
    def setUp(self):
        super().setUp()
        from providers import Provider
        portal = self.portal = FakePortal([offer(1)])

        class Pretend(Provider):
            opened = 0

            def capabilities(self):
                return None     # about the search itself, not about what this build lets the queue start

            def open_portal(self, account):
                Pretend.opened += 1
                from contextlib import nullcontext
                return nullcontext(portal)

            def classify(self, folder):
                return relevant_if_cup

        self.real = Pretend(self.engine)
        self.engine.provider = self.real
        self.real.incident = lambda task, kind: None
        self.opened = lambda: Pretend.opened
        self.engine.action({"action": "row", "id": self.row_id, "value": {"productRules": {"terms": "แก้ว"}}})

    def test_a_test_run_ends_with_a_product_and_a_link(self):
        self.engine.action({"action": "test", "id": self.row_id, "publish": False})
        self.drain()
        task = self.task()
        self.assertEqual(task["stage"], "review")
        self.assertEqual(task["affiliate"], "https://s.shopee.co.th/x1")
        self.assertEqual(task["product"]["name"], CUP)

    def test_a_test_run_that_finds_nothing_ends_instead_of_searching_every_hour(self):
        self.portal.rows = [offer(1, "กระทะ")]
        self.engine.action({"action": "test", "id": self.row_id, "publish": False})
        self.drain()
        self.assertEqual(self.task()["stage"], "review")
        self.assertIn("กฎสินค้า", self.engine.snapshot()["rows"][0]["events"][0]["text"])

    def test_a_scheduled_clip_that_finds_nothing_looks_again_later(self):
        self.portal.rows = [offer(1, "กระทะ")]
        self.run_row()
        self.drain()
        self.assertEqual(self.task()["stage"], "search")

    def test_during_a_shopee_pause_no_browser_is_opened(self):
        self.real.cooldown.start("sp1", 900)
        self.run_row()
        self.drain()
        self.assertEqual(self.opened(), 0)
        self.assertAlmostEqual(self.task()["retryAt"], NOW.timestamp() + 900, delta=5)     # queue clock

    def test_shopee_walls_start_a_pause(self):
        def walled(pages):
            raise api.ShopeeBusy("verify_traffic", 1800)
        self.portal.fetch = walled
        self.run_row()
        self.drain()
        self.assertGreater(self.real.cooldown.remaining("sp1"), 1700)
        self.assertEqual(self.task()["stage"], "search")

    def test_a_search_that_keeps_failing_gives_up(self):
        def broken(pages):
            raise RuntimeError("หน้าเปลี่ยน")
        self.portal.fetch = broken
        self.engine.action({"action": "test", "id": self.row_id, "publish": False})
        for _ in range(8):
            self.drain()
            self.now = self.now + timedelta(minutes=15)
        self.assertEqual(self.task()["stage"], "review")
        self.assertEqual(self.opened(), 5)

    def test_posting_is_not_possible_yet(self):
        with self.assertRaises(ServiceError) as caught:
            self.real.perform(dict(legs={"fb": {}}), self.engine.snapshot(), "fb")
        self.assertTrue(caught.exception.nothing_sent)


if __name__ == "__main__":
    unittest.main()
