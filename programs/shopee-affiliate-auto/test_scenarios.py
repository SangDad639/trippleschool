"""Whole days and whole failures as a customer would meet them: the real Engine, queue, spacing, history and issue
reports with pretend services and a clock that is moved by hand. Nothing leaves this process.

Together with the tests named in RELEASE-CHECKLIST.md this covers the 25 scenarios of the release."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
import shutil
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from errors import ServiceError
import netcheck
import scheduler
from test_engine import NOW, FakeProvider, QueueCase

DESTS = ("fb", "yt", "ph")
OFFLINE = ServiceError("technical", "ต่ออินเทอร์เน็ตไม่ได้", nothing_sent=True)


class Watched(FakeProvider):
    """Also notes what ran at the same moment on one account, when each post went out, and may copy the disk mid-step."""

    def __init__(self, clock):
        super().__init__()
        self.clock, self.guard = clock, threading.Lock()
        self.using, self.clashes, self.posts, self.seen = Counter(), [], defaultdict(list), []
        self.power_cut = None       # (step, folder to copy the data to while that step runs)
        self.root = None

    def perform(self, task, state, step):
        keys = scheduler.accounts_for(task, step)
        with self.guard:
            self.using.update(keys)
            self.clashes += [k for k in keys if self.using[k] > 1]
            self.seen.append((step, dict(task["legs"].get(step) or {})))
        try:
            if self.power_cut and self.power_cut[0] == step:
                shutil.copytree(self.root, self.power_cut[1])
                self.power_cut = None
            time.sleep(.001)
            result = super().perform(task, state, step)
            if step in DESTS:
                with self.guard:
                    self.posts[scheduler.target_key(task["config"], step)].append((self.clock(), task["id"]))
            return result
        finally:
            with self.guard:
                self.using.subtract(keys)


class ScenarioCase(QueueCase):
    def setUp(self):
        super().setUp()
        self.watch()

    def open_engine(self):
        engine = super().open_engine()
        shut, closed = engine.close, []
        engine.close = lambda: closed or (closed.append(True), shut())      # each test closes and opens as it likes
        self.addCleanup(engine.close)
        return engine

    def watch(self):
        self.engine.provider = self.provider = Watched(lambda: self.now)
        self.provider.root = self.root

    def only(self, row_id, *dests):
        dest = self.engine.snapshot()["rows"][0]["dest"]
        self.engine.action({"action": "row", "id": row_id, "value": dict(
            dest={k: dict(v, on=k in dests) for k, v in dest.items()})})

    def post(self, row_id=None):
        self.engine.action({"action": "test", "id": row_id or self.row_id, "publish": True})
        self.drain()

    def play(self, hours, minutes=5):
        for _ in range(int(hours * 60 / minutes)):
            self.engine.tick()
            deadline = time.monotonic() + 5
            while (self.engine.busy or self.engine.jobs) and time.monotonic() < deadline:
                time.sleep(.0005)
            self.now += timedelta(minutes=minutes)

    def add_accounts(self, *pairs):
        with self.engine.lock:
            s = self.engine.get("state")
            for service, ident in pairs:
                s["accounts"].append(dict(id=ident, service=service, name=ident, connected=True,
                                          pages=[dict(id="p-" + ident, name="Page")] if service == "fb" else []))
            self.engine.commit(s)

    def reopen_from(self, folder):
        """The computer lost power while the copy was taken; this is the program opened again on what was on disk."""
        self.engine.close()
        self.root = str(folder)
        self.engine = self.open_engine()
        self.watch()

    def cut_during(self, step):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        copy = Path(temp.name) / "data"
        self.provider.power_cut = (step, copy)
        return copy


class NormalDayTests(ScenarioCase):
    def test_one_product_to_one_and_to_three_platforms(self):
        for dests in (("fb",), DESTS):
            with self.subTest(dests):
                self.now += timedelta(hours=1)
                row = self.add_row()
                self.only(row, *dests)
                self.provider.calls.clear()
                self.post(row)
                self.assertEqual(Counter(self.provider.steps()), Counter(["search", "creative", "render", *dests]))
                task = self.task(row)
                self.assertEqual((task["stage"], sorted(k for k, leg in task["legs"].items() if leg.get("receipt"))),
                                 ("done", sorted(dests)))

    def test_several_products_on_several_accounts_never_cross(self):
        self.add_accounts(("sp", "sp2"), ("ai", "ai2"), ("fb", "fb2"), ("yt", "yt2"), ("ph", "ph2"))
        second = self.add_row(sp="sp2", ai="ai2", dest=dict(
            fb=dict(on=True, account="fb2", page="p-fb2", link="comment"), yt=dict(on=True, account="yt2", link="comment"),
            ph=dict(on=True, account="ph2")))
        for row in (self.row_id, second):
            self.engine.action({"action": "test", "id": row, "publish": True})
        self.drain()
        by_target = {key: [ident for _, ident in went] for key, went in self.provider.posts.items()}
        mine, theirs = self.task()["id"], self.task(second)["id"]
        self.assertEqual(len(by_target), 6)
        self.assertTrue(all(ids == [theirs if "2" in key.split(":")[1] else mine] for key, ids in by_target.items()), by_target)
        self.assertEqual(self.provider.clashes, [])


class ThirtyADayTests(ScenarioCase):
    """Three sets of ten posts a day, all on the same page, channel and phone: the tightest a customer can ask for."""

    def setUp(self):
        super().setUp()
        self.rows = [self.add_row(schedule=dict(times=[f"{h:02}:00" for h in range(8, 18)], lead=60, jitter=0, auto=True))
                     for _ in range(3)]
        for row in self.rows:
            self.engine.action({"action": "run", "id": row})

    def check_posts(self, least, most):
        self.assertEqual(self.provider.clashes, [], "two steps used one account at the same moment")
        self.assertEqual(len(self.provider.posts), 3)
        for key, went in self.provider.posts.items():
            with self.subTest(key):
                times, ids = [at for at, _ in went], [ident for _, ident in went]
                self.assertEqual(len(ids), len(set(ids)), "a clip was posted twice")
                self.assertTrue(least <= len(ids) <= most, len(ids))
                self.assertTrue(all(b - a >= timedelta(minutes=10) for a, b in zip(times, times[1:])), "a burst")
        made = Counter(self.provider.calls)
        self.assertEqual({n for n in made.values()}, {1}, "every search, script, clip and post was done once")

    def test_thirty_jobs_in_a_day(self):
        self.play(24)
        self.check_posts(29, 31)        # the 24-hour window may cut one post at either end
        self.assertEqual(self.provider.incidents, [])

    def test_five_hours_off_brings_no_flood_and_no_repeat(self):
        self.play(6)
        before = {k: list(v) for k, v in self.provider.posts.items()}
        calls = list(self.provider.calls)
        self.engine.close()
        self.now += timedelta(hours=5)
        self.engine = self.open_engine()
        self.watch()
        self.provider.calls = calls
        self.provider.posts.update(before)
        reopened = self.now
        self.play(1)
        page = scheduler.target_key(self.task(self.rows[0])["config"], "fb")
        self.assertIn(page, before)
        self.assertLessEqual(len([at for at, _ in self.provider.posts[page] if at >= reopened]), 6)
        self.play(12)
        self.check_posts(18, 27)
        late = [t for t in self.engine.snapshot()["tasks"] if t["stage"] == "missed"]
        self.assertTrue(late, "work more than two hours late is passed over, not posted")


class PartOfItFailsTests(ScenarioCase):
    def test_what_succeeded_is_never_repeated(self):
        for works, broken in (("fb", "yt"), ("yt", "ph")):
            with self.subTest(works=works, broken=broken):
                self.now += timedelta(hours=1)
                self.provider.errors = {broken: ServiceError("technical", "หน้าเว็บเปลี่ยน", nothing_sent=True)}
                row = self.add_row()
                self.post(row)
                for _ in range(8):
                    self.now += timedelta(minutes=16)
                    self.drain(2)
                task = self.task(row)
                self.assertEqual((task["legs"][works]["state"], task["legs"][broken]["state"], task["stage"]),
                                 ("done", "failed", "partial"))
                self.provider.errors = {}
                self.engine.action({"action": "retryLeg", "taskId": task["id"], "dest": broken})
                self.drain()
                self.assertEqual(self.task(row)["stage"], "done")
                sent = Counter(step for ident, step in self.provider.calls if ident == task["id"])
                self.assertEqual((sent[works], sent["render"], sent["creative"]), (1, 1, 1))

    def gone(self, error, steps, hours):
        """The connection is gone for ``hours``: every step that needs it fails, however the page made it look."""
        there = [False]
        self.engine.online = lambda: there[0]
        self.provider.errors = dict.fromkeys(steps, error)
        self.play(hours, minutes=1)
        self.assertIsNotNone(self.engine.offline)
        self.assertEqual((self.engine.snapshot()["holds"], self.provider.incidents), ({}, []), "nobody is blamed")
        there[0], self.provider.errors = True, {}
        self.play(.2, minutes=1)
        self.assertIsNone(self.engine.offline)

    def test_the_internet_is_gone_while_searching(self):
        for error in (OFFLINE, RuntimeError("net::ERR_INTERNET_DISCONNECTED"), ServiceError("login", "ออกจากระบบ")):
            with self.subTest(str(error)):
                self.now += timedelta(hours=3)
                self.provider.calls.clear()
                self.row_id = self.add_row()
                self.engine.action({"action": "test", "id": self.row_id, "publish": True})
                self.gone(error, ("search",), 1)
                self.assertEqual(self.task()["stage"], "done", "it went on by itself")
                self.assertEqual(self.provider.steps().count("search"), 2, "nothing is tried while the connection is gone")

    def test_the_internet_is_gone_right_after_a_post_was_pressed(self):
        self.only(self.row_id, "fb")
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        self.gone(RuntimeError("the page never answered"), ("fb",), 1)
        looked = [leg for step, leg in self.provider.seen if step == "fb"]
        self.assertEqual(len(looked), 2)
        self.assertTrue(looked[1].get("submitted"), "it may be public: the next try looks before it sends")
        self.assertEqual(self.task()["stage"], "done")

    def test_an_open_question_is_not_closed_by_an_outage(self):
        self.only(self.row_id, "fb")
        self.provider.errors = {"fb": RuntimeError("the page never answered")}
        self.post()
        for _ in range(6):
            self.now += timedelta(minutes=20)
            self.drain(2)
        looks = self.task()["legs"]["fb"]["review"]["looks"]
        self.engine.online = lambda: False
        for _ in range(6):
            self.now += timedelta(hours=3)
            self.drain(2)
        self.assertEqual(self.task()["legs"]["fb"]["state"], "check")
        self.assertLessEqual(self.task()["legs"]["fb"]["review"]["looks"], looks + 1)

    def test_a_sign_in_that_ran_out_stops_only_that_account_and_goes_on_after(self):
        self.provider.errors = {"fb": ServiceError("login", "Facebook ออกจากระบบ", nothing_sent=True)}
        self.post()
        self.assertEqual(self.legs(), dict(fb="hold", yt="done", ph="done"))
        self.play(1)
        self.assertEqual(self.provider.steps().count("fb"), 1, "it waits for the person")
        self.provider.errors = {}
        self.engine.clear_hold("fb1")           # what the sign-in window does when it closes well
        self.drain()
        self.assertEqual(self.task()["stage"], "done")
        self.assertEqual((self.provider.steps().count("yt"), self.provider.steps().count("ph")), (1, 1))

    def test_no_credit_left_waits_without_asking_again(self):
        self.provider.errors = {"render": ServiceError("credit", "โควตา Meta AI หมด", nothing_sent=True)}
        self.post()
        self.play(6)
        self.assertEqual(self.provider.steps().count("render"), 1)
        self.assertEqual(self.engine.snapshot()["holds"], {"ai1": "credit"})


class ConnectionTests(unittest.TestCase):
    def test_one_place_that_answers_is_enough(self):
        with socket.create_server(("127.0.0.1", 0)) as here, patch.object(netcheck, "getproxies", return_value={}):
            port = here.getsockname()[1]
            self.assertTrue(netcheck.online(places=(("127.0.0.1", 1), ("127.0.0.1", port)), timeout=1))
            self.assertFalse(netcheck.online(places=(("127.0.0.1", 1),), timeout=1))

    def test_behind_a_proxy_the_connection_is_never_doubted(self):
        with patch.object(netcheck, "getproxies", return_value={"https": "http://proxy.example:8080"}):
            self.assertTrue(netcheck.online(places=(("127.0.0.1", 1),), timeout=1))


class PowerCutTests(ScenarioCase):
    def test_while_the_clip_is_being_made(self):
        copy = self.cut_during("render")
        self.post()
        self.reopen_from(copy)
        self.drain()
        self.assertEqual(self.provider.steps().count("search") + self.provider.steps().count("creative"), 0, "kept from before")
        self.assertEqual(self.provider.steps().count("render"), 1)
        self.assertEqual(self.task()["stage"], "done")

    def test_after_the_post_was_started(self):
        for dest in DESTS:
            with self.subTest(dest):
                self.now += timedelta(hours=1)
                self.row_id = self.add_row()
                self.only(self.row_id, dest)
                copy = self.cut_during(dest)
                self.post()
                self.reopen_from(copy)
                self.drain(3)
                step, leg = self.provider.seen[0]
                self.assertEqual(step, dest)
                self.assertTrue(leg.get("sent"), "the publisher is told that a send had begun, so it looks before it sends")
                self.assertLessEqual(self.provider.steps().count(dest), 1)


class NotAllowedTests(ScenarioCase):
    def test_a_licence_that_ran_out_stops_everything_and_keeps_the_work(self):
        allowed = [True]
        self.engine.allowed = lambda: allowed[0]
        self.engine.action({"action": "test", "id": self.row_id, "publish": True})
        allowed[0] = False
        self.play(1)
        self.assertEqual(self.provider.calls, [])
        allowed[0] = True
        self.play(.5)
        self.assertEqual(self.task()["stage"], "done")

    def test_a_licence_that_runs_out_between_the_clip_and_the_post(self):
        allowed = [True]
        self.engine.allowed = lambda: allowed[0]
        original = self.provider.perform

        def perform(task, state, step):
            if step == "render":
                allowed[0] = False
            return original(task, state, step)
        self.provider.perform = perform
        self.post()
        self.assertEqual(self.provider.posts, {}, "nothing is posted without the right to use the program")
        self.assertEqual(self.task()["stage"], "publish", "the clip is kept")

    def test_cancelled_before_its_time_nothing_goes_out(self):
        self.run_row()
        self.drain()
        self.engine.action({"action": "cancelTask", "id": self.row_id, "taskId": self.task()["id"]})
        self.play(3)
        self.assertEqual([at for went in self.provider.posts.values() for at, ident in went if ident == self.task()["id"]], [])


if __name__ == "__main__":
    unittest.main()
