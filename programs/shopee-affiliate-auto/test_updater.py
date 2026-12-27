"""updater.py: the in-app updater behind ⟳ อัปเดต. No network: the feed and the download are faked.
Ported from Thaimart Affiliate Auto's test_updater.py."""
import hashlib
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import updater

CMD = "เปิด Shopee Affiliate Auto.cmd"
GOOD = {"shopee-affiliate-auto/VERSION": "0.2.0\n", "shopee-affiliate-auto/start.py": "new start",
        "shopee-affiliate-auto/updater.py": "new updater", "shopee-affiliate-auto/requirements.txt": "httpx\n",
        f"shopee-affiliate-auto/{CMD}": "new cmd", "shopee-affiliate-auto/steps/core.py": "rt",
        "shopee-affiliate-auto/data/state.sqlite": "must not land", "shopee-affiliate-auto/.venv/x.exe": "must not land",
        "shopee-affiliate-auto/bin/adb/adb.exe": "adb", "shopee-affiliate-auto/bin/ime/tb-ime.apk": "must not land"}


def release(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Updater(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "data").mkdir()
        (self.dir / "data" / "state.sqlite").write_text("customer work")
        (self.dir / "VERSION").write_text("0.1.0\n")
        (self.dir / "start.py").write_text("old start")
        (self.dir / "requirements.txt").write_bytes(b"httpx\n")
        (self.dir / CMD).write_text("old cmd")
        self.staging = self.dir / "build" / "staging"

    def tearDown(self):
        self.tmp.cleanup()

    def staged(self, files=GOOD, latest="0.2.0"):
        path = self.dir / "r.zip"
        path.write_bytes(release(files))
        updater.stage(path, self.staging, latest)
        return self.staging

    def test_version_compare(self):
        self.assertTrue(updater.is_newer("0.2.10", "0.2.9"))
        self.assertFalse(updater.is_newer("0.1.0", "0.1.0"))
        self.assertFalse(updater.is_newer("", "0.1.0"))
        self.assertFalse(updater.is_newer("bad", "0.1.0"))

    def test_check_sends_the_desktop_token_and_treats_no_access_as_no_update(self):
        seen = []

        def fake(req, timeout, redirects):
            seen.append(req)
            return Response(json.dumps({"latest": "0.2.0", "url": "https://x", "sha256": "a" * 64}).encode())
        with patch("updater._open", fake):
            self.assertEqual(updater.check("tok", "dev", "0.1.0")["latest"], "0.2.0")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer tok")
        self.assertEqual(seen[0].get_header("X-app-version"), "0.1.0")
        self.assertTrue(seen[0].full_url.endswith("/api/programs/shopee-affiliate-auto/version"))
        for code in (401, 403, 404):
            err = urllib.error.HTTPError("u", code, "no", {}, None)
            with patch("updater._open", side_effect=err):
                self.assertIsNone(updater.check("tok", "dev", "0.1.0"))
        with patch("updater._open", return_value=Response(b'{"latest":null}')):
            self.assertIsNone(updater.check("tok", "dev", "0.1.0"))
        with patch("updater._open", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(updater.UpdateError):
                updater.check("tok", "dev", "0.1.0")
        with self.assertRaises(updater.UpdateError):
            updater.check("tok", "dev", "0.1.0", api="http://plain")

    def test_download_checks_https_and_sha256(self):
        data = release(GOOD)
        target = self.dir / "build" / "update.zip"
        info = {"url": "https://x", "sha256": hashlib.sha256(data).hexdigest()}
        with patch("updater._open", return_value=Response(data)):
            updater.download(info, target)
        self.assertEqual(target.read_bytes(), data)
        with patch("updater._open", return_value=Response(b"tampered")):
            with self.assertRaisesRegex(updater.UpdateError, "sha256"):
                updater.download(info, target)
        self.assertFalse(target.exists())
        for bad in ({"url": "http://x", "sha256": "a" * 64}, {"url": "https://x", "sha256": "short"}):
            with self.assertRaises(updater.UpdateError):
                updater.download(bad, target)

    def _moved_to(self, address):
        """A server on this computer that sends every visitor on to ``address`` and notes who came."""
        came = []

        class Moved(BaseHTTPRequestHandler):
            def do_GET(self):
                came.append((self.path, self.headers.get("Authorization")))
                self.send_response(302)
                self.send_header("Location", address or f"http://127.0.0.1:{self.server.server_port}/second")
                self.end_headers()

            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Moved)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}/first", came

    def test_the_sign_in_is_never_carried_to_another_address(self):
        url, came = self._moved_to("")
        request = urllib.request.Request(url, headers={"Authorization": "Bearer tok"})
        with self.assertRaises(urllib.error.HTTPError):
            updater._open(request, 5, updater._StayThere)
        self.assertEqual(came, [("/first", "Bearer tok")])

    def test_a_download_is_never_sent_on_to_plain_http(self):
        url, came = self._moved_to("")
        with self.assertRaises(urllib.error.URLError):
            updater._open(url, 5, updater._HttpsOnly)
        self.assertEqual([path for path, _ in came], ["/first"])

    def test_stage_never_ships_customer_data_or_the_venv(self):
        staging = self.staged()
        self.assertEqual((staging / "start.py").read_text(), "new start")
        self.assertTrue((staging / "steps" / "core.py").is_file())
        self.assertFalse((staging / "data").exists())
        self.assertFalse((staging / ".venv").exists())
        self.assertFalse((staging / "bin" / "ime").exists())    # the customer's own typing helper stays
        self.assertTrue((staging / "bin" / "adb" / "adb.exe").is_file())

    def test_stage_refuses_unsafe_incomplete_or_mislabelled_zips(self):
        for bad in ({**GOOD, "shopee-affiliate-auto/../evil.py": "x"},
                    {**GOOD, "shopee-affiliate-auto/C:/evil.py": "x"},
                    {**GOOD, "shopee-affiliate-auto/CON.txt": "x"},
                    {k: v for k, v in GOOD.items() if not k.endswith("updater.py")}):
            with self.assertRaises(updater.UpdateError):
                self.staged(bad)
        with self.assertRaisesRegex(updater.UpdateError, "ไม่ตรง"):
            self.staged(latest="0.2.1")
        broken = self.dir / "broken.zip"
        broken.write_bytes(b"not a zip")
        with self.assertRaises(updater.UpdateError):
            updater.stage(broken, self.staging, "0.2.0")

    def test_prepare_leaves_nothing_staged_when_the_download_is_bad(self):
        with patch("updater._open", return_value=Response(b"tampered")):
            with self.assertRaises(updater.UpdateError):
                updater.prepare({"url": "https://x", "sha256": "a" * 64, "latest": "0.2.0"}, self.dir / "build")
        self.assertFalse((self.dir / "build" / "update.zip").exists())
        self.assertFalse(self.staging.exists())

    def test_apply_moves_files_in_keeps_data_and_skips_pip_when_requirements_are_the_same(self):
        self.staged()
        pip = []
        updater.apply("0.2.0", dest=self.dir, staging=self.staging, pip=lambda *a: pip.append(a))
        self.assertEqual(pip, [])
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.2.0")
        self.assertEqual((self.dir / "start.py").read_text(), "new start")
        self.assertEqual((self.dir / "data" / "state.sqlite").read_text(), "customer work")
        self.assertEqual((self.dir / CMD).read_text(), "new cmd")  # the old window had closed: settled
        self.assertFalse((self.dir / (CMD + ".next")).exists())
        self.assertFalse(self.staging.exists())

    def test_apply_installs_changed_requirements_first_and_a_pip_failure_changes_nothing(self):
        self.staged({**GOOD, "shopee-affiliate-auto/requirements.txt": "httpx\nnewlib\n"})

        def fail(*a):
            raise updater.UpdateError("pip")
        with self.assertRaises(updater.UpdateError):
            updater.apply("0.2.0", dest=self.dir, staging=self.staging, pip=fail)
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.0")
        self.assertEqual((self.dir / "start.py").read_text(), "old start")
        self.staged({**GOOD, "shopee-affiliate-auto/requirements.txt": "httpx\nnewlib\n"})
        pip = []
        updater.apply("0.2.0", dest=self.dir, staging=self.staging, pip=lambda req, py: pip.append(req.read_text()))
        self.assertEqual(pip, ["httpx\nnewlib\n"])
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.2.0")

    def test_swap_moves_version_last_and_defers_a_launcher_in_use(self):
        staging = self.staged()
        order = []
        real = updater.os.replace
        with patch.object(updater.os, "replace", lambda a, b: (order.append(Path(b).name), real(a, b))):
            updater.swap(staging, self.dir)
        self.assertEqual(order[-1], "VERSION")
        self.assertIn(CMD + ".next", order)
        self.assertEqual((self.dir / CMD).read_text(), "old cmd")

    def test_apply_refuses_a_staging_folder_of_another_version(self):
        self.staged()
        with self.assertRaises(updater.UpdateError):
            updater.apply("0.2.1", dest=self.dir, staging=self.staging)
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.0")

    def test_update_lock_refuses_a_second_update(self):
        lock = self.dir / "build" / "update.lock"
        with updater.update_lock(lock):
            with self.assertRaises(updater.UpdateError):
                with updater.update_lock(lock):
                    pass
        self.assertFalse(lock.exists())

    def test_result_is_shown_once(self):
        result = self.dir / "build" / "update-result.json"
        updater.write_result(False, "0.1.0", "อัปเดตไม่สำเร็จ", result)
        self.assertEqual(updater.read_result(result)["message"], "อัปเดตไม่สำเร็จ")
        self.assertIsNone(updater.read_result(result))

    def test_wait_for_exit(self):
        states = iter([True, True, False])
        self.assertTrue(updater.wait_for_exit(1, sleep=lambda s: None, alive=lambda pid: next(states)))
        self.assertFalse(updater.wait_for_exit(1, seconds=1, sleep=lambda s: None, alive=lambda pid: True))

    def test_helper_always_opens_the_program_again_with_the_same_arguments(self):
        started = []
        for outcome in (None, updater.UpdateError("พัง")):
            started.clear()
            with patch.object(updater, "wait_for_exit", return_value=True), \
                    patch.object(updater, "data_folder", return_value=self.dir / "data"), \
                    patch.object(updater, "apply", side_effect=outcome), \
                    patch.object(updater, "write_result") as result, \
                    patch.object(updater, "start_detached", lambda args, cwd, **kw: started.append((args, kw))):
                updater.main(["--apply", "0.2.0", "--pid", "1", "--", "--port", "8876"])
            self.assertEqual(result.call_args.args[0], outcome is None)
            args, kw = started[0]
            self.assertEqual(args[1:], [str(updater.HERE / "start.py"), "--port", "8876"])
            self.assertTrue(kw["new_console"])
            self.assertEqual(kw["env"]["SHOPEE_AUTO_REOPEN"], "1")

    def test_helper_does_not_touch_files_while_the_old_program_still_runs(self):
        with patch.object(updater, "wait_for_exit", return_value=False), \
                patch.object(updater, "apply") as apply, patch.object(updater, "write_result"), \
                patch.object(updater, "start_detached") as start:
            self.assertEqual(updater.main(["--apply", "0.2.0", "--pid", "1"]), 1)
        apply.assert_not_called()
        start.assert_not_called()

    def test_a_failed_move_puts_every_replaced_file_back(self):
        staging = self.staged()
        real, calls = updater.os.replace, []

        def flaky(a, b):
            calls.append(b)
            if Path(b).name == "VERSION" and Path(a).parent == staging:
                raise OSError("disk")
            return real(a, b)
        with patch.object(updater.os, "replace", flaky):
            with self.assertRaises(OSError):
                updater.swap(staging, self.dir)
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.0")
        self.assertEqual((self.dir / "start.py").read_text(), "old start")
        self.assertFalse((self.dir / "updater.py").exists())  # new files are taken out again
        self.assertFalse((self.dir / "build" / "backup").exists())
        self.assertEqual((self.dir / "data" / "state.sqlite").read_text(), "customer work")

    def cut_off(self):
        """An update that stopped in the middle, as when the computer goes off: nothing is undone."""
        staging = self.staged({**GOOD, "shopee-affiliate-auto/steps/zz.py": "new"})
        real = updater.os.replace

        def power_cut(a, b):
            if Path(b) == self.dir / "steps" / "zz.py":
                raise OSError("power")
            return real(a, b)
        with patch.object(updater.os, "replace", power_cut), patch.object(updater, "recover", side_effect=[True, False]):
            with self.assertRaises(OSError):
                updater.swap(staging, self.dir)
        self.assertEqual((self.dir / "start.py").read_text(), "new start")
        self.assertTrue((self.dir / "steps" / "core.py").is_file())
        self.assertTrue((self.dir / "build" / updater.INCOMPLETE).is_file())

    def test_an_update_cut_off_in_the_middle_is_undone_at_the_next_open(self):
        self.cut_off()
        with patch.object(updater, "HERE", self.dir), patch.object(updater, "BUILD", self.dir / "build"), \
                patch.object(updater, "write_result") as result:
            self.assertEqual(updater.main(["--recover"]), 0)
        self.assertIn("รุ่นเดิม", result.call_args.args[2])
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.0")
        self.assertEqual((self.dir / "start.py").read_text(), "old start")
        self.assertFalse((self.dir / "steps" / "core.py").exists())
        self.assertFalse((self.dir / "build" / updater.INCOMPLETE).exists())
        self.assertEqual((self.dir / "data" / "state.sqlite").read_text(), "customer work")
        self.staged()
        updater.apply("0.2.0", dest=self.dir, staging=self.staging)     # and the next update works
        self.assertEqual((self.dir / "start.py").read_text(), "new start")

    def test_the_only_whole_copy_is_never_cleared(self):
        self.cut_off()
        backup = self.dir / "build" / "backup" / "start.py"
        self.assertEqual(backup.read_text(), "old start")
        with patch.object(updater, "replace", side_effect=OSError("still in use")), patch.object(updater, "log"):
            self.assertFalse(updater.recover(self.dir))
            with self.assertRaisesRegex(updater.UpdateError, "ติดตั้งทับ"):
                updater.swap(self.staged(), self.dir)
        self.assertEqual(backup.read_text(), "old start")
        self.assertTrue(updater.recover(self.dir))
        self.assertEqual((self.dir / "start.py").read_text(), "old start")

    def test_nothing_is_undone_while_an_update_is_still_running(self):
        from storage import lock_folder
        held = lock_folder(self.dir / "data")
        try:
            with patch.object(updater, "HERE", self.dir), patch.object(updater, "recover") as recover, \
                    patch.object(updater.sys, "stderr", io.StringIO()):
                self.assertEqual(updater.main(["--recover"]), 1)
        finally:
            updater.os.close(held)
        recover.assert_not_called()

    def test_packages_left_broken_are_installed_again_at_the_next_open(self):
        (self.dir / ".venv").mkdir()
        stamp = self.dir / updater.PIP_STAMP
        for works, left in ((True, b"httpx\n"), (False, b"")):
            stamp.write_bytes(b"httpx\n")

            def fail(*a):
                self.assertEqual(stamp.read_bytes(), b"")       # so a pip that is killed is noticed too
                raise updater.UpdateError("pip")
            with patch.object(updater, "packages_work", return_value=works), self.assertRaises(updater.UpdateError):
                updater.update_packages(Path("requirements.txt"), self.dir, "python", fail)
            self.assertEqual(stamp.read_bytes(), left)

    def test_a_briefly_locked_file_is_retried(self):
        tries = []

        def locked(a, b):
            tries.append(1)
            if len(tries) < 3:
                raise PermissionError("in use")
        with patch.object(updater.os, "replace", locked):
            updater.replace("a", "b", sleep=lambda s: None)
        self.assertEqual(len(tries), 3)

    def test_the_program_cannot_be_opened_half_updated(self):
        from storage import lock_folder
        held = lock_folder(self.dir / "data")  # the customer opened it again meanwhile
        try:
            with patch.object(updater, "wait_for_exit", return_value=True), \
                    patch.object(updater, "data_folder", return_value=self.dir / "data"), \
                    patch.object(updater, "LOCK_WAIT_S", 0), \
                    patch.object(updater, "apply") as apply, patch.object(updater, "write_result") as result, \
                    patch.object(updater, "start_detached") as start:
                self.assertEqual(updater.main(["--apply", "0.2.0", "--pid", "1"]), 1)
        finally:
            updater.os.close(held)
        apply.assert_not_called()
        start.assert_not_called()
        self.assertFalse(result.call_args.args[0])
        handle = updater.lock_data(self.dir / "data", wait=0)  # and the lock is free once it closes
        self.assertIsNotNone(handle)
        updater.os.close(handle)

    def test_data_folder_follows_the_start_arguments(self):
        self.assertEqual(updater.data_folder([]), updater.HERE / "data")
        self.assertEqual(updater.data_folder(["--port", "1", "--data", "D:/x"]), Path("D:/x"))
        self.assertEqual(updater.data_folder(["--data=rel"]), updater.HERE / "rel")

    def test_names_windows_would_rewrite_are_refused(self):
        for name in ("data./state.sqlite", "data /x", "a/b."):
            self.assertFalse(updater.safe_name(name), name)
        self.assertTrue(updater.safe_name("steps/core.py"))

    def test_installed_requirements_are_remembered_for_the_launcher(self):
        (self.dir / ".venv").mkdir()
        stamp = self.dir / updater.PIP_STAMP
        stamp.write_text("httpx\n")
        self.staged({**GOOD, "shopee-affiliate-auto/requirements.txt": "httpx\nnewlib\n"})
        updater.apply("0.2.0", dest=self.dir, staging=self.staging, pip=lambda *a: None)
        self.assertEqual(stamp.read_bytes(), (self.dir / "requirements.txt").read_bytes())

    def test_a_file_that_is_already_the_same_is_left_where_it_is(self):
        adb = self.dir / "bin" / "adb" / "adb.exe"
        adb.parent.mkdir(parents=True)
        adb.write_text("adb")
        staging, moved = self.staged(), []
        real = updater.os.replace
        with patch.object(updater.os, "replace", lambda a, b: (moved.append(Path(a).name), real(a, b))):
            updater.swap(staging, self.dir)
        self.assertNotIn("adb.exe", moved)      # it may be running
        self.assertIn("start.py", moved)

    def test_a_backup_that_cannot_be_deleted_does_not_stop_the_next_update(self):
        stuck = self.dir / "build" / "backup" / "bin" / "adb.exe"
        stuck.parent.mkdir(parents=True)
        with open(stuck, "w") as running:       # Windows keeps an open file, as it keeps a running program
            running.write("old adb")
            running.flush()
            self.staged()
            updater.apply("0.2.0", dest=self.dir, staging=self.staging)
        self.assertEqual((self.dir / "start.py").read_text(), "new start")
        self.assertFalse((self.dir / "build" / "backup-1").exists())

    def test_the_typing_helper_lands_only_when_the_release_lists_its_hash(self):
        apk = "shopee-affiliate-auto/bin/ime/tb-ime.apk"
        for data, listed, lands in (("ours", hashlib.sha256(b"ours").hexdigest(), True), ("ours", "0" * 64, False)):
            stamp = json.dumps({"files": {"bin/ime/tb-ime.apk": listed}})
            staging = self.staged({**GOOD, apk: data, "shopee-affiliate-auto/build.json": stamp})
            self.assertEqual((staging / "bin" / "ime" / "tb-ime.apk").is_file(), lands)
        # A list never opens the customer's own folders.
        listed = {name.split("/", 1)[1]: hashlib.sha256(text.encode()).hexdigest() for name, text in GOOD.items()}
        staging = self.staged({**GOOD, "shopee-affiliate-auto/build.json": json.dumps({"files": listed}),
                               "shopee-affiliate-auto/python/python.exe": "must not land"})
        self.assertFalse((staging / "data").exists() or (staging / ".venv").exists() or (staging / "python").exists())

    def test_windows_shows_the_new_version_for_this_installed_copy_only(self):
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ShopeeAffiliateAuto-TEST-version"

        def shown():
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as entry:
                return winreg.QueryValueEx(entry, "DisplayVersion")[0]
        updater.remember_version(self.dir, "0.2.0", key)        # a copy from the zip has no entry: nothing happens
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, key)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as entry:
            winreg.SetValueEx(entry, "DisplayVersion", 0, winreg.REG_SZ, "0.1.0")
            winreg.SetValueEx(entry, "InstallLocation", 0, winreg.REG_SZ, str(self.dir / "elsewhere") + "\\")
        updater.remember_version(self.dir, "0.2.0", key)
        self.assertEqual(shown(), "0.1.0")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, access=winreg.KEY_SET_VALUE) as entry:
            winreg.SetValueEx(entry, "InstallLocation", 0, winreg.REG_SZ, str(self.dir) + "\\")
        updater.remember_version(self.dir, "0.2.0", key)
        self.assertEqual(shown(), "0.2.0")

    def test_a_development_checkout_never_updates_itself(self):
        self.assertFalse(updater.updates_enabled())
        with patch.object(updater, "HERE", self.dir), patch.dict(updater.os.environ):
            updater.os.environ.pop("SHOPEE_AUTO_NO_UPDATE", None)
            self.assertTrue(updater.updates_enabled())      # what a customer has: no dev.py
            updater.os.environ["SHOPEE_AUTO_NO_UPDATE"] = "1"
            self.assertFalse(updater.updates_enabled())
            updater.os.environ.pop("SHOPEE_AUTO_NO_UPDATE")
            (self.dir / "dev.py").write_text("")
            self.assertFalse(updater.updates_enabled())

    def test_it_loads_no_program_module(self):
        """The files it replaces must not be loaded by it."""
        import ast
        tree = ast.parse((updater.HERE / "updater.py").read_text(encoding="utf-8"))
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(names, set(updater.sys.stdlib_module_names))


if __name__ == "__main__":
    main()
