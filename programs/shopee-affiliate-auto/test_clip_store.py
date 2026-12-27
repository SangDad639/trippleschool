"""Room on the disk, removing old clips, and the video library page. Temporary folders only."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock
import uuid

import clip_store
from errors import ServiceError
from features import library
from test_engine import NOW, QueueCase
from test_queue import Case


class ClipCase(QueueCase):
    def setUp(self):
        super().setUp()
        self.server = SimpleNamespace(engine=self.engine)

    def stored(self, stage="done", days=10, size=1000, **task):
        """A clip on disk with its job in the live state."""
        ident = uuid.uuid4().hex
        folder = Path(self.root) / "tasks" / ident
        folder.mkdir(parents=True)
        (folder / "clip.mp4").write_bytes(b"x" * size)
        (folder / "fb-post-intent.json").write_text("{}")
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"].append(dict(dict(
                id=ident, row=self.row_id, name="ชุด", at=(NOW - timedelta(days=days)).isoformat(), stage=stage, test=False,
                intent="publish", running=False, error="", config={}, product=dict(name="แก้วน้ำ"),
                video=dict(status="ready", seconds=20), legs=dict(fb=dict(state="done", receipt="r", attempts=0))), **task))
            self.engine.commit(state)
        return ident

    def clip(self, ident):
        return Path(self.root) / "tasks" / ident / "clip.mp4"

    def sweep(self, days):
        state = self.engine.snapshot()
        return clip_store.sweep(self.engine.root, state, NOW, days), {t["id"]: t for t in state["tasks"]}


class RoomTests(unittest.TestCase):
    def test_no_clip_is_started_on_a_full_disk_and_the_job_waits(self):
        with mock.patch.object(clip_store, "free_bytes", return_value=clip_store.STOP_BELOW - 1):
            with self.assertRaises(ServiceError) as stopped:
                clip_store.require_room("x")
        self.assertTrue(stopped.exception.nothing_sent)
        self.assertEqual(stopped.exception.wait, clip_store.WAIT)
        self.assertIn("คลังวิดีโอ", str(stopped.exception))

    def test_enough_room_says_nothing(self):
        with mock.patch.object(clip_store, "free_bytes", return_value=clip_store.STOP_BELOW):
            self.assertIsNone(clip_store.require_room("x"))


class SweepTests(ClipCase):
    def test_only_clips_of_finished_work_past_the_chosen_days_go(self):
        old, new = self.stored(days=31), self.stored(days=29)
        waiting = [self.stored(stage=s, days=90) for s in ("publish", "check", "partial", "review", "drafted")]
        busy = self.stored(days=90, legs=dict(fb=dict(state="done", running=True)))
        changed, tasks = self.sweep(30)
        self.assertTrue(changed)
        self.assertFalse(self.clip(old).exists())
        self.assertEqual(tasks[old]["video"]["status"], clip_store.DELETED)
        self.assertTrue((self.clip(old).parent / "fb-post-intent.json").exists(), "proof of the post stays")
        for kept in (new, busy, *waiting):
            self.assertTrue(self.clip(kept).exists())

    def test_never_is_the_default_and_an_unknown_number_removes_nothing(self):
        old = self.stored(days=400)
        for days in (0, 3, None):
            self.assertFalse(self.sweep(days)[0])
        self.assertTrue(self.clip(old).exists())

    def test_the_setting_takes_only_the_offered_days(self):
        self.engine.action({"action": "settings", "value": {"keepClips": 30}})
        self.assertEqual(self.engine.snapshot()["settings"]["keepClips"], 30)
        for bad in (1, "30", True, -7):
            with self.assertRaises(ValueError):
                self.engine.action({"action": "settings", "value": {"keepClips": bad}})
        self.assertEqual(self.engine.snapshot()["settings"]["keepClips"], 30)

    def test_the_engine_removes_them_by_itself_once_chosen(self):
        old = self.stored(days=31)
        self.engine.action({"action": "settings", "value": {"keepClips": 30}})
        self.engine.tick()
        self.assertFalse(self.clip(old).exists())


class LibraryTests(ClipCase):
    def test_every_clip_is_listed_with_where_it_went_and_the_room_it_takes(self):
        self.stored(size=1500)
        self.stored(size=500, product=dict(name="หม้อ"))
        found = library.listing(self.server)
        self.assertEqual(found["usage"]["clips"], 2)
        self.assertEqual(found["usage"]["bytes"], 2000)
        self.assertEqual({c["name"] for c in found["items"]}, {"แก้วน้ำ", "หม้อ"})
        self.assertEqual(found["items"][0]["legs"], {"fb": "done"})
        self.assertEqual([c["name"] for c in library.listing(self.server, text="หม้อ")["items"]], ["หม้อ"])

    def test_pages_go_on_where_the_last_one_ended(self):
        import os
        ids = [self.stored() for _ in range(5)]
        for n, ident in enumerate(ids):
            os.utime(self.clip(ident), (1_700_000_000 + n, 1_700_000_000 + n))
        first = library.listing(self.server, limit=2)
        second = library.listing(self.server, before=first["before"], limit=2)
        third = library.listing(self.server, before=second["before"], limit=2)
        self.assertEqual([c["id"] for c in first["items"] + second["items"] + third["items"]], ids[::-1])
        self.assertEqual(third["before"], 0)

    def test_a_clip_still_needed_cannot_be_removed(self):
        for stage in ("publish", "check", "partial"):
            ident = self.stored(stage=stage)
            with self.assertRaisesRegex(ValueError, "ยังไม่จบ"):
                library.delete(self.server, {"id": ident})
            self.assertTrue(self.clip(ident).exists())

    def test_removing_keeps_the_job_and_its_proof(self):
        ident = self.stored(size=700)
        self.assertEqual(library.delete(self.server, {"id": ident})["freed"], 700)
        task = next(t for t in self.engine.snapshot()["tasks"] if t["id"] == ident)
        self.assertEqual(task["legs"]["fb"]["receipt"], "r")
        self.assertEqual(task["video"]["status"], clip_store.DELETED)
        with self.assertRaisesRegex(ValueError, "ไม่พบไฟล์"):
            library.delete(self.server, {"id": ident})

    def test_only_a_clip_folder_can_be_named(self):
        for bad in ("../state.sqlite", "", None, "A" * 32, "a" * 31):
            with self.assertRaises(ValueError):
                library.delete(self.server, {"id": bad})


class UploadedClipTests(Case):
    def test_an_uploaded_clip_nobody_uses_can_be_removed(self):
        ident = self.clip()
        self.assertEqual(library.listing(self.server)["items"][0]["kind"], "upload")
        self.assertGreater(library.delete(self.server, {"id": ident})["freed"], 0)


if __name__ == "__main__":
    unittest.main()
