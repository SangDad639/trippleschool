"""The blacklist: kept, moved as text, and obeyed by the page and by the queue's own search. Nothing leaves here."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from errors import ServiceError
import features.products as products
from product_lists import PRODUCT, SHOP, Blacklist, entry_of, read_text
import shopee_api as api
import shopee_search as search
from test_products import CheckingPortal, PageCase
from test_shopee import CUP, FakePortal, SearchCase, offer

AT = "2026-12-25T09:00:00+07:00"


def item(n, shop=7, name=CUP):
    return api.product(offer(n, name, shop=shop), extra=False)


class ListCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lists = Blacklist(self.root)

    def why(self, *args, **kw):
        return (Blacklist(self.root).checker()(item(*args, **kw)) or ("", ""))[0]


class StoreTests(ListCase):
    def test_a_blocked_product_or_shop_stays_blocked_after_a_restart(self):
        self.assertEqual(self.lists.add([entry_of(item(1), PRODUCT), entry_of(item(5, shop=9), SHOP)], AT), 2)
        self.assertEqual((self.why(1), self.why(2)), ("blockedProduct", ""))
        self.assertEqual((self.why(6, shop=9), self.why(1, shop=8)), ("blockedShop", ""), "the same number in another shop")
        self.assertTrue(self.lists.remove(PRODUCT, "7/1"))
        self.assertFalse(self.lists.remove(PRODUCT, "7/1"))
        self.assertTrue(self.lists.remove(SHOP, "9"))
        self.assertEqual((self.why(1), self.why(6, shop=9)), ("", ""))

    def test_adding_twice_changes_nothing(self):
        self.lists.add([entry_of(item(1), PRODUCT)], AT)
        self.assertEqual(self.lists.add([entry_of(item(1, name="ชื่อใหม่"), PRODUCT)], AT), 0)
        self.assertEqual(self.lists.view()["products"][0]["name"], CUP)

    def test_a_list_that_cannot_be_read_is_never_taken_as_empty_or_saved_over(self):
        self.lists.add([entry_of(item(1), PRODUCT)], AT)
        self.lists.path.write_text("{ครึ่งไฟล์", encoding="utf8")
        for use in (self.lists.checker, self.lists.view, lambda: self.lists.add([entry_of(item(2), PRODUCT)], AT)):
            with self.assertRaises(ServiceError):
                use()
        self.assertEqual(self.lists.path.read_text(encoding="utf8"), "{ครึ่งไฟล์")

    def test_the_list_has_a_limit(self):
        with patch("product_lists.MAX_EACH", 2), self.assertRaises(ValueError):
            self.lists.add([entry_of(item(n), PRODUCT) for n in range(1, 4)], AT)
        self.assertEqual(self.lists.view()["products"], [])


class TextTests(ListCase):
    def test_exported_text_goes_back_in_unchanged(self):
        self.lists.add([entry_of(item(1), PRODUCT), entry_of(item(2, name=""), PRODUCT), entry_of(item(3, shop=9), SHOP)], AT)
        text = self.lists.text()
        self.assertIn("สินค้า\thttps://shopee.co.th/product/7/1\t" + CUP, text)
        entries, refused = read_text(text)
        self.assertEqual(refused, [])
        other = Blacklist(self.root / "other")
        other.add(entries, AT)
        self.assertEqual(sorted(other.text().splitlines()), sorted(text.splitlines()))

    def test_plain_addresses_words_and_shops_are_understood(self):
        entries, refused = read_text("\ufeffhttps://shopee.co.th/แก้ว-น้ำ-i.7.11?x=1\n\n# หมายเหตุ\n"
                                     "https://shopee.co.th/shop/55\nshop\t66\tร้านหก\nร้าน\thttps://shopee.co.th/product/77/1")
        self.assertEqual(refused, [])
        self.assertEqual([(e["what"], e["shopId"], e.get("itemId", "")) for e in entries],
                         [(PRODUCT, "7", "11"), (SHOP, "55", ""), (SHOP, "66", ""), (SHOP, "77", "")])
        self.assertEqual((entries[0]["name"], entries[2]["name"]), ("แก้ว น้ำ", "ร้านหก"))

    def test_one_product_address_can_stand_for_its_shop(self):
        entries, _ = read_text("https://shopee.co.th/product/7/11", SHOP)
        self.assertEqual([(e["what"], e["shopId"]) for e in entries], [(SHOP, "7")])

    def test_bad_lines_are_named_and_never_guessed(self):
        text = ("https://shopee.co.th.evil.example/product/7/11\nhttps://shopee.co.th/ชื่อร้าน\nร้าน\tชื่อร้าน\nสวัสดี\n"
                "https://s.shopee.co.th/abc\nhttps://shopee.co.th/product/7/1 https://shopee.co.th/product/7/2")
        entries, refused = read_text(text)
        self.assertEqual(entries, [])
        self.assertEqual([r["line"] for r in refused], [1, 2, 3, 4, 5, 6])
        self.assertTrue(all(r["why"] for r in refused))

    def test_a_short_link_is_followed_when_that_is_possible(self):
        entries, _ = read_text("https://s.shopee.co.th/abc?x=1", follow=lambda link: ("7", link.rsplit("/", 1)[-1] and "11"))
        self.assertEqual((entries[0]["shopId"], entries[0]["itemId"]), ("7", "11"))

    def test_a_name_that_holds_an_address_still_goes_back_in(self):
        self.lists.add([entry_of(item(11, name="แก้ว shopee.co.th/ร้านเรา"), PRODUCT)], AT)
        text = self.lists.text()
        entries, refused = read_text(text)
        self.assertEqual((refused, entries[0]["itemId"], entries[0]["name"]), ([], "11", "แก้ว shopee.co.th/ร้านเรา"))

    def test_empty_or_huge_text_is_refused(self):
        for text in ("", "  \n ", None, 5, "x" * 200_001, "\n" * 4001 + "x"):
            with self.assertRaises(ValueError):
                read_text(text)


class AutoSearchTests(SearchCase):
    """The queue's search: a blocked product is not chosen, not kept, and not linked."""
    def setUp(self):
        super().setUp()
        self.lists = Blacklist(self.root)

    def go(self, portal, task=None):
        return self.run_search(portal, task, blocked=self.lists.checker())

    def test_blocked_products_and_shops_are_passed_over_and_counted(self):
        self.lists.add([entry_of(item(3), PRODUCT), entry_of(item(9, shop=9), SHOP)], AT)
        portal = FakePortal([offer(1, price=100), offer(3, price=900), offer(4, price=800, shop=9)])
        self.assertEqual(self.go(portal)["product"]["itemId"], "1")
        self.assertEqual(portal.linked, ["1"])
        self.assertEqual([(r["code"], r["count"]) for r in self.preview()["removed"]],
                         [("blockedProduct", 1), ("blockedShop", 1)])

    def test_a_product_blocked_after_it_was_chosen_is_not_used_again_by_a_rerun(self):
        portal = FakePortal([offer(1, price=100), offer(2, price=300)])
        self.assertEqual(self.go(portal)["product"]["itemId"], "2")
        self.lists.add([entry_of(item(2), PRODUCT)], AT)
        self.assertEqual(self.go(portal)["product"]["itemId"], "1")

    def test_a_product_blocked_while_its_search_is_running_is_not_taken(self):
        lists = self.lists

        class Slow(FakePortal):
            blocks_at = ""

            def then(self, step):
                if step == self.blocks_at:
                    lists.add([entry_of(item(2), PRODUCT)], AT)

            def fetch(self, pages):
                rows = super().fetch(pages)
                self.then("list")
                return rows

            def link(self, shop_id, item_id):
                self.then("link")
                return super().link(shop_id, item_id)
        for step in ("list", "link"):
            with self.subTest(step):
                portal = Slow([offer(1, price=100), offer(2, price=300)])
                portal.blocks_at = step
                self.assertEqual(self.go(portal, self.task("t-" + step))["product"]["itemId"], "1")
                lists.remove(PRODUCT, "7/2")
                self.cache = search.SearchCache(self.root / step)


class PageTests(PageCase):
    def setUp(self):
        super().setUp()
        self.look()

    def state_of(self, item_id):
        return next(i for i in self.results()["items"] if i["itemId"] == item_id)

    def test_blocking_from_a_card_hides_it_at_once_and_in_the_next_search(self):
        result = self.result_id("2")
        status, answer = self.post({"action": "blockProducts", "what": "product", "resultId": result})
        self.assertEqual((status, answer["added"], answer["queued"]), (200, 1, 0))
        self.assertIn("บัญชีดำ", self.state_of("2")["reason"])
        for action in ("createLink", "selectProduct"):
            status, answer = self.post({"action": action, "resultId": result})
            self.assertEqual((status, "บัญชีดำ" in answer["error"]), (400, True), action)
        self.assertEqual(self.portal.linked, [])
        self.look()
        self.assertEqual(self.state_of("2")["rule"], "blockedProduct")
        self.assertEqual(self.get("/api/state")["state"]["productPage"]["blacklist"], dict(products=1, shops=0, error=""))

    def test_a_product_taken_off_the_list_must_be_searched_again(self):
        self.post({"action": "blockProducts", "what": "shop", "resultId": self.result_id("2")})
        self.look()
        self.assertTrue(all(i["rule"] == "blockedShop" for i in self.results()["items"]))
        self.assertEqual(self.post({"action": "unblockProduct", "what": "shop", "id": "7"})[0], 200)
        self.assertIn("ค้นหาใหม่", self.state_of("3")["reason"], "it was never checked against the keyword")
        self.assertEqual(self.post({"action": "createLink", "resultId": self.result_id("2")})[0], 400)
        self.look()
        self.assertEqual(self.state_of("2")["reason"], "")

    def test_a_chosen_product_that_gets_blocked_is_no_longer_ready(self):
        result = self.result_id("1")
        self.post({"action": "selectProduct", "resultId": result})
        self.post({"action": "createLink", "resultId": result})
        self.assertTrue(products.selected(self.server)["ready"])
        self.post({"action": "blockProducts", "what": "product", "resultId": result})
        chosen = products.selected(self.server)
        self.assertEqual((chosen["ready"], "บัญชีดำ" in chosen["note"]), (False, True))

    def test_pasting_exporting_and_bad_requests(self):
        status, answer = self.post({"action": "blockProducts", "what": "product",
                                    "text": "https://shopee.co.th/product/7/50\nhttps://evil.example/product/7/51"})
        self.assertEqual((status, answer["added"], answer["refusedCount"]), (200, 1, 1))
        self.assertEqual(answer["refused"][0]["line"], 2)
        lists = self.get("/api/product-lists")
        self.assertEqual([p["url"] for p in lists["products"]], ["https://shopee.co.th/product/7/50"])
        self.assertEqual(self.post({"action": "blockProducts", "text": lists["text"]})[1]["already"], 1)
        for bad in (dict(what="product", text=""), dict(what="all", text="x"), dict(what="product"),
                    dict(what="product", resultId="f" * 32), dict(what="product", taskId="../x"),
                    dict(what="product", text="https://evil.example/product/7/51")):
            self.assertEqual(self.post({"action": "blockProducts", **bad})[0], 400, bad)
        self.assertEqual(self.post({"action": "unblockProduct", "what": "product", "id": "1/1"})[0], 400)
        self.assertEqual(self.post({"action": "unblockProduct", "what": ["x"], "id": {}})[0], 400)

    def test_a_pasted_short_link_is_opened_without_an_account(self):
        opened = self.opened()
        with patch.object(products.shopee_portal, "resolve_short_link", lambda link: ("7", "60")):
            status, answer = self.post({"action": "blockProducts", "text": "https://s.shopee.co.th/abc"})
        self.assertEqual((status, answer["added"], self.opened()), (200, 1, opened))
        with patch.object(products.shopee_portal, "resolve_short_link", lambda link: None):
            status, answer = self.post({"action": "blockProducts", "text": "https://s.shopee.co.th/abd"})
        self.assertEqual((status, "ไม่ได้เปิดไปที่หน้าสินค้า" in answer["error"]), (400, True))

    def test_an_unreadable_list_stops_searching_but_not_the_program(self):
        Blacklist(self.engine.root).path.write_text("[]", encoding="utf8")
        self.assertIn("บัญชีดำ", self.get("/api/state")["state"]["productPage"]["blacklist"]["error"])
        self.look(terms="ถ้วย")
        self.assertEqual(self.job()["status"], "error")

    def test_queued_work_with_the_product_is_reported(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"] = [dict(id="a" * 32, row="r1", stage="creative", at=AT, legs={}, test=False, publish=True,
                                   intent="publish", product=dict(shopId="7", itemId="2", name=CUP), config={})]
            self.engine.commit(state)
        answer = self.post({"action": "blockProducts", "what": "product", "taskId": "a" * 32})[1]
        self.assertEqual((answer["added"], answer["queued"]), (1, 1))


class SearchKeepsNothingStaleTests(unittest.TestCase):
    def test_a_page_search_asks_the_list_each_time(self):
        with tempfile.TemporaryDirectory() as root:
            cache, lists = search.SearchCache(root), Blacklist(root)
            rules = products.validate_product_rules({})
            portal = CheckingPortal([offer(1), offer(2)])

            def passed():
                return [p["itemId"] for p in search.find("sp1", "a", rules, portal, products._sim_classify, cache,
                                                         blocked=lists.checker())["candidates"]]
            self.assertEqual(passed(), ["1", "2"])
            lists.add([entry_of(item(1), PRODUCT)], AT)
            self.assertEqual((passed(), len(portal.fetched)), (["2"], 1), "saved answers, the list as it is now")


if __name__ == "__main__":
    unittest.main()
