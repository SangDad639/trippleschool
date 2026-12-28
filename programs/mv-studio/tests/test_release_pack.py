"""Release pack and release calendar: faces stay whole, nothing is posted or bought, dates move together."""
import csv
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

import fixtures_jobs as jobs
import harness
import clips
import covers
import framing
import promo
import release_pack
import reviews
import statusio
import studio_api
import teaser

ASSETS = Path(__file__).resolve().parents[1] / "ui/assets"


class Case(unittest.TestCase):
    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), "clips", bounds=[0, 6, 14, 22, 30, 36.011])
        statusio.write(self.d / "song/lines.json", [dict(start=6 + 4 * i, end=9 + 4 * i, text=t) for i, t in
                                                    enumerate(("คืนนี้ไม่มีใคร", "ฝนตกที่หน้าต่าง", "ฉันยังคิดถึงเธอ", "ฝนตกที่หน้าต่าง"))])
        (self.d / "final").mkdir()
        shots = ("hero3.jpg", "hero1.jpg", "hero4.jpg", "jin.jpg", "loc2.jpg")
        inputs = [x for s in shots for x in ("-loop", "1", "-t", "7.2024", "-i", str(ASSETS / s))]
        joined = "".join(f"[{i}:v]scale=1280:720,setsar=1,fps=24[v{i}];" for i in range(5)) + "".join(f"[v{i}]" for i in range(5))
        subprocess.run(["ffmpeg", "-y", *inputs, "-i", str(self.d / "song/song.mp3"), "-filter_complex", f"{joined}concat=n=5:v=1:a=0[v]", "-map", "[v]", "-map", "5:a",
                        "-t", "36.011", "-pix_fmt", "yuv420p", str(self.d / "final/mv_nosub.mp4")], **jobs.QUIET)

    def save(self, **changes):
        return release_pack.save(self.d, rev=release_pack.load(self.d)["rev"], changes=changes)


class Covers(Case):
    def test_every_cover_has_its_size_and_a_whole_face_clear_of_the_words(self):
        for kind, size in (("cover1", (1280, 720)), ("cover2", (1280, 720)), ("cover3", (1280, 720)), ("single", (3000, 3000)), ("poster", (1600, 2400))):
            with self.subTest(kind=kind):
                made = covers.make(self.d, kind, self.d / f"{kind}.jpg", title="คืนที่ฝนตกหนักกว่าทุกคืน", artist="มีนา", line="1 มกราคม 2570")
                from PIL import Image
                with Image.open(self.d / f"{kind}.jpg") as im:
                    self.assertEqual(im.size, size)
                self.assertEqual(made["problems"], [])
                if made["at"] < 30:  # the last shot is an empty place
                    self.assertTrue(framing.boxes(covers.small(self.d / f"{kind}.jpg")), "the face is still found in the finished picture")

    def test_the_three_covers_show_different_moments(self):
        self.assertEqual(len({covers.make(self.d, f"cover{i}", self.d / "x.jpg", title="เพลง")["at"] for i in (1, 2, 3)}), 3)

    def test_a_moment_chosen_by_hand_is_used(self):
        self.assertEqual(covers.make(self.d, "cover1", self.d / "x.jpg", title="เพลง", at=9.5)["at"], 9.5)

    def test_a_face_under_the_words_is_told(self):
        self.assertTrue(covers.check((1280, 720), [(.3, .2, .6, .9)], (0, 300, 1280, 700)))
        self.assertTrue(covers.check((1280, 720), [(-.1, .2, .2, .9)], (900, 0, 1280, 100)))
        self.assertEqual(covers.check((1280, 720), [(.6, .1, .9, .6)], (50, 300, 600, 700)), [])


class Pack(Case):
    def test_free_files_and_paid_extras_are_apart(self):
        got = release_pack.offer(self.d)
        self.assertEqual({i["id"] for i in got["items"]}, {"mv", "mv_sub", "hook15", "hook30", "teaser", "canvas", "covers", "single", "poster", "texts"})
        self.assertTrue(all("credits" not in i for i in got["items"]))
        self.assertTrue(got["extras"] and all("credits" in e for e in got["extras"]))
        self.assertTrue(all(i["ready"] is None for i in got["items"]))

    def test_the_whole_pack(self):
        self.save(title="คืนที่ฝนตก", artist="มีนา", date="2027-01-01")
        steps = []
        got = release_pack.work(self.d, {"items": ["mv", "mv_sub", "hook15", "hook30", "teaser", "canvas", "covers", "single", "poster", "texts"]},
                                lambda share, step=None: steps.append(step))
        self.assertEqual(got["notes"], [])
        with zipfile.ZipFile(got["files"][0]) as z:
            names = z.namelist()
            self.assertIsNone(z.testzip())
            listed = json.loads(z.read("รายการไฟล์.json"))
        self.assertEqual(len([n for n in names if n.endswith((".mp4", ".jpg", ".txt"))]), 12 + 0)
        self.assertEqual({f["file"] for f in listed["files"]} | {"รายการไฟล์.json"}, set(names))
        hook = next(f for f in listed["files"] if f["item"] == "hook15")
        self.assertEqual((hook["width"], hook["height"]), (1080, 1920))
        self.assertAlmostEqual(hook["seconds"], 15, delta=1.01)
        self.assertFalse(any("job" in n or "config" in n for n in names))
        self.assertTrue(all(i["ready"] for i in release_pack.offer(self.d)["items"]))

    def test_teaser_from_finished_mv_keeps_source_and_release_archive(self):
        self.save(title="ชื่อเพลง", date="2027-01-01")
        source = self.d / "final/mv_nosub.mp4"
        before = source.stat().st_mtime_ns
        folder = release_pack.folder_of(self.d)
        folder.mkdir(exist_ok=True, parents=True)
        archive = folder / "existing.zip"
        archive.write_bytes(b"previous release")
        files = release_pack.teaser_work(self.d, {}, lambda share: None)["files"]
        self.assertEqual([file.name for file in files], ["ทีเซอร์.mp4"])
        streams = clips.media_streams(files[0])
        self.assertEqual((streams["video"]["width"], streams["video"]["height"]), (1920, 1080))
        self.assertAlmostEqual(clips.track_seconds(streams["audio"]), 18, delta=.15)
        self.assertEqual(source.stat().st_mtime_ns, before)
        self.assertEqual(archive.read_bytes(), b"previous release")

    def test_teaser_skips_mid_line_cut_and_detects_silence(self):
        from unittest.mock import patch
        with patch("hook.windows", return_value=[((75.5, 96), "section")]):
            statusio.write(self.d / "song/lines.json", [
                {"start": 75.1, "end": 85.86}, {"start": 86.11, "end": 89.33},
                {"start": 89.49, "end": 95.91}, {"start": 95.99, "end": 103.3}
            ])
            self.assertAlmostEqual(teaser.suggest_start(self.d, 180), 85.985)
        self.assertEqual(teaser.suggest_start(self.d, 15), 0)
        with patch("wave_peaks.of", return_value=[0] * 360 + [100]):
            self.assertFalse(teaser.audible(None, 0, 18))
            self.assertTrue(teaser.audible(None, .2, 18.2))

    def test_teaser_editor_cuts_selected_window_and_preserves_exports(self):
        info = studio_api.teaser_info(self.d, {})
        self.assertEqual(info["duration"], 20)
        self.assertGreater(len(studio_api.teaser_wave(self.d, {"source": [info["source"]]})["peaks"]), 0)
        film = teaser.source(self.d)
        original = teaser.version(film)
        query = {"source": [original], "startFrame": ["222"]}
        generated = studio_api.teaser_plan(self.d, query)
        self.assertGreaterEqual(len(generated["plan"]["shots"]), 3)
        self.assertTrue(generated["candidates"])
        plan = {"startFrame": 222, "frames": 480, "titleFrame": 388, "shots": [
            {"frame": 0, "end": 120, "source": 600, "locked": False},
            {"frame": 120, "end": 244, "source": 0, "locked": False},
            {"frame": 244, "end": 388, "source": 466, "locked": True}]}
        args = {"source": original, "plan": plan, "title": "ทีเซอร์ทดสอบ", "closing": ""}
        self.assertEqual(studio_api.teaser_save(self.d, args), {"ok": True})
        self.assertEqual(studio_api.teaser_info(self.d, {})["draft"]["plan"], plan)
        with self.assertRaises(reviews.Blocked):
            studio_api.teaser_save(self.d, {**args, "plan": {**plan, "shots": plan["shots"][1:]}})
        with self.assertRaises(reviews.Blocked):
            studio_api.teaser_thumb(self.d, {"source": [original], "frame": ["99999"]})
        self.assertTrue(studio_api.teaser_thumb(self.d, {"source": [original], "frame": ["60"]})["url"].startswith("data:image/jpeg;base64,"))
        report = lambda share, step=None: None
        preview, = teaser.preview(self.d, args, report)["files"]
        self.assertFalse(studio_api.teaser_files(self.d))
        first, = teaser.work(self.d, args, report)["files"]
        previous = first.stat().st_mtime_ns
        self.assertEqual(preview.read_bytes(), first.read_bytes())
        second, = teaser.work(self.d, {**args, "plan": {**plan, "startFrame": 48}}, report)["files"]
        self.assertEqual([first.name, second.name], ["ทีเซอร์-01.mp4", "ทีเซอร์-02.mp4"])
        self.assertEqual(first.stat().st_mtime_ns, previous)
        self.assertNotEqual(first.read_bytes(), second.read_bytes())
        streams = clips.media_streams(first)
        self.assertEqual((streams["video"]["width"], streams["video"]["height"]), (1920, 1080))
        self.assertAlmostEqual(clips.track_seconds(streams["audio"]), 20, delta=1 / 24)
        self.assertEqual(teaser.version(film), original)
        with self.assertRaises(reviews.Blocked):
            teaser.work(self.d, {**args, "source": "old"}, report)

    def test_teaser_selected_duration_survives_audio_change_and_export(self):
        info = studio_api.teaser_info(self.d, {})
        original = info["source"]
        self.assertEqual((info["minFrames"], info["maxFrames"]), (120, 720))
        self.assertEqual(info["frames"], 480)
        base = {"source": [original]}
        for duration in ("119", "721", "not a duration"):
            with self.assertRaises(reviews.Blocked):
                studio_api.teaser_plan(self.d, {**base, "frames": [duration]})
        for frames in (120, 360, 408, 720):
            result = studio_api.teaser_plan(self.d, {**base, "frames": [str(frames)]})
            self.assertEqual(result["plan"]["frames"], frames)
            self.assertEqual(result["plan"]["shots"][-1]["end"], result["plan"]["titleFrame"])
        changed = studio_api.teaser_plan(self.d, {**base, "frames": ["360"], "startFrame": ["36"]})["plan"]
        self.assertEqual((changed["startFrame"], changed["frames"]), (36, 360))
        args = {"source": original, "plan": changed, "title": "ทดสอบ", "closing": "", "titleStyle": "footage"}
        studio_api.teaser_save(self.d, args)
        self.assertEqual(studio_api.teaser_info(self.d, {})["draft"]["plan"], changed)
        movie, = teaser.work(self.d, args, lambda *a: None)["files"]
        tracks = clips.media_streams(movie)
        self.assertAlmostEqual(clips.track_seconds(tracks["video"]), 15, delta=1 / 24)
        self.assertAlmostEqual(clips.track_seconds(tracks["audio"]), 15, delta=1 / 24)
        self.assertEqual(teaser.duration_limits(77), (77, 77))
        self.assertEqual(teaser.duration_frames(77, 77), 77)

    def test_teaser_title_uses_song_name_and_persists_language_and_picture(self):
        statusio.write(self.d / "job.json", {"title": "ชื่อเรื่อง", "style": {"output": "story"}})
        statusio.write(self.d / "song/suno.json", {"tracks": [{"title": "The Last Pulse", "file": "song_1.mp3"}]})
        info = studio_api.teaser_info(self.d, {})
        self.assertEqual(info["title"], "The Last Pulse")
        self.assertEqual(info["englishTitle"], "The Last Pulse")
        self.assertEqual(info["thaiTitle"], "")
        args = {"source": info["source"], "plan": studio_api.teaser_plan(self.d, {"source": [info["source"]]})["plan"],
                "title": "ชื่อเรื่อง", "closing": "", "titleStyle": "metal", "titleLanguage": "both",
                "englishTitle": info["englishTitle"], "thaiTitle": "ชีพจรสุดท้าย", "titleSourceFrame": 24}
        teaser.draft_file(self.d).parent.mkdir(exist_ok=True)
        statusio.write(teaser.draft_file(self.d), {key: args[key] for key in ("source", "plan", "title", "closing")})
        self.assertEqual(studio_api.teaser_info(self.d, {})["draft"]["title"], "The Last Pulse")
        self.assertEqual(studio_api.teaser_save(self.d, args), {"ok": True})
        draft = studio_api.teaser_info(self.d, {})["draft"]
        self.assertEqual(teaser.display_titles(draft), ("The Last Pulse", "ชีพจรสุดท้าย"))
        self.assertEqual(draft["titleSourceFrame"], 24)
        with self.assertRaises(reviews.Blocked):
            studio_api.teaser_save(self.d, {**args, "titleSourceFrame": -1})
        with self.assertRaises(reviews.Blocked):
            studio_api.teaser_save(self.d, {**args, "titleLanguage": "unspecified"})

    def test_one_failure_does_not_lose_the_rest(self):
        statusio.write(self.d / "song/lines.json", [])
        got = release_pack.work(self.d, {"items": ["mv_sub", "texts"]}, lambda *a, **k: None)
        self.assertEqual(len(got["notes"]), 1)
        with zipfile.ZipFile(got["files"][0]) as z:
            self.assertIn("ข้อความโพสต์.txt", z.namelist())

    def test_drafted_words_use_the_song_and_stay_when_edited(self):
        self.save(title="คืนที่ฝนตก", artist="มีนา โซล")
        texts = release_pack.load(self.d)["texts"]
        self.assertIn("ฝนตกที่หน้าต่าง", texts["youtube"])
        self.assertIn("#คืนที่ฝนตก", texts["tags"])
        self.assertIn("#มีนาโซล", texts["tags"])
        self.save(texts={"short": "ของฉันเอง"})
        self.save(title="ชื่อใหม่")
        texts = release_pack.load(self.d)["texts"]
        self.assertEqual(texts["short"], "ของฉันเอง")
        self.assertIn("ชื่อใหม่", texts["youtube"])

    def test_old_pages_and_nonsense_are_refused(self):
        self.save(title="หนึ่ง")
        with self.assertRaises(reviews.Blocked):
            release_pack.save(self.d, rev=0, changes={"title": "สอง"})
        for bad in ({"date": "2027-13-01"}, {"date": 5}, {"title": 5}, {"other": 1}, {"texts": {"x": "y"}}, {"done": ["x"]}, {"moved": {"release": 5000}}):
            with self.subTest(bad=bad), self.assertRaises(reviews.Blocked):
                self.save(**bad)

    def test_a_project_that_only_has_pictures_can_have_covers(self):
        shutil.rmtree(self.d / "final")
        (self.d / "design/locations").mkdir(parents=True)
        shutil.copy2(ASSETS / "hero3.jpg", self.d / "design/locations/a.jpg")
        self.assertEqual(covers.make(self.d, "cover1", self.d / "x.jpg", title="เพลง")["problems"], [])


class Calendar(Case):
    def test_there_is_no_calendar_without_a_date(self):
        self.assertEqual(promo.calendar(self.d)["days"], [])

    def test_the_whole_table_moves_with_the_date(self):
        self.save(date="2027-03-10")
        first = promo.calendar(self.d)["days"]
        release = next(x for x in first if x["id"] == "release")
        self.assertEqual(release["date"], "2027-03-10")
        self.assertTrue(any(x["date"] < "2027-03-10" for x in first) and any(x["date"] > "2027-03-10" for x in first))
        self.save(date="2027-03-13", moved={first[0]["id"]: 1})
        second = promo.calendar(self.d)["days"]
        shift = {a["id"]: (promo.day(b["date"]) - promo.day(a["date"])).days for a in first for b in second if a["id"] == b["id"]}
        self.assertEqual(shift.pop(first[0]["id"]), 4)
        self.assertEqual(set(shift.values()), {3})

    def test_missing_files_are_listed_until_they_are_made(self):
        self.save(date="2027-03-10", title="เพลง")
        poster = lambda: next(x for x in promo.calendar(self.d)["days"] if "poster" in x["needs"])  # noqa: E731
        self.assertEqual([m["id"] for m in poster()["missing"]], poster()["needs"])
        release_pack.work(self.d, {"items": poster()["needs"]}, lambda *a, **k: None)
        self.assertEqual(poster()["missing"], [])

    def test_there_are_briefs_for_clips_the_owner_films(self):
        self.save(date="2027-03-10")
        own = [x for x in promo.calendar(self.d)["days"] if x["film"]]
        self.assertGreaterEqual(len(own), 3)
        self.assertTrue(all(len(x["film"]) >= 3 for x in own))

    def test_the_table_leaves_as_csv_and_ics(self):
        self.save(date="2027-03-10", title='เพลง, "ใหม่"')
        files = promo.export(self.d)
        rows = list(csv.reader(io.StringIO(files["csv"].read_text(encoding="utf-8-sig"))))
        self.assertEqual(len(rows) - 1, len(promo.calendar(self.d)["days"]))
        ics = files["ics"].read_bytes().decode("utf-8")
        self.assertEqual(ics.count("BEGIN:VEVENT"), len(rows) - 1)
        self.assertTrue(all(len(line.encode()) <= 75 for line in ics.split("\r\n")))

    def test_words_that_look_like_a_formula_stay_words(self):
        self.save(date="2027-03-10", notes={"release": "=1+1"})
        text = promo.export(self.d)["csv"].read_text(encoding="utf-8-sig")
        self.assertIn("'=1+1", text)


if __name__ == "__main__":
    unittest.main()
