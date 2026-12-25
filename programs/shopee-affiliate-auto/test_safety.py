"""Ways a clip could be posted twice, posted when it should not be, or left stuck."""
import threading
import time
import unittest
from datetime import timedelta
from unittest.mock import patch

from engine import Engine, WORKERS
from errors import ServiceError
from storage import FolderInUse
from test_engine import NOW, FakeProvider, QueueCase


class Recording(FakeProvider):
    """Also keeps what the connector was told about each destination, and can be held mid-step."""
    def __init__(self):
        super().__init__()
        self.told = []
        self.gate = threading.Event()
        self.gate.set()

    def perform(self, task, state, step):
        if step in task["legs"]:
            self.told.append((step, dict(task["legs"][step])))
        self.gate.wait(5)
        return super().perform(task, state, step)


class SafetyCase(QueueCase):
    def setUp(self):
        super().setUp()
        self.engine.provider = self.provider = Recording()

    def at_post_time(self):
        self.run_row()
        self.drain()
        self.now = NOW + timedelta(hours=1)

    def edit(self, **value):
        self.engine.action({"action": "row", "id": self.row_id, "value": value})

    def dest(self, **off):
        value = self.engine.snapshot()["rows"][0]["dest"]
        for key, item in off.items():
            value[key].update(item)
        return value

    def pause(self):
        self.engine.action({"action": "pause", "id": self.row_id})


class SecondCopyTests(SafetyCase):
    def test_a_second_copy_cannot_open_the_same_data(self):
        with self.assertRaises(FolderInUse):
            Engine(self.root, FakeProvider())


class WaitingWorkTests(SafetyCase):
    def test_nothing_waits_in_the_pool_and_pause_stops_the_rest(self):
        with self.engine.lock:
            s = self.engine.get("state")
            s["accounts"] += [dict(id=f"sp{n}", service="sp", name="sp", connected=True, pages=[])
                              for n in range(2, 7)]
            self.engine.commit(s)
        rows = [self.row_id] + [self.add_row(sp=f"sp{n}") for n in range(2, 7)]
        for row in rows:
            self.engine.action({"action": "run", "id": row})
        self.provider.gate.clear()
        self.engine.tick()
        running = [t for t in self.engine.snapshot()["tasks"] if t["running"]]
        self.assertEqual(len(running), WORKERS - 1, "one worker is kept free for posting")
        for row in rows:
            self.engine.action({"action": "pause", "id": row})
        self.provider.gate.set()
        self.drain()
        self.assertEqual(self.provider.steps(), ["search"] * (WORKERS - 1))


class PauseAndTimeTests(SafetyCase):
    def test_pause_stops_a_test_publish(self):
        self.provider.errors["yt"] = RuntimeError("down")
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.drain()
        self.pause()
        self.provider.calls.clear()
        self.now += timedelta(minutes=30)
        self.drain()
        self.assertEqual(self.provider.calls, [])

    def test_pause_stops_a_manual_retry(self):
        self.provider.errors["yt"] = ServiceError("login", "signed out", nothing_sent=True)
        self.at_post_time()
        self.drain()
        self.engine.action({"action": "retryLeg", "taskId": self.task()["id"], "dest": "yt"})
        self.pause()
        self.provider.calls.clear()
        self.drain()
        self.assertEqual(self.provider.calls, [])

    def test_work_started_by_hand_expires_too(self):
        self.provider.errors["ph"] = ServiceError("phone", "locked", nothing_sent=True)
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.drain()
        self.now += timedelta(hours=3)
        del self.provider.errors["ph"]
        self.provider.calls.clear()
        self.engine.clear_hold("ph1")
        self.drain()
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.task()["legs"]["ph"]["state"], "missed")


class UnclearPostTests(SafetyCase):
    def test_unclear_failure_is_marked_for_checking(self):
        self.provider.errors["fb"] = TimeoutError("no answer after pressing publish")
        self.provider.errors["yt"] = ServiceError("technical", "could not open the form", nothing_sent=True)
        self.at_post_time()
        self.drain()
        self.assertTrue(self.task()["legs"]["fb"]["submitted"])
        self.assertFalse(self.task()["legs"]["yt"].get("submitted"))

    def test_late_unclear_post_is_checked_but_never_sent(self):
        self.provider.errors["fb"] = TimeoutError("no answer")
        self.at_post_time()
        self.drain()
        del self.provider.errors["fb"]
        self.provider.results["fb"] = {"state": "absent"}
        self.now += timedelta(hours=3)
        self.provider.told.clear()
        self.drain()
        self.assertTrue(all(told.get("checkOnly") for step, told in self.provider.told if step == "fb"))
        self.assertEqual(self.task()["legs"]["fb"]["state"], "missed")
        self.assertEqual(self.task()["stage"], "partial")


class EditTests(SafetyCase):
    def prepared_then_paused(self):
        self.run_row()
        self.drain()
        self.pause()
        self.provider.calls.clear()

    def resume_and_post(self):
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        self.drain()

    def test_destinations_switched_off_get_nothing(self):
        self.prepared_then_paused()
        self.edit(dest=self.dest(fb={"on": False}, ph={"on": False}))
        self.resume_and_post()
        self.assertEqual(self.provider.steps(), ["yt"])

    def test_new_product_rules_remake_the_clip(self):
        self.prepared_then_paused()
        old = self.task()["id"]
        self.edit(productRules=dict(terms="lamp"))
        self.resume_and_post()
        self.assertNotEqual(self.task()["id"], old)
        self.assertEqual(self.task()["config"]["productRules"]["terms"], "lamp")

    def test_a_removed_time_slot_is_not_posted(self):
        self.prepared_then_paused()
        self.edit(schedule=dict(times=["20:00"], lead=60, jitter=0))
        self.resume_and_post()
        self.assertEqual(self.provider.calls, [])

    def test_switching_the_ai_account_keeps_the_prepared_clip(self):
        with self.engine.lock:
            s = self.engine.get("state")
            s["accounts"].append(dict(id="ai2", service="ai", name="ai", connected=True, pages=[]))
            self.engine.commit(s)
        self.prepared_then_paused()
        old = self.task()["id"]
        self.edit(ai="ai2")
        self.assertEqual(self.task()["id"], old, "a finished clip must not be generated again")
        self.assertEqual(self.task()["config"]["ai"], "ai2")

    def test_renaming_keeps_the_prepared_clip(self):
        self.prepared_then_paused()
        old = self.task()["id"]
        self.edit(name="new name")
        self.assertEqual(self.task()["id"], old)

    def test_a_partly_posted_clip_drops_only_the_unsent_destination(self):
        self.provider.errors["ph"] = ServiceError("phone", "locked", nothing_sent=True)
        self.at_post_time()
        self.drain()
        self.pause()
        self.edit(dest=self.dest(ph={"on": False}))
        self.assertEqual(sorted(self.task()["legs"]), ["fb", "yt"])
        self.drain()
        self.assertEqual(self.task()["stage"], "done")


    def test_a_retry_never_sends_to_a_destination_that_was_changed(self):
        with self.engine.lock:
            s = self.engine.get("state")
            next(a for a in s["accounts"] if a["id"] == "fb1")["pages"].append(dict(id="456", name="other"))
            self.engine.commit(s)
        self.provider.errors["fb"] = ServiceError("login", "signed out after pressing publish")
        self.at_post_time()
        self.drain()
        self.pause()
        self.edit(dest=self.dest(fb={"page": "456"}))
        self.provider.told.clear()
        self.engine.action({"action": "retryLeg", "taskId": self.task()["id"], "dest": "fb"})
        self.drain()
        self.assertTrue([told for step, told in self.provider.told if step == "fb"])
        self.assertTrue(all(told.get("checkOnly") for step, told in self.provider.told if step == "fb"))


class RowTests(SafetyCase):
    def test_a_destination_hold_stays_visible_on_the_row(self):
        self.provider.errors["ph"] = ServiceError("phone", "locked", nothing_sent=True)
        self.at_post_time()
        self.drain()
        self.now += timedelta(hours=3)
        self.drain()
        self.assertEqual(self.engine.snapshot()["rows"][0]["hold"], "phone")

    def test_start_fresh_does_not_fill_a_slot_that_already_posted(self):
        self.edit(schedule=dict(times=["10:00"], lead=60, jitter=15))
        with patch("scheduler.random.randint", return_value=-15):
            self.run_row()
            self.drain()
            self.now = NOW + timedelta(minutes=46)
            self.drain()
            self.assertEqual(self.task()["stage"], "done")
            self.now = NOW + timedelta(minutes=50)
            self.provider.calls.clear()
            self.engine.action({"action": "run", "id": self.row_id, "fresh": True})
            self.now = NOW + timedelta(hours=1, minutes=10)
            self.drain()
        posted_today = [t for t in self.engine.snapshot()["tasks"] if t["at"].startswith("2026-12-25")]
        self.assertEqual(len(posted_today), 1)

    def test_deleting_a_row_keeps_proof_of_what_was_posted(self):
        self.provider.errors["ph"] = ServiceError("phone", "locked", nothing_sent=True)
        self.at_post_time()
        self.drain()
        self.pause()
        code = self.engine.action({"action": "challenge", "id": self.row_id})["code"]
        self.engine.action({"action": "delete", "id": self.row_id, "code": code})
        kept = self.engine.snapshot()["tasks"]
        self.assertEqual(kept[0]["legs"]["fb"]["receipt"], "fb-" + kept[0]["id"])
        self.assertEqual(kept[0]["stage"], "cancelled")


if __name__ == "__main__":
    unittest.main()
