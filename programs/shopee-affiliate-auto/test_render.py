"""Making the clip: one request at a time, looked up after a crash, never asked again blindly.
Fake Meta AI pages and fake Codex only: no Chrome, no network, no quota."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import account_checks
import capabilities
import creative_plan
import media_tools
import meta_render
import render_plan
from engine import Engine
from errors import ServiceError
from providers import Provider
from start import build_server
import simulate
from steps import render as render_step
from test_creative import CATALOG, FakeCodex, PRODUCT, answer
from test_ui_phones import WAIT, BrowserCase

AI_ID = "b" * 32
_NO_AI = patch.dict(os.environ, {"SHOPEE_AUTO_NO_AI": "1"})


_NO_CHECK = patch("account_checks._check", side_effect=AssertionError("a real Chrome account check"))


def setUpModule():
    _NO_AI.start()      # nothing in these tests may reach the real Codex or Meta AI
    _NO_CHECK.start()


def tearDownModule():
    _NO_CHECK.stop()
    _NO_AI.stop()

TASK_ID = "a" * 32


# ----- a synthetic MP4: just the boxes a player and the checks read -------------------------------

def _box(kind, body):
    return struct.pack(">I4s", 8 + len(body), kind) + body


def _full(kind, body):
    return _box(kind, b"\0\0\0\0" + body)


def _trak(handler, width, height, scale, length):
    tkhd = _full(b"tkhd", struct.pack(">IIIII", 0, 0, 1, 0, 0) + b"\0" * 52 + struct.pack(">II", width << 16, height << 16))
    mdhd = _full(b"mdhd", struct.pack(">IIII", 0, 0, scale, length) + b"\0\0\0\0")
    hdlr = _full(b"hdlr", b"\0" * 4 + handler + b"\0" * 13)
    return _box(b"trak", tkhd + _box(b"mdia", mdhd + hdlr))


def mp4(seconds=10.24, width=720, height=1280, audio=True, audio_seconds=None):
    moov = _full(b"mvhd", struct.pack(">IIII", 0, 0, 1000, int(seconds * 1000)) + b"\0" * 80)
    moov += _trak(b"vide", width, height, 90000, int(seconds * 90000))
    if audio:
        moov += _trak(b"soun", 0, 0, 44100, int((audio_seconds or seconds) * 44100))
    return _box(b"ftyp", b"isom\0\0\0\0isom") + _box(b"moov", moov) + _box(b"mdat", b"\0" * 64)


PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40


def fake_join(files, out):
    total = sum(render_plan.read_boxes(Path(f).read_bytes())["duration"] for f in files)
    Path(out).write_bytes(mp4(total))


# ----- Meta AI as its page shows it, kept across restarts -----------------------------------------

class Crash(BaseException):
    """The program was closed here."""


class FakeMeta:
    def __init__(self, *answers):
        self.answers = list(answers)     # one per message that reaches Meta: ("done", bytes) | ("pending", bytes)
        self.chats, self.files, self.sent = {}, {}, []
        self.crash = None                # "land": inside send after the message arrived · "wait": before reading

    def release(self):
        for chat in self.chats.values():
            for message in chat:
                if message["state"] == "pending":
                    message["state"] = "done"


class FakePage:
    def __init__(self, meta, check=None):
        self.meta, self.url, self.fresh, self.check, self.opened = meta, None, False, check, []

    def open(self, chat=None):
        self.opened.append(chat)
        self.url, self.fresh = chat, not chat

    def chat(self):
        return self.url

    def look(self):
        chat = self.meta.chats.get(self.url, [])
        done = [m for m in chat if m["state"] == "done"]
        return dict(mine=len(chat), images=[m["src"] for m in done if m["kind"] == "image"],
                    videos=[m["src"] for m in done if m["kind"] == "video"],
                    busy=any(m["state"] == "pending" for m in chat))

    def send(self, text, files=()):
        if self.check:
            self.check(text)
        if not self.url:
            self.url = f"https://www.meta.ai/prompt/c{len(self.meta.chats) + 1}"
            self.meta.chats[self.url] = []
        state, data = self.meta.answers.pop(0)
        kind = "image" if text.startswith("Imagine") else "video"
        src = f"https://video.fbcdn.net/{len(self.meta.files)}"
        self.meta.files[src] = data
        self.meta.chats[self.url].append(dict(kind=kind, state=state, src=src, text=text))
        self.meta.sent.append((kind, text, list(files)))
        self.fresh = False
        if self.meta.crash == "land":
            self.meta.crash = None
            raise Crash()

    def wait(self, kind, before, timeout):
        if self.meta.crash == "wait":
            self.meta.crash = None
            raise Crash()
        last = self.meta.chats[self.url][-1]
        if last["state"] == "pending":
            raise meta_render.MetaPending("ยังไม่ได้ผล")
        if last["state"] == "refused":
            raise meta_render.MetaRefused("Meta AI ไม่ทำให้")
        if last["state"] == "quota":
            raise meta_render.MetaQuota("ใช้ครบโควตาแล้ว")
        return last["src"]

    def download(self, src):
        return self.meta.files[src]


def pages(meta, check=None):
    def open_page():
        from contextlib import contextmanager

        @contextmanager
        def opened():
            yield FakePage(meta, check)
        return opened()
    return open_page


def made_task(length=10):
    t = dict(id=TASK_ID, row="r" * 32, product=dict(PRODUCT), config=dict(ai=AI_ID, designs=["review"], length=length))
    plan, errors = creative_plan.check(answer(length), t)
    assert not errors, errors
    plan["hash"] = creative_plan.fingerprint(plan)
    t["creative"] = plan
    return t


class RenderCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "tasks" / TASK_ID
        self.folder.mkdir(parents=True)
        (self.folder / "reference.jpg").write_bytes(b"\xff\xd8product")
        no_probe = patch.object(render_plan, "_ffprobe_path", return_value=None)
        no_probe.start()
        self.addCleanup(no_probe.stop)
        no_ffmpeg = patch.object(media_tools, "ffmpeg", return_value=None)
        no_ffmpeg.start()
        self.addCleanup(no_ffmpeg.stop)

    def render(self, meta, task=None, check=None):
        return meta_render.render(task or made_task(), self.folder, pages(meta, check), join=fake_join)

    def ledger(self):
        return render_plan.load_ledger(self.folder)


# ----- the MP4 checks -----------------------------------------------------------------------------

class ClipCheckTests(unittest.TestCase):
    def test_the_box_reader_finds_size_length_and_sound(self):
        info = render_plan.read_boxes(mp4(10.24))
        self.assertEqual((info["width"], info["height"], info["duration"]), (720, 1280, 10.24))
        self.assertTrue(info["video"] and info["audio"])
        self.assertEqual(render_plan.problems(info, 10), "")

    def test_wrong_shape_length_or_missing_sound_is_refused(self):
        self.assertIn("9:16", render_plan.problems(render_plan.read_boxes(mp4(width=1280, height=720)), 10))
        self.assertIn("ไม่ตรงบท", render_plan.problems(render_plan.read_boxes(mp4(5)), 10))
        self.assertIn("เสียง", render_plan.problems(render_plan.read_boxes(mp4(audio=False)), 10))
        self.assertIn("เสียง", render_plan.problems(render_plan.read_boxes(mp4(audio_seconds=3)), 10))
        with self.assertRaises(ValueError):
            render_plan.read_boxes(b"not a video at all")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg/ffprobe not on this computer")
    def test_ffprobe_and_the_box_reader_agree_and_parts_join(self):
        with tempfile.TemporaryDirectory() as temp:
            files = []
            for index in (1, 2):
                path = Path(temp) / f"p{index}.mp4"
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=90x160:r=5",
                                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=22050", "-t", "10",
                                "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(path)], check=True, timeout=120)
                files.append(path)
            by_tool = render_plan.probe(files[0])
            by_boxes = render_plan.read_boxes(files[0].read_bytes())
            self.assertEqual((by_tool["width"], by_tool["height"]), (by_boxes["width"], by_boxes["height"]))
            self.assertAlmostEqual(by_tool["duration"], by_boxes["duration"], delta=0.2)
            self.assertEqual(render_plan.problems(by_tool, 10), "")
            out = Path(temp) / "joined.mp4"
            render_plan.join_parts(files, out)
            self.assertEqual(render_plan.problems(render_plan.probe(out), 20), "")


# ----- making the clip ----------------------------------------------------------------------------

class RenderTests(RenderCase):
    def test_a_ten_second_clip_is_one_picture_and_one_clip(self):
        meta = FakeMeta(("done", PNG), ("done", mp4()))
        result = self.render(meta)
        self.assertEqual([k for k, _, _ in meta.sent], ["image", "video"])
        self.assertEqual(meta.sent[0][2], [str(self.folder / "reference.jpg")], "the real product photo goes along")
        self.assertIn("«", meta.sent[1][1])
        self.assertEqual(result["video"]["seconds"], 10)
        receipt = render_plan.require_receipt(self.folder, made_task()["creative"]["hash"])
        self.assertEqual(receipt["outputHash"], render_plan.digest((self.folder / "clip.mp4").read_bytes()))
        self.assertTrue(all(r["id"] for r in self.ledger()["requests"]))

    def test_parts_are_chained_and_each_is_saved_before_the_next_is_asked(self):
        meta = FakeMeta(("done", PNG), ("done", mp4()), ("done", mp4()), ("done", mp4()))
        seen = []

        def check(text):
            ledger = self.ledger()
            seen.append(sorted(ledger["parts"]) if ledger else [])
            unknown = render_plan.open_requests(ledger)
            self.assertEqual([r["id"] for r in unknown], [ledger["requests"][-1]["id"]],
                             "only the request being sent is unknown")
        result = self.render(meta, made_task(30), check)
        self.assertEqual(seen, [[], [], ["1"], ["1", "2"]])
        self.assertIn("2 of 3", meta.sent[2][1])
        self.assertEqual(result["video"]["seconds"], 30)
        self.assertEqual(render_plan.probe(self.folder / "clip.mp4")["duration"], 30.72)
        self.assertEqual(len({r["chat"] for r in self.ledger()["requests"]}), 1, "every part in the same chat")

    def test_a_crash_after_the_request_never_sends_it_again(self):
        meta = FakeMeta(("done", PNG), ("pending", mp4()), ("done", mp4()))
        meta.crash = "wait"
        with self.assertRaises(Crash):
            self.render(meta, made_task(20))
        self.assertEqual([k for k, _, _ in meta.sent], ["image"], "crashed while reading the picture")
        # Opened again: the picture is there, so it is taken, and part 1 is asked once.
        result = self.render(meta, made_task(20))
        self.assertEqual(result["wait"], meta_render.CHECK_LATER)
        self.assertEqual([k for k, _, _ in meta.sent], ["image", "video"])
        meta.crash = "wait"
        with self.assertRaises(Crash):
            self.render(meta, made_task(20))
        self.assertEqual(len(meta.sent), 2, "a restart only looks")
        meta.release()
        result = self.render(meta, made_task(20))
        self.assertEqual([k for k, _, _ in meta.sent], ["image", "video", "video"])
        self.assertEqual(result["video"]["seconds"], 20)

    def test_a_crash_inside_send_is_looked_up_in_the_chat(self):
        meta = FakeMeta(("done", PNG), ("done", mp4()))
        meta.crash = "land"
        with self.assertRaises(Crash):
            self.render(meta)
        request = self.ledger()["requests"][0]
        self.assertEqual(request["state"], "intent", "written before sending")
        # The first message of a new chat: the chat address was never seen, so a person must decide.
        result = self.render(meta)
        self.assertTrue(result["stop"])
        self.assertEqual(len(meta.sent), 1)
        self.assertEqual(render_plan.summary(self.folder)["unclear"], [request["id"]])
        meta_render.abandon(self.folder, request["id"])
        meta.answers.insert(0, ("done", PNG))
        result = self.render(meta)
        self.assertEqual(len(meta.sent), 3, "only after the person said so")
        self.assertEqual(result["video"]["seconds"], 10)

    def test_a_message_that_never_arrived_may_be_sent(self):
        meta = FakeMeta(("done", PNG), ("done", mp4()))
        self.render(meta)
        ledger = self.ledger()
        # As if the program stopped after writing the intent of part 1 but before Meta got it.
        part = next(r for r in ledger["requests"] if r["kind"] == "video")
        part.update(state="intent", mineBefore=2)
        ledger["parts"] = {}
        render_plan.save_ledger(self.folder, ledger)
        (self.folder / render_plan.RECEIPT).unlink()
        meta.answers.append(("done", mp4()))
        self.render(meta)
        self.assertEqual(self.ledger()["requests"][1]["state"], "unsent")
        self.assertEqual(len(meta.sent), 3)

    def test_wrong_aspect_or_length_is_rejected_and_never_becomes_the_clip(self):
        for bad in (mp4(width=1280, height=720), mp4(4)):
            with self.subTest(bad=len(bad)):
                shutil.rmtree(self.folder)
                self.folder.mkdir(parents=True)
                (self.folder / "reference.jpg").write_bytes(b"\xff\xd8product")
                meta = FakeMeta(("done", PNG), ("done", bad), ("done", bad))
                result = self.render(meta)
                self.assertTrue(result["stop"])
                self.assertEqual(len(meta.sent), 1 + render_plan.MAX_TRIES)
                self.assertFalse((self.folder / "clip.mp4").exists())
                self.assertIsNone(render_plan.require_receipt(self.folder))
                states = [r["state"] for r in self.ledger()["requests"]]
                self.assertEqual(states, ["done", "rejected", "rejected"])

    def test_a_rejected_part_is_asked_again_once_and_a_good_one_is_kept(self):
        meta = FakeMeta(("done", PNG), ("done", mp4(width=1280, height=720)), ("done", mp4()))
        result = self.render(meta)
        self.assertEqual(result["video"]["width"], 720)

    def test_a_refusal_is_known_so_one_more_try_is_allowed(self):
        meta = FakeMeta(("done", PNG), ("refused", b""), ("done", mp4()))
        self.assertEqual(self.render(meta)["video"]["seconds"], 10)
        self.assertEqual([r["state"] for r in self.ledger()["requests"]], ["done", "refused", "done"])

    def test_a_finished_clip_is_not_made_again(self):
        meta = FakeMeta(("done", PNG), ("done", mp4()))
        self.render(meta)
        self.render(meta)
        self.assertEqual(len(meta.sent), 2)

    def test_a_new_script_keeps_the_old_evidence_but_waits_for_an_unknown_request(self):
        meta = FakeMeta(("done", PNG), ("pending", mp4()))
        self.render(meta)
        changed = made_task()
        changed["creative"]["scene"] = "ร้านกาแฟ"
        changed["creative"]["hash"] = creative_plan.fingerprint(changed["creative"])
        result = self.render(meta, changed)
        self.assertTrue(result["stop"])
        self.assertEqual(len(meta.sent), 2)
        meta.release()
        self.render(meta)
        meta.answers += [("done", PNG), ("done", mp4())]
        result = self.render(meta, changed)
        self.assertEqual(result["video"]["seconds"], 10)
        self.assertTrue(list(self.folder.glob("render-ledger.*.json")), "the old ledger is kept")

    def test_unclear_answers_stop_for_a_person_after_a_few_looks(self):
        meta = FakeMeta(("done", PNG), ("pending", mp4()))
        outcomes = [self.render(meta) for _ in range(render_plan.MAX_LOOKS)]
        self.assertTrue(all(o.get("wait") for o in outcomes[:-1]))
        self.assertTrue(outcomes[-1]["stop"])
        self.assertEqual(len(meta.sent), 2)


def add_ai(engine, connected=True):
    """The Meta AI account as a fresh check in this launch left it, so no real check runs."""
    with engine.lock:
        state = engine.get("state")
        state["accounts"] = [a for a in state["accounts"] if a["id"] != AI_ID] + [dict(
            id=AI_ID, service="ai", name="Meta", connected=connected, pages=[], checkedBoot=engine.boot,
            checkedAt=engine.clock().isoformat(), checks=dict(make=dict(ok=True, reason="")))]
        engine.commit(state)


class StepTests(RenderCase):
    def setUp(self):
        super().setUp()
        self.engine = Engine(self.root)
        self.addCleanup(self.engine.close)
        self.provider = PageProvider(self.engine)
        PageProvider.performed = []
        add_ai(self.engine)

    def perform(self):
        return render_step.perform(self.provider, made_task(), self.engine.snapshot(), "render")

    def test_the_step_uses_the_accounts_own_profile_held_for_it_alone(self):
        PageProvider.meta = FakeMeta(("done", PNG), ("done", mp4()))
        seen = []

        def meta_pages(provider, profile):
            seen.append((profile, set(provider.engine.busy)))
            return pages(PageProvider.meta)
        with patch.object(PageProvider, "meta_pages", meta_pages):
            result = self.perform()
        profile, busy = seen[0]
        self.assertEqual(profile, self.root / "profiles" / AI_ID)
        self.assertIn(account_checks.profile_key(profile), busy)
        self.assertNotIn(account_checks.profile_key(profile), self.engine.busy, "released afterwards")
        self.assertIn("clip", result["video"]["url"])

    def test_with_no_ai_set_the_real_meta_page_is_never_opened(self):
        with patch.object(PageProvider, "meta_pages", None),                 patch.object(meta_render, "chrome_pages", side_effect=AssertionError("real Meta AI")):
            with self.assertRaises(ServiceError) as caught:
                self.perform()
        self.assertTrue(caught.exception.nothing_sent)

    def test_signed_out_and_quota_become_holds(self):
        PageProvider.meta = FakeMeta()
        add_ai(self.engine, connected=False)
        with self.assertRaises(ServiceError) as caught:
            self.perform()
        self.assertEqual((caught.exception.kind, caught.exception.nothing_sent), ("login", True))
        self.assertEqual(PageProvider.meta.sent, [])
        add_ai(self.engine)
        PageProvider.meta = FakeMeta(("quota", b""))
        with self.assertRaises(ServiceError) as caught:
            self.perform()
        self.assertEqual(caught.exception.kind, "credit")
        self.assertFalse(caught.exception.nothing_sent)


class QueueTests(unittest.TestCase):
    """creative → render through the real engine, closed and opened again between the request and its answer."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        PageProvider.meta = FakeMeta(("done", PNG), ("pending", mp4()))
        PageProvider.codex = FakeCodex(answer())
        PageProvider.performed = []
        PageProvider.caps = staticmethod(capabilities.simulation)
        for target, value in ((render_plan, "_ffprobe_path"), (media_tools, "ffmpeg")):
            stub = patch.object(target, value, return_value=None)
            stub.start()
            self.addCleanup(stub.stop)

    def open(self):
        from datetime import datetime
        from scheduler import BKK
        engine = Engine(self.root, clock=lambda: datetime(2026, 12, 25, 9, 5, tzinfo=BKK))
        engine.provider = PageProvider(engine)
        self.addCleanup(lambda: engine.closed.is_set() or engine.close())
        return engine

    def run_once(self, engine):
        engine.tick()
        deadline = time.monotonic() + 10
        while engine.jobs and time.monotonic() < deadline:
            time.sleep(.02)
        return next(t for t in engine.snapshot()["tasks"] if t["id"] == TASK_ID)

    def test_a_restart_between_request_and_answer_spends_no_new_quota(self):
        engine = self.open()
        with engine.lock:
            state = engine.get("state")
            row = dict(id="r" * 32, name="ชุด", sp="", ai=AI_ID, active=False, events=[], designs=["review"],
                       styles=["เพื่อนบอกต่อ"], custom="", length=10, schedule=dict(times=["09:00"], lead=0, jitter=0),
                       dest=dict(fb=dict(on=True, account="", page="", link="comment"),
                                 yt=dict(on=False, account="", link="comment"), ph=dict(on=False, account="")))
            state["rows"].append(row)
            leg = dict(state="wait", attempts=0, retryAt=0, note="", deadline=1798171200.0)   # 11:00 that day
            state["tasks"].append(dict(id=TASK_ID, row=row["id"], name="ชุด", at="2026-12-25T09:00:00+07:00",
                                       start="2026-12-25T09:00:00+07:00", stage="creative", test=True, publish=True, intent="publish",
                                       go=True, slot=None, key="k", attempts=0, retryAt=0, running=False,
                                       design="review", style="เพื่อนบอกต่อ", config=dict(row), legs=dict(fb=leg),
                                       product=dict(PRODUCT), affiliate="https://s.shopee.co.th/abc"))
            engine.commit(state)
        add_ai(engine)
        folder = Path(self.root) / "tasks" / TASK_ID
        folder.mkdir(parents=True)
        (folder / "reference.jpg").write_bytes(b"\xff\xd8product")
        self.assertEqual(self.run_once(engine)["stage"], "render")
        task = self.run_once(engine)
        self.assertEqual(task["stage"], "render")
        self.assertGreater(task["retryAt"], 0, "waits for the answer instead of asking again")
        engine.close()                    # the program is closed while Meta is still making part 1
        PageProvider.meta.release()
        engine = self.open()
        add_ai(engine)                    # signed in again in the new launch
        with engine.lock:
            state = engine.get("state")
            state["tasks"][0]["retryAt"] = 0
            engine.commit(state)
        task = self.run_once(engine)
        self.assertEqual(task["stage"], "publish", "on to the destinations, which this test never runs")
        self.assertEqual(task["video"]["seconds"], 10)
        self.assertEqual(len(PageProvider.meta.sent), 2)
        self.assertEqual(len(PageProvider.codex.requests), 1)
        self.assertEqual(PageProvider.performed, ["creative", "render", "render"])


# ----- the clip page over HTTP --------------------------------------------------------------------

class PageProvider(Provider):
    MODE = "simulation"
    meta = None
    codex = None
    caps = staticmethod(capabilities.simulation)

    def capabilities(self):
        return type(self).caps()

    def catalog(self):
        return CATALOG

    def creative_ai(self, request, folder):
        return type(self).codex(request, folder)

    def meta_pages(self, profile):
        return pages(type(self).meta)

    join_parts = staticmethod(fake_join)
    performed = []

    def perform(self, task, state, step):
        type(self).performed.append(step)
        return super().perform(task, state, step)

    def connect(self, account, progress, cancel=None):
        pass

    def incident(self, task, kind):
        pass


def seed_trial(engine, fb=True):
    """A finished look-only test with a product, an AI account and one Facebook destination."""
    with engine.lock:
        state = engine.get("state")
        row = dict(id="r" * 32, name="ชุดทดลอง", sp="", ai=AI_ID, active=False, events=[], designs=["review"],
                   styles=["เพื่อนบอกต่อ"], custom="", length="auto", schedule=dict(times=["09:00"], lead=0, jitter=0),
                   dest=dict(fb=dict(on=fb, account="", page="", link="comment"),
                             yt=dict(on=False, account="", link="comment"), ph=dict(on=False, account="")))
        state["rows"].append(row)
        state["tasks"].append(dict(id=TASK_ID, row=row["id"], name="ชุดทดลอง", at="2026-12-25T09:00:00+07:00",
                                   start="2026-12-25T09:00:00+07:00", stage="review", test=True, publish=False, intent="preview",
                                   go=False, slot=None, key="k", attempts=0, retryAt=0, running=False,
                                   design="review", style="เพื่อนบอกต่อ", config=dict(row),
                                   legs={}, product=dict(PRODUCT), affiliate="https://s.shopee.co.th/abc"))
        engine.commit(state)
    add_ai(engine)
    folder = engine.root / "tasks" / TASK_ID
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "reference.jpg").write_bytes(b"\xff\xd8product")


class ClipPageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        PageProvider.meta = FakeMeta(("done", PNG), ("done", mp4()))
        PageProvider.codex = FakeCodex(answer())
        PageProvider.performed = []
        PageProvider.caps = staticmethod(capabilities.simulation)
        for target, value in ((render_plan, "_ffprobe_path"), (media_tools, "ffmpeg")):
            stub = patch.object(target, value, return_value=None)
            stub.start()
            self.addCleanup(stub.stop)
        self.server = build_server(0, temp.name, account_factory=simulate.LocalAccount, provider_factory=PageProvider,
                                   scanner_factory=simulate.SimScanner)
        self.engine = self.server.engine
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.seed()

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.phones.close()
        self.engine.close()

    def seed(self):
        seed_trial(self.engine)

    def post(self, **payload):
        request = Request(self.base + "/api/action", data=json.dumps(payload).encode(), method="POST",
                          headers={"Content-Type": "application/json", "X-App-Token": self.server.token,
                                   "Host": f"127.0.0.1:{self.server.server_port}"})
        try:
            with urlopen(request, timeout=10) as reply:
                return reply.status, json.loads(reply.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def get(self, path, headers=None):
        request = Request(self.base + path, headers=headers or {})
        try:
            with urlopen(request, timeout=10) as reply:
                return reply.status, dict(reply.headers), reply.read()
        except HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def task(self):
        return next(t for t in self.engine.snapshot()["tasks"] if t["id"] == TASK_ID)

    def settle(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            job = getattr(self.server, "clip_jobs", {}).get(TASK_ID)
            if job and job["state"] != "running":
                return job
            time.sleep(.05)
        self.fail("the background job did not finish")

    def test_write_edit_render_play_and_download_without_posting(self):
        self.assertEqual(self.post(action="clipCreative", taskId=TASK_ID, length=10)[0], 200)
        self.assertEqual(self.settle()["state"], "done")
        self.assertEqual(self.task()["creative"]["length"], 10)
        status, body = self.post(action="clipEdit", taskId=TASK_ID,
                                 creative=dict(captions=dict(answer()["captions"], fb="ส่งฟรีวันนี้วันเดียว")))
        self.assertEqual(status, 400)
        self.assertIn("โปรโมชัน", body["error"])
        status, body = self.post(action="clipEdit", taskId=TASK_ID, creative=dict(scene="โต๊ะในครัว แสงอุ่น"))
        self.assertEqual((status, body["creative"]["source"]), (200, "person"))
        self.assertEqual(self.post(action="clipRender", taskId=TASK_ID)[0], 200)
        self.assertEqual(self.settle()["state"], "done")
        task = self.task()
        self.assertEqual(task["video"]["seconds"], 10)
        self.assertEqual(task["stage"], "review", "a trial never moves on by itself")
        self.assertEqual(PageProvider.performed, ["render"], "no posting step was ever called")
        status, headers, raw = self.get("/api/clip-file?task=" + TASK_ID + "&kind=clip", {"Range": "bytes=0-9"})
        self.assertEqual((status, len(raw), headers["Content-Range"].split("/")[0]), (206, 10, "bytes 0-9"))
        status, headers, raw = self.get("/api/clip-file?task=" + TASK_ID + "&kind=clip&download=1")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertEqual(render_plan.digest(raw), task["video"]["hash"])
        status, _, raw = self.get("/api/clip-status?task=" + TASK_ID)
        self.assertEqual(json.loads(raw)["render"]["receipt"]["outputHash"], task["video"]["hash"])
        self.assertEqual(self.get("/api/clip-file?task=../../x&kind=clip")[0], 400)

    def test_send_to_queue_only_when_asked_and_only_when_this_build_can_post(self):
        self.post(action="clipCreative", taskId=TASK_ID, length=10)
        self.settle()
        status, body = self.post(action="clipQueue", taskId=TASK_ID)
        self.assertEqual(status, 400, "there is no clip yet")
        self.post(action="clipRender", taskId=TASK_ID)
        self.settle()
        PageProvider.caps = staticmethod(capabilities.production)
        status, body = self.post(action="clipQueue", taskId=TASK_ID)
        self.assertEqual((status, body.get("code")), (409, "NOT_AVAILABLE"))
        self.assertEqual(self.post(action="clipRender", taskId=TASK_ID)[0], 409)
        self.assertEqual(self.task()["stage"], "review")
        PageProvider.caps = staticmethod(capabilities.simulation)
        self.assertEqual(self.post(action="clipQueue", taskId=TASK_ID)[0], 200)
        task = self.task()
        self.assertEqual((task["stage"], task["intent"], list(task["legs"])), ("publish", "hold", ["fb"]),
                         "kept by default; nothing is sent until the person asks")
        self.assertFalse(task["go"])
        self.assertEqual(self.post(action="clipEdit", taskId=TASK_ID, creative=dict(scene="x" * 10))[0], 400)


if __name__ == "__main__":
    unittest.main()


class ClipScreenTests(BrowserCase):
    """The page in a real Chrome with temporary data, fake Codex and fake Meta AI."""
    provider, simulated = PageProvider, False

    def setUp(self):
        PageProvider.meta = FakeMeta(("done", PNG), ("done", mp4()))
        PageProvider.codex = FakeCodex(answer())
        PageProvider.performed = []
        PageProvider.caps = staticmethod(capabilities.simulation)
        for target, value in ((render_plan, "_ffprobe_path"), (media_tools, "ffmpeg")):
            stub = patch.object(target, value, return_value=None)
            stub.start()
            self.addCleanup(stub.stop)
        super().setUp()
        seed_trial(self.engine)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def test_pick_write_edit_render_and_play_without_posting(self):
        self.open("clips")
        self.text("Flow", "nav .active")
        self.text("ทดลองสร้างคลิป", "main h1")
        self.page.locator('[data-action="clipPick:%s"]' % TASK_ID).click()
        self.page.locator('[data-action="clipCreative"]').click()
        self.page.locator("#clipPart0").wait_for(timeout=WAIT)
        self.assertIn("ใครกำลังหา", self.page.locator("#clipCapfb").input_value())
        self.page.locator("#clipScene").fill("โต๊ะในครัว แสงอุ่น")
        self.page.locator('[data-action="clipEdit"]').click()
        self.text("แก้เอง")
        self.page.locator('[data-action="clipRender"]').click()
        self.page.locator(".clip-player video").wait_for(timeout=WAIT)
        self.text("ดาวน์โหลดคลิป")
        self.assertTrue(self.page.locator('[data-action="clipQueue"]').is_enabled())
        self.shot("clips-made.png")
        self.assertEqual(PageProvider.performed, ["render"], "no posting step ran")
        self.assertEqual(self.errors, [])

    def test_a_build_that_cannot_render_says_why_and_offers_no_button(self):
        PageProvider.caps = staticmethod(capabilities.production)
        self.open("clips")
        self.page.locator('[data-action="clipPick:%s"]' % TASK_ID).click()
        self.assertTrue(self.page.locator('[data-action="clipCreative"]').is_disabled())
        self.text(capabilities.REASONS["creative"])
        self.assertTrue(self.page.locator('[data-action="clipQueue"]').is_disabled())
        self.page.set_viewport_size(dict(width=390, height=844))
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390)
        self.shot("clips-off.png")
        self.assertEqual(self.errors, [])
