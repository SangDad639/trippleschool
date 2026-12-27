"""วิดีโอ 10 วิ ใน Ads ผ่าน HTTP จริงของโปรแกรม — Meta AI และ Codex จำลองทั้งหมด · ข้อมูลอยู่ในโฟลเดอร์ชั่วคราว

ต้องรันจาก repo (ใช้บริการจำลองใน ../shared) · ไม่มีเครือข่าย ไม่เปิดโปรไฟล์จริง ไม่สร้างโฆษณา
"""
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory, mkdtemp
import threading
import unittest
from unittest.mock import MagicMock, call, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import clip10
import core
import studio
import template_center
import templates
from meta_clip10 import media as clip_media, meta_page
from start import Handler, StudioServer
from template_catalog import TemplateCatalog, account_key, validate
from test_template_center import CAROUSEL_TIP, HUB, JPEG, LEGACY_TID, SHA, TID, item

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared"))
import clip10_fakes as fakes  # noqa: E402

CAN_RENDER = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


class Clip10Case(unittest.TestCase):
    video = image = None

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "library").mkdir()
        (self.root / "profiles" / "persist-meta_ai-studio" / "Default").mkdir(parents=True)
        self.center = TemplateCatalog(template_center.PROGRAM, self.root / "tc", None, track_account=False)
        self.meta = fakes.FakeMeta(meta_page, self.video, self.image)
        self.ai = fakes.FakeAI()
        self.lock_seen = []

        @contextmanager
        def meta_tab():
            self.lock_seen.append(studio.RENDER.locked())
            yield self.meta

        for target, value in (("core.DATA", self.root / "projects"), ("templates.LIB", self.root / "library"),
                              ("template_center._center", self.center), ("clip10.ROOT", self.root / "clip10"),
                              ("clip10._STUDIO", None), ("clip10.meta_tab", meta_tab),
                              ("browser.PROFILES", self.root / "profiles"),
                              ("meta_clip10.meta_page.ChromeMetaPage", lambda page: page),
                              ("studio.agent", lambda folder, job, name, request, images=(): self.ai(request, folder))):
            stub = patch(target, value)
            stub.start()
            self.addCleanup(stub.stop)
        self.plant(1, [item()])
        folder = studio.create({"mode": "sample", "keyword": "ของใช้ในบ้าน", "wizard": True})
        studio.run(folder, "search")
        self.project, self.row = folder, folder.name
        self.keys = [p["key"] for p in core.read(folder / "candidates.json")[1:3]]
        self.assertEqual(len(self.keys), 2, "ข้อมูลตัวอย่างต้องมีสินค้าให้ตรวจจริง")
        self.server = StudioServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.host = f"127.0.0.1:{self.server.server_port}"

    def stop(self, thread):
        worker = clip10._STUDIO
        for job_id in list(worker.workers) if worker else []:
            worker.wait(job_id, 120)
        self.server.shutdown()
        self.server.server_close()
        thread.join()

    def plant(self, release, items):
        key = account_key("owner@test.local")
        self.center.store.set_account(key)
        self.center.store.put_asset(key, SHA, JPEG)
        manifest = {"schemaVersion": 1, "program": template_center.PROGRAM, "mode": "on", "releaseId": release,
                    "items": items,
                    "assets": [{"assetId": "ast_" + "c" * 24, "sha256": SHA, "mime": "image/jpeg", "bytes": len(JPEG),
                                "width": 1, "height": 1,
                                "path": f"/api/template-center/v1/catalog/{template_center.PROGRAM}/assets/ast_" + "c" * 24}]}
        validate.manifest(manifest, template_center.PROGRAM)
        self.center.store.activate(key, manifest, f'"a{release}"', 1.0)

    def request(self, path, body=None, origin=True):
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
            if origin:
                headers["Origin"] = "http://" + self.host
        data = None if body is None else json.dumps(body).encode()
        try:
            with urlopen(Request("http://" + self.host + path, data=data, headers=headers), timeout=60) as reply:
                return reply.status, reply.read(), dict(reply.headers)
        except HTTPError as error:
            return error.code, error.read(), dict(error.headers)

    def call(self, op, expect=200, **payload):
        status, raw, _headers = self.request("/action", {"op": "clip10", "clip": op, "keys": self.keys,
                                                        "designs": [HUB], **payload})
        data = json.loads(raw)
        self.assertEqual(status, expect, data)
        return data

    def settle(self, job_id):
        clip10.studio().wait(job_id, 180)
        return self.call("job", jobId=job_id)

    def create(self):
        return self.call("create", rowId=self.row, templateId=TID, product=fakes.PRODUCT)


class Clip10PageTests(Clip10Case):
    def test_the_page_loads_the_shared_screen(self):
        status, page, _ = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(b'src="/meta_clip10/ui.js"', page)
        self.assertIn(b'href="/meta_clip10/ui.css"', page)
        for path, mark in (("/meta_clip10/ui.js", b"MetaClip10"), ("/meta_clip10/ui.css", b"dialog.c10")):
            status, raw, _ = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn(mark, raw)
        for path in ("/meta_clip10/studio.py", "/meta_clip10/SOURCE.json", "/clip10.py"):
            self.assertEqual(self.request(path)[0], 404, path)
        self.assertEqual(self.request("/clip10/file?kind=final&job=" + "0" * 32)[0], 404)

    def test_only_video_templates_are_offered_and_products_follow_the_selection(self):
        self.plant(2, [item(), item(LEGACY_TID, formats=("square", "carousel"))])
        found = self.call("options", rowId=self.row)
        self.assertEqual([(t["id"], t["revision"], t["selected"]) for t in found["templates"]], [(TID, 1, True)])
        self.assertEqual(found["row"]["defaultChannel"], "ads")
        names = {p["key"]: p["name"] for p in core.read(self.project / "candidates.json")}
        self.assertEqual([p["name"] for p in found["products"]], [names[k] for k in self.keys])
        pictures = next(x for x in templates.library() if x["id"] == "hub_" + LEGACY_TID)
        self.assertEqual(pictures["directions"]["carousel"], CAROUSEL_TIP, "เทมเพลตโหมดภาพยังใช้ได้ตามเดิม")

    def test_the_product_photo_is_fetched_for_the_clip(self):
        pool = core.read(self.project / "candidates.json")
        for product in pool:
            product["image"] = "https://down-th.img.susercontent.com/file/sample"
        core.write(self.project / "candidates.json", pool)
        with patch("media.reference", lambda product, folder: (folder / "reference.jpg").write_bytes(JPEG)):
            self.assertTrue(all(p["hasPhoto"] for p in self.call("options", rowId=self.row)["products"]))
            job = self.call("create", rowId=self.row, templateId=TID, product=fakes.PRODUCT, productIndex=0)
        self.assertTrue(job["photo"]["has"])

    def test_summary_for_the_format_screen(self):
        self.assertEqual(clip10.summary(), {"templates": 1, "jobs": []})
        self.create()
        self.assertEqual(clip10.summary(), {"templates": 1, "jobs": [self.row]})
        self.plant(2, [item(formats=("square",))])
        self.assertEqual(clip10.summary()["templates"], 0)

    def test_the_revision_is_pinned_to_the_job(self):
        first = self.create()
        self.plant(2, [item(revision=2)])
        second = self.create()
        self.assertEqual(self.call("job", jobId=first["id"])["template"]["revision"], 1)
        self.assertEqual(second["template"]["revision"], 2)
        self.assertEqual(second["channel"], "ads")
        self.assertEqual(second["graphics"]["cta"], "กดดูรายละเอียด")

    def test_requests_from_other_pages_are_refused(self):
        status, _raw, _ = self.request("/action", {"op": "clip10", "clip": "options", "rowId": self.row}, origin=False)
        self.assertEqual(status, 403)
        self.assertIn("ไม่ถูกต้อง", self.call("options", 400, rowId="../..")["error"])


class MetaBrowserTests(unittest.TestCase):
    """Chrome โปรไฟล์ Meta อาจเป็นตัวเดียวกับที่งานโฆษณาใช้ จึงปิดได้เฉพาะเมื่อไม่มีหน้าอื่นค้าง"""

    def context(self, *urls):
        context = MagicMock()
        context.browser.contexts = [context]
        context.pages = [MagicMock(url=url) for url in urls]
        return context

    def closed(self, context):
        return context.browser.new_browser_cdp_session.return_value.send.call_args_list == [call("Browser.close")]

    def test_chrome_is_closed_only_when_nothing_else_is_open(self):
        alone = self.context("about:blank")
        clip10._close_if_unused(alone)
        self.assertTrue(self.closed(alone))
        shared = self.context("about:blank", "https://business.facebook.com/adsmanager/")
        clip10._close_if_unused(shared)
        self.assertFalse(shared.browser.new_browser_cdp_session.called)


@unittest.skipUnless(CAN_RENDER, "ต้องมี FFmpeg และ Playwright")
class Clip10FlowTests(Clip10Case):
    @classmethod
    def setUpClass(cls):
        cls.media_dir = Path(mkdtemp(prefix="clip10-ads-"))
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

    def files_of_the_project(self):
        return {p.name: p.read_bytes() for p in self.project.iterdir() if p.is_file()}

    def test_preview_and_download_without_touching_the_ad_project(self):
        before = self.files_of_the_project()
        job = self.ready_job()
        self.assertTrue(job["ready"], job["problems"])
        self.call("start", jobId=job["id"])
        job = self.settle(job["id"])
        self.assertEqual(job["state"], "done", job["error"])
        self.assertEqual(len(self.meta.sent), 1)
        self.assertEqual(self.lock_seen, [True], "ถือกุญแจเดียวกับตัวสร้างภาพของงานโฆษณา")
        self.assertFalse(studio.RENDER.locked())

        status, body, headers = self.request(f"/clip10/file?job={job['id']}&kind=final&download=1")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        out = self.root / "downloaded.mp4"
        out.write_bytes(body)
        info = clip_media.probe(clip10.studio().host.tools(), out)
        self.assertEqual((info["width"], info["height"]), (1080, 1920))
        self.assertTrue(info["video"] and info["audio"])
        self.assertAlmostEqual(info["videoDuration"], 10.0, delta=0.05)
        self.assertEqual(self.files_of_the_project(), before)

    def test_waits_while_the_ad_images_are_being_made(self):
        job = self.ready_job()
        with studio.RENDER:
            self.call("start", jobId=job["id"])
            job = self.settle(job["id"])
        self.assertEqual(job["state"], "failed")
        self.assertIn("สร้างภาพให้งานโฆษณา", job["error"])
        self.assertEqual(self.meta.sent, [])

    def test_without_a_meta_login_nothing_is_sent(self):
        job = self.ready_job()
        shutil.rmtree(self.root / "profiles")
        self.call("start", jobId=job["id"])
        job = self.settle(job["id"])
        self.assertEqual(job["state"], "failed")
        self.assertIn("Meta AI", job["error"])
        self.assertEqual(self.meta.sent, [])


if __name__ == "__main__":
    unittest.main()
