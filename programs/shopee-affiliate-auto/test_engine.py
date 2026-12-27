"""Queue behaviour with a fake provider and a controllable clock. Nothing leaves this process."""
from datetime import datetime, timedelta
import tempfile
import time
import unittest

from engine import Engine, BKK
from errors import ServiceError

NOW = datetime(2026, 12, 25, 9, 0, tzinfo=BKK)


class FakeProvider:
    def __init__(self):
        self.calls = []
        self.errors = {}        # step -> exception raised on every call
        self.results = {}       # step -> result override
        self.incidents = []

    def perform(self, task, state, step):
        self.calls.append((task["id"], step))
        if step in self.errors:
            raise self.errors[step]
        if step in self.results:
            return dict(self.results[step])
        if step in ("fb", "yt", "ph"):
            return {"state": "done", "receipt": step + "-" + task["id"], "url": ""}
        return {}

    def incident(self, task, kind):
        self.incidents.append(kind)

    def steps(self):
        return [step for _, step in self.calls]


class QueueCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        self.now = NOW
        self.provider = FakeProvider()
        self.engine = self.open_engine()
        self.addCleanup(lambda: self.engine.close())
        with self.engine.lock:
            s = self.engine.get("state")
            for key in ("sp", "ai", "fb", "yt", "ph"):
                s["accounts"].append(dict(id=key + "1", service=key, name=key, connected=True,
                                          pages=[dict(id="123", name="Page")] if key == "fb" else []))
            self.engine.commit(s)
        self.row_id = self.add_row()

    def open_engine(self):
        return Engine(self.root, self.provider, clock=lambda: self.now)

    def add_row(self, **value):
        self.engine.action({"action": "add"})
        row_id = self.engine.snapshot()["rows"][-1]["id"]
        settings = dict(sp="sp1", ai="ai1", designs=["authentic"], styles=["friend"],
                        productRules=dict(terms="cup"),
                        dest=dict(fb=dict(on=True, account="fb1", page="123", link="comment"),
                                  yt=dict(on=True, account="yt1", link="comment"),
                                  ph=dict(on=True, account="ph1")),
                        schedule=dict(times=["10:00"], lead=60, jitter=0))
        settings.update(value)
        self.engine.action({"action": "row", "id": row_id, "value": settings})
        return row_id

    def task(self, row_id=None):
        return next(t for t in self.engine.snapshot()["tasks"] if t["row"] == (row_id or self.row_id))

    def legs(self):
        return {key: leg["state"] for key, leg in self.task()["legs"].items()}

    def drain(self, rounds=12):
        for _ in range(rounds):
            self.engine.tick()
            deadline = time.time() + 3
            while (self.engine.busy or self.engine.jobs) and time.time() < deadline:
                time.sleep(.005)
            self.assertFalse(self.engine.busy)

    def run_row(self):
        self.engine.action({"action": "run", "id": self.row_id})


class PipelineTests(QueueCase):
    def test_clip_is_made_ahead_and_posted_only_at_its_time(self):
        self.run_row()
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])
        self.assertEqual(self.task()["stage"], "publish")
        self.now = NOW + timedelta(hours=1)
        self.drain()
        self.assertEqual(sorted(self.provider.steps()[3:]), ["fb", "ph", "yt"])
        self.assertEqual(self.task()["stage"], "done")

    def test_one_failing_destination_does_not_stop_the_others(self):
        self.provider.errors["yt"] = RuntimeError("youtube changed")
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        for _ in range(8):
            self.drain()
            self.now += timedelta(minutes=16)
        self.assertEqual(self.legs(), {"fb": "done", "yt": "check", "ph": "done"}, "it may be public: never just failed")
        self.assertEqual(self.task()["stage"], "check")
        self.assertEqual(self.provider.steps().count("fb"), 1)
        self.assertIn(self.provider.steps().count("yt"), (5, 6), "five tries, then at most a look for the post")
        self.assertTrue(self.provider.incidents)

    def test_locked_phone_holds_only_the_phone(self):
        self.provider.errors["ph"] = ServiceError("phone", "unlock the screen", nothing_sent=True)
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        self.drain()
        self.assertEqual(self.legs(), {"fb": "done", "yt": "done", "ph": "hold"})
        self.assertEqual(self.provider.steps().count("ph"), 1)
        del self.provider.errors["ph"]
        self.engine.action({"action": "resume", "id": self.row_id})
        self.drain()
        self.assertEqual(self.task()["stage"], "done")
        self.assertEqual(self.provider.steps().count("fb"), 1)

    def test_login_on_the_shopee_account_shows_on_the_row(self):
        self.provider.errors["search"] = ServiceError("login", "signed out")
        self.run_row()
        self.drain()
        self.assertEqual(self.engine.snapshot()["rows"][0]["hold"], "login")
        self.assertEqual(self.provider.steps(), ["search"])

    def test_link_comment_is_retried_without_posting_again(self):
        self.provider.results["fb"] = {"state": "comment", "receipt": "post-1", "url": "https://www.facebook.com/reel/1"}
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        self.drain()
        self.assertEqual(self.legs()["fb"], "comment")
        self.assertEqual(self.provider.steps().count("fb"), 1, "the comment waits before another try")
        self.provider.results["fb"] = {"state": "done", "receipt": "post-1"}
        self.now += timedelta(minutes=2)
        self.drain()
        self.assertEqual(self.legs()["fb"], "done")
        self.assertEqual(self.task()["legs"]["fb"]["url"], "https://www.facebook.com/reel/1")

    def test_success_without_a_receipt_is_not_accepted(self):
        self.provider.results["fb"] = {"state": "done"}
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        self.drain()
        self.assertEqual(self.legs()["fb"], "retry")

    def test_one_off_test_without_publishing_stops_at_review(self):
        self.engine.action({"action": "test", "id": self.row_id})
        self.drain()
        self.assertEqual(self.task()["stage"], "review")
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])
        self.assertFalse(self.engine.snapshot()["rows"][0]["active"])


class RestartAndLateTests(QueueCase):
    def test_reopening_does_not_post_again(self):
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        self.drain()
        self.engine.close()
        self.provider.calls.clear()
        self.engine = self.open_engine()
        self.drain()
        self.assertEqual(self.provider.calls, [])

    def test_post_interrupted_midway_is_reconciled_even_when_late(self):
        self.run_row()
        self.drain()
        with self.engine.lock:
            s = self.engine.get("state")
            s["tasks"][0]["legs"]["fb"].update(state="publish", running=True)
            self.engine.commit(s)
        self.engine.close()
        self.now = NOW + timedelta(hours=5)
        self.engine = self.open_engine()
        self.provider.calls.clear()
        self.drain()
        self.assertEqual(self.provider.steps(), ["fb"])
        self.assertEqual(self.legs(), {"fb": "done", "yt": "missed", "ph": "missed"})

    def test_work_more_than_two_hours_late_is_skipped(self):
        self.run_row()
        self.drain()
        self.engine.close()
        self.now = NOW + timedelta(hours=3, minutes=1)
        self.engine = self.open_engine()
        self.provider.calls.clear()
        self.drain()
        self.assertEqual(self.task()["stage"], "missed")
        self.assertEqual(self.provider.calls, [])

    def test_a_late_clip_that_was_never_made_is_skipped(self):
        self.run_row()
        self.engine.tick()
        deadline = time.time() + 3
        while self.engine.busy and time.time() < deadline:
            time.sleep(.005)
        self.now = NOW + timedelta(hours=4)
        self.provider.calls.clear()
        self.drain()
        self.assertEqual(self.task()["stage"], "missed")
        self.assertEqual(self.provider.calls, [])


class ActionTests(QueueCase):
    def test_retry_runs_only_the_failed_destination(self):
        self.provider.errors["yt"] = RuntimeError("down")
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        for _ in range(8):
            self.drain()
            self.now += timedelta(minutes=16)
        del self.provider.errors["yt"]
        self.provider.calls.clear()
        self.engine.action({"action": "retryLeg", "taskId": self.task()["id"], "dest": "yt"})
        self.drain()
        self.assertEqual(self.provider.steps(), ["yt"])
        self.assertEqual(self.task()["stage"], "done")

    def test_run_needs_a_complete_destination(self):
        row_id = self.add_row(dest=dict(fb=dict(on=True, account="fb1", page="", link="comment"),
                                        yt=dict(on=False, account="", link="comment"),
                                        ph=dict(on=False, account="")))
        with self.assertRaises(ValueError):
            self.engine.action({"action": "run", "id": row_id})

    def test_page_must_belong_to_the_chosen_account(self):
        with self.assertRaises(ValueError):
            self.add_row(dest=dict(fb=dict(on=True, account="fb1", page="999", link="comment"),
                                   yt=dict(on=False, account="", link="comment"), ph=dict(on=False, account="")))

    def test_account_in_use_cannot_be_deleted(self):
        with self.assertRaises(ValueError):
            self.engine.action({"action": "deleteAccount", "id": "yt1"})

    def test_cancelled_task_is_never_posted(self):
        self.run_row()
        self.drain()
        self.engine.action({"action": "cancelTask", "id": self.row_id, "taskId": self.task()["id"]})
        self.now = NOW + timedelta(hours=1)
        self.provider.calls.clear()
        self.drain()
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.task()["stage"], "cancelled")

    def test_repeating_a_start_request_does_not_start_twice(self):
        command = {"action": "test", "id": self.row_id, "fresh": True,
                   "requestId": "0b9c2f5e-1111-4222-8333-444455556666"}
        first = self.engine.action(command)
        second = self.engine.action(command)
        self.assertEqual(first["taskId"], second["taskId"])
        self.assertEqual(len(self.engine.snapshot()["tasks"]), 1)

    def test_nothing_runs_without_a_verified_login(self):
        self.engine.allowed = lambda: False
        self.run_row()
        self.drain()
        self.assertEqual(self.provider.calls, [])


if __name__ == "__main__":
    unittest.main()
