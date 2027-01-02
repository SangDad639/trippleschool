"""The script and captions: checked against the product, never a promotion or a link. Fake Codex only."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import creative_plan
from errors import ServiceError
from steps import creative as creative_step

PRODUCT = dict(name="หม้อทอดไร้น้ำมัน 5 ลิตร", price=1290, priceMax=1290, rating=4.8, sold=3200, shop="ร้านครัวดี",
               image="https://down-th.img.susercontent.com/file/abc", url="https://shopee.co.th/product/1/2")
CATALOG = dict(templates=[], styles=[dict(name="เพื่อนบอกต่อ", text="ใครกำลังหา{สินค้า} ลองดูตัวนี้ก่อนนะ"),
                                    dict(name="ชี้เป้าโปร", text="ชี้เป้าดีล {สินค้า} กดดูเงื่อนไขโปรที่ร้านเลย")])
_NO_AI = patch.dict(os.environ, {"SHOPEE_AUTO_NO_AI": "1"})


def setUpModule():
    _NO_AI.start()      # nothing in these tests may reach the real Codex


def tearDownModule():
    _NO_AI.stop()


_WORDS = "หม้อทอดใบนี้ใช้ง่ายมาก ทำความสะอาดก็ไว ทอดไก่ได้กรอบนอกนุ่มใน "


def line(count, tail=""):
    """A Thai line of about ``count`` said characters, ending with ``tail``."""
    text = ""
    while creative_plan.said(text + tail) < count:
        text += _WORDS
    while creative_plan.said(text + tail) > count:
        text = text[:-1]
    return (text.strip() + " " + tail).strip()


def answer(length=10, **change):
    parts = {10: [line(95)], 20: [line(138, "และที่เด็ดกว่านั้นคือ"), line(112)],
             30: [line(138, "และที่เด็ดกว่านั้นคือ"), line(138, "แล้วอีกจุดที่ดีมากคือ"), line(112)]}[length]
    value = dict(style="review", scene="มุมครัวที่สะอาด แสงจากหน้าต่าง", presenter="ผู้หญิงถือหม้อทอดใกล้กล้อง",
                 voice="woman", length=length, parts=parts,
                 captions=dict(fb="ใครกำลังหาหม้อทอดไร้น้ำมัน 5 ลิตร ลองดูตัวนี้ก่อนนะ ราคา 1,290 บาท (ลิงก์ Affiliate)",
                               yt="หม้อทอดไร้น้ำมัน 5 ลิตร ใช้ง่าย #shorts", ph="หม้อทอดไร้น้ำมัน 5 ลิตร ใช้ง่าย ล้างง่าย"))
    value.update(change)
    return value


def task(**config):
    base = dict(designs=["review", "minimal"], length="auto", custom="", styles=["เพื่อนบอกต่อ"])
    base.update(config)
    return dict(id="a" * 32, design="review", style="เพื่อนบอกต่อ", product=dict(PRODUCT), config=base)


class FakeCodex:
    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request, folder):
        self.requests.append(json.loads(json.dumps(request)))
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class CreativeCase(unittest.TestCase):
    def test_old_product_request_and_caption_have_no_price_or_stock_claims(self):
        job = task()
        job["product"]["fallbackSource"] = "reserve"
        self.assertNotIn("price", creative_plan._facts(job))
        for text in ("ราคา 1,290 บาท", "มีสต็อกพร้อมส่ง", "เหลือเพียง 3 ชิ้น"):
            self.assertTrue(creative_plan.fact_errors(text, job["product"], "บทพูด"))
        self.assertFalse(creative_plan.fact_errors("แวะดูรายละเอียดที่ร้านได้เลย", job["product"], "แคปชัน"))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "tasks" / ("a" * 32)

    def create(self, codex, t=None):
        return creative_plan.create_creative(t or task(), CATALOG, codex, self.folder)


class PlanTests(CreativeCase):
    def test_a_good_plan_is_taken_on_the_first_answer_with_its_evidence(self):
        codex = FakeCodex(answer())
        plan = self.create(codex)
        self.assertEqual(len(codex.requests), 1)
        self.assertEqual((plan["style"], plan["length"], len(plan["parts"])), ("review", 10, 1))
        self.assertEqual(set(plan["captions"]), {"fb", "yt", "ph"})
        self.assertEqual(plan["hash"], creative_plan.fingerprint(plan))
        request = codex.requests[0]
        self.assertEqual([s["id"] for s in request["enabledStyles"]], ["review", "minimal"])
        self.assertEqual(request["promotionFacts"], [])
        self.assertNotIn("rate", request["product"], "commission is not a shopper fact")
        evidence = json.loads((self.folder / "creative-validation.json").read_text("utf8"))
        self.assertTrue(evidence["accepted"])
        self.assertTrue((self.folder / "creative.json").is_file())

    def test_an_invented_promotion_is_sent_back_once_and_the_fix_is_kept(self):
        bad = answer(captions=dict(answer()["captions"], fb="ลด 50% วันนี้วันเดียว ส่งฟรีทั่วไทย หม้อทอดไร้น้ำมัน 5 ลิตร"))
        codex = FakeCodex(bad, answer())
        plan = self.create(codex)
        self.assertEqual(len(codex.requests), 2)
        self.assertTrue(any("โปรโมชัน" in e for e in codex.requests[1]["correction"]["errors"]))
        self.assertNotIn("ส่งฟรี", plan["captions"]["fb"])

    def test_a_promotion_that_survives_the_correction_round_is_rejected(self):
        bad = answer(parts=[line(80, "แถมฟรีของแถมเพียบ")])
        codex = FakeCodex(bad, bad, answer())
        with self.assertRaises(creative_plan.CreativeRejected):
            self.create(codex)
        self.assertEqual(len(codex.requests), 2, "only one correction round")
        self.assertFalse((self.folder / "creative.json").exists())
        evidence = json.loads((self.folder / "creative-validation.json").read_text("utf8"))
        self.assertFalse(evidence["accepted"])
        self.assertEqual(len(evidence["attempts"]), 2)

    def test_links_wrong_prices_ratings_and_claims_are_caught(self):
        cases = {
            "ลิงก์": dict(captions=dict(answer()["captions"], ph="ดูที่ https://s.shopee.co.th/abc")),
            "ราคา": dict(captions=dict(answer()["captions"], yt="หม้อทอดไร้น้ำมัน 990 บาท")),
            "คะแนน": dict(captions=dict(answer()["captions"], ph="รีวิว 5 ดาว หม้อทอดไร้น้ำมัน")),
            "ยอดขาย": dict(captions=dict(answer()["captions"], ph="ขายแล้ว 5 หมื่นชิ้น หม้อทอด")),
            "รับประกัน": dict(parts=[line(80, "รับประกัน 2 ปี")]),
        }
        for word, change in cases.items():
            with self.subTest(word):
                _, errors = creative_plan.check(answer(**change), task())
                self.assertTrue(errors, word)

    def test_a_product_name_with_sales_words_and_the_real_price_pass(self):
        t = task()
        t["product"]["name"] = "หม้อทอด ส่งฟรี ลด 50%"
        plan, errors = creative_plan.check(answer(captions=dict(answer()["captions"], ph="หม้อทอด ส่งฟรี ลด 50% ราคา 1290 บาท")), t)
        self.assertEqual(errors, [])

    def test_only_an_enabled_style_and_the_chosen_length_are_accepted(self):
        _, errors = creative_plan.check(answer(style="warehouse"), task())
        self.assertTrue(any("style" in e for e in errors))
        _, errors = creative_plan.check(answer(length=10), task(length=20))
        self.assertTrue(any("length" in e for e in errors))
        _, errors = creative_plan.check(answer(length=20), task(length=20))
        self.assertEqual(errors, [])

    def test_parts_follow_the_ten_second_clips(self):
        _, errors = creative_plan.check(answer(length=20, parts=[line(95)]), task())
        self.assertTrue(any("2 ช่วง" in e for e in errors))
        _, errors = creative_plan.check(answer(parts=[line(40)]), task())
        self.assertTrue(any("สั้นเกิน" in e for e in errors))
        _, errors = creative_plan.check(answer(parts=[line(160)]), task())
        self.assertTrue(any("เกิน 10 วินาที" in e for e in errors))

    def test_a_part_that_must_run_on_gets_a_bridge_phrase(self):
        value = answer(length=20)
        value["parts"][0] = line(130)
        plan, errors = creative_plan.check(value, task())
        self.assertEqual(errors, [])
        self.assertTrue(creative_plan.ends_on_bridge(plan["parts"][0]))
        self.assertFalse(creative_plan.ends_on_bridge(plan["parts"][1]))

    def test_codex_running_out_reaches_the_queue_as_a_codex_hold(self):
        codex = FakeCodex(ServiceError("credit", "โควตา Codex หมด", account="codex"))
        with self.assertRaises(ServiceError) as caught:
            self.create(codex)
        self.assertEqual(caught.exception.account, "codex")


class EditTests(CreativeCase):
    def test_a_person_edit_is_checked_by_the_same_rules(self):
        with self.assertRaises(ValueError):
            creative_plan.accept_edit(task(), answer(captions=dict(answer()["captions"], fb="โค้ดส่วนลด 100 บาท")),
                                      self.folder)
        plan = creative_plan.accept_edit(task(), answer(), self.folder)
        self.assertEqual(plan["source"], "person")
        self.assertEqual(creative_plan.saved(task(), self.folder)["hash"], plan["hash"])


class StepTests(CreativeCase):
    def provider(self, codex):
        engine = Mock()
        engine.root = self.folder.parent.parent
        return Mock(engine=engine, creative_ai=codex, catalog=lambda: CATALOG)

    def test_the_queue_step_returns_the_plan(self):
        result = creative_step.perform(self.provider(FakeCodex(answer())), task(), {}, "creative")
        self.assertEqual(result["creative"]["style"], "review")

    def test_an_answer_kept_before_a_crash_is_not_asked_for_again(self):
        self.create(FakeCodex(answer()))
        codex = FakeCodex()
        result = creative_step.perform(self.provider(codex), task(), {}, "creative")
        self.assertEqual(codex.requests, [])
        self.assertEqual(result["creative"]["length"], 10)

    def test_a_rejected_script_stops_the_task_for_a_person(self):
        bad = answer(captions=dict(answer()["captions"], fb="flash sale ถูกที่สุด"))
        result = creative_step.perform(self.provider(FakeCodex(bad, bad)), task(), {}, "creative")
        self.assertTrue(result["stop"])
        self.assertIn("หน้าทดลองสร้างคลิป", result["note"])

    def test_a_look_only_test_ends_with_its_product_and_asks_nothing(self):
        codex = FakeCodex()
        result = creative_step.perform(self.provider(codex), dict(task(), test=True, publish=False), {}, "creative")
        self.assertTrue(result["stop"])
        self.assertEqual(codex.requests, [])

    def test_with_no_ai_set_the_real_codex_is_never_called(self):
        provider = Mock(spec=["engine", "catalog"], engine=Mock(root=self.folder.parent.parent), catalog=lambda: CATALOG)
        with patch("ai.cli_json", side_effect=AssertionError("real Codex")) as real:
            with self.assertRaises(ServiceError) as caught:
                creative_step.perform(provider, task(), {}, "creative")
        self.assertTrue(caught.exception.nothing_sent)
        real.assert_not_called()

    def test_a_set_without_clip_styles_stops_without_asking(self):
        codex = FakeCodex()
        result = creative_step.perform(self.provider(codex), task(designs=[]), {}, "creative")
        self.assertTrue(result["stop"])
        self.assertEqual(codex.requests, [])


if __name__ == "__main__":
    unittest.main()
