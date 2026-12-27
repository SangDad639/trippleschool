"""Each product rule on its own, the order of the rest, and what one search says about both. Nothing leaves here."""
import json
import os
import random
import time
import unittest

import product_judge as judge
from product_rules import repeat_days, setting, validate_product_rules
import shopee_api as api
import shopee_search as search
from test_shopee import FakePortal, SearchCase, offer, relevant_if_cup

OLD_KEYS = {"terms", "avoid", "min", "max", "rate", "payout", "order", "pick", "repeat", "extra"}


def row(item, *, rating=4.8, catid=100636, **changes):
    found = offer(item, **changes)
    found["batch_item_for_item_card_full"].update(item_rating={"rating_star": rating}, catid=catid)
    return found


def product(item=1, **changes):
    return api.product(row(item, **changes), extra=False)


def rules(**changes):
    return validate_product_rules(changes)


class ValidationTests(unittest.TestCase):
    def test_rules_saved_before_the_new_fields_stay_exactly_the_same(self):
        old = dict(terms="แก้ว", avoid="", min=None, max=500, rate=5, payout=0, order="sold", pick="top", repeat=7,
                   extra=False)
        self.assertEqual(validate_product_rules(old), old)
        self.assertEqual(set(validate_product_rules({})), OLD_KEYS)

    def test_a_new_field_at_its_default_is_not_stored(self):
        same = rules(soldMin=0, ratingMin="", inStock=False, categories=[], repeatDest=None)
        self.assertEqual(same, rules())
        self.assertEqual(search.preview_key("sp1", "a", same), search.preview_key("sp1", "a", rules()))

    def test_set_fields_are_kept_and_read_back(self):
        found = rules(soldMin=100, ratingMin=4.5, inStock=True, categories=["100636", "100630", "100636"], repeatDest=0)
        self.assertEqual(setting(found, "categories"), ["100630", "100636"])
        self.assertEqual((found["soldMin"], found["ratingMin"], found["inStock"]), (100, 4.5, True))
        self.assertEqual(validate_product_rules(found), found, "saving the same rules again changes nothing")

    def test_days_on_a_destination_follow_the_set_until_chosen(self):
        self.assertEqual(repeat_days(rules(repeat=9)), (9, 9))
        self.assertEqual(repeat_days(rules(repeat=9, repeatDest=0)), (9, 0))
        self.assertEqual(repeat_days(rules(repeat=0, repeatDest=30)), (0, 30))

    def test_bad_values_are_refused_in_thai(self):
        bad = [dict(soldMin=-1), dict(soldMin=1.5), dict(soldMin="5"), dict(soldMin=True), dict(ratingMin=5.1),
               dict(ratingMin=float("nan")), dict(inStock="yes"), dict(categories="100636"), dict(categories=[100636]),
               dict(categories=["0"]), dict(categories=["1 or 1"]), dict(categories=[str(n) for n in range(1, 12)]),
               dict(repeatDest=-1), dict(repeatDest=1.5), dict(repeatDest=False), dict(repeatDest=3651),
               dict(order="random"), dict(order=["payout"])]
        for value in bad:
            with self.subTest(value), self.assertRaises(ValueError) as caught:
                rules(**value)
            self.assertRegex(str(caught.exception), "[ก-๙]")


class RuleTests(unittest.TestCase):
    def out(self, rule, **changes):
        return judge.verdict(product(**changes), rules(**rule))[0]

    def test_each_rule_removes_what_it_says_and_nothing_else(self):
        cases = [("avoid", dict(avoid="เก็บ"), {}), ("min", dict(min=101), {}), ("max", dict(max=99), {}),
                 ("extra", dict(extra=True), {}), ("rate", dict(rate=11), {}), ("payout", dict(payout=11), {}),
                 ("sold", dict(soldMin=51), {}), ("rating", dict(ratingMin=4.9), {}),
                 ("category", dict(categories=["100630"]), {}), ("stock", dict(inStock=True), dict(stock=None)),
                 ("stock", {}, dict(stock=0)), ("incomplete", {}, dict(image=""))]
        for code, rule, changes in cases:
            with self.subTest(code):
                self.assertEqual(self.out(rule, **changes), code)
        passing = dict(avoid="กระทะ", min=100, max=100, rate=10, payout=10, soldMin=50, ratingMin=4.8,
                       categories=["100636"], inStock=True)
        self.assertEqual(self.out(passing), "", "a product exactly at every limit passes")

    def test_a_product_without_commission_is_not_an_affiliate_product(self):
        self.assertEqual(self.out({}, rate="0%"), "notAffiliate")
        self.assertEqual(self.out({}, rate=None), "notAffiliate")

    def test_unknown_facts_pass_only_when_no_rule_asks_for_them(self):
        unknown = dict(stock=None, rating=0, catid=None)
        self.assertEqual(self.out({}, **unknown), "")
        self.assertIn("ยังไม่มีคะแนน", judge.verdict(product(rating=0), rules(ratingMin=1))[1])
        self.assertIn("ไม่บอกหมวด", judge.verdict(product(catid=None), rules(categories=["1"]))[1])

    def test_removed_products_are_counted_once_by_rule(self):
        items = [product(1, price=10), product(2, price=20), product(3, stock=0), product(4, price=500)]
        for item in items:
            judge.leave_out(item, *judge.verdict(item, rules(min=100)))
        self.assertEqual(judge.removed(items), [
            dict(code="min", label="ราคาต่ำกว่าที่กำหนด", count=2), dict(code="stock", label="สินค้าหมดหรือไม่รู้สต็อก", count=1)])


class RankTests(unittest.TestCase):
    ITEMS = dict(a=dict(price=100, rate="30%", sold=5, rating=4.0), b=dict(price=500, rate="10%", sold=900, rating=4.2),
                 c=dict(price=200, rate="12%", sold=800, rating=5.0))

    def items(self):
        return [dict(product(n, **facts), letter=letter) for n, (letter, facts) in enumerate(self.ITEMS.items(), 1)]

    def order(self, order, items=None):
        return "".join(p["letter"] for p in judge.rank(items or self.items(), order))

    def test_every_order_puts_the_right_product_first(self):
        found = {key: self.order(key)[0] for key in ("payout", "rate", "sold", "rating", "low", "high")}
        self.assertEqual(found, dict(payout="b", rate="a", sold="b", rating="c", low="a", high="b"))

    def test_balanced_score_is_the_explained_formula(self):
        # b beats both others on commission and sales (100), one on rating (50), none on rate (0):
        # .4*100 + .3*100 + .2*50 + .1*0 = 80. c: payout 24 < 30 so 0, sales 50, rating 100, rate 50.
        points = judge.scores(self.items())
        by = {i["letter"]: points[i["url"]] for i in self.items()}
        self.assertEqual(by, dict(a=.4 * 50 + .1 * 100, b=80.0, c=.3 * 50 + .2 * 100 + .1 * 50))
        self.assertEqual(self.order("balanced"), "bca")
        self.assertEqual(sum(weight for _, weight in judge.BALANCED), 100)

    def test_the_same_products_always_come_in_the_same_order(self):
        ties = [dict(product(n), letter=str(n)) for n in range(1, 8)]
        for order in ("payout", "rate", "sold", "rating", "balanced", "low", "high"):
            shuffled = ties[:]
            random.Random(order).shuffle(shuffled)
            self.assertEqual(self.order(order, shuffled), "1234567", order)

    def test_an_equal_product_counts_half(self):
        pair = [product(1, price=100), product(2, price=100)]
        self.assertEqual(list(judge.scores(pair).values()), [50, 50])

    def test_one_product_scores_full_marks(self):
        self.assertEqual(list(judge.scores([product()]).values()), [100])


class CategoryTests(unittest.TestCase):
    def test_a_category_is_read_from_shopees_own_row(self):
        self.assertEqual(product(catid=100630)["categoryId"], "100630")
        self.assertEqual([product(catid=v)["categoryId"] for v in (None, 0, "x", True, [1])], [""] * 5)
        self.assertEqual(api.category_name("100630"), "ความงามและของใช้ส่วนตัว")
        self.assertEqual(api.category_name("100638"), "", "a name nobody has read is not made up")

    def test_without_keywords_the_category_lists_are_walked(self):
        for count in range(1, 11):
            chosen = [str(100000 + n) for n in range(count)]
            groups = api.search_pages([], "payout", False, chosen)
            self.assertLessEqual(sum(map(len, groups)), api.MAX_CALLS)
            for category, group in zip(chosen, groups, strict=True):
                self.assertTrue(all(f"list_type=3&match_type=2&match_id={category}&" in url for url in group))

    def test_with_keywords_the_question_to_shopee_stays_the_same(self):
        self.assertEqual(api.search_pages(["แก้ว"], "payout", False, ["100630"]), api.search_pages(["แก้ว"], "payout", False))


class SearchUsesRulesTests(SearchCase):
    """The queue's own search, not only the screen."""
    ROWS = [row(1, price=100, sold=900), row(2, price=900, sold=3), row(3, price=800, sold=900, rating=3.1),
            row(4, price=700, sold=900, catid=100630), row(5, price=600, sold=900, stock=None),
            row(6, price=500, sold=900, rate="0%")]

    def test_the_auto_agent_obeys_every_new_rule_and_says_how_many_each_removed(self):
        task = self.task(soldMin=100, ratingMin=4, categories=["100636"], inStock=True)
        result = self.run_search(FakePortal(self.ROWS), task)
        self.assertEqual(result["product"]["itemId"], "1")
        saved = self.preview()
        self.assertEqual({r["code"]: r["count"] for r in saved["removed"]},
                         dict(sold=1, rating=1, category=1, stock=1, notAffiliate=1))
        self.assertTrue(all(r["label"] for r in saved["removed"]))
        self.assertEqual(saved["total"], 6)

    def test_old_rules_choose_what_they_always_chose(self):
        self.assertEqual(self.run_search(FakePortal(self.ROWS))["product"]["itemId"], "2")

    def test_the_balanced_order_is_used_and_its_points_are_shown(self):
        rows = [row(1, price=900, sold=3, rating=3.5), row(2, price=800, sold=900, rating=4.9),
                row(3, price=100, sold=800), row(4, price=700, stock=0)]
        self.assertEqual(self.run_search(FakePortal(rows), self.task("t0"))["product"]["itemId"], "1")
        result = self.run_search(FakePortal(rows), self.task(order="balanced"))
        self.assertEqual(result["product"]["itemId"], "2", "good on every count beats best at one")
        scores = {i["itemId"]: i.get("score") for i in self.preview()["items"]}
        self.assertEqual(result["product"]["score"], max(s for s in scores.values() if s is not None))

    def test_the_file_the_screen_reads_is_plain_json(self):
        self.run_search(FakePortal(self.ROWS), self.task(order="balanced"), classify=relevant_if_cup)
        self.assertIsInstance(json.dumps(self.preview()), str)


class CacheTests(SearchCase):
    def test_answers_nobody_can_use_any_more_are_removed(self):
        self.cache.put(["old"], [1])
        self.cache.put(["fresh"], [2])
        old = self.cache._file(["old"])
        os.utime(old, (time.time() - 3 * 86400,) * 2)
        self.cache.put(["new"], [3])
        self.assertEqual((old.exists(), self.cache.get(["fresh"]), self.cache.get(["new"])), (False, [2], [3]))


if __name__ == "__main__":
    unittest.main()
