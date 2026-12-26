"""Addresses pasted by hand, and the proof that a short link belongs to its product. Nothing leaves here."""
import json
import unittest

import features.products as products
from errors import ServiceError
import shopee_api as api
import shopee_search as search
from test_engine import NOW
from test_products import CheckingPortal, PageCase, item
from test_shopee import CUP, SearchCase, offer

HOSTILE = {
    "another site": "https://evil.example/product/7/11",
    "Shopee as a sub-domain": "https://shopee.co.th.evil.example/product/7/11",
    "Shopee as a user name": "https://shopee.co.th@evil.example/product/7/11",
    "a user name on Shopee": "https://someone@shopee.co.th/product/7/11",
    "Shopee as a path": "https://evil.example/shopee.co.th/product/7/11",
    "a backslash host": "https://shopee.co.th\\@evil.example/product/7/11",
    "a slash trick": "https:/\\evil.example/product/7/11",
    "a letter that only looks right": "https://shоpee.co.th/product/7/11",
    "wide dots": "https://shopee。co。th/product/7/11",
    "a trailing dot": "https://shopee.co.th./product/7/11",
    "a port": "https://shopee.co.th:8443/product/7/11",
    "an encoded host": "https://shopee.co.th%2eevil.example/product/7/11",
    "a name ending like Shopee": "https://notshopee.co.th/product/7/11",
    "Shopee of another country": "https://shopee.com.my/product/7/11",
    "a script": "javascript:alert(1)//shopee.co.th/product/7/11",
    "a file": "file:///shopee.co.th/product/7/11",
    "a redirect wrapper": "https://shopee.co.th/x?redir=https%3A%2F%2Fevil.example%2Fproduct%2F7%2F11",
    "a hidden line break": "https://shopee.co.th/product/7/11\n@evil.example",
    "zero ids": "https://shopee.co.th/product/0/11",
    "a third part": "https://shopee.co.th/product/7/11/12",
    "dots in the path": "https://shopee.co.th/product/7/11/../../9/9",
    "letters for ids": "https://shopee.co.th/product/7a/11",
    "wide digits": "https://shopee.co.th/product/7/１１",
    "Thai digits": "https://shopee.co.th/product/7/๑๑",
    "ids too long": "https://shopee.co.th/product/7/" + "1" * 21,
    "a shop page": "https://shopee.co.th/shop/7",
    "a short link elsewhere": "https://s.shopee.co.th.evil.example/abc",
    "another short link service": "https://shp.ee/abc",
    "a short link with more path": "https://s.shopee.co.th/abc/def",
}


class AddressTests(unittest.TestCase):
    def test_the_forms_shopee_really_uses(self):
        ids = dict(shopId="7", itemId="11")
        for address, name in {
            "https://shopee.co.th/product/7/11": "", "http://www.shopee.co.th/product/7/11/": "",
            "https://shopee.co.th/product/7/11?spm=a.b&x=9/9#top": "", "https://SHOPEE.co.th/product/7/11": "",
            "https://shopee.co.th/universal-link/product/7/11": "", "https://shopee.co.th/opaanlp/7/11?mmp_pid=an": "",
            "https://shopee.co.th/แก้วน้ำ-เก็บความเย็น-i.7.11": "แก้วน้ำ เก็บความเย็น",
            "https://shopee.co.th/%E0%B9%81%E0%B8%81%E0%B9%89%E0%B8%A7-i.7.11?sp_atk=1": "แก้ว",
            "shopee.co.th/cup-i.2.3-i.7.11": "cup i.2.3",
        }.items():
            with self.subTest(address):
                self.assertEqual(api.pasted_product(address), dict(ids, name=name))

    def test_a_short_link_loses_its_tracking_and_is_only_named(self):
        self.assertEqual(api.pasted_product("http://s.shopee.co.th/AbC-1?utm=1"), dict(short="https://s.shopee.co.th/AbC-1"))

    def test_look_alikes_and_broken_addresses_are_refused_with_a_reason(self):
        for what, address in HOSTILE.items():
            with self.subTest(what), self.assertRaises(ValueError) as caught:
                api.pasted_product(address)
            self.assertRegex(str(caught.exception), "[ก-๙]")

    def test_a_look_alike_without_https_is_read_whole(self):
        for text in ("evil.example/shopee.co.th/product/7/11", "notshopee.co.th/product/7/11",
                     "user@shopee.co.th/product/7/11", "evil-shopee.co.th/product/7/11", "xs.shopee.co.th/abc",
                     "evil.example\\shopee.co.th/product/7/11", "evil.example?u=shopee.co.th/product/7/11"):
            with self.subTest(text):
                (found,), words = api.addresses("ดู " + text)
                self.assertEqual((found, words), (text, "ดู"))
                with self.assertRaises(ValueError):
                    api.pasted_product(found)
        for text in ("shopee.co.th/product/7/11", "www.shopee.co.th/product/7/11", "(shopee.co.th/product/7/11)",
                     "ลิงก์https://shopee.co.th/product/7/11"):
            (found,), _ = api.addresses(text)
            self.assertEqual(api.pasted_product(found)["itemId"], "11", text)

    def test_reading_pasted_text(self):
        entries = products.product_links.read_links(
            "แก้วเก็บความเย็น 500ml\nhttps://s.shopee.co.th/abc\n\nhttps://shopee.co.th/product/7/11 กระติกน้ำ\n"
            "https://evil.example/product/7/12")
        self.assertEqual([(e["line"], e["name"], bool(e["why"])) for e in entries],
                         [(2, "แก้วเก็บความเย็น 500ml", False), (4, "กระติกน้ำ", False), (5, "", True)])
        for text in ("", None, "ไม่มีลิงก์", "https://shopee.co.th/product/7/11\n" * 11, "x" * 20_001):
            with self.assertRaises(ValueError):
                products.product_links.read_links(text)


class ImportTests(PageCase):
    def setUp(self):
        super().setUp()
        self.engine.provider.pace = None        # the spacing has its own test below

    def paste(self, text, account=None):
        return self.post({"action": "importProducts", "account": account or self.sp, "text": text})

    def found(self):
        return self.get("/api/products?kind=links&account=" + self.sp)["preview"]

    def test_a_product_in_the_affiliate_list_comes_in_with_its_real_numbers(self):
        self.assertEqual(self.paste("https://shopee.co.th/แก้วน้ำ-เก็บความเย็น-i.7.2")[0], 200)
        self.assertEqual(self.job()["status"], "done")
        found = self.found()
        self.assertEqual([(i["itemId"], i["price"], i["rate"], i["reason"]) for i in found["items"]], [("2", 300, 10, "")])
        self.assertEqual((found["kind"], found["lines"][0]["ok"]), ("links", True))
        self.assertIn("keyword=" + "%E0%B9%81%E0%B8%81%E0%B9%89%E0%B8%A7", self.portal.fetched[0][0][0])
        self.assertEqual(self.portal.linked, [], "looking up makes no link")
        self.assertIsNone(self.results(), "pasted addresses are kept apart from the search results")

    def test_its_link_is_made_and_it_can_be_chosen_like_any_other(self):
        self.paste("https://shopee.co.th/แก้วน้ำ-i.7.1")
        result = self.found()["items"][0]["id"]
        self.assertEqual(self.post({"action": "createLink", "resultId": result})[0], 200)
        self.assertEqual(self.portal.linked, ["1"])
        self.post({"action": "selectProduct", "resultId": result})
        self.assertTrue(products.selected(self.server)["ready"])

    def test_the_same_product_of_another_shop_is_not_accepted(self):
        self.paste("https://shopee.co.th/แก้วน้ำ-i.8.1")
        self.assertEqual((self.job()["status"], self.found()["items"]), ("error", []))
        self.assertIn("ไม่พบสินค้านี้ในรายการ Affiliate", self.found()["lines"][0]["why"])

    def test_every_line_says_what_became_of_it(self):
        self.portal.rows.append(offer(6, rate="0%"))
        self.paste("https://shopee.co.th/แก้วน้ำ-i.7.1\nhttps://shopee.co.th/แก้ว-i.7.1\nhttps://evil.example/product/7/1\n"
                   "https://shopee.co.th/product/7/77\nhttps://shopee.co.th/แก้ว-i.7.4\nhttps://shopee.co.th/แก้ว-i.7.6")
        lines = self.found()["lines"]
        self.assertEqual([line["ok"] for line in lines], [True, False, False, False, False, False])
        for line, words in zip(lines[1:], ("ซ้ำ", "ไม่ใช่ลิงก์ของ shopee", "ไม่มีชื่อสินค้า", "หมด", "Affiliate"), strict=True):
            self.assertIn(words, line["why"])
        self.assertIn("ใช้ได้ 1 สินค้า", self.job()["message"])

    def test_an_address_without_a_name_uses_one_already_seen(self):
        self.look()
        asked = len(self.portal.fetched)
        self.paste("https://shopee.co.th/product/7/2")
        self.assertEqual([i["itemId"] for i in self.found()["items"]], ["2"])
        self.assertEqual(len(self.portal.fetched), asked, "read minutes ago: Shopee is not asked again")

    def test_a_short_link_is_followed_first(self):
        self.paste(CUP + "\nhttps://s.shopee.co.th/x2")
        self.assertEqual([i["itemId"] for i in self.found()["items"]], ["2"])
        self.assertEqual(self.portal.followed, ["https://s.shopee.co.th/x2"])
        self.portal.offline = True
        self.paste(CUP + "\nhttps://s.shopee.co.th/x1")
        self.assertIn("เปิดลิงก์ย่อไม่สำเร็จ", self.found()["lines"][0]["why"])

    def test_blocked_and_paused_products_are_refused(self):
        self.post({"action": "blockProducts", "text": "https://shopee.co.th/product/7/1"})
        self.engine.provider.refused.start(self.sp + ":2", 9999)
        self.paste("https://shopee.co.th/แก้ว-i.7.1\nhttps://shopee.co.th/แก้ว-i.7.2")
        self.assertEqual([i["rule"] for i in self.found()["items"]], ["blockedProduct", "held"])

    def test_shopee_is_not_asked_during_a_pause_or_too_often(self):
        self.engine.provider.pace = search.Cooldown(self.engine.root, name="walks.json")
        self.engine.provider.pace.start(self.sp, 100)
        self.paste("https://shopee.co.th/แก้ว-i.7.1")
        self.assertEqual((self.job()["status"], self.portal.fetched), ("wait", []))
        self.engine.provider.cooldown.start(self.sp, 900)
        self.assertIn("จำกัดการใช้งาน", self.paste("https://shopee.co.th/แก้ว-i.7.1")[1]["error"])

    def test_a_sign_in_wall_is_explained_and_pauses_the_account(self):
        def walled(pages):
            raise ServiceError("login", "หมดอายุ")
        self.portal.fetch = walled
        self.paste("https://shopee.co.th/แก้ว-i.7.1")
        self.assertEqual((self.job()["status"], self.engine.snapshot()["holds"]), ("hold", {self.sp: "login"}))

    def test_bad_requests_are_refused_before_anything_is_opened(self):
        for text in ("", "สวัสดี", 5):
            self.assertEqual(self.paste(text)[0], 400)
        self.assertEqual(self.paste("https://shopee.co.th/product/7/1", account="nobody")[0], 400)
        self.assertEqual(self.opened(), 0)


class LinkReplyTests(unittest.TestCase):
    def reply(self, long):
        return json.dumps({"data": {"batchCustomLink": [
            dict(shortLink="https://s.shopee.co.th/abc", longLink=long, failCode=0)]}})

    def test_the_long_link_must_name_exactly_this_product_on_shopee(self):
        good = "https://shopee.co.th/universal-link/product/7/11?utm_source=an_1"
        self.assertEqual(api.link_from_reply(self.reply(good), "7", "11")[0], "https://s.shopee.co.th/abc")
        for bad in ("https://shopee.co.th/product/8/11", "https://evil.example/?u=shopee.co.th/product/7/11",
                    "https://shopee.co.th/", "ไม่ใช่ลิงก์"):
            self.assertEqual(api.link_from_reply(self.reply(bad), "7", "11"), ("", "other_product"), bad)

    def test_a_remembered_link_must_carry_the_same_ids(self):
        with self.subTest("tampered"):
            import tempfile
            with tempfile.TemporaryDirectory() as root:
                memory = search.LinkMemory(root)
                made = dict(link="https://s.shopee.co.th/abc", shopId="7", itemId="2", checked="same", at=1)
                memory.put("sp1", "a", item(1), made)
                self.assertIsNone(memory.get("sp1", "a", item(1)))


class ProofTests(SearchCase):
    """The queue: no product leaves the search without a link proven to open it."""
    def setUp(self):
        super().setUp()
        self.links = search.LinkMemory(self.root)
        self.refused = search.Cooldown(self.root, name="refused.json", clock=lambda: NOW.timestamp())

    def go(self, portal, **changes):
        return self.run_search(portal, self.task(**changes), links=self.links, refused=self.refused)

    def saved(self, name="selection.json"):
        return self.root / "tasks" / "t1" / name

    def test_a_proven_link_is_kept_with_its_evidence(self):
        result = self.go(CheckingPortal([offer(1)]))
        kept = json.loads(self.saved().read_text("utf8"))
        self.assertEqual((kept["link"]["shopId"], kept["link"]["itemId"], kept["link"]["checked"]), ("7", "1", "same"))
        self.assertEqual(kept["link"]["link"], result["affiliate"])
        again = CheckingPortal([offer(2)])
        self.assertEqual(self.go(again), result)
        self.assertEqual((again.fetched, again.linked, again.followed), ([], [], []))

    def test_a_link_that_cannot_be_followed_waits_for_the_same_product_then_stops_this_job(self):
        portal = CheckingPortal([offer(1), offer(2, price=300)], offline=True)
        for wait in search.LINK_WAITS:
            result = self.go(portal, pick="all")
            self.assertEqual(result["wait"], wait)
            self.assertNotIn("affiliate", result)
        result = self.go(portal, pick="all")
        self.assertTrue(result["stop"])
        self.assertIn("ไม่ใช้ลิงก์สินค้าธรรมดาแทน", result["note"])
        self.assertEqual((len(portal.linked), len(portal.fetched)), (1, 1), "one link asked for, however often it is looked at")
        self.assertFalse(self.saved().exists())
        portal.offline = False          # a person pressed resume and the net is back
        result = self.go(portal, pick="all")
        self.assertEqual((result["product"]["itemId"], result["product"]["linkCheck"]), (portal.linked[0], "same"))

    def test_a_link_that_turns_out_to_open_another_product_moves_on_to_the_next(self):
        portal = CheckingPortal([offer(1), offer(2, price=300)], offline=True)
        self.go(portal)
        portal.offline, portal.elsewhere = False, ("7", "999")
        with self.assertRaises(ServiceError):
            self.go(portal)
        portal.elsewhere = None
        self.assertGreater(self.refused.remaining("sp1:2"), 0)
        self.assertEqual(portal.linked[0], "2")

    def test_a_saved_choice_without_proof_is_proven_before_it_is_used(self):
        self.go(CheckingPortal([offer(1)]))
        kept = json.loads(self.saved().read_text("utf8"))
        for damage in (dict(link=None), dict(link={**kept["link"], "itemId": "2"}), dict(affiliate="https://s.shopee.co.th/other"),
                       dict(affiliate="https://shopee.co.th/product/7/1", link={**kept["link"], "link": "https://shopee.co.th/product/7/1"})):
            with self.subTest(damage):
                self.saved().write_text(json.dumps({**kept, **damage}), encoding="utf8")
                self.links.path.unlink(missing_ok=True)
                portal = CheckingPortal([offer(1)])
                self.assertEqual(self.go(portal)["affiliate"], "https://s.shopee.co.th/x1")
                self.assertEqual(portal.linked, ["1"])
        self.saved().write_text("{", encoding="utf8")
        self.assertEqual(self.go(CheckingPortal([offer(1)]))["affiliate"], "https://s.shopee.co.th/x1")

    def test_a_plain_product_address_is_never_taken_as_the_link(self):
        portal = CheckingPortal([offer(1)])
        portal.link = lambda shop, number: api.product_url(shop, number)
        with self.assertRaises(ServiceError) as caught:
            self.go(portal)
        self.assertIn("ไม่ออกลิงก์", str(caught.exception))
        self.assertFalse(self.saved().exists())


class UnprovenChoiceTests(PageCase):
    def test_an_unproven_link_is_not_ready_for_a_clip(self):
        self.look()
        self.portal.offline = True
        result = self.result_id("1")
        self.post({"action": "selectProduct", "resultId": result})
        self.post({"action": "createLink", "resultId": result})
        chosen = products.selected(self.server)
        self.assertEqual((chosen["ready"], chosen["linkCheck"]), (False, "unknown"))
        self.assertIn("ยังไม่ได้ตรวจ", chosen["note"])


if __name__ == "__main__":
    unittest.main()
