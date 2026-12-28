"""Other outputs than a story MV: own settings, own steps, and picture outputs never need a video."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import fixtures_jobs as jobs
import harness
import clips
import flow
import lyric_edit
import lyric_files
import modes
import outputs
import reviews
import statusio

ART = Path(__file__).resolve().parents[1] / "ui/assets/hero3.jpg"


def job(output, **settings):
    return dict(id="j", title="เพลง", song=dict(mode="have", link=""), scenes={}, models=dict(video="HappyWan", videoRes="480P"), checkpoints={},
                budget=dict(capCredits=100, estimate=10), style=dict(aspect="16:9", videoMode="parts45", output=output, outputSettings=settings))


class Case(unittest.TestCase):
    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def project(self, output, seconds=40, **settings):
        d = self.root / output
        for sub in ("song", "work", "final", "design/locations"):
            (d / sub).mkdir(parents=True)
        jobs.song(d / "song/song.mp3", seconds)
        statusio.write(d / "job.json", {**job(output, **settings), "id": output})
        statusio.write(d / "song/lines.json", [dict(start=s, end=s + 3, text=f"บรรทัด {s}") for s in range(2, seconds - 4, 4)])
        statusio.write(d / "work/beatmap.json", {"tempo": 120, "beats": [i / 2 for i in range(seconds * 2)], "downbeats": [i * 2.0 for i in range(seconds // 2)],
                                                 "sections": [[0, "verse1", 4], [20, "chorus1", 4]]})
        shutil.copy2(ART, d / "design/locations/room.jpg")
        return d


class Settings(Case):
    def test_every_mode_has_a_name_steps_and_notes_for_the_ai(self):
        for mode_id in ("story", "live", "studio", "lyric", "visualizer", "animation", "short", "teaser"):
            with self.subTest(mode=mode_id):
                got = modes.of(job(mode_id))
                self.assertTrue(got["name"] and got["guide"] and got["kind"] in ("video", "part", "pictures"))
                self.assertTrue(all(len(s["options"]) > 1 for s in got["settings"].values()))
        self.assertNotIn("guide", modes.listing()[0])

    def test_old_jobs_are_story_videos(self):
        old = job("story")
        del old["style"]["output"], old["style"]["outputSettings"]
        self.assertEqual(modes.of(old)["id"], "story")
        self.assertEqual(reviews.required(old), ["story", "cast", "scenes", "video", "assemble"])

    def test_nonsense_is_refused(self):
        for style in ({"output": "x"}, {"output": 5}, {"output": "live", "outputSettings": {"venue": "moon"}}, {"output": "live", "outputSettings": {"room": "white"}},
                      {"output": "short", "outputSettings": {"seconds": 500}}, {"output": "lyric", "picture": "C:/x.jpg"}, {"output": "live", "outputSettings": "x"}):
            with self.subTest(style=style), self.assertRaises(reviews.Blocked):
                modes.check(style)

    def test_picture_outputs_have_no_video_step(self):
        for mode_id in ("lyric", "visualizer"):
            self.assertEqual(reviews.required(job(mode_id)), [])
        new = job("lyric")
        new["song"]["mode"] = "new"
        self.assertEqual(reviews.required(new), ["song"])

    def test_the_brief_names_what_was_chosen(self):
        text = modes.brief(self.project("live", venue="club", crowd="few"))
        self.assertIn("ผับ", text)
        self.assertIn("crowd=few", text)
        self.assertIn("No story", modes.brief(self.project("lyric")))


class Parts(Case):
    def test_only_the_hook_of_the_song_is_kept(self):
        d = self.project("short", seconds=60)
        job_ = statusio.read(d / "job.json")
        job_["style"]["outputSettings"] = {"seconds": 15}
        statusio.write(d / "job.json", job_)
        whole = (d / "song/song.mp3").read_bytes()
        start, end = modes.cut(d)
        self.assertEqual((start, end), (20, 35))
        self.assertAlmostEqual(clips.duration(d / "song/song.mp3"), 15, delta=.1)
        self.assertEqual((d / "song/full.mp3").read_bytes(), whole)
        lines = statusio.read(d / "song/lines.json")
        self.assertEqual(lines[0]["text"], "บรรทัด 18")
        self.assertTrue(all(0 <= x["start"] < x["end"] <= 15 for x in lines))
        beats = statusio.read(d / "work/beatmap.json")
        self.assertEqual((beats["beats"][0], beats["sections"]), (0, [[0, "chorus1", 4]]))
        with self.assertRaises(reviews.Blocked):
            modes.cut(d)

    def test_the_plan_covers_just_that_part(self):
        from types import SimpleNamespace
        d = self.project("teaser")
        modes.cut(d, 10)
        clips.plan(SimpleNamespace(project=d, min=2.5, max=10, bars=4, parts=44, force=False))
        cj = statusio.read(d / "clips/clips.json")
        self.assertAlmostEqual(cj["total"], 15, delta=.1)
        self.assertLess(sum(clips.call_window(c)[1] for c in cj["clips"]), 25)

    def test_other_kinds_use_the_whole_song(self):
        with self.assertRaises(reviews.Blocked):
            modes.cut(self.project("live"))


class Pictures(Case):
    def test_they_are_finished_without_a_clip_plan(self):
        import status
        for mode_id, args in (("lyric", {}), ("visualizer", {"title": "เพลง"})):
            with self.subTest(mode=mode_id):
                d = self.project(mode_id, seconds=12)
                path = outputs.make(d, mode_id, {"picture": "design/locations/room.jpg", "shape": "16:9", **args})
                rel = path.relative_to(d).as_posix()
                from unittest.mock import patch
                with patch.object(status, "PROJECTS", self.root):
                    status.verify_delivery(d.name, {"outputs": [{"label": "x", "url": status.url(d.name, rel), "main": True}]})
                self.assertFalse((d / "clips").exists())

    def test_the_lyric_video_is_the_film_of_its_release_pack(self):
        import release_pack
        from unittest.mock import patch
        d = self.project("lyric", seconds=20, letters="neon")
        self.assertEqual(lyric_edit.load(d)["style"]["preset"], "neon", "the letters chosen for the job")
        with self.assertRaises(reviews.Blocked):
            outputs.film_of(d)
        made = outputs.make(d, "lyric", {"picture": "design/locations/room.jpg"})
        self.assertEqual(outputs.film_of(d), made)
        self.assertNotIn("mv_sub", [i["id"] for i in release_pack.offer(d)["items"]], "the words are already in the picture")
        with patch.object(lyric_files, "ass_text", side_effect=AssertionError("words twice")):
            outputs.make(d, "clip", {"start": 0, "end": 4, "shape": "9:16", "lyrics": True})
        release_pack.work(d, {"items": ["mv", "hook15"]}, lambda *a, **k: None)
        self.assertTrue((d / "final/release/MV.mp4").exists())

    def test_the_first_steps_are_only_the_ones_needed(self):
        self.assertEqual([k for k, _ in flow.tasks_of(job("lyric"))], ["song", "analyze", "scenes", "finish"])
        self.assertIn("video", [k for k, _ in flow.tasks_of(job("live"))])


if __name__ == "__main__":
    unittest.main()
