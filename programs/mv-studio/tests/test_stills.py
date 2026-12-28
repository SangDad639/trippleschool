"""Still pictures with a slow camera move, made on this computer, in place of a paid video clip."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fixtures_jobs as jobs
import harness
import clips
import reviews
import statusio
import storyboard
import timeline


class Case(unittest.TestCase):
    mode = "clips"

    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), self.mode, state="todo", media=False)
        for folder, name in (("cast", "mina"), ("locations", "street")):
            (self.d / "design" / folder).mkdir(parents=True, exist_ok=True)
            (self.d / "design" / folder / f"{name}.jpg").write_bytes(b"x")
        self.asked = []
        patcher = patch.object(clips.kie, "request", lambda *a, **k: self.asked.append(a) or {"code": 200, "data": {"taskId": "t"}})
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_still(self, i=1, on=True):
        tl = timeline.view(self.d)
        return timeline.change(self.d, lambda t: storyboard.still(t, tl["shots"][i]["id"], on), rev=tl["rev"], request=f"s{i}{on}{tl['rev']}")

    def picture(self, cid, size="64x64"):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}", "-frames:v", "1", str(self.d / f"clips/{cid}_still.png")], **jobs.QUIET)

    def run_clips(self, *ids):
        clips.run(SimpleNamespace(project=self.d, ids=list(ids), res=None, dry=False, redo=False, force=True, parallel=0, over_cap=False))


class Planning(Case):
    def test_the_choice_is_saved_and_costs_no_video_credits(self):
        self.make_still()
        row = statusio.read(self.d / "clips/clips.json")["clips"][1]
        self.assertTrue(row["still"])
        self.assertEqual(clips.cost_of(row, "480P"), 0)
        self.make_still(on=False)
        self.assertGreater(clips.cost_of(statusio.read(self.d / "clips/clips.json")["clips"][1], "480P"), 0)

    def test_someone_singing_to_the_camera_cannot_be_a_still(self):
        (self.d / "clips/c02.txt").write_text('Shot 1 (CU, eye-level, 85mm, static): Mina sings: "คืนนี้"\n', encoding="utf-8")
        with self.assertRaises(reviews.Blocked):
            self.make_still()


class LongParts(Case):
    mode = "parts45"

    def test_one_shot_of_a_long_part_becomes_its_own_clip(self):
        tl = self.make_still(1)
        rows = statusio.read(self.d / "clips/clips.json")["clips"]
        self.assertEqual([r.get("still", False) for r in rows], [False, True, False, False])
        self.assertEqual(len(tl["shots"]), 5)


class Making(Case):
    def test_it_is_made_here_without_asking_kie(self):
        self.make_still()
        self.picture("c02")
        self.run_clips("c02")
        self.assertEqual(self.asked, [])
        row = statusio.read(self.d / "clips/clips.json")["clips"][1]
        self.assertEqual((row["state"], row["version"], row["credits"]), ("done", 1, 0))
        self.assertEqual(statusio.read(self.d / "status.json")["creditsUsed"], 500)
        shot = timeline.view(self.d)["shots"][1]
        self.assertEqual(shot["take"], "c02v1")
        self.assertTrue(timeline.covers(timeline.view(self.d)["takes"]["c02v1"], shot))
        info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json",
                                          str(self.d / "clips/c02.mp4")], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((info["streams"][0]["width"], info["streams"][0]["height"]), clips.frame_size(self.d))
        self.assertEqual(info["streams"][0]["r_frame_rate"], "24/1")
        self.assertAlmostEqual(float(info["format"]["duration"]), clips.call_window(row)[1], delta=.1)

    def test_without_its_picture_nothing_is_sent(self):
        self.make_still()
        with self.assertRaises(SystemExit) as stop:
            self.run_clips("todo")
        self.assertIn("c02", str(stop.exception))
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
