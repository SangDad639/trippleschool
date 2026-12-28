"""Remaking a few seconds inside a long file: price first, the rest untouched, and the old picture stays available."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fixtures_jobs as jobs
import harness
import clips
import reshoot
import reviews
import spend
import statusio
import timeline

LONG = {"c01": "".join(f"[{t:.3f}-{t + 5:.3f}s] Shot {n} (MS): mina does thing {n}\n" for n, t in enumerate(range(0, 40, 5), 1))}


class Case(unittest.TestCase):
    media = False

    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), "parts45", media=self.media, bounds=[0.0, 44.0], texts=LONG)
        if not self.media:
            (self.d / "clips/c01.mp4").write_bytes(b"the long file")
        (self.d / "design/cast").mkdir(parents=True)
        (self.d / "design/cast/mina.jpg").write_bytes(b"x")
        (self.d / "design/locations").mkdir(parents=True)
        (self.d / "design/locations/street.jpg").write_bytes(b"x")
        self.created = []

        def request(method, url, body=None, headers=None):
            if method == "POST":
                self.created.append(body)
                return {"code": 200, "data": {"taskId": f"t{len(self.created)}"}}
            return {"code": 200, "data": {"state": "success"}}

        def download(d, cid, url, version):
            dest = d / "clips" / f"{cid}.mp4"
            if dest.exists():
                clips.archive(dest, d / "clips/old", f"{cid}_v{version}")
            if self.media:
                jobs.footage(dest, 6, shift=23 + version)
            else:
                dest.write_bytes(b"patch %d" % version)
        done = {"state": "success", "creditsConsumed": 60, "resultJson": json.dumps({"resultUrls": ["u"]})}
        for target, name, value in ((clips.kie, "request", request), (clips.kie, "upload", lambda p: f"https://x/{Path(p).name}"),
                                    (clips, "poll", lambda tid: done), (clips, "download", download)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def order(self, start=17, end=22, credits=60, request="one", note="ให้ยิ้ม"):
        return reshoot.order(self.d, start * 24, end * 24, note=note, credits=credits, request=request,
                             rev=timeline.view(self.d)["rev"])

    def make(self, unit="r01"):
        reshoot.run(SimpleNamespace(project=self.d, id=unit, resend=False))


class Price(Case):
    def test_the_choices_and_their_price_come_first(self):
        found = {o["key"]: o for o in reshoot.options(self.d, 17 * 24, 22 * 24)}
        self.assertEqual((found["range"]["seconds"], found["range"]["credits"]), (6, 60))      # 5 s + both handles
        self.assertEqual((found["shots"]["start"], found["shots"]["end"], found["shots"]["credits"]), (15 * 24, 25 * 24, 110))
        self.assertEqual(found["clip"]["credits"], 450)
        self.assertAlmostEqual(found["range"]["baht"], 60 * spend.BAHT)
        self.assertEqual(self.created, [])

    def test_a_range_no_model_can_make_offers_something_else(self):
        cj = statusio.read(self.d / "clips/clips.json")
        with patch.object(reshoot, "MAX_CLIP_S", 4.0):
            found = {o["key"]: o for o in reshoot.options(self.d, 17 * 24, 22 * 24)}
            self.assertFalse(found["range"]["ok"])
            self.assertIn("วินาที", found["range"]["why"])
            self.assertTrue(found["pieces"]["ok"])
            self.assertEqual(found["pieces"]["credits"], 80)  # two calls of 4 s
            with self.assertRaises(reviews.Blocked):
                self.order()
        self.assertEqual(statusio.read(self.d / "clips/clips.json"), cj)

    def test_a_price_that_changed_since_it_was_shown_is_refused(self):
        with self.assertRaises(reviews.Blocked) as stop:
            self.order(credits=50)
        self.assertIn("60", str(stop.exception))
        self.assertFalse((self.d / "clips/units.json").exists())

    def test_over_the_cap_is_refused_before_ordering(self):
        job = statusio.read(self.d / "job.json")
        job["budget"]["capCredits"] = 540  # 500 used
        statusio.write(self.d / "job.json", job)
        with self.assertRaises(reviews.Blocked):
            self.order()

    def test_a_locked_shot_is_never_reshot(self):
        sid = timeline.view(self.d)["shots"][3]["id"]
        timeline.change(self.d, lambda tl: timeline.lock(tl, [sid], True), rev=0, request="l")
        with self.assertRaises(reviews.Blocked):
            self.order()


class Ordering(Case):
    def test_the_same_click_twice_orders_once(self):
        self.assertEqual(self.order()["id"], self.order()["id"])
        self.assertEqual(len(statusio.read(self.d / "clips/units.json")["clips"]), 1)
        self.assertEqual(len((self.d / "commands.jsonl").read_text(encoding="utf-8").splitlines()), 1)

    def test_a_second_click_on_the_same_seconds_is_not_a_second_order(self):
        self.order()
        for start, end in ((17, 22), (20, 25)):
            with self.subTest(start=start), self.assertRaises(reviews.Blocked) as stop:
                self.order(start, end, request=f"again-{start}", credits=reshoot.options(self.d, start * 24, end * 24)[0]["credits"])
            self.assertIn("r01", str(stop.exception))
        self.assertEqual(len(reshoot.units(self.d)), 1)
        self.order(22, 27, request="next", credits=reshoot.options(self.d, 22 * 24, 27 * 24)[0]["credits"])  # its neighbour is another order
        self.make()
        self.order(request="after")  # the first one is finished
        self.assertEqual(len(reshoot.units(self.d)), 3)

    def test_the_ai_gets_the_note_and_a_text_that_fits_the_range(self):
        unit = self.order()
        command = json.loads((self.d / "commands.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((command["action"], command["unit"], command["note"]), ("reshoot", "r01", "ให้ยิ้ม"))
        self.assertEqual((self.d / "clips/r01.txt").read_text(encoding="utf-8").splitlines(), [
            "[0.000-3.300s] Shot 1 (MS): mina does thing 4", "[3.300-5.300s] Shot 2 (MS): mina does thing 5"])
        self.assertEqual((unit["chars"], unit["location"]), (["mina"], "street"))

    def test_it_is_made_once_and_only_for_the_agreed_price(self):
        self.order()
        self.make()
        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0]["input"]["duration"], 6)
        self.assertEqual(statusio.read(self.d / "status.json")["creditsUsed"], 560)
        with self.assertRaises(SystemExit):
            self.make()
        self.assertEqual(len(self.created), 1)

    def test_a_higher_resolution_after_the_yes_needs_a_new_yes(self):
        self.order()
        job = statusio.read(self.d / "job.json")
        job["models"]["videoRes"] = "720P"
        statusio.write(self.d / "job.json", job)
        with self.assertRaises((SystemExit, reviews.Blocked)):
            self.make()
        self.assertEqual(self.created, [])

    def test_the_order_can_be_cancelled_before_it_is_sent(self):
        self.order()
        reshoot.cancel(self.d, "r01")
        with self.assertRaises(SystemExit):
            self.make()
        self.assertEqual(self.created, [])

    def test_waiting_orders_hold_their_credits(self):
        self.order()
        self.assertEqual(spend.held_everywhere(self.d), 60)


class Using(Case):
    def setUp(self):
        super().setUp()
        self.order()
        self.make()

    def use(self):
        return timeline.change(self.d, lambda tl: timeline.patch(tl, "r01v1", 17 * 24, 22 * 24),
                               rev=timeline.view(self.d)["rev"], request="use")

    def test_nothing_changes_until_the_user_says_so(self):
        self.assertNotIn("r01v1", [s["take"] for s in timeline.view(self.d)["shots"]])

    def test_using_it_replaces_exactly_the_range(self):
        before = timeline.view(self.d)
        tl = self.use()
        inside = [s for s in tl["shots"] if s["take"] == "r01v1"]
        self.assertEqual((inside[0]["start"], inside[-1]["end"]), (17 * 24, 22 * 24))
        self.assertEqual([(p["name"], p["frames"]) for p in timeline.segments(self.d, tl)],
                         [("c01v1", 17 * 24), ("r01v1", 5 * 24), ("c01v1", 22 * 24)])
        self.assertEqual(timeline.problems(self.d, tl), [])
        back = timeline.undo(self.d, rev=tl["rev"], request="back")
        self.assertEqual([(s["id"], s["take"]) for s in back["shots"]], [(s["id"], s["take"]) for s in before["shots"]])

    def test_the_old_picture_can_be_chosen_again_later(self):
        tl = self.use()
        sid = next(s["id"] for s in tl["shots"] if s["take"] == "r01v1")
        tl = timeline.change(self.d, lambda t: timeline.use_take(t, sid, "c01v1"), rev=tl["rev"], request="old")
        shot = next(s for s in tl["shots"] if s["id"] == sid)
        self.assertEqual((shot["take"], shot["in"]), ("c01v1", shot["start"]))


class Rendered(Case):
    media = True

    def packets(self, name):
        return subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.d / f"final/{name}.mp4"), "-map", "0:a", "-c", "copy",
                               "-f", "md5", "-"], capture_output=True, text=True, check=True).stdout

    def test_pictures_outside_the_range_and_the_song_do_not_change(self):
        clips.assemble(SimpleNamespace(project=self.d, out="final/before.mp4"))
        self.order()
        self.make()
        timeline.change(self.d, lambda tl: timeline.patch(tl, "r01v1", 17 * 24, 22 * 24), rev=0, request="use")
        clips.assemble(SimpleNamespace(project=self.d, out="final/after.mp4"))
        old, new = (jobs.frames_of(self.d / f"final/{n}.mp4") for n in ("before", "after"))
        self.assertEqual(len(old), len(new))
        near = lambda a, b: min(abs(a - b), 200 - abs(a - b)) <= jobs.STEP  # noqa: E731  (re-encoding noise)
        changed = [i for i, (a, b) in enumerate(zip(old, new)) if not near(a, b)]
        self.assertTrue(changed)
        self.assertGreaterEqual(changed[0], 17 * 24)
        self.assertLess(changed[-1], 22 * 24)
        self.assertGreater(len(changed), 100)
        self.assertEqual(self.packets("before"), self.packets("after"))


if __name__ == "__main__":
    unittest.main()
