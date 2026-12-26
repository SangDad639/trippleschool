"""Facebook Reels posting rules with a fake browser layer. Nothing leaves this process."""
from contextlib import contextmanager
import copy
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import account_checks
import capabilities
import facebook_publish as flow
import legs
from engine import BKK, Engine
from errors import ServiceError
from providers import Provider

TASK = "a" * 32
FB, YT = "f" * 32, "e" * 32
CHANNEL = "UC" + "x" * 22
LINK = "https://s.shopee.co.th/abc123"
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=BKK)


class Crash(BaseException):
    """The program died at this point: nothing after it ran, nothing was recorded."""


class FakeSite:
    """Stands in for the signed-in service. Keeps what was 'published' so a second post shows."""

    def __init__(self, targets=("123", CHANNEL)):
        self.targets = set(targets)
        self.signed_in = True
        self.posts, self.comments, self.calls = [], {}, []
        self.crash = self.fail = None
        self.hidden = self.comment_hidden = self.private = False
        self.give_id = True

    def sign_in(self, account):
        self.calls.append("sign_in")
        if not self.signed_in:
            raise ServiceError("login", "หลุดจากระบบ")

    def use_target(self, target, folder=None):
        self.calls.append("use_target")
        if target["id"] not in self.targets:
            raise flow.hold("สลับเป็นเพจที่เลือกไม่ได้")

    def find_post(self, target, marker, hint=None, wait=0):
        self.calls.append("find_post")
        if self.hidden:
            return None
        found = [p for p in self.posts if p["target"] == target["id"] and marker in p["text"]]
        return dict(id=found[0]["id"], url="https://example.test/" + found[0]["id"],
                    public=found[0]["public"]) if found else None

    def upload(self, target, clip, job, before_send):
        self.calls.append("upload")
        if self.fail == "upload-before-send":
            raise RuntimeError("ไม่พบปุ่มเผยแพร่")
        before_send()
        if self.fail == "upload-after-send":
            raise RuntimeError("เน็ตหลุด")
        job.pressing()                  # YouTube: the file is up by now, this is its Publish button
        post = dict(id=str(1000 + len(self.posts)), target=target["id"], text=job.caption, title=job.title,
                    public=not self.private, clip=Path(clip))
        self.posts.append(post)
        if self.crash == "after-upload":
            raise Crash()
        return dict(id=post["id"]) if self.give_id else {}

    def find_comment(self, post, link, wait=0):
        self.calls.append("find_comment")
        return not self.comment_hidden and any(link in t for t in self.comments.get(post["id"], []))

    def comment(self, post, text, before_send):
        self.calls.append("comment")
        if self.fail == "comment-before-send":
            raise RuntimeError("ยังระบุช่องคอมเมนต์ไม่ได้")
        before_send()
        self.comments.setdefault(post["id"], []).append(text)
        if self.crash == "after-comment":
            raise Crash()

    def count(self, name):
        return self.calls.count(name)


def opener(site, opened, close_error=None):
    @contextmanager
    def open_site(profile):
        opened.append(Path(profile))
        yield site
        if close_error:
            raise close_error
    return open_site


def fresh_leg():
    return dict(state="wait", attempts=0, retryAt=0, note="", deadline=(NOW + timedelta(hours=2)).timestamp())


def accounts():
    ok = dict(ok=True, reason="")
    return [dict(id=FB, service="fb", name="Facebook", connected=True, pages=[dict(id="123", name="เพจร้าน")],
                 checks=dict(signedIn=ok, post=ok)),
            dict(id=YT, service="yt", name="YouTube", connected=True, channels=[dict(id=CHANNEL, name="ช่องร้าน", handle="@shop")],
                 checks=dict(signedIn=ok, post=ok))]


def add_checked(engine, items):
    """Save accounts the way a live check in this launch leaves them, so no Chrome is needed to look again."""
    with engine.lock:
        state = engine.get("state")
        known = {a["id"] for a in items}
        state["accounts"] = [a for a in state["accounts"] if a["id"] not in known] + [
            dict(a, checkedAt=engine.clock().isoformat(), checkedBoot=engine.boot) for a in items]
        engine.commit(state)


def look_again(provider, account, folder, progress, cancel, recheck):
    """A live check that finds the account as it was saved (account_checks._check opens Chrome)."""
    checks = dict(signedIn=dict(ok=True, reason=""))
    if account["service"] == "yt":
        return dict(name=account["name"], channels=[dict(c, selected=n == 0) for n, c in enumerate(account["channels"])],
                    studio="", checks=checks)
    return dict(name=account["name"], pages=account["pages"], pagesScanComplete=True, pagesUnresolved=0, checks=checks)


class PostCase(unittest.TestCase):
    """One task with Facebook and YouTube on, the queue's leg rules applied by hand between tries."""
    STEP = "fb"
    MODULE = "facebook_publish"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.engine = Engine(self.root, None, clock=lambda: NOW)
        self.addCleanup(self.engine.close)
        self.provider = self.engine.provider = Provider(self.engine)
        self.provider.capabilities = capabilities.simulation
        self.folder = self.root / "tasks" / TASK
        self.folder.mkdir(parents=True)
        (self.folder / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
        self.task = dict(id=TASK, affiliate=LINK, video="clip.mp4",
                         creative=dict(captions=dict(fb="แก้วเก็บความเย็น 12 ชั่วโมง",
                                                     yt=dict(title="แก้ว <เย็น> นาน", text="แก้วเก็บความเย็น"))),
                         config=dict(dest=dict(fb=dict(on=True, account=FB, page="123", link="comment"),
                                               yt=dict(on=True, account=YT, link="comment"))),
                         legs=dict(fb=fresh_leg(), yt=fresh_leg()))
        self.state = dict(accounts=accounts())
        self.site, self.opened = FakeSite(), []
        self.use_opener(opener(self.site, self.opened))

    def use_opener(self, fn):
        started = patch(self.MODULE + ".open_site", fn)
        started.start()
        self.addCleanup(started.stop)

    @property
    def leg(self):
        return self.task["legs"][self.STEP]

    def attempt(self):
        """One try, recorded the way the engine records it. A crash leaves the leg as a restart finds it."""
        with self.engine.lock:
            saved = self.engine.get("state")
            saved["accounts"] = []
            saved["rows"] = [dict(id="row", name="ชุด", active=True, events=[], dest=copy.deepcopy(self.task["config"]["dest"]))]
            saved["tasks"] = [dict(copy.deepcopy(self.task), row="row", stage="publish", intent="publish", go=True)]
            self.engine.commit(saved)
        add_checked(self.engine, self.state["accounts"])
        try:
            result = self.provider.perform(copy.deepcopy(self.task), copy.deepcopy(self.state), self.STEP)
        except ServiceError as error:
            legs.apply_error(self.leg, error, NOW)
            return error
        except Crash:
            self.leg.update(submitted=True, retryAt=0)       # Engine._recover after the restart
            return "crash"
        legs.apply_result(self.leg, result, NOW)
        return result


class FacebookPostTests(PostCase):
    def test_link_in_caption_posts_once_and_reads_the_reel_back(self):
        self.task["config"]["dest"]["fb"]["link"] = "caption"
        result = self.attempt()
        self.assertEqual(result["state"], "done")
        self.assertEqual(self.leg["state"], "done")
        self.assertEqual(self.leg["receipt"], "1000")
        self.assertEqual(result["link"], dict(placement="caption", state="inCaption"))
        text = self.site.posts[0]["text"]
        self.assertIn(LINK, text)
        self.assertIn(flow.marker_for(TASK), text)
        self.assertLess(self.site.calls.index("upload"), self.site.calls.index("find_post"),
                        "a fresh post is not looked for first, only read back after sending")
        self.assertEqual(self.opened, [self.root / "profiles" / FB])

    def test_link_comment_is_a_separate_step_on_the_same_post(self):
        first = self.attempt()
        self.assertEqual((first["state"], first["link"]["state"]), ("comment", "pending"))
        self.assertNotIn(LINK, self.site.posts[0]["text"], "the link waits for its comment")
        self.assertEqual(self.site.count("comment"), 0)
        second = self.attempt()
        self.assertEqual(second["state"], "done")
        self.assertEqual(second["link"]["state"], "done")
        self.assertEqual(self.site.count("upload"), 1)
        self.assertEqual(self.site.comments["1000"], [flow.LINK_LEAD + LINK])
        self.assertEqual(self.leg["url"], "https://example.test/1000")

    def test_crash_after_post_before_the_result_is_saved_finds_the_post(self):
        self.site.crash = "after-upload"
        self.assertEqual(self.attempt(), "crash")
        self.site.crash = None
        result = self.attempt()
        self.assertEqual(result["state"], "comment")
        self.assertEqual(self.leg["receipt"], "1000")
        self.assertEqual(self.site.count("upload"), 1, "no second post")
        self.assertEqual(len(self.site.posts), 1)

    def test_crash_after_post_before_the_comment_adds_the_comment_only(self):
        self.assertEqual(self.attempt()["state"], "comment")
        self.leg.update(submitted=True)                 # cut off while the comment step was claimed
        self.site.calls.clear()
        result = self.attempt()
        self.assertEqual(result["state"], "done")
        self.assertNotIn("upload", self.site.calls)
        self.assertNotIn("find_post", self.site.calls, "the kept post id is used as it is")
        self.assertEqual(self.site.count("comment"), 1)

    def test_crash_after_the_comment_is_sent_does_not_comment_twice(self):
        self.attempt()
        self.site.crash = "after-comment"
        self.assertEqual(self.attempt(), "crash")
        self.site.crash = None
        self.assertEqual(self.attempt()["state"], "done")
        self.assertEqual(self.site.comments["1000"], [flow.LINK_LEAD + LINK])

    def test_failed_comment_keeps_the_post_and_retries_only_the_comment(self):
        self.attempt()
        self.site.fail = "comment-before-send"
        error = self.attempt()
        self.assertTrue(error.nothing_sent)
        self.assertIn("ขึ้นแล้ว", str(error))
        self.assertIn("แปะลิงก์ในคอมเมนต์ไม่สำเร็จ", str(error))
        self.assertEqual((self.leg["state"], self.leg["receipt"]), ("retry", "1000"))
        self.site.fail = None
        self.assertEqual(self.attempt()["state"], "done")
        self.assertEqual(self.site.count("upload"), 1)
        self.assertEqual(self.site.count("comment"), 2)

    def test_a_sent_comment_that_does_not_show_is_never_sent_again(self):
        self.attempt()
        self.site.comment_hidden = True
        first = self.attempt()
        second = self.attempt()
        self.assertFalse(first.nothing_sent)
        self.assertIn("ไม่แปะซ้ำ", str(second))
        self.assertEqual(self.site.count("comment"), 1)
        self.site.comment_hidden = False
        self.assertEqual(self.attempt()["state"], "done")

    def test_a_sent_post_that_does_not_show_is_never_sent_again(self):
        self.site.hidden = True
        first = self.attempt()
        self.assertFalse(first.nothing_sent)
        self.assertTrue(self.leg["submitted"])
        second = self.attempt()
        self.assertIn("ไม่ส่งซ้ำ", str(second))
        self.assertEqual(self.site.count("upload"), 1)
        self.site.hidden = False
        self.assertEqual(self.attempt()["state"], "comment")
        self.assertEqual(len(self.site.posts), 1)

    def test_intent_on_disk_is_honoured_even_when_the_leg_forgot(self):
        self.site.hidden, self.site.crash = True, "after-upload"
        self.attempt()
        self.task["legs"]["fb"] = fresh_leg()           # e.g. state restored from an older copy
        error = self.attempt()
        self.assertIn("ไม่ส่งซ้ำ", str(error))
        self.assertFalse(error.nothing_sent, "an earlier try sent it, so it may be public")
        self.assertTrue(self.leg["submitted"])
        self.assertEqual(self.site.count("upload"), 1)

    def test_check_only_answers_absent_and_the_leg_is_missed(self):
        self.leg.update(submitted=True, checkOnly=True)
        self.assertEqual(self.attempt(), dict(state="absent"))
        self.assertEqual(self.leg["state"], "missed")
        self.assertNotIn("upload", self.site.calls)

    def test_check_only_says_when_the_button_had_been_pressed(self):
        self.site.hidden, self.site.crash = True, "after-upload"
        self.attempt()
        self.site.crash = None
        self.leg.update(checkOnly=True)
        self.assertEqual(self.attempt(), dict(state="absent", pressed=True), "the Page may list it later")
        self.assertEqual(self.site.count("upload"), 1)
        intent = self.folder / "fb-post-intent.json"
        intent.replace(self.folder / "fb-post-intent.not-sent.json")        # proven never pressed
        self.assertEqual(self.attempt(), dict(state="absent"))

    def test_a_row_moved_to_another_page_gets_no_comment_on_the_old_post(self):
        self.site.crash = "after-upload"
        self.attempt()
        self.site.crash = None
        self.leg.update(checkOnly=True, retired=True)       # actions._drop_retargeted
        self.assertEqual(self.attempt()["state"], "comment")
        self.assertTrue(self.leg["checkOnly"])
        result = self.attempt()
        self.assertEqual((result["state"], result["link"]["state"]), ("done", "skipped"))
        self.assertEqual(result["note"], flow.LINK_SKIPPED)
        self.assertEqual((self.site.count("comment"), self.site.comments), (0, {}))

    def test_check_only_finds_a_post_that_did_go_out(self):
        self.site.crash = "after-upload"
        self.attempt()
        self.leg.update(checkOnly=True)
        self.site.crash = None
        result = self.attempt()
        self.assertEqual((result["state"], self.leg["receipt"]), ("comment", "1000"))
        self.assertEqual(self.site.count("upload"), 1)

    def test_page_missing_from_the_account_holds_without_opening_chrome(self):
        self.task["config"]["dest"]["fb"]["page"] = "999"
        error = self.attempt()
        self.assertEqual(error.kind, "target", "the Page has to be chosen again, not signed in again")
        self.assertTrue(error.nothing_sent)
        self.assertIn("เพจ", str(error))
        self.assertEqual(self.leg["state"], "hold")
        self.assertEqual(self.opened, [])

    def test_page_the_browser_cannot_act_as_holds_before_upload(self):
        self.site.targets = set()
        error = self.attempt()
        self.assertEqual((error.kind, error.nothing_sent), ("login", True))
        self.assertNotIn("upload", self.site.calls)

    def test_signed_out_account_holds_before_upload(self):
        self.site.signed_in = False
        error = self.attempt()
        self.assertEqual((error.kind, error.nothing_sent, self.leg["state"]), ("login", True, "hold"))
        self.assertNotIn("upload", self.site.calls)

    def test_not_connected_or_removed_account_holds(self):
        self.state["accounts"][0]["connected"] = False
        self.assertEqual(self.attempt().kind, "login")
        self.state["accounts"] = self.state["accounts"][1:]
        self.assertEqual(self.attempt().kind, "login")
        self.assertEqual(self.opened, [])

    def test_failure_before_the_send_says_nothing_was_sent(self):
        self.site.fail = "upload-before-send"
        error = self.attempt()
        self.assertTrue(error.nothing_sent)
        self.assertNotIn("submitted", self.leg)
        self.assertFalse((self.folder / "fb-post-intent.json").exists())

    def test_failure_after_the_send_is_treated_as_maybe_public(self):
        self.site.fail = "upload-after-send"
        error = self.attempt()
        self.assertFalse(error.nothing_sent)
        self.assertTrue(self.leg["submitted"])
        self.assertTrue((self.folder / "fb-post-intent.json").exists())

    def test_clip_outside_the_task_folder_is_refused(self):
        outside = self.root / "other.mp4"
        outside.write_bytes(b"0" * 10)
        for value in (str(outside), "../other.mp4", "clip.mov", "", "missing.mp4"):
            self.task["video"] = value
            error = self.attempt()
            self.assertTrue(error.nothing_sent, value)
        self.assertNotIn("upload", self.site.calls)

    def test_media_address_of_the_clip_is_accepted(self):
        self.task["video"] = f"/media/{TASK}/clip.mp4"
        self.assertEqual(self.attempt()["state"], "comment")
        self.assertEqual(self.site.posts[0]["clip"], (self.folder / "clip.mp4").resolve())

    def test_bad_link_or_missing_caption_sends_nothing(self):
        self.task["affiliate"] = "https://shopee.co.th/product/1/2"
        self.assertTrue(self.attempt().nothing_sent)
        self.task["affiliate"] = LINK
        self.task["creative"] = {}
        self.assertTrue(self.attempt().nothing_sent)
        self.assertNotIn("upload", self.site.calls)

    def test_a_task_saved_without_destinations_sends_nothing(self):
        for broken in (dict(id=TASK, legs=dict(fb={})), dict(id=TASK, config={}, legs={})):
            with self.assertRaises(ServiceError) as caught:
                self.provider.perform(broken, self.state, "fb")
            self.assertTrue(caught.exception.nothing_sent)
        self.assertEqual(self.opened, [])

    def test_chrome_failing_to_close_after_the_post_keeps_the_result(self):
        self.use_opener(opener(self.site, self.opened, RuntimeError("Chrome ปิดไม่ลง")))
        self.assertEqual(self.attempt()["state"], "comment")

    def test_chrome_failing_to_open_sends_nothing(self):
        @contextmanager
        def broken(profile):
            raise RuntimeError("ไม่พบ Google Chrome")
            yield
        self.use_opener(broken)
        error = self.attempt()
        self.assertTrue(error.nothing_sent)
        self.assertIn("Chrome", str(error))


class LinkMatchTests(unittest.TestCase):
    def test_redirects_and_trailing_slash_match_only_the_same_short_link(self):
        wrapped = "https://l.facebook.com/l.php?u=https%3A%2F%2Fs.shopee.co.th%2Fabc123%3Ffbclid%3Dx&h=1"
        self.assertTrue(flow.same_link(wrapped, LINK))
        self.assertTrue(flow.same_link(LINK + "/", LINK))
        self.assertTrue(flow.same_link("https://www.youtube.com/redirect?q=" + LINK, LINK))
        self.assertFalse(flow.same_link("https://s.shopee.co.th/other", LINK))
        self.assertFalse(flow.same_link("https://s.shopee.co.th.evil.test/abc123", LINK))
        self.assertFalse(flow.same_link(LINK, "https://shopee.co.th/abc123"))


class Rig(Provider):
    """The real Provider for posting, with pretend search, script and clip steps."""

    def capabilities(self):
        return capabilities.simulation()

    def perform(self, task, state, step):
        if step == "search":
            return dict(product=dict(name="แก้ว"), affiliate=LINK)
        if step == "creative":
            return dict(creative=dict(captions=dict(fb="แก้วเย็น", yt="แก้วเย็น", ph="แก้วเย็น")))
        if step == "render":
            folder = self.engine.root / "tasks" / task["id"]
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "clip.mp4").write_bytes(b"0" * 64)
            return dict(video="clip.mp4")
        return super().perform(task, state, step)

    def incident(self, task, kind):
        pass


class QueueTests(unittest.TestCase):
    """The same steps inside the real queue, closed and opened again like a crashed program."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.now = temp.name, NOW
        self.site, self.opened = FakeSite(), []
        for name in ("facebook_publish", "youtube_publish"):
            started = patch(name + ".open_site", opener(self.site, self.opened))
            started.start()
            self.addCleanup(started.stop)
        started = patch.object(account_checks, "_check", look_again)
        started.start()
        self.addCleanup(started.stop)
        self.engine = self.open_engine()
        self.addCleanup(lambda: self.engine.close())
        add_checked(self.engine, accounts())
        with self.engine.lock:
            state = self.engine.get("state")
            ids = dict(sp="1" * 32, ai="2" * 32, fb=FB, yt=YT, ph="3" * 32)
            for key in ("sp", "ai", "ph"):
                state["accounts"].append(dict(id=ids[key], service=key, name=key, connected=True, pages=[]))
            self.engine.commit(state)
        self.engine.action({"action": "add"})
        self.row = self.engine.snapshot()["rows"][-1]["id"]
        self.engine.action({"action": "row", "id": self.row, "value": dict(
            sp=ids["sp"], ai=ids["ai"], designs=["authentic"], styles=["friend"], productRules=dict(terms="แก้ว"),
            dest=dict(fb=dict(on=True, account=FB, page="123", link="comment"),
                      yt=dict(on=True, account=YT, link="caption"), ph=dict(on=False, account=ids["ph"])),
            schedule=dict(times=["10:00"], lead=60, jitter=0))})

    def open_engine(self):
        engine = Engine(self.root, None, clock=lambda: self.now)
        engine.provider = Rig(engine)
        return engine

    def drain(self, rounds=8):
        for _ in range(rounds):
            self.engine.tick()
            deadline = time.time() + 3
            while self.engine.jobs and time.time() < deadline:
                time.sleep(.005)

    def legs(self):
        return {k: leg["state"] for k, leg in self.engine.snapshot()["tasks"][0]["legs"].items()}

    def test_crash_after_posting_then_reopen_posts_nothing_twice(self):
        self.site.crash = "after-upload"
        self.engine.action({"action": "run", "id": self.row})
        self.drain()
        self.now = NOW + timedelta(hours=1)
        self.drain(2)
        cut = self.engine.snapshot()["tasks"][0]["legs"]
        self.assertEqual(len(self.site.posts), 2, "both went out")
        self.assertTrue(all(leg.get("running") and not leg.get("receipt") for leg in cut.values()))
        self.engine.close()                              # the worker died mid-step
        self.site.crash = None
        self.engine = self.open_engine()
        for _ in range(4):
            self.drain()
            self.now += timedelta(minutes=2)
        self.assertEqual(self.legs(), {"fb": "done", "yt": "done"})
        self.assertEqual(self.site.count("upload"), 2, "one Reel and one Short, nothing posted twice")
        self.assertEqual(len(self.site.comments), 1)

    def test_page_missing_holds_only_that_page(self):
        with self.engine.lock:
            state = self.engine.get("state")
            next(a for a in state["accounts"] if a["id"] == FB)["pages"] = []
            self.engine.commit(state)
        self.engine.action({"action": "run", "id": self.row})
        self.drain()
        self.now = NOW + timedelta(hours=1)
        for _ in range(3):
            self.drain()
            self.now += timedelta(minutes=2)
        snapshot = self.engine.snapshot()
        self.assertEqual(self.legs(), {"fb": "hold", "yt": "done"})
        self.assertEqual(snapshot["holds"], {f"target:{FB}:123": "target"}, "the account's other Pages still post")
        self.assertEqual(snapshot["rows"][-1]["hold"], "target", "this set shows that it waits for a person")
        self.assertIn("เพจ", snapshot["tasks"][0]["legs"]["fb"]["note"])
        self.assertEqual([p.name for p in self.opened], [YT])
        with self.engine.lock:
            state = self.engine.get("state")
            next(a for a in state["accounts"] if a["id"] == FB)["pages"] = [dict(id="123", name="เพจร้าน")]
            self.engine.commit(state)
        self.engine.clear_hold(FB)                      # what a successful check of the account does
        for _ in range(3):
            self.drain()
            self.now += timedelta(minutes=2)
        self.assertEqual(self.legs(), {"fb": "done", "yt": "done"})
        self.assertEqual(self.engine.snapshot()["holds"], {})


if __name__ == "__main__":
    unittest.main()
