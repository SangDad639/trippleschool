"""Installing on a Mac: the Python half (mac_setup.py) and the zip that carries the scripts."""
import gzip
import hashlib
import importlib.util
import io
import os
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile

import mac_env
import mac_setup

HERE = Path(__file__).resolve().parent
SCRIPTS = ("install.command", "VDO ENG Post.command")


class Folder(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.app = self.home / "Applications" / "it's vdo-eng-post"
        self.app.mkdir(parents=True)
        (self.home / "Desktop").mkdir()
        self.enterContext(patch.object(mac_setup, "HERE", self.app))
        self.enterContext(patch.object(mac_setup, "HOME", self.home))
        self.enterContext(patch.object(mac_env, "TOOLS", self.home / "tools"))
        self.said = []
        self.enterContext(patch.object(mac_setup, "say", side_effect=self.said.append))


class Ffmpeg(Folder):
    def setUp(self):
        super().setUp()
        self.files = {tool: gzip.compress(f"program {tool}".encode()) for tool in ("ffmpeg", "ffprobe")}
        pins = {tool: hashlib.sha256(data).hexdigest() for tool, data in self.files.items()}
        self.enterContext(patch.object(mac_setup, "FFMPEG", {"arm64": pins, "x64": {t: "0" * 64 for t in pins}}))
        self.asked = []
        self.enterContext(patch.object(mac_setup, "fetch", side_effect=self.fetch))
        self.enterContext(patch.object(mac_setup, "works", side_effect=lambda tool: (self.home / "tools/bin" / tool).exists()))

    def fetch(self, url):
        self.asked.append(url)
        return next(data for tool, data in self.files.items() if f"/{tool}-darwin-" in url)

    def test_both_programs_are_fetched_for_this_chip_and_only_once(self):
        with patch.object(mac_setup.platform, "machine", return_value="arm64"):
            mac_setup.install_ffmpeg()
            mac_setup.install_ffmpeg()
        self.assertEqual([url.rsplit("/", 1)[1] for url in self.asked], ["ffmpeg-darwin-arm64.gz", "ffprobe-darwin-arm64.gz"])
        self.assertTrue(all(url.startswith("https://github.com/eugeneware/ffmpeg-static/releases/download/b6.0/")
                            for url in self.asked))
        self.assertEqual((self.home / "tools/bin/ffprobe").read_bytes(), b"program ffprobe")

    def test_a_file_that_is_not_the_checked_one_is_never_kept(self):
        with patch.object(mac_setup.platform, "machine", return_value="x86_64"):
            with self.assertRaises(mac_setup.SetupError):
                mac_setup.install_ffmpeg()
        self.assertFalse((self.home / "tools/bin").exists() and any((self.home / "tools/bin").iterdir()))


class Steps(Folder):
    def works(self, answer=None, error=None, found="/opt/homebrew/bin/ffmpeg"):
        with patch.object(mac_setup.shutil, "which", return_value=found), \
                patch.object(mac_setup.subprocess, "run", side_effect=error, return_value=SimpleNamespace(returncode=answer)):
            return mac_setup.works("ffmpeg")

    def test_a_program_counts_only_when_it_starts(self):
        self.assertTrue(self.works(0))
        self.assertFalse(self.works(134))  # a Homebrew FFmpeg whose library is gone
        self.assertFalse(self.works(error=OSError(86, "Bad CPU type in executable")))  # an Intel one without Rosetta
        self.assertFalse(self.works(error=subprocess.TimeoutExpired("ffmpeg", 60)))
        self.assertFalse(self.works(0, found=None))

    def test_a_download_gives_the_bytes_or_a_message(self):
        (self.home / "file").write_bytes(b"bytes")
        self.assertEqual(mac_setup.fetch((self.home / "file").as_uri()), b"bytes")
        with self.assertRaisesRegex(mac_setup.SetupError, "อินเทอร์เน็ต"):
            mac_setup.fetch((self.home / "missing").as_uri())

    def test_packages_come_from_this_copys_list(self):
        with patch.object(mac_setup.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            mac_setup.install_packages()
            command = run.call_args.args[0]
            self.assertEqual(command[:4], [sys.executable, "-m", "pip", "install"])
            self.assertEqual(command[-2:], ["-r", str(self.app / "requirements.txt")])
            # Newest first would pick a package that must be compiled: av has no ready-made build for macOS 13.
            self.assertIn("--only-binary=:all:", command)
            run.return_value.returncode = 1
            with self.assertRaises(mac_setup.SetupError):
                mac_setup.install_packages()


class Pins(TestCase):
    def test_every_download_has_its_own_checksum(self):
        sums = [value for chip in mac_setup.FFMPEG.values() for value in chip.values()]
        self.assertEqual(sorted(mac_setup.FFMPEG), ["arm64", "x64"])
        self.assertEqual(len(set(sums)), 4)
        for value in sums:
            self.assertRegex(value, "^[0-9a-f]{64}$")


class Opening(Folder):
    def test_the_desktop_icon_opens_this_copy_even_with_odd_characters_in_the_path(self):
        self.assertTrue(mac_setup.desktop_icon())
        lines = (self.home / "Desktop" / "Auto Motion Post.command").read_bytes().decode("utf8").split("\n")
        self.assertEqual(lines[0], "#!/bin/bash")
        self.assertEqual(shlex.split(lines[1]), ["exec", "/bin/bash", str(self.app / "VDO ENG Post.command"), "$@"])

    def test_no_desktop_permission_is_not_a_failed_install(self):
        with patch.object(Path, "write_bytes", side_effect=PermissionError("Operation not permitted")):
            self.assertFalse(mac_setup.desktop_icon())

    def test_start_at_login_runs_the_updater_without_a_page(self):
        path = mac_setup.start_at_login()
        self.assertEqual(path.parent, self.home / "Library" / "LaunchAgents")
        item = plistlib.loads(path.read_bytes())
        self.assertEqual(item["ProgramArguments"], [str(self.app / ".venv/bin/python"), "-X", "utf8", str(self.app / "launch.py")])
        self.assertTrue(item["RunAtLoad"] and item["AbandonProcessGroup"])
        self.assertEqual(item["Label"], path.stem)
        self.assertNotIn("KeepAlive", item)

    def test_start_at_login_is_refused_where_macos_would_block_it(self):
        for name in ("Downloads", "Desktop", "Documents"):
            with self.subTest(name=name), patch.object(mac_setup, "HERE", self.home / name / "vdo-eng-post"):
                with self.assertRaisesRegex(mac_setup.SetupError, "Applications"):
                    mac_setup.start_at_login()
        self.assertFalse((self.home / "Library").exists())


class Main(Folder):
    def setUp(self):
        super().setUp()
        self.done = []
        for name in ("install_packages", "install_ffmpeg", "desktop_icon", "start_at_login"):
            self.enterContext(patch.object(mac_setup, name, side_effect=lambda name=name: self.done.append(name) or True))
        self.checked = self.enterContext(patch.object(mac_setup, "check", return_value=0))
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("CODEX_SANDBOX", None)

    def test_a_normal_install(self):
        self.assertEqual(mac_setup.main([]), 0)
        self.assertEqual(self.done, ["install_packages", "install_ffmpeg", "desktop_icon"])

    def test_start_at_login_only_when_asked(self):
        self.assertEqual(mac_setup.main(["--start-at-login"]), 0)
        self.assertEqual(self.done[-1], "start_at_login")

    def test_checking_changes_nothing(self):
        for answer in (0, 1, 2):
            self.checked.return_value = answer
            self.assertEqual(mac_setup.main(["--check"]), answer)
        self.assertEqual(self.done, [])

    def test_a_missing_program_is_reported_and_the_icon_is_there_for_after(self):
        self.checked.return_value = 1  # Chrome, say: the customer installs it, then opens the icon
        self.assertEqual(mac_setup.main(["--start-at-login"]), 1)
        self.assertEqual(self.done, ["install_packages", "install_ffmpeg", "desktop_icon"])

    def test_a_failed_step_is_a_message_not_a_trace(self):
        with patch.object(mac_setup, "install_packages", side_effect=mac_setup.SetupError("ไม่มีอินเทอร์เน็ต")):
            self.assertEqual(mac_setup.main([]), 1)

    def test_in_an_ais_sandbox_nothing_is_done(self):
        with patch.dict(os.environ, CODEX_SANDBOX="seatbelt"):
            self.assertEqual(mac_setup.main([]), mac_env.SANDBOX_EXIT)
            self.assertEqual(mac_setup.main(["--check"]), mac_env.SANDBOX_EXIT)
        self.assertEqual(self.done, [])
        self.checked.assert_not_called()

    def test_an_unknown_option_is_refused(self):
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            mac_setup.main(["--delete-everything"])
        self.assertEqual(self.done, [])


class Check(Folder):
    def run_check(self, chrome="/Applications/Google Chrome.app", tools=True, codex=True):
        launcher = SimpleNamespace(find_chrome=lambda: chrome)
        with patch.object(mac_setup, "load_app", return_value=launcher), \
                patch.object(mac_setup, "works", return_value=tools), \
                patch.object(mac_setup.shutil, "which", side_effect=lambda name, **k: None if name == "codex" and not codex else name):
            return mac_setup.check()

    def test_ready(self):
        self.assertEqual(self.run_check(), 0)

    def test_without_chrome_or_ffmpeg_it_cannot_work(self):
        self.assertEqual(self.run_check(chrome=None), 1)
        self.assertEqual(self.run_check(tools=False), 1)

    def test_without_codex_it_still_opens_and_says_so(self):
        self.assertEqual(self.run_check(codex=False), 0)
        self.assertTrue(any("Codex" in line for line in self.said))

    def test_missing_packages_ask_for_the_installer(self):
        with patch.object(mac_setup, "load_app", side_effect=ModuleNotFoundError("fastapi")):
            self.assertEqual(mac_setup.check(), 2)

    def test_the_link_downloader_is_one_of_the_packages(self):
        with patch.object(mac_setup.importlib.util, "find_spec", return_value=None), self.assertRaises(ImportError):
            mac_setup.load_app()


@skipUnless(importlib.util.find_spec("psutil") and importlib.util.find_spec("cryptography"), "installed on Macs only")
class RealCheck(TestCase):
    def test_everything_the_check_imports_exists(self):
        with TemporaryDirectory() as data:
            env = {k: v for k, v in os.environ.items() if k != "CODEX_SANDBOX"}
            done = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "mac_setup.py"), "--check"], cwd=HERE,
                                  env={**env, "VDO_ENG_DATA_DIR": data}, capture_output=True, timeout=120)
        # 1 = this computer has no Chrome or FFmpeg, which is not what is asked here.
        self.assertIn(done.returncode, (0, 1), (done.stdout + done.stderr).decode("utf8", "replace"))


class Zip(TestCase):
    """The zip is made on Windows; the Mac must still see scripts it may run."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("mac_builder", HERE / "build.py")
        self.build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.build)
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(self.build, "ROOT", self.root))

    def packed(self, **files):
        for name, data in files.items():
            (self.root / name).write_bytes(data)
        raw = io.BytesIO()
        with ZipFile(raw, "w") as archive:
            for name in files:
                self.build.add(archive, name)
        return ZipFile(raw)

    def test_mac_scripts_are_runnable_and_other_files_are_not(self):
        archive = self.packed(**{"install.command": b"#!/bin/bash\n", "start.py": b"x = 1\r\n"})
        modes = {i.filename: ((i.external_attr >> 16) & 0o777, i.create_system) for i in archive.infolist()}
        self.assertEqual(modes["vdo-eng-post/install.command"], (0o755, 3))
        self.assertEqual(modes["vdo-eng-post/start.py"][0] & 0o111, 0)
        self.assertEqual(archive.read("vdo-eng-post/start.py"), b"x = 1\r\n")

    def test_a_script_with_windows_line_ends_stops_the_build(self):
        with self.assertRaises(SystemExit):
            self.packed(**{"install.command": b"#!/bin/bash\r\n"})

    def test_the_scripts_here_have_mac_line_ends(self):
        for name in SCRIPTS:
            data = (HERE / name).read_bytes()
            self.assertTrue(data.startswith(b"#!/bin/bash\n"), name)
            self.assertNotIn(b"\r", data, name)

    def test_the_mac_only_packages_stay_off_windows(self):
        lines = (HERE / "requirements.txt").read_text("utf8").splitlines()
        for package in ("cryptography", "psutil"):
            line = next(row for row in lines if row.startswith(package))
            self.assertIn('sys_platform == "darwin"', line)
