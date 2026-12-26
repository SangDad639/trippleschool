"""updater.py: the in-app updater behind ⟳ อัปเดต. No network: the feed and the download are faked."""
import hashlib
import io
import json
import urllib.error
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import updater

CMD = "เปิด Thaimart Affiliate Auto.cmd"
GOOD = {"affiliate-link-post/VERSION": "0.1.5\n", "affiliate-link-post/start.py": "new start",
        "affiliate-link-post/updater.py": "new updater", "affiliate-link-post/requirements.txt": "httpx\n",
        f"affiliate-link-post/{CMD}": "new cmd", "affiliate-link-post/runtime/core.py": "rt",
        "affiliate-link-post/data/state.sqlite": "must not land", "affiliate-link-post/.venv/x.exe": "must not land"}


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
        (self.dir / "VERSION").write_text("0.1.4\n")
        (self.dir / "start.py").write_text("old start")
        (self.dir / "requirements.txt").write_bytes(b"httpx\n")
        (self.dir / CMD).write_text("old cmd")
        self.staging = self.dir / "build" / "staging"

    def tearDown(self):
        self.tmp.cleanup()

    def staged(self, files=GOOD, latest="0.1.5"):
        path = self.dir / "r.zip"
        path.write_bytes(release(files))
        updater.stage(path, self.staging, latest)
        return self.staging

    def test_version_compare(self):
        self.assertTrue(updater.is_newer("0.1.10", "0.1.9"))
        self.assertFalse(updater.is_newer("0.1.4", "0.1.4"))
        self.assertFalse(updater.is_newer("", "0.1.4"))
        self.assertFalse(updater.is_newer("bad", "0.1.4"))

    def test_check_sends_the_desktop_token_and_treats_no_access_as_no_update(self):
        seen = []

        def fake(req, timeout):
            seen.append(req)
            return Response(json.dumps({"latest": "0.1.5", "url": "https://x", "sha256": "a" * 64}).encode())
        with patch("urllib.request.urlopen", fake):
            self.assertEqual(updater.check("tok", "dev", "0.1.4")["latest"], "0.1.5")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer tok")
        self.assertEqual(seen[0].get_header("X-app-version"), "0.1.4")
        self.assertTrue(seen[0].full_url.endswith("/api/programs/affiliate-link-post/version"))
        for code in (401, 403, 404):
            err = urllib.error.HTTPError("u", code, "no", {}, None)
            with patch("urllib.request.urlopen", side_effect=err):
                self.assertIsNone(updater.check("tok", "dev", "0.1.4"))
        with patch("urllib.request.urlopen", return_value=Response(b'{"latest":null}')):
            self.assertIsNone(updater.check("tok", "dev", "0.1.4"))
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(updater.UpdateError):
                updater.check("tok", "dev", "0.1.4")
        with self.assertRaises(updater.UpdateError):
            updater.check("tok", "dev", "0.1.4", api="http://plain")

    def test_download_checks_https_and_sha256(self):
        data = release(GOOD)
        target = self.dir / "build" / "update.zip"
        info = {"url": "https://x", "sha256": hashlib.sha256(data).hexdigest()}
        with patch("urllib.request.urlopen", return_value=Response(data)):
            updater.download(info, target)
        self.assertEqual(target.read_bytes(), data)
        with patch("urllib.request.urlopen", return_value=Response(b"tampered")):
            with self.assertRaisesRegex(updater.UpdateError, "sha256"):
                updater.download(info, target)
        self.assertFalse(target.exists())
        for bad in ({"url": "http://x", "sha256": "a" * 64}, {"url": "https://x", "sha256": "short"}):
            with self.assertRaises(updater.UpdateError):
                updater.download(bad, target)

    def test_stage_never_ships_customer_data_or_the_venv(self):
        staging = self.staged()
        self.assertEqual((staging / "start.py").read_text(), "new start")
        self.assertTrue((staging / "runtime" / "core.py").is_file())
        self.assertFalse((staging / "data").exists())
        self.assertFalse((staging / ".venv").exists())

    def test_stage_refuses_unsafe_incomplete_or_mislabelled_zips(self):
        for bad in ({**GOOD, "affiliate-link-post/../evil.py": "x"},
                    {**GOOD, "affiliate-link-post/C:/evil.py": "x"},
                    {**GOOD, "affiliate-link-post/CON.txt": "x"},
                    {k: v for k, v in GOOD.items() if not k.endswith("updater.py")}):
            with self.assertRaises(updater.UpdateError):
                self.staged(bad)
        with self.assertRaisesRegex(updater.UpdateError, "ไม่ตรง"):
            self.staged(latest="0.1.6")
        broken = self.dir / "broken.zip"
        broken.write_bytes(b"not a zip")
        with self.assertRaises(updater.UpdateError):
            updater.stage(broken, self.staging, "0.1.5")

    def test_prepare_leaves_nothing_staged_when_the_download_is_bad(self):
        with patch("urllib.request.urlopen", return_value=Response(b"tampered")):
            with self.assertRaises(updater.UpdateError):
                updater.prepare({"url": "https://x", "sha256": "a" * 64, "latest": "0.1.5"}, self.dir / "build")
        self.assertFalse((self.dir / "build" / "update.zip").exists())
        self.assertFalse(self.staging.exists())

    def test_apply_moves_files_in_keeps_data_and_skips_pip_when_requirements_are_the_same(self):
        self.staged()
        pip = []
        updater.apply("0.1.5", dest=self.dir, staging=self.staging, pip=lambda *a: pip.append(a))
        self.assertEqual(pip, [])
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.5")
        self.assertEqual((self.dir / "start.py").read_text(), "new start")
        self.assertEqual((self.dir / "data" / "state.sqlite").read_text(), "customer work")
        self.assertEqual((self.dir / CMD).read_text(), "new cmd")  # the old window had closed: settled
        self.assertFalse((self.dir / (CMD + ".next")).exists())
        self.assertFalse(self.staging.exists())

    def test_apply_installs_changed_requirements_first_and_a_pip_failure_changes_nothing(self):
        self.staged({**GOOD, "affiliate-link-post/requirements.txt": "httpx\nnewlib\n"})

        def fail(*a):
            raise updater.UpdateError("pip")
        with self.assertRaises(updater.UpdateError):
            updater.apply("0.1.5", dest=self.dir, staging=self.staging, pip=fail)
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.4")
        self.assertEqual((self.dir / "start.py").read_text(), "old start")
        self.staged({**GOOD, "affiliate-link-post/requirements.txt": "httpx\nnewlib\n"})
        pip = []
        updater.apply("0.1.5", dest=self.dir, staging=self.staging, pip=lambda req, py: pip.append(req.read_text()))
        self.assertEqual(pip, ["httpx\nnewlib\n"])
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.5")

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
            updater.apply("0.1.6", dest=self.dir, staging=self.staging)
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.4")

    def test_update_lock_refuses_a_second_update(self):
        lock = self.dir / "build" / "update.lock"
        with updater.update_lock(lock):
            with self.assertRaises(updater.UpdateError):
                with updater.update_lock(lock):
                    pass
        self.assertFalse(lock.exists())

    def test_result_is_shown_once(self):
        result = self.dir / "build" / "update-result.json"
        updater.write_result(False, "0.1.4", "อัปเดตไม่สำเร็จ", result)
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
                updater.main(["--apply", "0.1.5", "--pid", "1", "--", "--port", "8876"])
            self.assertEqual(result.call_args.args[0], outcome is None)
            args, kw = started[0]
            self.assertEqual(args[1:], [str(updater.HERE / "start.py"), "--port", "8876"])
            self.assertTrue(kw["new_console"])
            self.assertEqual(kw["env"]["THAIMART_REOPEN"], "1")

    def test_helper_does_not_touch_files_while_the_old_program_still_runs(self):
        with patch.object(updater, "wait_for_exit", return_value=False), \
                patch.object(updater, "apply") as apply, patch.object(updater, "write_result"), \
                patch.object(updater, "start_detached") as start:
            self.assertEqual(updater.main(["--apply", "0.1.5", "--pid", "1"]), 1)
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
        self.assertEqual((self.dir / "VERSION").read_text().strip(), "0.1.4")
        self.assertEqual((self.dir / "start.py").read_text(), "old start")
        self.assertFalse((self.dir / "updater.py").exists())  # new files are taken out again
        self.assertFalse((self.dir / "build" / "backup").exists())
        self.assertEqual((self.dir / "data" / "state.sqlite").read_text(), "customer work")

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
        from folder_lock import lock_folder
        held = lock_folder(self.dir / "data")  # the customer opened it again meanwhile
        try:
            with patch.object(updater, "wait_for_exit", return_value=True), \
                    patch.object(updater, "data_folder", return_value=self.dir / "data"), \
                    patch.object(updater, "LOCK_WAIT_S", 0), \
                    patch.object(updater, "apply") as apply, patch.object(updater, "write_result") as result, \
                    patch.object(updater, "start_detached") as start:
                self.assertEqual(updater.main(["--apply", "0.1.5", "--pid", "1"]), 1)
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
        self.assertTrue(updater.safe_name("runtime/core.py"))

    def test_a_source_checkout_never_updates_itself(self):
        self.assertTrue((updater.HERE / "build.py").exists())
        self.assertFalse(updater.updates_enabled())


if __name__ == "__main__":
    main()
