"""Editing the board before the pictures exist: the clip plan and shot texts follow, and nothing is lost on a crash."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fixtures_jobs as jobs
import harness
import clips
import reviews
import statusio
import storyboard
import timeline


class Case(unittest.TestCase):
    mode = "parts45"

    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), self.mode, media=False, state="todo")
        self.n = 0

    def do(self, fn, *args, **kw):
        self.n += 1
        return timeline.change(self.d, lambda tl: fn(tl, *args, **kw), rev=timeline.view(self.d)["rev"], request=f"r{self.n}")

    def shots(self):
        return timeline.view(self.d)["shots"]

    def ids(self):
        return [s["id"] for s in self.shots()]

    def text(self, cid):
        return (self.d / f"clips/{cid}.txt").read_text(encoding="utf-8")

    def rows(self):
        return statusio.read(self.d / "clips/clips.json")["clips"]

    def valid(self):
        cj = statusio.read(self.d / "clips/clips.json")
        end = 0
        for c in cj["clips"]:
            self.assertAlmostEqual(c["start"], end, places=3)
            self.assertAlmostEqual(c["end"] - c["start"], c["dur"], places=2)
            end = c["end"]
        self.assertAlmostEqual(end, cj["total"], places=2)
        for c in cj["clips"]:
            head = c["start"] - max(0, c["start"] - .3)
            times = [timeline.TIMED_SHOT.match(line) for line in self.text(c["id"]).splitlines()]
            times = [m for m in times if m]
            self.assertEqual([int(m.group(2)) for m in times], list(range(1, len(times) + 1)))
            self.assertLessEqual(float(times[0].group(1)), head + .001)


class Parts(Case):
    def test_swapping_two_shots_of_a_part_rewrites_its_text(self):
        a, b, c, e, f = self.ids()
        self.do(timeline.move, a, 1)
        self.assertEqual(self.ids(), [b, a, c, e, f])
        lines = self.text("c01").splitlines()
        self.assertEqual(lines[0], "[0.000-1.500s] Shot 1 (CU): Mina")
        self.assertEqual(lines[1], "[1.500-3.500s] Shot 2 (wide): city")
        self.assertIn("Shot 3 (MS): walk", lines[2])
        self.valid()

    def test_a_shot_moved_to_the_next_part_belongs_to_it(self):
        a, b, c, e, f = self.ids()
        self.do(timeline.move, a, 3)
        self.assertEqual(self.ids(), [b, c, e, a, f])
        self.assertNotIn("city", self.text("c01"))
        self.assertIn("city", self.text("c02"))
        self.valid()
        self.assertEqual([(s["clip"], s["n"]) for s in self.shots()], [("c01", 1), ("c01", 2), ("c02", 1), ("c02", 2), ("c02", 3)])

    def test_the_ids_stay_after_closing_and_opening(self):
        self.do(timeline.move, self.ids()[0], 3)
        saved = self.ids()
        self.assertEqual(self.ids(), saved)
        self.assertEqual(timeline.view(self.d)["rev"], 1)

    def test_rewriting_one_shot_keeps_the_others(self):
        b = self.ids()[1]
        self.do(storyboard.describe, b, "(CU, 85mm): Mina laughs\nsoft rain behind her")
        self.assertEqual(self.text("c01").splitlines(), [
            "[0.000-2.000s] Shot 1 (wide): city", "[2.000-3.500s] Shot 2 (CU, 85mm): Mina laughs", "soft rain behind her",
            "[3.500-6.040s] Shot 3 (MS): walk"])
        self.assertEqual(self.shots()[1]["text"], "(CU, 85mm): Mina laughs\nsoft rain behind her")

    def test_lines_before_the_first_shot_stay_in_the_file(self):
        (self.d / "clips/c01.txt").write_text("WORLD: night city\n" + self.text("c01"), encoding="utf-8")
        self.do(timeline.move, self.ids()[0], 1)
        self.assertEqual(self.text("c01").splitlines()[0], "WORLD: night city")

    def test_undo_brings_the_plan_and_texts_back(self):
        plan, texts = self.rows(), [self.text(c) for c in ("c01", "c02")]
        self.do(timeline.move, self.ids()[0], 3)
        self.do(storyboard.describe, self.ids()[0], "(CU): someone else")
        for n in (1, 2):
            timeline.undo(self.d, rev=timeline.view(self.d)["rev"], request=f"u{n}")
        self.assertEqual([self.text(c).split() for c in ("c01", "c02")], [t.split() for t in texts])
        self.assertEqual([(c["id"], c["start"], c["end"]) for c in self.rows()], [(c["id"], c["start"], c["end"]) for c in plan])

    def test_a_locked_shot_keeps_its_words_and_place(self):
        a, b, c, e, f = self.ids()
        self.do(timeline.lock, [c], True)
        with self.assertRaises(reviews.Blocked):
            self.do(storyboard.describe, c, "(CU): changed")
        before = next(s for s in self.shots() if s["id"] == c)
        self.do(timeline.move, a, 1)
        self.do(storyboard.describe, b, "(CU): changed")
        self.assertEqual({k: v for k, v in before.items() if k != "n"},
                         {k: v for k, v in next(s for s in self.shots() if s["id"] == c).items() if k != "n"})

    def test_a_part_that_no_model_can_make_is_refused(self):
        cj = statusio.read(self.d / "clips/clips.json")
        with patch.object(storyboard, "MAX_CLIP_S", 6.1), self.assertRaises(reviews.Blocked):
            self.do(timeline.move, self.ids()[3], 1)
        self.assertEqual(statusio.read(self.d / "clips/clips.json"), cj)

    def test_the_original_plan_is_kept(self):
        plan = self.rows()
        self.do(timeline.move, self.ids()[0], 3)
        kept = json.loads(next((self.d / "edit").glob("plan-*/clips.json")).read_text(encoding="utf-8"))
        self.assertEqual(kept["clips"], plan)

    def test_a_crash_half_way_is_finished_on_the_next_start(self):
        real, count = statusio.write, []

        def crash(path, data):
            real(path, data)
            if Path(path).name == "pending.json":
                count.append(1)
                raise KeyboardInterrupt
        with patch.object(statusio, "write", crash), self.assertRaises(KeyboardInterrupt):
            self.do(timeline.move, self.ids()[0], 3)
        self.assertEqual(len(count), 1)
        self.assertEqual([s["clip"] for s in self.shots()], ["c01", "c01", "c02", "c02", "c02"])
        self.assertIn("city", self.text("c02"))
        self.valid()
        self.assertFalse((self.d / "edit/pending.json").exists())

    def test_an_open_price_gate_goes_stale(self):
        gate = {"auto": "video", "key": "video-1", "token": "t", "title": "ยืนยันสร้างวิดีโอ", "credits": 100}
        statusio.update(self.d / "status.json", lambda st: st.update(gate=gate, state="waiting", approvals={"video": {"at": "x"}}))
        self.do(timeline.move, self.ids()[0], 1)
        st = statusio.read(self.d / "status.json")
        self.assertTrue(st["gate"]["stale"])
        self.assertNotIn("video", st["approvals"])
        with self.assertRaises(reviews.Blocked) as stop:
            reviews.submit(self.d, {"action": "approve", "gate": "video-1", "token": "t", "at": "now"})
        self.assertIn("ราคา", str(stop.exception))

    def test_a_lock_alone_does_not_touch_the_plan(self):
        before = (self.d / "clips/clips.json").stat().st_mtime_ns
        self.do(timeline.lock, [self.ids()[0]], True)
        self.assertEqual((self.d / "clips/clips.json").stat().st_mtime_ns, before)

    def test_nothing_changes_while_the_clip_is_being_made(self):
        statusio.update(self.d / "clips/clips.json", lambda cj: cj["clips"][0].update(state="run", task="t1", runPid=1))
        with self.assertRaises(reviews.Blocked):
            self.do(timeline.move, self.ids()[0], 1)


class Clips(Case):
    mode = "clips"

    def test_a_moved_clip_takes_its_text_along(self):
        (self.d / "clips/c02.txt").write_text("Shot 1 (CU): the ring\n", encoding="utf-8")
        a, b, c, e, f = self.ids()
        self.do(timeline.move, b, 3)
        self.assertEqual([r["id"] for r in self.rows()], ["c01", "c03", "c04", "c02", "c05"])
        self.assertEqual(self.text("c02"), "Shot 1 (CU): the ring\n")
        end = 0
        for r in self.rows():
            self.assertAlmostEqual(r["start"], end, places=3)
            end = r["end"]
        self.assertAlmostEqual(end, 12.011, places=3)

    def test_the_words_of_the_song_follow_the_time_not_the_picture(self):
        rows = self.rows()
        for i, line in enumerate(["หนึ่ง", "สอง", "สาม", "สี่", "ห้า"]):
            rows[i]["line"] = line
        cj = statusio.read(self.d / "clips/clips.json")
        statusio.write(self.d / "clips/clips.json", {**cj, "clips": rows})
        self.do(timeline.move, self.ids()[0], 1, keep="cuts")
        self.assertEqual([(r["id"], r["line"]) for r in self.rows()][:2], [("c02", "หนึ่ง"), ("c01", "สอง")])

    def test_who_and_where_can_be_changed(self):
        for kind, name in (("cast", "ken"), ("cast", "mina"), ("locations", "beach")):
            (self.d / "design" / kind).mkdir(parents=True, exist_ok=True)
            (self.d / "design" / kind / f"{name}.jpg").write_bytes(b"x")
        sid = self.ids()[1]
        self.do(storyboard.cast, sid, chars=["ken", "mina"], location="beach", known=storyboard.known(self.d))
        row = next(r for r in self.rows() if r["id"] == "c02")
        self.assertEqual((row["chars"], row["location"]), (["ken", "mina"], "beach"))
        with self.assertRaises(reviews.Blocked):
            self.do(storyboard.cast, sid, chars=["nobody"], location="beach", known=storyboard.known(self.d))


class Mixed(Case):
    """The hook is filmed, the rest is still a plan."""
    mode = "clips"

    def setUp(self):
        super().setUp()
        (self.d / "clips/c02.mp4").write_bytes(b"done")
        statusio.update(self.d / "clips/clips.json", lambda cj: cj["clips"][1].update(state="done", version=1, head=.3, credits=30, task="t"))

    def test_the_unfilmed_part_can_still_be_rearranged(self):
        a, b, c, e, f = self.ids()
        self.do(timeline.move, c, 3)
        self.assertEqual(self.ids(), [a, b, e, c, f])
        self.assertEqual([r["id"] for r in self.rows()], ["c01", "c02", "c04", "c03", "c05"])
        self.assertEqual(self.shots()[1]["take"], "c02v1")

    def test_an_unfilmed_shot_cannot_jump_over_a_filmed_one(self):
        with self.assertRaises(reviews.Blocked) as stop:
            self.do(timeline.move, self.ids()[0], 2)
        self.assertIn("ยังไม่มีภาพ", str(stop.exception))


if __name__ == "__main__":
    unittest.main()
