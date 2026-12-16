"""Candidate collection and resume tests with local offer feeds."""

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import core
import sample
import studio


class CandidateSearchTests(TestCase):
    def test_manual_keywords_merge_without_replacing_previous_results(self):
        previous = studio.qualifying_products(
            [self.product(1), self.product(2)], self.job
        )
        core.write(self.d / "candidates.json", previous)
        core.write(self.d / "feed.json", [self.product(1), self.product(2)])
        core.write(self.d / "keywords.json", ["ลำโพง"])
        core.update(self.d, state="choosing")
        with patch.object(studio, "enqueue") as enqueue:
            studio.prepare_extension(self.d, ["ลำโพง", " ลำโพงใหม่ ", "ลำโพงใหม่"])
        enqueue.assert_called_once_with(self.d, "extend")
        folder = self.d / core.read(self.d / "extend-request.json")["folder"]
        self.assertEqual(core.read(folder / "keywords.json"), ["ลำโพงใหม่"])
        core.write(
            folder / "feed.json",
            [self.product(1), self.product(3), self.product(4, commissionRate="5%")],
        )
        with (
            patch.object(studio, "agent", side_effect=self.answer),
            patch.object(studio, "triple") as pull,
        ):
            studio.extend_search(self.d, self.job)
        pull.assert_not_called()
        rows = core.read(self.d / "candidates.json")
        self.assertEqual(rows[:2], previous)
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({p["key"] for p in rows}), 3)
        self.assertEqual(core.read(self.d / "keywords.json"), ["ลำโพง", "ลำโพงใหม่"])
        with self.assertRaises(ValueError):
            studio.prepare_extension(self.d, ["ลำโพงใหม่"])

    def test_manual_extension_retains_old_candidates_on_fetch_failure(self):
        previous = studio.qualifying_products([self.product(1)], self.job)
        core.write(self.d / "candidates.json", previous)
        core.update(self.d, state="choosing")
        with patch.object(studio, "enqueue"):
            studio.prepare_extension(self.d, ["ลำโพงใหม่"])
        with patch.object(studio, "triple", side_effect=ValueError("offline")):
            studio.run(self.d, "extend")
        self.assertEqual(core.read(self.d / "candidates.json"), previous)
        status = core.read(self.d / "status.json")
        self.assertEqual(status["state"], "choosing")
        self.assertIn("offline", status["message"])

    def test_add_new_category_even_when_initial_results_are_full(self):
        previous = studio.qualifying_products(
            [self.product(i) for i in range(100)], self.job
        )
        core.write(self.d / "candidates.json", previous)
        core.update(self.d, state="choosing")
        with patch.object(studio, "enqueue"):
            studio.prepare_extension(self.d, ["หูฟัง"])
        folder = self.d / core.read(self.d / "extend-request.json")["folder"]
        core.write(
            folder / "feed.json", [self.product(2), dict(self.product(105), name="หูฟัง")]
        )
        with patch.object(studio, "agent", return_value=[]) as agent:
            studio.extend_search(self.d, self.job)
        self.assertEqual(agent.call_args.args[3]["category"], "หูฟัง")
        rows = core.read(self.d / "candidates.json")
        self.assertEqual(rows[:-1], previous)
        self.assertEqual(rows[-1]["name"], "หูฟัง")
        self.assertEqual(core.read(self.d / "status.json")["added"], 1)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(core, "DATA", Path(temp.name)))
        self.d = studio.create(
            dict(
                mode="agent",
                keyword="ลำโพง",
                wizard=True,
                min_rate=18.5,
                extra=True,
                flash=True,
            )
        )
        self.job = core.read(self.d / "job.json")
        self.base = dict(
            sample.catalog("เครื่องใช้ไฟฟ้า")[0],
            price=100,
            commissionRate="20%",
            isCommXtra=True,
            isFlashSale=True,
        )

    def product(self, key, **changes):
        return dict(self.base, itemId=key, name=f"ลำโพง {key}", **changes)

    def answer(self, d, job, name, request):
        if name.startswith("manual-") and "keywords-more" in name:
            return []
        if name == "keywords":
            return ["ลำโพงบลูทูธ"]
        if name.startswith("keywords-more"):
            return ["ลำโพง", f"ลำโพงพกพา {name[-1]}"]
        return [key for key, value in request["items"].items() if "ไม่เกี่ยวข้อง" in value]

    def pull(self, action, folder):
        number = int(folder.name.split("-")[-1])
        ranges = [range(1, 21), range(10, 51), range(40, 131)]
        rows = [self.product(i) for i in ranges[number]] + [
            self.product(900, commissionRate="5%"),
            self.product(901, isCommXtra=False),
            self.product(902, isFlashSale=False),
            dict(self.product(903), name="สินค้าไม่เกี่ยวข้อง"),
        ]
        core.write(folder / "feed.json", rows)

    def test_related_rounds_collect_100_distinct_matching_products(self):
        with (
            patch.object(studio, "agent", side_effect=self.answer),
            patch.object(studio, "triple", side_effect=self.pull) as pull,
        ):
            studio.search(self.d, self.job)
        rows = core.read(self.d / "candidates.json")
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({p["key"] for p in rows}), 100)
        self.assertTrue(
            all(p["rate"] >= 18.5 and p["flash"] and p["extra"] for p in rows)
        )
        self.assertTrue(all("ไม่เกี่ยวข้อง" not in p["name"] for p in rows))
        self.assertEqual(pull.call_count, 3)
        words = core.read(self.d / "keywords.json")
        self.assertEqual(words.count("ลำโพง"), 1)
        self.assertEqual(core.read(self.d / "status.json")["state"], "choosing")

    def test_enough_results_skip_fallback_queries(self):
        def pull(action, folder):
            core.write(folder / "feed.json", [self.product(i) for i in range(150)])

        with (
            patch.object(studio, "agent", side_effect=self.answer) as agent,
            patch.object(studio, "triple", side_effect=pull) as fetch,
        ):
            studio.search(self.d, self.job)
        self.assertEqual(len(core.read(self.d / "candidates.json")), 100)
        fetch.assert_called_once()
        self.assertFalse(
            any(c.args[2].startswith("keywords-more") for c in agent.call_args_list)
        )

    def test_auto_expands_past_three_rounds_without_loosening_filters(self):
        def pull(action, folder):
            offset = int(folder.name.split("-")[-1]) * 20
            core.write(
                folder / "feed.json",
                [
                    *[self.product(offset + n) for n in range(20)],
                    self.product(999, isFlashSale=False),
                    self.product(0),
                ],
            )

        with (
            patch.object(studio, "agent", side_effect=self.answer),
            patch.object(studio, "triple", side_effect=pull) as fetch,
        ):
            studio.search(self.d, self.job)
        rows = core.read(self.d / "candidates.json")
        self.assertEqual(len(set(p["key"] for p in rows)), 100)
        self.assertTrue(all(p["flash"] for p in rows))
        self.assertEqual(fetch.call_count, 5)

    def test_repeated_query_reuses_snapshot_but_respects_filters_and_expiry(self):
        def pull(action, folder):
            core.write(folder / "feed.json", [self.product(i) for i in range(120)])

        def run(**options):
            d = studio.create(dict(self.job, mode="codex", **options))
            studio.search(d, core.read(d / "job.json"))
            return core.read(d / "candidates.json")

        instant = core.now().replace(hour=12)
        with (
            patch.object(studio, "agent", side_effect=self.answer) as agent,
            patch.object(studio, "triple", side_effect=pull) as fetch,
            patch.object(studio, "now", return_value=instant) as clock,
        ):
            first = run()
            clock.return_value = instant + timedelta(minutes=29)
            self.assertEqual(run(count=3, keyword="  ลำโพง  "), first)
            self.assertEqual(fetch.call_count, 1)
            run(flash=False)
            self.assertEqual(fetch.call_count, 2)
            clock.return_value = instant + timedelta(minutes=31)
            run()
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(
                sum(c.args[2] == "keywords" for c in agent.call_args_list), 1
            )

    def test_transient_limit_resumes_once_and_captcha_never_retries(self):
        for reason in ("http_429", "captcha"):
            d = studio.create(dict(self.job, mode="codex", keyword=reason))

            def pull(action, folder):
                count = 100 if folder.name == "search-1" else 4
                core.write(
                    folder / "feed.json", [self.product(i) for i in range(count)]
                )
                if count == 4:
                    core.write(folder / "partial.json", reason)

            instant = core.now().replace(hour=12 if reason == "http_429" else 13)
            with (
                patch.object(studio, "agent", side_effect=self.answer),
                patch.object(studio, "triple", side_effect=pull) as fetch,
                patch.object(studio, "now", return_value=instant) as clock,
                patch.object(studio, "jobs", return_value=[d / "job.json"]),
                patch.object(studio, "ROOT", d),
                patch.object(studio, "enqueue", side_effect=studio.run) as queue,
            ):
                studio.run(d, "search")
                self.assertEqual(len(core.read(d / "candidates.json")), 4)
                self.assertTrue(core.read(d / "status.json")["partial"])
                studio.tick()
                queue.assert_not_called()
                if reason == "http_429":
                    self.assertEqual(
                        studio.pending_search(d.parent, core.read(d / "job.json")), d
                    )
                clock.return_value = instant + timedelta(minutes=6)
                studio.tick()
                studio.tick()
                if reason == "captcha":
                    queue.assert_not_called()
                    fetch.assert_called_once()
                else:
                    queue.assert_called_once_with(d, "search")
                    self.assertEqual(len(core.read(d / "candidates.json")), 100)
                    self.assertFalse(core.read(d / "status.json")["partial"])

    def test_manual_top_up_also_follows_related_queries(self):
        previous = studio.qualifying_products(
            [self.product(i) for i in range(50)], self.job
        )
        core.write(self.d / "candidates.json", previous)
        core.update(self.d, state="choosing")
        with patch.object(studio, "enqueue"):
            studio.prepare_extension(self.d, ["ลำโพงเล็ก"])

        def answer(d, job, name, request):
            return ["ลำโพงจิ๋ว"] if "keywords-more" in name else []

        def pull(action, folder):
            end = 70 if folder.name == "search-0" else 100
            core.write(folder / "feed.json", [self.product(i) for i in range(end)])

        with (
            patch.object(studio, "agent", side_effect=answer),
            patch.object(studio, "triple", side_effect=pull) as fetch,
        ):
            studio.extend_search(self.d, self.job)
        rows = core.read(self.d / "candidates.json")
        self.assertEqual(rows[:50], previous)
        self.assertEqual(len({p["key"] for p in rows}), 100)
        self.assertEqual(fetch.call_count, 2)

    def test_exhausted_keywords_report_actual_count(self):
        def answer(d, job, name, request):
            return (
                []
                if name.startswith("keywords-more")
                else self.answer(d, job, name, request)
            )

        with (
            patch.object(studio, "agent", side_effect=answer),
            patch.object(studio, "triple", side_effect=self.pull) as pull,
        ):
            studio.search(self.d, self.job)
        self.assertEqual(pull.call_count, 2)
        self.assertEqual(len(core.read(self.d / "candidates.json")), 50)
        self.assertIn("พบ 50 รายการ", core.read(self.d / "status.json")["message"])

    def test_external_agent_resumes_without_repeating_completed_pulls(self):
        with patch.object(studio, "triple", side_effect=self.pull) as pull:
            for _ in range(20):
                studio.run(self.d, "search")
                status = core.read(self.d / "status.json")
                if status["state"] == "choosing":
                    break
                self.assertEqual(status["state"], "agent", status)
                name = status["request"].removesuffix(".request.json")
                request = core.read(self.d / status["request"])
                core.write(
                    self.d / f"{name}.reply.json",
                    self.answer(self.d, self.job, name, request),
                )
        self.assertEqual(status["state"], "choosing")
        self.assertEqual(pull.call_count, 3)
        self.assertEqual(len(core.read(self.d / "candidates.json")), 100)

    def test_partial_feed_stops_expansion_and_keeps_real_results(self):
        def pull(action, folder):
            self.pull(action, folder)
            core.write(folder / "partial.json", True)

        with (
            patch.object(studio, "agent", side_effect=self.answer),
            patch.object(studio, "triple", side_effect=pull) as fetch,
        ):
            studio.search(self.d, self.job)
        fetch.assert_called_once()
        status = core.read(self.d / "status.json")
        self.assertTrue(status["partial"])
        self.assertEqual(status["qualified"], 20)

    def test_later_fetch_failure_keeps_previous_products_and_reports_partial(self):
        def pull(action, folder):
            if folder.name != "search-0":
                raise ValueError("Shopee ทำงานไม่สำเร็จ")
            self.pull(action, folder)

        with (
            patch.object(studio, "agent", side_effect=self.answer),
            patch.object(studio, "triple", side_effect=pull),
        ):
            studio.search(self.d, self.job)
        status = core.read(self.d / "status.json")
        self.assertEqual(status["state"], "choosing")
        self.assertTrue(status["partial"])
        self.assertEqual(len(core.read(self.d / "candidates.json")), 20)
        self.assertIn("Shopee", status["search_note"])
