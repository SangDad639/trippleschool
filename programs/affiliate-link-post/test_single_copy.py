"""One running copy per data folder: the saved queue, the port, the second double-click and the workers."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import start
from engine import Engine
from folder_lock import FolderInUse, lock_folder

APP = Path(__file__).resolve().parent
HOLD = ("import sys,time;from folder_lock import lock_folder;"
        "lock_folder(sys.argv[1]);print('held',flush=True);time.sleep(60)")
# The real worker.py, with the service step replaced by one that only announces itself and waits.
WORKER = ("import runpy,sys,time,providers\n"
          "def step(self,task,state):\n"
          "    print('working',flush=True)\n"
          "    time.sleep(60)\n"
          "providers.Provider._perform=step\n"
          "sys.argv=['worker.py',*sys.argv[1:]]\n"
          "runpy.run_path('worker.py')\n")


class SingleCopyCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = temp.name

    def engine(self):
        engine = Engine(self.data)
        self.addCleanup(engine.close)
        return engine

    def mark_step_running(self, engine):
        with engine.lock:
            state = engine.get("state")
            state["tasks"] = [dict(id="a" * 32, stage="publish", running=True, retryAt=0)]
            engine.commit(state)

    def saved_task(self):
        """Read the database directly: opening an Engine would itself reset the flag."""
        database = sqlite3.connect(Path(self.data) / "state.sqlite")
        try:
            value = database.execute("SELECT value FROM store WHERE key='state'").fetchone()[0]
        finally:
            database.close()
        return json.loads(value)["tasks"][0]


class DataFolderTests(SingleCopyCase):
    def test_a_second_engine_is_refused_before_it_touches_the_queue(self):
        first = self.engine()
        self.mark_step_running(first)
        with self.assertRaises(FolderInUse):
            Engine(self.data)
        self.assertTrue(first.snapshot()["tasks"][0]["running"])

    def test_closing_frees_the_folder_and_closing_twice_is_harmless(self):
        engine = self.engine()
        engine.close()
        engine.close()
        self.engine()

    def test_the_folder_stays_claimed_until_running_steps_finish(self):
        engine = Engine(self.data)
        release = threading.Event()
        engine.pool.submit(release.wait, 10)
        closing = threading.Thread(target=engine.close)
        closing.start()
        self.addCleanup(closing.join)
        self.addCleanup(release.set)
        closing.join(.5)
        self.assertTrue(closing.is_alive())
        with self.assertRaises(FolderInUse):
            lock_folder(self.data)
        release.set()
        closing.join(10)
        os.close(lock_folder(self.data))

    def test_a_killed_copy_does_not_leave_the_folder_locked(self):
        holder = subprocess.Popen([sys.executable, "-c", HOLD, self.data], cwd=APP, stdout=subprocess.PIPE)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), b"held")
        with self.assertRaises(FolderInUse):
            lock_folder(self.data)
        holder.kill()
        holder.wait(10)
        # Windows may free the lock a moment after the process is gone.
        deadline = time.monotonic() + 5
        while True:
            try:
                return os.close(lock_folder(self.data))
            except FolderInUse:
                if time.monotonic() > deadline:
                    raise
                time.sleep(.05)


class StartTests(SingleCopyCase):
    def run_main(self, port):
        argv = ["start.py", "--data", self.data, "--port", str(port), "--ui-only"]
        served = AssertionError("a second copy started serving")
        with patch.object(sys, "argv", argv), patch.object(start.Server, "serve_forever", side_effect=served):
            start.main()

    def test_a_second_bind_of_the_same_port_fails(self):
        with start.Server(("127.0.0.1", 0), start.Handler) as first:
            with self.assertRaises(OSError):
                start.Server(("127.0.0.1", first.server_port), start.Handler).server_close()

    def test_a_normal_start_holds_the_folder_while_serving_and_frees_it_on_exit(self):
        held = []

        def serving(server):
            try:
                os.close(lock_folder(self.data))
                held.append(False)
            except FolderInUse:
                held.append(True)

        argv = ["start.py", "--data", self.data, "--port", "0", "--ui-only", "--no-browser"]
        with patch.object(sys, "argv", argv), patch.object(start.Server, "serve_forever", serving), \
                redirect_stdout(StringIO()):
            start.main()
        self.assertEqual(held, [True])
        os.close(lock_folder(self.data))

    def test_a_second_double_click_opens_the_running_copy(self):
        self.addCleanup(os.close, lock_folder(self.data))
        with socket.socket() as running:
            running.bind(("127.0.0.1", 0))
            running.listen()
            port = running.getsockname()[1]
            with patch("webbrowser.open") as opened, redirect_stderr(StringIO()) as printed:
                self.run_main(port)
        version = (start.APP / "VERSION").read_text(encoding="utf-8").strip()
        opened.assert_called_once_with(f"http://127.0.0.1:{port}/?v={version}")
        self.assertIn("เปิดอยู่แล้ว", printed.getvalue())

    def test_no_dead_page_is_opened_when_the_holder_is_not_serving_that_port(self):
        self.addCleanup(os.close, lock_folder(self.data))
        with socket.socket() as silent:
            silent.bind(("127.0.0.1", 0))  # reserved but not listening
            port = silent.getsockname()[1]
            with patch("webbrowser.open") as opened, self.assertRaises(SystemExit) as stopped:
                self.run_main(port)
        opened.assert_not_called()
        self.assertIn("รอสักครู่", str(stopped.exception))

    def test_a_port_held_by_another_program_leaves_saved_work_alone(self):
        engine = self.engine()
        self.mark_step_running(engine)
        engine.close()
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            port = other.getsockname()[1]
            with patch("webbrowser.open") as opened, self.assertRaises(SystemExit) as stopped:
                self.run_main(port)
        self.assertIn(str(port), str(stopped.exception))
        opened.assert_not_called()
        self.assertTrue(self.saved_task()["running"])
        os.close(lock_folder(self.data))


class WorkerTests(SingleCopyCase):
    """A step process can outlive the program, so each one claims its own task."""

    TASK = "b" * 32

    def setUp(self):
        super().setUp()
        self.folder = Path(self.data) / "tasks" / self.TASK
        self.folder.mkdir(parents=True)

    def start_worker(self):
        worker = subprocess.Popen([sys.executable, "-c", WORKER, self.data, self.TASK], cwd=APP,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(worker.stdout.close)
        self.addCleanup(worker.wait)
        self.addCleanup(worker.kill)
        worker.stdin.write(b'{"task":{},"state":{}}')
        worker.stdin.close()
        return worker

    def test_a_running_step_holds_its_task(self):
        worker = self.start_worker()
        self.assertEqual(worker.stdout.readline().strip(), b"working")
        with self.assertRaises(FolderInUse):
            lock_folder(self.folder)

    def test_a_step_is_not_started_again_while_the_old_one_still_runs(self):
        self.addCleanup(os.close, lock_folder(self.folder))
        worker = self.start_worker()
        self.assertEqual(worker.stdout.readline(), b"")  # the step never ran
        worker.wait(30)
        result = json.loads((self.folder / "worker-result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["kind"], "technical")
        self.assertIn("ยังทำงานอยู่", result["error"])


if __name__ == "__main__":
    unittest.main()
