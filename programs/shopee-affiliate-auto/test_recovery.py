"""A throwaway local process only. No server or live queue is opened."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.launch = self.enterContext(patch.object(recovery.updater, "start_detached"))
        self.enterContext(patch.object(recovery.updater, "log"))
        self.sleep = self.enterContext(patch.object(recovery.time, "sleep"))
        self.wait = self.enterContext(patch.object(recovery, "_wait_for_pid", return_value=1))

    def test_retry_reuses_arguments_without_duplicating_watcher(self):
        args = ["--no-browser", "--data", "test directory", "--port", "8877"]
        self.launch.return_value.wait.return_value = 0
        recovery.watch(123, False, "dev.py", args)
        self.launch.assert_called_once()
        call = self.launch.call_args
        self.assertEqual(call.args[0][2:], args)
        self.assertTrue(call.args[0][1].endswith("dev.py"))
        self.assertFalse(call.kwargs["new_console"])
        self.assertEqual(call.kwargs["env"]["SHOPEE_AUTO_REOPEN"], "1")
        with patch.dict(os.environ, call.kwargs["env"]):
            recovery.arm("dev.py", args)
        self.launch.assert_called_once()

    def test_normal_stop_console_close_and_update_do_not_restart(self):
        for code in (0, recovery.CONTROL_EXIT, -1073741510):
            self.wait.return_value = code
            recovery.watch(123, True, "start.py", [])
        self.wait.return_value = 1
        with patch.object(recovery.Path, "exists", return_value=True):
            recovery.watch(123, True, "start.py", [])
        self.launch.assert_not_called()

    def test_crash_loop_is_bounded_and_healthy_period_resets_budget(self):
        self.launch.return_value.wait.return_value = 1
        with patch.object(recovery.time, "monotonic", side_effect=[0, 10, 30, 1000, 1010, 1030, 1080]):
            recovery.watch(123, True, "start.py", ["--wait-for-run"])
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [5, 15, 45] * 2)
        self.assertEqual(self.launch.call_count, 6)
        self.assertTrue(self.launch.call_args.kwargs["new_console"])
        self.assertIn("--wait-for-run", self.launch.call_args.args[0])


@unittest.skipUnless(sys.platform == "win32", "Windows process handles")
class WindowsExitTests(unittest.TestCase):
    def test_detached_relaunch_of_dummy_server_stops_after_normal_exit(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(recovery, "HERE", Path(folder)), \
                patch.object(recovery.updater, "log"), patch.object(recovery, "DELAYS", (0, 0, 0)):
            marker = Path(folder) / "attempts"
            (Path(folder) / "dev.py").write_text(
                "from pathlib import Path\nimport os,sys\n"
                "assert sys.argv[1:] == ['--no-browser'] and os.environ['SHOPEE_AUTO_REOPEN']=='1'\n"
                "p=Path('attempts')\ns=p.read_text() if p.exists() else ''\np.write_text(s+'x')\n"
                "raise SystemExit(0 if s else 5)\n", encoding="utf-8")
            with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(.5); raise SystemExit(3)"]) as p:
                recovery.watch(p.pid, False, "dev.py", ["--no-browser"])
            self.assertEqual(marker.read_text(), "xx")

    def test_observe_exit_without_polling_or_restarting_real_server(self):
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(.35); raise SystemExit(17)"]) as process:
            self.assertEqual(recovery._wait_for_pid(process.pid), 17)
