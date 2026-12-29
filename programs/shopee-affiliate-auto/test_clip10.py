"""วิดีโอ 10 วิ ใน Shopee Affiliate Auto ผ่าน HTTP จริงของโปรแกรม — Meta AI และ Codex จำลองทั้งหมด

ใช้บริการจำลองภายในเครื่อง · ไม่มีเครือข่ายภายนอก ไม่เปิดโปรไฟล์จริง ไม่โพสต์
"""
import base64
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import account_checks
import capabilities
import meta_render
import simulate
import clip10_fakes_test as fakes
from meta_clip10 import media
from start import build_server
from test_creative import PRODUCT
from test_render import AI_ID, PageProvider, seed_trial
from test_template_center import JPEG, NEW, plant, style

ROW = "r" * 32
CAN_RENDER = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
_NO_AI = patch.dict(os.environ, {"SHOPEE_AUTO_NO_AI": "1"})
_NO_CHECK = patch("account_checks._check", side_effect=AssertionError("a real Chrome account check"))


def setUpModule():
    _NO_AI.start()
    _NO_CHECK.start()


def tearDownModule():
    _NO_CHECK.stop()
    _NO_AI.stop()


class ClipProvider(PageProvider):
    fake = None
    seen: list = []

    def meta_pages(self, profile):
        ClipProvider.seen.append((profile, set(self.engine.busy)))
        return ClipProvider.fake.pages


class Clip10Case(unittest.TestCase):
    video = image = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        ClipProvider.fake = fakes.FakeMeta(meta_render, self.video, self.image)
        ClipProvider.seen = []
        ClipProvider.codex = fakes.FakeAI()
        ClipProvider.caps = staticmethod(capabilities.simulation)
        self.server = build_server(0, temp.name, account_factory=simulate.LocalAccount, provider_factory=ClipProvider,
                                   scanner_factory=simulate.SimScanner)
        self.engine = self.server.engine
        self.engine.provider.center.credentials = lambda: {"token": "t", "device_id": "d", "user_id": 11}
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        seed_trial(self.engine)
        (self.engine.root / "tasks" / ("a" * 32) / "reference.jpg").write_bytes(JPEG)
        plant(self.root, 1, [style(NEW, legacy=("review",))])

    def stop(self, thread):
        studio = getattr(self.server, "clip10", None)
        for job_id in list(studio.workers) if studio else []:
            studio.wait(job_id, 120)
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.phones.close()
        self.engine.close()

    def request(self, path, body=None, token=True):
        headers = {"Host": f"127.0.0.1:{self.server.server_port}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
            if token:
                headers["X-App-Token"] = self.server.token
        data = None if body is None else json.dumps(body).encode()
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers), timeout=60) as reply:
                return reply.status, reply.read(), dict(reply.headers)
        except HTTPError as error:
            return error.code, error.read(), dict(error.headers)

    def call(self, op, expect=200, **payload):
        path = "/api/clip10/upload" if op in ("image", "photo") else "/api/action"
        body = {"op": op, **payload} if op in ("image", "photo") else {"action": "clip10", "op": op, **payload}
        status, raw, _headers = self.request(path, body)
        data = json.loads(raw)
        self.assertEqual(status, expect, data)
        return data

    def settle(self, job_id):
        self.server.clip10.wait(job_id, 180)
        return self.call("job", jobId=job_id)

    def create(self):
        return self.call("create", rowId=ROW, templateId=NEW, product=fakes.PRODUCT, productIndex=0)


class Clip10PageTests(Clip10Case):
    def test_the_page_loads_the_shared_screen(self):
        status, page, _ = self.request("/?v=x")
        self.assertEqual(status, 200)
        self.assertIn(b'src="meta_clip10/ui.js', page)
        self.assertIn(b'href="meta_clip10/ui.css', page)
        for path, mark in (("/meta_clip10/ui.js", b"MetaClip10"), ("/meta_clip10/ui.css", b"dialog.c10")):
            status, raw, _ = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn(mark, raw)

    def test_options_come_from_the_row_and_the_central_library(self):
        found = self.call("options", rowId=ROW)
        self.assertEqual([(t["id"], t["revision"], t["selected"]) for t in found["templates"]], [(NEW, 1, True)])
        self.assertEqual(found["row"]["defaultChannel"], "comment")
        self.assertEqual(found["products"][0]["name"], PRODUCT["name"])
        self.assertTrue(found["products"][0]["hasPhoto"])

    def test_no_central_template_means_no_choice(self):
        plant(self.root, 2, [])
        self.assertEqual(self.call("options", rowId=ROW)["templates"], [])

    def test_the_revision_is_pinned_to_the_job(self):
        first = self.create()
        plant(self.root, 2, [style(NEW, revision=2, hook="เปิดแบบใหม่")])
        second = self.create()
        self.assertEqual(self.call("job", jobId=first["id"])["template"]["revision"], 1)
        self.assertEqual(second["template"]["revision"], 2)

    def test_the_token_is_needed_and_uploads_have_their_own_path(self):
        status, _raw, _ = self.request("/api/action", {"action": "clip10", "op": "options", "rowId": ROW}, token=False)
        self.assertEqual(status, 403)
        status, _raw, _ = self.request("/api/clip10/upload", {"op": "image"}, token=False)
        self.assertEqual(status, 403)
        status, raw, _ = self.request("/api/action", {"action": "clip10", "op": "image", "jobId": "x", "data": ""})
        self.assertEqual(status, 400, raw)
        status, raw, _ = self.request("/api/clip10/upload", {"op": "start", "jobId": "x"})
        self.assertEqual(status, 400, raw)
        self.assertEqual(ClipProvider.fake.sent, [])

    def test_a_build_that_may_not_make_clips_refuses_to_write_or_send(self):
        job = self.create()
        off = capabilities._declare(capabilities.OPEN)
        ClipProvider.caps = staticmethod(lambda: off)
        for op, key in (("write", "creative"), ("makeImage", "render"), ("start", "render")):
            reply = self.call(op, 409, jobId=job["id"])
            self.assertEqual((reply["code"], reply["error"]), ("NOT_AVAILABLE", off[key]["reason"]), op)
        self.call("job", jobId=job["id"])
        self.assertEqual(ClipProvider.codex.requests, [])
        self.assertEqual(ClipProvider.fake.sent, [])

    def test_a_simulation_without_stand_ins_never_reaches_real_ai_or_meta(self):
        job = self.create()
        with patch.object(ClipProvider, "creative_ai", None), patch.object(ClipProvider, "meta_pages", None), \
                patch.dict(os.environ, {"SHOPEE_AUTO_NO_AI": "0"}), \
                patch("ai.cli_json", side_effect=AssertionError("real Codex")) as codex, \
                patch.object(meta_render, "chrome_pages", side_effect=AssertionError("real Meta AI")) as chrome:
            self.call("write", jobId=job["id"])
            self.assertIn("โหมดทดลอง", self.settle(job["id"])["error"])
            host = self.server.clip10.host
            with self.assertRaisesRegex(ValueError, "โหมดทดลอง"):
                with host.meta_page(ROW):
                    pass
        self.assertEqual((codex.call_count, chrome.call_count), (0, 0))

    def test_settings_only_mode_starts_nothing(self):
        job = self.create()
        self.server.ui_only = True
        for op in ("write", "makeImage", "start"):
            self.assertIn("ตั้งค่า", self.call(op, 400, jobId=job["id"])["error"])
        self.assertEqual(ClipProvider.codex.requests, [])
        self.assertEqual(ClipProvider.fake.sent, [])


@unittest.skipUnless(CAN_RENDER, "ต้องมี FFmpeg และ Playwright")
class Clip10FlowTests(Clip10Case):
    @classmethod
    def setUpClass(cls):
        cls.media_dir = Path(tempfile.mkdtemp(prefix="clip10-shopee-"))
        cls.video = fakes.make_video(cls.media_dir / "meta.mp4")
        cls.image = fakes.make_image(cls.media_dir / "start.png")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.media_dir, ignore_errors=True)

    def ready_job(self):
        job = self.create()
        self.call("write", jobId=job["id"])
        job = self.settle(job["id"])
        return self.call("image", jobId=job["id"], data=base64.b64encode(self.image).decode())

    def test_preview_and_download_without_touching_the_posting_queue(self):
        before = self.engine.snapshot()
        job = self.ready_job()
        self.assertTrue(job["ready"], job["problems"])
        self.assertTrue(job["photo"]["has"], "รูปอ้างอิงของงานเดิมถูกนำมาใช้")
        self.assertEqual(job["graphics"]["cta"], "ดูลิงก์ในคอมเมนต์")
        self.call("start", jobId=job["id"])
        job = self.settle(job["id"])
        self.assertEqual(job["state"], "done", job["error"])
        self.assertEqual(len(ClipProvider.fake.sent), 1)
        sent, _files = ClipProvider.fake.sent[0]
        self.assertIn(style(NEW)["payload"]["videoPrompt"], sent)
        self.assertIn(style(NEW)["payload"]["motion"], sent)
        profile, busy = ClipProvider.seen[0]
        self.assertEqual(profile, self.root / "profiles" / AI_ID)
        self.assertIn(account_checks.profile_key(profile), busy, "ถือโปรไฟล์ของบัญชีไว้ระหว่างส่ง")
        self.assertNotIn(account_checks.profile_key(profile), self.engine.busy, "คืนโปรไฟล์หลังจบ")

        status, body, headers = self.request(f"/api/clip10/file?job={job['id']}&kind=final&download=1")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        out = self.root / "downloaded.mp4"
        out.write_bytes(body)
        info = media.probe(self.server.clip10.host.tools(), out)
        self.assertEqual((info["width"], info["height"]), (1080, 1920))
        self.assertTrue(info["video"] and info["audio"])
        self.assertAlmostEqual(info["videoDuration"], 10.0, delta=0.05)

        after = self.engine.snapshot()
        self.assertEqual([t["id"] for t in after["tasks"]], [t["id"] for t in before["tasks"]])
        self.assertEqual(after["rows"], before["rows"])

    def test_without_a_connected_meta_account_nothing_is_sent(self):
        job = self.ready_job()
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"] = []
            self.engine.commit(state)
        self.call("start", jobId=job["id"])
        job = self.settle(job["id"])
        self.assertEqual(job["state"], "failed")
        self.assertIn("บัญชี Meta AI", job["error"])
        self.assertEqual(ClipProvider.fake.sent, [])

    def test_no_ai_setting_never_opens_the_real_meta_page(self):
        job = self.ready_job()
        with patch.object(ClipProvider, "meta_pages", None), patch.object(ClipProvider, "MODE", "production"), \
                patch.object(meta_render, "chrome_pages", side_effect=AssertionError("real Meta AI")):
            self.call("start", jobId=job["id"])
            job = self.settle(job["id"])
        self.assertEqual(job["state"], "failed")
        self.assertEqual(ClipProvider.fake.sent, [])


if __name__ == "__main__":
    unittest.main()
