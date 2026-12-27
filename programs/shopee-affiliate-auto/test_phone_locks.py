"""The phone locks shared with Triple Bot: names, folders, real OS locks, always let go.
Temp folders only; a second handle in this process stands in for Triple Bot (the OS refuses it the
same way it refuses another process)."""
from pathlib import Path
import tempfile
import unittest

from phones import locks
from phones.locks import PhoneBusy, PhoneLocks

SERIAL = "R5CT10"


class Folders(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def test_file_names_match_triple_bot(self):
        self.assertEqual(locks.RUN_FILE, "phone_jobs.run.lock")
        self.assertEqual(locks.lane_name(SERIAL), "phone_jobs.run.R5CT10.lock")
        self.assertEqual(locks.lane_name("192.168.1.5:5555"), "phone_jobs.run.192.168.1.5~5555.lock")

    def test_installed_dev_and_override_folders(self):
        local = self.base / "Local"
        (local / "TripleBot").mkdir(parents=True)
        repo = self.base / "Triple-Bot"
        (repo / "app" / "triple_bot_app").mkdir(parents=True)
        override = self.base / "tbdata"
        override.mkdir()
        env = dict(LOCALAPPDATA=str(local), TRIPLE_DATA_DIR=str(override), SHOPEE_AUTO_TB_REPO=str(repo))
        self.assertEqual(locks.triple_bot_folders(env, "win32", self.base),
                         [override, local / "TripleBot", repo])
        self.assertEqual(locks.dev_repo(env), repo)

    def test_a_folder_that_does_not_exist_is_neither_used_nor_made(self):
        env = dict(LOCALAPPDATA=str(self.base / "nowhere"), SHOPEE_AUTO_TB_REPO=str(self.base / "no-repo"))
        self.assertEqual(locks.triple_bot_folders(env, "win32", self.base), [])
        self.assertFalse((self.base / "nowhere").exists())

    def test_a_folder_that_is_not_a_triple_bot_checkout_is_not_the_dev_folder(self):
        (self.base / "Triple-Bot").mkdir()
        self.assertIsNone(locks.dev_repo(dict(SHOPEE_AUTO_TB_REPO=str(self.base / "Triple-Bot"))))

    def test_macos_keeps_a_legacy_folder(self):
        (self.base / "TripleBot").mkdir()
        self.assertEqual(locks.installed_folder({}, "darwin", self.base), self.base / "TripleBot")
        (self.base / "TripleBot").rmdir()
        self.assertEqual(locks.installed_folder({}, "darwin", self.base),
                         self.base / "Library" / "Application Support" / "TripleBot")


class Taking(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.tb, self.own = base / "TripleBot", base / "own"
        self.tb.mkdir()
        self.waits = []
        self.locks = PhoneLocks(self.own, folders=[self.tb], sleep=self.waits.append)

    def hold(self, name):
        fd = locks.try_lock(self.tb / name)
        self.assertIsNotNone(fd)
        return fd

    def test_the_lane_is_held_in_every_folder_and_the_gate_only_for_the_claim(self):
        with self.locks.take(SERIAL) as lane:
            self.assertTrue(lane.held)
            for folder in (self.tb, self.own):
                self.assertIsNone(locks.try_lock(folder / locks.lane_name(SERIAL)))
                gate = locks.try_lock(folder / locks.RUN_FILE)
                self.assertIsNotNone(gate, "the gate is let go once the lane is taken")
                locks.unlock(gate)
        self.assertTrue(self.locks.free(SERIAL))

    def test_a_lock_file_left_behind_is_not_a_lock(self):
        (self.tb / locks.lane_name(SERIAL)).write_text("")
        (self.tb / locks.RUN_FILE).write_text("")
        with self.locks.take(SERIAL, wait=0):
            pass

    def test_triple_bot_holding_the_lane_makes_us_wait_then_give_up(self):
        fd = self.hold(locks.lane_name(SERIAL))
        self.addCleanup(locks.unlock, fd)
        clock = iter(range(0, 1000, 3))
        self.locks.clock = lambda: next(clock)
        with self.assertRaises(PhoneBusy) as caught:
            self.locks.take(SERIAL, wait=9)
        self.assertEqual(str(caught.exception), locks.BUSY)
        self.assertEqual(self.waits, [locks.POLL_S] * 2)
        mine = locks.try_lock(self.own / locks.lane_name(SERIAL))
        self.assertIsNotNone(mine, "our own lane was let go after the failed try")
        locks.unlock(mine)

    def test_triple_bot_holding_the_gate_is_waited_for(self):
        fd = self.hold(locks.RUN_FILE)
        with self.assertRaises(PhoneBusy) as caught:
            self.locks.take(SERIAL, wait=0)
        self.assertEqual(str(caught.exception), locks.GATE_SHUT)
        locks.unlock(fd)
        with self.locks.take(SERIAL, wait=0):
            pass

    def test_waiting_ends_when_triple_bot_lets_go(self):
        fd = self.hold(locks.lane_name(SERIAL))
        self.locks.sleep = lambda s: locks.unlock(fd)
        with self.locks.take(SERIAL, wait=60) as lane:
            self.assertTrue(lane.held)

    def test_a_cancelled_wait_stops_at_once(self):
        fd = self.hold(locks.lane_name(SERIAL))
        self.addCleanup(locks.unlock, fd)
        with self.assertRaises(PhoneBusy):
            self.locks.take(SERIAL, wait=600, cancelled=lambda: True)
        self.assertEqual(self.waits, [])

    def test_two_workers_of_this_program_never_share_a_phone(self):
        with self.locks.take(SERIAL):
            with self.assertRaises(PhoneBusy):
                PhoneLocks(self.own, folders=[self.tb]).take(SERIAL, wait=0)

    def test_another_phone_is_free_meanwhile(self):
        with self.locks.take(SERIAL):
            with self.locks.take("c41d0b66", wait=0) as other:
                self.assertTrue(other.held)

    def test_the_lane_is_let_go_when_the_work_inside_fails(self):
        with self.assertRaises(RuntimeError):
            with self.locks.take(SERIAL):
                raise RuntimeError("boom")
        self.assertTrue(self.locks.free(SERIAL))

    def test_release_twice_is_harmless(self):
        lane = self.locks.take(SERIAL)
        lane.release()
        lane.release()
        self.assertFalse(lane.held)
        self.assertTrue(self.locks.free(SERIAL))

    def test_triple_bot_queue_file_is_never_written(self):
        with self.locks.take(SERIAL):
            pass
        names = sorted(p.name for p in self.tb.iterdir())
        self.assertEqual(names, sorted([locks.RUN_FILE, locks.lane_name(SERIAL)]))
        self.assertFalse((self.tb / "phone_jobs.json").exists())

    def test_looking_takes_nothing_and_creates_nothing(self):
        self.assertFalse(self.locks.in_use(SERIAL) or self.locks.gate_held())
        self.assertEqual(list(self.tb.iterdir()), [])
        self.assertFalse(self.own.exists())
        (self.tb / locks.RUN_FILE).write_bytes(b"")
        self.assertFalse(self.locks.gate_held(), "a file left behind is not a lock")

    def test_looking_sees_a_phone_in_use_and_does_not_disturb_its_owner(self):
        fd = self.hold(locks.lane_name(SERIAL))
        self.assertTrue(self.locks.in_use(SERIAL))
        self.assertFalse(self.locks.in_use("c41d0b66") or self.locks.gate_held())
        self.assertIsNone(locks.try_lock(self.tb / locks.lane_name(SERIAL)), "still held after the look")
        locks.unlock(fd)
        self.assertFalse(self.locks.in_use(SERIAL))
        with self.locks.take(SERIAL):
            self.assertTrue(self.locks.in_use(SERIAL), "our own post counts too")

    def test_looking_sees_the_gate(self):
        fd = self.hold(locks.RUN_FILE)
        self.assertTrue(self.locks.gate_held())
        locks.unlock(fd)
        self.assertFalse(self.locks.gate_held())

    def test_a_serial_is_checked(self):
        with self.assertRaises(ValueError):
            self.locks.take("bad;rm -rf", wait=0)


if __name__ == "__main__":
    unittest.main()
