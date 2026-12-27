"""The "สินค้า Shopee" page and the rules popup in a real Chrome, on simulate.py's pretend Shopee. Temporary data only:
no network, no Codex, no account. Screenshots go to .test-data/screens for a person to look at."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import random
import unittest

from product_judge import rank, scores
from product_lists import Blacklist
from product_rules import validate_product_rules
import shopee_search as search
import simulate
from storage import write
from test_ui_phones import WAIT, BrowserCase, until

POST = "https://www.facebook.com/100001/posts/12345"
TASK = "a" * 32


def products(count, dice):
    """Pretend products with every gap Shopee's data can have."""
    for n in range(count):
        price, rate = dice.choice([None, 50, 100, 250, 900]), dice.choice([None, 0, 3, 8, 8.5, 12])
        yield dict(
            url=f"https://shopee.co.th/product/{n % 7 + 1}/{n + 1}", shopId=str(n % 7 + 1), itemId=str(n + 1), shop="ร้าน",
            name=dice.choice(["แก้วน้ำ", "กระทะ Set", "ผ้าเช็ดมือ", ""]), image=dice.choice(["a", "a", "a", ""]),
            price=price, priceMax=price and price + dice.choice([0, 100]), rate=rate,
            payout=None if price is None or rate is None else round(price * rate / 100, 2),
            sold=dice.choice([None, 0, 10, 500]), rating=dice.choice([None, 0, 4.2, 4.9]), extra=dice.random() < .3,
            stock=dice.choice([None, 0, 5, 5]), categoryId=dice.choice(["", "100630", "100636"]))


class PageCase(BrowserCase):
    provider, simulated = simulate.SimProvider, True

    def setUp(self):
        super().setUp()
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.addCleanup(lambda: self.assertEqual(self.errors, [], "no script error on the page"))
        self.sp = next(a["id"] for a in self.engine.snapshot()["accounts"] if a["service"] == "sp")

    def click(self, action):
        self.page.locator(f'[data-action="{action}"]').first.click(timeout=WAIT)

    def section(self, key):
        self.open("products")
        self.click("ppSection:" + key)

    def widths(self, name):
        """At a small laptop's and a wide window's width nothing runs off the screen; a picture of both."""
        for width in (1024, 1600):
            self.page.set_viewport_size(dict(width=width, height=900))
            self.shot(f"{name}-{width}.png")
            wide = self.page.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")
            self.assertLessEqual(wide, 0, f"{name} at {width}")

    def closed(self):
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)


class SearchPageTests(PageCase):
    def test_the_later_rules_filter_and_the_page_says_which_rule_removed_how_many(self):
        self.open("products")
        self.assertEqual(self.page.locator("main h1").inner_text(), "สินค้า Shopee")
        self.page.locator('#pp-cats [data-category="100636"]').check()
        self.page.select_option("#pp-order", "balanced")
        self.text("คะแนนเต็ม 100", "#productsPage")
        self.page.fill("#pp-sold", "60")
        self.page.fill("#pp-rating", "4.3")
        self.page.locator("#pp-stock").check()
        self.click("ppSearch")
        # Pretend product n: sold 30n, 3.9 + n/10 stars, even ones in another category, 8 is out of stock.
        self.page.locator("#ppResults article").first.wait_for(timeout=WAIT)
        cards = self.page.locator("#ppResults article")
        self.assertEqual([cards.nth(n).locator("b").first.inner_text() for n in range(cards.count())],
                         ["สินค้าจำลอง 7", "สินค้าจำลอง 5"])
        self.text("คะแนนรวม 100.0 / 100", "#ppResults")
        chips = [" ".join(c.split()) for c in self.page.locator("#ppResults .pp-removed button").all_inner_texts()]
        self.assertEqual(chips, ["อยู่นอกหมวดที่เลือก 3", "คะแนนรีวิวต่ำกว่าที่กำหนด 2", "ยอดขายต่ำกว่าที่กำหนด 1"])
        self.click("ppRule:rating")
        self.assertEqual(self.page.locator("#ppResults article").count(), 2)
        self.click("ppFilter:pass")
        self.assertEqual(self.page.input_value("#pp-sold"), "60", "the rules survive the redraw")
        self.assertTrue(self.page.locator("#pp-stock").is_checked())
        self.widths("products-rules")

    def test_a_wrong_value_is_explained_and_nothing_is_asked(self):
        self.open("products")
        self.page.fill("#pp-min", "500")
        self.page.fill("#pp-max", "100")
        self.assertIn("ราคาสูงสุดต้องไม่น้อยกว่าราคาต่ำสุด", self.page.locator("#pp-problem").inner_text())
        self.click("ppSearch")
        self.assertIn("ราคาสูงสุดต้องไม่น้อยกว่า", self.page.locator("#toast").inner_text())
        self.page.fill("#pp-max", "")
        self.page.fill("#pp-rating", "6")
        self.assertIn("ต้องไม่เกิน 5", self.page.locator("#pp-problem").inner_text())
        self.click("ppSearch")
        self.assertFalse(getattr(self.server, "product_jobs", {}), "no search was started")

    def test_a_result_that_cannot_be_read_says_so_and_can_be_tried_again(self):
        broken = [True]
        self.page.route("**/api/products?*", lambda route: route.fulfill(
            status=500, content_type="application/json", body=json.dumps({"error": "อ่านผลไม่ได้"}))
            if broken[0] else route.continue_())
        self.open("products")
        self.text("อ่านผลไม่ได้", "#ppResults")
        broken[0] = False
        self.click("ppAgain")
        self.text("ยังไม่มีผลค้นหาของบัญชีนี้", "#ppResults")

    def test_an_older_answer_that_comes_late_does_not_replace_the_newer_one(self):
        self.open("products")
        self.text("ยังไม่มีผลค้นหาของบัญชีนี้", "#ppResults")
        shown = self.page.evaluate("""async()=>{
            const real=fetchJSON,waiting=[],seen=[];
            window.fetchJSON=()=>new Promise((done,fail)=>waiting.push({done,fail}));
            try{
                const reads=[ppLoad(),ppLoad(),ppLoad()];
                waiting[0].fail(new Error('เก่า'));await reads[0];seen.push([pp.loading,pp.error]);
                waiting[2].done({preview:null});await reads[2];pp.preview='ใหม่';seen.push([pp.loading,pp.error]);
                waiting[1].done({preview:{items:[]}});await reads[1];seen.push([pp.loading,pp.preview]);
            }finally{window.fetchJSON=real;pp.preview=null}
            return seen}""")
        self.assertEqual(shown, [[True, ""], [False, ""], [False, "ใหม่"]])

    def test_blocking_from_a_card_and_taking_it_back(self):
        self.open("products")
        self.click("ppSearch")
        self.page.locator('[data-action^="ppBlock:result:"]').first.click(timeout=WAIT)
        self.text("เฉพาะสินค้านี้", "dialog")
        self.shot("products-block.png")
        self.click("ppBlockDo:product")
        self.text("สินค้าอยู่ในบัญชีดำ", "#ppResults")
        self.text("บัญชีดำ 1", "main")
        self.assertEqual(len(Blacklist(self.engine.root).view()["products"]), 1)
        self.click("ppRule:blockedProduct")
        self.page.locator('#ppResults [data-action^="ppUnblock:product:"]').click(timeout=WAIT)
        self.text("ผ่านกฎ 7", "#ppResults")
        self.assertEqual(Blacklist(self.engine.root).view()["products"], [])
        self.click("ppFilter:pass")
        self.page.locator('[data-action^="ppBlock:result:"]').first.click(timeout=WAIT)
        self.click("ppBlockDo:shop")
        self.text("ยังไม่มีสินค้าผ่านกฎ", "#ppResults")

    def test_a_product_blocked_before_the_search_has_to_be_searched_again(self):
        Blacklist(self.engine.root).add([dict(what="product", shopId="1000", itemId="90001", name="")],
                                        "2026-01-01T00:00:00+07:00")
        self.open("products")
        self.click("ppSearch")
        self.click("ppRule:blockedProduct")
        self.page.locator('#ppResults [data-action="ppUnblock:product:1000/90001"]').click(timeout=WAIT)
        self.text("เอาออกจากบัญชีดำแล้ว รอค้นหาใหม่", "#ppResults")
        self.text("ผ่านกฎ 6", "#ppResults")


class ToolTabTests(PageCase):
    def test_pasted_links_are_checked_one_by_one(self):
        self.section("links")
        self.text("ยังไม่เคยตรวจลิงก์ด้วยบัญชีนี้")
        self.click("ptCheckLinks")
        self.assertIn("วางลิงก์สินค้า Shopee ก่อน", self.page.locator('.pt-form [role="alert"]').inner_text())
        self.page.fill("#pt-links", "\n".join([
            "https://shopee.co.th/สินค้าจำลอง-2-i.1000.90002", "https://s.shopee.co.th/sim90003 สินค้าจำลอง 3",
            "https://shopee.co.th.example.com/product/1000/90001", "https://shopee.co.th/product/1000/555 ไม่มีสินค้านี้",
            "https://shopee.co.th/product/1000/90004"]))
        self.click("ptCheckLinks")
        self.text("ใช้ได้ 2 จาก 5 ลิงก์")
        lines = self.page.locator(".pt-lines li").all_inner_texts()
        for line, words in zip(lines, ("ราคาและค่าคอมมาจาก Shopee", "ราคาและค่าคอมมาจาก Shopee", "shopee.co.th",
                                       "ไม่พบสินค้านี้ในรายการ Affiliate", "ไม่มีชื่อสินค้า")):
            self.assertIn(words, line)
        self.assertEqual(self.page.locator("#productsPage article.pp-item").count(), 2)
        self.page.locator('[data-action^="ppLink:"]').first.click()
        self.page.locator("#productsPage .pp-link code").first.wait_for(timeout=WAIT)
        self.widths("products-links")

    def test_the_blacklist_takes_pasted_text_and_gives_it_back(self):
        self.section("blocked")
        self.text("ยังไม่มีสินค้าในบัญชีดำ")
        self.assertTrue(self.page.locator('[data-action="ptSaveList"]').is_disabled())
        self.click("ptBlock")
        self.assertIn("วางลิงก์หรือรายการก่อน", self.page.locator('.pt-form [role="alert"]').inner_text())
        self.page.fill("#pt-block", "https://shopee.co.th/product/7/11\nhttps://evil.example/product/7/12\nร้าน\t88\t<b>เอ</b>")
        self.click("ptBlock")
        self.text("เพิ่มใหม่ 2 รายการ · เพิ่มไม่ได้ 1 บรรทัด")
        self.assertIn("บรรทัดที่ 2", self.page.locator(".pp-status").inner_text())
        self.text("<b>เอ</b>", "#pt-lists")         # a name is shown as text, never read as HTML
        self.widths("products-blacklist")
        with self.page.expect_download() as saved:
            self.click("ptSaveList")
        text = Path(saved.value.path()).read_text("utf-8-sig")
        self.assertEqual(text, Blacklist(self.engine.root).text())
        for found in ("ppUnblock:product:7/11", "ppUnblock:shop:88"):
            self.click(found)
            self.page.locator(f'[data-action="{found}"]').wait_for(state="detached", timeout=WAIT)
        with self.page.expect_file_chooser() as chooser:
            self.click("ptOpenFile")
        chooser.value.set_files(dict(name="list.txt", mimeType="text/plain", buffer=("\ufeff" + text).encode()))
        until(self.page, "document.querySelector('#pt-block').value.includes('7/11')")
        self.click("ptBlock")
        self.text("เพิ่มใหม่ 2 รายการ")
        self.assertEqual(Blacklist(self.engine.root).text(), text)

    def test_a_long_list_is_sent_in_parts_that_the_server_takes(self):
        self.section("blocked")
        self.text("ยังไม่มีสินค้าในบัญชีดำ")
        long = "\n".join(f"สินค้า\thttps://shopee.co.th/product/7/{n}\t{'ชื่อสินค้ายาว ' * 9}" for n in range(1, 1501))
        self.assertGreater(len(long.encode()), 250_000, "more than one request may carry")
        self.page.evaluate("text=>{pt.block=text;draw()}", long)
        self.click("ptBlock")
        self.text("เพิ่มใหม่ 1500 รายการ")
        self.text("แสดง 100 จาก 1,500 รายการ")
        self.page.fill("#pt-find", "1499")
        self.assertEqual(self.page.locator("#pt-lists .pt-list li").count(), 1)

    def test_an_unreadable_blacklist_is_said_and_nothing_is_chosen(self):
        (self.engine.root / "product-lists.json").write_text("{broken", "utf8")
        self.section("blocked")
        self.text("ระหว่างนี้โปรแกรมจะไม่เลือกสินค้า")
        self.page.locator("#pt-lists .page-problem").wait_for(timeout=WAIT)


class HistoryTabTests(PageCase):
    def setUp(self):
        super().setUp()
        self.engine.action({"action": "add"})
        with self.engine.lock:
            state = self.engine.get("state")
            self.row = state["rows"][-1]
            self.row.update(name="ชุดครัว", productRules=validate_product_rules(dict(terms="แก้ว", repeat=9, repeatDest=3)))
            fb = next(a for a in state["accounts"] if a["service"] == "fb")
            fb["pages"] = [dict(id="100001", name="เพจทดลอง 1")]
            dest = {**self.row["dest"], "fb": dict(self.row["dest"]["fb"], on=True, account=fb["id"], page="100001")}
            state["tasks"] = [self.task(n, dest) for n in range(45)]
            self.engine.commit(state)

    def task(self, n, dest):
        when = (self.engine.clock() - timedelta(hours=n + 1)).isoformat()
        leg = dict(state="failed", note="") if n % 2 else dict(state="done", receipt="ok", url=POST, postedAt=when)
        product = dict(url=f"https://shopee.co.th/product/7/{n + 1}", shopId="7", itemId=str(n + 1), shop="ร้านแก้ว",
                       name=f"แก้วใบที่ {n + 1}")
        return dict(id=f"{n:032x}", row=self.row["id"], name="ชุดครัว", at=when, auto=True, test=False, publish=True,
                    intent="publish", stage="partial" if n % 2 else "done", running=False, error="", legs=dict(fb=leg),
                    product=product, config=dict(sp=self.sp, ai="", length="auto", dest=dest,
                                                 productRules=self.row["productRules"]))

    def shows(self, count):
        until(self.page, f"document.querySelectorAll('.pt-use').length==={count}")

    def test_used_products_with_their_real_result(self):
        self.section("used")
        self.shows(40)
        uses = self.page.locator(".pt-use")
        self.assertIn("โพสต์แล้ว", uses.nth(0).inner_text())
        self.assertEqual(uses.nth(0).locator(f'a[href="{POST}"]').count(), 1)
        self.assertIn("โพสต์ไม่สำเร็จ", uses.nth(1).inner_text())
        self.assertNotIn("โพสต์แล้ว", uses.nth(1).inner_text(), "without a receipt nothing counts as posted")
        self.widths("products-history")
        self.click("ptUsedMore")
        self.shows(45)
        self.page.select_option("#pt-row", self.row["id"])
        self.text("ชุดนี้ห้ามใช้สินค้าซ้ำ 9 วัน · ปลายทางเดิม 3 วัน")
        self.page.fill("#pt-q", "ใบที่ 33")
        self.shows(1)
        self.page.locator('[data-action^="ppBlock:task:"]').click()
        self.click("ppBlockDo:product")
        self.text("สินค้านี้อยู่ในบัญชีดำ")
        self.page.fill("#pt-q", "ไม่มีแน่นอน")
        self.text("ไม่พบสินค้าตามที่ค้นหา")
        self.click("ptUsedClear")
        self.shows(40)


class RulesPopupTests(PageCase):
    def setUp(self):
        super().setUp()
        self.engine.action({"action": "add"})
        self.row_id = self.engine.snapshot()["rows"][-1]["id"]

    def rules(self):
        return self.engine.snapshot()["rows"][-1]["productRules"]

    def judged(self, items, used=(), **rules):
        """``(items, addresses that pass)`` as the queue's own search leaves them. Item 3 is held by Shopee."""
        items = [dict(item) for item in items]
        seen = {item["url"]: dict(set=n, there=None) for n, item in enumerate(items) if n in used}

        def nothing_to_check(found, terms):
            return {p["url"]: dict(terms=[], matched=True, reason="") for p in found}
        passed = search._judge(items, validate_product_rules(rules), nothing_to_check, seen,
                               lambda item: item["itemId"] == "3", Blacklist(self.engine.root).checker())
        return json.loads(json.dumps(items)), [p["url"] for p in passed]

    def saved_search(self, items):
        now = datetime.now().astimezone().isoformat()
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"] = [dict(id=TASK, row=self.row_id, name="", at=now, auto=False, test=True, intent="preview",
                                   stage="cancelled", running=False, error="", legs={},
                                   config=dict(dest=state["rows"][-1]["dest"]))]
            self.engine.commit(state)
        write(self.engine.root / "tasks" / TASK / "product-preview.json", dict(updatedAt=now, items=items, message=""))

    def test_the_screen_judges_and_orders_exactly_like_the_queue(self):
        items = list(products(140, random.Random(7)))
        Blacklist(self.engine.root).add([dict(what="product", shopId="2", itemId="2", name="")], "2026-01-01T00:00:00+07:00")
        lists, (plain, _) = Blacklist(self.engine.root).view(), self.judged(items, used=range(20))
        self.open("products")
        for changes in (dict(), dict(min=60, max=900, avoid="กระทะ"), dict(rate=8, payout=5, extra=True), dict(repeat=0),
                        dict(soldMin=10, ratingMin=4.5), dict(categories=["100636"], inStock=True), dict(repeat=15, repeatDest=2)):
            for order in ("payout", "rating", "balanced", "low"):
                rules = dict(changes, order=order)
                expected, passed = self.judged(items, used=range(20), **rules)
                found = self.page.evaluate("""([items,rules,lists])=>{
                    const all={...ppBlank,...rules},blocked=ppBlockedBy(lists);
                    const seen=items.map(i=>({...i,code:ppVerdict(i,all,blocked)[0]}));
                    return {codes:seen.map(i=>i.code),passed:ppRank(seen.filter(i=>!i.code),all.order).map(i=>i.url)}}""",
                                           [plain, validate_product_rules(rules), lists])
                with self.subTest(rules):
                    self.assertEqual(found["codes"], [item["rule"] for item in expected])
                    self.assertEqual(found["passed"], passed)
        priced = [p for p in items if p["payout"] is not None]
        points = scores(priced)
        self.assertEqual(self.page.evaluate("items=>ppRank(items,'balanced').map(i=>[i.url,i.score])", priced),
                         [[p["url"], points[p["url"]]] for p in rank(priced, "balanced")])

    def test_old_rules_open_and_save_unchanged_and_new_ones_are_kept(self):
        old = dict(terms="", avoid="", min=100, max=None, rate=5, payout=0, order="sold", pick="top", repeat=7, extra=False)
        self.engine.action({"action": "row", "id": self.row_id, "value": {"productRules": old}})
        self.saved_search(self.judged(products(60, random.Random(3)), min=100, rate=5)[0])
        self.open("flow")
        self.click("rules:" + self.row_id)
        self.page.locator("dialog .pp-removed").wait_for(timeout=WAIT)
        self.assertEqual([self.page.input_value("#" + i) for i in ("product-sold", "product-rating", "product-repeat-dest")],
                         ["", "", ""])
        self.widths("rules-popup")
        self.click("saveRules")
        self.closed()
        self.assertEqual(self.rules(), old, "nothing changed, nothing added")
        self.click("rules:" + self.row_id)
        self.page.locator("dialog .pp-removed").wait_for(timeout=WAIT)
        passing = self.page.locator('[data-action="productPreview:pass"]')
        before = passing.inner_text()
        self.page.fill("#product-sold", "100")
        self.assertNotEqual(passing.inner_text(), before)
        self.assertIn("ยอดขายต่ำกว่าที่กำหนด", self.page.locator("dialog .pp-removed").inner_text())
        self.page.fill("#product-repeat-dest", "1.5")
        self.assertIn("ไม่ซ้ำในปลายทาง (วัน) ต้องเป็นจำนวนเต็ม", self.page.locator("#productRuleError").inner_text())
        self.assertTrue(self.page.locator('[data-action="saveRules"]').is_disabled())
        self.page.fill("#product-repeat-dest", "0")
        self.page.fill("#product-rating", "4.5")
        self.page.locator("#product-stock").check()
        self.page.locator('#product-cats [data-category="100630"]').check()
        self.page.select_option("#product-order", "balanced")
        self.assertIn("คะแนนเต็ม 100", self.page.locator("#product-orderNote").inner_text())
        self.click("saveRules")
        self.closed()
        self.assertEqual(self.rules(), validate_product_rules(dict(
            old, soldMin=100, ratingMin=4.5, inStock=True, categories=["100630"], repeatDest=0, order="balanced")))


if __name__ == "__main__":
    unittest.main()
