"""The feedback chat: the shared kit, this program's adapter, the CLI an AI uses, and the program's own problem
drafts. Local only: the team inbox is faked and nothing leaves the test."""
import base64
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
import uuid

import httpx
from PIL import Image

import feedback_cli
import feedback_host
import issue_report
import simulate
import start

APP = Path(__file__).resolve().parent
TASK = {"id": "a" * 32, "stage": "search"}


class Account:
    """A signed-in Triple School account, without Triple School."""
    def __init__(self, email="one@example.com"):
        self.email, self.lock, self.changed, self.checked = email, threading.RLock(), threading.Event(), 0

    def allowed(self):
        return bool(self.email)

    def public(self):
        return dict(allowed=bool(self.email), loggedIn=bool(self.email), email=self.email, error="", saved=True,
                    googleReady=False)

    def token(self):
        return f"token-{self.checked}"

    def check(self):
        self.checked += 1
        return self.public()


def png(size=(30, 30)):
    raw = io.BytesIO()
    Image.new("RGB", size).save(raw, "PNG")
    return raw.getvalue()


class Case(unittest.TestCase):
    def open(self, account):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = start.build_server(0, temp.name, account_factory=lambda data, port: account)
        self.root = Path(temp.name)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, self.server, thread)
        self.port = self.server.server_port
        self.base = f"http://127.0.0.1:{self.port}"
        return account

    def stop(self, server, thread):
        server.shutdown()
        server.server_close()
        thread.join()
        server.engine.close()

    def ask(self, path, body=None, token=True, raw=False):
        headers = {"X-App-Token": self.server.token} if token else {}
        data = None if body is None else json.dumps(body).encode()
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers)) as res:
                return res.status, res.read() if raw else json.load(res)
        except HTTPError as err:
            return err.code, json.load(err)

    def scope(self):
        return self.ask("/api/feedback")[1]["scope"]

    def write(self, text="ค้นหาแล้วค้าง", **extra):
        code, body = self.ask("/api/feedback", dict(scope=self.scope(), kind="bug", text=text, **extra))
        self.assertEqual(code, 200, body)
        return body["n"]

    def report(self, about):
        """What the person's AI writes with ``feedback_cli.py report``."""
        chat = feedback_host.service(self.server).current()
        return chat.append({"from": "ai", "text": "ตรวจก่อนส่ง", "requestId": str(uuid.uuid4()),
                            "report": {"about": about, "kind": "bug", "title": "ค้นหาค้าง", "summary": "สรุป"}})["n"]


class KitTests(unittest.TestCase):
    def test_the_shared_kit_is_copied_without_changes(self):
        copied = json.loads((APP / "assets/feedback-source.json").read_text(encoding="utf-8"))["files"]
        self.assertIn("feedback_service.py", copied)
        for name, digest in copied.items():
            self.assertEqual(hashlib.sha256((APP / name).read_bytes()).hexdigest(), digest, name)
        for name, digest in json.loads((APP / "ORIGINAL.json").read_text(encoding="utf-8"))["files"].items():
            shipped = APP / name.replace("mvstudio-original/", "feedback_original/")
            self.assertEqual(hashlib.sha256(shipped.read_bytes()).hexdigest(), digest, name)
        self.assertIn((APP / "assets/feedback-original.js").read_bytes(), (APP / "assets/feedback.js").read_bytes())

    def test_the_page_mounts_the_chat_for_this_program(self):
        page = (APP / "index.html").read_text(encoding="utf-8")
        config = json.loads(page.split("class=\"desktop-feedback\" data-config='", 1)[1].split("'", 1)[0])
        self.assertEqual(config, {"slug": feedback_host.SLUG, "name": "Shopee", "offline": False})
        for name in ("feedback-host.css", "feedback.css", "feedback-issues.css", "feedback-loader.js", "feedback-issues.js"):
            self.assertIn(f"assets/{name}?v=", page)


class ChatTests(Case):
    def setUp(self):
        self.account = self.open(Account())

    def test_a_message_stays_on_this_computer_until_the_person_sends_the_report(self):
        with patch.object(feedback_host.httpx, "request", side_effect=AssertionError("nothing may be sent")):
            n = self.report(self.write())
            code, chat = self.ask("/api/feedback")
        self.assertEqual((code, [m["from"] for m in chat["messages"]], chat["aiOnline"]), (200, ["user", "ai"], False))
        answer = httpx.Response(200, json={"id": 8})
        with patch.object(feedback_host.httpx, "request", return_value=answer) as sent:
            self.assertEqual(self.ask("/api/feedback/send", dict(scope=chat["scope"], n=n)), (200, {"ok": True, "id": 8}))
            self.assertEqual(self.ask("/api/feedback/send", dict(scope=chat["scope"], n=n))[1]["id"], 8)
        sent.assert_called_once()
        self.assertEqual(sent.call_args.args, ("POST", feedback_host.REMOTE + "/feedback"))
        self.assertEqual(sent.call_args.kwargs["headers"], {"Authorization": "Bearer token-0"})
        payload = sent.call_args.kwargs["json"]
        self.assertEqual(payload["title"], "[Shopee Affiliate Auto] ค้นหาค้าง")
        self.assertEqual((payload["app"]["version"], payload["log"]), (self.server.version, ""))
        with patch.object(feedback_host.httpx, "request",
                          return_value=httpx.Response(200, json=[{"id": 8, "status": "fixing"}, {"id": 9}])):
            self.assertEqual(self.ask("/api/feedback/remote")[1], [{"id": 8, "status": "fixing"}])

    def test_an_aged_token_is_refreshed_once_and_a_refusal_is_shown(self):
        body = dict(scope=self.scope(), n=self.report(self.write()))
        answers = [httpx.Response(401, json={}), httpx.Response(429, json={"error": "ส่งบ่อยเกินไป"})]
        with patch.object(feedback_host.httpx, "request", side_effect=answers) as sent:
            self.assertEqual(self.ask("/api/feedback/send", body), (400, {"error": "ส่งบ่อยเกินไป"}))
        self.assertEqual(sent.call_args.kwargs["headers"], {"Authorization": "Bearer token-1"})
        with patch.object(feedback_host.httpx, "request", side_effect=httpx.ConnectError("offline")):
            self.assertEqual(self.ask("/api/feedback/send", body)[0], 503)

    def test_up_to_five_pictures_and_only_pictures(self):
        scope, sent = self.scope(), []
        for n in range(5):
            code, up = self.ask("/api/feedback/upload", dict(scope=scope, name=f"{n}.png", data=base64.b64encode(png()).decode()))
            self.assertEqual(code, 200, up)
            sent.append(up)
        self.write(images=sent)
        shown = self.ask("/api/feedback")[1]["messages"][0]["images"]
        self.assertEqual(len(shown), 5)
        self.assertNotIn("path", shown[0])
        self.assertEqual(self.ask(shown[0]["url"], raw=True), (200, png()))
        self.assertEqual(self.ask("/api/feedback", dict(scope=scope, text="", images=sent + sent[:1]))[0], 400)
        self.assertEqual(self.ask("/api/feedback/upload", dict(scope=scope, data=base64.b64encode(b"MZ").decode()))[0], 400)
        outside = dict(path=str(APP / "start.py"), url="x", name="x")
        self.assertEqual(self.ask("/api/feedback", dict(scope=scope, text="x", images=[outside]))[0], 400)
        for path in ("/library/uploads/../state.sqlite", "/library/uploads/" + quote("..\\state.sqlite")):
            self.assertEqual(self.ask(path)[0], 400, path)

    def test_another_account_never_sees_or_sends_this_chat(self):
        scope, n = self.scope(), self.report(self.write())
        self.account.email = "two@example.com"
        self.assertEqual(self.ask("/api/feedback")[1]["messages"], [])
        with patch.object(feedback_host.httpx, "request", side_effect=AssertionError("nothing may be sent")):
            self.assertEqual(self.ask("/api/feedback/send", dict(scope=scope, n=n))[0], 400)
        self.assertEqual(self.ask("/api/feedback", dict(scope=scope, text="x"))[0], 400)
        self.account.email = ""
        self.assertEqual(self.ask("/api/feedback")[0], 400)
        self.assertEqual(self.ask("/api/feedback/issues")[0], 400)

    def test_requests_from_elsewhere_are_refused(self):
        self.assertEqual(self.ask("/api/feedback", dict(text="x"), token=False)[0], 403)
        self.assertEqual(self.ask("/api/feedback/nope")[0], 404)
        self.assertEqual(self.ask("/api/feedback/nope", {})[0], 404)
        self.assertEqual(self.ask("/api/feedback", dict(scope=self.scope(), text="x" * 40000))[0], 400)


class DraftInChatTests(Case):
    """A problem the program wrote down goes into the chat only as the exact text the person read."""
    def setUp(self):
        self.account = self.open(Account())
        issue_report.draft(self.root, TASK, "RuntimeError")

    def act(self, action, **values):
        return self.ask("/api/action", dict(action=action, **values))

    def test_the_read_text_becomes_the_persons_own_message_and_nothing_is_sent(self):
        code, listed = self.ask("/api/feedback/issues")
        issue = listed["issues"][0]
        self.assertEqual((code, listed["scope"]), (200, self.scope()))
        self.assertIn("ปัญหา RuntimeError", issue["text"])
        self.assertEqual(self.act("issueSend", id=issue["id"], reviewed="0" * 64, scope=listed["scope"])[0], 400)
        code, saved = self.act("issueEdit", id=issue["id"], text="ค้นหาแล้วค้าง โทร 081-234-5678")
        self.assertEqual((code, "081" in saved["text"]), (200, False))
        with patch.object(feedback_host.httpx, "request", side_effect=AssertionError("nothing may be sent")):
            code, body = self.act("issueSend", id=issue["id"], reviewed=saved["reviewed"], scope=listed["scope"])
        self.assertEqual(code, 200, body)
        messages = self.ask("/api/feedback")[1]["messages"]
        self.assertEqual([(m["from"], m["text"]) for m in messages], [("user", saved["text"])])
        self.assertEqual(self.ask("/api/feedback/issues")[1]["issues"], [])

    def test_a_changed_account_keeps_the_draft(self):
        listed = self.ask("/api/feedback/issues")[1]
        self.account.email = "two@example.com"
        issue = listed["issues"][0]
        code, body = self.act("issueSend", id=issue["id"], reviewed=issue["reviewed"], scope=listed["scope"])
        self.assertEqual((code, "บัญชีเปลี่ยนไป" in body["error"]), (400, True))
        self.assertEqual(len(issue_report.drafts(self.root)), 1)

    def test_not_reporting_empties_the_draft(self):
        issue = self.ask("/api/feedback/issues")[1]["issues"][0]
        self.assertEqual(self.act("issueDiscard", id=issue["id"])[0], 200)
        self.assertEqual(self.ask("/api/feedback/issues")[1]["issues"], [])


class DevelopmentTests(Case):
    def test_the_chat_opens_and_keeps_history_but_sending_needs_a_real_sign_in(self):
        self.open(simulate.LocalAccount(None, 0))
        n = self.report(self.write("ลองในโหมดพัฒนา"))
        with patch.object(feedback_host.httpx, "request", side_effect=AssertionError("nothing may be sent")):
            code, body = self.ask("/api/feedback/send", dict(scope=self.scope(), n=n))
        self.assertEqual(code, 400)
        self.assertIn("เข้าสู่ระบบ Triple School", body["error"])
        self.server.feedback = None         # as after a restart
        self.assertEqual(self.ask("/api/feedback")[1]["messages"][0]["text"], "ลองในโหมดพัฒนา")
        self.assertEqual(self.ask("/api/account")[1]["feedbackAs"], feedback_host.STAND_IN)


class CommandLineTests(Case):
    def cli(self, *arguments):
        said = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with redirect_stdout(said), patch("sys.argv", ["feedback_cli.py"]):
            feedback_cli.main(["--port", str(self.port), "--data", str(self.root), *arguments])
        said.seek(0)
        return said.read()

    def test_the_port_picks_this_programs_data_folder(self):
        self.assertEqual(feedback_cli.where(["watch"]), (8875, APP / "data", ["watch"]))
        self.assertEqual(feedback_cli.where(["--port", "8877", "ack", "3"]), (8877, APP / "dev-data", ["ack", "3"]))
        self.assertEqual(feedback_cli.where(["--data", "D:/x", "show"])[1], Path("D:/x"))
        text = 'กดแล้ว --port หาย'
        self.assertEqual(feedback_cli.where(["reply", "1", text])[2], ["reply", "1", text])

    def test_an_ai_receives_answers_and_finishes_a_message(self):
        for account in (Account(), simulate.LocalAccount(None, 0)):
            with self.subTest(type(account).__name__):
                self.open(account)
                n = self.write("กดค้นหาไม่ได้")
                with patch("feedback_original.watch.detect_agent", return_value="claude", create=True) \
                        if False else patch.object(feedback_cli, "WAIT", 1):
                    line = self.cli("show").splitlines()[0]
                self.assertEqual(line.split()[:2], ["FEEDBACK", str(n)])
                self.assertEqual(json.loads(line.split(" ", 2)[2])["text"], "กดค้นหาไม่ได้")
                self.cli("reply", str(n), "ลองเข้าสู่ระบบ Shopee ใหม่")
                self.cli("report", str(n), "--kind", "bug", "--title", "ค้นหาไม่ได้", "--summary", "สรุป")
                self.cli("ack", str(n))
                chat = self.ask("/api/feedback")[1]
                self.assertEqual([m["from"] for m in chat["messages"]], ["user", "ai", "ai"])
                self.assertTrue(chat["handled"])

    def test_the_watcher_shows_the_ai_as_online_and_prints_the_message(self):
        self.open(Account())
        n = self.write("รอคำตอบ")
        chat = feedback_host.service(self.server).current()
        with patch("subprocess.run", return_value=Mock(stdout="[]")):       # who runs the watcher is not asked here
            said = self.cli("watch", "--wait", "1")
        self.assertTrue(said.startswith(f"FEEDBACK {n} "), said)
        self.assertLess(time.time() - json.loads((chat.folder / ".listener").read_text())["t"], 30)
        self.assertTrue(self.ask("/api/feedback")[1]["aiOnline"])

    def test_a_closed_program_or_a_signed_out_account_is_said_plainly(self):
        account = self.open(Account())
        account.email = ""
        with self.assertRaisesRegex(SystemExit, "เข้าสู่ระบบ"):
            self.cli("show")
        with patch.object(feedback_cli.httpx.Client, "get", side_effect=httpx.ConnectError("closed")):
            with self.assertRaisesRegex(SystemExit, "เปิดโปรแกรม"):
                self.cli("show")


if __name__ == "__main__":
    unittest.main()
