"""คลัง Template กลางใน Thaimart — id ใหม่ที่ไม่มีในโค้ดเดิมต้องไปถึงคำขอเขียนบทและแผนสร้างภาพจริง
งานที่ตรึงแล้วไม่เปลี่ยนเมื่อคลังออกรุ่นใหม่/ถอนรายการ · ไม่เรียก AI/Meta จริง (cli_json จำลอง)
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import build
import template_center
from central_fixture import LIBRARY, plant_library
from creative_plan import create_creative
from providers import APP, Provider
from render_plan import compile_render_plan
from template_catalog import account_key, validate

FIXTURE = APP.parent.parent / "tools" / "template-center" / "fixtures" / "morning-kitchen-reference.jpg"
JPEG = FIXTURE.read_bytes() if FIXTURE.exists() else (LIBRARY / "c0aee1000004.jpg").read_bytes()
SHA = hashlib.sha256(JPEG).hexdigest()
NEW_ID = "tpl_0123456789ab"
LEGACY_ID = "tpl_ba9876543210"


def central(tid, prompt, revision=1, legacy=()):
    payload = {"imagePrompt": prompt, "captionGuide": "เริ่มจากสถานการณ์ในครัว ตามด้วยข้อมูลจริงหนึ่งข้อ"}
    return {"id": tid, "revision": revision, "name": "ครัวเช้าวันหยุด", "category": "รีวิวของใช้ในบ้าน", "sortOrder": 100,
            "legacyIds": list(legacy), "checksum": validate.checksum(payload),
            "preview": {"assetId": "ast_" + "a" * 24, "sha256": SHA, "kind": "reference"}, "payload": payload}


def plant(root, release, items):
    """จำลองผลซิงก์ที่ตรวจแล้ว (ทางเดียวกับ client: put_asset → activate)"""
    cat = template_center.make(root)
    key = account_key(7)
    cat.store.set_account(key)
    cat.store.put_asset(key, SHA, JPEG)
    manifest = {"schemaVersion": 1, "program": "affiliate-link-post", "mode": "on", "releaseId": release, "items": items,
                "assets": [{"assetId": "ast_" + "a" * 24, "sha256": SHA, "mime": "image/jpeg", "bytes": len(JPEG),
                            "width": 1, "height": 1, "path": "/api/template-center/v1/catalog/affiliate-link-post/assets/ast_" + "a" * 24}]}
    validate.manifest(manifest, "affiliate-link-post")
    cat.store.activate(key, manifest, f'"e{release}"', 1.0)


class TemplateCenterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.provider = Provider(SimpleNamespace(root=self.root, snapshot=lambda: {"settings": {}}))

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, design, **extra):
        return dict(id="f" * 32, design=design, style="เพื่อนบอกต่อ", config={"custom": "", "rule": ""},
                    product={"name": "หม้อทอดไร้น้ำมัน", "price": 1290}, **extra)

    def test_without_sync_there_are_no_templates_but_styles_stay(self):
        base = json.loads((APP / "catalog.json").read_text(encoding="utf-8"))
        merged = self.provider.catalog()
        self.assertEqual(merged["templates"], base["templates"])
        self.assertEqual(merged["styles"], base["styles"])
        self.assertTrue(merged["center"]["usingFallback"])

    def test_new_central_id_and_legacy_replacement_in_catalog(self):
        plant(self.root, 3, [central(LEGACY_ID, "ฉากซานต้ารุ่นใหม่", legacy=["c0aee1000004"]), central(NEW_ID, "จัดสินค้าบนเคาน์เตอร์ไม้ในครัว")])
        templates = self.provider.catalog()["templates"]
        ids = [t["id"] for t in templates]
        self.assertEqual(ids, ["c0aee1000004", NEW_ID, "local-agate-pov-30"])
        replaced = next(t for t in templates if t["id"] == "c0aee1000004")
        self.assertEqual((replaced["prompt"], replaced["centralId"]), ("ฉากซานต้ารุ่นใหม่", LEGACY_ID),
                         "รายการที่แทนของเดิมใช้ id เดิม — Flow ที่เลือกไว้ได้เนื้อหาใหม่โดยไม่ต้องย้ายข้อมูล")
        new = next(t for t in templates if t["id"] == NEW_ID)
        self.assertEqual(new["preview"], f"/template-center/preview/{NEW_ID}.jpg")
        self.assertEqual(template_center.preview_file(self.provider.center, new["preview"]).read_bytes(), JPEG)
        self.assertIsNone(template_center.preview_file(self.provider.center, "/template-center/preview/../x.jpg"))

    def test_new_id_reaches_creative_request_and_render_plan(self):
        plant(self.root, 1, [central(NEW_ID, "จัดสินค้าบนเคาน์เตอร์ไม้ในครัว แสงหน้าต่างนุ่มจากซ้าย")])
        t = self.task(NEW_ID, templatePin=self.provider.pin_template(NEW_ID))
        folder = self.root / "tasks" / t["id"]
        seen = {}

        def fake_ai(request, _folder):
            seen.update(request)
            return {"headline": "ชี้เป้าหม้อทอดตัวนี้", "caption": "เพื่อนบอกต่อ หม้อทอดไร้น้ำมัน ราคา 1290 บาท ลิงก์ในคอมเมนต์", "prompt": "วางสินค้า"}

        template = self.provider.task_template(t)
        try:
            create_creative(t, template, {"name": "เพื่อนบอกต่อ", "text": "ใครกำลังหา{สินค้า} ลองดูตัวนี้"}, fake_ai, folder)
        except (ValueError, RuntimeError):
            pass  # ผลจาก AI จำลองอาจไม่ผ่านกฎข้อความ — สิ่งที่ตรวจคือคำขอที่ส่งออกไป
        self.assertEqual(seen["template"]["id"], NEW_ID)
        self.assertIn("เคาน์เตอร์ไม้ในครัว", seen["template"]["prompt"])
        self.assertIn("สถานการณ์ในครัว", seen["template"]["captionGuide"])
        plan_file = json.loads((folder / "creative-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan_file["template"]["prompt"], seen["template"]["prompt"], "หลักฐานคำขอถูกบันทึกในโฟลเดอร์งาน")

        t["creative"] = {"headline": "ชี้เป้าหม้อทอดตัวนี้", "caption": "ข้อความ"}  # ผลขั้นเขียนบทที่ผ่านแล้ว
        (folder / "reference.jpg").write_bytes(JPEG)
        image = self.provider.template_reference(template, folder)
        self.assertEqual(image.read_bytes(), JPEG, "ภาพอ้างอิงตอนเรนเดอร์มาจากภาพที่ตรึงไว้")
        plan = compile_render_plan(t, template, folder / "reference.jpg", image)
        self.assertIn("เคาน์เตอร์ไม้ในครัว", plan["prompt"])
        self.assertEqual(plan["templateId"], NEW_ID)

    def test_custom_caption_overrides_central_caption_guide(self):
        plant(self.root, 1, [central(NEW_ID, "จัดสินค้าบนเคาน์เตอร์ไม้")])
        t = self.task(NEW_ID, templatePin=self.provider.pin_template(NEW_ID))
        t["config"]["custom"] = "เขียนแบบสั้น ๆ ของฉันเอง"
        seen = {}
        try:
            create_creative(t, self.provider.task_template(t), {}, lambda r, f: seen.update(r) or {}, self.root / "c")
        except (ValueError, RuntimeError, KeyError, TypeError):
            pass
        self.assertNotIn("captionGuide", seen["template"])

    def test_pinned_task_keeps_revision_after_new_revision_and_withdrawal(self):
        plant(self.root, 1, [central(NEW_ID, "ฉบับแรก")])
        old = self.task(NEW_ID, templatePin=self.provider.pin_template(NEW_ID))
        plant(self.root, 2, [central(NEW_ID, "ฉบับสอง", revision=2)])
        new = self.task(NEW_ID, templatePin=self.provider.pin_template(NEW_ID))
        self.assertEqual(self.provider.task_template(old)["prompt"], "ฉบับแรก", "งานเดิมคงเวอร์ชันเดิม")
        self.assertEqual(self.provider.task_template(new)["prompt"], "ฉบับสอง", "งานใหม่ใช้เวอร์ชันใหม่")
        plant(self.root, 3, [])
        self.assertEqual(self.provider.task_template(old)["prompt"], "ฉบับแรก", "ถอนรายการแล้วงานที่ตรึงไว้ยังทำต่อได้")
        self.assertTrue(Path(old["templatePin"]["previewFile"]).is_file())
        with self.assertRaisesRegex(ValueError, "ถูกถอน"):
            self.provider.task_template(self.task(NEW_ID))
        self.assertNotIn(NEW_ID, [t["id"] for t in self.provider.catalog()["templates"]], "ถอนแล้วหายจากหน้าสร้างใหม่")

    def test_task_without_pin_is_pinned_at_creative_and_render_uses_it(self):
        from unittest.mock import patch
        import creative_plan
        plant(self.root, 1, [central(NEW_ID, "ฉบับแรก")])
        seen = []
        t = dict(self.task(NEW_ID), stage="creative", config={"tm": "a" * 32, "fb": "b" * 32, "ai": "c" * 32, "custom": "", "rule": ""})
        state = {"accounts": [{"id": "a" * 32}, {"id": "b" * 32}, {"id": "c" * 32}]}
        with patch.object(creative_plan, "create_creative", lambda task, template, *a: seen.append(template) or {"headline": "h"}):
            result = self.provider._perform(t, state)
        self.assertEqual((seen[0]["prompt"], result["templatePin"]["revision"]), ("ฉบับแรก", 1))
        plant(self.root, 2, [central(NEW_ID, "ฉบับสอง", revision=2)])
        self.assertEqual(self.provider.task_template(dict(t, **result))["prompt"], "ฉบับแรก", "ขั้นเรนเดอร์ใช้ชุดที่ตรึงตอนเขียนบท")

    def test_tampered_pinned_image_is_refused(self):
        plant(self.root, 1, [central(NEW_ID, "ฉบับแรก")])
        t = self.task(NEW_ID, templatePin=self.provider.pin_template(NEW_ID))
        Path(t["templatePin"]["previewFile"]).write_bytes(bytes([0xFF, 0xD8, 0xFF]) + b" tampered")
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            self.provider.template_reference(self.provider.task_template(t), self.root)

    def test_pinned_preview_outside_cache_is_refused(self):
        outside = self.root / "elsewhere.jpg"
        outside.write_bytes(JPEG)
        with self.assertRaisesRegex(RuntimeError, "ตรึงไว้"):
            self.provider.template_reference({"previewFile": str(outside), "preview": ""}, self.root)

    def bundled_pin(self):
        return {"designId": "c0aee1000004", "source": "bundled", "templateId": "c0aee1000004", "name": "เดิม",
                "prompt": "ฉากเดิม", "preview": "assets/c0aee1000004.jpg"}

    def test_job_left_from_a_version_with_bundled_images_uses_the_server_image(self):
        t = self.task("c0aee1000004", templatePin=self.bundled_pin())
        template = self.provider.task_template(t)
        self.assertEqual(template["prompt"], "ฉากเดิม")
        self.assertFalse(self.provider.pin_usable(t["templatePin"]), "ไฟล์ภาพที่เคยแถมไม่มีแล้ว")
        with self.assertRaisesRegex(RuntimeError, "Server"):
            self.provider.template_reference(template, self.root)
        plant_library(self.root)
        self.assertEqual(self.provider.template_reference(template, self.root).read_bytes(), (LIBRARY / "c0aee1000004.jpg").read_bytes())

    def test_old_or_empty_cache_is_not_proof_that_a_template_was_withdrawn(self):
        plant(self.root, 0, [])
        self.assertFalse(self.provider.template_state()["synced"], "cache ว่างจาก 0.1.3")
        plant(self.root, 1, [central(NEW_ID, "รุ่น 1")])
        self.assertFalse(self.provider.template_state()["synced"], "cache ข้อมูลรุ่น 1")
        plant_library(self.root)
        self.assertTrue(self.provider.template_state()["synced"])

    def test_album_template_sends_only_the_clean_first_cell_as_reference(self):
        from PIL import Image
        plant_library(self.root)
        album_template = next(t for t in self.provider.catalog()["templates"] if t.get("photoFormat") == "album")
        self.assertIn(album_template["id"], self.provider.template_state()["album"])
        pin = self.provider.pin_template(album_template["id"])
        self.assertEqual((pin["photoFormat"], len(pin["albumScenes"])), ("album", 3))
        template = self.provider.task_template(self.task(album_template["id"], templatePin=pin))
        with Image.open(self.provider.template_reference(template, self.root)) as image:
            self.assertEqual(image.size, (529, 388))

    def test_packaged_files_import_client_without_repo(self):
        files = list(build.files())
        names = {p.relative_to(build.ROOT).as_posix() for p in files}
        for needed in ("template_center.py", "template_catalog/__init__.py", "template_catalog/client.py", "template_catalog/SOURCE.json"):
            self.assertIn(needed, names)
        target = self.root / "installed" / build.SLUG
        for p in files:
            dest = target / p.relative_to(build.ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dest)
        code = ("import sys; sys.path[:]=[p for p in sys.path if 'content-scheduler-extension' not in p]+['.'];"
                "import template_center, template_catalog; c=template_center.make('data');"
                "print(template_catalog.VERSION, c.server, c.status()['usingFallback'])")
        out = subprocess.run([sys.executable, "-c", code], cwd=target, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("https://be-production-0eef4.up.railway.app True", out.stdout)


if __name__ == "__main__":
    unittest.main()
