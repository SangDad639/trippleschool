"""Offline regression tests for persisted decisions and live job changes."""
import io
import json
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import clips
import flow
import harness
import kie
import reviews
import start
import status
import statusio
import suno
import watch


class Decisions(unittest.TestCase):
    def setUp(self):
        harness.entitled(self)  # these tests are about review decisions; access is covered by test_gates
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        for module in (start, watch, status):
            mock = patch.object(module, "PROJECTS", root)
            mock.start()
            self.addCleanup(mock.stop)
        self.job = dict(song=dict(mode="new"), checkpoints=dict(song=True, cast=True, scenes=True, eachVideo=True))
        pid, st, _ = start.create_job(self.job)
        self.d = root / pid
        self.path = self.d / "status.json"
        st.update(flowEnabled=True, state="running", tasks=[
            dict(key=k, state="run" if k == "song" else "todo") for k, _ in flow.TASKS])
        statusio.write(self.path, st)

    def apply(self, cmd, *args):
        opt = status.parse(cmd, list(args))
        opt.text = ""
        return statusio.update(self.path, lambda s: status.apply(self.d.name, cmd, opt, s))

    def gate(self, key):
        items = ["song/song_1.mp3", "song/song_2.mp3", "--pick"] if key == "song" else []
        g = self.apply("gate", key, key, "ตรวจ", *items)["gate"]
        cmd = dict(action="approve", gate=key, token=g["token"], at="now")
        if items:
            cmd["pick"] = 2
        return cmd

    def accept(self, key):
        reviews.submit(self.d, self.gate(key))
        return self.apply("ungate")

    def test_enforced_even_if_gate_never_opened(self):
        for key in ("analyze", "story", "cast", "scenes", "video", "finish"):
            with self.assertRaises(reviews.Blocked):
                self.apply("task", key, "run")
        with self.assertRaises(reviews.Blocked):
            flow.review(self.d, "")
        with self.assertRaises(reviews.Blocked):
            clips.plan(SimpleNamespace(project=self.d))
        st = self.accept("song")
        self.assertTrue(st["preview"].endswith("song_2.mp3"))
        for earlier, later in (("story", "cast"), ("cast", "scenes"), ("scenes", "clips")):
            with self.assertRaises(reviews.Blocked):
                self.apply("task", later, "run")
            self.accept(earlier)
            self.apply("task", later, "run")
        with self.assertRaises(reviews.Blocked):
            clips.run(SimpleNamespace(project=self.d, dry=False))
        self.accept("video")
        with self.assertRaises(reviews.Blocked):
            clips.assemble(SimpleNamespace(project=self.d))
        self.apply("task", "video", "done")
        self.assertIn("assemble", self.accept("video")["approvals"])
        self.apply("task", "finish", "run")
        self.apply("task", "cast", "run")
        with self.assertRaises(reviews.Blocked):
            self.apply("task", "finish", "run")

    def test_open_gate_cannot_be_bypassed(self):
        cmd = self.gate("song")
        for action in (("ungate",), ("done",), ("task", "cast", "run"), ("gate", "cast", "cast", "?")):
            with self.assertRaises(reviews.Blocked):
                self.apply(*action)
        for pick in (0, 3, None, True):
            with self.assertRaises(reviews.Blocked):
                reviews.submit(self.d, dict(cmd, pick=pick))
        self.gate("song")
        with self.assertRaises(reviews.Blocked):
            reviews.submit(self.d, cmd)
        self.assertFalse((self.d / "commands.jsonl").exists())

    def test_two_tabs_write_once(self):
        cmd = self.gate("song")
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: reviews.submit(self.d, cmd.copy()), range(4)))
        self.assertEqual(sum(bool(r.get("duplicate")) for r in results), 3)
        with self.assertRaises(reviews.Blocked):
            reviews.submit(self.d, dict(cmd, pick=1))
        self.assertEqual(len(watch.lines(self.d)), 1)

    def test_save_error_retry(self):
        cmd = self.gate("song")
        with patch.object(statusio, "write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                reviews.submit(self.d, cmd)
        self.assertNotIn("answered", statusio.read(self.path)["gate"])
        self.assertFalse(watch.lines(self.d))
        self.assertTrue(reviews.submit(self.d, cmd)["ok"])
        self.assertEqual(len(watch.lines(self.d)), 1)

    def test_live_revision(self):
        old = start.job_revision(self.d)
        with ThreadPoolExecutor(1) as pool:
            waiter = pool.submit(start.wait_revision, self.d, old)
            time.sleep(.1)
            self.gate("song")
            self.assertNotEqual(waiter.result(timeout=1), old)

    def test_idle_dispatch_and_resume(self):
        out = self.d / "song"
        out.mkdir()
        (out / "song_1.mp3").write_bytes(b"audio")
        run = dict(taskId="t", status="done", tracks=[dict(file="song_1.mp3")])
        with patch.object(suno, "read_meta", return_value={"runs": [run]}):
            suno.show_first_picks(out, "t")
        g = statusio.read(self.path)["gate"]
        cmd = dict(action="approve", gate="song", token=g["token"], at="now", pick=1)
        self.assertTrue(reviews.submit(self.d, cmd)["auto"])
        with self.assertRaises(status.Usage):
            self.apply("ungate")
        with patch.object(flow, "launch") as launch:
            watch.dispatch_idle(self.d)
            watch.dispatch_idle(self.d)
            launch.assert_called_once_with(self.d, "analysis", "worker", "1")
        self.assertEqual(statusio.read(self.path)["approvals"]["song"]["pick"], 1)
        bg = self.d / "work/bg"
        bg.mkdir(parents=True)
        (bg / "analysis.exit").write_text("0")
        with redirect_stdout(io.StringIO()) as buf, patch.object(watch, "print_feedback", return_value=False):
            watch.next_cmds(self.d.name, 0, ["suno"])
        self.assertIn("DONE analysis", buf.getvalue())

    def test_disabled_checkpoints_and_own_audio(self):
        job = dict(song=dict(mode="have"), checkpoints=dict(cast=False, scenes=False, eachVideo=False))
        self.assertEqual(reviews.required(job), ["story", "video"])
        reviews.require({"tasks": []}, "finish")  # completed legacy projects stay usable

    def test_active_listener_with_concurrent_dispatch(self):
        cmd = self.gate("song")
        statusio.update(self.path, lambda st: st["gate"].update(auto="analysis"))
        (self.d / "work/bg").mkdir(parents=True)
        (self.d / "work/bg/analysis.exit").write_text("0")
        with patch.object(flow, "launch") as launch, patch.object(watch, "print_feedback", return_value=False):
            with ThreadPoolExecutor(1) as pool:
                listener = pool.submit(watch.next_cmds, self.d.name, 2)
                deadline = time.monotonic() + 1
                while not (self.d / ".alive").exists() and time.monotonic() < deadline:
                    time.sleep(.01)
                reviews.submit(self.d, cmd)
                watch.dispatch_idle(self.d)
                listener.result(timeout=3)
            launch.assert_called_once()
        self.assertEqual(json.loads((self.d / ".cmd_cursor").read_text()), 1)

    def test_paid_tools_block_before_network(self):
        with patch("pathlib.Path.cwd", return_value=self.d), patch.object(kie, "api_key") as key:
            for model in ("happywan/video", "nano-banana-3", "ai-music-api/timeStamped-lyrics"):
                with self.assertRaises(reviews.Blocked):
                    kie.request("POST", kie.API + "/jobs/createTask", {"model": model})
            key.assert_not_called()

    def test_revising_art_does_not_approve_it(self):
        self.accept("song")
        self.accept("story")
        old = self.gate("cast")
        self.apply("task", "cast", "run")
        with self.assertRaises(reviews.Blocked):
            reviews.submit(self.d, old)
        with self.assertRaises(reviews.Blocked):
            self.apply("task", "scenes", "run")
        self.accept("cast")
        self.apply("task", "scenes", "run")


if __name__ == "__main__":
    unittest.main()
