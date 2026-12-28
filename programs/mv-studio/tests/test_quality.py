"""AI Quality Control: known faults are found at their time, a clean film has none, and nothing is ever remade by itself."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import fixtures_jobs as jobs
import harness
import quality
import reviews
import statusio
import timeline

SECS = 12.0


def film(path, *, video="", audio="", seconds=SECS, sound="sine=frequency=330"):
    """A moving picture with sound; `video` and `audio` are filters that break it somewhere."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=24:d={seconds}", "-f", "lavfi", "-i", f"{sound}:duration={seconds}",
                    *(["-vf", video] if video else []), *(["-af", audio] if audio else []), "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)


class Case(unittest.TestCase):
    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), "clips", bounds=[0, 2.5, 5, 7.5, 10, SECS])
        (self.d / "final").mkdir()

    def look(self, **kw):
        film(self.d / "final/mv_nosub.mp4", **kw)
        quality.work(self.d, {}, lambda *a, **k: None)
        return quality.report(self.d)

    def kinds(self, got, level=("error", "warn")):
        return {i["kind"] for i in got["items"] if i["level"] in level}

    def near(self, got, kind, at):
        found = [i for i in got["items"] if i["kind"] == kind]
        self.assertTrue(any(abs(i["start"] - at) < .35 for i in found), (kind, at, got["items"]))


class Faults(Case):
    def test_a_clean_film_has_no_faults(self):
        got = self.look()
        self.assertEqual(self.kinds(got), set(), got["items"])
        self.assertTrue(got["cannot"])

    def test_a_black_hole(self):
        self.near(self.look(video="drawbox=t=fill:c=black:enable='between(t,6,6.6)'"), "black", 6)

    def test_a_standing_picture(self):
        self.near(self.look(video="loop=loop=30:size=1:start=96,trim=duration=12,setpts=N/24/TB"), "freeze", 4)

    def test_a_stutter(self):
        # from 5 s to 7 s every picture is shown twice
        self.near(self.look(video="shuffleframes=0 0:enable='between(t,5,7)'"), "stutter", 5)

    def test_one_broken_frame(self):
        self.near(self.look(video="negate=enable='eq(n,130)'"), "flash", 130 / 24)

    def test_silence_and_a_short_film(self):
        self.near(self.look(audio="volume=0:enable='between(t,3,5.5)'"), "silence", 3)
        self.assertIn("length", self.kinds(self.look(seconds=9)))

    def test_a_file_without_sound_or_of_the_wrong_size(self):
        film(self.d / "final/mv_nosub.mp4")
        for args in (["-an"], ["-vf", "scale=640:360"]):
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(self.d / "final/mv_nosub.mp4"), *args, str(self.d / "final/x.mp4")], check=True)
            (self.d / "final/x.mp4").replace(self.d / "final/mv_nosub.mp4")
            quality.work(self.d, {}, lambda *a, **k: None)
            self.assertIn("sound" if args == ["-an"] else "size", self.kinds(quality.report(self.d)))
            film(self.d / "final/mv_nosub.mp4")

    def test_a_damaged_file(self):
        film(self.d / "final/mv_nosub.mp4")
        path = self.d / "final/mv_nosub.mp4"
        data = bytearray(path.read_bytes())
        for at in range(len(data) // 2, len(data) // 2 + 6000, 7):
            data[at] ^= 0x5A
        path.write_bytes(data)
        quality.work(self.d, {}, lambda *a, **k: None)
        self.assertIn("broken", self.kinds(quality.report(self.d)))

    def test_a_singing_shot_that_was_moved(self):
        ids = [s["id"] for s in timeline.view(self.d)["shots"]]
        timeline.change(self.d, lambda tl: timeline.move(tl, ids[1], 3), rev=0, request="m")
        items = quality.of_timeline(self.d, timeline.view(self.d))
        self.assertIn("lipsync", {i["kind"] for i in items})

    def test_fades_and_standing_pictures_made_on_purpose_are_no_fault(self):
        got = self.look(video="fade=t=in:d=1,fade=t=out:st=11:d=1")
        self.assertNotIn("black", self.kinds(got))


class Report(Case):
    def test_what_only_eyes_can_judge_is_open_until_the_ai_looked(self):
        got = self.look()
        open_ = {c["kind"] for c in got["checks"] if c["by"] is None}
        self.assertEqual(open_, {"face", "outfit", "hands", "continuity", "mouth"})
        quality.add(self.d, {"looked": ["face", "outfit", "hands"], "items": [{"start": 3.2, "end": 4, "kind": "hands", "text": "นิ้วซ้ายหกนิ้ว"}]})
        got = quality.report(self.d)
        self.assertEqual({c["kind"] for c in got["checks"] if c["by"] is None}, {"continuity", "mouth"})
        item = next(i for i in got["items"] if i["kind"] == "hands")
        self.assertEqual((item["by"], item["shot"]), ("ai", timeline.view(self.d)["shots"][1]["id"]))

    def test_nonsense_from_the_ai_is_refused(self):
        self.look()
        for bad in ({}, {"looked": ["black"]}, {"looked": ["face"], "items": [{"start": 1, "kind": "x", "text": "y"}]}, {"looked": ["face"], "items": [{"start": 99, "kind": "face", "text": "y"}]},
                    {"looked": ["face"], "items": "x"}, {"looked": ["face"], "items": [{"start": 1, "kind": "face", "text": ""}]}):
            with self.subTest(bad=bad), self.assertRaises(reviews.Blocked):
                quality.add(self.d, bad)

    def test_something_can_be_let_be_and_stays_so(self):
        broken = dict(video="drawbox=t=fill:c=black:enable='between(t,6,6.6)'")
        item = next(i for i in self.look(**broken)["items"] if i["kind"] == "black")
        quality.ignore(self.d, item["id"], True)
        got = self.look(**broken)
        self.assertTrue(next(i for i in got["items"] if i["kind"] == "black")["ignored"])
        quality.ignore(self.d, item["id"], False)
        self.assertFalse(next(i for i in quality.report(self.d)["items"] if i["kind"] == "black")["ignored"])

    def test_a_report_of_an_older_film_says_so(self):
        self.assertFalse(self.look()["old"])
        film(self.d / "final/mv_nosub.mp4", video="hue=h=90")
        self.assertTrue(quality.report(self.d)["old"])
        self.assertIsNone(quality.report(jobs.legacy_job(self.d.parent, "parts45"))["at"])

    def test_checking_changes_no_clip_and_asks_for_nothing(self):
        before = (self.d / "clips/clips.json").read_bytes()
        self.look(video="negate=enable='eq(n,130)'")
        self.assertEqual((self.d / "clips/clips.json").read_bytes(), before)
        self.assertFalse((self.d / "commands.jsonl").exists())

    def test_a_standing_picture_is_right_for_a_lyric_video(self):
        import shutil
        shutil.rmtree(self.d / "clips")
        job = statusio.read(self.d / "job.json")
        statusio.write(self.d / "job.json", {**job, "style": {**job["style"], "output": "lyric", "aspect": "1:1"}})
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=0x806040:s=1080x1080:r=24:d={SECS}", "-f", "lavfi", "-i", f"sine=330:duration={SECS}",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(self.d / "final/lyric.mp4")], check=True)
        quality.work(self.d, {}, lambda *a, **k: None)
        self.assertEqual(self.kinds(quality.report(self.d)), set(), quality.report(self.d)["items"])
        self.assertTrue(quality.sheets(self.d))

    def test_the_report_of_a_lyric_video_stays_fresh_until_it_changes(self):
        (self.d / "final/exports").mkdir(parents=True, exist_ok=True)
        film = self.d / "final/exports/lyric-16x9.mp4"
        film.write_bytes(b"film")
        st = film.stat()
        (self.d / "edit").mkdir(exist_ok=True)
        statusio.write(quality.file_of(self.d), {"at": "x", "film": "final/exports/lyric-16x9.mp4", "size": st.st_size, "mtime": st.st_mtime_ns, "items": [], "looked": [], "seen": [], "ignored": []})
        self.assertEqual((quality.report(self.d)["old"], quality.report(self.d)["film"]), (False, "lyric-16x9.mp4"))
        film.write_bytes(b"another film")
        self.assertTrue(quality.report(self.d)["old"])

    def test_pictures_for_the_ai_to_look_at(self):
        self.look()
        sheets = quality.sheets(self.d)
        self.assertTrue(sheets and all(p.exists() for p in sheets))


if __name__ == "__main__":
    unittest.main()
