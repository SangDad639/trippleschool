"""HTTP rules, login rules and problem reporting. Local only."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import desktop_auth
import incidents
import storage
import simulate
import start
from start import DesktopAccount, build_server


class ServerCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = build_server(0, temp.name, account_factory=lambda data, port: Mock())
        self.server.account.allowed.return_value = True
        self.server.account.check.return_value = {"allowed": True}
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.engine.close()

    def status(self, path, body=None, headers=None):
        try:
            with urlopen(Request(self.base + path, data=body, headers=headers or {})) as response:
                return response.status
        except HTTPError as error:
            return error.code

    def post(self, value):
        return self.status("/api/action", json.dumps(value).encode(), {"X-App-Token": self.server.token})


class AccessTests(ServerCase):
    def test_phone_proof_is_only_the_owning_receipts_before_send_screenshot(self):
        engine = self.server.engine
        ident = "d" * 32
        folder = Path(engine.root) / "tasks" / ident
        folder.mkdir(parents=True)
        name = "phone-01-before-send.png"
        proof = simulate.png((130, 200, 0))
        (folder / name).write_bytes(proof)
        url = "/api/history-phone-proof?id="
        self.assertEqual(self.status(url + ident), 404)
        self.assertEqual(self.status(url + "../" + ident), 404)
        leg = dict(receipt=dict(kind="post", aiLabel=True, evidence=["phone-02-after-send.png"]))
        with engine.lock:
            state = engine.get("state")
            state["tasks"].append(dict(id=ident, legs=dict(ph=leg)))
            engine.commit(state)
        self.assertEqual(self.status(url + ident), 404)
        with engine.lock:
            leg["receipt"]["evidence"].append(name)
            engine.commit(state)
        with urlopen(self.base + url + ident) as response:
            self.assertEqual(response.read(), proof)
            self.assertIn("no-store", response.headers["Cache-Control"])
        self.server.account.allowed.return_value = False
        self.assertEqual(self.status(url + ident), 401)

    def test_screen_files_load_and_private_files_do_not(self):
        for path in ("/", "/app.js", "/style.css", "/shopee.css", "/assets/account.js", "/api/catalog"):
            self.assertEqual(self.status(path), 200, path)
        for path in ("/engine.py", "/data/state.sqlite", "/design/index.html", "/assets/../engine.py"):
            self.assertEqual(self.status(path), 404, path)

    def test_locked_account_blocks_reads_and_actions(self):
        self.server.account.allowed.return_value = False
        for path in ("/api/state", "/api/catalog", "/media/" + "a" * 32 + "/image.png"):
            self.assertEqual(self.status(path), 401, path)
        self.assertEqual(self.post({"action": "add"}), 401)
        self.assertEqual(self.server.engine.snapshot()["rows"], [])

    def test_foreign_host_and_missing_token_are_refused(self):
        self.assertEqual(self.status("/api/state", headers={"Host": "evil.example"}), 403)
        self.assertEqual(self.status("/api/action", b'{"action":"add"}'), 403)

    def test_a_refusal_with_a_large_body_still_reaches_the_page(self):
        self.server.account.allowed.return_value = False
        for _ in range(20):
            self.assertEqual(self.status("/api/action", b"x" * 300_000), 403)
            self.assertEqual(self.post({"action": "add", "value": "x" * 300_000}), 401)

    def test_entitlement_is_rechecked_before_starting_work(self):
        self.server.account.check.return_value = {"allowed": False}
        for action in ("run", "test", "resume", "retryLeg"):
            self.assertEqual(self.post({"action": action, "id": "x"}), 401, action)

    def test_settings_mode_cannot_start_work(self):
        self.server.ui_only = True
        for action in ("run", "test", "resume", "retryLeg", "connect", "retryTask", "clipCreative", "clipRender",
                       "clipFromProduct", "queueNow"):
            self.assertEqual(self.post({"action": action, "id": "x"}), 400, action)

    def test_a_page_that_closed_early_is_not_printed_as_a_fault(self):
        for problem, printed in ((ConnectionAbortedError(), False), (KeyError("x"), True)):
            with patch("socketserver.sys.stderr") as screen:
                try:
                    raise problem
                except Exception:
                    self.server.handle_error(None, ("127.0.0.1", 1))
            self.assertEqual(screen.write.called, printed, problem)

    def test_a_command_from_the_screen_is_applied(self):
        self.assertEqual(self.post({"action": "add"}), 200)
        self.assertEqual(len(self.server.engine.snapshot()["rows"]), 1)

    def test_the_page_never_gets_a_phone_serial(self):
        with self.server.engine.lock:
            state = self.server.engine.get("state")
            state["accounts"].append(dict(id="p1", service="ph", name="มือถือ 1", serial="R58SECRET01", pages=[], connected=True))
            self.server.engine.commit(state)
        with urlopen(Request(self.base + "/api/state")) as response:
            text = response.read().decode()
        self.assertNotIn("R58SECRET01", text)
        self.assertIs(next(a for a in json.loads(text)["state"]["accounts"] if a["id"] == "p1")["serial"], True)

    def test_a_second_program_cannot_take_the_same_port(self):
        with tempfile.TemporaryDirectory() as other:
            try:
                second = build_server(self.server.server_port, other, account_factory=lambda data, port: Mock())
            except OSError:
                return
            second.server_close()
            second.engine.close()
            self.fail("a second program took the same port")

    def test_the_page_carries_the_running_version_and_is_never_cached(self):
        """An update must not run with the page files of the version before it."""
        version = (start.APP / "VERSION").read_text(encoding="utf-8").strip()
        with urlopen(self.base + "/?v=" + version) as response:
            page = response.read().decode()
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn(f'<span class="program-version">v{version}</span>', page)
        self.assertNotIn(start.VERSION_MARK, page)
        local = re.findall(r'(?:href|src)="([^"]+)"', page)
        self.assertGreater(len(local), 10)
        for ref in local:
            self.assertTrue(ref.endswith("?v=" + version), ref)
            with urlopen(self.base + "/" + ref) as response:
                self.assertEqual(response.headers["Cache-Control"], "no-store", ref)
        self.assertIn('data-action="updateAll"', page)
        with urlopen(self.base + "/api/state") as response:
            self.assertEqual(json.load(response)["state"]["version"], version)
        self.assertEqual(self.server.request_queue_size, 64)

    def test_the_screen_cannot_be_framed_by_another_site(self):
        with urlopen(self.base + "/") as response:
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")

    def test_bad_requests_are_answered_not_crashed(self):
        self.assertEqual(self.post({"action": "nope"}), 400)
        self.assertEqual(self.post({"action": "row", "id": "missing", "value": {}}), 400)
        self.assertEqual(self.post(["not", "an", "object"]), 400)


class OpeningTests(unittest.TestCase):
    """What a double-click does when something is in the way: a Thai sentence, never a traceback."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = temp.name

    def listener(self):
        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind(("127.0.0.1", 0))
        taken.listen(5)
        return taken.getsockname()[1]

    def test_a_port_used_by_another_program_is_explained_and_the_data_is_released(self):
        port = self.listener()
        with self.assertRaisesRegex(SystemExit, f"พอร์ต {port} มีโปรแกรมอื่นใช้อยู่"):
            start.claim(port, self.data, account_factory=lambda data, port: Mock())
        os.close(storage.lock_folder(self.data))

    def test_a_second_open_shows_the_running_page_of_this_version(self):
        port = self.listener()
        with patch.object(start.webbrowser, "open") as browser, contextlib.redirect_stderr(io.StringIO()) as said:
            start.show_running(port, True)
            browser.assert_called_once_with(f"http://127.0.0.1:{port}/?v={start.updater.current_version()}")
            start.show_running(port, False)
        self.assertEqual(browser.call_count, 1)
        self.assertIn("เปิดอยู่แล้ว", said.getvalue())

    def test_a_running_copy_without_a_page_is_explained(self):
        with patch.object(start.socket, "create_connection", side_effect=OSError), \
                patch.object(start.webbrowser, "open") as browser:
            with self.assertRaisesRegex(SystemExit, "รอสักครู่แล้วเปิดใหม่"):
                start.show_running(1, True)
        browser.assert_not_called()

    def run_main(self, *arguments, env=(), held="k" * 40):
        server = Mock()
        server.engine.wait_for_run = False
        with patch.object(start.sys, "argv", ["start.py", *arguments]), patch.dict(os.environ, dict(env)), \
                patch.object(start, "claim", return_value=server) as claim, \
                patch.object(start.page_key, "read", return_value=held), \
                patch.object(start.page_key, "make", return_value="n" * 40), \
                patch.object(start, "start_workers") as workers, patch.object(start, "serve") as serve:
            workers.side_effect = lambda s: setattr(s, "seen", s.engine.wait_for_run)
            start.main()
            server.key = claim.call_args.kwargs["key_maker"]("data")
        return server, claim, serve

    def test_wait_for_run_reaches_the_engine_before_any_work_starts(self):
        self.assertTrue(self.run_main("--wait-for-run")[0].seen)
        self.assertFalse(self.run_main()[0].seen)

    def test_a_copy_opened_again_by_an_update_opens_no_second_page(self):
        self.assertTrue(self.run_main()[2].call_args.args[1])
        self.assertFalse(self.run_main("--no-browser")[2].call_args.args[1])
        server, _, serve = self.run_main(env={start.REOPENED: "1"})
        self.assertFalse(serve.call_args.args[1])
        self.assertEqual(server.key, "k" * 40)         # the open page goes on with the key it has
        self.assertEqual(self.run_main()[0].key, "n" * 40)

    def test_an_update_from_a_version_without_keys_opens_a_page_that_has_one(self):
        server, _, serve = self.run_main(env={start.REOPENED: "1"}, held="")
        self.assertTrue(serve.call_args.args[1])
        self.assertEqual(server.key, "n" * 40)

    def test_the_key_is_there_before_the_port_answers(self):
        """A second double-click that finds the port reads the key at once: an old one would open a page that is refused."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
                patch.object(start, "Server", side_effect=OSError("in use")), self.assertRaises(start.PortInUse):
            start.build_server(0, folder, key_maker=start.page_key.make)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            seen = []
            real = start.Server
            with patch.object(start, "Server", side_effect=lambda *a: seen.append(start.page_key.read(folder)) or real(*a)):
                server = start.build_server(0, folder, account_factory=lambda data, port: Mock(), key_maker=start.page_key.make)
            self.addCleanup(server.server_close)
            self.addCleanup(server.engine.close)
            self.addCleanup(server.phones.close)
            self.assertEqual(seen, [server.page_key])
            self.assertGreater(len(server.page_key), 32)

    def test_a_copy_that_is_already_open_is_shown(self):
        with patch.object(start.sys, "argv", ["start.py", "--port", "8875"]), \
                patch.object(start, "claim", side_effect=storage.FolderInUse("x")), \
                patch.object(start.page_key, "read", return_value="k" * 40), \
                patch.object(start, "show_running") as shown:
            start.main()
        shown.assert_called_once_with(8875, True, "k" * 40)


class PageLinkTests(unittest.TestCase):
    """--link: the address an AI opens in its own window."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.data = temp.name
        self.server = start.build_server(0, self.data, account_factory=lambda data, port: Mock(), key_maker=start.page_key.make)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.engine.close)
        self.addCleanup(self.server.phones.close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port

    def link(self, data):
        with patch.object(start.sys, "argv", ["start.py", "--link", "--data", data]), \
                patch.object(start, "claim") as claim, patch.object(start.webbrowser, "open") as browser, \
                contextlib.redirect_stdout(io.StringIO()) as said:
            try:
                start.main()
            finally:
                claim.assert_not_called()
                browser.assert_not_called()
        return said.getvalue().strip()

    def test_the_address_of_the_open_copy_is_printed_and_nothing_is_opened(self):
        self.assertEqual(self.link(self.data), start.page_url(self.port, self.server.page_key))

    def test_a_copy_that_is_not_open_gives_no_address(self):
        """Another folder's copy answers on the port: its page would refuse this folder's key."""
        with tempfile.TemporaryDirectory() as other:
            with self.assertRaisesRegex(SystemExit, "ยังไม่ได้เปิด"):
                self.link(other)
            start.page_key.make(other)
            start.page_key.keep_port(other, self.port)
            with self.assertRaisesRegex(SystemExit, "ยังไม่ได้เปิด"):
                self.link(other)

    def test_nothing_on_the_port_gives_no_address(self):
        with patch.object(start.urllib.request.OpenerDirector, "open", side_effect=OSError), \
                self.assertRaisesRegex(SystemExit, "ยังไม่ได้เปิด"):
            self.link(self.data)


class LaunchCheckTests(unittest.TestCase):
    def launched(self, mode):
        looked = threading.Event()
        server = Mock()
        server.engine.provider.MODE = mode
        with patch.object(start.account_checks, "check_at_launch", create=True,
                          side_effect=lambda s: looked.set()) as look:
            start.check_accounts(server)
            looked.wait(2 if mode == "production" else .05)
        return look

    def test_saved_accounts_are_looked_at_once_but_never_in_simulation(self):
        self.launched("production").assert_called_once()
        self.launched("simulation").assert_not_called()

    def test_the_check_and_the_queue_wait_for_the_triple_school_account(self):
        server, order, allowed = Mock(ui_only=False), [], []
        server.engine.provider = Mock(spec=["MODE"], MODE="production")
        closed = threading.Event()
        server.engine.closed = closed
        server.account.changed = threading.Event()
        server.account.allowed.side_effect = lambda: bool(allowed)
        server.account.check.side_effect = lambda: None
        server.engine.loop.side_effect = lambda: (order.append("queue"), closed.set())
        with patch.object(start, "check_accounts", side_effect=lambda s: order.append("accounts")), \
                patch.object(start.updater, "updates_enabled", return_value=False):
            start.start_workers(server)
            self.assertFalse(closed.wait(.1))
            self.assertEqual(order, [])
            allowed.append(1)
            server.account.changed.set()
            self.assertTrue(closed.wait(5))
        self.assertEqual(order, ["accounts", "queue"])


class LoginClientTests(unittest.TestCase):
    def test_uses_this_programs_entitlement(self):
        self.assertTrue(desktop_auth.API.endswith("/programs/shopee-affiliate-auto/auth"))

    def test_only_a_full_edition_unlocks(self):
        with tempfile.TemporaryDirectory() as folder:
            account = DesktopAccount(folder, 18025)
            data = {"user": {"id": 1, "email": "preview@example.com", "edition": "free"}, "token": "offline-test"}
            with patch.object(account, "remote", return_value=data):
                self.assertFalse(account.action("login", dict(email="preview@example.com", password="x"))["allowed"])
            self.assertNotIn("offline-test", account.file.read_text())

    def test_missing_server_route_says_not_open_yet(self):
        with tempfile.TemporaryDirectory() as folder:
            account = DesktopAccount(folder, 18025)
            missing = Mock(is_success=False, status_code=404)
            missing.json.return_value = {}
            with patch.object(desktop_auth.httpx, "post", return_value=missing):
                with self.assertRaisesRegex(ValueError, "Shopee Affiliate Auto ยังไม่เปิด"):
                    account.remote("/refresh", token="offline-test")


class IncidentTests(unittest.TestCase):
    TASK = {"id": "a" * 32, "stage": "publish"}

    def test_one_report_for_the_same_problem(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(incidents.shutil, "which", return_value="codex"), \
                patch.object(incidents, "latest_thread", return_value="0" * 32), \
                patch.object(incidents.subprocess, "run", return_value=Mock(returncode=0)) as run:
            incidents.report(folder, self.TASK, "RuntimeError", "")
            incidents.report(folder, self.TASK, "RuntimeError", "")
            self.assertEqual(run.call_count, 1)
            self.assertIn("programs/shopee-affiliate-auto", run.call_args.args[0][5])

    def test_unsent_report_stays_pending_and_is_tried_again(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(incidents.shutil, "which", return_value=None), \
                patch.object(incidents, "latest_thread", return_value=""):
            incidents.report(folder, self.TASK, "RuntimeError", "")
            saved = json.loads((Path(folder) / "tasks" / self.TASK["id"] / "repair.json").read_text())
            self.assertEqual(saved["delivery"], "pending")


class SimulationTests(unittest.TestCase):
    def test_full_round_then_the_locked_phone_waits_and_recovers(self):
        with tempfile.TemporaryDirectory() as folder:
            server = build_server(0, folder, account_factory=simulate.LocalAccount,
                                  provider_factory=simulate.SimProvider)
            engine = server.engine
            engine.provider.delay = 0
            try:
                self.check_round(engine)
            finally:
                server.server_close()
                engine.close()

    def drain(self, engine):
        for _ in range(12):
            engine.tick()
            for _ in range(600):
                if not engine.busy:
                    break
                threading.Event().wait(.005)

    def check_round(self, engine):
        simulate.seed(engine)
        ids = {a["service"]: a["id"] for a in engine.snapshot()["accounts"]}
        engine.action({"action": "add"})
        row = engine.snapshot()["rows"][0]["id"]
        dest = {k: dict(on=True, account=ids[k], page="100001", link="comment") for k in ("fb", "yt", "ph")}
        engine.action({"action": "row", "id": row, "value": dict(
            sp=ids["sp"], ai=ids["ai"], dest=dest, designs=["authentic"], styles=["x"],
            productRules=dict(terms="แก้ว"))})
        engine.action({"action": "test", "id": row, "publish": True})
        self.drain(engine)
        task = engine.snapshot()["tasks"][0]
        self.assertEqual({k: v["state"] for k, v in task["legs"].items()}, {"fb": "done", "yt": "done", "ph": "hold"})
        self.assertTrue((engine.root / "tasks" / task["id"] / "image.png").read_bytes().startswith(b"\x89PNG"))
        engine.provider.connect(next(a for a in engine.snapshot()["accounts"] if a["id"] == ids["ph"]), lambda s: None)
        self.drain(engine)
        self.assertEqual(engine.snapshot()["tasks"][0]["stage"], "done")


if __name__ == "__main__":
    unittest.main()
