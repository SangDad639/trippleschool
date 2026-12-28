"""The budget director: what fits the money, with something kept for fixes. It only proposes; it never sends."""
import unittest
from unittest.mock import patch

import harness  # noqa: F401 - puts tools/ on the path
import budget
import clips
import flow
import reviews
import spend
import statusio
import timeline
from test_hook import Case


class Proposing(Case):
    def setUp(self):
        super().setUp()
        statusio.update(self.d / "status.json", lambda st: st.update(creditsUsed=0, state="running"))
        job = statusio.read(self.d / "job.json")
        job["models"]["imageId"] = "nano-banana-3"
        statusio.write(self.d / "job.json", job)

    def full(self, res="480P"):
        return sum(clips.cost_of(c, res) for c in statusio.read(self.d / "clips/clips.json")["clips"])

    def by_res(self, **kw):
        found = budget.quote(self.d, **kw)
        return found, {o["res"]: o for o in found["options"]}

    def test_enough_money_keeps_every_shot_as_video(self):
        found, options = self.by_res(credits=6000, reserve=600)
        self.assertEqual([options[r]["stills"] for r in ("480P", "720P", "1080P")], [[], [], []])
        self.assertTrue(options["1080P"]["fits"])
        self.assertEqual(found["best"], "1080P")
        self.assertEqual(options["480P"]["credits"], self.full())
        self.assertAlmostEqual(options["480P"]["baht"], self.full() * spend.BAHT)

    def test_a_tight_budget_turns_quiet_shots_into_still_pictures(self):
        money = round(self.full() * 0.8)
        found, options = self.by_res(credits=money, reserve=0)
        small = options["480P"]
        self.assertTrue(small["fits"], small)
        self.assertTrue(small["stills"])
        self.assertEqual(small["images"], len(small["stills"]) * 6)
        self.assertLessEqual(small["credits"], money)
        self.assertLessEqual(small["stillShare"], budget.MAX_STILL_SHARE)
        self.assertFalse(options["1080P"]["fits"])
        self.assertEqual(found["best"], "480P")

    def test_a_sharper_picture_is_not_bought_with_many_stills(self):
        cheap = self.by_res(credits=100000, reserve=0)[1]["720P"]["credits"]
        found, options = self.by_res(credits=round(cheap * 1.5), reserve=0)
        self.assertTrue(options["1080P"]["stillShare"] > budget.FEW_STILLS or not options["1080P"]["fits"])
        self.assertEqual(found["best"], "720P")

    def test_the_reserve_is_not_spent_on_the_first_take(self):
        money = self.full() + 50
        self.assertEqual(self.by_res(credits=money, reserve=0)[1]["480P"]["stills"], [])
        self.assertTrue(self.by_res(credits=money, reserve=100)[1]["480P"]["stills"])

    def test_too_little_money_says_how_much_is_needed(self):
        found, options = self.by_res(credits=100, reserve=0)
        self.assertIsNone(found["best"])
        self.assertFalse(any(o["fits"] for o in options.values()))
        self.assertGreater(found["needs"], 100)
        self.assertIn("ไม่พอ", found["advice"])

    def test_an_image_model_without_a_price_is_not_guessed(self):
        job = statusio.read(self.d / "job.json")
        job["models"]["imageId"] = "something-new"
        statusio.write(self.d / "job.json", job)
        found, options = self.by_res(credits=round(self.full() * 0.8), reserve=0)
        self.assertEqual(options["480P"]["stills"], [])
        self.assertFalse(options["480P"]["fits"])
        self.assertIn("ราคาภาพ", found["advice"])

    def test_nonsense_amounts_are_refused(self):
        for credits, reserve in ((0, 0), (-5, 0), (100, 100), (100, -1), (float("nan"), 0), ("100", 0)):
            with self.subTest(credits=credits, reserve=reserve), self.assertRaises(reviews.Blocked):
                budget.quote(self.d, credits=credits, reserve=reserve)

    def test_looking_changes_and_sends_nothing(self):
        before = statusio.read(self.d / "clips/clips.json")
        with patch.object(clips.kie, "request", side_effect=AssertionError("sent")):
            budget.quote(self.d, credits=500, reserve=0)
        self.assertEqual(statusio.read(self.d / "clips/clips.json"), before)
        self.assertFalse((self.d / "edit").exists())


class Applying(Proposing):
    def apply(self, option, credits, reserve):
        return budget.apply(self.d, res=option["res"], stills=option["stills"], credits=credits, reserve=reserve,
                            rev=timeline.view(self.d)["rev"], request="b")

    def test_the_proposal_becomes_the_plan(self):
        money = round(self.full() * 0.8)
        option = self.by_res(credits=money, reserve=10)[1]["480P"]
        self.apply(option, money, 10)
        rows = statusio.read(self.d / "clips/clips.json")["clips"]
        self.assertEqual(sum(bool(r.get("still")) for r in rows), len(option["stills"]))
        self.assertEqual(self.full() + option["images"], option["credits"])
        job = statusio.read(self.d / "job.json")
        self.assertEqual((job["budget"]["capCredits"], job["budget"]["reserveCredits"], job["models"]["videoRes"]), (money, 10, "480P"))

    def test_a_waiting_price_becomes_old(self):
        statusio.update(self.d / "status.json", lambda st: st.update(state="waiting", gate={"key": "video-1", "auto": "video", "title": "x", "token": "t"}))
        self.apply({"res": "720P", "stills": []}, 6000, 0)
        self.assertTrue(statusio.read(self.d / "status.json")["gate"]["stale"])

    def test_after_the_first_clip_the_quality_no_longer_changes(self):
        clips.set_clip(self.d, "c01", state="done", version=1)
        with self.assertRaises(reviews.Blocked):
            self.apply({"res": "720P", "stills": []}, 6000, 0)

    def test_the_confirmation_counts_what_is_promised_elsewhere(self):
        self.apply({"res": "480P", "stills": []}, self.full() + 50, 0)
        statusio.update(self.d / "status.json", lambda st: st.update(flowEnabled=True, reviewSteps=[], approvals={}))
        statusio.write(self.d / "clips/units.json", {"clips": [{"id": "r01", "state": "todo", "held": 60}]})
        with patch.object(flow.status, "PROJECTS", self.root), self.assertRaises(flow.StopFlow) as stop:
            flow.video_plan(self.d, statusio.read(self.d / "status.json"))
        self.assertIn("budget", str(stop.exception))

    def test_the_confirmation_leaves_the_reserve_alone(self):
        with self.assertRaises(reviews.Blocked):
            self.apply({"res": "480P", "stills": []}, self.full() + 50, 100)

    def test_a_quote_is_checked_again_after_credits_are_held(self):
        cap = self.full()
        quote, _ = self.by_res(credits=cap, reserve=0)
        statusio.write(self.d / "clips/units.json", {"clips": [{"id": "r01", "state": "todo", "held": 50}]})
        with self.assertRaises(timeline.Stale):
            budget.apply(self.d, res="480P", stills=[], credits=cap, reserve=0, rev=0, request="stale",
                         quote_id=quote["quote"])
        self.assertEqual(timeline.view(self.d)["rev"], 0)

    def test_query_and_json_numbers_identify_the_same_quote(self):
        quote, _ = self.by_res(credits=6000.0, reserve=10.0)
        budget.apply(self.d, res="1080P", stills=[], credits=6000, reserve=10, rev=0, request="apply",
                     quote_id=quote["quote"])
        self.assertEqual(spend.cap_of(self.d), 6000)

    def test_budget_cap_reserve_and_resolution_undo_and_redo_together(self):
        before = timeline.budget_settings(self.d)
        applied = self.apply({"res": "1080P", "stills": []}, 6000, 10)
        timeline.undo(self.d, rev=applied["rev"], request="undo")
        self.assertEqual(timeline.budget_settings(self.d), before)
        tl = timeline.view(self.d)
        timeline.redo(self.d, rev=tl["rev"], request="redo")
        self.assertEqual(timeline.budget_settings(self.d), applied["budgetSettings"])

    def test_same_request_cannot_overwrite_a_newer_budget(self):
        applied = self.apply({"res": "1080P", "stills": []}, 6000, 10)
        budget.apply(self.d, res="720P", stills=[], credits=5000, reserve=0, rev=applied["rev"], request="new")
        budget.apply(self.d, res="1080P", stills=[], credits=6000, reserve=10, rev=0, request="b")
        self.assertEqual((spend.cap_of(self.d), clips.video_resolution(self.d)), (5000, "720P"))

    def test_interrupted_commit_recovers_both_files_and_invalidates_price(self):
        statusio.update(self.d / "status.json", lambda st: st.update(gate={"key": "video-1", "auto": "video"}))
        write = timeline._write_budget
        with patch.object(timeline, "_write_budget", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            self.apply({"res": "1080P", "stills": []}, 6000, 10)
        self.assertTrue(timeline._pending(self.d).is_file())
        with patch.object(timeline, "_write_budget", wraps=write):
            self.assertEqual(timeline.view(self.d)["rev"], 1)
        self.assertEqual(spend.cap_of(self.d), 6000)
        self.assertTrue(statusio.read(self.d / "status.json")["gate"]["stale"])


if __name__ == "__main__":
    unittest.main()
