"""Words written by strangers reach the AI, and its answer is posted: it may only write, and never a link or a key."""
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest import mock

import ai
import codex_cli
import creative_plan
from errors import ServiceError
from posted_text import has_key, has_link, without_links

FEATURES = """shell_tool                               stable             true
unified_exec                             stable             true
view_image                               stable             true
plugins                                  stable             true
goals                                    removed            false
apps                                     stable             true
"""
OPTIONS = """      --web-search <MODE>
      --no-subagents
      --ignore-user-config
          Do not load `$CODEX_HOME/config.toml`; auth still uses `CODEX_HOME`
      --ignore-rules
"""


class WriteOnlyTests(unittest.TestCase):
    def test_every_tool_this_version_knows_is_closed(self):
        words = codex_cli.write_only(FEATURES, OPTIONS)
        closed = [words[i + 1] for i, word in enumerate(words) if word == "--disable"]
        self.assertEqual(closed, ["shell_tool", "unified_exec", "view_image", "apps", "plugins"])
        self.assertIn("--ignore-user-config", words)
        self.assertEqual(words[words.index("--web-search") + 1], "disabled")

    def test_a_version_that_cannot_close_the_command_tool_is_not_used(self):
        self.assertIsNone(codex_cli.write_only(FEATURES.replace("shell_tool", "other_tool"), OPTIONS))
        self.assertIsNone(codex_cli.write_only(FEATURES, OPTIONS.replace("--ignore-user-config", "--else")))
        self.assertIsNone(codex_cli.write_only("", ""))

    def _limits(self, *answers):
        """``limits`` for a Codex that gives these answers, one after another."""
        codex_cli._limits_of.cache_clear()
        self.addCleanup(codex_cli._limits_of.cache_clear)
        given = [subprocess.CompletedProcess([], code, text.encode(), b"") for code, text in answers]
        with mock.patch.object(codex_cli.subprocess, "run", side_effect=given) as run:
            try:
                return codex_cli.limits(__file__), run
            except OSError as err:
                return err, run

    OFF = FEATURES.replace("shell_tool                               stable             true",
                           "shell_tool                               stable             false")

    def test_codex_is_asked_whether_the_command_tool_is_really_off(self):
        words, run = self._limits((0, FEATURES), (0, OPTIONS), (0, self.OFF))
        self.assertIn("shell_tool", words)
        self.assertEqual(run.call_args.args[0][1:5], ["features", "list", "--disable", "shell_tool"])
        self.assertIsNone(self._limits((0, FEATURES), (0, OPTIONS), (0, FEATURES))[0])

    def test_a_codex_that_did_not_answer_is_not_an_old_one_and_is_asked_again(self):
        for silent in ((1, ""), (0, ""), (1, FEATURES)):
            self.assertIsInstance(self._limits(silent)[0], OSError)
        codex_cli._limits_of.cache_clear()
        answers = [subprocess.CompletedProcess([], code, text.encode(), b"") for code, text in
                   ((1, ""), (0, "nothing known"), (0, OPTIONS), (0, FEATURES), (0, OPTIONS), (0, self.OFF))]
        with mock.patch.object(codex_cli.subprocess, "run", side_effect=answers):
            with self.assertRaises(OSError):
                codex_cli.limits(__file__)
            self.assertIsNone(codex_cli.limits(__file__))
            self.assertIsNotNone(codex_cli.limits(__file__))

    def test_a_codex_that_does_not_know_the_words_is_an_old_one(self):
        self.assertIsNone(self._limits((2, ""))[0])
        self.assertIsNone(self._limits((0, FEATURES), (0, OPTIONS), (2, ""))[0])

    def _status(self, said, limiter):
        answer = subprocess.CompletedProcess([], 1 if "Not" in said else 0, said.encode(), b"")
        with mock.patch.object(codex_cli, "find", return_value="codex"):
            return codex_cli.status(lambda *a, **k: answer, limiter)

    def test_signed_out_is_said_even_when_the_tools_cannot_be_checked(self):
        silent = mock.Mock(side_effect=OSError("busy"))
        self.assertEqual(self._status("Not logged in", silent)["note"], codex_cli.SIGNED_OUT)
        found = self._status("Logged in using ChatGPT", silent)
        self.assertEqual((found["signedIn"], found["note"]), (None, codex_cli.UNKNOWN))
        self.assertTrue(self._status("Logged in using ChatGPT", lambda cli: None)["outdated"])
        self.assertTrue(self._status("Logged in using ChatGPT", lambda cli: ("x",))["signedIn"])

    def test_writing_waits_and_tries_again_when_codex_does_not_answer(self):
        with mock.patch.object(ai, "_under_test", return_value=False), \
                mock.patch.object(codex_cli, "find", return_value="codex"), \
                mock.patch.object(codex_cli, "limits", side_effect=OSError("busy")), \
                self.assertRaises(ServiceError) as caught:
            ai.cli_json({"task": "x"}, ".")
        self.assertEqual(caught.exception.kind, "technical")

    def _run(self, limits):
        asked = []

        def run(command, data, folder, limit=0):
            asked.append((command, folder, sorted(Path(folder).iterdir())))
            Path(command[command.index("-o") + 1]).write_text(json.dumps({"ok": 1}), "utf8")
            return 0, ""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(ai, "_under_test", return_value=False), \
                mock.patch.object(codex_cli, "find", return_value="codex"), \
                mock.patch.object(codex_cli, "limits", return_value=limits), mock.patch.object(ai, "run_limited", run):
            return ai.cli_json({"task": "x"}, folder), asked

    def test_the_question_is_asked_with_the_tools_closed_from_an_empty_folder(self):
        answer, [(command, folder, inside)] = self._run(("--ignore-user-config", "--disable", "shell_tool"))
        self.assertEqual(answer, {"ok": 1})
        self.assertEqual(command[command.index("--disable") + 1], "shell_tool")
        self.assertEqual(inside, [])
        self.assertNotEqual(Path(folder).resolve(), Path(ai.__file__).resolve().parent)

    def test_an_old_codex_is_never_asked(self):
        with self.assertRaises(ServiceError) as caught:
            self._run(None)
        self.assertEqual((caught.exception.kind, caught.exception.account), ("login", "codex"))
        self.assertIn("รุ่นล่าสุด", str(caught.exception))

    def test_the_setup_page_says_an_old_codex_must_be_updated(self):
        import readiness
        with mock.patch.object(codex_cli, "status", return_value=dict(installed=True, signedIn=False, outdated=True,
                                                                      note=codex_cli.OUTDATED)):
            found = readiness._codex()
        self.assertFalse(found["ok"])
        self.assertEqual(found["fix"]["action"], "tab:help")


class PostedTextTests(unittest.TestCase):
    PRODUCT = dict(name="แก้วเก็บความเย็น www.evil.com 600 มล.", price=199)

    def _errors(self, text, product=None):
        return creative_plan.fact_errors(text, product or dict(name="แก้วน้ำ", price=199), "แคปชัน fb")

    def test_a_link_inside_the_products_own_name_is_refused(self):
        self.assertTrue(self._errors("แนะนำ " + self.PRODUCT["name"], self.PRODUCT))

    def test_the_ai_gets_the_name_without_the_link_and_may_use_that(self):
        facts = creative_plan._facts(dict(product=self.PRODUCT))
        self.assertEqual(facts["name"], "แก้วเก็บความเย็น 600 มล.")
        self.assertEqual(self._errors("แนะนำ " + facts["name"], self.PRODUCT), [])

    def test_web_addresses_with_any_ending(self):
        for text in ("ดู evil-shop.xyz/abc", "ที่evil.comจ้า", "t.me/abc", "กด bit.ly/2xyz", "http://1.2.3.4/a", "shop.example/a1"):
            self.assertTrue(self._errors(text), text)

    def test_ordinary_names_are_not_web_addresses(self):
        for text in ("Dr.Jill เซรั่ม", "St.Ives 1.5L No.1", "Mr.Muscle/สูตรใหม่", "USB3.0/2.0", "e.l.f. ลิป", "ver.2/3 ชิ้น"):
            self.assertEqual(self._errors(text), [], text)

    def test_text_that_looks_like_a_key_is_never_posted(self):
        for text in ("sk-proj-abcdefgh123", "eyJhbGciOiJIUzI1NiJ9", "a1b2c3d4e5f6a7b8c9d0a1b2c3d4e5f6"):
            self.assertTrue(self._errors("ของดี " + text), text)
        for text in ("#ShopeeAffiliateของดีบอกต่อ #แก้วเก็บความเย็น", "rose-gold-stainless-steel-600ml",
                     "sk-gaming-headset", "sk-ii-essence-2024", "gho-st-mask-2024",
                     "iPhone11/12/13/14/15ProMax/16Plus", "USB-C-to-Lightning-Fast-Charging-Cable-2m",
                     "#iPhone16ProMaxSiliconeCaseMagSafe2026", "DC12V-24V-36V-48V-5A-10A-20A-30A"):
            self.assertEqual(self._errors(text), [], text)


class AddressTests(unittest.TestCase):
    ADDRESSES = ("mysite.ai", "evil.to", "x.pro", "lin.bio", "go.sh", "shop。com", "shop．com", "ｅｖｉｌ．ｃｏｍ", "ร้าน.ไทย", "evil.ไทย",
                 "ร้านดี.com", "ร้านดีมาก.คอม", "ร้านดี.co.th", "münchen.de", "evil.xn--p1ai", "192.168.1.1/x", "Evil.Com", "EVIL.SHOP",
                 "Evil.Store/abc", "Evil.De/abc", "Is.Gd/abc", "Rb.Gy/a", "Bit.Ly/abc", "1688.com", "my_shop.com", "evil.com.Buy",
                 "foo.in.th", "s.shopee", "evil.id", "evil.us", "evil.pw", "evil.in/abc", "evil.win", "evil.best", "evil.beauty")
    NAMES = ("Size.XL/XXL", "Ver.Pro/Max", "Air.Pro/2", "Ver.TH/EN", "Size.th 36-40", "Dr.CC", "Mr.Me", "K.Me", "Smile.Club", "Scrub.Co",
             "Sound.Pro/Mini", "J.CC/02", "2 in 1.Top", "great.Store", "10.cm", "500.ml", "size.cm", "L.A.Girl", "1.5/2.0 นิ้ว", "Dr.G",
             "a.m./p.m.", "Mrs.Potato", "ดร.สมชาย", "iPad Gen.10/11")

    def test_addresses_are_found_however_they_are_written(self):
        for text in self.ADDRESSES:
            for posted in (f"ดูที่ {text} นะ", f"ดูที่{text}"):
                self.assertTrue(has_link(posted), posted)

    def test_dots_in_ordinary_names_are_not_addresses(self):
        for text in self.NAMES:
            self.assertFalse(has_link(f"เคส {text} สีดำ"), text)

    def test_a_template_may_not_hold_an_address_written_like_a_name(self):
        self.assertTrue(has_link("แวะ Evil.Store นะ", strict=True))
        self.assertFalse(has_link("รุ่น Dr.CC ไซซ์ Size.XL", strict=True))

    def test_a_product_name_loses_its_address_but_never_its_words(self):
        for name, kept in {"แก้ว www.evil.com 600 มล.": "แก้ว 600 มล.", "เคส Air.Pro/2": "เคส Air Pro/2", "Smile.Club": "Smile Club",
                           "Dr.CC เซรั่ม": "Dr.CC เซรั่ม", "www.evil.com": "www evil com", "รองเท้า Size.th 36-40": "รองเท้า Size th 36-40",
                           "กระเป๋า color.red/blue": "กระเป๋า color red/blue", "สาย 1.2m.usb/type-c": "สาย 1.2m usb/type-c",
                           "ดร.สมชาย ครีม 5.5 กรัม": "ดร.สมชาย ครีม 5.5 กรัม", "ก.ไทย.ไทย": "ก ไทย ไทย", "St.Com": "St Com",
                           "evil.newending": "evil newending"}.items():
            self.assertEqual(without_links(name), kept)
        for text in self.ADDRESSES + self.NAMES:
            for name in (text, f"เคส {text}", f"{text} สีดำ"):
                cleaned = without_links(name)
                self.assertTrue(cleaned)
                self.assertFalse(has_link(cleaned), cleaned)
        self.assertEqual(without_links(None), "")

    def test_a_very_long_text_is_read_at_once(self):
        began = time.monotonic()
        for text in ("a" * 100_000, "a." * 50_000, "a.b/" * 25_000, "-" * 100_000, "1," * 50_000, "a1" * 50_000, "www." * 25_000,
                     "sk-" * 30_000, "A.Bb" * 25_000):
            has_link(text), has_key(text), without_links(text)
            creative_plan.fact_errors(text, dict(name="แก้วน้ำ", price=199), "แคปชัน fb")
        self.assertLess(time.monotonic() - began, 10)

    def test_a_script_line_far_over_the_limit_is_refused(self):
        plan, errors = creative_plan.check(dict(parts=["a." * 5_000]), dict(product=dict(name="แก้วน้ำ", price=199), config={}))
        self.assertTrue(any("600" in error for error in errors), errors)
        self.assertEqual(plan["parts"], [])

    def test_a_style_of_the_wrong_kind_is_an_error_like_any_other(self):
        for style in (["review"], {"id": "review"}, 3):
            plan, errors = creative_plan.check(dict(style=style), dict(product=dict(name="แก้วน้ำ"), config={}))
            self.assertIsNone(plan["style"])
            self.assertTrue(any(error.startswith("style") for error in errors))

    def test_a_scene_may_name_a_product_that_looks_like_a_code(self):
        name = "a1b2c3d4e5f6a7b8c9d0a1b2c3d4e5f6"
        _, errors = creative_plan.check(dict(scene=f"วาง {name} บนโต๊ะ", presenter="มือถือสินค้า"), dict(product=dict(name=name), config={}))
        self.assertFalse([error for error in errors if error.startswith("scene")], errors)


if __name__ == "__main__":
    unittest.main()
