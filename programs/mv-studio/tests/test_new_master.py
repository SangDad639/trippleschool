"""Replace Music Master: pictures move only where both songs really match, and the old project stays untouched."""
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path

import fixtures_jobs as jobs
import fixtures_music as music
import harness
import numpy as np
import dressing
import lyric_edit
import new_master
import reviews
import statusio
import timeline

SECS = 40.0
CUT = int(music.RATE)


def digest(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(folder).rglob("*")) if p.is_file()}


class Songs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.at = Path(cls.tmp.name).resolve()
        cls.back, cls.sung = music.backing(SECS), music.voice(SECS)
        song = cls.back + cls.sung
        cls.old = music.save(cls.at / "old.mp3", song)
        cls.intro = music.save(cls.at / "intro.mp3", np.concatenate([music.backing(6.5, seed=9), song]))
        cls.short = music.save(cls.at / "short.mp3", np.concatenate([song[:14 * CUT], song[23 * CUT:]]))
        other = np.concatenate([cls.sung[:12 * CUT], music.voice(SECS, seed=5)[12 * CUT:24 * CUT], cls.sung[24 * CUT:]])
        cls.retake = music.save(cls.at / "retake.mp3", cls.back + other)
        cls.louder = music.save(cls.at / "louder.mp3", song, filters="acompressor=threshold=-18dB:ratio=4,equalizer=f=3000:t=q:w=1:g=4,volume=4dB")


class Compare(Songs):
    def parts(self, new):
        return new_master.compare(self.old, new)["parts"]

    def test_the_same_song_mastered_again(self):
        parts = self.parts(self.louder)
        self.assertEqual(len(parts), 1)
        self.assertTrue(parts[0]["sure"])
        self.assertLessEqual(abs(parts[0]["start"] - parts[0]["from"]), 1)

    def test_a_longer_beginning(self):
        parts = self.parts(self.intro)
        self.assertEqual([p["from"] is None for p in parts], [True, False])
        self.assertAlmostEqual(parts[1]["start"] / 24, 6.5, delta=.2)
        self.assertAlmostEqual((parts[1]["start"] - parts[1]["from"]) / 24, 6.5, delta=.06)
        self.assertTrue(parts[1]["sure"])

    def test_a_piece_taken_out_of_the_middle(self):
        got = new_master.compare(self.old, self.short)
        parts = got["parts"]
        self.assertEqual(len(parts), 2)
        self.assertAlmostEqual(parts[1]["start"] / 24, 14, delta=.2)
        self.assertAlmostEqual((parts[1]["from"] - parts[1]["start"]) / 24, 9, delta=.06)
        lost = got["lost"]
        self.assertEqual(len(lost), 1)
        self.assertAlmostEqual(lost[0]["start"] / 24, 14, delta=.25)
        self.assertAlmostEqual(lost[0]["end"] / 24, 23, delta=.25)

    def test_a_shorter_beginning_and_a_little_more_at_the_end(self):
        song = self.back + self.sung
        for more in (.5, 3):
            with self.subTest(more=more):
                new = music.save(self.at / f"trim{more}.mp3", np.concatenate([song[10 * CUT:], music.backing(more, seed=9)]))
                parts = self.parts(new)
                self.assertAlmostEqual((parts[0]["from"] - parts[0]["start"]) / 24, 10, delta=.06)
                self.assertEqual(len(parts), 1 if more < 1 else 2)

    def test_the_edges_never_move_a_picture(self):
        part = dict(alike=1, sure=True)
        self.assertEqual(new_master._inside({**part, "start": 0, "end": 1010, "from": 0}, 1000), [{**part, "start": 0, "end": 1010, "from": 0}])
        cut = new_master._inside({**part, "start": 0, "end": 1100, "from": -40}, 1000)
        self.assertEqual([(p["start"], p["end"], p["from"]) for p in cut], [(0, 40, None), (40, 1040, 0), (1040, 1100, None)])

    def test_another_vocal_take_is_not_called_sure(self):
        parts = self.parts(self.retake)
        self.assertTrue(all(p["from"] is not None and abs(p["start"] - p["from"]) <= 1 for p in parts), parts)
        unsure = [(p["start"] / 24, p["end"] / 24) for p in parts if not p["sure"]]
        self.assertEqual(len(unsure), 1, parts)
        self.assertAlmostEqual(unsure[0][0], 12, delta=1)
        self.assertAlmostEqual(unsure[0][1], 24, delta=1)

    def test_another_song_is_refused(self):
        with self.assertRaises(reviews.Blocked):
            new_master.compare(self.old, music.save(self.at / "other.mp3", music.backing(SECS, seed=77) + music.voice(SECS, seed=78)))

    def test_another_tempo_is_told(self):
        faster = self.at / "faster.mp3"
        import subprocess
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(self.old), "-af", "atempo=1.03", str(faster)], check=True)
        with self.assertRaises(reviews.Blocked):
            new_master.compare(self.old, faster)


class Replace(Songs):
    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.projects = Path(tmp.name).resolve()
        self.d = jobs.legacy_job(self.projects, "clips", bounds=[0, 5, 10.5, 16, 21, 26.5, 32, 40.0])
        shutil.copy2(self.old, self.d / "song/song.mp3")
        statusio.write(self.d / "song/lines.json", [dict(start=s, end=s + 3, text=f"บรรทัดที่ {i}") for i, s in enumerate((1, 6, 11, 17, 24, 28, 33))])

    def go(self, song, **args):
        found = new_master.look(self.d, song)
        return new_master.replace(self.d, song, found, **args)

    def test_the_old_project_is_not_touched(self):
        before = digest(self.d)
        new = self.go(self.short)
        self.assertEqual(digest(self.d), before)
        self.assertNotEqual(new, self.d)
        self.assertEqual({p.name for p in self.projects.iterdir()}, {self.d.name, new.name})

    def pictures(self, d):
        """(clip file bytes, frame in it) shown at every frame of the song, None where there is none."""
        tl, out = timeline.view(d), []
        for s in tl["shots"]:
            take = tl["takes"].get(s["take"])
            for k in range(s["end"] - s["start"]):
                out.append((hashlib.sha256(timeline.take_file(d, take).read_bytes()).hexdigest(), round((take["head"] + (s["in"] + k) / 24) * 24)) if take else None)
        return out

    def test_pictures_stay_on_their_music(self):
        for song in (self.intro, self.short):
            with self.subTest(song=song.name):
                found = new_master.look(self.d, song)
                old, new_d = self.pictures(self.d), self.go(song)
                new = self.pictures(new_d)
                self.assertEqual(len(new), found["frames"])
                for p in found["parts"]:
                    got = new[p["start"]:p["end"]]
                    if p["from"] is None:
                        self.assertEqual(set(got), {None})
                        continue
                    want = old[p["from"]:p["from"] + len(got)]
                    self.assertTrue(all(a[0] == b[0] and abs(a[1] - b[1]) <= 1 for a, b in zip(got, want)))
                self.assertEqual(timeline.view(new_d)["shots"][0]["start"], 0)

    def test_the_new_film_can_be_made_and_shows_the_same_pictures(self):
        import clips
        from types import SimpleNamespace
        new = self.go(self.short)
        with self.assertRaises(reviews.Blocked):  # a person looks first
            clips.assemble(SimpleNamespace(project=new, out="final/mv_raw.mp4"))
        statusio.update(new / "status.json", lambda st: st["approvals"].update(assemble={"at": "now"}))
        clips.assemble(SimpleNamespace(project=new, out="final/mv_raw.mp4"))
        clips.assemble(SimpleNamespace(project=self.d, out="final/mv_raw.mp4"))
        shown, before = jobs.frames_of(new / "final/mv_raw.mp4"), jobs.frames_of(self.d / "final/mv_raw.mp4")
        self.assertEqual(len(shown), timeline.view(new)["frames"])
        for p in new_master.look(self.d, self.short)["parts"]:
            pairs = list(zip(shown[p["start"]:p["end"]], before[p["from"]:]))
            wrong = [i for i, (x, y) in enumerate(pairs) if abs(x - y) > jobs.STEP + 2 and jobs.STEP * jobs.LEVELS - abs(x - y) > jobs.STEP + 2]
            self.assertEqual(wrong, [], "at most one frame beside the old film")

    def test_half_a_second_more_needs_no_new_clip(self):
        new_song = music.save(self.at / "tail.mp3", np.concatenate([(self.back + self.sung)[10 * CUT:], music.backing(.5, seed=9)]))
        new = self.go(new_song)
        self.assertNotIn(None, self.pictures(new))
        self.assertEqual(timeline.problems(new, timeline.view(new)), [])
        self.assertEqual(statusio.read(new / "clips/clips.json")["clips"][-1]["end"], round(timeline.view(new)["frames"] / 24, 3))

    def test_a_film_shorter_than_its_song_leaves_clips_that_can_be_made(self):
        tl = timeline.view(self.d)
        film, song = tl["frames"], tl["frames"] + 90 * 24
        same = {"start": 0, "end": song, "from": 0, "alike": 1, "sure": True}
        for part in (same, {**same, "from": film}):  # pictures and then none, no pictures at all
            with self.subTest(part=part["from"]):
                cut = new_master._cut(tl, {"parts": [part]}, ())
                self.assertEqual([a["end"] for a in cut[:-1]], [b["start"] for b in cut[1:]])
                self.assertEqual((cut[0]["start"], cut[-1]["end"]), (0, song))
                self.assertLessEqual(max(s["end"] - s["start"] for s in cut if not s["take"]), 8 * 24)

    def test_new_parts_are_the_ones_still_to_make(self):
        cj = statusio.read(self.go(self.intro) / "clips/clips.json")
        import clips
        import flow
        waiting = clips.pick(cj["clips"], ["todo"])
        self.assertEqual([c["id"] for c in waiting], [c["id"] for c in cj["clips"] if c["state"] != "done"])
        self.assertTrue(waiting and all(map(flow.fresh, waiting)))

    def test_only_what_is_unsure_asks_for_a_look(self):
        new = self.go(self.retake)
        tl = timeline.view(new)
        flagged = [s for s in tl["shots"] if s["id"] in timeline.needs_review(new, tl)]
        self.assertTrue(flagged)
        self.assertGreaterEqual(min(s["start"] for s in flagged) / 24, 10.9)
        self.assertLessEqual(max(s["end"] for s in flagged) / 24, 25)

    def test_an_unsure_part_can_be_left_open(self):
        found = new_master.look(self.d, self.retake)
        n = next(i for i, p in enumerate(found["parts"]) if not p["sure"])
        new = self.go(self.retake, leave=[n])
        self.assertIn(None, self.pictures(new))

    def test_words_move_with_the_music(self):
        new = self.go(self.short)
        lines = lyric_edit.load(new)["lines"]
        self.assertNotIn("บรรทัดที่ 3", [x["text"] for x in lines])
        self.assertAlmostEqual(next(x["start"] for x in lines if x["text"] == "บรรทัดที่ 4"), 15, delta=.1)

    def test_nothing_paid_is_carried_over_or_started(self):
        new = self.go(self.intro)
        st = statusio.read(new / "status.json")
        self.assertEqual(st["creditsUsed"], 0)
        self.assertNotIn("video", st["approvals"])
        cj = statusio.read(new / "clips/clips.json")
        self.assertEqual({c.get("task") for c in cj["clips"]} - {None, ""}, set())

    def test_looks_and_locks_come_along(self):
        sid = timeline.view(self.d)["shots"][1]["id"]
        timeline.change(self.d, lambda tl: timeline.lock(dressing.dress(tl, sid, {"look": {"preset": "warm"}}), [sid]), rev=0, request="a")
        new = self.go(self.intro)
        dressed = [s for s in timeline.view(new)["shots"] if s.get("dress")]
        self.assertEqual([(s["dress"]["look"]["preset"], s["locked"]) for s in dressed], [("warm", True)])

    def test_unfinished_or_running_work_is_refused(self):
        cj = statusio.read(self.d / "clips/clips.json")
        cj["clips"][2]["state"] = "running"
        statusio.write(self.d / "clips/clips.json", cj)
        with self.assertRaises(reviews.Blocked):
            self.go(self.intro)


if __name__ == "__main__":
    unittest.main()
