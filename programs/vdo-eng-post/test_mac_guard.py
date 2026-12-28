"""The Mac's single-copy guard, on real processes: psutil answers the same way here as on a Mac."""
import os
import socket
import subprocess
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

import launch_guard

try:
    import psutil
    import mac_guard
except ImportError:  # psutil is a Mac-only package of the app
    psutil = mac_guard = None

SERVER = '''
import http.server, subprocess, sys
port = int(open("port.txt").read())
if "--child" in open("mode.txt").read():
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
if "--tracker" in open("mode.txt").read():
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60) # from multiprocessing.resource_tracker import main"])
http.server.HTTPServer(("127.0.0.1", port), http.server.SimpleHTTPRequestHandler).serve_forever()
'''


def on_mac():
    return patch.object(sys, "platform", "darwin")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@skipUnless(psutil, "psutil is installed on Macs only")
class RealProcesses(TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True))) / "Application Support - test"
        self.dir.mkdir()
        self.port = free_port()
        self.enterContext(patch.object(launch_guard, "PORT", self.port))
        name = psutil.Process.name  # these run on a PC too, where the name ends in .exe
        self.enterContext(patch.object(psutil.Process, "name", lambda process: name(process).removesuffix(".exe")))

    def serve(self, script="start.py", *args, mode=""):
        (self.dir / script).write_text(SERVER)
        (self.dir / "port.txt").write_text(str(self.port))
        (self.dir / "mode.txt").write_text(mode)
        process = subprocess.Popen([sys.executable, "-X", "utf8", str(self.dir / script), *args], cwd=self.dir,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.end, process)
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    return process
            time.sleep(0.1)
        self.fail("the test server did not start")

    def end(self, process):
        try:
            family = psutil.Process(process.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            family = []
        for member in (*family, process):
            try:
                member.kill()
            except (psutil.NoSuchProcess, OSError):
                pass
        process.wait(10)

    def test_a_free_port_has_no_owner(self):
        with on_mac():
            self.assertIsNone(launch_guard.listener())

    def test_our_server_is_recognised_from_a_folder_with_spaces_and_stopped(self):
        self.serve("start.py", "--require-current", "--open")
        with on_mac():
            owner = launch_guard.listener()
            self.assertTrue(launch_guard.trusted_process(owner))
            self.assertEqual(owner, launch_guard.listener())
            launch_guard.stop_verified(owner)
            self.assertIsNone(launch_guard.listener())
        self.assertFalse(psutil.pid_exists(owner["pid"]))

    def test_another_program_on_the_port_is_not_ours(self):
        self.serve("other.py")
        with on_mac():
            self.assertFalse(launch_guard.trusted_process(launch_guard.listener()))

    def test_a_process_that_is_not_the_one_checked_is_left_running(self):
        self.serve()
        with on_mac():
            owner = launch_guard.listener()
            for change in ({"created": owner["created"] - 1}, {"pid": os.getpid()}, {"args": ["python", "x.py"]}):
                with self.subTest(change=change), self.assertRaises(RuntimeError):
                    launch_guard.stop_verified({**owner, **change})
            self.assertTrue(psutil.pid_exists(owner["pid"]))

    def test_a_server_with_work_in_progress_is_left_running(self):
        self.serve(mode="--child")
        with on_mac():
            for _ in range(50):
                owner = launch_guard.listener()
                if owner["children"]:
                    break
                time.sleep(0.1)
            self.assertGreaterEqual(owner["children"], 1)
            with self.assertRaises(RuntimeError):
                launch_guard.stop_verified(owner)
            self.assertTrue(psutil.pid_exists(owner["pid"]))

    def test_pythons_own_helper_is_not_work(self):
        self.serve(mode="--tracker")
        time.sleep(1)
        with on_mac():
            owner = launch_guard.listener()
            self.assertTrue(psutil.Process(owner["pid"]).children())
            self.assertEqual(owner["children"], 0)

    def test_a_port_held_by_someone_we_cannot_see_stops_the_start(self):
        self.serve()
        with on_mac(), patch.object(mac_guard, "_listens", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "8863|พอร์ต"):
                launch_guard.listener()

    def test_a_server_that_ended_at_once_is_noticed(self):
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait(20)
        self.assertTrue(mac_guard.ended(gone.pid))
        self.assertFalse(mac_guard.ended(self.serve().pid))


@skipUnless(psutil, "psutil is installed on Macs only")
class Stopping(TestCase):
    """What a PC cannot show with a real program: there, asking one to close already ends it."""
    OURS = dict(pid=900, parent=1, name="python3.13", args=["python", "start.py"], created=5.0, children=0)

    def stop(self, **answers):
        process = MagicMock(**{"create_time.return_value": 5.0, **{k.replace("__", "."): v for k, v in answers.items()}})
        with patch.object(mac_guard, "listener", return_value=self.OURS), patch.object(psutil, "Process", return_value=process):
            try:
                mac_guard.stop(self.OURS, 8863)
            finally:
                self.calls = [call[0] for call in process.method_calls]

    def test_a_server_that_does_not_close_in_time_is_ended(self):
        self.stop(wait__side_effect=[psutil.TimeoutExpired(15), 0])
        self.assertEqual(self.calls, ["create_time", "terminate", "wait", "kill", "wait"])

    def test_a_number_that_now_belongs_to_another_program_is_left_alone(self):
        with self.assertRaisesRegex(RuntimeError, "เปลี่ยน"):
            self.stop(create_time__return_value=6.0)
        self.assertEqual(self.calls, ["create_time"])

    def test_a_server_that_ended_by_itself_is_fine(self):
        self.stop(terminate__side_effect=psutil.NoSuchProcess(900))
        self.assertNotIn("kill", self.calls)

    def test_a_server_we_may_not_stop_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, "ยังไม่ปิด"):
            self.stop(terminate__side_effect=psutil.AccessDenied(900))

    def test_other_users_programs_are_passed_over(self):
        hidden = MagicMock(**{"net_connections.side_effect": psutil.AccessDenied(1)})
        self.assertFalse(mac_guard._listens(hidden, 8863))

    def test_a_server_that_closes_while_we_look_leaves_the_port_free(self):
        with patch.object(mac_guard, "_answers", side_effect=[True, False]), \
                patch.object(psutil, "process_iter", return_value=[]):
            self.assertIsNone(mac_guard.listener(8863))

    def test_a_server_that_ends_while_we_ask_about_it_is_an_error_not_a_guess(self):
        gone = MagicMock(**{"ppid.side_effect": psutil.NoSuchProcess(900)})
        with patch.object(mac_guard, "_answers", return_value=True), patch.object(mac_guard, "_listens", return_value=True), \
                patch.object(psutil, "process_iter", return_value=[gone]):
            with self.assertRaises(RuntimeError):
                mac_guard.listener(8863)


class Recognising(TestCase):
    """Same rules as Windows; the arguments come whole, so a script name inside -c text never counts."""

    def trusted(self, *args, name="python3.13"):
        with on_mac():
            return launch_guard.trusted_process(dict(name=name, args=list(args)))

    def test_the_app_under_any_python_name(self):
        for name in ("python3.13", "python3", "python", "Python"):
            self.assertTrue(self.trusted("/a b/.venv/bin/python", "-X", "utf8", "/a b/start.py", "--open", name=name))

    def test_everything_else(self):
        for args in (["python", "other.py"], ["python", "start.py", "--guide"], ["python", "-c", "start.py"],
                     ["python", "-c", "print(1) start.py --open"], ["python", "-m", "http.server", "start.py"],
                     ["python"], []):
            with self.subTest(args=args):
                self.assertFalse(self.trusted(*args))
        for name in ("node", "pythonista", "bash"):
            self.assertFalse(self.trusted("x", "start.py", name=name))


class Starting(TestCase):
    def setUp(self):
        self.enterContext(on_mac())
        self.enterContext(patch.object(launch_guard, "launch_lock", return_value=nullcontext()))
        self.enterContext(patch.object(launch_guard, "prepare", return_value=False))
        self.enterContext(patch.object(launch_guard.Path, "write_bytes"))
        self.enterContext(patch.object(launch_guard.Path, "mkdir"))
        self.enterContext(patch.object(launch_guard.time, "sleep"))
        self.start = self.enterContext(patch.object(launch_guard.outside_job, "start", return_value=900))

    def test_the_server_runs_on_its_own_and_the_opener_returns(self):
        ours = dict(pid=900, parent=1, name="python3.13", args=["python", "-X", "utf8", "start.py"], children=0)
        with patch.object(launch_guard, "listener", side_effect=[None, ours]), \
                patch.dict(sys.modules, mac_guard=SimpleNamespace(ended=lambda pid: False)), \
                patch.object(launch_guard.subprocess, "Popen", side_effect=AssertionError("not as our child")):
            self.assertEqual(launch_guard.main(open_browser=False), 0)
        self.assertIn("--require-current", self.start.call_args.args[0])

    def test_a_server_that_dies_is_reported_without_a_long_wait(self):
        asked = MagicMock(return_value=None)
        with patch.object(launch_guard, "listener", asked), \
                patch.dict(sys.modules, mac_guard=SimpleNamespace(ended=lambda pid: True)), \
                patch("sys.stderr") as said:
            self.assertEqual(launch_guard.main(), 1)
        self.assertLessEqual(asked.call_count, 2)
        self.assertIn("server.log", "".join(str(c.args[0]) for c in said.write.call_args_list))


class LaunchLock(TestCase):
    def test_the_second_opener_waits_its_turn(self):
        taken = []

        def flock(handle, how):
            if taken:
                raise BlockingIOError("busy")
            taken.append(how)
        fake = SimpleNamespace(flock=flock, LOCK_EX=2, LOCK_NB=4)
        with on_mac(), patch.dict(sys.modules, fcntl=fake), launch_guard.launch_lock():
            self.assertEqual(taken, [6])
            with self.assertRaisesRegex(RuntimeError, "กำลังเปิดโปรแกรม"), launch_guard.launch_lock():
                self.fail("two openers at once")
