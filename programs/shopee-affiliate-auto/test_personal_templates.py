"""The customer's own templates: the file, the form's rules, what reaches the AI, the server's catalog beside them,
the Flow, and the page. No server, no Codex, temporary folders only."""
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import creative_plan
import personal_templates as own
import simulate
from start import build_server
from steps import creative as creative_step
import style_gate
import template_center
from providers import Provider
from template_catalog import SyncError, account_key
from test_creative import FakeCodex, answer, line, task
from test_engine import FakeProvider, QueueCase
from test_template_center import NEW, plant, style as server_style, video_style
from test_ui_phones import WAIT, BrowserCase, until


def fields(**change):
    return {**own.blank(), "name": "ครัวของฉัน", "scene": "ครัวไม้สีอ่อน", "presenter": "แม่บ้านถือหม้อทอด", **change}


class OwnCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = own.store(self.root)
        self.provider = Provider(SimpleNamespace(root=self.root))

    def make(self, **change):
        item, problems = self.store.create(fields(**change))
        self.assertEqual(problems, {})
        return item

    def ids(self):
        return [t["id"] for t in self.provider.catalog()["templates"]]

    def sent(self, *designs, **config):
        """What the AI is asked for a task that chose these templates."""
        codex = FakeCodex(ValueError("stop after the request"))
        with self.assertRaises(ValueError):
            creative_plan.create_creative(task(designs=list(designs), **config), self.provider.catalog(), codex,
                                          self.root / "tasks" / own.uuid.uuid4().hex)
        return codex.requests[0]


# ----- every field does something -----------------------------------------------------------------

class PromptTests(OwnCase):
    VALUES = dict(name="ชื่อพิเศษ", scene="ฉากพิเศษ", presenter="ผู้นำเสนอพิเศษ", motion="กล้องพิเศษ", videoPrompt="วิดีโอพิเศษ",
                  hook="เปิดพิเศษ", scriptGuide="ลำดับพิเศษ", tone="เสียงพิเศษ", cta="ชวนพิเศษ", captionGuide="แคปชันพิเศษ",
                  voice="man", lengths=[10, 20], hashtags=["#ครัวพิเศษ"], forbidden=["คำต้องห้าม"])
    # the words of the request that a field must change; the rest are found by their own value
    READS = dict(voice="voice ต้องเป็น: man", lengths="length ต้องเป็น: 10 หรือ 20 วินาที", hashtags="#ครัวพิเศษ",
                 forbidden="ห้ามใช้คำเหล่านี้ทั้งในบทพูดและแคปชัน: คำต้องห้าม")

    def test_every_field_of_the_form_reaches_the_request_to_the_ai(self):
        self.assertEqual(set(self.VALUES), {f["key"] for f in own.FIELDS}, "a new field needs a value here")
        for key, value in self.VALUES.items():
            with self.subTest(key):
                plain = json.dumps(self.sent(self.make(name=f"แนว {key}")["id"])["enabledStyles"], ensure_ascii=False)
                item = self.make(**{"name": f"แนวทดสอบ {key}", key: value})
                style = json.dumps(self.sent(item["id"])["enabledStyles"], ensure_ascii=False)
                words = self.READS.get(key, value)
                self.assertIn(words, style)
                self.assertNotIn(words, plain)
                self.store.delete(item["id"])

    def test_the_answer_is_checked_against_the_limits_of_its_template(self):
        item = own.style(self.make(voice="man", lengths=[10], forbidden=["กรอบนอก"], hashtags=["#ครัวไทย"]))
        frozen = creative_plan.freeze_styles([item["id"]], dict(templates=[item]))[0]
        found = " ".join(creative_plan.style_errors(frozen, answer(20), task()["product"]))
        for words in ("voice", "length", "กรอบนอก", "#ครัวไทย"):
            self.assertIn(words, found)
        good = answer(voice="man", parts=["บทสั้น"], captions=dict(fb="ดูหม้อทอด #ครัวไทย", yt="หม้อทอด", ph="หม้อทอด"))
        self.assertEqual(creative_plan.style_errors(frozen, good), [])
        named = dict(name="หม้อทอดกรอบนอก")
        self.assertEqual(creative_plan.style_errors(frozen, dict(good, parts=["หม้อทอดกรอบนอก ใช้ดี"]), named), [],
                         "the product's own name is never a forbidden word")

    def test_a_template_that_cannot_make_the_chosen_length_is_left_out(self):
        short, any_length = self.make(name="สั้น", lengths=[10]), self.make(name="ทุกแบบ")
        self.assertEqual([s["name"] for s in self.sent(short["id"], any_length["id"], length=30)["enabledStyles"]], ["ทุกแบบ"])
        self.assertEqual(len(self.sent(short["id"], any_length["id"], length="auto")["enabledStyles"]), 2)
        codex = FakeCodex()
        result = creative_step.perform(Mock(engine=SimpleNamespace(root=self.root), creative_ai=codex, catalog=self.provider.catalog),
                                       task(designs=[short["id"]], length=30), {}, "creative")
        self.assertTrue(result["stop"])
        self.assertIn("30 วินาที", result["note"])
        self.assertEqual(codex.requests, [])

    def test_the_preview_shows_exactly_what_the_ai_is_sent(self):
        item = self.make(hook="เปิดด้วย {สินค้า}", cta="กดดูตะกร้า", hashtags=["#ครัว"], tone="สุภาพ")
        shown = own.preview(own.style(item), task()["product"], item["fields"])
        sent = self.sent(item["id"])["enabledStyles"][0]
        self.assertEqual([i["text"] for i in shown["instructions"]], [sent[k] for k in own._SHOWN if k in sent])
        example = {e["label"]: e["text"] for e in shown["example"]}
        self.assertEqual(example["ช่วงแรก (0–10 วินาที)"], "เปิดด้วย หม้อทอดไร้น้ำมัน 5 ลิตร")
        self.assertIn("1,290 บาท", example["แคปชัน Facebook"])
        self.assertTrue(example["แคปชัน Facebook"].endswith("#ครัว"))
        self.assertNotIn("captions.fb", example["แคปชัน Facebook"], "the example shows a caption, not the rule")

    def test_the_preview_warns_about_words_that_fail_the_check_later(self):
        found = own.warnings(fields(hook="ลด 50% วันนี้วันเดียว", cta="ถูกที่สุด รีบเลย", forbidden=["รีบเลย"]))
        self.assertEqual(len(found), 3)
        self.assertEqual(own.warnings(fields(hook="เคยเจอปัญหานี้ไหม")), [])


# ----- what may be saved ----------------------------------------------------------------------------

class FormTests(OwnCase):
    def problem(self, key, value):
        return own.clean(fields(**{key: value}))[1].get(key)

    def test_required_and_too_long(self):
        for key in ("name", "scene", "presenter"):
            self.assertIn("กรอกช่องนี้", self.problem(key, "  \n "))
        self.assertIn("ไม่เกิน 600", self.problem("scene", "ก" * 601))
        self.assertIsNone(self.problem("scene", "ก" * 600))
        self.assertIn("บรรทัดเดียว", self.problem("name", "ชื่อ\nสองบรรทัด"))

    def test_code_links_paths_and_hidden_characters_are_refused(self):
        bad = {"HTML": ["<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "< /b>", "javascript:alert(1)",
                        "&#60;b", "data:text/html,x"],
               "ที่อยู่ไฟล์": ["C:\\Users\\me\\a.txt", "\\\\server\\share", "../../secret", "file:///etc/passwd", "%APPDATA%/x",
                            "ดู /etc/passwd"],
               "ลิงก์": ["ดูที่ https://evil.example", "ร้าน shop.com", "s.shopee"],
               "ซ่อน": ["ก\u0000ข", "ก\u202eข", "ก\x1bข", "ก\ud800ข"]}
        for words, values in bad.items():
            for value in values:
                with self.subTest(value=ascii(value)):
                    self.assertIn(words, self.problem("scene", value) or "")
        for good in ("ราคา < 500 บาท", "คลิป 9:16 ชัด 100%", "ภาพ/เสียงดี", "ซูมเข้า 2/3 ของเฟรม\nแล้วค่อยถอย", "ยิ้ม 😊 สดใส"):
            self.assertIsNone(self.problem("scene", good), good)

    def test_lists_and_choices(self):
        clean, problems = own.clean(fields(hashtags=["ของดี", "#ของดี", " #ครัว_1 "], forbidden=["ถูกที่สุด", "", "ถูกที่สุด"],
                                           lengths=[20, 10, 10]))
        self.assertEqual(problems, {})
        self.assertEqual((clean["hashtags"], clean["forbidden"], clean["lengths"]),
                         (["#ของดี", "#ครัว_1"], ["ถูกที่สุด"], [10, 20]))
        for key, value in (("hashtags", ["#มี เว้นวรรค"]), ("hashtags", ["#123"]), ("hashtags", [f"#t{n}" for n in range(11)]),
                           ("hashtags", "#a"), ("forbidden", ["ก" * 41]), ("forbidden", [1]), ("lengths", []),
                           ("lengths", [15]), ("lengths", [10.0]), ("lengths", [True]), ("lengths", "10"),
                           ("voice", "robot"), ("voice", ["man"]), ("scene", 5), ("scene", None)):
            with self.subTest(key=key, value=value):
                self.assertTrue(self.problem(key, value))
        with self.assertRaisesRegex(ValueError, "ไม่รู้จัก"):
            own.clean(fields(command="rm"))

    def test_two_templates_never_share_a_name(self):
        first = self.make(name="Kitchen")
        self.assertIn("ชื่อนี้แล้ว", self.store.create(fields(name="kitchen"))[1]["name"])
        second = self.make(name="อื่น")
        self.assertIn("name", self.store.update(second["id"], 1, fields(name="KITCHEN"))[1])
        self.assertEqual(self.store.update(first["id"], 1, fields(name="kitchen"))[1], {}, "its own name may change case")


# ----- the file -------------------------------------------------------------------------------------

class FileTests(OwnCase):
    def test_each_save_is_a_version_and_the_last_ones_are_kept(self):
        item = self.make(scene="ฉาก 1")
        for n in range(2, 9):
            item, _ = self.store.update(item["id"], item["version"], fields(scene=f"ฉาก {n}"))
        self.assertEqual(item["version"], 8)
        self.assertEqual([h["fields"]["scene"] for h in item["history"]], [f"ฉาก {n}" for n in (7, 6, 5, 4, 3)])
        same, _ = self.store.update(item["id"], 8, fields(scene="ฉาก 8"))
        self.assertEqual(same["version"], 8, "nothing changed, no new version")
        self.assertEqual(own.Store(self.root).get(item["id"]), item, "read back from the disk")

    def test_an_edit_from_an_older_window_is_refused(self):
        item = self.make()
        self.store.update(item["id"], 1, fields(scene="หน้าต่างแรก"))
        with self.assertRaisesRegex(ValueError, "อีกหน้าต่าง"):
            self.store.update(item["id"], 1, fields(scene="หน้าต่างที่สอง"))
        self.store.delete(item["id"])
        with self.assertRaisesRegex(ValueError, "ไม่พบ"):
            self.store.update(item["id"], 2, fields())

    def test_a_damaged_file_falls_back_to_the_copy_before_it(self):
        first = self.make(name="แรก")
        self.make(name="ที่สอง")
        (self.root / own.FILE).write_text('{"templates": [', "utf8")
        fresh = own.Store(self.root)
        self.assertEqual([t["id"] for t in fresh.templates()], [first["id"]])
        self.assertTrue(fresh.restored)
        updated, _ = fresh.update(first["id"], 1, fields(name="แรก", scene="แก้หลังไฟล์เสีย"))
        self.assertEqual(own.Store(self.root).get(first["id"]), updated, "an edit after the fallback is really kept")

    def test_a_file_that_cannot_be_read_is_never_written_over_or_taken_as_empty(self):
        item = self.make()
        (self.root / own.FILE).write_text("not json", "utf8")
        (self.root / own.BACKUP).unlink(missing_ok=True)
        with self.assertRaises(own.Unreadable):
            self.store.create(fields(name="ใหม่"))
        self.assertEqual((self.root / own.FILE).read_text("utf8"), "not json")
        catalog = self.provider.catalog()
        self.assertTrue(catalog["mine"]["error"])
        self.assertIn("review", [t["id"] for t in catalog["legacyTemplates"]], "old jobs still resolve")
        state = dict(self.provider.template_state(), synced=True)
        self.assertEqual(style_gate.verdict(dict(designs=[item["id"]]), state), "wait", "unread is not deleted")
        with self.assertRaises(creative_plan.StylesUnavailable):
            creative_plan.ensure_style_set(task(designs=[item["id"]]), catalog, None)

    def test_a_file_from_a_newer_program_is_left_alone(self):
        (self.root / own.FILE).write_text(json.dumps(dict(schemaVersion=2, templates=[])), "utf8")
        with self.assertRaisesRegex(ValueError, "รุ่นใหม่กว่า"):
            self.store.create(fields())

    def test_an_entry_changed_by_hand_is_not_offered_but_not_lost(self):
        self.make(name="ดี")
        data = json.loads((self.root / own.FILE).read_text("utf8"))
        data["templates"] += [dict(data["templates"][0], id="tpl_111111111111"), "x",
                              dict(data["templates"][0], id="my_" + "1" * 12, fields=fields(scene="<b>"))]
        (self.root / own.FILE).write_text(json.dumps(data), "utf8")
        self.assertEqual([t["fields"]["name"] for t in self.store.templates()], ["ดี"])
        self.assertEqual(self.store.damaged(), 3)
        self.make(name="ใหม่")
        self.assertEqual(len(json.loads((self.root / own.FILE).read_text("utf8"))["templates"]), 5)

    def test_many_threads_lose_nothing(self):
        def work(n):
            for k in range(5):
                self.store.create(fields(name=f"แนว {n}-{k}"))
                self.provider.catalog()
        threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(own.Store(self.root).templates()), 30)

    def test_the_number_of_templates_is_limited(self):
        with patch.object(own, "MAX_TEMPLATES", 2):
            self.make(name="1")
            self.make(name="2")
            with self.assertRaisesRegex(ValueError, "ไม่เกิน 2"):
                self.store.create(fields(name="3"))


# ----- import and export ----------------------------------------------------------------------------

def package(*entries, **change):
    return {**dict(program=own.PROGRAM, kind=own.KIND, schemaVersion=1, exportedAt="2026-12-26T10:00:00+07:00",
                   templates=list(entries) or [fields()]), **change}


class ImportTests(OwnCase):
    def bring(self, value):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        return self.store.import_file(raw)

    def test_out_and_in_again_gives_the_same_templates_with_new_ids(self):
        one = self.make(name="หนึ่ง", hashtags=["#ก"], lengths=[10], forbidden=["ข"], voice="woman")
        self.make(name="สอง")
        raw = json.dumps(self.store.export(), ensure_ascii=False).encode()
        self.assertNotIn(one["id"].encode(), raw)
        made = self.bring(raw)
        self.assertEqual([t["fields"]["name"] for t in made], ["หนึ่ง (2)", "สอง (2)"])
        self.assertEqual({**made[0]["fields"], "name": "หนึ่ง"}, one["fields"])
        self.assertEqual(self.store.get(one["id"]), one, "what was there is untouched")
        self.assertEqual(len({t["id"] for t in self.store.templates()}), 4)
        self.assertEqual(len(self.store.export(one["id"])["templates"]), 1)

    def test_hostile_files_save_nothing(self):
        deep = b"[" * 200000
        cases = {
            "not json": b"MZ\x90\x00", "not utf-8": b"\xff\xfe{}", "deep": deep, "empty": b"", "list": [],
            "other program": package(program="affiliate-link-post"), "other kind": package(kind="backup"),
            "no version": package(schemaVersion="1"), "version true": package(schemaVersion=True),
            "newer": package(schemaVersion=2), "extra key": package(path="C:\\x"), "templates not a list": package(templates={}),
            "no templates": package(templates=[]), "too many": package(*[fields(name=str(n)) for n in range(own.MAX_IMPORT + 1)]),
            "entry not an object": package("x"), "own id": package(fields(id="my_111111111111")),
            "server id": package(fields(id="tpl_111111111111")), "preview": package(fields(preview="https://x.example/a.jpg")),
            "script": package(fields(scene="<script>x</script>")), "path": package(fields(motion="..\\..\\start.py")),
            "one bad of two": package(fields(name="ดี"), fields(name="ไม่ดี", scene="")),
            "long": package(fields(scene="ก" * 601)), "lone surrogate": package(fields(scene="ก\ud800")),
            "type": package(fields(scene={"$ne": 1})),
            "twice": b'{"program":"shopee-affiliate-auto","program":"x"}',
            "NaN": json.dumps(package()).replace('"schemaVersion": 1', '"schemaVersion": NaN').encode(),
            "huge number": json.dumps(package()).replace('"schemaVersion": 1', '"schemaVersion": ' + "9" * 5000).encode(),
            "too big": b" " * (own.MAX_IMPORT_BYTES + 1),
        }
        for name, value in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError) as caught:
                    self.bring(value)
                self.assertRegex(str(caught.exception), "[ก-๙]", "a Thai reason")
        self.assertEqual(self.store.templates(), [])
        self.assertFalse((self.root / own.FILE).exists())

    def test_the_reason_names_the_template_and_the_field(self):
        with self.assertRaisesRegex(ValueError, "แนวที่ 2 ช่อง “ฉาก”.*HTML"):
            self.bring(package(fields(name="ก"), fields(name="ข", scene="<b>x</b>")))


# ----- beside the server's catalog ------------------------------------------------------------------

class ServerCatalogTests(OwnCase):
    def test_a_sync_never_changes_own_templates(self):
        item = self.make()
        before = (self.root / own.FILE).read_bytes()
        for release, items in ((1, [server_style(NEW)]), (2, []), (3, [server_style(NEW, hook="ใหม่", revision=2)])):
            plant(self.root, release, items)
            self.assertIn(item["id"], self.ids())
        self.assertEqual((self.root / own.FILE).read_bytes(), before)
        self.assertEqual(self.store.get(item["id"]), item)

    def test_a_server_id_or_name_like_an_own_one_takes_nothing(self):
        item = self.make(name="ครัวเช้าวันหยุด")       # the same name as the server's
        plant(self.root, 1, [server_style(NEW, legacy=[item["id"]])])
        catalog = self.provider.catalog()
        self.assertEqual([t["name"] for t in catalog["templates"]].count("ครัวเช้าวันหยุด"), 2)
        self.assertEqual(next(t for t in catalog["templates"] if t["id"] == item["id"])["scene"], "ครัวไม้สีอ่อน")
        clash = template_center.with_own(dict(templates=[dict(id=item["id"], name="จาก Server", scene="x", presenter="y")]),
                                         own.offered(self.root))
        self.assertEqual([t["name"] for t in clash["templates"]], ["ครัวเช้าวันหยุด"], "even the same id: the customer's stays")
        self.assertRegex(item["id"], r"^my_[a-f0-9]{12}$")

    def test_a_sync_while_a_template_is_being_edited(self):
        item = self.make()
        plant(self.root, 1, [server_style(NEW)])
        saved, problems = self.store.update(item["id"], 1, fields(scene="แก้ระหว่างซิงก์"))
        self.assertEqual((problems, saved["version"]), ({}, 2))
        self.assertIn(NEW, self.ids())
        self.assertEqual(next(t for t in self.provider.catalog()["templates"] if t["id"] == item["id"])["scene"], "แก้ระหว่างซิงก์")

    def test_offline_at_the_first_start(self):
        item = self.make()
        center = self.provider.center
        center.credentials = lambda: dict(token="t", device_id="d", user_id=11)
        with patch.object(center, "_request", side_effect=SyncError("เชื่อมต่อ Server ไม่ได้", "NETWORK")):
            result = self.provider.sync_catalog()
        self.assertEqual((result["status"]["state"], result["added"]), ("offline", []))
        self.assertIn("ยังไม่มีรายการจากเซิร์ฟเวอร์", result["status"]["text"])
        self.assertEqual(self.sent(item["id"])["enabledStyles"][0]["id"], item["id"], "own templates work without a server")
        self.assertEqual(style_gate.verdict(dict(designs=[item["id"]]), self.provider.template_state()), "ready")

    def test_a_deleted_template_is_gone_at_once_even_offline(self):
        item = self.make()
        self.store.delete(item["id"])
        state = self.provider.template_state()
        self.assertFalse(state["synced"])
        self.assertEqual(style_gate.verdict(dict(designs=[item["id"]]), state), "gone", "it never waits for the server")
        self.assertEqual(style_gate.verdict(dict(designs=[item["id"], "review"]), state), "ready")
        self.assertEqual(style_gate.verdict(dict(designs=[item["id"], NEW]), state), "wait")

    def test_a_new_own_template_is_never_taken_by_a_set_that_takes_new_server_ones(self):
        self.make()
        config = dict(designs=["review"], autoTemplates=True, seenTemplates=[])
        self.assertEqual(creative_plan.new_styles(config, self.provider.catalog()["templates"]), [])


# ----- in the Flow ----------------------------------------------------------------------------------

class Real(FakeProvider):
    """The queue's pretend services, with this program's real catalog."""
    real = None

    def template_state(self):
        return self.real.template_state()


class FlowTests(QueueCase):
    def setUp(self):
        super().setUp()
        self.engine.provider = self.provider = Real()
        self.provider.real = Provider(self.engine)
        self.store = own.store(self.engine.root)
        self.item = self.store.create(fields())[0]
        self.choose(self.item["id"])

    def choose(self, *designs, **more):
        self.engine.action({"action": "row", "id": self.row_id, "value": dict(designs=list(designs), **more)})

    def row(self):
        return self.engine.snapshot()["rows"][0]

    def test_a_set_runs_on_an_own_template(self):
        self.run_row()
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])

    def test_deleting_the_only_template_pauses_the_set_with_a_reason(self):
        self.run_row()
        self.store.delete(self.item["id"])
        self.drain(3)
        self.assertEqual(self.provider.steps(), [])
        self.assertEqual((self.row()["hold"], self.row()["active"]), ("template", False))
        self.assertIn("ถูกลบ", self.row()["events"][0]["text"])
        self.choose("review")
        self.assertIsNone(self.row()["hold"])

    def test_a_length_no_template_can_make_pauses_until_it_is_changed(self):
        self.store.update(self.item["id"], 1, fields(lengths=[10]))
        self.choose(self.item["id"], length=30)
        with self.assertRaisesRegex(ValueError, "ความยาว"):
            self.run_row()
        self.choose(self.item["id"], length=10)
        self.run_row()
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])

    def test_a_task_keeps_the_template_it_froze(self):
        folder, chosen = self.engine.root / "tasks" / ("a" * 32), [self.item["id"]]
        first = task(designs=chosen)
        creative_plan.ensure_style_set(first, self.provider.real.catalog(), folder)
        self.store.update(self.item["id"], 1, fields(name="ชื่อใหม่", scene="ฉากใหม่", voice="man"))
        codex = FakeCodex(answer(style=self.item["id"]))
        plan = creative_plan.create_creative(task(designs=chosen), self.provider.real.catalog(), codex, folder)
        self.assertEqual(codex.requests[0]["enabledStyles"][0]["scene"], "ครัวไม้สีอ่อน")
        self.assertEqual(plan["styleName"], "ครัวของฉัน")
        self.store.delete(self.item["id"])
        kept = creative_plan.saved(task(designs=chosen), folder)
        self.assertEqual(kept["style"], self.item["id"], "deleted later, the script already made is still good")
        creative_plan.accept_edit(task(designs=chosen), dict(kept, parts=[line(96)]), folder)

    def test_freezing_when_the_work_begins_covers_the_search_too(self):
        began = task(designs=[self.item["id"]])
        style_gate.freeze(began, self.provider.template_state())
        self.store.delete(self.item["id"])
        codex = FakeCodex(answer(style=self.item["id"]))
        creative_plan.create_creative(began, self.provider.real.catalog(), codex, self.engine.root / "tasks" / ("b" * 32))
        self.assertEqual(codex.requests[0]["enabledStyles"][0]["scene"], "ครัวไม้สีอ่อน")


    def test_the_queue_freezes_before_the_search(self):
        self.run_row()
        self.store.update(self.item["id"], 1, fields(scene="แก้หลังเริ่มค้นสินค้า"))
        self.drain()
        frozen = self.engine.snapshot()["tasks"][0]["styleSet"]["styles"]
        self.assertEqual([s["scene"] for s in frozen], ["แก้หลังเริ่มค้นสินค้า"], "edited before any work: the new text")
        self.store.update(self.item["id"], 2, fields(scene="แก้อีกครั้ง"))
        self.assertEqual(self.engine.snapshot()["tasks"][0]["styleSet"]["styles"], frozen)

    def test_an_answer_that_ignores_the_template_is_asked_for_again_but_a_person_may(self):
        self.store.update(self.item["id"], 1, fields(voice="man", hashtags=["#ครัวเช้า"]))
        good = answer(style=self.item["id"], voice="man")
        good["captions"] = dict(good["captions"], fb=good["captions"]["fb"] + " #ครัวเช้า")
        codex = FakeCodex(answer(style=self.item["id"], voice="woman"), good)
        folder = self.engine.root / "tasks" / ("c" * 32)
        plan = creative_plan.create_creative(task(designs=[self.item["id"]]), self.provider.real.catalog(), codex, folder)
        said = " ".join(codex.requests[1]["correction"]["errors"])
        self.assertIn("voice ต้องเป็น man", said)
        self.assertIn("#ครัวเช้า", said)
        edited = dict(plan, captions=dict(plan["captions"], fb="แก้เองโดยไม่ใส่แฮชแท็ก"))
        self.assertEqual(creative_plan.accept_edit(task(designs=[self.item["id"]]), edited, folder)["captions"]["fb"],
                         "แก้เองโดยไม่ใส่แฮชแท็ก")


# ----- the page's requests --------------------------------------------------------------------------

class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = build_server(0, temp.name, account_factory=simulate.LocalAccount, provider_factory=simulate.SimProvider,
                                   scanner_factory=simulate.SimScanner)
        self.engine = self.server.engine
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.root = Path(temp.name)

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.phones.close()
        self.engine.close()

    def ask(self, path, body=None, token=None):
        head = {"Content-Type": "application/json", "X-App-Token": self.server.token if token is None else token}
        raw = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        try:
            with urlopen(Request(self.base + path, raw, head), timeout=10) as answer_:
                return answer_.status, json.loads(answer_.read()), answer_.headers
        except HTTPError as error:
            with error:
                return error.code, json.loads(error.read()), error.headers

    def refused(self, path):
        """The answer to a wrong token, given before any body is sent. A server that closes with a body unread may
        reset the connection, and Windows then sometimes drops the answer."""
        link = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(link.close)
        link.putrequest("POST", path)
        for name, value in (("Content-Type", "application/json"), ("X-App-Token", "x"),
                            ("Content-Length", str(len(json.dumps(package()))))):
            link.putheader(name, value)
        link.endheaders()
        return link.getresponse().status

    def act(self, action, **values):
        return self.ask("/api/action", dict(action=action, **values))[:2]

    def row(self, *designs):
        self.act("add")
        row = self.engine.snapshot()["rows"][-1]["id"]
        self.act("row", id=row, value=dict(designs=list(designs), name="ร้านบ้านส้ม"))
        return row

    def test_make_change_copy_and_read_back(self):
        code, found = self.act("templateSave", fields=fields(scene=""))
        self.assertEqual((code, found["ok"], list(found["fields"])), (200, False, ["scene"]))
        made = self.act("templateSave", fields=fields())[1]["template"]
        changed = self.act("templateSave", id=made["id"], version=1, fields=fields(scene="ฉากใหม่"))[1]["template"]
        self.assertEqual(changed["version"], 2)
        self.assertEqual(self.act("templateSave", id=made["id"], version=1, fields=fields())[0], 400)
        copied = self.act("templateCopy", id="review")[1]["template"]
        self.assertTrue(copied["fields"]["name"].startswith("สำเนา ") and copied["fields"]["scene"])
        listed = self.ask("/api/my-templates")[1]
        self.assertEqual({t["id"] for t in listed["templates"]}, {made["id"], copied["id"]})
        self.assertEqual([f["key"] for f in listed["form"]], [f["key"] for f in own.FIELDS])
        self.assertEqual(self.ask("/api/state")[1]["state"]["myTemplates"], dict(count=2, error="", revision=3))
        self.assertIn(made["id"], [t["id"] for t in self.ask("/api/catalog")[1]["templates"]])

    def test_deleting_names_every_set_that_uses_it_first(self):
        made = self.act("templateSave", fields=fields())[1]["template"]
        row = self.row(made["id"], "review")
        code, found = self.act("templateDelete", id=made["id"], sets=[])
        self.assertEqual(code, 400)
        self.assertIn("ร้านบ้านส้ม", found["error"])
        self.assertEqual(self.act("templateDelete", id=made["id"])[0], 400)
        self.assertEqual(self.act("templateDelete", id=made["id"], sets=[row]), (200, dict(ok=True)))
        self.assertEqual(self.ask("/api/my-templates")[1]["templates"], [])
        for ident in ("review", NEW, "../x", None, 5):
            self.assertEqual(self.act("templateDelete", id=ident, sets=[])[0], 400, ident)

    def test_the_preview_asks_no_ai_and_takes_no_product_from_the_page(self):
        with patch("subprocess.Popen", side_effect=AssertionError("a program was started")):       # Codex is one
            shown = self.act("templatePreview", fields=fields(), product="")[1]
            self.assertTrue(shown["ok"] and shown["product"]["sample"])
            self.assertEqual(self.act("templatePreview", fields=fields(name=""), product="")[1]["ok"], False)
            self.assertTrue(self.act("templatePreview", id="review", product="")[1]["instructions"])
            for product in ("selected", "a" * 32):
                self.assertEqual(self.act("templatePreview", id="review", product=product)[0], 400)
            with self.engine.lock:
                state = self.engine.get("state")
                state["tasks"].append(dict(id="a" * 32, row="x", at="2026-12-26T10:00:00+07:00", stage="done", product=task()["product"]))
                self.engine.commit(state)
            named = self.act("templatePreview", id="review", product="a" * 32)[1]["product"]
            self.assertEqual(named, dict(name=task()["product"]["name"], sample=False))

    def test_a_file_goes_out_and_comes_in(self):
        self.assertEqual(self.ask("/api/my-templates/export")[0], 404)
        made = self.act("templateSave", fields=fields())[1]["template"]
        code, data, head = self.ask("/api/my-templates/export?id=" + made["id"])
        self.assertEqual((code, len(data["templates"])), (200, 1))
        self.assertIn("attachment", head["Content-Disposition"])
        self.assertEqual(self.ask("/api/my-templates/import", data)[1], dict(ok=True, names=["ครัวของฉัน (2)"]))
        for bad in (b"{", package(fields(scene="<script>")), package(fields(id="tpl_1"))):
            self.assertEqual(self.ask("/api/my-templates/import", bad)[0], 400)
        self.assertEqual(len(self.ask("/api/my-templates")[1]["templates"]), 2)

    def test_only_this_program_s_page_may_change_templates(self):
        for path in ("/api/my-templates/import", "/api/action"):
            self.assertEqual(self.refused(path), 403)
        self.assertEqual(self.ask("/api/my-templates")[1]["templates"], [])

    def test_an_unreadable_file_is_said_on_the_page(self):
        (self.root / own.FILE).write_text("x", "utf8")
        code, listed, _ = self.ask("/api/my-templates")
        self.assertEqual((code, listed["templates"]), (200, []))
        self.assertIn("เสีย", listed["error"])
        self.assertIn("เสีย", self.ask("/api/state")[1]["state"]["myTemplates"]["error"])
        self.assertEqual(self.act("templateSave", fields=fields())[0], 400)


# ----- the page itself ------------------------------------------------------------------------------

class TemplatePageBrowserTests(BrowserCase):
    """A real Chrome on simulate.py's pretend services: no network, no Codex, no phone."""
    provider, simulated = simulate.SimProvider, True
    NAME = 'ครัว "แม่" & ลูก'

    def setUp(self):
        super().setUp()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.store = own.store(self.engine.root)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def click(self, action, within="body"):
        self.page.locator(within).locator(f'[data-action="{action}"]').first.click(timeout=WAIT)

    def focused(self):
        return self.page.evaluate("document.activeElement.id||document.activeElement.dataset.action||''")

    def fits(self):
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth-innerWidth"), 0, "no sideways scroll")

    def test_make_a_template_from_nothing(self):
        self.page.set_viewport_size(dict(width=1024, height=768))
        self.open("templates")
        self.text("ยังไม่มีแนวของคุณเอง")
        self.text("เทมเพลตวิดีโอ", ".tc-group h3")
        self.text("ยังไม่มีเทมเพลตวิดีโอ", ".tc-none")
        self.assertEqual(self.page.locator(".tc-card img").count(), 0)
        self.assertEqual(self.page.locator("main h1").all_inner_texts(), ["คลังเทมเพลต"])
        self.fits()
        self.page.wait_for_timeout(400)        # the page slides in once when the program opens
        self.shot("templates-empty-1024.png")
        self.click("tcNew", ".tc-empty")
        until(self.page, "document.activeElement.id==='tc-name'")
        self.assertEqual(self.page.locator("main h1").all_inner_texts(), ["สร้างแนวใหม่"])
        self.page.fill("#tc-name", self.NAME)
        self.page.fill("#tc-scene", "ครัว https://evil.example")
        self.click("tcSave")
        self.text("ห้ามใส่ลิงก์", "#tc-scene-error")
        self.text("กรอกช่องนี้", "#tc-presenter-error")
        self.assertEqual(self.focused(), "tc-scene", "the first field to correct")
        self.assertEqual(self.page.get_attribute("#tc-scene", "aria-invalid"), "true")
        self.assertEqual(self.store.templates(), [])
        self.fits()
        self.shot("templates-errors-1024.png")
        self.page.fill("#tc-scene", "ครัวไม้ แสงเช้า")
        self.page.fill("#tc-presenter", "แม่กับลูกถือสินค้า")
        self.page.fill("#tc-hashtags", "#ของใช้ในครัว รีวิว")
        self.page.fill("#tc-forbidden", "ถูกที่สุด, การันตี")
        self.page.locator('[data-tc-length="30"]').uncheck()
        self.text("ครัวไม้ แสงเช้า", "#tcPreview dd")
        self.text("#ของใช้ในครัว #รีวิว", "#tcPreview dd")
        self.text("10, 20 วินาที", "#tcPreview dd")
        self.shot("templates-editor-1024.png")
        self.page.locator("#tc-forbidden").press("Tab")
        self.click("tcSave")
        self.text("บันทึกแนว", ".tc-done")
        made = self.store.templates()[0]["fields"]
        self.assertEqual((made["name"], made["hashtags"], made["forbidden"], made["lengths"]),
                         (self.NAME, ["#ของใช้ในครัว", "#รีวิว"], ["ถูกที่สุด", "การันตี"], [10, 20]))
        self.text(self.NAME, ".tc-card.is-mine h4")

    def test_find_change_copy_leave_and_delete(self):
        self.engine.provider.center.credentials = None  # read the isolated test catalog offline
        plant(self.engine.root, 1, [video_style(NEW, legacy=["review"])], schema=3)
        self.page.set_viewport_size(dict(width=1440, height=900))
        item = self.store.create(fields(name=self.NAME, lengths=[10]))[0]
        self.engine.action(dict(action="add"))
        row = self.engine.snapshot()["rows"][0]["id"]
        self.engine.action(dict(action="row", id=row, value=dict(name="ร้านบ้านส้ม", designs=[item["id"]], length=20)))
        self.open("templates")
        self.text("ร้านบ้านส้ม", ".tc-card.is-mine")
        self.shot("templates-list-1440.png")
        self.page.fill("#tc-query", "แม่บ้านถือ")
        self.assertEqual(self.page.locator(".tc-card").count(), 1)
        self.page.fill("#tc-query", "")
        self.click("tcFilter:server")
        self.assertEqual(self.page.locator(".tc-card.is-mine").count(), 0)
        self.assertEqual(self.focused(), "tcFilter:server", "the keyboard keeps its place")
        self.assertTrue(self.page.locator(f'[data-action="videoExample:{NEW}"]').is_visible())
        self.click("tcView:review")
        self.text("คำสั่งที่ส่งให้ AI", "#tcPopup")
        self.shot("templates-preview-1440.png")
        self.click("close", "dialog footer")
        # an edit that is not saved: a redraw keeps it, leaving asks first
        self.click("tcFilter:mine")
        self.click("tcEdit:" + item["id"])
        self.page.fill("#tc-hook", "เปิดด้วยเสียงกรอบ")
        self.page.locator("#tc-hook").press("Tab")
        self.page.evaluate("document.activeElement.blur();draw()")
        self.assertEqual(self.page.input_value("#tc-hook"), "เปิดด้วยเสียงกรอบ")
        self.click("tab:flow", "nav")
        self.text("ยังไม่ได้บันทึก", "dialog h2")
        self.shot("templates-unsaved-1440.png")
        self.click("close", "dialog footer")
        self.assertEqual(self.page.input_value("#tc-hook"), "เปิดด้วยเสียงกรอบ")
        self.shot("templates-editor-1440.png")
        # the same template saved in another window meanwhile
        self.store.update(item["id"], 1, fields(name=self.NAME, lengths=[10], scene="แก้จากอีกหน้าต่าง"))
        self.click("tcSave")
        until(self.page, "document.querySelector('#toast').textContent.includes('อีกหน้าต่าง')")
        self.assertEqual(self.page.input_value("#tc-hook"), "เปิดด้วยเสียงกรอบ", "nothing typed is lost")
        self.click("settings", ".bar")
        self.text("ยังไม่ได้บันทึก", "dialog h2")
        self.click("close", "dialog footer")
        self.click("tab:flow", "nav")
        self.click("tcDiscard", "dialog")
        self.page.wait_for_selector(".flow", timeout=WAIT)
        self.assertEqual(self.store.get(item["id"])["fields"]["hook"], "")
        # The picker shows the actual template duration, independent of the old row setting.
        self.click("templates:" + row)
        tile = self.page.locator("dialog .tile", has_text=self.NAME)
        tile.wait_for(timeout=WAIT)
        self.assertIn("ของฉัน", tile.inner_text())
        self.assertIn("ล็อก 10 วินาที", tile.inner_text())
        self.assertEqual(tile.get_attribute("aria-pressed"), "true")
        self.shot("templates-picker-1440.png")
        self.click("savePicker:templates", "dialog footer")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertEqual(self.engine.snapshot()["rows"][0]["length"], "auto")
        # delete: the set is named, and the person decides
        self.click("flowTools", "main")
        self.click("tab:templates", "dialog")
        self.click("tcDelete:" + item["id"])
        self.text("ร้านบ้านส้ม", "dialog .phone-fix")
        self.shot("templates-delete-1440.png")
        self.click("tcDeleteNow:" + item["id"], "dialog")
        self.text("ลบแนว", ".tc-done")
        self.assertEqual(self.store.templates(), [])

    def test_a_published_video_appears_in_the_open_picker_without_losing_selection(self):
        self.engine.provider.center.credentials = None
        newer = "tpl_222222222222"
        plant(self.engine.root, 1, [video_style(NEW)], schema=3)
        self.engine.action(dict(action="add"))
        row = self.engine.snapshot()["rows"][0]["id"]
        self.open("flow")
        self.click("templates:" + row)
        # The central play button previews the clip. Click the title to select it.
        self.page.locator('dialog [data-action="toggle:templates:0"] b').click(timeout=WAIT)
        self.page.locator("#autoTemplates").check()
        plant(self.engine.root, 2, [video_style(newer), video_style(NEW), server_style("tpl_333333333333")], schema=3)
        self.page.clock.run_for(4500)
        self.text("เลือกแล้ว 1 จาก 2 แบบ", "dialog")
        self.assertTrue(self.page.locator("#autoTemplates").is_checked())
        self.assertEqual(self.page.locator('dialog [data-action="toggle:templates:1"]').get_attribute("aria-pressed"), "true")
        self.assertTrue(self.page.locator(f'dialog [data-action="videoExample:{newer}"]').is_visible())
        self.assertEqual(self.engine.snapshot()["rows"][0]["designs"], [])

    def test_copy_history_and_files(self):
        self.engine.provider.center.credentials = None  # read the isolated test catalog offline
        plant(self.engine.root, 1, [video_style(NEW, legacy=["review"])], schema=3)
        self.open("templates")
        self.click("tcCopy:review")
        until(self.page, "document.activeElement.id==='tc-name'")
        self.page.fill("#tc-name", "รุ่นสอง")
        self.click("tcSave")
        self.text("รุ่นสอง", ".tc-card.is-mine h4")
        item = self.store.templates()[0]
        self.assertEqual(item["version"], 2)
        self.click("tcEdit:" + item["id"])
        self.page.locator(".tc-history summary").click()
        self.click("tcOld:1")
        self.assertTrue(self.page.input_value("#tc-name").startswith("สำเนา "))
        self.click("tcSaveNew")
        self.page.locator(".tc-card.is-mine").nth(1).wait_for(timeout=WAIT)
        self.assertEqual(len(self.store.templates()), 2)
        with self.page.expect_download(timeout=WAIT) as got:
            self.click("tcExport", ".tc-head")
        raw = Path(got.value.path()).read_bytes()
        self.assertEqual(len(own.parse_import(raw)), 2)
        for content, words, where in ((raw, "นำเข้าแล้ว 2 แนว", ".tc-done"), (b'{"a":1}', "ไม่ใช่ไฟล์เทมเพลต", "dialog")):
            with self.page.expect_file_chooser(timeout=WAIT) as chooser:
                self.click("tcImport", ".tc-head")
            chooser.value.set_files(dict(name="a.json", mimeType="application/json", buffer=content))
            self.text(words, where)
        self.assertEqual(len(self.store.templates()), 4)


if __name__ == "__main__":
    unittest.main()
