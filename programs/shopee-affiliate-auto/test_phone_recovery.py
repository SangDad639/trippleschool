"""A phone that leaves and comes back, with the real queue, the real phone service and only adb faked.

Time is played, not waited: ``play`` moves the queue's clock and the background scan's clock together, five
seconds a round, the way the two threads run in the program.
"""
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import capabilities
from engine import BKK, Engine
import legs
from phones import adb as adb_mod
from phones import locks, media
from phones.discovery import Scanner
from phones.locks import PhoneLocks
from phones.publish import Publisher, Timings
from phones.service import PhoneService
from phones.watch import Watch
from providers import Provider
from test_phone_discovery import FORBIDDEN
from test_phone_publish import FakeShopee, node, task as phone_task

A, B = "AAA1", "BBB2"
FIRST, SECOND = "a" * 32, "b" * 32


class Phone(FakeShopee):
    """``blip``: fn(command). One command answered "device offline", and the phone is back for the next one."""
    blip = None

    def answer(self, argv):
        if self.blip and self.blip(" ".join(argv[6:])):
            self.blip = None
            return self.done(err="error: device offline", rc=1)
        return super().answer(argv)


class Farm:
    """One adb with several phones."""

    def __init__(self, *phones):
        self.phones = {p.serial: p for p in phones}
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(" ".join(argv[3:]))
        if argv[3] == "-s":
            return self.phones[argv[4]](argv, **kwargs)
        lines = [p.listed() for p in self.phones.values()] if argv[3] == "devices" else []
        return FakeShopee.done("List of devices attached\n" + "\n".join(filter(None, lines)) + "\n")


class PhoneProvider(Provider):
    def capabilities(self):
        return capabilities.simulation()

    def incident(self, task, kind):
        raise AssertionError(f"a phone that is away is not a fault: {kind}")


class Counted(Publisher):
    """Remembers how many runs drove each phone at the same moment."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.now, self.peak, self.guard = Counter(), Counter(), threading.Lock()

    def _drive(self, job, journal, still_wanted):
        with self.guard:
            self.now[job.serial] += 1
            self.peak[job.serial] = max(self.peak[job.serial], self.now[job.serial])
        try:
            return super()._drive(job, journal, still_wanted)
        finally:
            with self.guard:
                self.now[job.serial] -= 1


class RecoveryCase(unittest.TestCase):
    phones = (A,)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.tb = Path(temp.name) / "data", Path(temp.name) / "TripleBot"
        self.tb.mkdir()
        self.now, self.mono = datetime(2026, 12, 26, 9, 0, tzinfo=BKK), 1000.0
        self.farm = Farm(*(Phone(serial=s) for s in self.phones))
        self.phone = self.farm.phones[self.phones[0]]
        self.open()
        self.addCleanup(self.shut)
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"] += [dict(id=s, service="ph", name="มือถือ " + s, serial=s, pages=[]) for s in self.phones]
            self.engine.commit(state)

    def open(self):
        self.engine = Engine(self.root, None, clock=lambda: self.now)
        self.engine.provider = provider = PhoneProvider(self.engine)
        adb = adb_mod.Adb(exe="adb.exe", runner=self.farm)
        self.locks = PhoneLocks(self.root / "phone-locks", folders=[self.tb], sleep=lambda s: None)
        self.service = self.engine.phones = PhoneService(self.engine, Scanner(adb, usb_lister=lambda: []), self.locks,
                                                         clock=lambda: self.mono)
        self.publisher = provider.phone_publisher = Counted(adb, self.root, locks=self.locks, sleep=lambda s: None,
                                                            timings=Timings(lane_wait=0), wall=lambda: self.now.timestamp())
        self.watch, self.next_look = Watch(self.service, clock=lambda: self.mono), self.mono

    def shut(self):
        if not self.engine.closed.is_set():
            self.service.close()
            self.engine.close()
        for phone in self.farm.phones.values():
            self.assertEqual(phone.errors, [], "the fake was asked something it does not know")

    def restart(self):
        self.shut()
        self.open()

    def queue(self, task_id=FIRST, account=A, intent="draft", **change):
        folder = self.root / "tasks" / task_id
        folder.mkdir(parents=True)
        (folder / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
        dest = dict(fb=dict(on=False, account=""), yt=dict(on=False, account=""), ph=dict(on=True, account=account))
        config = dict(id="", name="", sp="", ai="", dest=dest, schedule=dict(times=[], lead=0, jitter=0), length="auto",
                      designs=[], styles=[], custom="", productRules=None, active=False)
        task = phone_task(intent)
        task.update(id=task_id, key="manual:" + task_id, kind="manual", row="", name="คลิป", at=self.now.isoformat(),
                    start=self.now.isoformat(), slot=None, go=True, test=False, publish=False, config=config, attempts=0,
                    retryAt=0, running=False, design=None, style=None, events=[],
                    legs=legs.new_legs(config, (self.now + legs.LATE_MAX).timestamp()))
        task.update(change)
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"].append(task)
            self.engine.commit(state)

    def round(self):
        self.engine.tick()
        deadline = time.monotonic() + 20
        while (self.engine.busy or self.engine.jobs) and time.monotonic() < deadline:
            time.sleep(.002)
        self.assertEqual(self.engine.jobs, 0, "a step hangs")

    def play(self, seconds, until=lambda: False):
        """Seconds that passed before ``until`` came true (all of them when it never did)."""
        for passed in range(0, seconds, 5):
            if until():
                return passed
            if self.mono >= self.next_look:
                self.next_look = self.mono + self.watch.step()
            self.round()
            self.now, self.mono = self.now + timedelta(seconds=5), self.mono + 5
        return seconds

    def task(self, task_id=FIRST):
        return next(t for t in self.engine.snapshot()["tasks"] if t["id"] == task_id)

    def leg(self, task_id=FIRST):
        return self.task(task_id)["legs"]["ph"]

    def sent(self):
        return {s: p.sent for s, p in self.farm.phones.items() if p.sent}

    def assert_goes_on(self, within=30):
        took = self.play(300, until=self.sent)
        self.assertEqual(self.sent(), {A: ["draft"]})
        self.assertLessEqual(took, within, "it goes on by itself, soon")
        self.assertEqual(self.task()["stage"], "drafted")
        self.play(300)
        self.assertEqual(self.sent(), {A: ["draft"]}, "and only once")


class ComingBackTests(RecoveryCase):
    def test_unplugged_at_post_time_goes_on_after_it_is_plugged_back_with_no_page_open(self):
        self.phone.plugged = False
        self.queue()
        self.play(120)
        self.assertEqual(self.sent(), {})
        self.assertIn("รอมือถือ", self.leg()["phoneWait"])
        self.assertEqual(self.leg()["attempts"], 0, "waiting is not a failed try")
        self.phone.plugged = True
        self.assert_goes_on()

    def test_locked_or_asleep_at_post_time_goes_on_after_a_person_unlocks_it(self):
        for state in ("locked", "asleep"):
            with self.subTest(state):
                self.phone.p[state] = True
                self.queue(FIRST if state == "locked" else SECOND)
                self.play(60)
                self.assertEqual(self.sent(), {} if state == "locked" else {A: ["draft"]})
                self.phone.p[state] = False
                self.assertLessEqual(self.play(300, until=lambda s=state: len(self.phone.sent) > (s != "locked")), 30)

    def test_unplugged_in_the_middle_goes_on_later_and_leaves_nothing_behind(self):
        self.phone.settings["window_animation_scale"] = "0.5"
        self.queue()
        self.phone.unplug_when = lambda c: c.startswith("input text ")
        self.play(20)
        self.assertFalse(self.phone.plugged)
        self.assertEqual(self.phone.settings["window_animation_scale"], "0", "the phone left before it was put back")
        self.play(60)
        self.assertEqual(self.sent(), {})
        self.phone.plugged, self.phone.unplug_when = True, None
        self.assert_goes_on()
        self.assertEqual(self.phone.settings["window_animation_scale"], "0.5", "the person's own value, not the run's")
        self.assertEqual(self.phone.settings["stay_on_while_plugged_in"], "0")

    def test_a_cable_that_slips_for_a_moment_is_not_a_dead_end(self):
        self.play(5)
        self.queue()
        self.phone.blip = lambda c: c.startswith("input text ")        # back again before any scan could notice
        self.round()
        self.assertEqual(self.leg()["state"], "hold")
        self.assert_goes_on()

    def test_a_scan_that_finds_it_back_before_the_queue_looked_changes_nothing(self):
        self.play(5)
        self.queue()
        self.phone.blip = lambda c: c.startswith("input text ")
        self.round()
        self.service.scan_now()         # the open page: the phone is there again already
        self.assert_goes_on()

    def test_waiting_across_a_restart(self):
        self.phone.plugged = False
        self.queue()
        self.play(30)
        self.restart()
        self.assertTrue(self.leg().get("phoneWait"))
        self.phone.plugged = True
        self.assert_goes_on()

    def test_adb_that_was_missing_is_only_a_wait(self):
        gone = adb_mod.AdbMissing()
        self.queue()
        with patch.object(adb_mod.Adb, "binary", side_effect=gone):
            self.play(120)
        self.assertEqual((self.leg()["state"], self.leg()["attempts"]), ("hold", 0))
        self.assertEqual(self.sent(), {})
        self.assert_goes_on(within=60)

    def test_work_that_needs_a_person_is_not_started_again_by_a_scan(self):
        self.phone.p["shopee"] = False
        self.queue()
        self.play(20)
        self.assertEqual((self.leg()["state"], self.leg()["holdKind"]), ("hold", "phone"))
        self.assertIn("ไม่พบแอป Shopee", self.leg()["note"])
        self.phone.p["shopee"] = True
        self.play(300)
        self.assertEqual(self.sent(), {}, "a person looks at it first")
        self.assertEqual(self.service.public(self.engine.snapshot())["devices"][0]["waiting"], 1)

    def test_the_cable_pulled_after_the_press_never_sends_again(self):
        self.queue()
        self.phone.unplug_when = lambda c: bool(self.phone.sent)
        self.play(30)
        self.phone.plugged, self.phone.unplug_when = True, None
        self.play(600)
        self.assertEqual(self.sent(), {A: ["draft"]})
        self.assertEqual(self.leg()["state"], "check", "a person says what became of it")

    def test_a_person_settles_an_unclear_send(self):
        for task_id, answer, sent, state in ((FIRST, "legPosted", 1, "done"), (SECOND, "legNoPost", 3, "done")):
            with self.subTest(answer):
                self.queue(task_id, intent="publish")
                self.phone.stay_after_send = True
                self.play(30)
                self.assertEqual(self.leg(task_id)["state"], "check")
                self.play(300)
                self.phone.stay_after_send = False
                self.engine.action({"action": answer, "taskId": task_id, "dest": "ph"})
                self.play(300)
                self.assertEqual((len(self.phone.sent), self.leg(task_id)["state"]), (sent, state))
        self.assertEqual(self.leg(FIRST)["receipt"]["confirmedBy"], "person")
        self.assertNotIn("confirmedBy", self.leg(SECOND)["receipt"], "the second send was seen by the program")

    def test_a_draft_a_person_confirms_never_counts_as_a_post(self):
        self.queue()
        self.phone.stay_after_send = True
        self.play(30)
        self.assertEqual(self.leg()["state"], "check")
        self.engine.action({"action": "legPosted", "taskId": FIRST, "dest": "ph"})
        leg = self.leg()
        self.assertEqual((leg["state"], self.task()["stage"], leg["confirmedBy"]), ("draft", "drafted", "person"))
        self.assertNotIn("receipt", leg)
        self.play(300)
        self.assertEqual(self.sent(), {A: ["draft"]}, "nothing is sent again")

    def test_a_signed_out_shopee_app_is_said_on_the_card_until_a_post_works(self):
        shown = self.phone.nodes
        self.phone.nodes = lambda: ([(node("ป้อนรหัสผ่าน", box=(0, 0, 9, 9)), None)] if self.phone.screen == "gallery"
                                    else shown())
        self.queue()
        self.play(20)
        self.assertEqual(self.sent(), {})
        self.assertIn("ยังไม่ได้ล็อกอิน", self.leg()["note"])
        self.assertEqual(self.login()["status"], "warn")
        self.assertIn("ล็อกอินบัญชีที่จะโพสต์", self.login()["fix"])
        self.phone.nodes = shown
        self.engine.action({"action": "retryLeg", "taskId": FIRST, "dest": "ph"})
        self.play(20)
        self.assertEqual(self.sent(), {A: ["draft"]})
        self.assertEqual(self.login()["status"], "pass")
        self.assertIn("อ่านชื่อบัญชีไม่ได้", self.login()["text"])

    def login(self):
        row = self.service.public(self.engine.snapshot())["devices"][0]
        return next(c for c in row["checks"] if c["key"] == "shopeeLogin")


class SharedPhoneTests(RecoveryCase):
    def test_triple_bot_has_the_phone(self):
        fd = locks.try_lock(self.tb / locks.lane_name(A))
        self.queue()
        self.play(240)
        self.assertEqual(self.phone.calls, [], "not one command to a phone Triple Bot is driving")
        self.assertEqual((self.leg()["state"], self.leg()["attempts"]), ("retry", 0))
        row = self.service.public(self.engine.snapshot())["devices"][0]
        self.assertEqual((row["state"], row["inUse"]), ("ready", True))
        locks.unlock(fd)
        self.assert_goes_on(within=125)

    def test_two_jobs_for_one_phone_never_overlap(self):
        self.queue(FIRST)
        self.queue(SECOND)
        self.play(120)
        self.assertEqual(self.sent(), {A: ["draft", "draft"]})
        self.assertEqual(self.publisher.peak, {A: 1})
        self.assertEqual({self.task(t)["stage"] for t in (FIRST, SECOND)}, {"drafted"})


class TwoPhoneTests(RecoveryCase):
    phones = (A, B)

    def test_two_phones_work_at_the_same_time(self):
        self.publisher.timings, self.locks.sleep = Timings(lane_wait=60), lambda s: time.sleep(.01)
        together = threading.Barrier(2, timeout=10)
        for phone in self.farm.phones.values():
            phone.on_push = together.wait           # each waits, half way, for the other to be half way too
        self.queue(FIRST, A)
        self.queue(SECOND, B)
        self.play(5)
        self.assertEqual(self.sent(), {A: ["draft"], B: ["draft"]})
        self.assertFalse(together.broken)

    def test_one_phone_away_holds_only_its_own_work(self):
        self.phone.plugged = False
        self.queue(FIRST, A)
        self.queue(SECOND, B)
        self.play(60)
        self.assertEqual(self.sent(), {B: ["draft"]})
        self.assertTrue(self.leg(FIRST).get("phoneWait"), "never moved to the other phone of the same model")
        rows = {r["name"]: r for r in self.service.public(self.engine.snapshot())["devices"]}
        self.assertEqual((rows["มือถือ " + A]["waiting"], rows["มือถือ " + B]["waiting"]), (1, 0))
        self.phone.plugged = True
        self.assertLessEqual(self.play(300, until=lambda: A in self.sent()), 30)


class BackgroundTests(RecoveryCase):
    def test_the_background_scan_only_looks(self):
        self.queue()
        self.phone.p["locked"] = True
        self.play(600)
        said = " | ".join(self.farm.calls)
        for word in FORBIDDEN:
            self.assertNotIn(word, said)
        self.assertEqual(self.farm.calls.count("start-server"), 1)
        self.assertEqual(sum("KEYCODE_UNKNOWN" in c for c in self.farm.calls), 1, "the tap test is not repeated")

    def test_our_clip_is_taken_off_the_phone_half_an_hour_after_the_post(self):
        self.queue(intent="publish")
        self.play(20)
        self.assertEqual(self.sent(), {A: ["post"]})
        self.assertIn(media.clip_name(FIRST), self.phone.files(), "the app may still be uploading from it")
        self.play(25 * 60)
        self.assertIn(media.clip_name(FIRST), self.phone.files())
        self.play(20 * 60)
        self.assertNotIn(media.clip_name(FIRST), self.phone.files())
        self.assertIn("VID_old.mp4", self.phone.files(), "a person's own video stays")


if __name__ == "__main__":
    unittest.main()
