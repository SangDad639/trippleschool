"""The local app's pages and buttons: who may look, who may make something."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import harness
import cloud
import entitlement

import sys
sys.path.insert(0, str(harness.ROOT))
import start  # noqa: E402


def full_job(**over):
    job = dict(title="เพลงของฉัน",
               models=dict(video="HappyWan", videoRes="480P", image="nano", imageId="nano-banana-pro"),
               song=dict(mode="new", genre="ป็อป", story="เรื่องราว", lyrics="", seconds=180),
               style=dict(aspect="16:9", videoMode="parts45", grade="teal", cut="medium"),
               budget=dict(capCredits=1000, estimate=900), checkpoints=dict(song=True), scenes=dict(mode="auto"))
    job.update(over)
    return job


class App(unittest.TestCase):
    signed_in = True
    edition = "full"
    pack = True
    online = True

    def setUp(self):
        self.box = harness.Sandbox(self, online=self.online)
        if self.signed_in:
            self.box.sign_in(edition=self.edition, pack=self.pack)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.projects, self.library = root / "projects", root / "library"
        self.projects.mkdir()
        for name, value in (("PROJECTS", self.projects), ("TRASH", self.projects / ".trash"),
                            ("LIBRARY", self.library), ("ENV_FILE", root / ".env")):
            patcher = patch.object(start, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in (("auto_launch", lambda: False), ("listener_info", lambda: {"imageTool": "none"})):
            patcher = patch.object(start, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        start.SYNC.update(busy="", error="", done="")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), start.Handler)
        start.Handler.server_ref = self.server
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.old = self.make_old_project()

    def make_old_project(self):
        d = self.projects / "20261201-100000-old"
        (d / "final").mkdir(parents=True)
        (d / "final/mv.mp4").write_bytes(b"old finished video")
        (d / "job.json").write_text(json.dumps(dict(id=d.name, title="งานเก่า", edition="free",
                                                     song=dict(mode="new"))), encoding="utf-8")
        (d / "status.json").write_text(json.dumps({"id": d.name, "title": "งานเก่า", "state": "done",
                                                   "progress": 100, "tasks": [], "gate": None, "outputs": [],
                                                   "creditsUsed": 0, "updated": "2026-12-01T10:00:00"}),
                                       encoding="utf-8")
        return d

    def call(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
                                     headers={"Host": f"127.0.0.1:{self.port}", "X-MV-Studio": "1",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read()
                return r.status, json.loads(text) if text[:1] in b"[{" else text
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def projects_on_disk(self):
        return sorted(p.name for p in self.projects.iterdir() if not p.name.startswith("."))

    def writes(self):
        """Every button that makes or changes something."""
        job = self.old.name
        return [("/api/jobs", full_job()), ("/api/library", {"face": [], "outfit": [], "char": []}),
                ("/api/projects/trash", {"ids": [job]}), ("/api/trash/restore", {"ids": [job]}),
                ("/api/trash/delete", {"ids": [job]}), (f"/api/jobs/{job}/session", {}),
                (f"/api/jobs/{job}/command", {"action": "chat", "note": "ทำใหม่"}), ("/api/kie/check", {"key": "k" * 20}),
                ("/api/upload?name=a.mp3", {})]


class NotSignedIn(App):
    signed_in = False

    def test_nothing_can_be_made_or_even_opened(self):
        for path, body in self.writes():
            with self.subTest(path=path):
                code, reply = self.call("POST", path, body)
                self.assertEqual((code, reply.get("state")), (401, "signed_out"))
        for path in ("/api/projects", f"/api/jobs/{self.old.name}", "/api/library", "/api/trash",
                     "/api/recent-media", f"/projects/{self.old.name}/final/mv.mp4"):
            with self.subTest(path=path):
                self.assertEqual(self.call("GET", path)[0], 401)
        self.assertEqual(self.call("POST", f"/api/jobs/{self.old.name}/open", {})[0], 401)

    def test_the_login_page_still_works(self):
        self.box.school.add_user("buyer@example.com", "full")
        self.assertEqual(self.call("GET", "/api/account")[1]["access"]["state"], "signed_out")
        with patch.object(start, "sync_pro_in_background"):
            code, reply = self.call("POST", "/api/account/login", {"email": "buyer@example.com",
                                                                   "password": "secret"})
        self.assertEqual(code, 200)
        self.assertEqual(reply["access"]["state"], "needs_install")

    def test_the_page_itself_loads(self):
        self.assertEqual(self.call("GET", "/")[0], 200)


class NotEntitled(App):
    edition = "free"

    def test_nothing_can_be_made_and_nothing_changes(self):
        before = self.projects_on_disk()
        for path, body in self.writes():
            with self.subTest(path=path):
                code, reply = self.call("POST", path, body)
                self.assertEqual((code, reply.get("state")), (403, "not_entitled"))
        self.assertEqual(self.projects_on_disk(), before)
        self.assertFalse((self.old / "commands.jsonl").exists())
        self.assertFalse(self.library.exists())
        self.assertFalse((self.projects / ".trash").exists())

    def test_old_finished_work_can_still_be_opened(self):
        self.assertEqual(self.call("GET", "/api/projects")[1][0]["id"], self.old.name)
        self.assertEqual(self.call("GET", f"/api/jobs/{self.old.name}")[0], 200)
        self.assertEqual(self.call("GET", f"/projects/{self.old.name}/final/mv.mp4")[1], b"old finished video")
        with patch.object(os, "startfile", create=True) as opened, patch.object(start.subprocess, "Popen") as popen:
            self.assertEqual(self.call("POST", f"/api/jobs/{self.old.name}/open", {})[0], 200)
        self.assertTrue(opened.called or popen.called)

    def test_looking_never_changes_an_old_job(self):
        before = (self.old / "job.json").read_bytes()
        self.call("GET", f"/api/jobs/{self.old.name}")
        self.assertEqual((self.old / "job.json").read_bytes(), before)

    def test_a_screenshot_can_still_be_sent_to_support(self):
        code, reply = self.call("POST", "/api/feedback/image?name=shot.png", raw=b"png bytes")
        self.assertEqual(code, 200, reply)
        self.assertEqual(Path(reply["path"]).read_bytes(), b"png bytes")
        self.assertEqual(self.call("POST", "/api/feedback/image?name=song.mp3", raw=b"x")[0], 400)
        with patch.object(start.feedback, "MAX_IMAGE_BYTES", 4):
            self.assertEqual(self.call("POST", "/api/feedback/image?name=big.png", raw=b"too big")[0], 413)

    def test_support_and_account_buttons_keep_working(self):
        self.assertEqual(self.call("GET", "/api/account")[1]["access"]["state"], "not_entitled")
        with patch.object(start, "sync_pro_in_background") as sync:
            self.assertEqual(self.call("POST", "/api/account/recheck", {})[0], 200)
        sync.assert_called_once()
        self.assertEqual(self.call("POST", "/api/account/logout", {})[0], 200)
        self.assertEqual(self.call("GET", "/api/account")[1]["access"]["state"], "signed_out")


class Offline(App):
    online = False

    def test_making_is_blocked_but_finished_work_opens(self):
        code, reply = self.call("POST", "/api/jobs", full_job())
        self.assertEqual((code, reply.get("state")), (503, "unreachable"))
        self.assertEqual(self.call("GET", "/api/projects")[0], 200)
        self.assertTrue(self.box.account.exists())


class NeedsInstall(App):
    pack = False

    def test_the_app_asks_to_install_instead_of_falling_back_to_a_free_mode(self):
        code, reply = self.call("POST", "/api/jobs", full_job())
        self.assertEqual((code, reply.get("state")), (409, "needs_install"))

    def test_rechecking_installs_the_pack(self):
        self.box.school.publish("pro", "2.0.0", harness.pack_bytes(extra={"VERSION": "2.0.0\n"}))
        with patch.object(cloud, "run_installer", side_effect=harness.finish_install):
            self.call("POST", "/api/account/recheck", {})
            for _ in range(100):
                state = self.call("GET", "/api/account")[1]
                if not state["busy"] and state["access"]["state"] == "ready":
                    break
                threading.Event().wait(0.05)
        self.assertEqual(state["access"]["state"], "ready", state)


class Buyer(App):
    def test_a_new_job_keeps_every_full_option(self):
        with patch.object(start.reviews, "required", lambda job: []):
            code, reply = self.call("POST", "/api/jobs", full_job(edition="free"))
        self.assertEqual(code, 200, reply)
        job = json.loads((self.projects / reply["id"] / "job.json").read_text(encoding="utf-8"))
        self.assertNotIn("edition", job)
        self.assertEqual((job["song"]["seconds"], job["style"]["videoMode"]), (180, "parts45"))

    def test_the_money_kept_for_fixes_must_fit_next_to_the_estimate(self):
        for reserve, code in ((100, 200), (0, 200), (101, 400), (-1, 400), ("5", 400), (True, 400)):
            with self.subTest(reserve=reserve):
                self.assertEqual(self.call("POST", "/api/jobs", full_job(budget=dict(capCredits=1000, estimate=900, reserveCredits=reserve)))[0], code)

    def test_the_same_job_with_an_artist_sent_twice_is_one_project(self):
        artist = start.artists.save(self.library, {"kind": "solo", "name": "ยูกิ", "members": [{"name": "ยูกิ", "sings": True}]})
        job = full_job(artist={"id": artist["id"], "outfits": {}})
        first, second = (self.call("POST", "/api/jobs", job)[1] for _ in range(2))
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.projects_on_disk()), 2)

    def test_another_computer_is_never_asked_for_a_file(self):
        asked, real = [], Path.resolve

        def resolve(path, *a, **k):
            asked.append(str(path))
            return real(path, *a, **k)
        with patch.object(Path, "resolve", resolve):
            for path in ("/library///evil.example/share/a.png", "/projects/%5C%5Cevil.example%5Cshare%5Ca.png", "/library/c:/windows/win.ini"):
                self.assertEqual(self.call("GET", path)[0], 404)
        self.assertEqual([p for p in asked if "evil" in p or "win.ini" in p], [])

    def test_the_page_learns_that_it_is_ready(self):
        state = self.call("GET", "/api/account")[1]
        self.assertEqual((state["access"]["state"], state["email"]), ("ready", "buyer@example.com"))


if __name__ == "__main__":
    unittest.main()
