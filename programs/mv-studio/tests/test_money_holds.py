"""Money that is promised or kept back: each credit counts once, and only while something may really be billed for it."""
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import harness
import clips
import kie
import reshoot
import reviews
import spend
import statusio
import storyboard
import suno
import test_paid_once as paid
import test_reshoot


class KeptForFixes(paid.Case):
    """The reserve is for remakes: what they already took from it is no longer kept back."""

    def setUp(self):
        super().setUp()
        self.price = clips.cost_of(self.clip("c02"), "480P")

    def money(self, cap, reserve=60):
        statusio.update(self.d / "job.json", lambda job: job["budget"].update(capCredits=cap, reserveCredits=reserve))

    def test_a_remake_uses_the_reserve_and_not_the_first_takes(self):
        self.run_clips("c01")
        self.run_clips("c01", redo=True)  # 40 for the first take, 40 for the remake
        self.money(80 + self.price + 20)
        self.assertEqual(spend.reserve_left(self.d), 20)
        self.assertNotIn("OVER BUDGET", self.run_clips("c02"))
        self.assertEqual(len(self.kie.created), 3)

    def test_what_is_left_of_the_reserve_is_still_kept(self):
        self.run_clips("c01")
        self.run_clips("c01", redo=True)
        self.money(80 + self.price + 19)
        self.assertIn("OVER BUDGET", self.run_clips("c02"))

    def test_a_waiting_reshoot_counts_once(self):
        self.run_clips("c01")
        statusio.write(self.d / "clips/units.json", {"clips": [{"id": "r01", "state": "todo", "held": 30}]})
        self.money(40 + 30 + self.price + 30)
        self.assertNotIn("OVER BUDGET", self.run_clips("c02"))
        self.assertEqual(len(self.kie.created), 2)

    def test_dearer_remakes_than_planned_do_not_make_room(self):
        self.run_clips("c01")
        self.run_clips("c01", redo=True)
        self.money(80 + self.price - 1, reserve=10)
        self.assertEqual(spend.reserve_left(self.d), 0)
        self.assertIn("OVER BUDGET", self.run_clips("c02"))


class AlreadyPaid(paid.Case):
    """A task that was sent is collected whatever the cap says now: refusing it saves nothing."""

    def sent(self, cap):
        statusio.update(self.d / "clips/clips.json", lambda cj: cj["clips"][0].update(state="error", task="paid-1", held=60))
        statusio.update(self.d / "job.json", lambda job: job["budget"].update(capCredits=cap))

    def test_a_lowered_cap_does_not_lock_the_result_away(self):
        self.sent(1)
        self.run_clips("c01")
        self.assertEqual((self.clip("c01")["state"], self.clip("c01")["task"], self.kie.created), ("done", "paid-1", []))

    def test_others_in_the_same_run_still_obey_it(self):
        self.sent(1)
        self.assertIn("OVER BUDGET", self.run_clips("c01", "c02"))
        self.assertEqual(self.kie.created, [])

    def test_a_failed_task_is_not_made_again_over_the_cap(self):
        self.sent(1)
        done = clips.poll("x")
        with patch.object(clips, "poll", lambda tid: {"state": "fail", "failCode": "500"} if tid == "paid-1" else done):
            self.run_clips("c01")
        self.assertEqual((self.kie.created, self.clip("c01")["state"], self.clip("c01")["held"]), ([], "error", 0))

    def test_the_user_may_still_say_over_the_cap(self):
        self.sent(1)
        done = clips.poll("x")
        with patch.object(clips, "poll", lambda tid: {"state": "fail", "failCode": "500"} if tid == "paid-1" else done):
            self.run_clips("c01", over_cap=True)
        self.assertEqual((len(self.kie.created), self.clip("c01")["state"]), (1, "done"))


class NeverSent(paid.Case):
    """Nothing left this computer, so nothing is promised."""

    def test_a_failed_upload_gives_the_credits_back(self):
        with patch.object(clips, "build", side_effect=RuntimeError("upload failed")):
            self.run_clips("c01")
        self.assertEqual((self.clip("c01")["state"], spend.held_everywhere(self.d)), ("error", 0))

    def test_a_program_closed_before_sending_promised_nothing(self):
        statusio.update(self.d / "clips/clips.json", lambda cj: cj["clips"][0].update(state="run", runPid=999999, held=50, sent="", task=""))
        with patch.object(clips, "pid_alive", lambda pid: False):
            self.assertEqual(spend.held_everywhere(self.d), 0)

    def test_a_lost_answer_keeps_its_hold(self):
        self.kie.fail = kie.Unsure("timed out")
        self.run_clips("c01")
        self.assertEqual(spend.held_everywhere(self.d), clips.cost_of(self.clip("c01"), "480P"))

    def test_a_clip_cut_out_of_another_one_takes_no_promise_along(self):
        before = {"shots": [{"id": "s1", "clip": "c01", "start": 0, "end": 240}]}
        after = {"shots": [{"id": "s1", "clip": "c01", "start": 0, "end": 120}, {"id": "s2", "clip": "c09", "start": 120, "end": 240}]}
        rows = storyboard._with_new_clips(before, after, {"c01": {"id": "c01", "state": "error", "error": "x", "held": 50, "pastTasks": ["old"], "section": "A"}})
        self.assertEqual(rows["c09"], {"id": "c09", "state": "todo", "error": "", "held": 0, "pastTasks": [], "section": "A"})


class Reshoots(test_reshoot.Case):
    def unit(self, **fields):
        statusio.update(self.d / "clips/units.json", lambda data: data["clips"][0].update(fields))

    def test_a_paid_one_is_collected_after_the_cap_went_down(self):
        self.order()
        self.unit(state="error", task="paid-1")
        statusio.update(self.d / "job.json", lambda job: job["budget"].update(capCredits=1))
        self.make()
        self.assertEqual((self.created, reshoot.find(self.d, "r01")["state"]), ([], "done"))

    def test_one_without_an_answer_can_be_given_up_after_a_look(self):
        self.order()
        self.unit(state="error", sent="2026-12-27T10:00:00")
        with self.assertRaises(reviews.Blocked):
            reshoot.cancel(self.d, "r01")
        reshoot.cancel(self.d, "r01", checked=True)
        self.assertEqual((reshoot.find(self.d, "r01")["state"], spend.held_everywhere(self.d)), ("cancelled", 0))

    def test_one_with_a_task_can_never_be_given_up(self):
        self.order()
        self.unit(state="error", task="paid-1")
        with self.assertRaises(reviews.Blocked):
            reshoot.cancel(self.d, "r01", checked=True)


class Song(unittest.TestCase):
    """The mark is there before the request leaves, and goes away only when KIE clearly said no."""

    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "song"
        self.mark = self.out / suno.UNANSWERED

    def generate(self, answer, *more):
        with patch.object(kie, "request", side_effect=answer) as asked, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            try:
                suno.main(["generate", str(self.out), "--style", "s", "--title", "t", *more])
            except (SystemExit, KeyboardInterrupt, reviews.Blocked) as stop:
                return asked.call_count, str(stop)
        return asked.call_count, ""

    def test_closed_while_waiting_is_not_sent_again(self):
        self.assertEqual(self.generate(KeyboardInterrupt())[0], 1)
        sent, said = self.generate(AssertionError("sent twice"))
        self.assertEqual(sent, 0)
        self.assertIn("อาจคิดเครดิตไปแล้ว", said)

    def test_killed_while_waiting_leaves_the_mark(self):
        seen = []

        def answer(*_):
            seen.append(self.mark.exists())
            raise RuntimeError("HTTP 402")
        self.generate(answer)
        self.assertEqual(seen, [True])

    def test_an_answer_without_a_task_is_a_lost_answer(self):
        _, said = self.generate([{"code": 200, "data": {}}])
        self.assertIn("อาจคิดเครดิตไปแล้ว", said)
        self.assertEqual(self.generate(AssertionError("sent twice"))[0], 0)

    def test_a_clear_no_can_be_tried_again(self):
        for no in (RuntimeError("HTTP 402"), reviews.Blocked("ยังไม่ยืนยัน"), [{"code": 422, "msg": "bad"}]):
            self.generate(no)
            self.assertFalse(self.mark.exists())

    def test_collecting_an_older_song_does_not_answer_for_the_lost_one(self):
        self.generate(KeyboardInterrupt())
        suno.save_run(self.out, "older", status="pending", style="s", title="t", created=1)
        for task, still in (("older", True), ("found-in-the-log", False)):
            with patch.object(suno, "record", return_value={"state": "waiting"}), self.assertRaises(SystemExit):
                suno.main(["resume", str(self.out), task])
            self.assertEqual(self.mark.exists(), still)


class Pictures(unittest.TestCase):
    def test_a_lost_answer_tells_to_look_first(self):
        harness.entitled(self)
        with tempfile.TemporaryDirectory() as tmp:
            ask = Path(tmp) / "ask.json"
            ask.write_text(json.dumps({"model": "m", "input": {}}), encoding="utf-8")
            with patch.object(kie, "request", return_value={"code": 200, "data": None}), self.assertRaises(kie.Unsure):
                kie.run(ask, tmp)
        self.assertIn("kie.ai/logs", kie.error_text(kie.Unsure("x")))
        self.assertNotIn("kie.ai/logs", kie.error_text(RuntimeError("x")))


if __name__ == "__main__":
    unittest.main()
