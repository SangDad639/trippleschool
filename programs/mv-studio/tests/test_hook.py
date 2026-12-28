"""Making the hook first: up to three suggestions, a fair price, and nothing made twice when the song is completed."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fixtures_jobs as jobs
import harness
import clips
import flow
import hook
import reviews
import statusio
import storyboard
import timeline

BOUNDS = [0.0, 21.0, 45.0, 60.0]


def script(start, end):
    head, step, out, n = min(.3, start), 3.0, [], 0
    while n * step < end - start:
        a, b = n * step, min((n + 1) * step, end - start)
        out.append(f"[{(head if n else 0) + a:.3f}-{head + b:.3f}s] Shot {n + 1} (MS, eye-level, 50mm, static): mina does thing {n}")
        n += 1
    return "\n".join(out) + "\n"


class Case(unittest.TestCase):
    state = "todo"
    media = False

    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        texts = {f"c{i + 1:02d}": script(a, b) for i, (a, b) in enumerate(zip(BOUNDS, BOUNDS[1:]))}
        self.d = jobs.legacy_job(self.root, "parts45", state=self.state, media=self.media, bounds=BOUNDS, texts=texts)
        for folder, name in (("cast", "mina"), ("locations", "street")):
            (self.d / "design" / folder).mkdir(parents=True, exist_ok=True)
            (self.d / "design" / folder / f"{name}.jpg").write_bytes(b"x")
        (self.d / "work").mkdir(exist_ok=True)
        self.beats([[0, "intro", 4], [10, "verse1", 4], [24, "chorus1", 2], [40, "verse2", 4], [46, "chorus2", 2]])
        statusio.write(self.d / "song/lines.json", [dict(start=11, end=14, text="a"), dict(start=25, end=28, text="ฮุก"),
                                                    dict(start=47, end=50, text="ฮุก")])

    def beats(self, sections):
        statusio.write(self.d / "work/beatmap.json", {"tempo": 120, "beats": [i / 2 for i in range(120)],
                                                      "downbeats": [i * 2.0 for i in range(30)], "sections": sections})

    def choose(self, start=24, end=44, request="hook"):
        return hook.choose(self.d, round(start * 24), round(end * 24), rev=timeline.view(self.d)["rev"], request=request)


class Suggesting(Case):
    def test_at_most_three_windows_on_the_beat_with_a_price(self):
        found = hook.suggest(self.d)
        self.assertLessEqual(len(found), 3)
        self.assertEqual((found[0]["start"], found[0]["end"]), (24 * 24, 40 * 24))  # the first chorus, to its end
        for w in found:
            self.assertTrue(15 <= (w["end"] - w["start"]) / 24 <= 30)
            self.assertEqual(w["start"] % 48, 0)
            self.assertGreater(w["credits"], 0)
        self.assertIn("ฮุก", found[0]["words"])
        self.assertFalse((self.d / "edit").exists())

    def test_a_line_being_sung_is_not_cut_in_two(self):
        statusio.write(self.d / "song/lines.json", [dict(start=22.5, end=25.5, text="ก่อนฮุก"), dict(start=26, end=29, text="ฮุก")])
        self.beats([[0, "intro", 4], [25.8, "chorus1", 2], [46, "outro", 4]])
        self.assertEqual(hook.suggest(self.d)[0]["start"], round(25.8 * 24))

    def test_without_section_names_the_repeated_words_are_used(self):
        self.beats([])
        starts = [w["start"] / 24 for w in hook.suggest(self.d)]
        self.assertTrue(any(24 <= s <= 26 for s in starts), starts)

    def test_a_song_without_any_analysis_still_gets_an_answer(self):
        (self.d / "work/beatmap.json").unlink()
        (self.d / "song/lines.json").unlink()
        self.assertTrue(hook.suggest(self.d))


class Choosing(Case):
    def test_the_plan_is_cut_at_the_hook_and_keeps_every_shot(self):
        words = [s["text"] for s in timeline.view(self.d)["shots"]]
        tl = self.choose()
        rows = statusio.read(self.d / "clips/clips.json")["clips"]
        self.assertEqual([(r["start"], r["end"]) for r in rows], [(0.0, 21.0), (21.0, 24.0), (24.0, 44.0), (44.0, 45.0), (45.0, 60.0)])
        self.assertEqual(len({r["id"] for r in rows}), 5)
        self.assertTrue(all(r["location"] == "street" for r in rows))
        self.assertEqual(hook.clips_of(tl), [rows[2]["id"]])
        seen = [s["text"] for s in tl["shots"]]
        self.assertEqual(sorted(set(seen)), sorted(set(words)))
        clips.check_timeline(self.d, statusio.read(self.d / "clips/clips.json"), require_done=False)
        for r in rows:
            self.assertTrue((self.d / f"clips/{r['id']}.txt").exists())

    def test_undo_puts_the_plan_back(self):
        before = statusio.read(self.d / "clips/clips.json")
        tl = self.choose()
        back = timeline.undo(self.d, rev=tl["rev"], request="u")
        self.assertEqual(statusio.read(self.d / "clips/clips.json"), before)
        self.assertEqual(hook.clips_of(back), [])
        again = timeline.redo(self.d, rev=back["rev"], request="r")
        self.assertEqual(len(hook.clips_of(again)), 1)

    def test_a_cut_that_would_leave_a_tiny_clip_moves_to_the_old_cut(self):
        tl = self.choose(21.5, 44.75)
        rows = statusio.read(self.d / "clips/clips.json")["clips"]
        self.assertEqual([(r["start"], r["end"]) for r in rows], [(0.0, 21.0), (21.0, 45.0), (45.0, 60.0)])
        self.assertEqual(tl["hook"], [21 * 24, 45 * 24])

    def test_wrong_lengths_are_refused(self):
        for a, b in ((0, 10), (0, 40), (50, 70), (30, 20)):
            with self.subTest(a=a, b=b), self.assertRaises(reviews.Blocked):
                self.choose(a, b)


class Money(Case):
    """Hook first, then the rest: two prices, two confirmations, every clip paid once."""

    def setUp(self):
        super().setUp()
        patcher = patch.object(flow.status, "PROJECTS", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        statusio.update(self.d / "status.json", lambda st: st.update(
            state="running", flowEnabled=True, creditsUsed=0, reviewSteps=[], approvals={}, chat=[],
            tasks=[{"key": k, "label": k, "state": "todo", "detail": "", "credits": 0} for k in ("video", "finish")]))
        statusio.write(self.d / ".cmd_cursor", 0)
        self.choose()
        self.sent, self.made = [], []

        def run(args):
            if args.dry:
                return
            self.sent.append(list(args.ids))
            for cid in args.ids:
                (self.d / f"clips/{cid}.mp4").write_bytes(b"film")
                clips.set_clip(self.d, cid, state="done", version=1, head=.3, credits=10)
        for name, value in (("run", run), ("assemble", lambda a: self.made.append((a.out, getattr(a, "hook", False))))):
            patcher = patch.object(clips, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target, name, value in ((flow, "launch", lambda *a: None),):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        import kie
        patcher = patch.object(kie, "request", lambda *a, **k: {"data": 9999})
        patcher.start()
        self.addCleanup(patcher.stop)

    def confirm(self, n):
        gate = statusio.read(self.d / "status.json")["gate"]
        cmd = dict(action="approve", gate=gate["key"], token=gate["token"], at=f"2026-12-27T10:00:0{n}")
        reviews.submit(self.d, cmd)
        self.assertEqual(flow.consume(self.d, n, cmd), "video")
        flow.worker(self.d, n)

    def test_the_hook_is_priced_made_and_shown_before_the_rest(self):
        ids = hook.clips_of(timeline.view(self.d))
        rows = {c["id"]: c for c in statusio.read(self.d / "clips/clips.json")["clips"]}
        flow.review(self.d, "")
        gate = statusio.read(self.d / "status.json")["gate"]
        self.assertEqual(gate["credits"], sum(clips.cost_of(rows[i], "480P") for i in ids))
        self.assertIn("ฮุก", gate["text"])
        self.confirm(1)
        self.assertEqual((self.sent, self.made), ([ids], [("final/hook.mp4", True)]))
        st = statusio.read(self.d / "status.json")
        self.assertEqual((st["state"], st["gate"]["stage"]), ("waiting", "hook"))
        # the user liked it: the AI answers the gate and asks the price of the rest
        statusio.update(self.d / "status.json", lambda s: s.update(gate=None, state="running"))
        flow.review(self.d, "")
        gate = statusio.read(self.d / "status.json")["gate"]
        rest = [c for c in rows if c not in ids]
        self.assertEqual(gate["credits"], sum(clips.cost_of(rows[i], "480P") for i in rest))
        self.confirm(2)
        self.assertEqual(self.sent, [ids, rest])

    def test_a_project_claimed_by_hand_gets_the_same_questions(self):
        statusio.update(self.d / "status.json", lambda st: st.pop("flowEnabled") and None)
        (self.d / ".cmd_cursor").unlink()
        flow.review(self.d, "")
        st = statusio.read(self.d / "status.json")
        self.assertEqual((st["flowEnabled"], st["gate"]["auto"]), (True, "video"))
        self.confirm(1)
        self.assertEqual(self.sent, [hook.clips_of(timeline.view(self.d))])

    def test_a_question_asked_by_hand_can_be_priced_again(self):
        statusio.update(self.d / "status.json", lambda st: st.pop("flowEnabled") and None)
        statusio.update(self.d / "status.json", lambda st: reviews.open_gate(st, {"key": "video", "title": "x", "question": "", "items": [], "credits": 5}))
        timeline.price_is_old(self.d)
        flow.reprice(self.d)
        gate = statusio.read(self.d / "status.json")["gate"]
        self.assertEqual((gate["auto"], gate.get("stale")), ("video", None))
        self.assertGreater(gate["credits"], 5)

    def test_only_the_missing_parts_of_a_new_song_are_priced(self):
        back = timeline.undo(self.d, rev=timeline.view(self.d)["rev"], request="no-hook")
        ids = [c["id"] for c in statusio.read(self.d / "clips/clips.json")["clips"]]
        self.assertEqual(hook.clips_of(back), [])
        clips.set_clip(self.d, ids[0], state="done", version=1)
        (self.d / f"clips/{ids[0]}.mp4").write_bytes(b"film")
        self.assertEqual([c["id"] for c in flow.next_batch(self.d, statusio.read(self.d / "clips/clips.json"))[0]], ids[1:])
        clips.set_clip(self.d, ids[1], state="error", task="t")
        with self.assertRaises(flow.StopFlow):  # an unfinished paid task needs a look first
            flow.next_batch(self.d, statusio.read(self.d / "clips/clips.json"))

    def test_a_plan_with_other_finished_clips_still_needs_a_person(self):
        first = statusio.read(self.d / "clips/clips.json")["clips"][0]["id"]
        clips.set_clip(self.d, first, state="done", version=1)
        with self.assertRaises(flow.StopFlow):
            flow.review(self.d, "")


class Extending(Case):
    media = True
    state = "done"

    def test_the_hook_file_shows_the_same_pictures_as_the_full_song(self):
        tl = timeline.view(self.d)
        with self.assertRaises(reviews.Blocked):  # filmed parts are not cut into new clips
            self.choose()
        timeline.change(self.d, lambda t: {**t, "hook": [24 * 24, 44 * 24]}, rev=tl["rev"], request="h")
        clips.assemble(SimpleNamespace(project=self.d, out="final/hook.mp4", hook=True))
        clips.assemble(SimpleNamespace(project=self.d, out="final/mv_raw.mp4"))
        short, full = (jobs.frames_of(self.d / f"final/{n}.mp4") for n in ("hook", "mv_raw"))
        self.assertEqual(len(short), 20 * 24)
        near = lambda a, b: min(abs(a - b), 200 - abs(a - b)) <= jobs.STEP  # noqa: E731
        self.assertTrue(all(near(a, b) for a, b in zip(short, full[24 * 24:44 * 24])))
        self.assertAlmostEqual(clips.duration(self.d / "final/hook.mp4"), 20, delta=.1)

    def test_another_shape_lists_what_must_be_made_again(self):
        self.assertEqual(hook.remake_list(self.d, "16:9"), {"clips": [], "credits": 0})
        found = hook.remake_list(self.d, "9:16")
        self.assertEqual(found["clips"], ["c01", "c02", "c03"])
        rows = statusio.read(self.d / "clips/clips.json")["clips"]
        self.assertEqual(found["credits"], sum(clips.cost_of(c, "480P") for c in rows))

    def test_new_shape_is_a_draft_that_reuses_unselected_clips_and_keeps_original(self):
        end = round(45 * 24)
        timeline.change(self.d, lambda t: {**t, "hook": [21 * 24, end]}, rev=0, request="h")
        with patch("framing.of", return_value={}):
            plan = hook.shape_plan(self.d, "9:16")
            self.assertEqual(set(plan["choices"]), {"c02"})
            self.assertTrue(all(row["kind"] == "inspect" for row in plan["shots"]))
            source = jobs.tree(self.d)
            name = hook.aspect_variant(self.d, "9:16", ["c02"], plan["quote"], plan["rev"])
            self.assertEqual(name, hook.aspect_variant(self.d, "9:16", ["c02"], plan["quote"], plan["rev"]))
        new = self.d.parent / name
        self.assertEqual(jobs.tree(self.d), source)
        self.assertEqual(clips.aspect(new), "9:16")
        self.assertFalse((new / "clips/c02.mp4").exists())
        self.assertEqual((new / "clips/c01.mp4").read_bytes(), (self.d / "clips/c01.mp4").read_bytes())
        rows = statusio.read(new / "clips/clips.json")
        self.assertEqual(([row["id"] for row in flow.next_batch(new, rows)[0]], flow.next_batch(new, rows)[1]), (["c02"], "hook"))
        self.assertEqual(statusio.read(new / "status.json")["creditsUsed"], 0)

    def test_preview_uses_old_takes_without_accepting_the_hook_gate(self):
        from outputs import make
        timeline.change(self.d, lambda t: {**t, "hook": [21 * 24, 45 * 24]}, rev=0, request="h")
        state = statusio.update(self.d / "status.json", lambda st: st.update(gate={"key": "waiting", "title": "ตรวจฮุก"}))
        with patch("framing.of", return_value={}), patch("outputs.SHAPES", {"9:16": (90, 160)}):
            plan = hook.shape_plan(self.d, "9:16")
            path = make(self.d, "hook_shape", {"shape": "9:16", "fit": "blur", "quote": plan["quote"]})
        video = clips.media_streams(path)["video"]
        self.assertEqual((video["width"], video["height"]), (90, 160))
        self.assertAlmostEqual(clips.duration(path), 24, delta=.15)
        self.assertEqual(statusio.read(self.d / "status.json"), state)

    def test_completed_variant_goes_to_assembly_without_a_second_paid_gate(self):
        current = {"step": "video", "state": "running"}
        statusio.update(self.d / "status.json", lambda st: st.update(
            state="running", gate=None, flowStep=current, tasks=[{"key": "video", "state": "run"}],
            reviewSteps=["video", "assemble"], approvals={"video": {"credits": 90}}))
        with patch.object(clips, "assemble"), patch.object(flow.status, "PROJECTS", self.root):
            flow.show_hook(self.d, current)
        state = statusio.read(self.d / "status.json")
        self.assertEqual(state["gate"]["auto"], "assemble")
        self.assertEqual(state["approvals"]["video"]["credits"], 90)


class Matched(Case):
    def test_a_plan_that_copies_a_reference_shot_by_shot_is_not_rearranged(self):
        with patch.object(clips, "match_reference", lambda d: True):
            with self.assertRaises(reviews.Blocked) as stop:
                self.choose()
        self.assertIn("ต้นฉบับ", str(stop.exception))


class NewClipIds(Case):
    def test_ids_are_never_reused(self):
        tl = storyboard.cut_clip(storyboard.cut_clip(timeline.view(self.d), 24 * 24), 30 * 24)
        self.assertEqual(sorted({s["clip"] for s in tl["shots"]}), ["c01", "c02", "c03", "c04", "c05"])


if __name__ == "__main__":
    unittest.main()
