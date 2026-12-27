"""The light background scan: when it looks, how often, when it keeps still, and that it ends. And the page's own check."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from engine import BKK, Engine
import legs
from phones import adb as adb_mod
from phones import care as watch_care, locks, media, selfcheck, watch
from phones.discovery import Scanner
from phones.locks import PhoneLocks
from phones.service import PhoneService
from phones.watch import FAST, LOOK, REST, WAITING_REST, SLOW, need
import start
from test_phone_discovery import FakeCli, phone

NOW = datetime(2026, 12, 26, 9, 0, tzinfo=BKK)
PHONE = dict(id="p1", service="ph", name="มือถือ", serial="AAA1", pages=[])


def job(at=NOW, leg=None, account="p1", **change):
    dest = dict(fb=dict(on=False, account=""), yt=dict(on=False, account=""), ph=dict(on=True, account=account))
    config = dict(dest=dest)
    task = dict(id="a" * 32, kind="row", row="r1", stage="ready", at=at.isoformat(), config=config, test=False,
                intent="publish", go=False, legs=legs.new_legs(config, (NOW + timedelta(hours=2)).timestamp()))
    task["legs"]["ph"].update(leg or {})
    return {**task, **change}


def state(*tasks, accounts=(PHONE,), active=True):
    return dict(accounts=list(accounts), rows=[dict(id="r1", active=active)], tasks=list(tasks))


class Cli(FakeCli):
    """Also knows the daily look for clips left behind: there are none."""

    def __call__(self, argv, **kwargs):
        if argv[-1] == media.FIND_OLD:
            self.calls.append(argv)
            return self.done()
        return super().__call__(argv, **kwargs)


class NeedTests(unittest.TestCase):
    def test_no_saved_phone_means_nothing_to_look_for(self):
        self.assertEqual(need(state(job(), accounts=()), NOW), "")
        self.assertEqual(need(state(accounts=[dict(PHONE, serial="")]), NOW), "")

    def test_a_post_that_is_due_or_soon_or_waiting_is_looked_for_often(self):
        for task in (job(), job(NOW + timedelta(minutes=9)), job(leg=dict(phoneWait="รอมือถือ")),
                     job(leg=dict(state="hold", holdKind="phone")), job(NOW + timedelta(hours=1), go=True)):
            self.assertEqual(need(state(task), NOW), "fast")

    def test_everything_else_is_slow(self):
        late = dict(deadline=(NOW - timedelta(minutes=1)).timestamp())
        for task in (job(NOW + timedelta(hours=1)), job(leg=dict(state="done")), job(leg=dict(state="check")),
                     job(leg=dict(state="hold", holdKind="late")), job(stage="done"), job(paused=True),
                     job(account="another"), job(leg=late)):
            self.assertEqual(need(state(task), NOW), "slow", task)
        self.assertEqual(need(state(), NOW), "slow")
        self.assertEqual(need(state(job(), active=False), NOW), "slow", "its set is switched off")


class WatchCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.tb = Path(temp.name) / "data", Path(temp.name) / "TripleBot"
        self.tb.mkdir()
        self.cli, self.now, self.mono = Cli(AAA1=phone()), NOW, 1000.0
        self.engine = Engine(self.root, None, clock=lambda: self.now)
        self.addCleanup(self.engine.close)
        self.engine.provider = Mock()
        self.engine.provider.capabilities = lambda: {"phoneScan": dict(on=True)}
        self.locks = PhoneLocks(self.root / "phone-locks", folders=[self.tb])
        self.service = PhoneService(self.engine, Scanner(adb_mod.Adb(exe="adb.exe", runner=self.cli), usb_lister=list),
                                    self.locks, clock=lambda: self.mono)
        self.addCleanup(self.service.close)
        self.watch = watch.Watch(self.service, clock=lambda: self.mono)

    def save(self, *tasks, accounts=(PHONE,)):
        self.engine.action({"action": "add"})
        with self.engine.lock:
            found = self.engine.get("state")
            found.update(accounts=[*found["accounts"], *accounts], tasks=list(tasks),
                         rows=[dict(found["rows"][0], id="r1", active=True)])
            self.engine.commit(found)

    def scans(self):
        return sum(c == "devices -l" for c in self.cli.sent())

    def times(self, seconds):
        """The seconds at which it scanned, over ``seconds`` of its own rhythm."""
        found, start = [], self.mono
        while self.mono - start < seconds:
            before = self.scans()
            rest = self.watch.step()
            if self.scans() > before:
                found.append(int(self.mono - start))
            self.assertGreater(rest, 0)
            self.mono += rest
        return found


class RhythmTests(WatchCase):
    def test_nothing_is_run_with_no_phone_saved(self):
        self.assertEqual(self.times(600), [])
        self.assertEqual(self.cli.calls, [])

    def test_slow_with_nothing_due_and_fast_with_a_post_waiting(self):
        self.save()
        self.assertEqual(self.times(300), [0, SLOW, 2 * SLOW])
        self.save(job(), accounts=())
        self.mono += SLOW
        found = self.times(90)
        gaps = {b - a for a, b in zip(found, found[1:])}
        self.assertEqual(gaps, {FAST})
        self.assertTrue(15 <= FAST <= 20)

    def test_a_scan_by_the_open_page_counts(self):
        self.save(job())
        self.watch.step()
        self.mono += FAST - 5
        self.service.scan_now()
        self.mono += 6
        before = self.scans()
        self.watch.step()
        self.assertEqual(self.scans(), before)

    def test_it_backs_off_while_adb_fails_and_is_quick_again_after(self):
        self.save()
        self.cli.devices_timeout = True
        found = self.times(3000)
        gaps = [b - a for a, b in zip(found, found[1:])]
        self.assertEqual(gaps[:2], [240, 480])
        self.assertEqual(set(gaps[2:]), {REST})
        self.save(job(), accounts=())
        self.mono += REST
        found = self.times(600)
        self.assertEqual({b - a for a, b in zip(found, found[1:])}, {WAITING_REST}, "a waiting post is not kept waiting long")
        self.cli.devices_timeout = False
        self.mono += WAITING_REST
        self.watch.step()
        self.assertTrue(self.service.live["ok"])
        found = self.times(60)
        self.assertEqual((self.watch.fails, found[1] - found[0]), (0, FAST))

    def test_it_keeps_still_while_triple_bot_keeps_every_phone_still(self):
        self.save(job())
        fd = locks.try_lock(self.tb / locks.RUN_FILE)
        self.assertEqual(self.times(100), [])
        locks.unlock(fd)
        self.assertEqual(self.times(5), [0])

    def test_an_open_page_does_not_keep_a_phone_from_being_put_right(self):
        self.save(job())
        looked = []
        self.service.look_after = lambda: looked.append(self.mono)
        for _ in range(6):                  # the page scans every 5 seconds, so the watch never has to
            self.service.scan_now()
            self.watch.step()
            self.mono += 5
        self.assertEqual((self.scans(), len(looked)), (6, 6))

    def test_a_page_scan_asks_nothing_while_triple_bot_keeps_every_phone_still(self):
        self.save(job())
        self.service.scan_now()
        first = self.service.live
        fd = locks.try_lock(self.tb / locks.RUN_FILE)
        self.cli.calls.clear()
        self.assertIs(self.service.scan_now(), first)
        self.assertEqual(self.cli.calls, [])
        locks.unlock(fd)
        self.service.scan_now()
        self.assertIsNot(self.service.live, first)

    def test_leftovers_are_tried_again_soon_after_a_phone_comes_back_and_seldom_otherwise(self):
        self.save(job())
        tries = []
        with patch.object(watch_care, "look_after", side_effect=lambda *a: tries.append(self.mono) or answers.pop(0)):
            answers = [None, [], [], []]
            self.service.scan_now()
            self.service.look_after()           # taken by a post just then: not counted as a try
            self.service.look_after()
            self.service.look_after()
            self.assertEqual(len(tries), 2)
            gone = self.cli.phones.pop("AAA1")
            self.service.scan_now()
            self.service.look_after()
            self.cli.phones["AAA1"] = gone
            self.service.scan_now()
            self.service.look_after()
            self.assertEqual(len(tries), 3)

    def test_it_keeps_still_when_the_program_may_not_work(self):
        self.save(job())
        for off in (lambda: setattr(self.engine, "paused", True),
                    lambda: setattr(self.engine, "allowed", lambda: False),
                    lambda: setattr(self.engine.provider, "capabilities", lambda: {"phoneScan": dict(on=False)})):
            with self.subTest(off):
                saved = self.engine.paused, self.engine.allowed, self.engine.provider.capabilities
                off()
                self.assertEqual(self.times(100), [])
                self.engine.paused, self.engine.allowed, self.engine.provider.capabilities = saved
        self.assertEqual(self.cli.calls, [])


class ThreadTests(WatchCase):
    def test_it_starts_once_and_ends_with_the_service(self):
        self.save(job())
        self.service.start_watch()
        first = self.service.watch
        self.service.start_watch()
        self.assertIs(self.service.watch, first)
        deadline = time.monotonic() + 10
        while not self.service.live and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertTrue(self.service.live["ok"])
        self.service.close()
        self.assertFalse(first.thread.is_alive())
        self.cli.calls.clear()
        self.service.scan_now()
        self.assertEqual(self.cli.calls, [], "nothing is asked after the close")

    def test_the_program_starts_it_but_a_window_without_workers_does_not(self):
        for ui_only in (False, True):
            server = Mock(ui_only=ui_only)
            server.engine.provider = Mock(spec=["MODE"], MODE="production")
            server.engine.closed.is_set.return_value = True         # its other threads end at once
            with patch.object(start.updater, "updates_enabled", return_value=False):
                start.start_workers(server)
            self.assertEqual(server.phones.start_watch.called, not ui_only)

    def test_one_bad_round_does_not_end_it(self):
        again = threading.Event()

        def step():
            if self.watch.fails:
                again.set()
                return LOOK
            raise RuntimeError("boom")
        self.watch.step, self.watch._pause = step, lambda every: .01
        self.watch.start()
        self.assertTrue(again.wait(10))
        self.watch.stop()
        self.assertFalse(self.watch.thread.is_alive())

    def test_a_close_during_a_scan_saves_nothing_afterwards(self):
        self.save(job())
        self.cli.gate = threading.Event()
        thread = threading.Thread(target=self.service.scan_now)
        thread.start()
        before = json.dumps(self.engine.snapshot()["accounts"])
        self.service.close()
        self.cli.gate.set()
        thread.join(10)
        self.assertEqual(json.dumps(self.engine.snapshot()["accounts"]), before)


class SelfCheckTests(unittest.TestCase):
    def status(self, live, helper=True):
        lines = selfcheck.lines(live, helper)
        for item in lines:
            self.assertTrue(item["label"] and item["text"])
            self.assertTrue(item["fix"] or item["status"] not in ("fail", "warn"), item)
        return {item["key"]: item["status"] for item in lines}

    @staticmethod
    def live(*states, ok=True, code="ok"):
        return dict(ok=ok, code=code, reason="เหตุ", fix="ทำแบบนี้", devices=[dict(state=s) for s in states])

    def test_each_line(self):
        def lines(adb, server, phones, helper="pass"):
            return dict(adb=adb, server=server, phones=phones, helper=helper)
        self.assertEqual(self.status(None), lines("unknown", "unknown", "unknown"))
        self.assertEqual(self.status(self.live(ok=False, code="adb_missing")), lines("fail", "unknown", "unknown"))
        self.assertEqual(self.status(self.live(ok=False, code="timeout")), lines("pass", "fail", "unknown"))
        self.assertEqual(self.status(self.live()), lines("pass", "pass", "warn"))
        self.assertEqual(self.status(self.live("ready", "locked")), lines("pass", "pass", "warn"))
        self.assertEqual(self.status(self.live("ready"), helper=False), lines("pass", "pass", "pass", "warn"))


if __name__ == "__main__":
    unittest.main()
