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
