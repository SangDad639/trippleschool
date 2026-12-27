"""Queue rules that keep a paid, public program honest: unclear posts, retry limits, room between posts, days,
late work, stopped jobs, history. The real Engine with a pretend connector; nothing leaves this process."""
from datetime import timedelta
import json
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

import actions
from errors import ServiceError
import history
import legs
import scheduler
from test_engine import NOW, QueueCase

UNCLEAR = RuntimeError("the page changed after the button was pressed")
SURE = ServiceError("technical", "ไม่พบปุ่ม", nothing_sent=True)


class Case(QueueCase):
    def leg(self, dest="fb"):
        return self.task()["legs"][dest]

    def only(self, *dests, **more):
        """The set posts to these destinations only."""
        row = self.engine.snapshot()["rows"][0]
        dest = {k: dict(v, on=k in dests) for k, v in row["dest"].items()}
        self.engine.action({"action": "row", "id": self.row_id, "value": dict(dest=dest, **more)})

    def post(self):
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.drain()

    def later(self, rounds=8, minutes=16):
        for _ in range(rounds):
            self.now += timedelta(minutes=minutes)
            self.drain(2)

    def count(self, step):
        return self.provider.steps().count(step)

    def story(self):
        return [e["text"] for e in self.engine.snapshot()["rows"][0]["events"]]


class UnclearPostTests(Case):
    def setUp(self):
        super().setUp()
        self.only("fb")
        self.provider.errors["fb"] = UNCLEAR
        self.post()
        self.later()

    def test_it_waits_for_review_and_is_only_looked_for(self):
        self.assertEqual((self.leg()["state"], self.task()["stage"]), ("check", "check"))
        self.assertTrue(self.leg()["checkOnly"])
        del self.provider.errors["fb"]
        self.provider.results["fb"] = {"state": "absent"}
        for _ in range(30):
            self.now += timedelta(hours=2)
            self.drain(1)
        self.assertEqual(self.leg()["state"], "check", "not finding it is no proof that it is not there")
        self.assertEqual(self.leg()["review"]["looks"], len(legs.LOOK_AFTER))
        self.assertEqual(self.leg()["retryAt"], 0, "after the last look a person decides")

    def test_a_later_look_that_finds_it_finishes_the_job(self):
        del self.provider.errors["fb"]
        self.later(3, 60)
        self.assertEqual((self.leg()["state"], self.task()["stage"]), ("done", "done"))
        self.assertNotIn("review", self.leg())
        self.assertNotIn("checkOnly", self.leg())

    def test_found_with_its_link_comment_still_to_do_goes_on_with_the_comment(self):
        del self.provider.errors["fb"]
        self.provider.results["fb"] = {"state": "comment", "receipt": "9", "url": ""}
        self.later(3, 60)
        self.assertEqual((self.leg()["state"], self.task()["stage"]), ("comment", "publish"))

    def test_a_person_can_say_it_is_there(self):
        self.engine.action(dict(action="legPosted", taskId=self.task()["id"], dest="fb",
                                url="https://www.facebook.com/reel/123456"))
        leg, sends = self.leg(), self.count("fb")
        self.assertEqual((leg["state"], leg["confirmedBy"], self.task()["stage"]), ("done", "person", "done"))
        self.later(4, 60)
        self.assertEqual(self.count("fb"), sends, "nothing is sent or looked for after that")

    def test_a_pasted_link_must_belong_to_the_destination(self):
        for bad in ("http://www.facebook.com/reel/1", "https://facebook.com.evil.test/reel/1",
                    "https://www.youtube.com/shorts/abc", "javascript:alert(1)", "https://user:pw@facebook.com/x"):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.engine.action(dict(action="legPosted", taskId=self.task()["id"], dest="fb", url=bad))
        self.assertEqual(self.leg()["state"], "check")

    def test_a_person_can_say_it_is_not_there_and_it_is_sent_once_more(self):
        folder = Path(self.root) / "tasks" / self.task()["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "fb-post-intent.json").write_text("{}")
        del self.provider.errors["fb"]
        self.engine.action(dict(action="legNoPost", taskId=self.task()["id"], dest="fb"))
        self.assertFalse((folder / "fb-post-intent.json").exists())
        self.assertTrue(list(folder.glob("fb-post-intent.set-aside-*.json")), "kept as evidence")
        self.assertNotIn("checkOnly", self.leg())
        self.drain()
        self.assertEqual(self.leg()["state"], "done")

    def test_look_again_never_sends(self):
        self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="fb"))
        self.assertTrue(self.leg()["checkOnly"])
        before = self.count("fb")
        self.drain(2)
        self.assertEqual(self.count("fb"), before + 1)
        self.assertEqual(self.leg()["state"], "check")

    def test_other_actions_leave_it_alone(self):
        task_id = self.task()["id"]
        self.engine.action({"action": "test", "id": self.row_id, "publish": True, "fresh": True})
        old = next(t for t in self.engine.snapshot()["tasks"] if t["id"] == task_id)
        self.assertEqual(old["stage"], "check", "starting again does not close an open question")
        self.assertNotEqual(self.engine.snapshot()["tasks"][-1]["id"], task_id)


class PhoneUnclearTests(Case):
    def setUp(self):
        super().setUp()
        self.only("ph")
        self.provider.errors["ph"] = ServiceError("phone", "กดโพสต์แล้วสายหลุด")
        self.post()

    def test_the_phone_itself_is_not_held_and_nothing_is_tried_again(self):
        self.assertEqual((self.leg("ph")["state"], self.count("ph")), ("check", 1))
        self.assertEqual(self.engine.snapshot()["holds"], {}, "the next clip may still use this phone")
        self.later(6, 60)
        self.assertEqual(self.count("ph"), 1)

    def test_looking_again_is_refused_with_what_to_do(self):
        with self.assertRaisesRegex(ValueError, "แอป"):
            self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="ph"))

    def test_a_person_settles_it_either_way(self):
        with patch.object(actions.phone_journal, "confirm_press", return_value=dict(kind="post"), create=True) as said:
            self.engine.action(dict(action="legPosted", taskId=self.task()["id"], dest="ph"))
        said.assert_called_once()
        self.assertEqual((self.leg("ph")["state"], self.task()["stage"]), ("done", "done"))


class RetryLimitTests(Case):
    def test_a_script_or_clip_that_keeps_failing_stops_and_can_go_on_from_there(self):
        for step in ("creative", "render"):
            with self.subTest(step):
                self.provider.calls.clear()
                self.provider.errors = {step: RuntimeError("พัง")}
                self.engine.action({"action": "test", "id": self.row_id, "publish": True, "fresh": True})
                self.later(12, 5)
                task = self.engine.snapshot()["tasks"][-1]
                self.assertEqual((task["stage"], task["stopped"]["stage"]), ("review", step))
                self.assertEqual(self.count(step), 5)
                self.provider.errors = {}
                self.engine.action(dict(action="retryTask", taskId=task["id"]))
                self.later(3, 15)
                task = next(t for t in self.engine.snapshot()["tasks"] if t["id"] == task["id"])
                self.assertEqual(task["stage"], "done")
                self.assertEqual(self.count("search"), 1, "what was already made is kept")

    def test_a_certain_failure_ends_as_failed_not_as_unclear(self):
        self.only("yt")
        self.provider.errors["yt"] = SURE
        self.post()
        self.later()
        self.assertEqual((self.leg("yt")["state"], self.count("yt")), ("failed", 5))

    def test_waiting_for_a_busy_profile_is_not_a_failure(self):
        self.provider.errors["render"] = ServiceError("technical", "Chrome ของบัญชีนี้กำลังใช้อยู่", nothing_sent=True, wait=30)
        self.post()
        self.later(12, 1)
        self.assertEqual((self.task()["stage"], self.task()["attempts"]), ("render", 0))
        self.assertEqual(self.provider.incidents, [], "waiting is no incident")
        self.assertEqual(sum("กำลังใช้อยู่" in t for t in self.story()), 1, "one line for a long wait")
        del self.provider.errors["render"]
        self.later(2, 1)
        self.assertEqual(self.task()["stage"], "done")

    def test_signing_in_again_does_not_use_up_the_tries(self):
        self.provider.errors["render"] = ServiceError("login", "หลุดจากระบบ", nothing_sent=True)
        self.post()
        for _ in range(7):
            self.engine.clear_hold("ai1")
            self.drain(1)
        self.assertEqual(self.task()["stage"], "render")
        del self.provider.errors["render"]
        self.engine.clear_hold("ai1")
        self.drain()
        self.assertEqual(self.task()["stage"], "done")


class LastMomentTests(Case):
    """Engine.refuse_send: asked again right before something becomes public."""

    def setUp(self):
        super().setUp()
        self.only("fb")
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.drain(3)
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"][0].update(stage="publish")
            state["tasks"][0]["legs"]["fb"].update(state="publish", running=True)
            state["tasks"][0]["legs"]["fb"].pop("receipt", None)
            self.engine.commit(state)
        self.claimed = self.task()

    def change(self, fn):
        with self.engine.lock:
            state = self.engine.get("state")
            fn(state, state["tasks"][0])
            self.engine.commit(state)

    def test_an_unchanged_job_may_go(self):
        self.assertEqual(self.engine.refuse_send(self.claimed, "fb"), "")

    def test_each_reason_not_to_send(self):
        def other_page(state, task):
            task["config"]["dest"]["fb"]["page"] = "999"

        def posted(state, task):
            task["legs"]["fb"]["receipt"] = "1"
        cases = {"หยุดแล้ว": lambda s, t: t.update(stage="cancelled"),
                 "ไม่ได้สั่ง": lambda s, t: t.update(intent="hold"), "ถูกเปลี่ยน": other_page, "โพสต์ไปแล้ว": posted,
                 "เลยเวลา": lambda s, t: t["legs"]["fb"].update(deadline=0),
                 "ถูกพัก": lambda s, t: s["holds"].update({"target:fb1:123": "target"})}
        for text, change in cases.items():
            with self.subTest(text):
                before = self.engine._raw("state")
                self.change(change)
                self.assertIn(text, self.engine.refuse_send(self.claimed, "fb"))
                self.engine.put("state", json.loads(before))
        self.engine.allowed = lambda: False
        self.assertIn("สิทธิ์", self.engine.refuse_send(self.claimed, "fb"))

    def test_a_withdrawn_send_is_no_failed_try(self):
        self.change(lambda s, t: t["legs"]["fb"].update(state="wait", running=False))
        self.provider.errors["fb"] = ServiceError("technical", "เลยเวลา", nothing_sent=True, withdrawn=True)
        self.drain(1)
        self.assertEqual((self.leg()["attempts"], self.leg()["state"]), (0, "wait"))
        self.assertEqual(self.provider.incidents, [])


class RoomBetweenPostsTests(Case):
    def test_the_same_page_never_gets_a_burst(self):
        self.only("fb")
        for _ in range(3):
            row = self.add_row(dest=dict(fb=dict(on=True, account="fb1", page="123", link="comment"),
                                         yt=dict(on=False), ph=dict(on=False)))
            self.engine.action({"action": "test", "id": row, "publish": True})
        self.drain()
        self.assertEqual(self.count("fb"), 1)
        waiting = [t["legs"]["fb"] for t in self.engine.snapshot()["tasks"] if t["stage"] == "publish"]
        self.assertEqual(len(waiting), 2)
        self.assertTrue(all("เว้นระยะ" in leg["note"] for leg in waiting))
        self.now += timedelta(minutes=11)
        self.drain()
        self.assertEqual(self.count("fb"), 2)
        self.now += timedelta(minutes=11)
        self.drain()
        self.assertEqual(self.count("fb"), 3)

    def test_a_day_limit_and_an_account_of_its_own(self):
        self.engine.action({"action": "settings", "value": dict(limits=dict(
            fb=dict(gap=0, perDay=1), yt=dict(gap=0, perDay=0), ph=dict(gap=0, perDay=0)))})
        self.only("fb")
        self.post()
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.drain()
        self.assertEqual(self.count("fb"), 1)
        self.assertIn("ครบ 1 โพสต์", self.engine.snapshot()["tasks"][-1]["legs"]["fb"]["note"])
        self.engine.action(dict(action="accountLimits", id="fb1", value=dict(gap=0, perDay=5)))
        self.assertEqual(scheduler.limits_of(self.engine.snapshot(), self.task()["config"], "fb")["perDay"], 5)

    def test_bad_limits_are_refused(self):
        for bad in (dict(gap=-1, perDay=1), dict(gap=9999, perDay=1), dict(gap="5", perDay=1), dict(gap=True, perDay=1)):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.engine.action({"action": "settings", "value": dict(limits=dict(fb=bad))})


class DayAndPriorityTests(Case):
    def test_only_the_chosen_days_are_queued(self):
        self.only("fb", schedule=dict(times=["10:00"], lead=60, jitter=0, days=[(NOW.weekday() + 1) % 7]))
        self.run_row()
        self.engine.tick()
        self.assertEqual([scheduler.datetime.fromisoformat(t["at"]).weekday() for t in self.engine.snapshot()["tasks"]],
                         [(NOW.weekday() + 1) % 7])

    def test_no_day_or_a_made_up_day_is_refused(self):
        for days in ([], [7], [1, 1], ["1"], [True]):
            with self.subTest(days), self.assertRaises(ValueError):
                self.only("fb", schedule=dict(times=["10:00"], lead=60, jitter=0, days=days))

    def test_an_important_set_goes_first(self):
        first = self.add_row(priority=1)
        with patch("engine.WORKERS", 2):        # one free place for making clips
            for row in (self.row_id, first):
                self.engine.action({"action": "test", "id": row, "publish": True})
            self.engine.tick()
            started = [t["row"] for t in self.engine.snapshot()["tasks"] if t["attempts"] or t.get("runningSince")]
        self.assertEqual(started, [first])


class LateWorkTests(Case):
    def late(self, policy):
        self.engine.action({"action": "settings", "value": dict(late=policy)})
        self.only("fb")
        self.run_row()
        self.drain()
        self.now = NOW + timedelta(hours=6)     # the computer was off at 10:00
        self.drain()

    def test_late_work_is_skipped_by_default(self):
        self.late("skip")
        self.assertEqual((self.task()["stage"], self.count("fb")), ("missed", 0))

    def test_or_kept_for_a_person_and_posted_only_on_their_word(self):
        self.late("keep")
        self.assertEqual((self.leg()["state"], self.leg()["holdKind"], self.count("fb")), ("hold", "late", 0))
        self.engine.clear_hold("fb1")
        self.drain()
        self.assertEqual(self.count("fb"), 0, "an account coming back does not send it")
        self.engine.action({"action": "pause", "id": self.row_id})
        self.engine.action({"action": "run", "id": self.row_id, "fresh": True})
        self.assertNotEqual(self.task()["stage"], "cancelled", "a fresh start keeps the finished clip")
        self.engine.action(dict(action="retryLeg", taskId=self.task()["id"], dest="fb"))
        self.drain()
        self.assertEqual(self.leg()["state"], "done")


class AccountInUseTests(Case):
    def test_an_account_open_work_still_needs_is_not_removed(self):
        self.only("fb")
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        with self.engine.lock:
            state = self.engine.get("state")
            state["rows"][0]["dest"]["fb"].update(account="", on=False)
            self.engine.commit(state)
        with self.assertRaisesRegex(ValueError, "งานในคิว"):
            self.engine.action({"action": "deleteAccount", "id": "fb1"})
        self.drain()
        self.engine.action({"action": "deleteAccount", "id": "fb1"})


class StateSizeTests(Case):
    def test_an_idle_round_writes_nothing(self):
        self.engine.tick()
        before = self.engine.snapshot()["revision"]
        for _ in range(5):
            self.engine.tick()
        self.assertEqual(self.engine.snapshot()["revision"], before)

    def test_a_task_does_not_carry_the_picture_and_story_of_its_set(self):
        photo = "data:image/png;base64," + "A" * 1000
        self.only("fb", photo=photo)
        self.post()
        self.assertNotIn("photo", self.task()["config"])
        self.assertNotIn("events", self.task()["config"])
        self.assertEqual(self.engine.snapshot()["rows"][0]["photo"], photo)

    def test_old_finished_work_moves_to_history_and_stays_readable(self):
        self.provider.results["creative"] = dict(creative=dict(parts=["บท" * 500], captions=dict(fb="แคปชัน")))
        self.only("fb")
        self.post()
        done = self.task()
        self.now += timedelta(days=4)
        self.engine.tick()
        small = self.task()
        self.assertTrue(small["slim"])
        self.assertNotIn("creative", small)
        self.assertEqual(small["legs"]["fb"]["receipt"], done["legs"]["fb"]["receipt"], "proof stays at hand")
        self.assertEqual(small["config"]["dest"]["fb"]["page"], "123", "the repeat rules still see where it went")
        with self.engine.lock:
            self.assertEqual(self.engine.history.full(done["id"])["creative"], done["creative"])
        self.now += history.DROP_AFTER
        self.engine.tick()
        self.assertEqual([t for t in self.engine.snapshot()["tasks"] if t["id"] == done["id"]], [])
        with self.engine.lock:
            self.assertEqual([t["id"] for t in self.engine.history.page()], [done["id"]])

    def test_work_waiting_for_a_person_is_not_moved_away(self):
        self.only("fb")
        self.provider.errors["fb"] = UNCLEAR
        self.post()
        self.later()
        self.now += timedelta(days=60)
        self.engine.tick()
        self.assertEqual(self.task()["stage"], "check")
        self.assertNotIn("slim", self.task())


class QueueFaultTests(Case):
    def test_a_broken_round_is_shown_and_cleared_when_it_works_again(self):
        with patch.object(self.engine, "tick", side_effect=RuntimeError("พัง")):
            self.engine._round()
            self.engine._round()
        self.assertEqual((self.engine.fault["text"], self.engine.fault["count"]), ("พัง", 2))
        self.assertIn("Traceback", (Path(self.root) / "scheduler-error.txt").read_text("utf8"))
        self.engine._round()
        self.assertIsNone(self.engine.fault)


if __name__ == "__main__":
    unittest.main()
