"""Finished files made on this computer: shapes, lengths, sound, and the face stays in the picture."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fixtures_jobs as jobs
import harness
import dressing
import framing
import local_jobs
import outputs
import reviews
import statusio
import timeline

FACE = Path(__file__).resolve().parents[1] / "ui/assets/char1.jpg"


def info(path):
    data = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,duration:format=duration",
                                      "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout)
    kinds = {s["codec_type"]: s for s in data["streams"]}
    return {"size": (kinds["video"]["width"], kinds["video"]["height"]), "secs": float(data["format"]["duration"]), "sound": "audio" in kinds}


class Case(unittest.TestCase):
    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), "clips")
        statusio.write(self.d / "song/lines.json", [dict(start=1, end=3, text="คืนนี้ไม่มีใคร"), dict(start=4, end=6, text="ฝนตก")])
        (self.d / "final").mkdir()
        (self.d / "design/locations").mkdir(parents=True)
        shutil.copy2(FACE, self.d / "design/locations/room.jpg")
        self.film("mv_nosub")

    def film(self, name):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=24:d=12.011", "-i", str(self.d / "song/song.mp3"),
                        "-shortest", "-pix_fmt", "yuv420p", str(self.d / f"final/{name}.mp4")], **jobs.QUIET)

    def make(self, kind, **args):
        seen = []
        path = outputs.make(self.d, kind, args, seen.append)
        self.assertTrue(seen and seen[-1] <= 1)
        return path, info(path)


class Kinds(Case):
    def test_the_full_song_with_words(self):
        path, got = self.make("sub")
        self.assertEqual((got["size"], got["sound"]), ((1280, 720), True))
        self.assertAlmostEqual(got["secs"], 12.011, delta=.1)
        self.assertNotEqual(jobs.frames_of(path), jobs.frames_of(self.d / "final/mv_nosub.mp4"))

    def test_a_long_film_with_the_people_all_over_the_place(self):
        moves = [(n, n + 1, .2 + .6 * (n % 7) / 6) for n in range(0, 280)]
        with patch.object(outputs.framing, "track", lambda *a: moves):
            path, got = self.make("clip", shape="9:16")
        self.assertEqual(got["size"], (1080, 1920))

    def test_a_shape_that_does_not_exist_writes_nothing(self):
        # other programs use the folders above too: only names of ours count there
        found = lambda: sorted(str(p) for up in (self.d, *self.d.parents) for p in up.glob("*escaped*"))  # noqa: E731
        before = found()
        for kind in ("canvas", "clip", "lyric", "visualizer"):
            with self.subTest(kind=kind), self.assertRaises(reviews.Blocked):
                self.make(kind, shape="x/../../../../../escaped", start=0, picture="design/locations/room.jpg")
        self.assertEqual(found(), before)
        self.assertFalse((self.d / "final/exports").exists())

    def test_other_shapes(self):
        for shape, size in (("9:16", (1080, 1920)), ("1:1", (1080, 1080)), ("4:5", (1080, 1350))):
            for fit in ("crop", "blur"):
                with self.subTest(shape=shape, fit=fit):
                    _, got = self.make("clip", shape=shape, fit=fit, start=2, end=5, lyrics=True)
                    self.assertEqual((got["size"], got["sound"]), (size, True))
                    self.assertAlmostEqual(got["secs"], 3, delta=.1)

    def test_a_lyric_video_and_a_visualizer_need_no_film(self):
        (self.d / "final/mv_nosub.mp4").unlink()
        for kind in ("lyric", "visualizer"):
            with self.subTest(kind=kind):
                _, got = self.make(kind, picture="design/locations/room.jpg", shape="16:9")
                self.assertEqual((got["size"], got["sound"]), ((1920, 1080), True))
                self.assertAlmostEqual(got["secs"], 12.011, delta=.1)

    def test_a_copy_for_the_customer_names_every_shot_and_no_price(self):
        seen, real = [], outputs.lyric_files.put
        with patch.object(outputs.lyric_files, "put", lambda folder, text: seen.append(text) or real(folder, text)):
            path, got = self.make("review")
        self.assertEqual((path.name, got["size"], got["sound"]), ("review.mp4", (1280, 720), True))
        for n, s in enumerate(timeline.view(self.d)["shots"], 1):
            self.assertIn(f"ช็อต {n} · {outputs.clock(s['start'] / 24)}–{outputs.clock(s['end'] / 24)}", seen[0])
        self.assertNotRegex(seen[0], "เครดิต|฿|บาท")
        self.assertNotEqual(jobs.frames_of(path), jobs.frames_of(self.d / "final/mv_nosub.mp4"))

    def test_a_loop_is_silent_and_short(self):
        _, got = self.make("canvas")
        self.assertEqual((got["size"], got["sound"]), ((1080, 1920), False))
        self.assertTrue(3 <= got["secs"] <= 8)

    def test_the_old_file_stays_when_making_fails(self):
        path, _ = self.make("clip", start=0, end=3)
        before = path.read_bytes()
        (self.d / "final/mv_nosub.mp4").write_bytes(b"broken")
        with self.assertRaises(reviews.Blocked):
            outputs.make(self.d, "clip", {"start": 0, "end": 3}, lambda p: None)
        self.assertEqual(path.read_bytes(), before)

    def test_nonsense_is_refused(self):
        for kind, args in (("other", {}), ("clip", {"start": 5, "end": 4}), ("clip", {"start": 0, "end": 99}), ("clip", {"shape": "2:1"}),
                           ("clip", {"fit": "x"}), ("lyric", {"picture": "../../x.jpg"}), ("lyric", {"picture": "job.json"}), ("clip", {"start": "a"})):
            with self.subTest(kind=kind, args=args), self.assertRaises(reviews.Blocked):
                outputs.make(self.d, kind, args, lambda p: None)


class Film(Case):
    def test_the_finished_film_without_words_is_used(self):
        self.assertEqual(outputs.film_of(self.d).name, "mv_nosub.mp4")
        self.film("mv_raw")
        self.assertEqual(outputs.film_of(self.d).name, "mv_raw.mp4")  # assembled again since

    def test_a_film_older_than_the_last_edit_is_refused(self):
        ids = [s["id"] for s in timeline.view(self.d)["shots"]]
        timeline.change(self.d, lambda tl: timeline.move(tl, ids[0], 2), rev=0, request="m")
        with self.assertRaises(reviews.Blocked):
            outputs.film_of(self.d)


class Faces(Case):
    def face_clip(self, cid, x):
        """A clip with one face, its middle at x of 1280."""
        subprocess.run(["ffmpeg", "-y", "-loop", "1", "-i", str(FACE), "-f", "lavfi", "-i", "color=0x404040:s=1280x720:r=24", "-t", "4",
                        "-filter_complex", f"[0:v]scale=-2:700[f];[1:v][f]overlay=x={x}-w/2:y=10:shortest=1", "-pix_fmt", "yuv420p", str(self.d / f"clips/{cid}.mp4")], **jobs.QUIET)

    def test_the_crop_follows_the_face_of_each_shot(self):
        self.face_clip("c01", 320)
        self.face_clip("c02", 1000)
        tl = timeline.view(self.d)
        found = framing.of(self.d, tl)
        x = [found[s["id"]]["x"] for s in tl["shots"]]
        self.assertAlmostEqual(x[0], .25, delta=.07)
        self.assertAlmostEqual(x[1], .78, delta=.07)
        self.assertEqual(x[2], .5)  # nobody there
        track = framing.track(self.d, tl, 0, tl["frames"])
        self.assertEqual([(a, b) for a, b, _ in track][0], (tl["shots"][0]["start"], tl["shots"][0]["end"]))

    def test_a_place_set_by_hand_wins(self):
        self.face_clip("c01", 320)
        sid = timeline.view(self.d)["shots"][0]["id"]
        tl = timeline.change(self.d, lambda t: dressing.dress(t, sid, {"focus": .9}), rev=0, request="f")
        self.assertEqual(framing.track(self.d, tl, 0, 24)[0][2], .9)


class Running(Case):
    def test_a_job_reports_its_progress_and_its_file(self):
        job = local_jobs.start(self.d, "clip", {"start": 0, "end": 2, "shape": "1:1"}, spawn=local_jobs.run)
        self.assertEqual(job["state"], "done")
        self.assertEqual([f["url"].split("?")[0].rsplit("/", 1)[1] for f in job["files"]], ["clip-1x1-0-2.mp4"])
        self.assertEqual(local_jobs.current(self.d)["percent"], 100)

    def test_one_at_a_time(self):
        local_jobs.start(self.d, "clip", {"start": 0, "end": 2}, spawn=lambda d, i: None)
        with self.assertRaises(reviews.Blocked):
            local_jobs.start(self.d, "clip", {"start": 0, "end": 2}, spawn=lambda d, i: None)

    def test_a_closed_program_is_noticed(self):
        local_jobs.start(self.d, "clip", {"start": 0, "end": 2}, spawn=lambda d, i: statusio.update(local_jobs.file_of(d), lambda j: j.update(pid=999999)))
        self.assertEqual(local_jobs.current(self.d)["state"], "error")
        self.assertEqual(local_jobs.start(self.d, "clip", {"start": 0, "end": 2}, spawn=local_jobs.run)["state"], "done")

    def test_a_failure_is_told_in_thai(self):
        (self.d / "final/mv_nosub.mp4").unlink()
        job = local_jobs.start(self.d, "clip", {"start": 0, "end": 2}, spawn=local_jobs.run)
        self.assertEqual(job["state"], "error")
        self.assertIn("MV", job["error"])

    def test_the_real_process_runs_by_itself_and_checks_the_account_again(self):
        import time
        local_jobs.start(self.d, "clip", {"start": 0, "end": 1})
        for _ in range(300):
            if (job := local_jobs.current(self.d))["state"] != "run":
                break
            time.sleep(.1)
        self.assertEqual(job["state"], "error")
        self.assertIn("เข้าสู่ระบบ", job["error"])  # nobody is signed in outside this test


if __name__ == "__main__":
    unittest.main()
