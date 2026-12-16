import base64
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import core
import ledger
import sample
import scaling
import start
import studio
import templates
import workflow


class Wizard(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for attr in [
            patch.object(core, "DATA", self.root),
            patch.object(templates, "LIB", self.root / "library"),
        ]:
            attr.start()
            self.addCleanup(attr.stop)
        self.d = studio.create(
            {"mode": "sample", "keyword": "เครื่องใช้ไฟฟ้า", "wizard": True}
        )
        studio.run(self.d, "search")
        self.candidates = core.read(self.d / "candidates.json")
        self.settings = dict(
            keys=[p["key"] for p in self.candidates[:10]],
            budget=800,
            account="sample",
            page="test",
            formats=list(core.FORMATS),
            styles=dict(square="0", carousel="2", video="3"),
            captions=[0, 2, 4],
            per_ad=True,
        )

    def build(self, **kwargs):
        workflow.configure(self.d, {**self.settings, **kwargs})
        return workflow.plan_selected(
            self.d, core.read(self.d / "job.json"), studio.agent
        )

    def test_drafts_stay_separate_and_promote_in_place(self):
        with patch.object(studio, "DATA", self.root), patch.object(studio, "enqueue") as queue:
            one, two = "1" * 12, "2" * 12
            for key, stamp in [(one, 40), (two, 50), (one, 10)]:
                start.action(dict(op="saveDraft", id=key, modified=stamp,
                                  state=dict(mode="agent", keyword=str(stamp), n=2)))
            self.assertEqual([r["keyword"] for r in start.listing()], ["50", "40"])
            payload = dict(op="new", draftId=one, keyword="40", mode="agent", wizard=True)
            self.assertEqual(start.action(payload)["id"], one)
            self.assertEqual([r["state"] for r in start.listing()], ["draft", "queued"])
            with self.assertRaises(ValueError):
                start.action(payload)
            queue.assert_called_once_with(self.root / one, "search")

    def test_multiple_templates_by_product_and_format(self):
        with self.assertRaises(ValueError):
            self.build(styles=dict(square=["0", "missing"]), formats=["square"])
        plan = self.build(styles=dict(square=["0", "1", "0"], carousel=["2", "3"]),
                          formats=["square", "carousel"])
        job = core.read(self.d / "job.json")
        self.assertEqual(plan, workflow.plan_selected(self.d, job, studio.agent))
        for kind, expected in (("square", {"0", "1"}), ("carousel", {"2", "3"})):
            for i in range(0, 10, 2):
                self.assertEqual({p["theme"][kind]["id"] for p in plan["sets"][i:i+2]}, expected)
        for product in plan["sets"]:
            self.assertEqual(len(product["ads"][1]["files"]), 4)

    def test_search_does_not_render(self):
        self.assertFalse((self.d / "campaign.json").exists())
        self.assertEqual(core.read(self.d / "status.json")["state"], "choosing")
        with self.assertRaises(ValueError):
            self.build(keys=["bad"])

    def test_image_only_campaign(self):
        job = core.read(self.d / "job.json")
        core.write(self.d / "job.json", dict(job, mode="agent"))
        for formats in (["video"], ["square", "video"], []):
            with self.subTest(formats=formats), self.assertRaises(ValueError):
                workflow.configure(self.d, dict(self.settings, formats=formats))
        for formats in (["square"], ["carousel"], ["square", "carousel"]):
            styles = {k: self.settings["styles"][k] for k in formats}
            workflow.configure(self.d, dict(self.settings, formats=formats, styles=styles, motion=True))
            job = core.read(self.d / "job.json")
            self.assertFalse(job["motion"])
            def choose(*_):
                return [sample.sample_choice(p) for p in self.candidates[:10]]
            plan = workflow.plan_selected(self.d, job, choose)
            self.assertEqual(len(plan["sets"]), 10)
            for product in plan["sets"]:
                self.assertEqual([ad["kind"] for ad in product["ads"]], formats)
                if "carousel" in formats:
                    files = product["ads"][-1]["files"]
                    self.assertEqual(files, [f"{product['tag']}/{i}.jpg" for i in range(1, 5)])
                    self.assertEqual(len(set(product["prompts"][1:])), 4)
                    self.assertTrue(all("Never a collage" in prompt for prompt in product["prompts"][1:]))
                self.assertEqual(len(product["frames"]), int("square" in formats) + 4 * int("carousel" in formats))

    def test_incomplete_carousel_is_blocked(self):
        plan = self.build(keys=self.settings["keys"][:1], formats=["carousel"])
        p = plan["sets"][0]
        p.update(ready=True, link="https://s.shopee.co.th/test")
        ad = p["ads"][0]
        ad["link"] = p["link"]
        files = ad["files"]
        job = dict(mode="codex", formats=["carousel"])
        config = dict(approved={self.d.name:dict(account="a", initial=80)}, ads=dict(account="a"))
        with patch.object(studio.browser,"config",return_value=config):
            (self.d / p["tag"]).mkdir()
            for filename in files[:3]:
                (self.d / filename).write_bytes(b"image")
            with self.assertRaises(ValueError):
                studio.authority(self.d, job, plan)
            (self.d / files[3]).write_bytes(b"image")
            studio.authority(self.d, job, plan)
            for invalid in (files[:3], files[::-1], files[:3] + [files[0]]):
                ad["files"] = invalid
                with self.assertRaises(ValueError):
                    studio.authority(self.d, job, plan)

    def test_promotional_copy_is_unique_and_stable(self):
        for kind in core.IMAGE_FORMATS:
            core.write(templates.LIB / (kind + ".json"), dict(
                id=kind, name=kind, description="Holiday", formats=[kind],
                design="candy", season="christmas"
            ))
        job = core.read(self.d / "job.json")
        core.write(self.d / "job.json", dict(job, mode="agent"))
        settings = dict(self.settings, formats=list(core.IMAGE_FORMATS),
                        styles={kind: kind for kind in core.IMAGE_FORMATS})
        workflow.configure(self.d, settings)
        job = core.read(self.d / "job.json")

        def agent(_, __, ___, request):
            self.assertEqual(request["directions"][job["keys"][0]]["seasons"]["square"], "christmas")
            return [dict(sample.sample_choice(p), headlines=dict(
                square="ชี้โปรของขวัญ", carousel="ลดครึ่งราคา วันสุดท้าย"
            )) for p in self.candidates[:10]]

        plan = workflow.plan_selected(self.d, job, agent)
        self.assertEqual(plan, workflow.plan_selected(self.d, job, agent))
        ads = [ad for product in plan["sets"] for ad in product["ads"]]
        self.assertEqual(len({ad["cta"] for ad in ads}), 20)
        self.assertEqual(len({ad["headline"] for ad in ads}), 20)
        self.assertEqual(ads[0]["headline"], "ชี้โปรของขวัญ")
        self.assertFalse(any("วันสุดท้าย" in ad["headline"] for ad in ads))
        self.assertTrue(all("no typography" in prompt for prompt in plan["sets"][0]["prompts"]))

    def test_budget_includes_other_active_campaigns(self):
        cfg = dict(on="on", off="off")
        active = dict(active="on", currency="THB", budget="80")
        rows = [active, dict(active, budget="240"), dict(active, active="off")]
        self.assertEqual(studio.browser.active_budget(rows, cfg), 320)
        with self.assertRaises(ValueError):
            studio.browser.active_budget([dict(active, active="unknown")], cfg)
        with self.assertRaises(ValueError):
            studio.browser.verify_capacity(None, cfg, 10)

    def test_filter_and_commission(self):
        self.assertEqual(
            len([p for p in self.candidates if p["extra"] and p["flash"]]), 4
        )
        self.assertEqual(self.candidates[0]["estimate"], 430.2)
        self.assertTrue(
            core.offers(
                [
                    dict(
                        sample.catalog("เครื่องใช้ไฟฟ้า")[0],
                        discountPct=0,
                        isFlashSale=False,
                        isCommXtra=True,
                    )
                ]
            )
        )

    def test_selection(self):
        plan = self.build(keys=self.settings["keys"][:7], formats=["video"])
        self.assertEqual(plan["initial"], 560)
        self.assertTrue(
            all(
                x["frames"] == [1, 2, 3, 4] and len(x["ads"]) == 1 for x in plan["sets"]
            )
        )
        self.assertEqual(sum(workflow.allocate(807, 10)), 807)

    def test_configurable_selection_count_enforces_limit(self):
        with self.assertRaises(ValueError):
            self.build(selection_count=5, keys=self.settings["keys"][:6])
        with self.assertRaises(ValueError):
            self.build(selection_count=11)
        plan = self.build(selection_count=5, keys=self.settings["keys"][:5])
        self.assertEqual(len(plan["sets"]), 5)
        self.assertEqual(core.read(self.d / "job.json")["selection_count"], 5)

    def test_product_sort_modes(self):
        item = sample.catalog("เครื่องใช้ไฟฟ้า")[0]
        raw = [
            dict(item, itemId=101, price=100, commissionRate="20%", monthlySold=5),
            dict(item, itemId=102, price=300, commissionRate="10%", monthlySold=50),
        ]
        job = core.read(self.d / "job.json")
        expected = {
            "estimate": 102,
            "rate": 101,
            "sold": 102,
            "price_asc": 101,
            "price_desc": 102,
        }
        for sort, item_id in expected.items():
            rows = studio.qualifying_products(raw, dict(job, sort=sort))
            self.assertTrue(rows[0]["key"].endswith(f"-{item_id}"), sort)
        with self.assertRaises(ValueError):
            studio.create(dict(keyword="test", wizard=True, count=11))

    def test_minimum_commission_filters_percent_instead_of_baht(self):
        item = sample.catalog("เครื่องใช้ไฟฟ้า")[0]
        products = [
            dict(item, itemId=101, price=5000, commissionRate="10%"),
            dict(item, itemId=102, price=100, commissionRate="20%"),
            dict(item, itemId=103, price=100, commissionRate="18.5%"),
            dict(item, itemId=104, price=5000, commissionRate="18.49%"),
        ]
        d = studio.create(
            dict(mode="sample", keyword="เครื่องใช้ไฟฟ้า", wizard=True, min_rate=18.5)
        )
        with patch.object(sample, "catalog", return_value=products):
            studio.search(d, core.read(d / "job.json"))
        rows = core.read(d / "candidates.json")
        self.assertEqual([p["rate"] for p in rows], [20, 18.5])
        for minimum in (-1, 100.01, float("nan"), float("inf")):
            with self.subTest(minimum=minimum), self.assertRaises(ValueError):
                studio.create(dict(keyword="test", min_rate=minimum))

    def test_tags(self):
        plan = self.build()
        self.assertEqual(len({a["tag"] for p in plan["sets"] for a in p["ads"]}), 30)
        self.assertTrue(
            all(len({a["voice"] for a in p["ads"]}) == 3 for p in plan["sets"])
        )
        job = core.read(self.d / "job.json")
        self.assertEqual(plan, workflow.plan_selected(self.d, job, studio.agent))
        calls = []

        def mint(_, row):
            calls.append(row["tag"])
            return "https://s.shopee.co.th/" + row["tag"]

        for _ in range(2):
            workflow.link_products(None, plan, lambda: None, mint)
        self.assertEqual(len(calls), 30)
        self.assertEqual(plan["start_at"][11:16], "00:00")

    def test_ad_start(self):
        for at in (None, "2020-01-01T00:00", "2099-02-31T12:00", "2099-01-01T24:15"):
            with self.subTest(at=at), self.assertRaises(ValueError):
                self.build(start_mode="scheduled", start_at=at)
        with self.assertRaises(ValueError):
            self.build(start_mode="invalid")
        plan = self.build(start_mode="scheduled", start_at="2099-05-04T15:43")
        self.assertEqual(plan["start_at"], "2099-05-04T15:43:00+07:00")
        self.assertEqual(plan["start_mode"], "scheduled")
        today = core.now().replace(hour=16)
        with patch.object(workflow, "now", return_value=today):
            self.assertEqual(workflow.daily_start(plan), str(today.date() + timedelta(days=1)) + "T15:43:00+07:00")
        plan = self.build(start_mode="immediate")
        self.assertIsNone(plan["start_at"])
        self.assertEqual(plan["start_mode"], "immediate")
        self.assertIsNone(workflow.daily_start(plan))

    def test_per_product_daily_budget(self):
        for size in (1,3,10):
            plan=self.build(keys=self.settings["keys"][:size],budget=80*size,budget_per_item=80)
            self.assertEqual(plan["initial"],80*size)
            self.assertEqual([item["budget"] for item in plan["sets"]],[80]*size)
        with self.assertRaises(ValueError):
            self.build(keys=self.settings["keys"][:3],budget=800,budget_per_item=80)

    def test_recipe_and_unique_links(self):
        with patch.object(workflow, "RECIPES", self.root / "recipes"):
            recipe = workflow.save_recipe(dict(name="แบ่งตามสินค้า", description="แบ่งงบให้ครบ", budget_basis="selected"))
            self.assertEqual(workflow.find_recipe(recipe["id"]), recipe)
            plan = self.build(recipe=recipe["id"], keys=self.settings["keys"][:3], budget=800, per_ad=False)
            self.assertEqual([p["budget"] for p in plan["sets"]], [267, 267, 266])
            self.assertEqual(plan["initial"], 800)
            for p in plan["sets"]:
                self.assertEqual(len({a["tag"] for a in p["ads"]}), len(p["ads"]))
                self.assertTrue(all(a["tag"] != p["tag"] for a in p["ads"]))
            for recipe in [dict(name="", description="a", budget_basis="ten"), dict(name="a", description="b", budget_basis="unlimited")]:
                with self.assertRaises(ValueError):
                    workflow.save_recipe(recipe)

    def test_repair_opens_affected_service_and_resumes_saved_job(self):
        plan = self.build()
        plan["sets"][0]["ads"][0]["link"] = "https://s.shopee.co.th/saved"
        core.write(self.d / "campaign.json", plan)
        folder = self.d / plan["sets"][0]["tag"]
        folder.mkdir(exist_ok=True)
        (folder / "raw0.png").write_bytes(b"saved")
        job = core.read(self.d / "job.json")
        core.write(self.d / "job.json", dict(job, mode="codex"))
        core.update(self.d, state="error", stage="create", message="Meta AI ทำงานไม่สำเร็จ")
        view = start.view(self.d.name)
        self.assertEqual(view["status"]["service"], "meta")
        self.assertEqual(view["saved_work"]["frames"], 1)
        self.assertEqual(view["saved_work"]["links"], 1)
        with patch.object(studio.browser, "login") as opened, patch.object(studio.browser, "finish_repair") as closed, patch.object(studio, "enqueue") as queue:
            start.action(dict(op="openRepair", id=self.d.name))
            opened.assert_called_once_with("meta", keep_open=True)
            queue.assert_not_called()
            start.action(dict(op="retry", id=self.d.name))
            closed.assert_called_once_with("meta")
            queue.assert_called_once_with(self.d, "create")
            core.update(self.d, stage="publish")
            with self.assertRaises(ValueError):
                start.action(dict(op="retry", id=self.d.name))
            self.assertEqual(queue.call_count, 1)

    def test_scale_recipe_library(self):
        with patch.object(scaling, "LIB", self.root / "scale-recipes"):
            custom = dict(scaling.DEFAULT, name="รอสองรอบ", zero_checks=2, interval_minutes=30, limit=500)
            saved = start.action(dict(op="saveScaleRecipe", recipe=custom))
            self.assertNotEqual(saved["id"], "daily")
            self.assertEqual(self.build(scale_recipe=saved["id"])["scale_recipe"], saved)
            self.assertEqual(core.read(self.d / "job.json")["rules"]["interval_minutes"], 30)
            with patch.object(studio, "DATA", self.root), patch.object(studio, "agent", return_value=dict(custom, supported=True)):
                draft = start.action(dict(op="draftScaleRecipe", description="รอสองรอบ"))
                self.assertNotEqual(draft["name"], custom["name"])
                self.assertIn("30 นาที", draft["name"])
            for bad in [dict(interval_minutes=0), dict(start_time="24:00"), dict(zero_checks=False), dict(increment=-1)]:
                with self.assertRaises(ValueError):
                    scaling.save(dict(custom, **bad))
            with self.assertRaises(ValueError):
                scaling.resolve("missing")

    def test_recipe_assistant_rejects_unsupported(self):
        with patch.object(studio, "DATA", self.root), patch.object(studio, "agent", return_value={"supported": False, "reason": "ยังไม่รองรับหลายแคมเปญ"}):
            with self.assertRaisesRegex(ValueError, "หลายแคมเปญ"):
                start.action(dict(op="draftRecipe", description="สองแคมเปญ"))

    def test_custom(self):
        plan = self.build(fixed=True, custom="ดู {สินค้า} ในราคา {ราคา}", per_ad=False)
        for p in plan["sets"]:
            for ad in p["ads"]:
                self.assertIn(p["name"], ad["caption"])
                self.assertNotEqual(ad["tag"], p["tag"])

    def test_rollup(self):
        plan = self.build()
        snap = studio.demo_snapshot(plan)
        snap["orders"].append(snap["orders"][0])
        ledger.reconcile(self.d, plan, snap)
        report = ledger.summarize(plan, snap, True)
        self.assertEqual(report["items"][0]["qty"], 4)
        self.assertEqual(sum(a["qty"] for a in report["items"][0]["ads"]), 4)
        report["day"] = (core.now() - timedelta(days=1)).date().isoformat()
        ledger.save_day(self.d, report)
        ledger.save_day(self.d, report)
        today = studio.demo_snapshot(plan)
        ledger.reconcile(self.d, plan, today)
        t = plan["sets"][0]["tag"]
        self.assertEqual(today["prior"][t], 4)
        self.assertEqual(
            core.evaluate(t, today, {}, dict(step_units=1, increment=20), core.now())[
                "target"
            ],
            240,
        )

    def test_cross_tag_collision(self):
        plan = self.build()
        snap = studio.demo_snapshot(plan)
        snap["orders"][1]["line"] = snap["orders"][0]["line"]
        self.assertFalse(ledger.reconcile(self.d, plan, snap)["complete"])

    def test_pause_then_resume(self):
        self.build(keys=self.settings["keys"][:1], formats=["square"])
        (self.d / "pause").touch()
        studio.run(self.d, "create")
        self.assertEqual(core.read(self.d / "status.json")["state"], "paused")
        (self.d / "pause").unlink()
        studio.run(self.d, "create")
        self.assertEqual(core.read(self.d / "status.json")["state"], "ready")
        self.assertFalse(list(self.d.rglob("*.mp4")))
        self.assertEqual(len(list(self.d.rglob("*.jpg"))), 1)

    def test_extract(self):
        for mime, pattern in [("image/jpeg", "square.jpg"), ("video/mp4", "video.mp4")]:
            file = next((core.ROOT / "projects" / "b604ef0fff4e").glob("*/" + pattern))
            style = templates.extract(
                dict(data=base64.b64encode(file.read_bytes()), mime=mime)
            )
            self.assertEqual(style["frames"], 1 if pattern == "square.jpg" else 20)
            self.assertTrue(any(x["id"] == style["id"] for x in templates.library()))
        with self.assertRaises(ValueError):
            templates.download("https://127.0.0.1/test")

    def test_agent_relevance(self):
        d = studio.create(dict(mode="agent", keyword="ลำโพง", wizard=True))
        core.write(d / "feed.json", sample.catalog("เครื่องใช้ไฟฟ้า")[:4])
        core.write(d / "exclude-r0-0.reply.json", ["1-10", "1-11", "1-12"])
        core.write(d / "keywords-more-1.reply.json", [])
        studio.run(d, "search")
        self.assertEqual([p["key"] for p in core.read(d / "candidates.json")], ["1-13"])


if __name__ == "__main__":
    unittest.main()
