import tempfile
import unittest
import json
import shutil
import subprocess
from unittest.mock import patch
from datetime import datetime, timedelta
from pathlib import Path
import core as c
import studio as s
import sample
import browser
import media
import scaling


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.raw = sample.catalog("เครื่องใช้ไฟฟ้า")
        self.ps = c.offers(self.raw)

    def test_rank(self):
        x = self.raw[0]
        self.assertEqual(
            c.offers(
                [
                    x,
                    x,
                    dict(x, itemId=90, stock=0),
                    dict(x, itemId=91, price="NaN"),
                    dict(
                        x, itemId=92, isFlashSale=False, discountPct=0, isCommXtra=False
                    ),
                ]
            ),
            # Promotions are opt-in. A non-promoted item still earns commission.
            [self.ps[0], dict(self.ps[0], key="1-92", discount=0, flash=False, extra=False)],
        )
        self.assertEqual(self.ps[0]["estimate"], 430.20)
        self.assertEqual(c.offers([dict(x, commissionRate="0.18")]), self.ps[:1])
        self.assertEqual(c.offers([dict(x, commissionRate="18%")]), self.ps[:1])
        self.assertEqual(len(sample.catalog("หูฟัง")), 3)

    def test_campaign_and_agent(self):
        choices = list(map(sample.sample_choice, self.ps[:10]))
        rows = c.check_plan(choices, self.ps, 10)
        plan = c.campaign(Path("a" * 12), rows)
        self.assertEqual(plan["initial"], 800)
        self.assertEqual(sum(len(p["ads"]) for p in plan["sets"]), 30)
        self.assertEqual(len({p["tag"] for p in plan["sets"]}), 10)
        with self.assertRaises(ValueError):
            c.check_plan([choices[0]] * 2, self.ps, 2)
        choices[0]["key"] = "injected"
        with self.assertRaises(ValueError):
            c.check_plan(choices, self.ps, 10)
        with self.assertRaises(ValueError):
            s.authority(Path("."), dict(mode="sample"), plan)

    def test_external_and_hundred(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(c, "DATA", Path(tmp)):
            d = s.create(dict(keyword="ไอที", mode="agent", count=100))
            job = c.read(d / "job.json")
            with self.assertRaises(s.Pending):
                s.search(d, job)
            fake = [dict(self.raw[0], itemId=i, name=f"ไอที {i}") for i in range(100)]
            c.write(d / "feed.json", fake)
            for i in range(7):
                with self.assertRaises(s.Pending):
                    s.search(d, job)
                req = d / c.read(d / "status.json")["request"]
                c.write(
                    d / f"select-{i + 1}.reply.json",
                    [sample.sample_choice(p) for p in c.read(req)["products"]],
                )
            s.search(d, job)
            plan = c.read(d / "campaign.json")
            self.assertEqual(plan["initial"], 8000)
            self.assertEqual(len(plan["sets"]), 100)
            self.assertEqual(
                len({a["name"] for p in plan["sets"] for a in p["ads"]}), 200
            )

    def test_flash(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(c, "DATA", Path(tmp)),
            patch.object(s, "produce"),
        ):
            d = s.create(dict(keyword="เครื่องใช้ไฟฟ้า", flash=True, min=200))
            s.search(d, c.read(d / "job.json"))
            self.assertEqual(len(c.read(d / "campaign.json")["sets"]), 2)

    def test_bad_urls(self):
        for url in [
            "http://www.facebook.com/",
            "https://www.facebook.com.example.org/",
            "https://localhost/",
        ]:
            with self.assertRaises(ValueError):
                browser.guard_url(url, "ads")

    def test_codex_pipeline_offline(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(c, "DATA", Path(tmp)),
            patch.object(s, "PROFILES", Path(tmp)),
            patch.object(s, "triple") as bridge,
            patch.object(s.shutil, "which", return_value="codex"),
            patch.object(s.subprocess, "run") as runner,
        ):
            (Path(tmp) / "shopee" / "Default").mkdir(parents=True)
            d = s.create(dict(keyword="เครื่องใช้ไฟฟ้า", mode="codex"))

            def answer(command, **opts):
                request = json.loads(opts["input"].decode().split("\n", 1)[1])
                reply = Path(command[-2])
                if "products" in request:
                    c.write(
                        reply,
                        [
                            sample.sample_choice(x)
                            for x in request["products"][: request["limit"]]
                        ],
                    )
                else:
                    c.write(reply, ["หูฟัง", "พัดลม", "กาต้มน้ำ"])
                return subprocess.CompletedProcess(command, 0)

            runner.side_effect = answer
            bridge.side_effect = lambda action, folder: c.write(
                folder / "feed.json", self.raw
            )
            s.run(d, "search")
            self.assertEqual(c.read(d / "status.json")["state"], "selected")
            self.assertEqual(c.read(d / "campaign.json")["initial"], 800)
            self.assertEqual(runner.call_count, 2)
            bridge.assert_called_once_with("discover", d)


class TestSales(unittest.TestCase):
    def setUp(self):
        self.t = datetime(2026, 12, 14, 13, tzinfo=c.BKK)
        self.day = self.t.date().isoformat()
        self.order = dict(
            day=self.day, tag="a", line="o1", state="approved", quantity=4
        )
        self.rules = dict(zero_checks=2, step_units=1, increment=20, limit=180)
        self.snap = dict(
            orders=[],
            day=self.day,
            complete=True,
            as_of=self.t.isoformat(),
            sets={"a": dict(active=True, currency="THB", spent=20, budget=80)},
        )

    def test_daily_scaling(self):
        rules = scaling.resolve("daily")[1]
        first = self.t.replace(hour=10)
        early = first - timedelta(minutes=1)
        self.snap.update(prior={"a": 99}, as_of=early.isoformat())
        self.snap["sets"]["a"]["spent"] = 0
        self.assertEqual(c.evaluate("a", self.snap, {}, rules, early)["action"], "wait")
        self.assertEqual(scaling.next_check(early, rules), first.isoformat())
        self.assertEqual(scaling.next_check(first, rules), first.replace(minute=15).isoformat())
        self.assertEqual(scaling.next_check(first, rules, first.replace(minute=17).isoformat()), first.replace(minute=30).isoformat())
        late = first.replace(hour=23, minute=45)
        midnight = (first + timedelta(days=1)).replace(hour=0)
        self.assertEqual(scaling.next_check(late, rules), midnight.isoformat())
        self.assertEqual(scaling.next_check(midnight, rules), midnight.replace(hour=10).isoformat())
        self.snap["as_of"] = first.isoformat()
        self.assertEqual(c.evaluate("a", self.snap, {}, rules, first)["action"], "pause")
        self.snap["orders"] = [dict(self.order, quantity=3)]
        dec = c.evaluate("a", self.snap, {}, rules, first)
        self.assertEqual((dec["action"], dec["target"]), ("scale", 170))
        self.snap["sets"]["a"]["budget"] = 170
        for minute, action in [(14, "wait"), (15, "hold")]:
            moment = first.replace(minute=minute)
            self.snap["as_of"] = moment.isoformat()
            self.assertEqual(c.evaluate("a", self.snap, {"a": dec}, rules, moment)["action"], action)

    def test_skip_old_report_after_launch_and_midnight_rollover(self):
        rules = scaling.resolve("daily")[1]
        job = dict(mode="codex", rules=rules)
        plan = dict(sets=[dict(tag="a", budget=80, ads=[])], start_at=self.t.isoformat())
        self.snap["as_of"] = (self.t - timedelta(minutes=3)).isoformat()
        with (tempfile.TemporaryDirectory() as tmp, patch.object(s, "now") as clock,
              patch.object(browser, "snapshot", return_value=self.snap),
              patch.object(s, "apply_changes") as change):
            d = Path(tmp)
            c.write(d / "campaign.json", plan)
            c.write(d / "published.json", dict(time=self.t.isoformat()))
            clock.return_value = self.t
            s.monitor(d, job)
            self.assertEqual(c.read(d / "status.json")["next"], self.t.replace(minute=15).isoformat())
            midnight = (self.t + timedelta(days=1)).replace(hour=0)
            clock.side_effect = [midnight - timedelta(seconds=1), midnight]
            s.monitor(d, job)
            self.assertEqual(c.read(d / "status.json")["next"], midnight.isoformat())
            change.assert_not_called()

    def test_midnight_restores_only_automated_changes(self):
        rules = scaling.resolve("daily")[1]
        instant = self.t.replace(hour=0)
        prev = dict(day="2026-12-13", action="hold", expected=80)
        history = dict(a=dict(prev, action="pause", applied=True), b=dict(prev, expected=170),
                       c=dict(prev, action="pause"), d=dict(prev, expected=110))
        plan = dict(sets=[dict(tag=tag, budget=80) for tag in history])
        snapshot = dict(complete=True, day=self.day, sets={
            k:dict(active=k=="b", currency="THB", budget=v["expected"]) for k,v in history.items()
        })
        with (tempfile.TemporaryDirectory() as tmp, patch.object(s, "now", return_value=instant),
              patch.object(s, "authority", return_value=({"ads": {}}, dict(rules=rules, uncapped=True))),
              patch.object(browser, "snapshot", return_value=snapshot) as fetch,
              patch.object(browser, "session"), patch.object(browser, "open_view"),
              patch.object(browser, "change") as change):
            d = Path(tmp)
            c.write(d / "published.json", {})
            c.write(d / "campaign.json", plan)
            c.write(d / "history.json", history)
            s.monitor(d, dict(mode="codex", rules=rules))
            fetch.assert_called_once_with(plan, ads_only=True)
            self.assertEqual([(x.args[2], x.args[3]["resume"], x.args[3]["target"])
                              for x in change.call_args_list], [("b", False, 80), ("a", True, 80)])
            self.assertEqual(set(c.read(d / "history.json")), {"c", "d"})
            self.assertEqual(c.read(d / "status.json")["next"], instant.replace(hour=10).isoformat())

    def test_reconcile(self):
        x = self.order
        self.snap["orders"] = [
            x,
            x,
            dict(x, line="o2", state="cancelled"),
            dict(x, tag="b"),
        ]
        d = c.evaluate("a", self.snap, {}, self.rules, self.t)
        self.assertEqual((d["quantity"], d["action"], d["target"]), (4, "scale", 160))
        self.assertEqual(
            c.evaluate("a", self.snap, {"a": d}, self.rules, self.t)["action"], "wait"
        )
        self.snap["sets"]["a"]["budget"] = 160
        self.assertEqual(
            c.evaluate("a", self.snap, {}, self.rules, self.t)["action"], "hold"
        )
        self.snap["orders"].append(dict(x, line="o3"))
        self.assertEqual(
            c.evaluate("a", self.snap, {}, self.rules, self.t)["target"], 180
        )

    def test_unknown(self):
        for status in ("pending", "unknown", "returned"):
            self.snap["orders"] = [self.order, dict(self.order, state=status)]
            self.assertEqual(
                c.evaluate("a", self.snap, {}, self.rules, self.t)["action"], "wait"
            )
        self.snap["orders"] = []
        self.assertEqual(
            c.evaluate("a", self.snap, {}, self.rules, self.t + timedelta(minutes=16))[
                "action"
            ],
            "wait",
        )
        self.assertEqual(
            c.evaluate("a", self.snap, {}, None, self.t)["action"], "review"
        )
        self.snap["complete"] = False
        self.assertEqual(
            c.evaluate("a", self.snap, {}, self.rules, self.t)["action"], "wait"
        )

    def test_pause(self):
        d = c.evaluate("a", self.snap, {}, self.rules, self.t)
        self.assertEqual(d["action"], "hold")
        t = self.t + timedelta(minutes=15)
        self.snap["as_of"] = t.isoformat()
        self.assertEqual(
            c.evaluate("a", self.snap, {"a": d}, self.rules, t)["action"], "pause"
        )
        self.snap["sets"]["a"]["spent"] = 0
        self.assertEqual(
            c.evaluate("a", self.snap, {"a": d}, self.rules, t)["action"], "hold"
        )

    def test_per_piece(self):
        rules = c.validate_rules(
            dict(step_units=1, increment=25, limit=None, zero_checks=None)
        )
        self.snap["orders"] = [dict(self.order, quantity=12)]
        self.assertEqual(c.evaluate("a", self.snap, {}, rules, self.t)["target"], 380)

    def test_daily(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(s, "ROOT", Path(tmp)),
            patch.object(c, "DATA", Path(tmp)),
            patch.object(s, "DATA", Path(tmp)),
            patch.object(s, "enqueue") as q,
        ):
            c.write(
                Path(tmp) / "daily.json",
                dict(
                    job=dict(id="test", keyword="ทดสอบ", mode="codex"),
                    last="2020-01-01",
                    at="00:00",
                    enabled=True,
                    build=True,
                ),
            )
            s.tick()
            s.tick()
            q.assert_called_once()
            self.assertFalse(c.read(q.call_args.args[0] / "job.json")["autopublish"])


class TestMedia(unittest.TestCase):
    def test_batch(self):
        demo = c.DATA / "b604ef0fff4e" / "campaign.json"
        plan = c.read(demo)
        self.assertEqual(len(plan["sets"]), 10)
        for p in plan["sets"]:
            self.assertTrue(p["ready"])
            for ad in p["ads"]:
                for file in ad["files"]:
                    self.assertTrue((demo.parent / file).stat().st_size > 1000)
            out = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=duration,width,height",
                    "-of",
                    "json",
                    str(demo.parent / p["tag"] / "video.mp4"),
                ]
            )
            info = json.loads(out)["streams"][0]
            self.assertEqual(
                (info["width"], info["height"], float(info["duration"])),
                (1080, 1080, 10),
            )
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for i in range(1, 5):
                shutil.copyfile(
                    demo.parent / plan["sets"][i]["tag"] / "video.mp4",
                    d / f"scene{i}.mp4",
                )
            media.assemble_motion(d)
            self.assertTrue((d / "video.mp4").is_file())


if __name__ == "__main__":
    unittest.main()
