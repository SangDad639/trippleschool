"""Seams between the parallel pieces: what the lead wired together after the phases were built."""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

import ai
import capabilities
import legs
from engine import Engine
from errors import ServiceError
import scheduler
from test_engine import FakeProvider


class PhoneWaitTests(unittest.TestCase):
    def test_waiting_for_triple_bot_is_not_a_failed_try(self):
        from steps.phone import PhoneWait
        leg = dict(state="publish", attempts=0, retryAt=0, note="", deadline=0)
        now = datetime(2026, 12, 25, tzinfo=timezone.utc)
        for _ in range(legs.MAX_ATTEMPTS + 2):
            legs.apply_error(leg, PhoneWait("Triple Bot ใช้เครื่องอยู่", wait=60), now)
        self.assertEqual((leg["state"], leg["attempts"]), ("retry", 0))
        self.assertEqual(leg["retryAt"], now.timestamp() + 60)
        self.assertNotIn("submitted", leg)


class Declares(FakeProvider):
    def __init__(self, caps):
        super().__init__()
        self.caps = caps

    def capabilities(self):
        return self.caps


class DraftKeyTests(unittest.TestCase):
    def run_with(self, intent, caps):
        with tempfile.TemporaryDirectory() as folder:
            engine = Engine(Path(folder), Declares(caps))
            try:
                with engine.lock:
                    state = engine.get("state")
                    state["accounts"].append(dict(id="ph1", service="ph", name="p", connected=True, pages=[]))
                    engine.commit(state)
                engine.action({"action": "add"})
                row = engine.snapshot()["rows"][0]
                row["dest"]["ph"] = dict(on=True, account="ph1")
                row["designs"] = ["x"]
                task = scheduler.new_task(row, engine.clock(), test=True, publish=True)
                task.update(stage="publish", intent=intent, go=True)
                with engine.lock:
                    state = engine.get("state")
                    state["rows"][0]["dest"]["ph"] = dict(on=True, account="ph1")
                    state["tasks"].append(task)
                    engine.commit(state)
                    return engine._still_wanted(task["id"], "ph")
            finally:
                engine.close()

    def test_a_draft_needs_only_the_draft_capability(self):
        caps = capabilities.production()
        caps["phoneDraft"] = dict(on=True, reason="", note="")
        self.assertTrue(self.run_with("draft", caps))
        self.assertFalse(self.run_with("publish", caps), "posting still needs publishPh")


class NoRealAiInTests(unittest.TestCase):
    def test_codex_is_never_run_from_a_test(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ServiceError) as caught:
            ai.cli_json({"task": "x"}, folder)
        self.assertTrue(caught.exception.nothing_sent)


if __name__ == "__main__":
    unittest.main()
