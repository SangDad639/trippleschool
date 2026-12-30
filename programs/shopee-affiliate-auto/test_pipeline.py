"""The whole way of one product through the real modules: search, link, script, clip, three posts, receipts.

Only the outside is pretend: Shopee's site, Codex, the Meta AI page, the Facebook and YouTube pages, and adb.
The clip parts are real H.264 files when this computer has ffmpeg, so joining and checking are the real ones.
"""
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import account_checks
import capabilities
from engine import BKK, Engine
import media_tools
from phones import adb as adb_mod
from phones.locks import PhoneLocks
from phones.publish import Publisher, Timings
from providers import Provider
import render_plan
from test_creative import CATALOG, FakeCodex, answer
from test_facebook_publish import CHANNEL, FB, YT, Crash, FakeSite, add_checked, accounts, look_again, opener
import test_phone_publish as phone
from test_phone_ai_label import DisclosureShopee
import test_render
from test_shopee import FakePortal, offer
import video_artifact

NOW = datetime(2026, 12, 25, 9, 0, tzinfo=BKK)
SP, AI, PH = "1" * 32, "b" * 32, "3" * 32
SHOP, ITEM = 123456, 987654321
_CLIPS = {}
_CLIPS_LOCK = threading.Lock()


def part(number, codecs=("libx264", "h264_mf")):
    """Ten seconds of 9:16 video with sound, by the first encoder this ffmpeg has (the sold one has no libx264).
    A synthetic file only when the computer has no ffmpeg."""
    tool = media_tools.ffmpeg()
    if not tool:
        return test_render.mp4(10.24)
    with _CLIPS_LOCK:
        if (number, codecs) not in _CLIPS:
            with tempfile.TemporaryDirectory() as temp:
                out = Path(temp) / "part.mp4"
                for codec in codecs:
                    done = media_tools.run(tool, "-y", "-v", "error", "-f", "lavfi", "-i",
                                           f"testsrc=size=360x640:rate=10:duration=10,hue=h={number * 60}", "-f", "lavfi",
                                           "-i", "sine=frequency=440:sample_rate=44100:duration=10", "-c:v", codec,
                                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", "10", out)
                    if not done.returncode:
                        break
                else:
                    raise AssertionError(done.stderr.decode("utf8", "replace"))
                _CLIPS[number, codecs] = out.read_bytes()
        return _CLIPS[number, codecs]


class Outside:
    """Every service this program talks to, kept across restarts of the program."""

    def __init__(self, length=20):
        self.portal = FakePortal([offer(ITEM, name=phone.PRODUCT, shop=SHOP, price=290)])
        self.codex = FakeCodex(*[answer(length, captions=dict(
            fb="ขวดน้ำเก็บความเย็น 900ml พกง่าย", yt="ขวดน้ำเก็บความเย็น 900ml พกง่าย #shorts", ph=phone.CAPTION))] * 3)
        self.meta = test_render.FakeMeta(("done", test_render.PNG), *[("done", part(n)) for n in range(length // 10)])
        self.fb, self.yt, self.phone = FakeSite(), FakeSite(), DisclosureShopee()
        self.phone.clip_ms = length * 1000


class PipelineProvider(Provider):
    outside = None
    incidents = []

    def capabilities(self):
        return capabilities.simulation()

    def catalog(self):
        return CATALOG

    def template_state(self):
        return dict(ids=["review"], templates=[], synced=True)      # the template server has been read

    def open_portal(self, account):
        return nullcontext(self.outside.portal)

    def classify(self, folder):
        return lambda products, terms: {p["url"]: dict(version=1, terms=list(terms), matched=True, reason="")
                                        for p in products}

    def creative_ai(self, request, folder):
        return self.outside.codex(request, folder)

    def meta_pages(self, profile):
        return test_render.pages(self.outside.meta)

    def fetch_reference(self, url, out):
        Path(out).write_bytes(b"\xff\xd8\xff-picture")

    def incident(self, task, kind):
        self.incidents.append(kind)


class PipelineCase(unittest.TestCase):
    LENGTH = 20

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="ทดสอบ ")
        self.addCleanup(temp.cleanup)
        self.root, self.triple_bot, self.now = Path(temp.name) / "data", Path(temp.name) / "TripleBot", NOW
        self.triple_bot.mkdir()
        self.outside = PipelineProvider.outside = Outside(self.LENGTH)
        PipelineProvider.incidents = []
        self.opened = []
        for target in (patch("facebook_publish.open_site", opener(self.outside.fb, self.opened)),
                       patch("youtube_publish.open_site", opener(self.outside.yt, self.opened)),
                       patch.object(account_checks, "_check", look_again)):
            target.start()
            self.addCleanup(target.stop)
        self.engine = self.open_engine()
        self.addCleanup(lambda: self.engine.closed.is_set() or self.engine.close())
        self.row = self.make_row()

    def open_engine(self):
        engine = Engine(self.root, None, clock=lambda: self.now)
        engine.provider = provider = PipelineProvider(engine)
        locks = PhoneLocks(self.root / "phone-locks", folders=[self.triple_bot], sleep=lambda s: None)
        provider.phone_publisher = Publisher(adb_mod.Adb(exe="adb.exe", runner=self.outside.phone), self.root,
                                             locks=locks, sleep=lambda s: None, timings=Timings(lane_wait=0))
        ok = dict(ok=True, reason="")
        add_checked(engine, accounts() + [
            dict(id=SP, service="sp", name="ร้าน", connected=True, pages=[], checks=dict(signedIn=ok)),
            dict(id=AI, service="ai", name="Meta", connected=True, pages=[], checks=dict(make=ok, signedIn=ok)),
            dict(id=PH, service="ph", name="มือถือร้าน", connected=True, serial=phone.SERIAL, pages=[])])
        return engine

    def reopen(self):
        self.engine.close()
        self.engine = self.open_engine()

    def make_row(self, **change):
        self.engine.action({"action": "add"})
        row = self.engine.snapshot()["rows"][-1]["id"]
        value = dict(sp=SP, ai=AI, designs=["review"], styles=["เพื่อนบอกต่อ"], productRules=dict(terms="ขวดน้ำ"),
                     length=self.LENGTH, schedule=dict(times=["10:00"], lead=60, jitter=0),
                     dest=dict(fb=dict(on=True, account=FB, page="123", link="caption"),
                               yt=dict(on=True, account=YT, channel=CHANNEL, link="caption"),
                               ph=dict(on=True, account=PH)))
        value.update(change)
        self.engine.action({"action": "row", "id": row, "value": value})
        return row

    def settle(self, rounds=1):
        for _ in range(rounds):
            self.engine.tick()
            deadline = time.monotonic() + 20
            while self.engine.jobs and time.monotonic() < deadline:
                time.sleep(.005)
            self.assertEqual(self.engine.jobs, 0, "a step hangs")

    def until(self, stage, rounds=12):
        for _ in range(rounds):
            if self.tasks()[0]["stage"] == stage:
                return self.tasks()[0]
            self.settle()
            self.now += timedelta(minutes=2)
        self.fail(f"never reached {stage}: {self.tasks()[0]['stage']} · {self.story()}")

    def tasks(self):
        return self.engine.snapshot()["tasks"]

    def story(self):
        return [e["text"] for r in self.engine.snapshot()["rows"] for e in r["events"]]

    def start(self):
        self.engine.action({"action": "test", "id": self.row, "publish": True})

    def sent(self):
        return len(self.outside.fb.posts), len(self.outside.yt.posts), len(self.outside.phone.sent)


class OneProductThreePostsTests(PipelineCase):
    def test_one_clip_file_reaches_all_three_destinations_with_a_receipt_each(self):
        self.start()
        task = self.until("done")
        clip = self.root / "tasks" / task["id"] / "clip.mp4"
        video = task["video"]
        self.assertEqual((video["file"], video["mime"], video["seconds"], video["jobId"], video["status"]),
                         ("clip.mp4", "video/mp4", 20, task["id"], "ready"))
        self.assertEqual((video["hash"], video["size"]), (video_artifact.file_hash(clip), clip.stat().st_size))
        self.assertAlmostEqual(render_plan.probe(clip)["duration"], 20, delta=.5)
        for site in (self.outside.fb, self.outside.yt):
            self.assertEqual([p["clip"] for p in site.posts], [clip.resolve()])
        pushed = [c for c in self.outside.phone.calls if c.startswith("push ")]
        self.assertEqual(len(pushed), 1)
        self.assertIn("clip.mp4", pushed[0])
        self.assertEqual(self.outside.phone.sent, ["post"])
        self.assertIs(task["legs"]["ph"]["receipt"]["aiLabel"], True)
        self.assertEqual({k: leg["state"] for k, leg in task["legs"].items()}, dict(fb="done", yt="done", ph="done"))
        self.assertTrue(all(leg["receipt"] for leg in task["legs"].values()))

    def test_everything_paid_or_public_happens_once(self):
        self.start()
        task = self.until("done")
        self.now += timedelta(hours=1)
        self.settle(3)
        self.assertEqual(self.sent(), (1, 1, 1))
        self.assertEqual(self.outside.portal.linked, [str(ITEM)])
        self.assertEqual(len(self.outside.codex.requests), 1)
        self.assertEqual([k for k, _, _ in self.outside.meta.sent], ["image", "video", "video"])
        self.assertEqual(task["product"]["itemId"], str(ITEM))
        link = f"https://s.shopee.co.th/x{ITEM}"
        self.assertEqual(task["affiliate"], link)
        self.assertTrue(all(link in p["text"] for p in self.outside.fb.posts + self.outside.yt.posts))
        self.assertEqual(self.outside.phone.link_text, phone.URL, "the pinned product is the one searched for")
        self.assertEqual(PipelineProvider.incidents, [])


@unittest.skipUnless(media_tools.ffmpeg(), "needs ffmpeg")
class CodecTests(PipelineCase):
    LENGTH = 10

    def test_a_clip_some_destination_cannot_play_is_converted_before_it_counts_as_ready(self):
        self.outside.meta.answers[1] = ("done", part(0, ("libaom-av1", "libsvtav1", "libvpx-vp9", "vp9")))
        self.start()
        task = self.until("done")
        self.assertEqual(task["video"]["videoCodec"], "h264")
        self.assertEqual(self.sent(), (1, 1, 1))


class PartialFailureTests(PipelineCase):
    LENGTH = 10

    def test_a_failed_destination_is_retried_alone(self):
        self.outside.fb.fail = "upload-before-send"
        self.start()
        self.until("publish")
        self.settle(2)
        self.assertEqual(self.sent(), (0, 1, 1))
        self.outside.fb.fail = None
        task = self.until("done")
        self.assertEqual(self.sent(), (1, 1, 1))
        self.assertEqual(task["stage"], "done")

    def test_a_clip_changed_after_its_check_is_sent_nowhere(self):
        self.start()
        task = self.until("publish")
        (self.root / "tasks" / task["id"] / "clip.mp4").write_bytes(part(1) + b"changed")
        self.settle(3)
        self.assertEqual(self.sent(), (0, 0, 0))
        self.assertIn("ไฟล์คลิปเปลี่ยนไป", " ".join(self.story()))


class RestartTests(PipelineCase):
    LENGTH = 10

    def test_closing_the_program_between_every_step_repeats_nothing(self):
        self.start()
        for _ in range(12):
            if self.tasks()[0]["stage"] == "done":
                break
            self.settle()
            self.reopen()
            self.now += timedelta(minutes=1)
        self.assertEqual(self.tasks()[0]["stage"], "done")
        self.assertEqual(self.sent(), (1, 1, 1))
        self.assertEqual(self.outside.portal.linked, [str(ITEM)])
        self.assertEqual((len(self.outside.codex.requests), len(self.outside.meta.sent)), (1, 2))

    def test_dying_right_after_facebook_took_the_post_finds_it_instead_of_posting_again(self):
        self.outside.fb.crash = "after-upload"
        self.start()
        self.until("publish")
        with patch.object(threading, "excepthook", lambda *a: None):
            self.settle()
        self.outside.fb.crash = None
        self.reopen()
        self.until("done")
        self.assertEqual(self.sent(), (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
