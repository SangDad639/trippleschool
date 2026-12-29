"""คลัง Template กลางใน Shopee Affiliate Auto — แนวคลิปที่ไม่มีในโค้ด (ไม่อยู่ใน CLIP_STYLES) ต้องใช้ได้ทั้ง
Flow และหน้าทดลอง และส่ง scene/presenter/motion/hook/videoPrompt ถึงคำขอเขียนบทจริง · Codex จำลองเท่านั้น
"""
import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import capabilities
import creative_plan
import template_center
from providers import APP, Provider
from steps import creative as creative_step
from template_catalog import SyncError, account_key, validate
from test_creative import FakeCodex, answer, task

JPEG = (APP / "assets" / "c0aee3000020.jpg").read_bytes()
SHA = hashlib.sha256(JPEG).hexdigest()
NEW = "tpl_5a5a5a5a5a5a"
REVIEW_REPLACEMENT = "tpl_7e7e7e7e7e7e"


def style(tid, hook="เปิดด้วยคำถามสั้น ๆ เกี่ยวกับงานในครัว", revision=1, legacy=()):
    payload = {"scene": "ครัวบ้านช่วงเช้า เคาน์เตอร์ไม้ แสงเข้าจากซ้าย", "presenter": "ผู้ใหญ่สาธิตด้วยมือ เล่าเหมือนเพื่อนแนะนำ",
               "motion": "เริ่มจากภาพกว้าง ตัดเข้าใกล้มือที่กำลังสาธิต", "hook": hook,
               "videoPrompt": "วิดีโอแนวตั้ง 9:16 ใช้สินค้าอ้างอิงชิ้นเดิมตลอด", "scriptGuide": "หนึ่งประเด็นต่อช่วง",
               "captionGuide": "เล่าประโยชน์ที่ยืนยันได้"}
    return {"id": tid, "revision": revision, "name": "ครัวเช้าวันหยุด", "category": "รีวิวของใช้ในบ้าน", "sortOrder": 100,
            "legacyIds": list(legacy), "checksum": validate.checksum(payload),
            "preview": {"assetId": "ast_" + "b" * 24, "sha256": SHA, "kind": "reference"}, "payload": payload}


def video_style(tid, legacy=()):
    item = style(tid, legacy=legacy)
    item["payload"]["video"] = dict(seconds=30, exampleAssetId="ast_" + "c" * 24,
                                    systemPrompt="สาธิตสินค้า", titleStyle="ตัวหนา", wordingStyle="ตรงประเด็น")
    item["checksum"] = validate.checksum(item["payload"])
    return item


def plant(root, release, items, schema=1):
    center = template_center.make(root)
    key = account_key(11)
    center.store.set_account(key)
    center.store.put_asset(key, SHA, JPEG)
    manifest = {"schemaVersion": schema, "program": "shopee-affiliate-auto", "mode": "on", "releaseId": release, "items": items,
                "assets": [{"assetId": "ast_" + "b" * 24, "sha256": SHA, "mime": "image/jpeg", "bytes": len(JPEG), "width": 1,
                            "height": 1, "path": "/api/template-center/v1/catalog/shopee-affiliate-auto/assets/ast_" + "b" * 24}]}
    validate.manifest(manifest, "shopee-affiliate-auto")
    center.store.activate(key, manifest, f'"r{release}"', 1.0)


class ShopeeTemplateCenterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.provider = Provider(SimpleNamespace(root=self.root))
        self.folder = self.root / "tasks" / ("a" * 32)

    def step_provider(self, codex):
        return Mock(engine=SimpleNamespace(root=self.root), creative_ai=codex, catalog=self.provider.catalog)

    def test_no_templates_before_first_sync_except_saved_job_compatibility(self):
        catalog = self.provider.catalog()
        self.assertEqual(catalog["templates"], [])
        templates = catalog["legacyTemplates"]
        self.assertEqual([t["id"] for t in templates],
                         ["authentic", "review", "feature-demo", "ugc-quick-review", "showroom-host", "minimal", "warehouse", "product-curation"])
        self.assertEqual(templates[1]["scene"], creative_plan.CLIP_STYLES["review"]["scene"])

    def test_published_list_excludes_unrelated_local_styles_and_keeps_legacy_rows(self):
        plant(self.root, 1, [style(NEW)])
        catalog = self.provider.catalog()
        self.assertEqual([t["id"] for t in catalog["templates"]], [NEW])
        self.assertIn("review", self.provider.template_state()["ids"])
        self.assertTrue(all(not t["preview"] for t in catalog["legacyTemplates"]))
        plant(self.root, 2, [])
        self.assertEqual(self.provider.catalog()["templates"], [])

    def test_synced_list_keeps_published_order_when_it_replaces_a_local_style(self):
        plant(self.root, 1, [style(NEW), style(REVIEW_REPLACEMENT, legacy=["review"])])
        catalog = self.provider.catalog()
        self.assertEqual([t["id"] for t in catalog["templates"]], [NEW, "review"])
        self.assertNotIn("review", [t["id"] for t in catalog["legacyTemplates"]])
        self.assertEqual(catalog["templates"][1]["preview"], f"/api/template-preview?id={REVIEW_REPLACEMENT}")

    def test_single_duration_is_in_the_request_and_checked(self):
        t = task(designs=["review"])
        template = dict(id="review", scene="ครัว", presenter="คน", lengths=[20])
        creative_plan.ensure_style_set(t, dict(templates=[template]), self.folder)
        request = creative_plan.build_request(t, {})
        self.assertEqual(request["length"], 20)
        self.assertEqual(request["enabledStyles"][0]["lengths"], [20])
        self.assertTrue(creative_plan.check(answer(10), t)[1])
        self.assertFalse(creative_plan.check(answer(20), t)[1])

    def test_new_style_id_reaches_the_real_script_request_and_is_accepted(self):
        plant(self.root, 1, [style(NEW)])
        self.assertNotIn(NEW, creative_plan.CLIP_STYLES)
        codex = FakeCodex(answer(style=NEW))
        result = creative_step.perform(self.step_provider(codex), task(designs=["review", NEW]), {}, "creative")
        self.assertEqual(result["creative"]["style"], NEW, "AI เลือกแนวใหม่ได้และผ่านตัวตรวจ")
        self.assertEqual(result["creative"]["styleName"], "ครัวเช้าวันหยุด")
        sent = next(s for s in codex.requests[0]["enabledStyles"] if s["id"] == NEW)
        for key in ("scene", "presenter", "motion", "hook", "videoPrompt", "scriptGuide", "captionGuide"):
            self.assertTrue(sent[key], key)
        self.assertIn("motion and videoPrompt", codex.requests[0]["task"])
        self.assertEqual([s["id"] for s in result["styleSet"]["styles"]], ["review", NEW], "ชุดตัวเลือกถูกตรึงกลับไปกับงาน")
        self.assertTrue((self.folder / "style-set.json").is_file())

    def test_frozen_set_survives_new_revision_and_withdrawal(self):
        plant(self.root, 1, [style(NEW, hook="ฮุกฉบับแรก")])
        t = task(designs=[NEW])
        creative_plan.ensure_style_set(t, self.provider.catalog(), self.folder)
        plant(self.root, 2, [style(NEW, hook="ฮุกฉบับสอง", revision=2)])
        retry = FakeCodex(answer(style=NEW))
        creative_plan.create_creative(dict(task(designs=[NEW])), self.provider.catalog(), retry, self.folder)
        self.assertEqual(retry.requests[0]["enabledStyles"][0]["hook"], "ฮุกฉบับแรก", "retry ใช้ชุดที่ตรึงไว้ ไม่ใช่รุ่นใหม่")
        plant(self.root, 3, [])
        kept = creative_plan.saved(task(designs=[NEW]), self.folder)
        self.assertEqual(kept["style"], NEW, "ถอนแล้ว บทที่ทำไว้ของงานเดิมยังผ่านการตรวจ")
        edited = creative_plan.accept_edit(task(designs=[NEW]), dict(kept, scene="ครัวโทนอุ่น"), self.folder)
        self.assertEqual(edited["scene"], "ครัวโทนอุ่น")
        self.assertNotIn(NEW, [x["id"] for x in self.provider.catalog()["templates"]], "หายจากหน้าสร้างใหม่")
        fresh = self.root / "tasks" / ("b" * 32)
        stopped = creative_step.perform(self.step_provider(FakeCodex()), dict(task(designs=[NEW]), id="b" * 32), {}, "creative")
        self.assertTrue(stopped["stop"])
        self.assertIn("ถูกถอน", stopped["note"], "ไม่เลือกแนวอื่นแทนเงียบ ๆ")
        self.assertFalse((fresh / "creative.json").exists())

    def test_catalog_unavailable_retries_instead_of_freezing_a_partial_set(self):
        t = task(designs=["review", NEW])   # ยังไม่เคยซิงก์: คลังกลางใช้ไม่ได้ (usingFallback)
        waiting = creative_step.perform(self.step_provider(FakeCodex()), t, {}, "creative")
        self.assertEqual(waiting["wait"], creative_step.STYLES_WAIT, "รอ ไม่ใช่ข้อผิดพลาด และไม่ถาม AI")
        self.assertFalse((self.folder / "style-set.json").exists(), "ไม่ตรึงชุดที่ขาดแนวกลางไว้ถาวร")
        plant(self.root, 1, [style(NEW)])
        codex = FakeCodex(answer(style=NEW))
        result = creative_step.perform(self.step_provider(codex), task(designs=["review", NEW]), {}, "creative")
        self.assertEqual(result["creative"]["style"], NEW, "คลังกลับมาแล้วงานเดิมทำต่อได้")

    def test_flow_selection_change_freezes_again(self):
        plant(self.root, 1, [style(NEW)])
        t = task(designs=["review"])
        creative_plan.ensure_style_set(t, self.provider.catalog(), self.folder)
        t2 = task(designs=["review", NEW])
        self.assertEqual([s["id"] for s in creative_plan.ensure_style_set(t2, self.provider.catalog(), self.folder)["styles"]],
                         ["review", NEW])

    def test_legacy_replacement_keeps_old_id_for_existing_rows(self):
        plant(self.root, 1, [style(REVIEW_REPLACEMENT, hook="ฮุกใหม่ของแนวถือสินค้า", legacy=["review"])])
        review = next(x for x in self.provider.catalog()["templates"] if x["id"] == "review")
        self.assertEqual((review["centralId"], review["hook"]), (REVIEW_REPLACEMENT, "ฮุกใหม่ของแนวถือสินค้า"))
        codex = FakeCodex(answer())
        creative_step.perform(self.step_provider(codex), task(), {}, "creative")
        self.assertEqual(codex.requests[0]["enabledStyles"][0]["hook"], "ฮุกใหม่ของแนวถือสินค้า")

    def signed_in(self):
        self.provider.center.credentials = lambda: dict(token="t", device_id="d", user_id=11)
        return self.provider.center

    def test_each_state_of_the_server_list_has_its_own_words(self):
        def said(**status):
            base = dict(loggedIn=True, releaseId=None, items=0, usingFallback=True)
            return template_center.described(SimpleNamespace(status=lambda: {**base, **status}))
        saved = dict(releaseId=4, items=9, usingFallback=False)
        cases = (
            ("never", {}, "ยังไม่เคยดึง"), ("signedOut", dict(loggedIn=False), "เข้าสู่ระบบ Triple School"),
            ("offline", dict(lastErrorCode="NETWORK", lastError="x"), "ตรวจอินเทอร์เน็ต"),
            ("down", dict(lastErrorCode="HTTP", lastError="503"), "ยังตอบไม่ได้"),
            ("badData", dict(lastErrorCode="INVALID", lastError="x"), "ไม่ครบ"),
            ("denied", dict(revoked=True), "ยังไม่มีสิทธิ์"), ("off", dict(releaseId=4), "ปิดคลัง"),
            ("ready", saved, "รุ่น 4 · 9 แนว"), ("offline", dict(saved, lastErrorCode="NETWORK", lastError="x"), "รุ่น 4 ไปก่อน"),
        )
        for state, status, words in cases:
            with self.subTest(state=state, **status):
                found = said(**status)
                self.assertEqual(found["state"], state)
                self.assertIn(words, found["text"])
                if state != "ready":
                    used = "ยังไม่มีรายการจากเซิร์ฟเวอร์" if found["usingFallback"] else "แนวที่บันทึกไว้ในเครื่อง"
                    self.assertIn(used, found["text"], "says what is used meanwhile")

    def test_a_server_that_cannot_be_reached_leaves_the_saved_copy_in_use(self):
        plant(self.root, 1, [style(NEW)])
        center = self.signed_in()
        self.assertEqual(self.provider.catalog()["center"]["state"], "ready")
        with patch.object(center, "_request", side_effect=SyncError("เชื่อมต่อ Server ไม่ได้", "NETWORK")):
            result = self.provider.sync_catalog()
        self.assertEqual((result["center"]["ok"], result["added"], result["status"]["state"]), (False, [], "offline"))
        self.assertIn("แนวที่บันทึกไว้ในเครื่อง รุ่น 1", result["status"]["text"])
        self.assertIn(NEW, [t["id"] for t in self.provider.catalog()["templates"]])

    def test_a_sync_says_which_styles_are_new(self):
        plant(self.root, 1, [style(NEW)])
        center = self.signed_in()
        later = [style(NEW), style(REVIEW_REPLACEMENT)]
        with patch.object(center, "sync", side_effect=lambda manual: plant(self.root, 2, later) or dict(ok=True)):
            self.assertEqual(self.provider.sync_catalog()["added"], ["ครัวเช้าวันหยุด"])
            self.assertEqual(self.provider.sync_catalog()["added"], [])

    def test_preview_route_and_capabilities(self):
        plant(self.root, 1, [style(NEW)])
        item = next(x for x in self.provider.catalog()["templates"] if x["id"] == NEW)
        self.assertEqual(item["preview"], f"/api/template-preview?id={NEW}")
        self.assertEqual(template_center.preview_file(self.provider.center, NEW).read_bytes(), JPEG)
        self.assertIsNone(template_center.preview_file(self.provider.center, "../../etc"))
        self.assertTrue(capabilities.production()["syncCatalog"]["on"])
        self.assertTrue(capabilities.development()["syncCatalog"]["on"])

    def test_catalog_refresh_runs_in_settings_only_without_starting_queue(self):
        import start
        server = SimpleNamespace(engine=self.provider.engine, account=Mock(), ui_only=True)
        server.engine.provider, server.engine.closed = self.provider, Mock()
        with patch("template_catalog.start_background") as background, patch.object(start.threading, "Thread"):
            start.start_workers(server)
            background.assert_called_once_with(self.provider.center, stop=server.engine.closed)
            background.reset_mock()
            self.provider.MODE = "simulation"
            start.start_workers(server)
            background.assert_not_called()

    def test_package_carries_client_and_imports_without_repo(self):
        sys.path.insert(0, str(APP / "tools"))
        import package
        files, problems = package.collect()
        self.assertEqual(problems, [])
        for needed in ("template_center.py", "features/templates.py", "template_catalog/client.py", "template_catalog/SOURCE.json"):
            self.assertIn(needed, files)
        self.assertEqual(package.scan({k: v for k, v in files.items() if k.startswith("template_catalog/")}), [])
        target = self.root / "installed"
        for rel in ("template_center.py", *[k for k in files if k.startswith("template_catalog/")]):
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(files[rel], target / rel)
        code = ("import sys; sys.path[:]=[p for p in sys.path if 'content-scheduler-extension' not in p]+['.'];"
                "import template_center; c=template_center.make('data'); print(c.program, c.status()['usingFallback'])")
        out = subprocess.run([sys.executable, "-c", code], cwd=target, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("shopee-affiliate-auto True", out.stdout)


if __name__ == "__main__":
    unittest.main()
