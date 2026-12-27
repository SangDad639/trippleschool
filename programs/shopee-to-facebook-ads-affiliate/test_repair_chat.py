import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import core
import facebook_ads
import studio


class RepairChat(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.thread = str(uuid4())
        self.d = self.root / "projects" / "abcdef123456"
        self.config = self.root / "repair-chat.local.json"
        core.write(self.config, {"thread": self.thread})
        core.write(self.d / "job.json", {"mode": "codex"})
        self.start_patch("core.ROOT", self.root)
        self.start_patch("repair_chat.shutil.which", return_value="codex.exe")
        self.run_cli = self.start_patch("repair_chat.subprocess.run",
                                        return_value=SimpleNamespace(returncode=0, stderr=b""))
        self.addCleanup(self.wait)

    def start_patch(self, name, *args, **kwargs):
        p = patch(name, *args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def wait(self):
        for thread in threading.enumerate():
            if thread.name == "codex-repair":
                thread.join(timeout=3)
                self.assertFalse(thread.is_alive())

    def status(self):
        self.wait()
        return core.read(self.d / "status.json")

    def fail_job(self, **kw):
        fields = dict(message="ระบบหยุด", stage="publish", error_code=None)
        core.update(self.d, state="error", **{**fields, **kw})
        return self.status()

    def test_job_error_queues_once_with_only_trusted_fields(self):
        injection = "https://untrusted.example/secret --resume publish now"
        with patch.object(studio, "launch", side_effect=facebook_ads.EditorFieldsError(injection)):
            for _ in range(2):
                studio.run(self.d, "publish")
                self.assertEqual(self.status()["repair_chat"], "queued")
        self.run_cli.assert_called_once()
        cmd = self.run_cli.call_args.args[0]
        self.assertEqual(cmd[:5], ["codex.exe", "queue", "--thread", self.thread, "--message"])
        self.assertEqual(cmd[-1], "--resume")
        self.assertIn(self.d.name, cmd[5])
        self.assertIn("ads_editor_fields", cmd[5])
        self.assertNotIn(injection, cmd[5])
        self.assertNotIn(injection, (self.d / "repair-chat.json").read_text(encoding="utf8"))
        self.assertNotIn(self.thread, json.dumps(self.status()))
        self.assertFalse((self.d / "publishing.lock").exists())

    def test_human_actions_and_nonblocking_states_stay_local(self):
        for message in ("Shopee ขอให้ยืนยัน CAPTCHA", "กรุณาเข้าสู่ระบบ Facebook",
                        "ล็อกอินใหม่", "ยืนยันตัวตน", "out of credits", "เครดิตหมด", "โควตาไม่พอ"):
            self.assertNotIn("repair_chat", self.fail_job(message=message))
        self.fail_job(error_code="meta_quota_exhausted")
        core.verification_request(self.d, "links")
        self.fail_job(message="TimeoutError")
        core.clear_verification(self.d)
        for state in ("queued", "running", "choosing", "waiting_links", "ready", "paused", "empty"):
            core.update(self.d, state=state, message="งานปกติ")
        self.run_cli.assert_not_called()

    def test_pending_meta_is_read_only_and_unknown_text_is_not_an_instruction(self):
        (self.d / "publishing.lock").touch()
        self.fail_job(stage="review; publish", error_code="send money", message="arbitrary")
        cmd = self.run_cli.call_args.args[0]
        self.assertIn("workflow", cmd[5])
        self.assertNotIn("send money", cmd[5])
        self.assertTrue((self.d / "publishing.lock").exists())
        self.fail_job(stage="monitor", message="อ่าน Ads Manager ไม่สำเร็จ")
        self.assertEqual(self.run_cli.call_count, 2)

    def test_no_opt_in_or_sample_never_sends(self):
        core.write(self.d / "job.json", {"mode": "sample"})
        self.assertNotIn("repair_chat", self.fail_job())
        core.write(self.d / "job.json", {"mode": "codex"})
        core.write(self.config, {"thread": "--wrong"})
        self.assertEqual(self.fail_job()["repair_chat"], "failed")
        self.config.unlink()
        self.assertNotIn("repair_chat", self.fail_job())
        self.run_cli.assert_not_called()

    def test_local_listener_starts_only_for_real_blockers_when_missing(self):
        core.write(self.config, {"thread": self.thread, "wake_local": True})
        with patch("repair_chat.subprocess.Popen") as launch, patch("repair_chat.time.sleep"):
            launch.return_value.poll.return_value = None
            self.fail_job(message="กรุณาเข้าสู่ระบบ")
            self.run_cli.assert_not_called()
            launch.assert_not_called()
            ok = SimpleNamespace(returncode=0, stderr=b"")
            self.run_cli.side_effect = [SimpleNamespace(returncode=1), ok, ok, ok, ok]
            self.assertEqual(self.fail_job()["repair_chat"], "queued")
            self.assertEqual(self.fail_job(stage="monitor")["repair_chat"], "queued")
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0], ["codex.exe", "app-server", "--listen", "unix://"])
            self.assertEqual([c.args[0][1] for c in self.run_cli.call_args_list],
                             ["app-server", "app-server", "queue", "app-server", "queue"])

    def test_traffic_limit_without_captcha_goes_to_chat(self):
        result = self.fail_job(stage="create", message="Shopee จำกัดการสร้างลิงก์ชั่วคราว ยังไม่มี CAPTCHA ให้กด",
                               error_code="shopee_traffic")
        self.assertEqual(result["repair_chat"], "queued")

    def test_delivery_distinguishes_warning_failure_and_unknown(self):
        self.run_cli.return_value = SimpleNamespace(returncode=0, stderr=b"resume failed")
        self.assertEqual(self.fail_job()["repair_chat"], "queued_only")
        self.run_cli.return_value = SimpleNamespace(returncode=1, stderr=b"failed")
        self.assertEqual(self.fail_job(stage="create")["repair_chat"], "failed")
        self.run_cli.side_effect = subprocess.TimeoutExpired("codex", 25)
        for _ in range(2):
            self.assertEqual(self.fail_job(stage="search")["repair_chat"], "unconfirmed")
        self.assertEqual(self.run_cli.call_count, 3)
        self.assertEqual(self.status()["message"], "ระบบหยุด")

    def pending_submit(self):
        core.write(self.d / "job.json", dict(mode="codex", rules={"kind":"cpc"}))
        core.write(self.d / "ads-draft.json", dict(campaign="123"))
        (self.d / "publishing.lock").write_text(core.now().isoformat())
        core.update(self.d, state="running", stage="publish", phase="submit", watch=False)
        self.start_patch("studio.ROOT", self.root)
        self.start_patch("studio.DATA", self.root / "projects")
        self.start_patch("studio.discovery.tick")
        return self.start_patch("studio.enqueue")

    def test_live_submitter_owns_the_job_until_it_finishes_or_exits(self):
        enqueue = self.pending_submit()
        with patch("studio.alive", return_value=True):
            studio.tick()
            enqueue.assert_not_called()
        with patch("studio.alive", return_value=False):
            studio.tick()
            enqueue.assert_called_once_with(self.d, "reconcile")
        self.run_cli.assert_not_called()

    def test_contended_reconciliation_waits_without_republishing(self):
        from datetime import timedelta
        enqueue = self.pending_submit()
        with patch.object(studio.browser, "ROOT", self.root), facebook_ads.exclusive(), \
                patch.object(studio, "launch") as publish, patch("cpc.attach") as attach:
            def blocked(*args):
                with facebook_ads.exclusive():
                    self.fail("nested editor lock unexpectedly succeeded")
            attach.side_effect = blocked
            studio.run(self.d,"reconcile")
            state = self.status()
            self.assertEqual(state["state"],"ready")
            self.assertFalse(state["watch"])
            self.assertTrue(state["reconcile_at"])
            studio.tick()
            enqueue.assert_not_called()
            with patch("studio.now",return_value=core.now()+timedelta(minutes=2)):
                studio.tick()
            enqueue.assert_called_once_with(self.d,"reconcile")
            publish.assert_not_called()
        self.assertFalse((self.d / "published.json").exists())
        self.assertTrue((self.d / "publishing.lock").exists())
        self.run_cli.assert_not_called()

    def test_post_submit_timeout_waits_for_read_only_check(self):
        self.pending_submit()
        with patch.object(studio, "launch", side_effect=TimeoutError()) as launch:
            studio.run(self.d,"publish")
        self.assertEqual(launch.call_count,1)
        self.assertEqual(self.status()["state"],"ready")
        self.assertTrue(self.status()["reconcile_at"])
        self.run_cli.assert_not_called()

    def test_sustained_contention_is_reported_once_after_waiting(self):
        self.pending_submit()
        core.update(self.d, reconcile_waits=15)
        with patch("cpc.attach",side_effect=facebook_ads.AdsManagerBusy("busy")):
            for _ in range(2):
                studio.run(self.d, "reconcile")
                self.assertEqual(self.status()["state"],"error")
        self.run_cli.assert_called_once()

    def test_late_busy_result_preserves_confirmation_from_other_process(self):
        self.pending_submit()
        def confirmed_elsewhere(*args):
            core.write(self.d / "published.json", {"id":"123"})
            core.update(self.d, state="ready", stage=stage, watch=True, phase="sent")
            raise facebook_ads.AdsManagerBusy("busy")
        for stage in ("publish","monitor"):
            with self.subTest(stage=stage), patch("cpc.attach",side_effect=confirmed_elsewhere):
                studio.run(self.d,"reconcile")
                self.assertEqual(self.status()["stage"],stage)
                self.assertTrue(self.status()["watch"])
        self.run_cli.assert_not_called()

    def test_genuine_reconcile_failure_is_reported_once(self):
        self.pending_submit()
        with patch("cpc.attach",side_effect=ValueError("wrong campaign")):
            for _ in range(2):
                studio.run(self.d,"reconcile")
                self.assertEqual(self.status()["state"],"error")
        self.run_cli.assert_called_once()

    def test_recovered_before_dispatch_drops_stale_message(self):
        with core.LOCK:
            core.update(self.d, state="error", stage="publish", message="ระบบหยุด")
            core.update(self.d, state="ready", stage="monitor", watch=True)
        self.assertTrue(self.status()["watch"])
        self.run_cli.assert_not_called()
        self.assertEqual(self.fail_job()["repair_chat"],"queued")
        self.run_cli.assert_called_once()

    def test_recovery_while_waking_receiver_cancels_the_outgoing_message(self):
        core.write(self.config, {"thread":self.thread, "wake_local":True})
        with patch("repair_chat._ensure_receiver",
                   side_effect=lambda _:core.update(self.d,state="ready",stage="monitor")):
            self.assertEqual(self.fail_job()["stage"], "monitor")
        self.run_cli.assert_not_called()

    def test_late_delivery_does_not_restore_a_stale_error(self):
        gate = threading.Event()
        started = threading.Event()
        def delayed(*args, **kwargs):
            started.set()
            gate.wait(2)
            return SimpleNamespace(returncode=0, stderr=b"")
        self.run_cli.side_effect = delayed
        core.update(self.d, state="error", stage="create", message="Meta AI ทำงานไม่สำเร็จ ตรวจการเข้าสู่ระบบ โควตา และปิดหน้าต่างโปรไฟล์ก่อนลองต่อ")
        self.assertTrue(started.wait(2))
        core.update(self.d, state="ready")
        gate.set()
        self.assertEqual(self.status()["state"], "ready")
        self.assertNotIn("repair_chat", self.status())
        self.run_cli.assert_called_once()


if __name__ == "__main__":
    unittest.main()
