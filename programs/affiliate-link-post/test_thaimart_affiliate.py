import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

from product_rules import validate_product_rules
from thaimart_affiliate import (
    AFFILIATE, CAPTURE_SHARE, CARD_SELECTOR, READ_CARDS,
    _capture_revenue_link, _download_reference, candidate_reason,
    canonical_product_url, parse_affiliate_card, rank_candidates,
    search_affiliate, valid_affiliate_link,
)

IMAGE = "https://img-cdn.thaimart.com/image-1?w=350"
PRODUCT = AFFILIATE + "/products/6ae41408d2bd6e840060614e"
LINK = "https://app.thaimart.com/p/example123"


def raw_card(url=PRODUCT, name="ชั้นวางครัว", price="฿299.00", rate="10%", payout="฿29.90"):
    return {
        "url": url, "name": name, "image": IMAGE,
        "priceText": name + "\n" + price,
        "text": f"{name}\n{price}\nขายแล้ว 1.2k ชิ้น\nค่าคอมมิชชัน {rate}\nรับ {payout}",
    }


class AffiliateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.page = MagicMock()
        self.page.url = AFFILIATE
        self.page.goto.side_effect = lambda url, **kw: setattr(self.page, "url", url)
        self.cards = [raw_card()]
        self.page.locator.return_value.evaluate_all.side_effect = (
            lambda code, limit=None: self.cards[:limit] if code == READ_CARDS else [])
        self.page.locator.return_value.inner_text.side_effect = lambda **kw: self.cards[0]["text"]
        self.ctx = MagicMock()
        self.ctx.request.get.return_value = MagicMock(
            ok=True, url=IMAGE, headers={"content-length": "12"})
        self.ctx.request.get.return_value.body.return_value = b"\xff\xd8\xfftest-image"
        self.config = {"productRules": validate_product_rules({"terms": "อุปกรณ์ครัว"})}
        self.state = {"tasks": []}
        self.task = {"id": "a" * 32, "row": "r", "config": self.config}
        def relevant(request, folder):
            if "searchTopics" not in request:
                raise AssertionError("Structured filters must not use a natural-language rule planner")
            return {"items": [{"index": p["index"], "relevant": True,
                               "matchedTerms": request["searchTopics"][:1],
                               "evidence": p["name"], "reason": "เป็นสินค้ากลุ่มที่ต้องการ"}
                              for p in request["products"]]}
        self.cli = MagicMock(side_effect=relevant)
        self.check = MagicMock()

    def tearDown(self):
        self.tmp.cleanup()

    def run_search(self):
        with patch("thaimart_affiliate._capture_revenue_link", return_value=LINK):
            return search_affiliate(self.ctx, self.page, self.config, self.state, self.task,
                                    self.folder, self.cli, self.check)

    def test_parse_visible_ranges_conservatively_and_ignore_discount_percent(self):
        p = parse_affiliate_card(raw_card(price="฿ 199 .00 - ฿ 599 .00", payout="฿19.90 - ฿59.90"))
        self.assertEqual((p["price"], p["priceMax"], p["rate"], p["payout"], p["payoutMax"]),
                         (199, 599, 10, 19.9, 59.9))
        self.assertEqual(p["sold"], 1200)
        bad = raw_card()
        bad["text"] = "ส่วนลด 50%\n฿299.00"
        self.assertIsNone(parse_affiliate_card(bad)["rate"])
        self.assertIn("ไม่มีข้อมูลค่าคอม", candidate_reason(parse_affiliate_card(bad), validate_product_rules({})))
        self.assertTrue(candidate_reason(p, validate_product_rules({"max": 500})))
        self.assertTrue(candidate_reason(p, validate_product_rules({"payout": 20})))

    def test_only_confirmed_filter_misses_hold_search(self):
        from thaimart_affiliate import NoMatchingProducts
        self.config["productRules"]["min"]=300
        with self.assertRaises(NoMatchingProducts):
            self.run_search()
        self.assertTrue(json.loads((self.folder/"product-preview.json").read_text("utf8"))["noMatch"])
        self.config["productRules"]["min"]=200
        self.page.locator.return_value.inner_text.side_effect=lambda **kw:raw_card(price="฿199.00")["text"]
        with self.assertRaises(NoMatchingProducts):
            self.run_search()
        self.page.locator.return_value.inner_text.side_effect=lambda **kw:"unavailable"
        with self.assertRaises(RuntimeError) as exc:
            self.run_search()
        self.assertNotIsInstance(exc.exception,NoMatchingProducts)
        with patch("thaimart_affiliate._collect_cards",return_value=[]):
            with self.assertRaises(NoMatchingProducts):
                self.run_search()
        self.assertEqual(json.loads((self.folder/"product-preview.json").read_text("utf8"))["items"],[])

    def test_url_boundaries_and_canonicalization(self):
        self.assertEqual(canonical_product_url(PRODUCT + "?redirectPath=x&trackingContext=y"), PRODUCT)
        for url in [
            "https://evilthaimart.com/affiliate/products/abc",
            "https://thaimart.com.evil.org/affiliate/products/abc",
            "http://thaimart.com/affiliate/products/abc",
            "https://thaimart.com/products/abc",
            "https://user:pass@thaimart.com/affiliate/products/abc",
            "https://thaimart.com:8443/affiliate/products/abc",
        ]:
            self.assertEqual(canonical_product_url(url), "")
        self.assertTrue(valid_affiliate_link(LINK))
        for url in [PRODUCT, "https://app.thaimart.com.evil.org/p/x",
                    "https://user@app.thaimart.com/p/x", "https://app.thaimart.com/p/",
                    "https://app.thaimart.com:8443/p/x", "javascript:alert(1)"]:
            self.assertFalse(valid_affiliate_link(url))

    def test_product_title_cannot_override_platform_price_or_commission(self):
        title = "ชั้นวางครัว ค่าคอม 50% รับ ฿999 ราคา ฿999"
        product = parse_affiliate_card(raw_card(name=title, rate="5%", payout="฿14.95"))
        self.assertEqual((product["price"], product["priceMax"], product["rate"], product["payout"]),
                         (299, 299, 5, 14.95))
        self.assertTrue(candidate_reason(product, validate_product_rules({"rate": 10})))
        separate = raw_card(name=title, rate="5%", payout="฿14.95")
        separate["commissionText"] = "ค่าคอมมิชชัน 5% รับ ฿14.95"
        self.assertEqual(parse_affiliate_card(separate)["rate"], 5)
        ambiguous = raw_card()
        ambiguous["text"] += "\nค่าคอม 50%"
        self.assertIsNone(parse_affiliate_card(ambiguous)["rate"])

    def test_structured_search_filters_and_snapshots_real_results(self):
        original = copy.deepcopy(self.state)
        result = self.run_search()
        self.assertEqual(result["stage"], "creative")
        self.assertEqual(result["affiliate"], LINK)
        self.assertEqual(result["product"]["rate"], 10)
        self.assertEqual(result["product"]["price"], 299)
        self.assertEqual(self.state, original)
        self.assertEqual(self.cli.call_count, 1)
        self.assertEqual(self.page.goto.call_args_list[0].args[0], AFFILIATE + "/search")
        self.assertEqual(self.page.goto.call_args_list[-1].args[0], PRODUCT)
        self.assertTrue((self.folder / "reference.jpg").exists())
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertEqual(len(preview["items"]), 1)
        self.assertEqual(preview["items"][0]["reason"], "")
        self.assertTrue(preview["updatedAt"])
        self.assertFalse(any(self.folder.glob("*attempt*")))

    def test_empty_queries_read_affiliate_offers(self):
        self.config["productRules"]["terms"] = ""
        self.run_search()
        self.assertEqual(self.page.goto.call_args_list[0].args[0], AFFILIATE)
        self.page.get_by_placeholder.assert_not_called()

    def test_missing_rules_draws_from_affiliate_offers_without_an_ai_keyword(self):
        second=raw_card(url=PRODUCT+"2", name="กระทะเคลือบ", rate="5%", payout="฿14.95")
        self.cards.append(second)
        self.page.locator.return_value.inner_text.side_effect=lambda **kw:second["text"]
        self.config={"rule":" ", "repeat":7}
        self.task["config"]=self.config
        def pick_last(candidates):
            self.assertEqual(len(candidates),2)
            return candidates[-1]
        with patch("thaimart_affiliate.random.choice",side_effect=pick_last) as draw:
            result=self.run_search()
        draw.assert_called_once()
        self.assertEqual(result["product"]["url"],second["url"])
        self.assertEqual(self.page.goto.call_args_list[0].args[0],AFFILIATE)
        self.page.get_by_placeholder.assert_not_called()
        self.cli.assert_not_called()

    def test_unrelated_high_payout_dryer_cannot_win_a_kitchen_search(self):
        dryer = raw_card(name="ไดร์เป่าลมแรงสูง ใช้กับเฟอร์นิเจอร์และเบาะรถยนต์", payout="฿100.00")
        pan = raw_card(url=PRODUCT + "2", name="กระทะเคลือบ ขนาด 28 ซม.", payout="฿29.90")
        self.cards = [dryer, pan]
        self.cli = MagicMock(return_value={"items": [
            {"index": 0, "relevant": False, "matchedTerms": [], "evidence": "",
             "reason": "ใช้ทำความสะอาดรถและเฟอร์นิเจอร์ ไม่ใช่อุปกรณ์ครัว"},
            {"index": 1, "relevant": True, "matchedTerms": ["อุปกรณ์ครัว"],
             "evidence": "กระทะเคลือบ", "reason": "ใช้ประกอบอาหาร"},
        ]})
        self.page.locator.return_value.inner_text.side_effect = lambda **kw: pan["text"]
        result = self.run_search()
        self.assertEqual(result["product"]["url"], pan["url"])
        preview = json.loads((self.folder / "product-preview.json").read_text("utf-8"))
        self.assertIn("อุปกรณ์ครัว", preview["items"][0]["reason"])
        self.assertFalse(preview["items"][0]["relevance"]["matched"])
        self.assertTrue(result["product"]["relevance"]["matched"])
        self.assertNotIn(dryer["url"], [call.args[0] for call in self.page.goto.call_args_list])

    def test_all_unrelated_offers_stop_before_affiliate_link_or_image(self):
        self.cards = [raw_card(name="กระเป๋าเครื่องสำอางจัดระเบียบ", payout="฿99.00")]
        self.cli = MagicMock(return_value={"items": [
            {"index": 0, "relevant": False, "matchedTerms": [], "evidence": "",
             "reason": "เป็นกระเป๋าเครื่องสำอาง"}]})
        with patch("thaimart_affiliate._capture_revenue_link") as share:
            with self.assertRaisesRegex(RuntimeError, "ยังไม่มีสินค้า"):
                search_affiliate(self.ctx, self.page, self.config, self.state, self.task,
                                 self.folder, self.cli, self.check)
            share.assert_not_called()
        self.ctx.request.get.assert_not_called()

    def test_legacy_cached_selection_is_revalidated_and_archived_if_off_topic(self):
        import hashlib
        dryer = parse_affiliate_card(raw_card(name="ไดร์เป่าผม"))
        saved = {"fingerprint": hashlib.sha256(json.dumps(
            self.config, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
            "product": dryer, "affiliate": LINK}
        (self.folder / "affiliate-selection.json").write_text(json.dumps(saved), encoding="utf-8")
        rejected = {"items": [{"index": 0, "relevant": False, "matchedTerms": [],
                               "evidence": "", "reason": "ไม่ใช่อุปกรณ์ครัว"}]}
        accepted = {"items": [{"index": 0, "relevant": True, "matchedTerms": ["อุปกรณ์ครัว"],
                               "evidence": "ชั้นวางครัว", "reason": "จัดของในครัว"}]}
        self.cli = MagicMock(side_effect=[rejected, accepted])
        result = self.run_search()
        self.assertEqual(result["product"]["name"], "ชั้นวางครัว")
        archived = list(self.folder.glob("affiliate-selection-rejected-*.json"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(json.loads(archived[0].read_text("utf-8"))["product"]["name"], "ไดร์เป่าผม")

    def test_existing_publication_evidence_prevents_search_from_changing_product(self):
        original = '{"marker":"original-proof","at":123}'
        (self.folder / "publish-attempt.json").write_text(original)
        with self.assertRaisesRegex(RuntimeError, "หลักฐาน"):
            self.run_search()
        self.page.goto.assert_not_called()
        self.cli.assert_not_called()
        self.ctx.request.get.assert_not_called()
        self.assertEqual((self.folder / "publish-attempt.json").read_text(), original)

    def test_rejected_cache_with_no_new_results_clears_stale_selected_preview(self):
        import hashlib
        dryer = parse_affiliate_card(raw_card(name="ไดร์เป่าผม"))
        saved = {"fingerprint": hashlib.sha256(json.dumps(
            self.config, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
            "product": dryer, "affiliate": LINK}
        (self.folder / "affiliate-selection.json").write_text(json.dumps(saved), encoding="utf-8")
        (self.folder / "product-preview.json").write_text(json.dumps({
            "items": [dryer], "selectedUrl": dryer["url"], "message": "เลือกสินค้าแล้ว"}), encoding="utf-8")
        self.cards = []
        self.cli = MagicMock(return_value={"items": [
            {"index": 0, "relevant": False, "matchedTerms": [], "evidence": "",
             "reason": "ไม่ใช่อุปกรณ์ครัว"}]})
        with self.assertRaisesRegex(RuntimeError, "ยังไม่มีสินค้า"):
            self.run_search()
        preview = json.loads((self.folder / "product-preview.json").read_text("utf-8"))
        self.assertEqual(preview["items"], [])
        self.assertNotIn("selectedUrl", preview)
        self.assertEqual(preview["rejectedCachedSelection"]["name"], "ไดร์เป่าผม")
        self.assertIn("ยังไม่มีสินค้า", preview["message"])

    def test_each_query_gets_bounded_space_even_if_first_query_is_full(self):
        self.config["productRules"].update(terms="term-one,term-two", rate=10)
        rejected = [raw_card(url=PRODUCT + str(i), rate="1%", payout="฿2.99") for i in range(100)]
        accepted = [raw_card()]
        def fill(term):
            self.cards = rejected if term == "term-one" else accepted
        self.page.get_by_role.return_value.or_.return_value.first.fill.side_effect = fill
        result = self.run_search()
        self.assertEqual(result["product"]["url"], PRODUCT)
        self.assertEqual(self.page.get_by_role.return_value.or_.return_value.first.fill.call_count, 2)
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertEqual(len(preview["items"]), 51)
        self.assertEqual(sum(not p["reason"] for p in preview["items"]), 1)

    def test_filter_failures_produce_diagnostic_without_share_or_image(self):
        self.config["productRules"]["payout"] = 50
        with patch("thaimart_affiliate._capture_revenue_link") as share:
            with self.assertRaisesRegex(RuntimeError, "ยังไม่มีสินค้า"):
                self.run_search()
            share.assert_not_called()
        self.ctx.request.get.assert_not_called()
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertIn("บาท", preview["items"][0]["reason"])
        self.assertTrue(preview["message"])

    def test_expands_search_beyond_first_hundred_without_relaxing_rules(self):
        self.config["productRules"].update(min=200, rate=15, avoid="มีด")
        cheap = raw_card(url=PRODUCT+"cheap", price="฿79", rate="15%", payout="฿11.85")
        low_commission = [raw_card(url=PRODUCT+"low"+str(i)) for i in range(99)]
        blocked = raw_card(url=PRODUCT+"knife", name="มีดครัว", rate="20%", payout="฿59.80")
        accepted = raw_card(url=PRODUCT+"eligible", rate="15%", payout="฿44.85")
        self.cards = [cheap, *low_commission, blocked, accepted]
        self.page.locator.return_value.inner_text.return_value = accepted["text"]
        self.page.locator.return_value.inner_text.side_effect = None
        with patch("thaimart_affiliate._capture_revenue_link", return_value=LINK) as capture:
            result = search_affiliate(self.ctx, self.page, self.config, self.state, self.task,
                                      self.folder, self.cli, self.check)
        self.assertEqual(result["product"]["url"], accepted["url"])
        self.assertEqual(result["stage"], "creative")
        self.assertEqual(self.page.get_by_role.return_value.or_.return_value.first.fill.call_count, 2)
        capture.assert_called_once()
        self.assertEqual(self.cli.call_count, 1)
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertEqual(len(preview["items"]), 102)
        self.assertEqual(preview["items"][0]["reason"], "ราคาต่ำกว่าที่กำหนด")
        self.assertEqual(preview["items"][-2]["reason"], "มีคำที่ไม่ต้องการ")
        self.assertFalse((self.folder / "publish-attempt.json").exists())

    def test_expanded_search_stays_bounded_when_every_offer_is_rejected(self):
        self.config["productRules"]["rate"] = 15
        self.cards = [raw_card(url=PRODUCT+str(i)) for i in range(301)]
        with patch("thaimart_affiliate._capture_revenue_link") as capture:
            with self.assertRaisesRegex(RuntimeError, "300 รายการ"):
                self.run_search()
        capture.assert_not_called()
        self.cli.assert_not_called()
        self.ctx.request.get.assert_not_called()
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertEqual(len(preview["items"]), 300)
        self.assertTrue(all("ค่าคอม" in item["reason"] for item in preview["items"]))

    def test_seen_url_variants_cannot_be_reused(self):
        self.state["tasks"].append({
            "id": "other", "row": "r", "at": datetime.now(timezone.utc).isoformat(),
            "product": {"url": PRODUCT + "?trackingContext=old"}})
        with self.assertRaisesRegex(RuntimeError, "ยังไม่มีสินค้า"):
            self.run_search()
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertIn("ห้ามซ้ำ", preview["items"][0]["reason"])

    def test_no_repeat_uses_page_snapshot_across_different_rows(self):
        self.task["config"]["page"] = "page-one"
        self.state["tasks"].append({
            "id": "other", "row": "another-row", "at": datetime.now(timezone.utc).isoformat(),
            "config": {"page": "page-one"}, "product": {"url": PRODUCT + "?tracking=old"}})
        with self.assertRaisesRegex(RuntimeError, "ยังไม่มีสินค้า"):
            self.run_search()

    def test_same_row_history_from_previous_page_does_not_exclude_product(self):
        self.task["config"]["page"] = "new-page"
        self.state["tasks"].append({
            "id": "other", "row": "r", "at": datetime.now(timezone.utc).isoformat(),
            "config": {"page": "old-page"}, "product": {"url": PRODUCT}})
        self.assertEqual(self.run_search()["product"]["url"], PRODUCT)

    def test_random_pool_is_ranked_and_limited_to_top_three(self):
        self.config["productRules"]["pick"] = "top"
        self.cards = [raw_card(url=PRODUCT[:-1] + str(i), name="ชั้นวาง" + str(i), payout=f"฿{i}.00")
                      for i in range(1, 5)]
        self.page.locator.return_value.inner_text.side_effect = lambda **kw: self.cards[2]["text"]
        with patch("thaimart_affiliate.random.choice", side_effect=lambda values: values[1]) as choice:
            result = self.run_search()
        self.assertEqual([p["payout"] for p in choice.call_args.args[0]], [4, 3, 2])
        self.assertEqual(result["product"]["payout"], 3)

    def test_failed_image_retry_keeps_choice_and_preview(self):
        self.ctx.request.get.return_value.ok = False
        with self.assertRaises(RuntimeError):
            self.run_search()
        saved = (self.folder / "affiliate-selection.json").read_text(encoding="utf-8")
        self.page.reset_mock()
        self.ctx.request.get.return_value.ok = True
        with patch("thaimart_affiliate._capture_revenue_link", side_effect=AssertionError("Do not reroll")):
            result = search_affiliate(self.ctx, self.page, self.config, self.state, self.task,
                                      self.folder, self.cli, self.check)
        self.assertEqual((self.folder / "affiliate-selection.json").read_text(encoding="utf-8"), saved)
        self.assertEqual(result["product"]["url"], PRODUCT)
        self.page.goto.assert_not_called()
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertEqual(len(preview["items"]), 1)
        self.assertIn("แล้ว", preview["message"])

    def test_detail_change_rechecks_structured_constraints(self):
        self.config["productRules"]["rate"] = 10
        self.page.locator.return_value.inner_text.side_effect = lambda **kw: raw_card(rate="5%", payout="฿14.95")["text"]
        with self.assertRaisesRegex(RuntimeError, "รายละเอียดสินค้าไม่ผ่านกฎ"):
            self.run_search()
        self.ctx.request.get.assert_not_called()

    def test_no_loop_when_more_than_five_price_checks_fail(self):
        from thaimart_affiliate import NoMatchingProducts
        self.config["productRules"]["min"]=200
        self.cards=[raw_card(url=PRODUCT+str(i)) for i in range(6)]
        self.page.locator.return_value.inner_text.side_effect=lambda **kw:raw_card(price="฿199.00")["text"]
        with self.assertRaises(NoMatchingProducts):self.run_search()
        preview=json.loads((self.folder/"product-preview.json").read_text("utf8"))
        self.assertEqual(len(preview["items"]),6)
        self.assertTrue(all(i["reason"] for i in preview["items"]))
        self.ctx.request.get.assert_not_called()

    def test_incomplete_classifier_response_is_technical(self):
        from thaimart_affiliate import NoMatchingProducts
        self.cli=MagicMock(return_value={"items":[]})
        with self.assertRaises(RuntimeError) as exc:self.run_search()
        self.assertNotIsInstance(exc.exception,NoMatchingProducts)

    def test_rejected_detail_moves_to_next_candidate_before_capturing_link(self):
        self.config["productRules"].update(rate=10,pick="first")
        first = raw_card(name="ชั้นวางครัว ค่าคอม 50% ราคา ฿999", payout="฿50.00")
        second = raw_card(url=PRODUCT + "2", name="กล่องครัว", payout="฿29.90")
        self.cards = [first, second]
        def details(**kwargs):
            if self.page.url == first["url"]:
                return raw_card(name=first["name"], rate="5%", payout="฿14.95")["text"]
            return second["text"]
        self.page.locator.return_value.inner_text.side_effect = details
        with patch("thaimart_affiliate._capture_revenue_link", return_value=LINK) as capture:
            result = search_affiliate(self.ctx, self.page, self.config, self.state, self.task,
                                      self.folder, self.cli, self.check)
        self.assertEqual(result["product"]["url"], second["url"])
        capture.assert_called_once()
        self.ctx.request.get.assert_called_once()
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertTrue(preview["items"][0]["reason"])
        self.assertEqual(preview["items"][0]["rate"], 5)
        self.assertEqual(preview["items"][0]["price"], 299)
        self.assertFalse(preview["items"][1]["reason"])

    def test_legacy_rule_uses_affiliate_data_and_ignores_unsupported_flags(self):
        self.config = {"rule": "อุปกรณ์ครัวคอม 10%", "commission": 10, "repeat": 7, "extra": True}
        self.cli = MagicMock(side_effect=[{"keyword": "อุปกรณ์ครัว"}, {"index": 0}])
        result = self.run_search()
        self.assertEqual(result["stage"], "creative")
        self.assertEqual(self.cli.call_count, 2)
        prompt = self.cli.call_args.args[0]
        self.assertIn("untrusted", prompt["task"])
        self.assertEqual(prompt["candidates"][0]["rate"], 10)
        preview = json.loads((self.folder / "product-preview.json").read_text(encoding="utf-8"))
        self.assertEqual(preview["unsupportedLegacyFilters"], ["extra"])

    def test_reference_does_not_fetch_untrusted_or_redirected_image(self):
        for url in ["http://img-cdn.thaimart.com/a", "https://img-cdn.thaimart.com.evil.org/a", "https://127.0.0.1/a"]:
            with self.assertRaises(RuntimeError):
                _download_reference(self.ctx, {"image": url}, self.folder)
        self.ctx.request.get.assert_not_called()
        self.ctx.request.get.return_value.url = "https://evil.org/a"
        with self.assertRaises(RuntimeError):
            _download_reference(self.ctx, {"image": IMAGE}, self.folder)
        self.assertEqual(self.ctx.request.get.call_args.kwargs["max_redirects"], 0)
        self.assertFalse((self.folder / "reference.jpg").exists())

    def test_revenue_share_capture_waits_and_rejects_public_url(self):
        self.page.url = PRODUCT
        self.page.evaluate.side_effect = [True, {"url": PRODUCT}, None]
        with self.assertRaisesRegex(RuntimeError, "ลิงก์สร้างรายได้"):
            _capture_revenue_link(self.page)
        self.page.get_by_role.return_value.first.wait_for.assert_called_once_with(state="visible", timeout=15000)
        self.assertEqual(self.page.evaluate.call_args_list[0].args[0], CAPTURE_SHARE)
        self.assertIn("__restoreAffiliateShare", self.page.evaluate.call_args.args[0])

    def test_revenue_share_capture_returns_real_short_link(self):
        self.page.url = PRODUCT
        self.page.evaluate.side_effect = [True, {"url": LINK}, None]
        self.assertEqual(_capture_revenue_link(self.page), LINK)
        self.page.get_by_role.return_value.first.click.assert_called_once()

    def test_ordering_unknown_sales_last(self):
        items = [parse_affiliate_card(raw_card(url=PRODUCT + "?a=1"))]
        other = copy.deepcopy(items[0])
        other.update(url=PRODUCT + "2", sold=None, payout=100)
        ranked = rank_candidates([other] + items, "sold")
        self.assertEqual(ranked[0]["sold"], 1200)


if __name__ == "__main__":
    unittest.main()
