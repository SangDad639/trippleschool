"""Money: nothing is sent twice, nothing over the approved price, and locked pictures are never remade."""
import io
import json
import socket
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fixtures_jobs as jobs
import harness
import clips
import flow
import kie
import reviews
import status
import statusio
import suno
import timeline

CREATE = f"{kie.API}/jobs/createTask"


class Kie:
    """Stands in for KIE: counts the tasks it was asked to create."""

    def __init__(self):
        self.created, self.fail = [], None

    def request(self, method, url, body=None, headers=None):
        if url != CREATE:
            return {"code": 200, "data": {"state": "success", "taskId": url.rsplit("=", 1)[-1]}}
        self.created.append(body)
        if self.fail:
            raise self.fail
        return {"code": 200, "data": {"taskId": f"new-{len(self.created)}"}}


class Case(unittest.TestCase):
    state = "todo"

    def setUp(self):
        harness.entitled(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), "clips", media=False, state=self.state)
        for name in ("clips.json",):
            cj = statusio.read(self.d / "clips" / name)
            for c in cj["clips"]:
                c.update(chars=[], location="")
                if self.state == "done":
                    (self.d / f"clips/{c['id']}.mp4").write_bytes(b"one " + c["id"].encode())
            statusio.write(self.d / "clips" / name, cj)
        job = statusio.read(self.d / "job.json")
        job["models"] = {}
        statusio.write(self.d / "job.json", job)
        statusio.update(self.d / "status.json", lambda st: st.update(state="running", creditsUsed=0))
        self.kie = Kie()

        def download(d, cid, url, version):
            dest = d / "clips" / f"{cid}.mp4"
            if dest.exists():
                clips.archive(dest, d / "clips/old", f"{cid}_v{version}")
            dest.write_bytes(f"take {version + 1} of {cid}".encode())
        done = {"state": "success", "creditsConsumed": 40, "resultJson": json.dumps({"resultUrls": ["u"]})}
        for target, name, value in ((clips.kie, "request", self.kie.request), (clips, "poll", lambda tid: done),
                                    (clips, "download", download),
                                    (clips, "build", lambda d, c, res, up: ({"model": "happywan/video"}, *clips.call_window(c)))):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_clips(self, *ids, **over):
        args = dict(project=self.d, ids=list(ids) or ["todo"], res=None, dry=False, redo=False, force=True, parallel=1,
                    over_cap=False, resend=False)
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                clips.run(SimpleNamespace(**{**args, **over}))
        except (SystemExit, reviews.Blocked) as stop:  # the command line prints both
            return f"{out.getvalue()}\n{stop}"
        return out.getvalue()

    def clip(self, cid):
        return next(c for c in statusio.read(self.d / "clips/clips.json")["clips"] if c["id"] == cid)


class NoAnswer(Case):
    """The request left this computer but KIE's answer never arrived: it may already be billed."""

    def test_it_is_not_sent_again_by_itself(self):
        self.kie.fail = kie.Unsure("timed out")
        self.run_clips("c01")
        self.kie.fail = None
        said = self.run_clips("c01")
        self.assertEqual(len(self.kie.created), 1)
        self.assertIn("c01", said)
        self.assertIn("อาจคิดเครดิตไปแล้ว", said)

    def test_the_others_still_go_out(self):
        self.kie.fail = kie.Unsure("timed out")
        self.run_clips("c01")
        self.kie.fail = None
        said = self.run_clips("todo")
        self.assertEqual(len(self.kie.created), 5)
        self.assertEqual([self.clip(c)["state"] for c in ("c02", "c03", "c04", "c05")], ["done"] * 4)
        self.assertIn("c01", said)

    def test_sending_again_needs_a_clear_yes(self):
        self.kie.fail = kie.Unsure("timed out")
        self.run_clips("c01")
        self.kie.fail = None
        self.run_clips("c01", resend=True)
        self.assertEqual((len(self.kie.created), self.clip("c01")["state"]), (2, "done"))

    def test_a_task_found_in_the_kie_history_is_collected_for_free(self):
        self.kie.fail = kie.Unsure("timed out")
        self.run_clips("c01")
        self.kie.fail = None
        clips.adopt(SimpleNamespace(project=self.d, id="c01", task="found-1"))
        self.run_clips("c01")
        self.assertEqual((len(self.kie.created), self.clip("c01")["state"], self.clip("c01")["task"]), (1, "done", "found-1"))

    def test_a_program_killed_while_sending_is_treated_the_same(self):
        def killed(cj):
            cj["clips"][0].update(state="run", runPid=999999, sent="2026-12-27T10:00:00")
        statusio.update(self.d / "clips/clips.json", killed)
        self.run_clips("c01")
        self.assertEqual(self.kie.created, [])

    def test_a_clear_refusal_can_simply_be_retried(self):
        for refusal in (RuntimeError("HTTP 402 no credits"), reviews.Blocked("ยังไม่ยืนยัน")):
            self.kie.fail = refusal
            self.run_clips("c01")
        self.kie.fail = None
        self.run_clips("c01")
        self.assertEqual(self.clip("c01")["state"], "done")

    def test_a_failed_remake_does_not_bring_the_old_picture_back_as_new(self):
        self.run_clips("c01")
        self.kie.fail = RuntimeError("HTTP 500")
        self.run_clips("c01", redo=True)
        self.kie.fail = None
        self.run_clips("c01")
        self.assertEqual(len(self.kie.created), 3)
        self.assertEqual(self.clip("c01")["task"], "new-3")
        self.assertIn("new-1", self.clip("c01")["pastTasks"])


    def test_a_failed_task_and_then_a_lost_answer_is_not_paid_twice(self):
        statusio.update(self.d / "clips/clips.json", lambda cj: cj["clips"][0].update(state="error", task="old"))
        done = clips.poll("x")
        with patch.object(clips, "poll", lambda tid: {"state": "fail", "failCode": "500"} if tid == "old" else done):
            self.kie.fail = kie.Unsure("timed out")
            self.run_clips("c01")
            clip = self.clip("c01")
            self.assertEqual((clip["task"], clip["pastTasks"]), ("", ["old"]))
            self.assertEqual(clip["held"], clips.cost_of(clip, "480P"))
            self.kie.fail = None
            said = self.run_clips("c01")
        self.assertEqual(len(self.kie.created), 1)
        self.assertIn("อาจคิดเครดิตไปแล้ว", said)


class SongWithoutAnswer(unittest.TestCase):
    def test_the_message_does_not_invite_to_pay_again(self):
        harness.entitled(self)
        with tempfile.TemporaryDirectory() as tmp, patch.object(kie, "request", side_effect=kie.Unsure("timed out")):
            args = SimpleNamespace(out_dir=str(Path(tmp) / "song"), over_cap=False, model="V6", title="t", style="s", lyrics_file=None, prompt="", gender=None,
                                   duration=None, negative=None, style_weight=None)
            with self.assertRaises(SystemExit) as stop:
                suno.generate(args)
        self.assertIn("อาจคิดเครดิตไปแล้ว", str(stop.exception))
        self.assertIn("resume", str(stop.exception))

    def test_the_next_try_waits_until_someone_looked(self):
        harness.entitled(self)
        with tempfile.TemporaryDirectory() as tmp, patch.object(kie, "request", side_effect=kie.Unsure("timed out")) as asked:
            args = ["generate", str(Path(tmp) / "song"), "--style", "s", "--title", "t"]
            for more in ([], [], ["--checked"]):
                with self.assertRaises(SystemExit):
                    suno.main([*args, *more])
        self.assertEqual(asked.call_count, 2)


class RequestOutcome(unittest.TestCase):
    def outcome(self, error):
        harness.entitled(self)
        with patch.object(kie, "api_key", lambda: "k"), patch.object(kie, "check_review", lambda body: None), \
                patch.object(kie.urllib.request, "urlopen", side_effect=error):
            try:
                kie.request("POST", CREATE, {})
            except RuntimeError as e:
                return isinstance(e, kie.Unsure)

    def test_only_lost_answers_are_unsure(self):
        refused = lambda code: urllib.error.HTTPError(CREATE, code, "x", {}, io.BytesIO(b"{}"))  # noqa: E731
        self.assertTrue(self.outcome(TimeoutError("read timed out")))
        self.assertTrue(self.outcome(ConnectionResetError()))
        self.assertTrue(self.outcome(refused(502)))
        self.assertFalse(self.outcome(refused(422)))
        self.assertFalse(self.outcome(urllib.error.URLError(socket.gaierror(11001, "no dns"))))
        self.assertFalse(self.outcome(urllib.error.URLError(ConnectionRefusedError())))


class Budget(Case):
    def cap(self, credits):
        job = statusio.read(self.d / "job.json")
        job["budget"]["capCredits"] = credits
        statusio.write(self.d / "job.json", job)

    def test_credits_held_by_running_clips_count(self):
        self.cap(100)

        def other(cj):
            cj["clips"][1].update(state="run", runPid=1, task="t", held=80)
        with patch.object(clips, "pid_alive", lambda pid: True):
            statusio.update(self.d / "clips/clips.json", other)
            said = self.run_clips("c01")
        self.assertIn("OVER BUDGET", said)
        self.assertEqual(self.kie.created, [])

    def test_the_hold_is_released_when_the_clip_is_done(self):
        self.run_clips("c01")
        self.assertFalse(self.clip("c01").get("held"))
        self.assertEqual(statusio.read(self.d / "status.json")["creditsUsed"], 40)

    def approve(self, credits, used=0):
        statusio.update(self.d / "status.json", lambda st: st.update(
            reviewSteps=["video"], approvals={"video": {"at": "x", "credits": credits, "used": used}}))

    def test_a_dearer_plan_cancels_the_old_price_approval(self):
        self.approve(20)
        said = self.run_clips("c01")
        self.assertIn("ราคา", said)
        self.assertEqual(self.kie.created, [])
        self.assertNotIn("video", statusio.read(self.d / "status.json")["approvals"])

    def test_the_approved_price_covers_the_approved_clips(self):
        self.approve(200)
        self.run_clips("todo")
        self.assertEqual(len(self.kie.created), 5)

    def test_money_kept_for_fixes_is_not_spent_on_first_takes(self):
        price = clips.cost_of(self.clip("c01"), "480P")
        self.cap(price + 50)
        statusio.update(self.d / "job.json", lambda job: job["budget"].update(reserveCredits=60))
        said = self.run_clips("c01")
        self.assertIn("OVER BUDGET", said)
        self.assertEqual(self.kie.created, [])

    def test_a_remake_may_use_the_money_kept_for_fixes(self):
        self.run_clips("c01")
        used = statusio.read(self.d / "status.json")["creditsUsed"]
        self.cap(used + 100)
        statusio.update(self.d / "job.json", lambda job: job["budget"].update(reserveCredits=60))
        self.run_clips("c01", redo=True)
        self.assertEqual(len(self.kie.created), 2)

    def test_refused_remakes_do_not_widen_the_approved_price(self):
        self.run_clips("c01")
        self.approve(200, used=40)
        self.kie.fail = RuntimeError("HTTP 402 refused")
        for _ in range(3):
            self.run_clips("c01", redo=True)
        self.assertEqual(statusio.read(self.d / "status.json")["approvals"]["video"]["used"], 40)

    def test_a_remake_that_was_made_does_not_eat_the_approved_price(self):
        self.run_clips("c01")
        rest = sum(clips.cost_of(self.clip(c), "480P") for c in ("c02", "c03", "c04", "c05"))
        self.approve(rest, used=40)
        self.run_clips("c01", redo=True)
        self.run_clips("todo")
        self.assertEqual(len(self.kie.created), 6)

    def test_a_waiting_reshoot_does_not_cancel_the_price_of_the_rest(self):
        rest = sum(clips.cost_of(self.clip(c), "480P") for c in ("c02", "c03", "c04", "c05"))
        self.run_clips("c01")
        self.approve(rest, used=40)
        statusio.write(self.d / "clips/units.json", {"clips": [{"id": "r01", "state": "todo", "held": 30}]})
        self.run_clips("todo")
        self.assertEqual(len(self.kie.created), 5)

    def test_approving_a_price_remembers_it(self):
        st = {"creditsUsed": 12, "gate": {"key": "video-1", "auto": "video", "credits": 250, "token": "t",
                                          "answered": {"at": "now", "pick": None, "note": ""}}}
        reviews.record(st)
        self.assertEqual((st["approvals"]["video"]["credits"], st["approvals"]["video"]["used"]), (250, 12))


class HandMade(Case):
    """`status.py gate video` by an AI that asks step by step: the price is counted by the program and enforced too."""

    def setUp(self):
        super().setUp()
        statusio.update(self.d / "status.json", lambda st: st.update(
            reviewSteps=["video"], approvals={}, chat=[], tasks=[{"key": k, "label": k, "state": "todo", "detail": "", "credits": 0} for k in ("video", "finish")]))
        statusio.write(self.d / ".cmd_cursor", 0)
        patcher = patch.object(status, "PROJECTS", self.d.parent)
        patcher.start()
        self.addCleanup(patcher.stop)

    def status(self, *args):
        with patch("sys.argv", ["status.py", self.d.name, *args]), redirect_stdout(io.StringIO()):
            status.main()
        return statusio.read(self.d / "status.json")

    def test_the_price_belongs_to_the_question(self):
        gate = self.status("gate", "video", "ยืนยันสร้างวิดีโอ", "ตกลงไหม")["gate"]
        self.assertEqual(gate["credits"], sum(clips.cost_of(c, "480P") for c in statusio.read(self.d / "clips/clips.json")["clips"]))

    def answer(self):
        gate = statusio.read(self.d / "status.json")["gate"]
        reviews.submit(self.d, dict(action="approve", gate=gate["key"], token=gate["token"], at="2026-12-27T10:00:00", pick=None))
        return self.status("ungate")

    def test_the_yes_does_not_cover_a_dearer_plan(self):
        self.status("gate", "video", "ยืนยันสร้างวิดีโอ", "ตกลงไหม")
        self.answer()
        job = statusio.read(self.d / "job.json")
        job["models"]["videoRes"] = "1080P"
        statusio.write(self.d / "job.json", job)
        with patch.object(clips, "refs_for", lambda d, c: []):
            for c in ("c01", "c02", "c03", "c04", "c05"):
                clips.set_clip(self.d, c, location="s")
            self.assertIn("ราคาใหม่", self.run_clips("todo"))
        self.assertEqual(self.kie.created, [])

    def test_changing_the_plan_makes_the_question_old(self):
        self.status("gate", "video", "ยืนยันสร้างวิดีโอ", "ตกลงไหม")
        timeline.price_is_old(self.d)
        self.assertTrue(statusio.read(self.d / "status.json")["gate"]["stale"])
        with self.assertRaises(reviews.Blocked):
            self.answer()

    def test_the_question_after_the_clips_are_made_has_no_price(self):
        statusio.update(self.d / "status.json", lambda st: st["tasks"][0].update(state="done"))
        statusio.update(self.d / "status.json", lambda st: st["approvals"].update(video={"at": "x"}))
        gate = self.status("gate", "video", "ตรวจวิดีโอ", "ดูคลิป")["gate"]
        self.assertNotIn("credits", gate)


class Changed(Case):
    def test_a_plan_changed_after_the_yes_loses_the_yes(self):
        current = dict(step="video", n=0, pick=None, digest="the approved one", state="running")
        statusio.update(self.d / "status.json", lambda st: st.update(
            flowStep=current, reviewSteps=["video"], approvals={"video": {"at": "x", "credits": 999}}))
        with patch.object(clips.kie, "request", lambda *a, **k: {"data": 10000}), \
                patch.object(flow.status, "PROJECTS", self.d.parent), self.assertRaises(flow.StopFlow) as stop:
            flow.video(self.d, current)
        self.assertIn("Plan or commands changed", str(stop.exception))
        self.assertNotIn("video", statusio.read(self.d / "status.json")["approvals"])


class Locked(Case):
    state = "done"

    def lock(self, cid):
        sid = next(s["id"] for s in timeline.view(self.d)["shots"] if s["clip"] == cid)
        timeline.change(self.d, lambda tl: timeline.lock(tl, [sid], True), rev=timeline.view(self.d)["rev"], request=cid)

    def test_a_locked_clip_is_not_remade(self):
        self.lock("c02")
        self.assertIn("ล็อก", self.run_clips("c02", redo=True))
        self.assertEqual(self.kie.created, [])

    def test_its_neighbours_can_be(self):
        self.lock("c02")
        self.run_clips("c03", redo=True)
        self.assertEqual((len(self.kie.created), self.clip("c03")["version"]), (1, 2))
        self.assertEqual(self.clip("c02")["version"], 1)

    def test_planning_again_is_refused_while_something_is_locked(self):
        self.lock("c02")
        before = (self.d / "clips/clips.json").read_bytes()
        with self.assertRaises(reviews.Blocked):
            clips.plan(SimpleNamespace(project=self.d, min=2.5, max=10, bars=4, parts=0, force=True))
        self.assertEqual((self.d / "clips/clips.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
