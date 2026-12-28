"""The lyric, export, promotion, check and new-song tabs, through the local server like the page uses them."""
import base64
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fixtures_jobs as jobs
import harness  # noqa: F401  (paths)
import local_jobs
import new_master
import quality
import statusio
from test_editor_api import Editor
from test_server import App, full_job

ASSETS = Path(__file__).resolve().parents[1] / "ui/assets"


class Studio(Editor):
    def get(self, tail, want=200):
        code, reply = self.call("GET", f"{self.path}/{tail}")
        self.assertEqual(code, want, reply)
        return reply

    def post(self, tail, body, want=200):
        code, reply = self.call("POST", f"{self.path}/{tail}", body)
        self.assertEqual(code, want, reply)
        return reply


class Dress(Studio):
    def test_colour_change_and_undo(self):
        sid = self.ids()[1]
        code, doc = self.edit({"type": "dress", "id": sid, "set": {"look": {"preset": "warm"}, "into": {"type": "fade_black", "frames": 12}}})
        self.assertEqual(code, 200, doc)
        self.assertEqual(doc["shots"][1]["dress"], {"look": {"preset": "warm"}, "into": {"type": "fade_black", "frames": 12}})
        self.assertTrue(doc["needsAssemble"])
        code, doc = self.edit({"type": "undo"})
        self.assertEqual((code, doc["shots"][1]["dress"]), (200, {}))

    def test_one_colour_for_all_skips_locked_shots(self):
        ids = self.ids()
        self.edit({"type": "lock", "ids": [ids[0]], "locked": True})
        code, doc = self.edit({"type": "dress_all", "look": {"preset": "bw"}})
        self.assertEqual(code, 200, doc)
        self.assertEqual([bool(s["dress"]) for s in doc["shots"]], [False] + [True] * (len(ids) - 1))

    def test_values_that_make_no_sense_are_refused(self):
        sid = self.ids()[0]
        for bad in (None, {}, {"rate": 99}, {"look": {"preset": "x"}}, {"focus": "left"}, {"other": 1}):
            with self.subTest(bad=bad):
                self.assertEqual(self.edit({"type": "dress", "id": sid, "set": bad})[0], 409)

    def test_the_wave_of_the_song(self):
        got = self.get("wave")
        self.assertEqual(got["per"], 20)
        self.assertAlmostEqual(len(got["peaks"]) / 20, 12, delta=.3)


class Words(Studio):
    def test_lines_are_changed_and_taken_back(self):
        doc = self.get("lyrics")
        self.assertEqual((doc["rev"], doc["lines"][0]["text"], doc["canUndo"]), (0, "คืนนี้", False))
        self.assertIn("karaoke", [p["id"] for p in doc["presets"]])
        line = {**doc["lines"][0], "text": "คืนนี้ไม่มีเธอ"}
        saved = self.post("lyrics", {"rev": 0, "lines": [line], "style": doc["style"], "names": ["มีนา"]})
        self.assertEqual((saved["rev"], saved["lines"][0]["text"], saved["canUndo"]), (1, "คืนนี้ไม่มีเธอ", True))
        self.assertEqual(self.post("lyrics/undo", {"rev": 1})["lines"][0]["text"], "คืนนี้")

    def test_an_old_page_changes_nothing(self):
        doc = self.get("lyrics")
        body = {"rev": 0, "lines": doc["lines"], "style": doc["style"], "names": []}
        self.post("lyrics", body)
        code, reply = self.call("POST", self.path + "/lyrics", body)
        self.assertEqual((code, reply["state"]), (409, "stale"))
        self.post("lyrics", {"lines": [], "style": {}, "names": []}, want=409)

    def test_the_owners_text_is_shown_before_it_is_saved(self):
        got = self.post("lyrics/original", {"text": "คืนนี่\nบรรทัดที่ไม่ได้ร้อง"})
        self.assertEqual((got["lines"][0]["text"], got["missing"]), ("คืนนี่", ["บรรทัดที่ไม่ได้ร้อง"]))
        self.assertEqual(self.get("lyrics")["rev"], 0)
        self.post("lyrics/original", {"text": " "}, want=409)

    def test_a_picture_of_the_letters(self):
        shutil.copy2(ASSETS / "loc2.jpg", self.d / "design/locations/street.jpg")
        style = {**self.get("lyrics")["style"], "preset": "karaoke"}
        image = self.post("lyrics/look", {"style": style, "at": 1.0})["image"]
        self.assertEqual(base64.b64decode(image.split(",")[1])[:3], b"\xff\xd8\xff")
        self.assertNotEqual(image, self.post("lyrics/look", {"style": style, "at": 6.0})["image"], "no words at 6 s")
        self.post("lyrics/look", {"style": {"preset": "../x"}, "at": 1}, want=409)
        self.post("lyrics/look", {"style": style, "at": None}, want=409)

    def test_the_three_files(self):
        names = {f["name"].rsplit(".", 1)[1] for f in self.post("lyrics/export", {})["files"]}
        self.assertEqual(names, {"srt", "lrc", "ass"})


class Finished(Studio):
    def test_what_can_be_made_is_shown_even_before_there_is_a_film(self):
        got = self.get("release")
        self.assertTrue(got["film"])
        self.assertEqual({e["id"] for e in got["extras"]}, {"cover_ai", "poster_ai"})
        self.assertIn("design/locations/street.jpg", [p["path"] for p in got["pictures"]])
        self.assertIsNone(got["work"])

    def test_the_date_moves_the_table(self):
        got = self.post("release", {"rev": 0, "changes": {"date": "2027-01-15"}})
        first = self.get("promo")["days"][0]["date"]
        self.post("release", {"rev": got["rev"], "changes": {"date": "2027-01-20"}})
        self.assertEqual((first, self.get("promo")["days"][0]["date"]), ("2027-01-01", "2027-01-06"))
        self.assertEqual({f["name"].rsplit(".", 1)[1] for f in self.post("promo/export", {})["files"]}, {"csv", "ics"})
        self.post("release", {"changes": {"date": "2027-01-20"}}, want=409)

    def test_extra_pictures_are_ordered_at_the_price_shown_and_once(self):
        price = self.get("release")["extras"][0]["credits"]
        self.post("release/extra", {"id": "cover_ai", "credits": (price or 0) + 1, "request": "a"}, want=409)
        for _ in range(2):  # the same click sent twice
            self.post("release/extra", {"id": "cover_ai", "credits": price, "request": "b"})
        self.assertEqual([c["action"] for c in self.commands()], ["cover_ai"])

    def test_work_starts_in_its_own_process(self):
        with patch.object(local_jobs, "_spawn") as spawn:
            got = self.post("work", {"kind": "release", "args": {"items": ["texts"]}})
            self.assertEqual(got["work"]["state"], "run")
            self.post("work", {"kind": "release", "args": {"items": ["texts"]}}, want=409)
        self.assertEqual(spawn.call_count, 1)
        local_jobs.run(self.d, got["work"]["id"])
        got = self.get("release")
        self.assertEqual(got["work"]["state"], "done", got["work"])
        self.assertIn("final/release", {f["folder"] for f in got["files"]})
        self.post("work", {"kind": "rm", "args": {}}, want=409)

    def test_the_cut_for_another_editing_program(self):
        self.assertEqual({f["name"] for f in self.post("timeline/export", {})["files"]}, {"timeline.xml", "timeline.edl"})
        self.assertIn("final/timeline", {f["folder"] for f in self.get("release")["files"]})


class Checked(Studio):
    def test_ask_the_ai_only_after_the_local_check(self):
        self.assertIsNone(self.get("quality")["at"])
        self.post("quality/look", {"request": "a"}, want=409)
        quality.file_of(self.d).parent.mkdir(exist_ok=True)
        statusio.write(quality.file_of(self.d), {"at": "2026-12-27T10:00:00", "film": "mv.mp4", "size": 1, "mtime": 1, "items": [], "looked": [], "seen": [], "ignored": []})
        self.post("quality/look", {"request": "a"})
        self.assertEqual([c["action"] for c in self.commands()], ["inspect"])

    def test_no_comparison_yet(self):
        self.assertEqual(self.get("master"), {"found": None, "work": None})
        new_master.file_of(self.d).parent.mkdir(exist_ok=True)
        statusio.write(new_master.file_of(self.d), {"parts": []})
        self.assertEqual(self.get("master")["found"], {"parts": []})


class WithoutClips(Studio):
    """A Lyric Video has a song and pictures but no shots."""
    def setUp(self):
        super().setUp()
        shutil.rmtree(self.d / "clips")
        job = statusio.read(self.d / "job.json")
        job["style"] = {**job["style"], "output": "lyric"}
        statusio.write(self.d / "job.json", job)

    def test_the_page_opens_without_shots(self):
        doc = self.look()
        self.assertEqual((doc["plan"], doc["shots"], doc["mode"]["id"], doc["mode"]["kind"]), (False, [], "lyric", "pictures"))
        self.assertAlmostEqual(doc["frames"] / doc["fps"], 12, delta=.2)
        self.assertEqual(self.get("lyrics")["lines"][0]["text"], "คืนนี้")
        self.assertTrue(self.get("release")["pictures"])

    def test_the_job_page_knows_what_it_makes(self):
        self.assertEqual(self.call("GET", self.path)[1]["mode"], {"id": "lyric", "name": "Lyric Video", "kind": "pictures", "ready": True})
        self.assertEqual(self.call("GET", f"/api/jobs/{self.old.name}")[1]["mode"], {"id": "story", "name": "MV เล่าเรื่อง", "kind": "video", "ready": False})

    def test_nothing_can_be_edited_and_nothing_is_written(self):
        before = jobs.tree(self.d, skip=())
        self.assertEqual(self.edit({"type": "undo"}, rev=0)[0], 409)
        self.get("quality")
        self.assertEqual(jobs.tree(self.d, skip=()), before)


class NotEntitledStudio(Studio):
    edition = "free"

    def test_everything_can_be_looked_at_and_nothing_changed(self):
        before = jobs.tree(self.d, skip=())
        for tail in ("timeline", "wave", "lyrics", "release", "promo", "quality", "master", "work"):
            with self.subTest(tail=tail):
                self.get(tail)
        import studio_api
        for tail in studio_api.POSTS:
            with self.subTest(tail=tail):
                self.assertEqual(self.call("POST", f"{self.path}/{tail}", {"rev": 0, "request": "x"})[1].get("state"), "not_entitled")
        self.assertEqual(jobs.tree(self.d, skip=()), before)


class Artists(App):
    def save(self, **extra):
        body = {"kind": "solo", "name": "มีนา", "members": [{"name": "มีนา", "role": "ร้องนำ", "sings": True, "outfits": []}], "colors": [], "music": "ป็อป", "note": "", **extra}
        return self.call("POST", "/api/artists", body)

    def test_keep_change_and_remove(self):
        code, reply = self.save()
        self.assertEqual((code, [a["name"] for a in reply["artists"]]), (200, ["มีนา"]))
        old = reply["saved"]
        self.assertEqual(self.save(**{**old, "music": "ร็อก"})[1]["saved"]["rev"], 2)
        self.assertEqual(self.save(**{**old, "music": "แจ๊ส"})[0], 409)
        self.assertEqual(self.call("GET", "/api/artists")[1]["artists"][0]["music"], "ร็อก")
        self.assertEqual(self.call("POST", "/api/artists/remove", {"id": old["id"]})[1]["artists"], [])
        self.assertEqual(self.call("POST", "/api/artists/remove", {"id": "../../x"})[0], 409)

    def test_a_new_song_keeps_the_artist_as_it_was(self):
        artist = self.save()[1]["saved"]
        code, reply = self.call("POST", "/api/jobs", full_job(artist={"id": artist["id"]}))
        self.assertEqual(code, 200, reply)
        self.save(**{**artist, "music": "ร็อก"})
        job = json.loads((self.projects / reply["id"] / "job.json").read_text(encoding="utf-8"))
        self.assertEqual((job["artist"]["name"], job["artist"]["music"]), ("มีนา", "ป็อป"))

    def test_an_artist_that_was_removed_leaves_no_half_project(self):
        before = self.projects_on_disk()
        self.assertEqual(self.call("POST", "/api/jobs", full_job(artist={"id": "a0123456789"}))[0], 409)
        self.assertEqual(self.projects_on_disk(), before)

    def test_the_kinds_of_output(self):
        got = self.call("GET", "/api/modes")[1]["modes"]
        self.assertEqual(len(got), 8)
        self.assertNotIn("guide", got[0])


class ArtistsNotEntitled(App):
    edition = "free"

    def test_nothing_is_saved(self):
        self.assertEqual(self.call("POST", "/api/artists", {"name": "x"})[0], 403)
        self.assertFalse((self.library / "artists").exists())


del Editor, App
if __name__ == "__main__":
    unittest.main()
