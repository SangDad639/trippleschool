"""What the queue does when a person changes their mind, or the computer lets it down: a stopped job goes on with the
settings of now, a cancelled one tells what went out, and a full disk loses nothing. Real Engine, pretend connector."""
from datetime import timedelta
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import ai
from errors import ServiceError
from features import media
from product_lists import PRODUCT, Blacklist
import features.queue as queue
from test_queue_rules import SURE, UNCLEAR, Case

DISK_FULL = OSError(28, "No space left on device")


class StoppedJobTests(Case):
    """A job that stopped after five tries, taken up again after the set was changed."""

    def stop_at(self, step):
        self.provider.errors[step] = RuntimeError("พัง")
        self.post()
        self.later()
        self.assertEqual((self.task()["stage"], self.task()["stopped"]["stage"]), ("review", step))
        self.engine.action({"action": "pause", "id": self.row_id})
        del self.provider.errors[step]

    def test_it_goes_on_with_the_destinations_of_now(self):
        self.stop_at("creative")
        self.only("yt")
        self.engine.action(dict(action="retryTask", taskId=self.task()["id"]))
        self.drain()
        self.assertEqual([s for s in self.provider.steps() if s in ("fb", "yt", "ph")], ["yt"])
        self.assertEqual(self.task()["stage"], "done")

    def test_a_change_that_made_earlier_work_stale_makes_it_again(self):
        self.stop_at("render")
        self.only("fb", productRules=dict(terms="lamp"))
        self.assertEqual(self.task()["stopped"]["stage"], "search")
        self.engine.action(dict(action="retryTask", taskId=self.task()["id"]))
        self.drain()
        self.assertEqual((self.count("search"), self.count("creative"), self.task()["stage"]), (2, 2, "done"))
        self.assertEqual(self.task()["config"]["productRules"]["terms"], "lamp")

    def test_a_product_blocked_meanwhile_is_not_worked_on_again(self):
        self.provider.results["search"] = dict(product=dict(name="แก้ว", shopId="1", itemId="2"), affiliate="https://s.shopee.co.th/a")
        self.stop_at("creative")
        blocked = Blacklist(self.root)
        blocked.add([dict(what=PRODUCT, key="1/2", id="1/2", shopId="1", itemId="2", name="แก้ว")], self.now.isoformat())
        with self.assertRaisesRegex(ValueError, "บัญชีดำ"):
            self.engine.action(dict(action="retryTask", taskId=self.task()["id"]))
        blocked.path.write_text("{broken", "utf-8")
        with self.assertRaisesRegex(ValueError, "บัญชีดำ"):
            self.engine.action(dict(action="retryTask", taskId=self.task()["id"]))
        self.assertEqual(self.task()["stage"], "review")

    def test_it_does_not_go_on_when_nothing_is_chosen_to_post_to(self):
        self.stop_at("creative")
        self.only()
        with self.assertRaises(ValueError):
            self.engine.action(dict(action="retryTask", taskId=self.task()["id"]))
        self.assertEqual(self.task()["stage"], "review")


class ChangedDestinationTests(Case):
    """One destination went wrong, the set was then pointed elsewhere."""

    def another_page(self):
        with self.engine.lock:
            s = self.engine.get("state")
            next(a for a in s["accounts"] if a["id"] == "fb1")["pages"].append(dict(id="456", name="other"))
            self.engine.commit(s)
        row = self.engine.snapshot()["rows"][0]
        self.engine.action({"action": "pause", "id": self.row_id})
        self.engine.action({"action": "row", "id": self.row_id, "value": dict(
            dest=dict(row["dest"], fb=dict(row["dest"]["fb"], page="456")))})

    def test_a_failed_post_is_not_sent_to_the_old_page(self):
        self.only("fb")
        self.provider.errors["fb"] = SURE
        self.post()
        self.later()
        self.assertEqual(self.task()["stage"], "partial")
        self.another_page()
        self.provider.errors.clear()
        before = self.count("fb")
        with self.assertRaisesRegex(ValueError, "เปลี่ยน"):
            self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="fb"))
        self.drain()
        self.assertEqual(self.count("fb"), before)

    def test_saying_there_is_no_post_closes_it_instead_of_sending(self):
        self.only("fb")
        self.provider.errors["fb"] = UNCLEAR
        self.post()
        self.later()
        self.another_page()
        self.provider.errors.clear()
        before = self.count("fb")
        done = self.engine.action(dict(action="legNoPost", taskId=self.task()["id"], dest="fb"))
        self.assertIn("เปลี่ยน", done["closed"])
        self.later(3, 60)
        self.assertEqual((self.leg()["state"], self.task()["stage"], self.count("fb")), ("missed", "missed", before))

    def test_a_deleted_set_can_still_be_settled(self):
        self.only("fb")
        self.provider.errors["fb"] = UNCLEAR
        self.post()
        self.later()
        task_id = self.task()["id"]
        with self.engine.lock:          # as left by an earlier build, or a set removed while this was open
            s = self.engine.get("state")
            s["rows"] = []
            self.engine.commit(s)
        self.assertIn("ถูกลบ", self.engine.action(dict(action="legNoPost", taskId=task_id, dest="fb"))["closed"])
        self.assertEqual(self.engine.snapshot()["tasks"][0]["stage"], "missed")


class OneLookIsNoProofTests(Case):
    def absent(self, **more):
        self.only("fb")
        self.provider.errors["fb"] = UNCLEAR
        self.post()
        del self.provider.errors["fb"]
        self.provider.results["fb"] = dict(state="absent", **more)
        self.now += timedelta(hours=3)
        self.drain()

    def test_after_the_button_was_pressed_it_stays_open(self):
        self.absent(pressed=True)
        self.assertEqual((self.leg()["state"], self.task()["stage"]), ("check", "check"))
        self.assertEqual(self.leg()["review"]["looks"], 0)

    def test_when_the_button_was_never_reached_it_is_closed(self):
        self.absent()
        self.assertEqual((self.leg()["state"], self.task()["stage"]), ("missed", "missed"))


class OldJobTests(Case):
    """Finished days ago, so kept short in the live state."""

    def old_failure(self):
        self.provider.results["creative"] = dict(creative=dict(parts=["บท"], captions=dict(fb="แคปชัน")))
        self.only("fb", "yt")
        self.provider.errors["yt"] = SURE
        self.post()
        self.later()
        self.now += timedelta(days=4)
        self.engine.tick()
        self.assertTrue(self.task()["slim"])
        self.assertNotIn("creative", self.task())
        self.provider.errors.clear()

    def test_it_is_read_back_whole_before_it_is_sent(self):
        self.old_failure()
        seen = []
        perform = self.provider.perform
        self.provider.perform = lambda task, state, step: (seen.append(task.get("creative")), perform(task, state, step))[1]
        self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="yt"))
        self.drain()
        self.assertEqual(seen, [dict(parts=["บท"], captions=dict(fb="แคปชัน"))])
        self.assertEqual((self.task()["stage"], self.count("fb"), self.count("yt")), ("done", 1, 6))

    def test_the_history_keeps_one_line_for_it(self):
        self.old_failure()
        self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="yt"))
        self.drain()
        self.now += timedelta(days=4)
        self.engine.tick()
        with self.engine.lock:
            lines = self.engine.sql.execute("SELECT COUNT(*) FROM history WHERE id=?", (self.task()["id"],)).fetchone()[0]
        self.assertEqual(lines, 1)

    def test_a_clip_deleted_from_the_computer_is_said_so(self):
        self.old_failure()
        with self.engine.lock:
            s = self.engine.get("state")
            s["tasks"][0]["video"] = dict(status="deleted")
            self.engine.commit(s)
        with self.assertRaisesRegex(ValueError, "ลบ"):
            self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="yt"))


class CancelTests(Case):
    def cancel(self):
        return self.engine.action(dict(action="cancelTask", id=self.row_id, taskId=self.task()["id"]))

    def test_what_may_be_public_stays_open_and_the_rest_is_dropped(self):
        self.only("fb", "yt")
        self.provider.errors = dict(fb=UNCLEAR, yt=SURE)
        self.post()
        self.cancel()
        self.assertEqual((self.leg("fb")["state"], self.leg("yt")["state"], self.task()["stage"]),
                         ("check", "missed", "check"))
        self.provider.errors.clear()
        self.later(3, 60)
        self.assertEqual(self.count("fb"), 1, "the set is paused: it does nothing by itself")
        self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="fb"))
        self.drain()
        self.assertEqual((self.leg("fb")["state"], self.leg("yt")["state"]), ("done", "missed"))
        self.assertEqual((self.count("yt"), self.task()["stage"]), (1, "partial"))

    def test_nothing_sent_means_simply_cancelled(self):
        self.only("yt")
        self.provider.errors["yt"] = SURE
        self.post()
        self.cancel()
        self.later(3, 60)
        self.assertEqual((self.task()["stage"], self.count("yt")), ("cancelled", 1))

    def cancel_during_post(self, error=None, result=None):
        self.only("fb")
        started, go_on = threading.Event(), threading.Event()
        perform = self.provider.perform

        def slow(task, state, step):
            if step != "fb":
                return perform(task, state, step)
            started.set()
            go_on.wait(5)
            if error:
                raise error
            return result or perform(task, state, step)
        self.provider.perform = slow
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        for _ in range(200):
            self.engine.tick()
            if started.wait(.01):
                break
        self.cancel()
        go_on.set()
        self.drain(1)
        self.provider.perform = perform

    def test_a_post_that_came_through_during_the_cancel_is_recorded(self):
        self.cancel_during_post()
        self.assertTrue(self.leg()["receipt"])
        self.assertEqual(self.leg()["state"], "done")

    def test_a_link_comment_is_not_placed_after_a_cancel(self):
        self.cancel_during_post(result=dict(state="comment", receipt="9", url=""))
        self.later(3, 60)
        self.assertEqual(self.leg()["receipt"], "9")
        self.assertNotIn("fb", self.provider.steps(), "the comment step never ran")

    def test_an_unclear_end_during_the_cancel_is_looked_for(self):
        self.cancel_during_post(error=UNCLEAR)
        self.assertEqual((self.leg()["state"], self.task()["stage"]), ("check", "check"))
        self.assertTrue(self.leg()["checkOnly"], "whatever happens next only looks")
        self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="fb"))
        self.drain()
        self.assertEqual((self.leg()["state"], self.task()["stage"]), ("done", "done"))

    def test_a_paused_set_is_not_sent_even_at_the_last_moment(self):
        self.only("fb")
        self.engine.action({"action": "run", "id": self.row_id})
        self.drain()
        task = self.task()
        self.now += timedelta(hours=1)
        self.assertEqual(self.engine.refuse_send(task, "fb"), "")
        self.engine.action({"action": "pause", "id": self.row_id})
        self.assertIn("พัก", self.engine.refuse_send(task, "fb"))


class FullDiskTests(Case):
    def fail_commits(self, when, times=1):
        real, left = self.engine.commit, [times]

        def commit(state):
            if left[0] and when(state):
                left[0] -= 1
                raise DISK_FULL
            real(state)
        self.engine.commit = commit

    def settle(self):
        end = time.monotonic() + 5
        while (self.engine.busy or self.engine.jobs) and time.monotonic() < end:
            time.sleep(.002)

    def rounds(self, count):
        for _ in range(count):
            self.engine._round()
            self.settle()

    def test_a_result_that_could_not_be_saved_is_saved_later_and_not_done_again(self):
        self.only("fb")
        main = threading.main_thread()
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.fail_commits(lambda s: threading.current_thread() is not main, times=4)
        self.rounds(1)
        self.assertIn("No space", self.engine.fault["text"], "the page says what is wrong")
        self.rounds(12)
        self.assertIsNone(self.engine.fault)
        self.assertEqual(self.provider.steps(), ["search", "creative", "render", "fb"], "each step ran once")
        self.assertEqual((self.task()["stage"], self.engine.jobs), ("done", 0))

    def test_while_the_disk_stays_full_nothing_new_starts(self):
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.fail_commits(lambda s: not any(t.get("running") for t in s["tasks"]), times=50)
        self.rounds(10)
        self.assertEqual(self.provider.steps(), ["search"])
        self.assertTrue(self.engine.fault)

    def test_a_claim_that_could_not_be_saved_frees_its_place(self):
        self.only("fb")
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.fail_commits(lambda s: any(t.get("running") for t in s["tasks"]), times=2)
        self.rounds(2)
        self.assertEqual((self.engine.jobs, self.engine.busy, self.provider.steps()), (0, set(), []))
        self.rounds(8)
        self.assertEqual(self.task()["stage"], "done")

    def test_an_outcome_that_can_never_be_saved_is_looked_for_not_sent_again(self):
        self.only("fb")
        self.provider.results["fb"] = dict(state="done", receipt="1", url="", link=object())     # not JSON
        self.post()
        self.assertTrue(self.provider.incidents, "it is reported")
        leg = self.leg()
        self.assertEqual((leg["state"], leg["attempts"], leg["submitted"], self.count("fb")), ("retry", 1, True, 1),
                         "one try is used and the next one waits its turn")
        self.assertFalse(leg.get("running"))
        del self.provider.results["fb"]
        self.later(2, 5)
        self.assertEqual(self.task()["stage"], "done")

    def test_the_note_for_support_may_fail_too(self):
        with patch.object(self.engine, "tick", side_effect=DISK_FULL), \
                patch.object(Path, "write_text", side_effect=DISK_FULL):
            self.engine._round()
        self.assertIn("No space", self.engine.fault["text"])

    def test_closing_with_a_full_disk_then_opening_again_looks_first(self):
        self.only("fb")
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.rounds(3)
        self.assertEqual(self.provider.steps()[-1], "render")
        self.fail_commits(lambda s: any(t["legs"]["fb"].get("receipt") for t in s["tasks"]), times=50)
        self.rounds(1)
        self.engine.close()
        self.engine = self.open_engine()
        self.assertTrue(self.leg()["submitted"], "it may be public")


class UploadedClipTests(Case):
    def clip(self):
        folder = Path(self.root) / "tasks" / ("a" * 32)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def named(self):
        with self.engine.lock, patch.object(media, "info", return_value=dict(source="upload")):
            return queue._task_id(self.engine, self.engine.get("state"), "a" * 32)

    def test_a_clip_queued_before_gets_a_job_of_its_own(self):
        folder = self.clip()
        self.assertEqual(self.named(), "a" * 32)
        for left in ("fb-post-intent.json", "yt-post-receipt.json"):
            with self.subTest(left):
                (folder / left).write_text("{}")
                self.assertNotEqual(self.named(), "a" * 32, "an old receipt must not answer for a new post")
                (folder / left).unlink()
        (folder / "phone").mkdir()
        self.assertNotEqual(self.named(), "a" * 32)


class CodexTimeLimitTests(unittest.TestCase):
    CHILD = "import time,sys,os;open(sys.argv[1],'w').write(str(os.getpid()));time.sleep(60)"
    PARENT = "import subprocess,sys;subprocess.run([sys.executable,'-c',sys.argv[1],sys.argv[2]])"

    def test_everything_it_started_is_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            note = Path(folder) / "child.txt"
            with self.assertRaisesRegex(ServiceError, "10 นาที"):
                ai.run_limited([sys.executable, "-c", self.PARENT, self.CHILD, str(note)], b"", folder, limit=3)
            self.assertTrue(note.read_text(), "the child had started")
            alive = subprocess.run(["tasklist", "/FI", "PID eq " + note.read_text(), "/NH"], capture_output=True,
                                   text=True, errors="replace").stdout
            self.assertNotIn(note.read_text(), alive)

    def test_a_normal_answer(self):
        code, said = ai.run_limited(
            [sys.executable, "-c", "import sys;sys.stderr.write(sys.stdin.read());sys.exit(3)"], b"hello", ".", limit=30)
        self.assertEqual((code, said), (3, "hello"))


if __name__ == "__main__":
    unittest.main()
