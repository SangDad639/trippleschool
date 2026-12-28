"""The editable timeline: built from old projects, stable shot ids, locks, undo, crash recovery, exact frames."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fixtures_jobs as jobs
import harness  # noqa: F401  (puts tools/ on the path)
import clips
import entitlement
import reviews
import statusio
import timeline
import timeline_ops


class Case(unittest.TestCase):
    mode, media = "clips", False

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), self.mode, media=self.media)
        if not self.media:  # size/time identify a take; the pictures themselves are not needed here
            for r in json.loads((self.d / "clips/clips.json").read_text(encoding="utf-8"))["clips"]:
                (self.d / f"clips/{r['id']}.mp4").write_bytes(b"take one of " + r["id"].encode())
        gate = patch.object(entitlement, "require", lambda *a, **k: None)
        gate.start()
        self.addCleanup(gate.stop)
        self.n = 0

    def do(self, fn, *args, request=None, rev=None, **kw):
        self.n += 1
        return timeline.change(self.d, lambda tl: fn(tl, *args, **kw), request=request or f"req-{self.n}",
                               rev=timeline.view(self.d)["rev"] if rev is None else rev)

    def ids(self, tl=None):
        return [s["id"] for s in (tl or timeline.view(self.d))["shots"]]

    def redo_clip(self, cid, body=b"take two, longer"):
        """What clips.py does when a clip is made again: old file to clips/old, version + 1."""
        cj = statusio.read(self.d / "clips/clips.json")
        c = next(c for c in cj["clips"] if c["id"] == cid)
        (self.d / "clips/old").mkdir(exist_ok=True)
        shutil.move(self.d / f"clips/{cid}.mp4", self.d / f"clips/old/{cid}_v{c['version']}.mp4")
        (self.d / f"clips/{cid}.mp4").write_bytes(body)
        c["version"] += 1
        statusio.write(self.d / "clips/clips.json", cj)


class OpeningOldWork(Case):
    def test_one_clip_per_line_gives_one_shot_per_clip(self):
        tl = timeline.view(self.d)
        self.assertEqual([s["clip"] for s in tl["shots"]], ["c01", "c02", "c03", "c04", "c05"])
        self.assertEqual([s["take"] for s in tl["shots"]], ["c01v1", "c02v1", "c03v1", "c04v1", "c05v1"])

    def test_shots_cover_the_song_without_gaps_on_whole_frames(self):
        tl = timeline.view(self.d)
        self.assertEqual(tl["shots"][0]["start"], 0)
        self.assertEqual(tl["shots"][-1]["end"], round(12.011 * 24))
        for a, b in zip(tl["shots"], tl["shots"][1:]):
            self.assertEqual(a["end"], b["start"])

    def test_looking_writes_nothing(self):
        before = jobs.tree(self.d, skip=())
        timeline.view(self.d)
        self.assertEqual(jobs.tree(self.d, skip=()), before)

    def test_ids_are_the_same_every_time(self):
        self.assertEqual(self.ids(), self.ids())
        self.assertEqual(len(set(self.ids())), 5)

    def test_editing_never_touches_the_old_files(self):
        before = jobs.tree(self.d)
        self.do(timeline.move, self.ids()[0], 3)
        after = {k: v for k, v in jobs.tree(self.d).items() if not k.endswith(".lock")}
        self.assertEqual(after, before)

    def test_a_planned_job_without_footage_opens(self):
        d = jobs.legacy_job(self.d.parent, "clips", media=False, state="todo", pid="20261101-111111-plan")
        tl = timeline.view(d)
        self.assertEqual([s["take"] for s in tl["shots"]], [None] * 5)
        self.assertEqual({p["why"] for p in timeline.problems(d, tl)}, {"no_take"})


class OpeningOldParts(Case):
    mode = "parts45"

    def test_one_long_file_holds_many_shots(self):
        tl = timeline.view(self.d)
        self.assertEqual([(s["clip"], s["n"]) for s in tl["shots"]], [("c01", 1), ("c01", 2), ("c01", 3), ("c02", 1), ("c02", 2)])
        self.assertEqual([s["start"] for s in tl["shots"]], [0, 48, 84, round(6.04 * 24), round((5.74 + 2.3) * 24)])
        self.assertEqual([s["in"] for s in tl["shots"][:3]], [0, 48, 84])

    def test_untouched_neighbours_from_one_file_stay_one_piece(self):
        tl = timeline.view(self.d)
        self.assertEqual([(s["name"], s["frames"]) for s in timeline.segments(self.d, tl)],
                         [("c01v1", 145), ("c02v1", 143)])

    def test_text_without_times_is_one_shot(self):
        (self.d / "clips/c01.txt").write_text("Shot 1: a\nShot 2: b\n", encoding="utf-8")
        self.assertEqual(sum(s["clip"] == "c01" for s in timeline.view(self.d)["shots"]), 1)


class Moving(Case):
    def test_the_id_travels_with_the_picture_and_other_cuts_stay(self):
        a, b, c, e, f = self.ids()
        before = timeline.view(self.d)["shots"]
        tl = self.do(timeline.move, b, 3)
        self.assertEqual(self.ids(tl), [a, c, e, b, f])
        self.assertEqual(tl["shots"][0], before[0])
        self.assertEqual(tl["shots"][4], before[4])
        moved = next(s for s in tl["shots"] if s["id"] == b)
        self.assertEqual((moved["take"], moved["end"] - moved["start"]), ("c02v1", before[1]["end"] - before[1]["start"]))

    def test_a_locked_shot_never_shifts(self):
        a, b, c, e, f = self.ids()
        self.do(timeline.lock, [c], True)
        with self.assertRaises(reviews.Blocked):
            self.do(timeline.move, a, 4)
        self.assertEqual(self.ids(), [a, b, c, e, f])

    def test_keeping_the_cuts_moves_pictures_around_a_locked_shot(self):
        a, b, c, e, f = self.ids()
        cuts = [(s["start"], s["end"]) for s in timeline.view(self.d)["shots"]]
        self.do(timeline.lock, [c], True)
        tl = self.do(timeline.move, a, 4, keep="cuts")
        self.assertEqual(self.ids(tl), [b, e, c, f, a])
        self.assertEqual([(s["start"], s["end"]) for s in tl["shots"]], cuts)

    def test_a_locked_shot_cannot_be_moved_itself(self):
        a = self.ids()[0]
        self.do(timeline.lock, [a], True)
        with self.assertRaises(reviews.Blocked):
            self.do(timeline.move, a, 2)

    def test_too_little_footage_is_reported_not_stretched(self):
        tl = self.do(timeline.move, self.ids()[4], 0, keep="cuts")   # 2.0 s of pictures into a 2.5 s slot
        self.assertEqual([p["why"] for p in timeline.problems(self.d, tl)], [])  # the spare handles cover it
        tl["takes"]["c05v1"]["secs"] = 2
        self.assertEqual([(p["id"], p["why"]) for p in timeline.problems(self.d, tl)], [(self.ids()[0], "short")])


class Cutting(Case):
    mode = "parts45"

    def test_moving_a_cut_keeps_everything_else_in_sync(self):
        first, second = self.ids()[:2]
        tl = self.do(timeline.roll, second, 50)
        a, b, c = tl["shots"][:3]
        self.assertEqual((a["end"], b["start"], b["in"]), (50, 50, 50))
        self.assertEqual((c["start"], c["in"]), (84, 84))

    def test_a_cut_next_to_a_locked_shot_is_refused(self):
        first, second = self.ids()[:2]
        self.do(timeline.lock, [first], True)
        with self.assertRaises(reviews.Blocked):
            self.do(timeline.roll, second, 50)

    def test_a_cut_cannot_swallow_a_shot(self):
        second = self.ids()[1]
        for frame in (0, 84, 200, -5):
            with self.assertRaises(reviews.Blocked):
                self.do(timeline.roll, second, frame)

    def test_a_cut_cannot_go_past_the_recorded_picture(self):
        tl = timeline.view(self.d)
        c02 = next(s for s in tl["shots"] if s["clip"] == "c02")
        with self.assertRaises(reviews.Blocked):
            self.do(timeline.roll, c02["id"], c02["start"] - 20)  # c02 only has 0.3 s before its first frame

    def test_splitting_and_joining(self):
        first = self.ids()[0]
        tl = self.do(timeline.split, first, 20)
        a, b = tl["shots"][:2]
        self.assertEqual((a["id"], a["end"], b["start"], b["in"], b["take"]), (first, 20, 20, 20, a["take"]))
        self.assertEqual(len(set(self.ids(tl))), 6)
        tl = self.do(timeline.join, b["id"])
        self.assertEqual((tl["shots"][0]["id"], tl["shots"][0]["end"]), (first, 48))

    def test_only_one_continuous_picture_can_be_joined(self):
        tl = timeline.view(self.d)
        with self.assertRaises(reviews.Blocked):
            self.do(timeline.join, next(s["id"] for s in tl["shots"] if s["clip"] == "c02"))


class History(Case):
    def test_undo_and_redo(self):
        start = self.ids()
        moved = self.ids(self.do(timeline.move, start[0], 2))
        self.do(timeline.lock, [start[3]], True)
        self.assertEqual(self.ids(timeline.undo(self.d, rev=2, request="u1")), moved)
        tl = timeline.undo(self.d, rev=3, request="u2")
        self.assertEqual(self.ids(tl), start)
        self.assertFalse(tl["undo"])
        self.assertEqual(self.ids(timeline.redo(self.d, rev=4, request="u3")), moved)

    def test_undo_does_not_go_back_to_a_cut_the_clips_were_not_made_for(self):
        cj = statusio.read(self.d / "clips/clips.json")
        for c in cj["clips"]:
            c.update(state="todo", version=0, task="")
            (self.d / f"clips/{c['id']}.mp4").rename(self.d / f"made-{c['id']}.mp4")
        statusio.write(self.d / "clips/clips.json", cj)
        tl = timeline.view(self.d)
        tl = timeline.change(self.d, lambda t: timeline_ops.roll(t, t["shots"][1]["id"], t["shots"][1]["start"] + 12), rev=tl["rev"], request="cut")
        cj = statusio.read(self.d / "clips/clips.json")
        for c in cj["clips"]:
            c.update(state="done", version=1)
            (self.d / f"made-{c['id']}.mp4").rename(self.d / f"clips/{c['id']}.mp4")
        statusio.write(self.d / "clips/clips.json", cj)
        filmed = timeline.view(self.d)
        with self.assertRaises(reviews.Blocked) as stop:
            timeline.undo(self.d, rev=filmed["rev"], request="back")
        self.assertIn("สร้างวิดีโอ", str(stop.exception))
        self.assertEqual(timeline.view(self.d)["shots"], filmed["shots"])

    def test_nothing_to_undo_says_so(self):
        with self.assertRaises(reviews.Blocked):
            timeline.undo(self.d, rev=0, request="u")

    def test_a_new_edit_ends_redo(self):
        ids = self.ids()
        self.do(timeline.move, ids[0], 2)
        timeline.undo(self.d, rev=1, request="u")
        self.assertEqual(self.do(timeline.lock, [ids[1]], True)["redo"], [])

    def test_the_same_command_twice_counts_once(self):
        ids = self.ids()
        one = self.do(timeline.move, ids[0], 1, request="same")
        two = self.do(timeline.move, ids[0], 1, request="same", rev=0)
        self.assertEqual((one["rev"], two["rev"]), (1, 1))

    def test_an_old_tab_cannot_overwrite_newer_work(self):
        ids = self.ids()
        self.do(timeline.move, ids[0], 1)
        with self.assertRaises(timeline.Stale):
            self.do(timeline.move, ids[4], 0, rev=0)

    def test_closing_and_opening_again_keeps_the_edit(self):
        want = self.do(timeline.move, self.ids()[0], 3)
        self.assertEqual(timeline.view(self.d), want)

    def test_a_broken_file_is_recovered_from_the_last_save(self):
        want = self.do(timeline.move, self.ids()[0], 3)
        (self.d / "edit/timeline.json").write_text('{"format": 1, "shots": [', encoding="utf-8")
        got = timeline.view(self.d)
        self.assertEqual((self.ids(got), got["rev"]), (self.ids(want), want["rev"]))
        self.do(timeline.lock, [self.ids()[0]], True)
        self.assertEqual(len(list((self.d / "edit").glob("timeline.broken-*"))), 1)

    def test_a_newer_file_format_is_left_alone(self):
        self.do(timeline.move, self.ids()[0], 3)
        path = self.d / "edit/timeline.json"
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "format": 99}), encoding="utf-8")
        with self.assertRaises(reviews.Blocked):
            timeline.view(self.d)


class Takes(Case):
    def test_a_clip_made_again_replaces_the_picture(self):
        self.do(timeline.lock, [self.ids()[4]], True)
        self.redo_clip("c02")
        tl = timeline.view(self.d)
        self.assertEqual(tl["shots"][1]["take"], "c02v2")
        self.assertEqual(timeline.take_file(self.d, tl["takes"]["c02v2"]).name, "c02.mp4")

    def test_a_locked_shot_keeps_its_picture(self):
        self.do(timeline.lock, [self.ids()[1]], True)
        self.redo_clip("c02")
        tl = timeline.view(self.d)
        self.assertEqual(tl["shots"][1]["take"], "c02v1")
        self.assertEqual(timeline.take_file(self.d, tl["takes"]["c02v1"]).name, "c02_v1.mp4")

    def test_going_back_to_an_older_take_and_staying_there(self):
        self.redo_clip("c02")
        second = self.ids()[1]
        self.assertEqual(self.do(timeline.use_take, second, "c02v1")["shots"][1]["take"], "c02v1")
        self.redo_clip("c02", b"take three is even longer")
        self.assertEqual(timeline.view(self.d)["shots"][1]["take"], "c02v1")

    def test_undoing_a_move_keeps_a_newer_take(self):
        self.do(timeline.move, self.ids()[3], 0)
        self.redo_clip("c02")
        tl = timeline.undo(self.d, rev=1, request="u")
        self.assertEqual(next(s for s in tl["shots"] if s["clip"] == "c02")["take"], "c02v2")

    def test_planning_again_starts_a_new_timeline_and_keeps_the_old_one(self):
        self.do(timeline.move, self.ids()[0], 3)
        cj = statusio.read(self.d / "clips/clips.json")
        cj["clips"][0]["end"] = cj["clips"][1]["start"] = 3.0
        cj["clips"][0]["dur"], cj["clips"][1]["dur"] = 3.0, round(cj["clips"][1]["end"] - 3.0, 3)
        statusio.write(self.d / "clips/clips.json", cj)
        tl = timeline.view(self.d)
        self.assertEqual((tl["rev"], [s["clip"] for s in tl["shots"]]), (0, ["c01", "c02", "c03", "c04", "c05"]))
        self.do(timeline.lock, [tl["shots"][0]["id"]], True)
        self.assertEqual(len(list((self.d / "edit").glob("timeline.replaced-*"))), 1)

    def test_a_missing_file_is_a_problem(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        (self.d / "clips/c03.mp4").unlink()
        self.assertEqual([(p["id"], p["why"]) for p in timeline.problems(self.d, timeline.view(self.d))], [(self.ids()[2], "missing")])


class Reviewing(Case):
    def approve_all(self):
        timeline.approve(self.d)

    def test_only_changed_shots_go_back_to_review(self):
        self.approve_all()
        self.assertEqual(timeline.needs_review(self.d), [])
        ids = self.ids()
        self.redo_clip("c02")
        self.assertEqual(timeline.needs_review(self.d), [ids[1]])
        self.do(timeline.move, ids[3], 4)
        self.assertEqual(sorted(timeline.needs_review(self.d)), sorted([ids[1], ids[3], ids[4]]))

    def test_undo_returns_to_the_approved_state(self):
        self.approve_all()
        self.do(timeline.move, self.ids()[0], 1)
        timeline.undo(self.d, rev=timeline.view(self.d)["rev"], request="u")
        self.assertEqual(timeline.needs_review(self.d), [])

    def test_an_edit_after_approval_reopens_the_final_check(self):
        st = statusio.read(self.d / "status.json")
        st.update(reviewSteps=["story", "video", "assemble"], approvals={k: {"at": "x"} for k in ("story", "video", "assemble")})
        statusio.write(self.d / "status.json", st)
        self.approve_all()
        self.do(timeline.move, self.ids()[0], 1)
        self.assertEqual(sorted(statusio.read(self.d / "status.json")["approvals"]), ["story", "video"])


class Rendering(Case):
    """Real ffmpeg: every output frame must be the intended source frame, for the whole song."""
    media = True

    def assemble(self, name):
        clips.assemble(SimpleNamespace(project=self.d, out=f"final/{name}.mp4"))
        return jobs.frames_of(self.d / f"final/{name}.mp4")

    def expected(self, tl):
        out = []
        for s in tl["shots"]:
            t = tl["takes"][s["take"]]
            shift = (int(s["clip"][1:]) - 1) * 7
            first = round(t["head"] * 24 + s["in"])
            out += [jobs.grey(first + k + shift) for k in range(s["end"] - s["start"])]
        return out

    def close(self, got, want):
        self.assertEqual(len(got), len(want))
        off = [i for i, (g, w) in enumerate(zip(got, want)) if min(abs(g - w), 200 - abs(g - w)) > 2 * jobs.STEP]
        self.assertEqual(off, [])

    def test_untouched_old_work_assembles_exactly_as_before(self):
        before = self.assemble("before")
        self.do(timeline.lock, [self.ids()[0]], True)  # the timeline is now saved, but nothing moved
        self.assertEqual(self.assemble("after"), before)

    def test_every_frame_after_moving_and_trimming(self):
        ids = self.ids()
        self.do(timeline.move, ids[3], 1)
        tl = timeline.view(self.d)
        self.do(timeline.roll, tl["shots"][2]["id"], tl["shots"][2]["start"] + 4)
        self.do(timeline.split, ids[4], tl["shots"][4]["start"] + 11)
        tl = timeline.view(self.d)
        got = self.assemble("edited")
        self.assertEqual(len(got), round(12.011 * 24))
        self.close(got, self.expected(tl))

    def test_missing_pictures_stop_the_assembly(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        (self.d / "clips/c02.mp4").unlink()
        with self.assertRaises(SystemExit) as stop:
            self.assemble("x")
        self.assertIn("ประกอบ MV ไม่สำเร็จ", str(stop.exception))
        self.assertFalse((self.d / "final/x.mp4").exists())


    def test_a_locked_picture_survives_a_clip_made_again(self):
        before = self.assemble("before")
        c02 = next(s for s in timeline.view(self.d)["shots"] if s["clip"] == "c02")
        self.do(timeline.lock, [s["id"] for s in timeline.view(self.d)["shots"] if s["clip"] == "c02"], True)
        cj = statusio.read(self.d / "clips/clips.json")
        row = next(c for c in cj["clips"] if c["id"] == "c02")
        (self.d / "clips/old").mkdir()
        shutil.move(self.d / "clips/c02.mp4", self.d / "clips/old/c02_v1.mp4")
        jobs.footage(self.d / "clips/c02.mp4", 7, shift=25)
        row["version"] = 2
        statusio.write(self.d / "clips/clips.json", cj)
        self.assertEqual(self.assemble("after"), before)
        self.do(timeline.lock, [s["id"] for s in timeline.view(self.d)["shots"]], False)
        self.do(timeline.use_take, c02["id"], "c02v2")
        self.assertNotEqual(self.assemble("newer"), before)

    def test_the_finished_file_must_match_the_last_edit(self):
        self.assertEqual(timeline.delivery_problem(self.d, self.d / "final/x.mp4"), "")  # never edited: old rules apply
        self.do(timeline.split, timeline.view(self.d)["shots"][0]["id"], 10)
        self.assemble("mv_raw")
        self.assertEqual(timeline.delivery_problem(self.d, self.d / "final/mv_raw.mp4"), "")
        older = self.d / "final/finished-before.mp4"
        older.write_bytes(b"x")
        os.utime(older, (1, 1))
        self.assertIn("ขั้นจบงาน", timeline.delivery_problem(self.d, older))
        self.do(timeline.split, timeline.view(self.d)["shots"][0]["id"], 5)
        self.assertEqual(timeline.delivery_problem(self.d, self.d / "final/mv_raw.mp4"), "")  # same pictures
        ids = [s["id"] for s in timeline.view(self.d)["shots"]]
        self.do(timeline.move, ids[0], 2)
        self.assertIn("ประกอบ", timeline.delivery_problem(self.d, self.d / "final/mv_raw.mp4"))


class RenderingParts(Rendering):
    mode = "parts45"


if __name__ == "__main__":
    unittest.main()
