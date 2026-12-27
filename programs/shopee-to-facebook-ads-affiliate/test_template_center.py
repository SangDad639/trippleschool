"""คลัง Template กลางใน Shopee to Facebook Ads — แม่แบบ/แคปชัน id ใหม่ต้องไปถึงคำขอวางภาพ prompt ภาพ และแคปชันจริง
index แคปชันเดิมไม่เลื่อน · งานซ้ำหลังซิงก์ไม่เลือกตัวอื่นแทนเงียบ ๆ · ไม่แตะ library/ ของลูกค้า · โหมด sample / agent จำลองเท่านั้น
"""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import build
import core
import studio
import template_center
import templates
import workflow
from template_catalog import TemplateCatalog, account_key, validate

JPEG = (Path(__file__).resolve().parent / "library" / "c0aee1000001.jpg").read_bytes()
SHA = hashlib.sha256(JPEG).hexdigest()
TID = "tpl_c0ffee000001"
HUB = "hub_" + TID
LEGACY_TID = "tpl_c0ffee000002"
SQUARE_TIP = "ภาพเดี่ยว จัดสินค้าไว้กลางภาพและเว้นพื้นที่หัวข้อ"
CAROUSEL_TIP = "สี่ภาพเรียงจากสินค้าเต็มชิ้น รายละเอียด การใช้ และภาพสรุป"
PATTERN = "กำลังมองหา{สินค้า}ไว้ใช้ในครัว ลองดูรายละเอียดที่ร้านได้เลย"
CAPTION_TITLES = ["เพื่อนบอกต่อ", "นำด้วยราคา", "ชวนเปรียบเทียบ", "ตั้งคำถาม", "ชี้เป้าโปร",
                  "สั้นตรงประเด็น", "เล่าเรื่อง", "เช็กลิสต์", "ไอเดียของขวัญ", "ชวนลงมือ"]


def item(tid=TID, legacy=(), formats=("square", "carousel", "video"), revision=1):
    tips = {"square": SQUARE_TIP, "carousel": CAROUSEL_TIP, "video": "สาธิตสั้นในครัว"}
    payload = {"description": "ฉากครัวโทนครีม แสงเช้า สินค้าเด่น", "palette": ["#FFF1D6", "#805133"], "angle": 0,
               "formats": list(formats), "directions": {f: tips[f] for f in formats}, "captionPattern": PATTERN}
    return {"id": tid, "revision": revision, "name": "ครัวเช้าวันหยุด", "category": "รีวิวของใช้ในบ้าน", "sortOrder": 100,
            "legacyIds": list(legacy), "checksum": validate.checksum(payload),
            "preview": {"assetId": "ast_" + "c" * 24, "sha256": SHA, "kind": "reference"}, "payload": payload}


class AdsTemplateCenter(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.center = TemplateCatalog(template_center.PROGRAM, self.root / "tc", None, track_account=False)
        for p in (patch.object(core, "DATA", self.root), patch.object(templates, "LIB", self.root / "library"),
                  patch.object(template_center, "_center", self.center)):
            p.start()
            self.addCleanup(p.stop)
        (self.root / "library").mkdir()
        self.plant(1, [item()])

    def plant(self, release, items):
        key = account_key("owner@test.local")
        self.center.store.set_account(key)
        self.center.store.put_asset(key, SHA, JPEG)
        manifest = {"schemaVersion": 1, "program": template_center.PROGRAM, "mode": "on", "releaseId": release, "items": items,
                    "assets": [{"assetId": "ast_" + "c" * 24, "sha256": SHA, "mime": "image/jpeg", "bytes": len(JPEG), "width": 1,
                                "height": 1, "path": f"/api/template-center/v1/catalog/{template_center.PROGRAM}/assets/ast_" + "c" * 24}]}
        validate.manifest(manifest, template_center.PROGRAM)
        self.center.store.activate(key, manifest, f'"a{release}"', 1.0)

    def wizard(self):
        d = studio.create({"mode": "sample", "keyword": "เครื่องใช้ไฟฟ้า", "wizard": True})
        studio.run(d, "search")
        keys = [p["key"] for p in core.read(d / "candidates.json")[:2]]
        return d, dict(keys=keys, budget=200, account="sample", page="test", formats=["square", "carousel"],
                       styles=dict(square=HUB, carousel=HUB), captions=[0, HUB], per_ad=True)

    def test_library_keeps_everything_and_adds_hub_template(self):
        lib = templates.library()
        ids = [x["id"] for x in lib]
        self.assertEqual(ids[:5], ["0", "1", "2", "3", "4"], "สไตล์ในโค้ดยังอยู่ครบ")
        hub = lib[-1]
        self.assertEqual((hub["id"], hub["formats"], hub["directions"]["square"]), (HUB, ["square", "carousel", "video"], SQUARE_TIP))
        self.assertTrue(hub["preview"] and hub["hub"])
        self.assertEqual(list((self.root / "library").iterdir()), [], "ไม่เขียนอะไรลง library/ ของลูกค้า")
        self.assertEqual(template_center.preview_file(f"/hub-preview/{TID}.jpg").read_bytes(), JPEG)
        self.assertIsNone(template_center.preview_file("/hub-preview/../../x.jpg"))

    def test_legacy_replacement_keeps_old_id(self):
        self.plant(2, [item(LEGACY_TID, legacy=["0"])])
        zero = next(x for x in templates.library() if x["id"] == "0")
        self.assertEqual((zero["centralId"], zero["description"]), (LEGACY_TID, "ฉากครัวโทนครีม แสงเช้า สินค้าเด่น"))

    def test_hub_template_and_caption_reach_prompts_and_ad_captions(self):
        d, settings = self.wizard()
        workflow.configure(d, settings)
        job = core.read(d / "job.json")
        self.assertEqual(job["captions"][0], 0)
        self.assertEqual(job["captions"][1], {"id": HUB, "title": "ครัวเช้าวันหยุด", "text": PATTERN, "revision": 1},
                         "แคปชันกลางถูกตรึงไว้ในงาน")
        self.assertEqual(job["theme"]["square"]["id"], HUB)
        plan = workflow.plan_selected(d, job, studio.agent)
        for p in plan["sets"]:
            self.assertEqual(p["theme"]["square"]["id"], HUB)
            self.assertIn(SQUARE_TIP, p["prompts"][0], "คำแนะนำภาพเดี่ยวอยู่ใน prompt ภาพจริง")
            self.assertTrue(all(CAROUSEL_TIP in t for t in p["prompts"][1:5]), "คำแนะนำภาพชุดอยู่ทุกภาพของชุด")
        captions = [ad["caption"] for p in plan["sets"] for ad in p["ads"]]
        names = [p["name"] for p in core.read(d / "candidates.json")[:2]]
        self.assertTrue(any(c.startswith("กำลังมองหา") and any(n in c for n in names) for c in captions), captions)

    def test_agent_request_carries_per_format_guidance(self):
        d, settings = self.wizard()
        workflow.configure(d, settings)
        job = dict(core.read(d / "job.json"), mode="codex")
        seen = {}

        class Stop(Exception):
            pass

        def agent(_d, _job, _stage, request):
            seen.update(request)
            raise Stop()
        with self.assertRaises(Stop):
            workflow.plan_selected(d, job, agent)
        for direction in seen["directions"].values():
            self.assertIn(SQUARE_TIP, direction["styles"]["square"])
            self.assertIn(CAROUSEL_TIP, direction["styles"]["carousel"])

    def test_formats_are_respected(self):
        self.plant(2, [item(formats=("square",))])
        d, settings = self.wizard()
        with self.assertRaisesRegex(ValueError, "เทมเพลต"):
            workflow.configure(d, settings)
        workflow.configure(d, dict(settings, styles=dict(square=HUB, carousel="2")))

    def test_caption_indices_never_shift(self):
        self.assertEqual([t for t, _ in templates.CAPTIONS], CAPTION_TITLES, "ตารางแคปชันเดิมคงที่ — เพิ่มแคปชันกลางไม่เลื่อน index")
        self.assertEqual(templates.resolve_captions([4, HUB, 4]), [4, templates.resolve_captions([HUB])[0]])
        for bad in ([10], ["hub_tpl_000000000000"], ["0"], [True]):
            with self.assertRaises(ValueError, msg=bad):
                templates.resolve_captions(bad)
        self.assertEqual(templates.caption_text(1), templates.CAPTIONS[1])

    def test_repeat_job_after_sync_narrows_or_pauses_never_swaps(self):
        d, settings = self.wizard()
        workflow.configure(d, dict(settings, styles=dict(square=[HUB, "0"], carousel=[HUB])))
        first = core.read(d / "job.json")
        workflow.configure(d, dict(settings, styles=dict(square=[HUB, "0"], carousel=["2"]), captions=[0, HUB]))
        job = core.read(d / "job.json")
        self.plant(2, [])  # ถอนรายการกลาง
        same, note = templates.still_available(first)
        self.assertIn("carousel", note, "ภาพชุดเหลือแต่แม่แบบที่ถูกถอน → พักรอบนี้พร้อมบอกเหตุผล")
        with self.assertRaisesRegex(ValueError, "เทมเพลต"):
            workflow.configure(d, dict(settings, styles=dict(square=[HUB], carousel=["2"])))  # เลือกใหม่ไม่ได้แล้ว
        narrowed, note = templates.still_available(job)
        self.assertEqual(note, "")
        self.assertEqual([o["id"] for o in narrowed["theme_options"]["square"]], ["0"], "เหลือเฉพาะที่ผู้ใช้เลือกไว้")
        self.assertEqual(narrowed["captions"], [0])
        only_hub = dict(job, captions=[job["captions"][1]], custom="")
        self.assertIn("แคปชัน", templates.still_available(only_hub)[1])
        self.assertEqual(templates.resolve_captions([HUB], job["captions"])[0]["text"], PATTERN,
                         "แก้งานเดิมที่ตรึงแคปชันที่ถูกถอนแล้วยังบันทึกได้")
        with self.assertRaises(ValueError):
            templates.resolve_captions([HUB], [])

    def test_build_carries_client_and_imports_without_repo(self):
        files = list(build.files())
        names = {p.relative_to(build.ROOT).as_posix() for p in files}
        for needed in ("template_center.py", "template_catalog/client.py", "template_catalog/SOURCE.json"):
            self.assertIn(needed, names)
        target = self.root / "installed"
        for p in files:
            if p.name in ("template_center.py",) or p.parent.name == "template_catalog":
                dest = target / p.relative_to(build.ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, dest)
        code = ("import sys; sys.path[:]=[p for p in sys.path if 'content-scheduler-extension' not in p]+['.'];"
                "import template_catalog; c=template_catalog.TemplateCatalog('shopee-to-facebook-ads-affiliate','data',None);"
                "print(c.program, c.status()['usingFallback'])")
        out = subprocess.run([sys.executable, "-c", code], cwd=target, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("shopee-to-facebook-ads-affiliate True", out.stdout)


if __name__ == "__main__":
    unittest.main()
