"""Colour, transitions and speed of a shot: exact frames, undo, and nothing slips against the song."""
import unittest
from types import SimpleNamespace

import fixtures_jobs as jobs
import harness  # noqa: F401
import clips
import dressing
import reviews
import timeline
from test_timeline import Case, Rendering


class Rules(Case):
    def dress(self, i, **set_):
        return self.do(dressing.dress, self.ids()[i], set_)

    def test_only_what_differs_from_normal_is_kept(self):
        tl = self.dress(1, look={"preset": "warm", "light": 0.2}, into={"type": "fade_black", "frames": 12})
        self.assertEqual(tl["shots"][1]["dress"], {"look": {"preset": "warm", "light": 0.2}, "into": {"type": "fade_black", "frames": 12}})
        tl = self.dress(1, look=None, into={"type": "cut"}, rate=1)
        self.assertNotIn("dress", tl["shots"][1])

    def test_nonsense_is_refused(self):
        for bad in ({"look": {"preset": "x"}}, {"look": {"light": 5}}, {"look": {"light": "1"}}, {"rate": 0}, {"rate": True}, {"rate": 9},
                    {"into": {"type": "spin", "frames": 5}}, {"into": {"type": "dissolve", "frames": 5000}}, {"focus": 2}, {"other": 1}, {}):
            with self.subTest(bad=bad), self.assertRaises(reviews.Blocked):
                self.dress(1, **bad)

    def test_a_locked_shot_is_left_alone(self):
        self.do(timeline.lock, [self.ids()[1]], True)
        with self.assertRaises(reviews.Blocked):
            self.dress(1, rate=0.5)

    def test_the_song_has_no_shot_before_the_first(self):
        with self.assertRaises(reviews.Blocked):
            self.dress(0, into={"type": "dissolve", "frames": 6})
        self.dress(0, into={"type": "fade_black", "frames": 24})

    def test_faster_needs_more_recorded_picture(self):
        with self.assertRaises(reviews.Blocked):
            self.dress(1, rate=2)
        tl = self.dress(1, rate=0.5)
        self.assertFalse(timeline.in_sync(tl, tl["shots"][1]))

    def test_a_change_of_look_goes_back_to_review_and_undo_removes_it(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        timeline.approve(self.d)
        self.dress(2, look={"preset": "bw"})
        self.assertEqual(timeline.needs_review(self.d), [self.ids()[2]])
        tl = timeline.undo(self.d, rev=timeline.view(self.d)["rev"], request="u")
        self.assertNotIn("dress", tl["shots"][2])

    def test_where_the_face_is_does_not_need_a_new_review(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        timeline.approve(self.d)
        self.dress(2, focus=0.2)
        self.assertEqual(timeline.needs_review(self.d), [])

    def test_a_split_slow_shot_goes_on_where_it_was(self):
        self.dress(1, rate=0.5)
        s = timeline.view(self.d)["shots"][1]
        tl = self.do(timeline.split, s["id"], s["start"] + 20)
        a, b = tl["shots"][1:3]
        self.assertEqual(b["in"], a["in"] + 10)
        self.assertTrue(timeline.continuous(a, b))
        self.assertEqual(len(self.do(timeline.join, b["id"])["shots"]), 5)

    def test_shots_that_look_different_are_not_joined(self):
        s = timeline.view(self.d)["shots"][1]
        tl = self.do(timeline.split, s["id"], s["start"] + 20)
        self.do(dressing.dress, tl["shots"][2]["id"], {"look": {"preset": "bw"}})
        with self.assertRaises(reviews.Blocked):
            self.do(timeline.join, tl["shots"][2]["id"])

    def test_the_same_look_for_the_whole_song_leaves_locked_shots(self):
        self.do(timeline.lock, [self.ids()[3]], True)
        tl = self.do(dressing.dress_all, {"preset": "film"})
        self.assertEqual(["dress" in s for s in tl["shots"]], [True, True, True, False, True])


class Pictures(Rendering):
    def film(self, name="x"):
        clips.assemble(SimpleNamespace(project=self.d, out=f"final/{name}.mp4"))
        return jobs.frames_of(self.d / f"final/{name}.mp4")

    def dress(self, i, **set_):
        return self.do(dressing.dress, self.ids()[i], set_)

    def test_brighter_touches_only_that_shot(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        before = self.film()
        tl = self.dress(1, look={"light": 0.5})
        after = self.film()
        a, b = tl["shots"][1]["start"], tl["shots"][1]["end"]
        self.assertEqual(len(after), len(before))
        self.close(after[:a] + after[b:], before[:a] + before[b:])
        self.assertTrue(all(y > x + 15 for x, y in zip(before[a:b], after[a:b])))

    def test_a_dip_to_black_sits_on_the_cut(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        before = self.film()
        tl = self.dress(2, into={"type": "fade_black", "frames": 12})
        after, cut = self.film(), tl["shots"][2]["start"]
        self.assertLess(max(after[cut - 1:cut + 1]), 40)
        self.close(after[:cut - 6] + after[cut + 6:], before[:cut - 6] + before[cut + 6:])

    def test_a_dissolve_blends_the_shot_before_and_ends_on_time(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        before = self.film()
        tl = self.dress(2, into={"type": "dissolve", "frames": 6})
        after, cut = self.film(), tl["shots"][2]["start"]
        self.close(after[:cut] + after[cut + 6:], before[:cut] + before[cut + 6:])
        shot, take = tl["shots"][1], tl["takes"][tl["shots"][1]["take"]]
        first = round(take["head"] * 24 + shot["in"]) + shot["end"] - shot["start"] + 7 * (int(shot["clip"][1:]) - 1)
        for k in (1, 3, 5):
            old, new = jobs.grey(first + k), before[cut + k]
            self.assertAlmostEqual(after[cut + k], old + (new - old) * k / 6, delta=14)

    def test_half_speed_shows_every_picture_twice(self):
        tl = self.dress(1, rate=0.5)
        shot, take = tl["shots"][1], tl["takes"][tl["shots"][1]["take"]]
        got = self.film()[shot["start"]:shot["end"]]
        first = round(take["head"] * 24 + shot["in"])
        self.close(got, [jobs.grey(first + k // 2 + 7) for k in range(shot["end"] - shot["start"])])

    def test_the_finished_file_is_old_after_a_colour_change(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        self.film("mv_raw")
        self.assertEqual(timeline.delivery_problem(self.d, self.d / "final/mv_raw.mp4"), "")
        self.dress(1, focus=0.1)
        self.assertEqual(timeline.delivery_problem(self.d, self.d / "final/mv_raw.mp4"), "")
        self.dress(1, look={"preset": "bw"})
        self.assertIn("ประกอบ", timeline.delivery_problem(self.d, self.d / "final/mv_raw.mp4"))


del Case, Rendering  # their own tests run in test_timeline

if __name__ == "__main__":
    unittest.main()
