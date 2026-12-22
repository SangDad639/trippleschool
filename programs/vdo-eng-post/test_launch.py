"""launch.py: the in-app updater. No network: the feed and the download are faked."""
import hashlib
import io
import json
import os
import urllib.error
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import launch


def release(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


GOOD = {"vdo-eng-post/VERSION": "0.3.7\n", "vdo-eng-post/start.py": "new start",
        "vdo-eng-post/requirements.txt": "fastapi\n",
        "vdo-eng-post/launch.py": "new launch", "vdo-eng-post/VDO ENG Post.cmd": "new cmd",
        "vdo-eng-post/.venv/Scripts/python.exe": "must not land", "vdo-eng-post/runtime/app/x.py": "rt"}


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Launch(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / ".venv").mkdir()
        (self.dir / ".venv" / "keep.txt").write_text("venv")
        (self.dir / "VERSION").write_text("0.3.6\n")
        (self.dir / "VDO ENG Post.cmd").write_text("old cmd")

    def tearDown(self):
        self.tmp.cleanup()

    def write_zip(self, files):
        path = self.dir / "r.zip"
        path.write_bytes(release(files))
        return path

    def test_version_compare(self):
        self.assertTrue(launch.is_newer("0.3.10", "0.3.9"))
        self.assertFalse(launch.is_newer("0.3.6", "0.3.6"))
        self.assertFalse(launch.is_newer("", "0.3.6"))
        self.assertFalse(launch.is_newer("bad", "0.3.6"))

    def staged(self, files, latest="0.3.7"):
        staging = self.dir / "build/staging"
        launch.stage(self.write_zip(files), staging, latest)
        return staging

    def test_stage_then_swap_replaces_program_keeps_venv_and_defers_cmd(self):
        staging = self.staged({**GOOD, "vdo-eng-post/.VENV/x.py": "case variant", "vdo-eng-post/Build/y": "b",
                               "vdo-eng-post/.venv\\z.py": "backslash"})
        self.assertEqual((self.dir / "VERSION").read_text(), "0.3.6\n")  # staging never touches the live folder
        launch.swap(staging, self.dir)
        self.assertEqual((self.dir / "VERSION").read_text(), "0.3.7\n")
        self.assertEqual((self.dir / "start.py").read_text(), "new start")
        self.assertEqual((self.dir / "runtime/app/x.py").read_text(), "rt")
        self.assertEqual((self.dir / ".venv/keep.txt").read_text(), "venv")
        self.assertFalse((self.dir / ".venv/Scripts/python.exe").exists())
        self.assertFalse((self.dir / ".venv/x.py").exists())
        self.assertFalse((self.dir / ".venv/z.py").exists())
        self.assertFalse((self.dir / "build/y").exists())
        self.assertEqual((self.dir / "VDO ENG Post.cmd").read_text(), "old cmd")
        self.assertEqual((self.dir / "VDO ENG Post.cmd.next").read_text(), "new cmd")

    def test_swap_moves_version_last(self):
        staging = self.staged(GOOD)
        order = []
        real = launch.os.replace
        with patch.object(launch.os, "replace", side_effect=lambda a, b: (order.append(Path(b).name), real(a, b))):
            launch.swap(staging, self.dir)
        self.assertEqual(order[-1], "VERSION")

    def test_stage_refuses_unsafe_names_incomplete_and_mismatched_release(self):
        for bad in ({**GOOD, "vdo-eng-post/../evil.py": "x"}, {**GOOD, "vdo-eng-post/C:/evil.py": "x"},
                    {**GOOD, "vdo-eng-post/..\\..\\evil.py": "x"},
                    {**GOOD, "vdo-eng-post/a/b.txt:stream": "x"}, {**GOOD, "vdo-eng-post/CON.txt": "x"},
                    {"vdo-eng-post/VERSION": "0.3.7", "vdo-eng-post/start.py": "s"}):
            with self.subTest(bad=list(bad)[-1]):
                with self.assertRaises(launch.UpdateError):
                    self.staged(bad)
        with self.assertRaises(launch.UpdateError):
            self.staged(GOOD, latest="0.3.8")
        self.assertEqual((self.dir / "VERSION").read_text(), "0.3.6\n")

    def test_download_checks_sha256_and_https(self):
        data = release(GOOD)
        target = self.dir / "build/update.zip"
        good = {"url": "https://s3.example/x.zip", "sha256": hashlib.sha256(data).hexdigest()}
        with patch.object(launch.urllib.request, "urlopen", return_value=Response(data)):
            launch.download(good, target)
        self.assertEqual(target.read_bytes(), data)
        with patch.object(launch.urllib.request, "urlopen", return_value=Response(data)):
            with self.assertRaises(launch.UpdateError):
                launch.download({**good, "sha256": "0" * 64}, target)
        self.assertFalse(target.exists())
        for info in ({**good, "url": "http://s3.example/x.zip"}, {**good, "sha256": ""}):
            with self.assertRaises(launch.UpdateError):
                launch.download(info, target)

    def test_check_treats_no_access_as_no_update(self):
        def refuse(code):
            return urllib.error.HTTPError(launch.API, code, "x", {}, None)
        for code in (401, 403):
            with patch.object(launch.urllib.request, "urlopen", side_effect=refuse(code)):
                self.assertIsNone(launch.check("t", "d", "0.3.6"))
        with patch.object(launch.urllib.request, "urlopen", side_effect=refuse(500)):
            with self.assertRaises(launch.UpdateError):
                launch.check("t", "d", "0.3.6")
        with patch.object(launch.urllib.request, "urlopen", return_value=Response(json.dumps({"latest": None}).encode())):
            self.assertIsNone(launch.check("t", "d", "0.3.6"))
        seen = {}

        def capture(req, timeout):
            seen.update(req.headers)
            return Response(json.dumps({"latest": "0.3.7", "url": "https://x", "sha256": "a" * 64}).encode())
        with patch.object(launch.urllib.request, "urlopen", side_effect=capture):
            self.assertEqual(launch.check("tok", "dev", "0.3.6")["latest"], "0.3.7")
        self.assertEqual(seen["Authorization"], "Bearer tok")
        self.assertEqual(seen["X-app-version"], "0.3.6")

    def test_update_skips_source_checkout_running_app_and_signed_out(self):
        with patch.object(launch, "HERE", self.dir), patch.object(launch, "running", return_value=True), \
                patch.object(launch, "account", side_effect=AssertionError("app is open: no update")):
            self.assertIsNone(launch.update())
        with patch.object(launch, "account", side_effect=AssertionError("must not read the account")):
            self.assertIsNone(launch.update())  # this folder has build.py: a source checkout
        with patch.object(launch, "HERE", self.dir), patch.object(launch, "running", return_value=False), \
                patch.object(launch, "account", return_value=None), \
                patch.object(launch, "check", side_effect=AssertionError("no feed when signed out")):
            self.assertIsNone(launch.update())
        with patch.object(launch.os, "getenv", return_value="1"), patch.object(launch, "HERE", self.dir), \
                patch.object(launch, "account", side_effect=AssertionError("switched off")):
            self.assertIsNone(launch.update())

    def test_update_end_to_end(self):
        data = release(GOOD)
        info = {"latest": "0.3.7", "url": "https://s3.example/x.zip", "sha256": hashlib.sha256(data).hexdigest()}

        def run(**extra):
            with patch.object(launch, "HERE", self.dir), patch.object(launch, "running", return_value=False), \
                    patch.object(launch, "account", return_value=("t", "d")), \
                    patch.object(launch, "check", return_value=info), \
                    patch.object(launch.urllib.request, "urlopen", side_effect=lambda *a, **k: Response(data)), \
                    patch.object(launch, "install_requirements", **extra) as pip:
                return launch.update(), pip
        with self.assertRaises(launch.UpdateError):  # pip fails: nothing of the new release is on disk
            run(side_effect=launch.UpdateError("pip"))
        self.assertEqual((self.dir / "VERSION").read_text(), "0.3.6\n")
        self.assertFalse((self.dir / "start.py").exists())
        self.assertFalse((self.dir / "build/staging").exists())
        version, pip = run()
        self.assertEqual(version, "0.3.7")
        pip.assert_called_once_with(self.dir / "build/staging/requirements.txt")
        self.assertEqual((self.dir / "VERSION").read_text(), "0.3.7\n")
        self.assertFalse((self.dir / "build/update.zip").exists())
        self.assertFalse((self.dir / "build/staging").exists())
        with patch.object(launch, "HERE", self.dir), patch.object(launch, "running", return_value=False), \
                patch.object(launch, "account", return_value=("t", "d")), \
                patch.object(launch, "check", return_value=info), \
                patch.object(launch, "download", side_effect=AssertionError("already on 0.3.7")):
            self.assertIsNone(launch.update())


def app_copy(folder, version, venv=True):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "VERSION").write_text(version + "\n")
    (folder / "start.py").write_text("")
    (folder / "VDO ENG Post.cmd").write_text("")
    if venv:
        (folder / ".venv/Scripts").mkdir(parents=True, exist_ok=True)
        (folder / ".venv/Scripts/pythonw.exe").write_text("")
    return folder


class Shortcuts(TestCase):
    """0.3.6 left icons that open an old copy or skip the updater; launch.py repoints them."""

    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.new = app_copy(root / "new" / "vdo-eng-post", "0.3.8")
        self.old = app_copy(root / "old" / "vdo-eng-post", "0.3.6")
        self.newer = app_copy(root / "newer" / "vdo-eng-post", "0.4.0")

    def tearDown(self):
        self.tmp.cleanup()

    def startup(self, folder, script="start.py"):
        return {"path": "S.lnk", "kind": "startup", "target": str(folder / ".venv/Scripts/pythonw.exe"),
                "args": f'"{folder / script}"', "workdir": str(folder)}

    def desktop(self, folder, target="VDO ENG Post.cmd"):
        return {"path": "D.lnk", "kind": "desktop", "target": str(folder / target), "args": "", "workdir": str(folder)}

    def test_old_copy_elsewhere_is_repointed_here(self):
        plans = launch.plan_shortcuts([self.startup(self.old), self.desktop(self.old)], self.new)
        self.assertEqual([(p["path"], p["target"], p["args"], p["workdir"]) for p in plans], [
            ("S.lnk", str(self.new / ".venv/Scripts/pythonw.exe"), f'"{self.new / "launch.py"}"', str(self.new)),
            ("D.lnk", str(self.new / "VDO ENG Post.cmd"), "", str(self.new))])

    def test_startup_running_start_py_here_goes_through_the_updater(self):
        plans = launch.plan_shortcuts([self.startup(self.new)], self.new)
        self.assertEqual(plans[0]["args"], f'"{self.new / "launch.py"}"')

    def test_shortcuts_already_right_newer_copies_and_other_programs_are_left_alone(self):
        links = [self.startup(self.new, "launch.py"), self.desktop(self.new), self.desktop(self.new, "launch-local.cmd"),
                 self.startup(self.newer), self.desktop(self.newer),
                 {"path": "C.lnk", "kind": "desktop", "target": r"C:\Program Files\Chrome\chrome.exe",
                  "args": "", "workdir": r"C:\Program Files\Chrome"}]
        self.assertEqual(launch.plan_shortcuts(links, self.new), [])

    def test_no_startup_rewrite_without_this_copys_venv(self):
        bare = app_copy(Path(self.tmp.name) / "bare" / "vdo-eng-post", "0.3.8", venv=False)
        self.assertEqual([p["path"] for p in launch.plan_shortcuts([self.startup(self.old), self.desktop(self.old)], bare)],
                         ["D.lnk"])

    def test_not_an_app_folder_plans_nothing(self):
        self.assertEqual(launch.plan_shortcuts([self.startup(self.old)], Path(self.tmp.name)), [])


class Restart(TestCase):
    def test_wait_for_port_returns_once_the_old_server_lets_go(self):
        states = iter([True, True, False])
        with patch.object(launch, "running", side_effect=lambda: next(states)):
            self.assertTrue(launch.wait_for_port(sleep=lambda s: None))
        with patch.object(launch, "running", return_value=True):
            self.assertFalse(launch.wait_for_port(seconds=1, sleep=lambda s: None))

    def test_main_marks_start_py_as_launched_and_waits_on_restart(self):
        seen = {}
        with patch.dict(os.environ, {"VDO_ENG_RESTART": "1"}), patch.object(launch, "wait_for_port") as wait, \
                patch.object(launch, "update"), patch.object(launch, "fix_shortcuts"), \
                patch("launch_guard.main", side_effect=lambda **k: seen.update(
                    launched=os.environ.get("VDO_ENG_LAUNCHED"), restart=os.environ.get("VDO_ENG_RESTART"))):
            launch.main()
        wait.assert_called_once()
        self.assertEqual(seen, {"launched": "1", "restart": None})

    def test_a_failing_shortcut_fix_still_opens_the_app(self):
        with patch.object(launch, "update"), patch.object(launch, "fix_shortcuts", side_effect=OSError("x")), \
                patch("launch_guard.main", return_value=0) as run, patch.dict(os.environ, {}, clear=False):
            launch.main()
        run.assert_called_once()


class ReviewFixes(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        self.new = app_copy(root / "new" / "vdo-eng-post", "0.3.8")
        self.same = app_copy(root / "same" / "vdo-eng-post", "0.3.8")
        self.old = app_copy(root / "old" / "vdo-eng-post", "0.3.6")

    def tearDown(self):
        self.tmp.cleanup()

    def test_shortcut_to_a_file_inside_a_copy_is_not_ours(self):
        (self.old / "docs").mkdir()
        links = [{"path": "G.lnk", "kind": "desktop", "target": str(self.old / "docs" / "guide.pdf"),
                  "args": "", "workdir": str(self.old / "docs")},
                 {"path": "W.lnk", "kind": "desktop", "target": str(self.old / "exports" / "a" / "b.mp4"),
                  "args": "", "workdir": str(self.old)}]
        self.assertEqual(launch.plan_shortcuts(links, self.new), [])

    def test_same_version_copies_keep_their_own_icons(self):
        link = {"path": "D.lnk", "kind": "desktop", "target": str(self.same / "VDO ENG Post.cmd"),
                "args": "", "workdir": str(self.same)}
        self.assertEqual(launch.plan_shortcuts([link], self.new), [])

    def test_second_updater_waits_for_the_first(self):
        lock = self.root / "update.lock"
        lock.write_text("")
        waits = []

        def sleep(s):
            waits.append(s)
            if len(waits) == 3:
                lock.unlink()  # the first updater finished
        with launch.update_lock(lock, wait=60, sleep=sleep):
            self.assertTrue(lock.exists())
        self.assertEqual(len(waits), 3)
        self.assertFalse(lock.exists())

    def test_lock_left_by_a_crash_is_taken_over_and_a_live_one_times_out(self):
        lock = self.root / "update.lock"
        lock.write_text("")
        old = launch.LOCK_STALE_S + 10
        os.utime(lock, (os.path.getmtime(lock) - old,) * 2)
        with launch.update_lock(lock, wait=0, sleep=lambda s: None):
            pass
        lock.write_text("")
        with self.assertRaises(launch.UpdateError):
            with launch.update_lock(lock, wait=0, sleep=lambda s: None):
                pass

    def test_shortcut_scan_runs_once_per_version_per_day(self):
        with patch.object(launch, "HERE", self.new), patch.object(launch.sys, "platform", "win32"), \
                patch.object(launch, "updates_enabled", return_value=True), \
                patch.object(launch, "_powershell", return_value="[]") as ps:
            launch.fix_shortcuts(today="2026-12-22")
            launch.fix_shortcuts(today="2026-12-22")
            self.assertEqual(ps.call_count, 1)
            launch.fix_shortcuts(today="2026-12-23")
            self.assertEqual(ps.call_count, 2)
