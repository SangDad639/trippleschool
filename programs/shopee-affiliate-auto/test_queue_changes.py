"""A person changes something while a job is open: cancels during a post, unplugs for hours, chooses another phone,
deletes the set. Nothing may be sent where they no longer want it, and what may be public is never forgotten."""
from datetime import timedelta
import shutil
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
import unittest

import features.queue as queue
from test_queue_rules import SURE, UNCLEAR, Case


class ChangeCase(Case):
    def queue(self, name, **payload):
        return queue.ACTIONS[name](SimpleNamespace(engine=self.engine), dict(taskId=self.job()["id"], **payload))

    def job(self):
        return self.engine.snapshot()["tasks"][0]

    def edit_state(self, change):
        with self.engine.lock:
            s = self.engine.get("state")
            change(s)
            self.engine.commit(s)

    def hold_open(self, step):
        """Run until ``step`` is under way and stays there until ``self.go`` is set."""
        self.started, self.go = threading.Event(), threading.Event()
        self.addCleanup(self.go.set)
        perform = self.provider.perform

        def slow(task, state, which):
            if which == step:
                self.started.set()
                self.go.wait(10)
            return perform(task, state, which)
        self.provider.perform = slow
        for _ in range(300):
            self.engine.tick()
            if self.started.wait(.01):
                return
        self.fail(step + " never started")

    def delete_set(self):
        code = self.engine.action(dict(action="challenge", id=self.row_id))["code"]
        self.engine.action(dict(action="delete", id=self.row_id, code=code))


class CancelAndPowerCutTests(ChangeCase):
    def open_again(self, root):
        self.engine.close()
        self.root = root
        self.engine = self.open_engine()

    def test_a_post_that_ran_during_the_cancel_is_still_an_open_question_after_a_restart(self):
        self.only("fb")
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.hold_open("fb")
        self.engine.action(dict(action="cancelTask", id=self.row_id, taskId=self.job()["id"]))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        copy = Path(temp.name) / "data"
        with self.engine.lock:
            shutil.copytree(self.root, copy, ignore=shutil.ignore_patterns("*.lock"))
        self.go.set()
        self.drain(1)
        self.addCleanup(self.open_again, self.root)
        self.open_again(str(copy))
        self.assertEqual((self.job()["stage"], self.leg()["state"], self.leg()["checkOnly"]), ("check", "check", True))
        self.engine.action(dict(action="legPosted", taskId=self.job()["id"], dest="fb"))
        self.assertEqual(self.job()["stage"], "done")

    def test_cancelled_between_the_claim_and_the_start_of_another_post(self):
        self.only("fb", "yt")
        self.provider.errors = dict(fb=UNCLEAR, yt=SURE)
        self.post()
        self.assertTrue(self.leg("fb")["submitted"])
        self.edit_state(lambda s: s["tasks"][0]["legs"]["yt"].update(state="publish", running=True))
        self.engine.action(dict(action="cancelTask", id=self.row_id, taskId=self.job()["id"]))
        self.engine._save_outcome(self.job(), "yt", None, None)       # it stood down: nothing was sent
        self.assertEqual((self.leg("fb")["state"], self.leg("yt")["state"], self.job()["stage"]), ("check", "missed", "check"))


class DraftTests(ChangeCase):
    def drafted(self):
        self.only("ph")
        self.run_row()
        self.drain(4)
        self.queue("queueIntent", intent="draft")
        self.provider.results["ph"] = dict(state="draft", receipt="d1")

    def test_a_draft_has_no_time_to_miss(self):
        self.drafted()
        self.edit_state(lambda s: s["tasks"][0]["legs"]["ph"].update(deadline=(self.now - timedelta(hours=1)).timestamp()))
        self.now += timedelta(hours=3)
        self.drain(3)
        self.assertEqual((self.count("ph"), self.job()["stage"]), (1, "drafted"))

    def test_a_draft_is_not_posted_through_a_phone_the_set_no_longer_uses(self):
        self.drafted()
        self.drain(3)
        self.edit_state(lambda s: s["accounts"].append(dict(id="ph2", service="ph", name="ph2", connected=True, pages=[])))
        self.engine.action({"action": "pause", "id": self.row_id})
        dest = self.engine.snapshot()["rows"][0]["dest"]
        self.engine.action({"action": "row", "id": self.row_id, "value": dict(dest=dict(dest, ph=dict(on=True, account="ph2")))})
        with self.assertRaisesRegex(ValueError, "เปลี่ยน"):
            self.queue("queueIntent", intent="publish")
        self.drain(3)
        self.assertEqual((self.count("ph"), self.job()["stage"], self.job()["intent"]), (1, "drafted", "draft"))

    def test_choosing_a_draft_never_forgets_a_post_that_may_be_public(self):
        self.only("ph")
        self.run_row()
        self.drain(4)
        self.edit_state(lambda s: s["tasks"][0]["legs"]["ph"].update(state="publish", running=True))
        self.engine.close()
        self.engine = self.open_engine()
        self.engine.wait_for_run = True
        for intent in ("draft", "hold", "publish"):
            with self.subTest(intent), self.assertRaisesRegex(ValueError, "อาจโพสต์ไปแล้ว"):
                self.queue("queueIntent", intent=intent)
        self.assertTrue(self.leg("ph")["submitted"])


class DeletedSetTests(ChangeCase):
    def unclear_then_deleted(self):
        self.only("fb")
        self.provider.errors["fb"] = UNCLEAR
        self.post()
        self.later()
        self.delete_set()
        self.provider.errors.clear()
        self.sent = self.count("fb")

    def test_a_person_may_still_have_it_looked_for(self):
        self.unclear_then_deleted()
        self.later(3, 60)
        self.assertEqual(self.count("fb"), self.sent, "nothing runs by itself for a deleted set")
        self.engine.action(dict(action="retryLeg", taskId=self.job()["id"], dest="fb"))
        self.drain()
        self.assertEqual((self.count("fb"), self.job()["stage"]), (self.sent + 1, "done"))

    def test_a_post_found_without_its_link_is_finished_not_left_hanging(self):
        self.unclear_then_deleted()
        self.provider.results["fb"] = dict(state="comment", receipt="9", url="")
        self.engine.action(dict(action="retryLeg", taskId=self.job()["id"], dest="fb"))
        self.later(3, 60)
        leg = self.job()["legs"]["fb"]
        self.assertEqual((leg["state"], leg["receipt"], self.job()["stage"]), ("done", "9", "done"))
        self.assertEqual(self.count("fb"), self.sent + 1)


class PausedJobTests(ChangeCase):
    def test_looking_again_works_on_a_job_paused_during_its_last_try(self):
        self.only("fb")
        self.provider.errors["fb"] = UNCLEAR
        self.post()
        self.later()
        self.edit_state(lambda s: s["tasks"][0].update(paused=True))
        self.provider.errors.clear()
        before = self.count("fb")
        self.engine.action(dict(action="retryLeg", taskId=self.job()["id"], dest="fb"))
        self.drain()
        self.assertEqual((self.count("fb"), self.job()["stage"]), (before + 1, "done"))

    def test_retrying_ends_the_pause(self):
        self.only("fb")
        self.provider.errors["fb"] = SURE
        self.post()
        self.later()
        self.edit_state(lambda s: s["tasks"][0].update(paused=True))
        self.provider.errors.clear()
        self.engine.action(dict(action="retryLeg", taskId=self.job()["id"], dest="fb"))
        self.drain()
        self.assertEqual(self.job()["stage"], "done")


class RunningStepTests(ChangeCase):
    def test_switching_to_automatic_times_waits_for_the_clip_being_made(self):
        self.only("fb")
        self.run_row()
        self.hold_open("render")
        first = self.job()["id"]
        self.engine.action({"action": "pause", "id": self.row_id})
        with self.assertRaisesRegex(ValueError, "รอให้จบก่อน"):
            self.engine.action({"action": "run", "id": self.row_id, "spread": True})
        self.go.set()
        self.drain(1)
        self.assertEqual((self.job()["id"], self.job()["stage"], self.count("render")), (first, "publish", 1))


class SavingTests(ChangeCase):
    def test_a_report_that_fails_does_not_undo_what_was_saved(self):
        self.only("yt")
        self.provider.errors["yt"] = SURE

        def broken(task, kind):
            raise RuntimeError("report failed")
        self.provider.incident = broken
        self.post()
        self.later()
        leg = self.leg("yt")
        self.assertEqual((leg["state"], leg.get("submitted"), self.count("yt")), ("failed", None, 5))
        self.assertEqual(self.job()["stage"], "partial")

    def test_a_refused_command_leaves_nothing_in_the_history(self):
        self.only("fb")
        self.post()

        def half_done(engine, state, task, payload):
            engine.history.keep(task, "replaced", self.now)
            raise ValueError("no")
        with self.assertRaises(ValueError):
            queue._change(SimpleNamespace(engine=self.engine), dict(taskId=self.job()["id"]), half_done)
        self.engine.tick()
        with self.engine.lock:
            self.engine.put("other", {})
            self.assertEqual(self.engine.history.page(), [])


if __name__ == "__main__":
    unittest.main()
