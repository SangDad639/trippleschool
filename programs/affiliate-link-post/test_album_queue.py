"""คิว: รูปแบบต่อโพสต์ การตรึงเทมเพลตตอนเริ่มงาน เทมเพลตที่ถูกปิด และการแทรกงานระหว่างภาพ"""
from datetime import timedelta
import time
from unittest.mock import patch

from engine import launch_order, moment
from test_engine import FakeProvider, QueueTests as Base


class CatalogProvider(FakeProvider):
    def __init__(self):
        super().__init__()
        self.ids, self.central, self.synced, self.revision = ["a", "b"], ["a", "b"], True, 1
        self.album = []

    def template_state(self):
        return dict(ids=list(self.ids), central=list(self.central), synced=self.synced, album=list(self.album))

    def pin_template(self, design):
        if design not in self.ids: return None
        kind = dict(photoFormat="album") if design in self.album else {}
        return dict(designId=design, revision=self.revision, **kind)


class AlbumQueueTests(Base):
    for _name in [n for n in dir(Base) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def setUp(self):
        with patch("test_engine.FakeProvider", CatalogProvider):
            super().setUp()
        self.save(designs=["a"])

    def save(self, **value):
        self.engine.action(dict(action="row", id=self.row["id"], value=value))

    def start(self):
        self.engine.action(dict(action="test", id=self.row["id"]))

    def step(self):
        self.engine.tick()
        self.wait()
        return self.engine.snapshot()

    def albums(self, *ids):
        self.provider.album = list(ids)
        self.provider.ids = self.provider.central = ["a", "b", *ids]

    def test_format_defaults_to_single_and_follows_the_row(self):
        self.start()
        self.assertEqual(self.engine.snapshot()["tasks"][0]["format"], "single")
        self.albums("four")
        self.save(formats=["album"], designs=["a", "four"])
        state = self.step()
        self.assertEqual((state["tasks"][0]["format"], state["tasks"][0]["design"]), ("album", "four"),
                         "งานที่ยังไม่เริ่มใช้รูปแบบล่าสุดของ Row")

    def test_only_templates_of_the_row_format_are_drawn(self):
        self.albums("four")
        self.save(designs=["a", "four"])
        self.assertEqual(self.engine.template_pool(self.engine.snapshot()["rows"][0]), ["a"])
        self.save(formats=["album"])
        self.assertEqual(self.engine.template_pool(self.engine.snapshot()["rows"][0]), ["four"], "แบบของอีกชนิดยังถูกจำไว้ แต่ไม่ถูกสุ่ม")

    def test_row_without_a_template_of_its_format_cannot_start(self):
        self.albums("four")
        self.save(formats=["album"])
        with self.assertRaisesRegex(ValueError, "ชุด 4 ภาพอย่างน้อย 1"):
            self.start()

    def test_pin_of_the_other_format_waits_until_the_center_is_back(self):
        for broken in ("unsynced", "unreadable"):
            with self.subTest(broken):
                self.setUp()
                self.start()                               # ตรึงแบบภาพเดี่ยวไว้ แล้วเปลี่ยนเป็นชุด 4 ภาพ
                self.save(formats=["album"], designs=["a", "four"])
                self.provider.synced = False
                fail = OSError("ไฟล์ถูกใช้งานอยู่") if broken == "unreadable" else None
                with patch.object(self.provider, "template_state", side_effect=fail, return_value=self.provider.template_state()):
                    state = self.step()
                self.assertEqual((state["tasks"][0]["stage"], self.provider.calls), ("search", []))
                self.assertNotIn("hold", state["rows"][0])
                self.albums("four")
                self.provider.synced = True
                with self.engine.lock:
                    stored = self.engine.get("state")
                    stored["tasks"][0]["retryAt"] = 0
                    self.engine.commit(stored)
                task = self.step()["tasks"][0]
                self.assertEqual((task["format"], task["design"], task["templatePin"]["photoFormat"]), ("album", "four", "album"))

    def test_queued_task_can_move_to_an_auto_added_template_of_the_new_format(self):
        self.start()
        self.save(formats=["album"], autoTemplates=True, seenTemplates=["a", "b"])
        self.albums("new-album")
        state = self.step()
        self.assertNotIn("hold", state["rows"][0])
        self.assertEqual((state["tasks"][0]["format"], state["tasks"][0]["design"]), ("album", "new-album"))

    def test_row_saved_with_both_formats_becomes_single(self):
        with self.engine.lock:
            stored = self.engine.get("state")
            stored["rows"][0]["formats"] = ["single", "album"]
            self.engine.commit(stored)
        self.save(repeat=7)
        self.assertEqual(self.engine.snapshot()["rows"][0]["formats"], ["single"])

    def test_bad_formats_are_refused(self):
        for value in ([], ["unknown"], ["single", "album"], "album", None):
            with self.assertRaisesRegex(ValueError, "เลือกรูปแบบโพสต์"):
                self.save(formats=value)

    def test_queued_task_takes_the_latest_revision_only_until_it_starts(self):
        self.start()
        self.provider.revision = 2
        task = self.step()["tasks"][0]
        self.assertEqual((task["stage"], task["templatePin"]["revision"]), ("creative", 2))
        self.provider.revision = 3
        self.assertEqual(self.step()["tasks"][0]["templatePin"]["revision"], 2)

    def test_withdrawn_template_is_replaced_from_the_same_selection(self):
        self.save(designs=["a", "b"])
        with patch("engine.random.choice", side_effect=["a", "friend"]):
            self.start()
        self.provider.ids = ["b"]
        self.assertEqual(self.step()["tasks"][0]["design"], "b")

    def test_no_template_left_pauses_the_row_until_the_user_picks_again(self):
        self.start()
        self.provider.ids = ["b"]
        state = self.step()
        self.assertEqual((state["rows"][0]["hold"], state["tasks"][0]["stage"], self.provider.calls), ("template", "search", []))
        self.assertIn("เลือกเทมเพลตใหม่", state["rows"][0]["events"][0]["text"])
        self.save(designs=["b"])
        self.start()
        state = self.step()
        self.assertNotIn("hold", state["rows"][0])
        self.assertEqual((len(state["tasks"]), state["tasks"][0]["design"], state["tasks"][0]["stage"]), (1, "b", "creative"))

    def test_unreadable_center_keeps_the_pinned_template(self):
        self.start()
        self.provider.ids, self.provider.synced = [], False
        task = self.step()["tasks"][0]
        self.assertEqual((task["design"], task["stage"], task["templatePin"]["revision"]), ("a", "creative", 1))

    def test_central_template_under_an_old_id_is_not_replaced_by_the_bundled_one(self):
        self.start()
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"][0]["templatePin"] = dict(designId="a", source="template-center", revision=7)
            self.engine.commit(state)
        self.provider.synced = False      # คลังกลางอ่านไม่ได้ แต่รหัสเดิม "a" ยังมีของที่มากับโปรแกรม
        task = self.step()["tasks"][0]
        self.assertEqual((task["templatePin"]["revision"], task["templateLocked"], task["stage"]), (7, True, "creative"))

    def test_first_sync_not_finished_waits_instead_of_pausing_the_row(self):
        with patch.object(self.provider, "pin_template", return_value=None):
            self.start()
        self.provider.ids, self.provider.synced = [], False
        state = self.step()
        task = state["tasks"][0]
        self.assertNotIn("hold", state["rows"][0])
        self.assertEqual((task["stage"], task["design"], self.provider.calls), ("search", "a", []))
        self.assertIn("รอดึงเทมเพลตจาก Server", state["rows"][0]["events"][0]["text"])
        self.provider.ids, self.provider.synced = ["a"], True
        with self.engine.lock:
            stored = self.engine.get("state")
            stored["tasks"][0]["retryAt"] = 0
            self.engine.commit(stored)
        task = self.step()["tasks"][0]
        self.assertEqual((task["stage"], task["design"], task["templatePin"]["revision"]), ("creative", "a", 1))
        self.assertNotIn("waitingTemplates", task)

    def test_overdue_post_is_skipped_while_templates_are_missing(self):
        with patch.object(self.provider, "pin_template", return_value=None):
            self.start()
        self.provider.ids, self.provider.synced = [], False
        with self.engine.lock:
            stored = self.engine.get("state")
            stored["tasks"][0].update(test=False, at=(moment() - timedelta(minutes=1)).isoformat())
            stored["rows"][0]["active"] = True
            stored["rows"][0]["schedule"]["times"] = [(moment() - timedelta(hours=2)).strftime("%H:%M")]
            self.engine.commit(stored)
        state = self.step()
        self.assertEqual((state["tasks"][0]["stage"], self.provider.calls), ("cancelled", []))
        self.assertIn("ข้ามโพสต์", state["rows"][0]["events"][0]["text"])
        self.assertNotIn("hold", state["rows"][0])

    def test_new_templates_join_only_the_matching_format(self):
        self.save(autoTemplates=True, seenTemplates=["a", "b"])
        self.albums("new-album")
        self.provider.ids = self.provider.central = ["a", "b", "new", "new-album"]
        self.assertEqual(self.engine.template_pool(self.engine.snapshot()["rows"][0]), ["a", "new"])
        self.save(formats=["album"])
        self.assertEqual(self.engine.template_pool(self.engine.snapshot()["rows"][0]), ["new-album"])

    def test_catalog_file_error_does_not_stop_the_round(self):
        self.save(autoTemplates=True, seenTemplates=["a", "b"])
        self.start()
        with patch.object(self.provider, "template_state", side_effect=OSError("ไฟล์ถูกใช้งานอยู่")):
            self.assertEqual(self.engine.template_pool(self.engine.snapshot()["rows"][0]), ["a"])
            task = self.step()["tasks"][0]
        self.assertEqual((task["design"], task["stage"], task["templatePin"]["revision"]), ("a", "creative", 1))

    def test_new_central_templates_join_only_when_enabled(self):
        self.save(designs=["a"], seenTemplates=["a", "b"], autoTemplates=False)
        self.provider.ids = self.provider.central = ["a", "b", "new"]
        row = self.engine.snapshot()["rows"][0]
        self.assertEqual(self.engine.template_pool(row), ["a"])
        self.save(autoTemplates=True)
        row = self.engine.snapshot()["rows"][0]
        self.assertEqual(self.engine.template_pool(row), ["a", "new"], "แบบที่เห็นแล้วไม่เลือก (b) ต้องไม่ถูกใช้")

    def test_progress_note_is_shown_but_not_stored(self):
        self.start()
        with patch.object(self.provider, "perform", return_value=dict(stage="search", retryAt=0, shotsDone=1, note="สร้างภาพ 1 จาก 4 แล้ว")):
            state = self.step()
        self.assertEqual(state["rows"][0]["events"][0]["text"], "สร้างภาพ 1 จาก 4 แล้ว")
        self.assertNotIn("note", state["tasks"][0])

    def test_due_posts_go_before_the_next_photo(self):
        album = dict(id="1", stage="render", shotsDone=2)
        search, post = dict(id="2", stage="search"), dict(id="3", stage="publish")
        self.assertEqual([t["id"] for t in launch_order([album, search, post])], ["3", "1", "2"])
        plain = [dict(id="1", stage="render"), post]
        self.assertIs(launch_order(plain), plain, "ไม่มีชุดค้างอยู่ ลำดับเดิมทุกอย่าง")

    def test_another_row_posts_between_two_photos_of_an_album(self):
        self.start()
        with self.engine.lock:
            state = self.engine.get("state")
            first = state["tasks"][0]
            first.update(stage="render", format="album", shotsDone=1, templateLocked=True)
            other = dict(state["rows"][0], id="other", name="เพจสอง")
            state["rows"].append(other)
            state["tasks"].append(dict(first, id="b" * 32, key="k2", row="other", stage="publish", format="single", shotsDone=0))
            self.engine.commit(state)
        with patch.object(self.provider, "perform", side_effect=lambda t, s: self.provider.calls.append(t["stage"]) or
                          (dict(stage="render", retryAt=0, shotsDone=2) if t["stage"] == "render" else dict(stage="comment"))):
            self.step()
            self.assertEqual(self.provider.calls, ["publish"], "บัญชีเดียวกัน: โพสต์ที่ถึงเวลาได้ทำก่อนภาพถัดไป")


if __name__ == "__main__":
    import unittest
    unittest.main()
