"""Offline checks for console suppression, output and detached task completion."""
import os
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import processutil


class BackgroundProcesses(unittest.TestCase):
    def test_direct_pro_scripts_find_shared_launcher(self):
        for script in (ROOT / "pro").rglob("*.py"):
            text = script.read_text(encoding="utf8")
            if "import processutil as subprocess" not in text:
                continue
            tree = ast.parse(text)
            inserts = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                       and ast.unparse(n.func) == "sys.path.insert"]
            helper = eval(compile(ast.Expression(inserts[0].args[1]), str(script), "eval"),
                          {"Path": Path, "__file__": str(script)})
            self.assertTrue((Path(helper) / "processutil.py").is_file(), str(script))

    def test_flags_preserve_group_and_replace_detach(self):
        if os.name != "nt":
            self.skipTest("Windows process flags")
        options = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
        actual = processutil.hidden_options(options)
        self.assertTrue(actual["creationflags"] & subprocess.CREATE_NO_WINDOW)
        self.assertTrue(actual["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP)
        self.assertFalse(actual["creationflags"] & subprocess.DETACHED_PROCESS)
        self.assertTrue(options["creationflags"] & subprocess.DETACHED_PROCESS)

    def test_output_exit_code_and_no_console(self):
        code = "import ctypes,os;print(ctypes.windll.kernel32.GetConsoleWindow() if os.name=='nt' else 0)"
        result = processutil.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), "0")
        with self.assertRaises(subprocess.CalledProcessError) as error:
            processutil.run([sys.executable, "-c", "import sys;print('failed',file=sys.stderr);sys.exit(7)"],
                            capture_output=True, text=True, check=True)
        self.assertEqual(error.exception.returncode, 7)
        self.assertIn("failed", error.exception.stderr)

    def test_background_runner_and_child_have_no_console(self):
        with tempfile.TemporaryDirectory() as folder:
            code = "import ctypes,os;print('console',ctypes.windll.kernel32.GetConsoleWindow() if os.name=='nt' else 0);raise SystemExit(7)"
            result = processutil.run([sys.executable, str(ROOT / "tools/bg.py"), "start", "hidden-test", "--",
                                      sys.executable, "-c", code], cwd=folder, capture_output=True, text=True, check=True)
            self.assertIn("STARTED", result.stdout)
            marker = Path(folder) / "work/bg/hidden-test.exit"
            deadline = time.monotonic() + 10
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue(marker.exists())
            self.assertEqual(marker.read_text(), "7")
            self.assertIn("console 0", marker.with_suffix(".log").read_text())

    def test_posix_options_unchanged(self):
        with patch.object(processutil.os, "name", "posix"):
            self.assertEqual(processutil.hidden_options({"start_new_session": True}), {"start_new_session": True})
