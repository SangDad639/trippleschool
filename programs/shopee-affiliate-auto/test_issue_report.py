"""Problem reports in the sold build: scrubbed, read by the person, never sent to Codex. Local only."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import incidents
import issue_report as ir

TASK = {"id": "a" * 32, "stage": "search"}


def never(*args, **kwargs):
    raise AssertionError("the sold build must not ask Codex or run a program")


class ScrubTests(unittest.TestCase):
    def test_personal_data_and_secrets_are_removed(self):
        raw = ("ส่งถึง somchai.k@gmail.com โทร 081-234-5678 หรือ +66 81 234 5678 "
               "ลิงก์ https://s.shopee.co.th/AbCd123?uid=998877665&token=xyz "
               r"ไฟล์ C:\Users\Somchai Jaidee\AppData\Local\Google\Chrome\User Data\Default\Cookies "
               "Authorization: Bearer abc.def.ghi password=hunter2hunter2 "
               "jwt eyJhbGciOiJIUzI1NiJ9.eyJ1c2VySWQiOjQyfQ.c2lnbmF0dXJlLXZhbHVl "
               "key sk-ant-REDACTEDREDACTEDREDACTED ip 203.150.10.22 "
               "page 1234567890123 device R58M123ABC เพจ ร้านป้าแดง")
        out = ir.scrub(raw, extra=("R58M123ABC", "ร้านป้าแดง"))
        for secret in ("somchai", "081-234-5678", "81 234 5678", "AbCd123", "998877665", "xyz", "Somchai Jaidee",
                       "AppData", "abc.def.ghi", "hunter2", "eyJhbGci", "sk-ant", "203.150.10.22",
                       "1234567890123", "R58M123ABC", "ร้านป้าแดง"):
            self.assertNotIn(secret, out, secret)
        self.assertIn("https://s.shopee.co.th/…", out)
        self.assertIn("Cookies", out)       # the file name says what failed; the folder said who
        self.assertEqual(ir.scrub(out), out, "scrubbing twice changes nothing")

    def test_every_cookie_on_a_header_line_is_hidden(self):
        out = ir.scrub("Cookie: SID=abc; HSID=def; SSID=ghi\nต่อ")
        for value in ("abc", "def", "ghi"):
            self.assertNotIn(value, out)
        self.assertTrue(out.endswith("\nต่อ"))

    def test_the_windows_account_name_is_hidden_everywhere(self):
        with patch.dict("os.environ", {"USERNAME": "Somchai"}):
            self.assertNotIn("Somchai", ir.scrub("เครื่องของ Somchai เปิดไม่ได้"))

    def test_ordinary_problem_words_stay_readable(self):
        text = "Shopee Affiliate Auto 0.1.0\nงาน " + "a" * 32 + " ขั้น search\nปัญหา RuntimeError token expired"
        self.assertEqual(ir.scrub(text), text)


class DraftTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_one_draft_per_problem_and_nothing_private_is_kept(self):
        first = ir.draft(self.root, TASK, "RuntimeError", detail="เปิด https://x.example/secret?a=1 ไม่ได้")
        second = ir.draft(self.root, TASK, "RuntimeError")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual([p.name for p in (self.root / "issues").iterdir()], [first["id"] + ".json"])
        self.assertEqual(first["status"], "draft")
        self.assertIn("ปัญหา RuntimeError", first["text"])
        self.assertNotIn("secret?a=1", first["text"])
        self.assertNotEqual(ir.draft(self.root, TASK, "TimeoutError")["id"], first["id"])

    def test_nothing_is_sent_until_a_channel_exists(self):
        item = ir.draft(self.root, TASK, "RuntimeError")
        with self.assertRaisesRegex(ValueError, "ยังไม่เปิดรับรายงาน"):
            ir.send(self.root, item["id"], ir.digest(item["text"]))
        self.assertEqual(ir.drafts(self.root)[0]["status"], "draft")

    def test_only_the_text_the_person_read_is_sent(self):
        item = ir.draft(self.root, TASK, "RuntimeError")
        transport = Mock()
        with self.assertRaisesRegex(ValueError, "อ่านรายงานอีกครั้ง"):
            ir.send(self.root, item["id"], "0" * 64, transport)
        transport.assert_not_called()
        ir.send(self.root, item["id"], ir.digest(item["text"]), transport)
        self.assertEqual(transport.call_args.args[0]["text"], item["text"])
        self.assertEqual(ir.drafts(self.root), [])
        with self.assertRaisesRegex(ValueError, "ส่งหรือลบไปแล้ว"):
            ir.send(self.root, item["id"], ir.digest(item["text"]), transport)

    def test_a_failed_send_keeps_the_draft(self):
        item = ir.draft(self.root, TASK, "RuntimeError")
        with self.assertRaisesRegex(ValueError, "ส่งรายงานไม่สำเร็จ"):
            ir.send(self.root, item["id"], ir.digest(item["text"]), Mock(side_effect=OSError("offline")))
        self.assertEqual(len(ir.drafts(self.root)), 1)

    def test_an_edit_is_scrubbed_again_and_a_discard_empties_the_text(self):
        item = ir.draft(self.root, TASK, "RuntimeError")
        edited = ir.edit(self.root, item["id"], "กดแล้วค้าง ติดต่อ me@hotmail.com")
        self.assertNotIn("me@hotmail.com", edited["text"])
        ir.discard(self.root, item["id"])
        saved = json.loads((self.root / "issues" / (item["id"] + ".json")).read_text(encoding="utf-8"))
        self.assertEqual((saved["status"], saved["text"]), ("discarded", ""))
        with self.assertRaisesRegex(ValueError, "ไม่พบรายงาน"):
            ir.edit(self.root, "../../start", "x")

    def test_screen_contract(self):
        server = Mock()
        server.engine.root = self.root
        item = ir.draft(self.root, TASK, "RuntimeError")
        shown = ir.public(server, {})["issues"]
        self.assertEqual([i["id"] for i in shown], [item["id"]])
        self.assertEqual(shown[0]["reviewed"], ir.digest(item["text"]))
        self.assertEqual(set(ir.ACTIONS), {"issueEdit", "issueSend", "issueDiscard"})
        with self.assertRaisesRegex(ValueError, "ยังไม่เปิดรับรายงาน"):
            ir.ACTIONS["issueSend"](server, {"id": item["id"], "reviewed": shown[0]["reviewed"]})


class SoldBuildIncidentTests(unittest.TestCase):
    def test_only_the_developer_folder_counts_as_development(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            self.assertFalse(incidents.development_checkout(app))
            (app / "dev.py").write_text("", encoding="utf-8")
            self.assertTrue(incidents.development_checkout(app))
            (app / "build.json").write_text('{"edition": "sold"}', encoding="utf-8")
            self.assertFalse(incidents.development_checkout(app))
            (app / "build.json").write_text("broken", encoding="utf-8")
            self.assertFalse(incidents.development_checkout(app))

    def test_sold_build_drafts_a_report_and_never_asks_codex(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(incidents, "development_checkout", return_value=False), \
                patch.object(incidents.shutil, "which", side_effect=never), \
                patch.object(incidents, "latest_thread", side_effect=never), \
                patch.object(incidents.subprocess, "run", side_effect=never):
            incidents.report(folder, TASK, "RuntimeError", "0" * 32)
            incidents.report(folder, TASK, "RuntimeError", "0" * 32)
            self.assertEqual(len(ir.drafts(folder)), 1)
            self.assertFalse((Path(folder) / "tasks").exists(), "no Codex repair note is written")

    def test_this_checkout_is_still_development(self):
        self.assertTrue(incidents.development_checkout())


if __name__ == "__main__":
    unittest.main()
