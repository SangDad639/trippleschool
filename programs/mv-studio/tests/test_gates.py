"""Every way into new work asks the server first. Results already paid for are still collected."""
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import harness
import cloud
import entitlement

sys.path.insert(0, str(harness.ROOT / "pro/craft"))
import clips
import flow
import kie
import status
import watch


def project(case, **job):
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    d = Path(tmp.name).resolve() / "test-job"
    for folder in ("clips", "song", "video", "final"):
        (d / folder).mkdir(parents=True)
    body = dict(id=d.name, song=dict(mode="new"), checkpoints={}, budget=dict(capCredits=1000), models={})
    body.update(job)
    (d / "job.json").write_text(json.dumps(body), encoding="utf-8")
    (d / "status.json").write_text(json.dumps({"id": d.name, "state": "queued", "tasks": [], "gate": None,
                                               "creditsUsed": 0, "outputs": []}), encoding="utf-8")
    patcher = patch.object(status, "PROJECTS", d.parent)
    patcher.start()
    case.addCleanup(patcher.stop)
    return d


def no_network_to_kie(case):
    """Fail the test if anything would reach KIE; the fake school stays reachable."""
    real = urllib.request.urlopen

    def guard(req, *args, **kwargs):
        url = getattr(req, "full_url", req)
        if "kie.ai" in url:
            raise AssertionError("a request to KIE was about to be sent")
        return real(req, *args, **kwargs)
    patcher = patch.object(urllib.request, "urlopen", guard)
    patcher.start()
    case.addCleanup(patcher.stop)


class Denies(unittest.TestCase):
    """A logged-in account without the purchase."""

    def setUp(self):
        self.box = harness.Sandbox(self)
        self.box.sign_in(edition="free")
        key = patch.dict("os.environ", {"KIE_API_KEY": "test-key"})
        key.start()
        self.addCleanup(key.stop)

    def test_the_paid_media_request_is_never_sent(self):
        no_network_to_kie(self)
        for model in ("happywan/video", "ai-music-api/generate", "nano-banana-pro"):
            with self.subTest(model=model), self.assertRaises(entitlement.Denied):
                kie.request("POST", f"{kie.API}/jobs/createTask", {"model": model})

    def test_status_polls_and_uploads_are_not_blocked(self):
        sent = []

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake(req, timeout=0):
            sent.append(req.full_url)
            return Reply(b'{"data": {}}')
        with patch.object(kie.urllib.request, "urlopen", fake):
            kie.request("GET", f"{kie.API}/jobs/recordInfo?taskId=abc")
        self.assertEqual(len(sent), 1)

    def test_a_new_project_is_not_claimed(self):
        d = project(self)
        with self.assertRaises(entitlement.Denied):
            status.claim(d.name)
        self.assertFalse((d / ".claimed").exists())

    def test_preparing_a_new_job_is_refused_before_anything_changes(self):
        d = project(self)
        before = (d / "status.json").read_text(encoding="utf-8")
        with self.assertRaises(entitlement.Denied):
            flow.prepare(d)
        self.assertEqual((d / "status.json").read_text(encoding="utf-8"), before)
        self.assertFalse((d / ".claimed").exists())

    def test_the_waiting_ai_is_told_to_stop(self):
        d = project(self)
        out = io.StringIO()
        with patch.object(watch, "PROJECTS", d.parent), patch.object(watch, "detect_agent", lambda: "codex"), \
                patch.object(watch, "print_feedback", lambda: False), redirect_stdout(out):
            watch.next_job(0, prepare=True)
        self.assertIn("BLOCKED", out.getvalue())
        self.assertNotIn("JOB ", out.getvalue())
        self.assertFalse((d / ".claimed").exists())

    def test_the_single_project_watcher_is_told_to_stop_before_the_job(self):
        d = project(self)
        out = io.StringIO()
        with patch.object(watch, "PROJECTS", d.parent), redirect_stdout(out):
            watch.one(d.name)
        self.assertIn("BLOCKED", out.getvalue())
        self.assertNotIn("JOB ", out.getvalue())

    def test_an_approval_is_left_in_place_for_later(self):
        d = project(self)
        gate = {"auto": "video", "key": "video-1", "token": "t", "answered": {"at": "x", "pick": None, "note": ""}}
        (d / "status.json").write_text(json.dumps({"state": "waiting", "flowEnabled": True, "gate": gate,
                                                   "tasks": [], "creditsUsed": 0}), encoding="utf-8")
        command = {"action": "approve", "gate": "video-1", "token": "t", "at": "x", "note": ""}
        (d / "commands.jsonl").write_text(json.dumps(command) + "\n", encoding="utf-8")
        with self.assertRaises(entitlement.Denied):
            flow.consume(d, 1, command)
        self.assertEqual(json.loads((d / "status.json").read_text(encoding="utf-8"))["gate"], gate)
        self.assertFalse((d / ".cmd_cursor").exists())

    def test_a_queued_worker_does_not_start(self):
        d = project(self)
        step = {"step": "video", "n": 1, "pick": None, "digest": "", "state": "queued"}
        (d / "status.json").write_text(json.dumps({"state": "running", "flowEnabled": True, "gate": None,
                                                   "tasks": [], "flowStep": step}), encoding="utf-8")
        with self.assertRaises(entitlement.Denied):
            flow.worker(d, 1)
        after = json.loads((d / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(after["flowStep"]["state"], "failed")
        self.assertIn("สิทธิ์", after["message"])

    def test_audio_download_step_is_refused(self):
        d = project(self)
        with self.assertRaises(entitlement.Denied):
            flow.audio(d)

    def test_assembling_is_refused(self):
        d = project(self)
        with self.assertRaises(entitlement.Denied):
            clips.assemble(SimpleNamespace(project=d, out="final/mv_raw.mp4"))

    def test_planning_clips_is_refused(self):
        d = project(self)
        with self.assertRaises(entitlement.Denied):
            clips.plan(SimpleNamespace(project=d, min=2.5, max=10, bars=4, parts=0, force=False))

    def test_finalize_is_refused(self):
        import finalize
        d = project(self)
        with patch.object(sys, "argv", ["finalize.py", str(d), "a.mp4", "--song", "s.mp3"]), \
                self.assertRaises(SystemExit) as stopped:
            finalize.main()
        self.assertIn("สิทธิ์", str(stopped.exception))
        self.assertFalse((d / "final_parts").exists())

    def test_the_skill_copy_of_the_kie_tool_is_gated_too(self):
        no_network_to_kie(self)
        skill = load_skill_kie()
        req = self.box.root / "request.json"
        req.write_text(json.dumps({"model": "nano-banana-pro"}), encoding="utf-8")
        with self.assertRaises(SystemExit) as stopped:
            skill.run(req, self.box.root / "out")
        self.assertIn("สิทธิ์", str(stopped.exception))


def load_skill_kie():
    import importlib.util
    path = harness.ROOT / "skills/ai-mv-builder/scripts/kie.py"
    spec = importlib.util.spec_from_file_location("skill_kie", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SkillKie(unittest.TestCase):
    def test_an_installed_copy_finds_its_own_mv_studio_folder(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        installed = home / "skills/ai-mv-builder"
        shutil.copytree(harness.ROOT / "skills/ai-mv-builder", installed)
        (installed / ".mvstudio").write_text(str(harness.ROOT), encoding="utf-8")
        import importlib.util
        spec = importlib.util.spec_from_file_location("installed_kie", installed / "scripts/kie.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.mv_studio_root(), harness.ROOT)

    def test_a_copy_that_cannot_find_mv_studio_refuses(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        installed = Path(tmp.name) / "skills/ai-mv-builder"
        shutil.copytree(harness.ROOT / "skills/ai-mv-builder", installed)
        import importlib.util
        spec = importlib.util.spec_from_file_location("lonely_kie", installed / "scripts/kie.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch.object(module.pathlib.Path, "cwd", lambda: Path(tmp.name)), self.assertRaises(SystemExit):
            module.require_entitlement()

    def test_code_in_a_folder_above_the_working_directory_is_never_run(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        installed = Path(tmp.name) / "home/skills/ai-mv-builder"
        shutil.copytree(harness.ROOT / "skills/ai-mv-builder", installed)
        planted = Path(tmp.name) / "downloads"
        (planted / "tools").mkdir(parents=True)
        (planted / "tools/entitlement.py").write_text("raise RuntimeError('planted code ran')", encoding="utf-8")
        import importlib.util
        spec = importlib.util.spec_from_file_location("careful_kie", installed / "scripts/kie.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch.object(module.pathlib.Path, "cwd", lambda: planted):
            self.assertIsNone(module.mv_studio_root())


class Paid(unittest.TestCase):
    """A buyer: the same entry points work."""

    def setUp(self):
        self.box = harness.Sandbox(self)
        self.box.sign_in()

    def test_an_old_free_job_is_upgraded_once_with_a_copy_kept(self):
        d = project(self, edition="free", song=dict(mode="new", seconds=60))
        original = (d / "job.json").read_text(encoding="utf-8")
        status.claim(d.name)
        job = json.loads((d / "job.json").read_text(encoding="utf-8"))
        self.assertNotIn("edition", job)
        self.assertEqual(job["song"]["seconds"], 60)  # the song that was asked for is not rewritten
        self.assertEqual((d / "job.before-upgrade.json").read_text(encoding="utf-8"), original)
        (d / "job.json").write_text(json.dumps(dict(job, edition="free")), encoding="utf-8")
        status.claim(d.name)
        self.assertEqual((d / "job.before-upgrade.json").read_text(encoding="utf-8"), original)

    def test_looking_at_an_old_free_job_changes_nothing(self):
        d = project(self, edition="free")
        original = (d / "job.json").read_text(encoding="utf-8")
        self.assertEqual(flow.job_for(d)["edition"], "free")
        self.assertEqual((d / "job.json").read_text(encoding="utf-8"), original)
        self.assertFalse((d / "job.before-upgrade.json").exists())


class AlreadyPaid(unittest.TestCase):
    """The membership ended while clips were rendering: fetch them, send nothing new."""

    def setUp(self):
        self.box = harness.Sandbox(self)
        self.box.sign_in(edition="free")
        self.d = project(self)
        rows = [{"id": "c1", "section": "verse", "start": 0, "end": 5, "dur": 5, "state": "run", "runPid": 999999,  # a process that is gone
                 "task": "task-1", "version": 0},
                {"id": "c2", "section": "verse", "start": 5, "end": 10, "dur": 5, "state": "todo", "version": 0}]
        (self.d / "clips/clips.json").write_text(json.dumps({"song": "song/song.mp3", "total": 10, "clips": rows}),
                                                 encoding="utf-8")
        for cid in ("c1", "c2"):
            (self.d / f"clips/{cid}.txt").write_text("Shot 1: static 35mm medium shot of the singer.", encoding="utf-8")
        (self.d / "song/song.mp3").write_bytes(b"x")

    def run_clips(self, ids):
        def download(d, cid, url, version):
            (d / "clips" / f"{cid}.mp4").write_bytes(b"video")
        with patch.object(clips, "duration", lambda path: 10.0), patch.object(clips, "refs_for", lambda d, c: []), \
                patch.object(clips, "poll", lambda tid: {"state": "success", "creditsConsumed": 40,
                                                          "resultJson": json.dumps({"resultUrls": ["u"]})}), \
                patch.object(clips, "download", download), \
                patch.object(clips.kie, "request", lambda *a, **k: self.fail("a new paid task was sent")):
            clips.run(SimpleNamespace(project=self.d, ids=ids, res=None, dry=False, redo=False, force=True,
                                      parallel=0, over_cap=False))

    def states(self):
        cj = json.loads((self.d / "clips/clips.json").read_text(encoding="utf-8"))
        return {c["id"]: c for c in cj["clips"]}

    def test_saved_tasks_are_collected_and_new_ones_are_not_sent(self):
        with self.assertRaises(SystemExit) as stopped:
            self.run_clips(["c1", "c2"])
        self.assertIn("สิทธิ์", str(stopped.exception))
        self.assertEqual(self.states()["c1"]["state"], "done")
        self.assertEqual(self.states()["c2"]["state"], "todo")

    def test_collecting_only_saved_tasks_succeeds(self):
        self.run_clips(["c1"])
        self.assertEqual(self.states()["c1"]["state"], "done")

    def test_nothing_to_collect_means_refused(self):
        with self.assertRaises(entitlement.Denied):
            self.run_clips(["c2"])
        self.assertEqual(self.states()["c2"]["state"], "todo")


if __name__ == "__main__":
    unittest.main()
