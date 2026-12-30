"""Installer, uninstaller, bundled tools, packages and the Triple School sign-in path. Local only: nothing is
downloaded, no package is installed and no Python environment is created.

The one exception is asked for by name: SHOPEE_REAL_INSTALL=1 builds the installer and runs it for real in a
temporary folder (RealInstallTests, a few minutes, downloads Python and the packages)."""
import ast
import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from unittest.mock import Mock, patch
import zipfile

import httpx

import desktop_auth
import desktop_google
import media_tools
import render_plan
import storage
from tools import ffmpeg_bundle, package, release_checks, setup_exe
import updater

APP = Path(__file__).resolve().parent
INSTALL = APP / "install.ps1"
UNINSTALL = APP / "uninstall.ps1"
SETUP = APP / "tools" / "installer" / "setup.iss"
LAUNCHER = APP / package.LAUNCHER
POWERSHELL = shutil.which("powershell.exe")


def run_ps(script, cwd, env=None, source=INSTALL):
    """Dot-source install.ps1 (defines its functions only) and run ``script``. -> (exit code, output)."""
    out = Path(cwd) / "result.txt"
    command = (f"$ErrorActionPreference='Stop'; . '{source}'; "
               f"$r = & {{ {script} }} 3>&1 | ForEach-Object {{ \"$_\" }}; "
               f"[IO.File]::WriteAllLines('{out}', [string[]]@($r), [Text.Encoding]::UTF8)")
    done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-Command", command], cwd=cwd, env=env, capture_output=True, timeout=60)
    text = out.read_text(encoding="utf-8-sig") if out.exists() else ""
    return done.returncode, text + done.stderr.decode("utf-8", "replace")


def windows_env(**values):
    """Windows environment names ignore case; replace the existing key instead of adding a twin."""
    env = {k.upper(): v for k, v in os.environ.items()}
    env.update({k.upper(): str(v) for k, v in values.items()})
    return env


@contextlib.contextmanager
def held(path):
    """``path`` open and shared with nobody, as the installer holds it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0xC0000000, 0, None, 4, 0, None)     # read and write, no sharing, open or create
    assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
    try:
        yield
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def fake_python(folder, code):
    """A stand-in for python.exe that records its arguments and exits with ``code``."""
    exe = Path(folder) / "fakepython.cmd"
    exe.write_text(f'@echo %* > "{Path(folder) / "args.txt"}"\r\n@exit /b {code}\r\n', encoding="ascii")
    return exe


class InstallerFileTests(unittest.TestCase):
    def test_installer_is_utf8_with_bom_so_windows_powershell_reads_thai(self):
        self.assertTrue(INSTALL.read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_installer_never_deletes_anything(self):
        text = INSTALL.read_text(encoding="utf-8-sig")
        self.assertIsNone(re.search(r"(?i)\b(Remove-Item|rmdir|rd|del|Clear-Content|Move-Item)\b", text))
        self.assertNotRegex(text, r"(?i)codex-runtimes", "the developer's Codex runtime is not a dependency")
        self.assertIn("venv --clear .venv", text)       # --clear empties .venv only, never data

    def test_launcher_installs_when_packages_changed_and_keeps_data(self):
        raw = LAUNCHER.read_bytes()
        raw.decode("ascii")
        text = raw.decode("ascii").lower()
        self.assertIn('fc /b "requirements.txt" ".venv\\requirements.installed"', text)
        self.assertIn("install.ps1", text)
        self.assertNotIn("codex-runtimes", text)
        # The only thing it may delete is the launcher an update left beside it (updater.CMDS).
        self.assertEqual(re.findall(r"\b(?:rd|rmdir|del|erase)\b.*", text), ['del "%~f0.next" >nul 2>&1\r'])

    def test_an_updated_launcher_waiting_beside_it_takes_its_place_at_the_next_open(self):
        with tempfile.TemporaryDirectory() as folder:
            launcher = Path(folder) / LAUNCHER.name
            launcher.write_bytes(LAUNCHER.read_bytes())
            waiting = Path(folder) / (LAUNCHER.name + ".next")
            waiting.write_bytes(b"@echo off\r\necho new launcher ran\r\nexit /b 0\r\n")
            done = subprocess.run(["cmd.exe", "/c", str(launcher)], cwd=folder, capture_output=True, timeout=30,
                                  stdin=subprocess.DEVNULL)
            self.assertIn(b"new launcher ran", done.stdout, done.stderr)
            self.assertIn(b"new launcher ran", launcher.read_bytes())
            self.assertFalse(waiting.exists())

    @unittest.skipUnless(POWERSHELL, "Windows PowerShell")
    def test_installer_parses(self):
        command = ("$e=$null; [void][Management.Automation.Language.Parser]::ParseFile("
                   f"'{INSTALL}', [ref]$null, [ref]$e); $e.Count")
        done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.strip(), "0", done.stdout + done.stderr)


@unittest.skipUnless(POWERSHELL, "Windows PowerShell")
class InstallerStepTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_a_failed_adb_download_only_warns_and_says_how_to_copy_it(self):
        exe = fake_python(self.folder, 1)
        code, out = run_ps(f"Install-Adb -Python '{exe}'", self.folder)
        self.assertEqual(code, 0, out)
        self.assertIn("ติดตั้ง ADB ไม่สำเร็จ", out)
        self.assertIn(r"tools\adb_bundle.py --from", out)
        self.assertIn("False", out)
        self.assertIn(r"tools\adb_bundle.py", (self.folder / "args.txt").read_text())

    def test_adb_from_a_folder_is_passed_through(self):
        exe = fake_python(self.folder, 0)
        code, out = run_ps(f"Install-Adb -Python '{exe}' -From 'C:\\adb here'", self.folder)
        self.assertEqual(code, 0, out)
        self.assertNotIn("ไม่สำเร็จ", out)
        self.assertIn("--from", (self.folder / "args.txt").read_text())

    def test_missing_chrome_and_codex_only_warn(self):
        empty = self.folder / "empty"
        empty.mkdir()
        code, out = run_ps(f"Test-Extras -ChromeRoots '{empty}'", self.folder, windows_env(PATH=empty))
        self.assertEqual(code, 0, out)
        self.assertIn("ไม่พบ Google Chrome", out)
        self.assertIn("ไม่พบ Codex CLI", out)
        self.assertIn("2", out.split())

    def test_chrome_is_found_where_windows_installs_it(self):
        chrome = self.folder / "local" / "Google" / "Chrome" / "Application" / "chrome.exe"
        chrome.parent.mkdir(parents=True)
        chrome.write_bytes(b"")
        code, out = run_ps(f"Find-Chrome '{self.folder / 'empty'}', '{self.folder / 'local'}'", self.folder)
        self.assertEqual(code, 0, out)
        self.assertIn(str(chrome), out)


    def test_its_own_python_is_unpacked_only_when_the_download_is_the_pinned_one(self):
        archive = self.folder / "python.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            for name in ("python.exe", "Lib/os.py", "Lib/venv/__init__.py", "Lib/test/test_os.py", "Doc/python.chm", "tcl/tcl.txt"):
                zipped.writestr(name, name)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        app = self.folder / "โปรแกรม ของฉัน"
        app.mkdir()
        works = "function Test-Python($e) { Test-Path -LiteralPath $e }; "
        call = f"Install-PrivatePython -Url '{archive.as_uri()}' -Sha256 "
        code, out = run_ps(works + f"try {{ {call} '{'0' * 64}' }} catch {{ \"$_\" }}", app)
        self.assertEqual(code, 0, out)
        self.assertIn("ไม่ตรงรุ่นที่รับรอง", out)
        self.assertFalse((app / "python").exists())
        code, out = run_ps(works + call + f"'{digest}'", app)
        self.assertEqual(code, 0, out)
        found = {p.relative_to(app / "python").as_posix() for p in (app / "python").rglob("*") if p.is_file()}
        self.assertEqual(found, {"python.exe", "Lib/os.py", "Lib/venv/__init__.py", "python.installed"})
        archive.unlink()        # asked again, it is there already and nothing is downloaded
        code, out = run_ps(works + call + f"'{digest}'", app)
        self.assertEqual(code, 0, out)
        self.assertIn("python.exe", out)

    def test_no_internet_is_said_in_thai_and_kept_in_the_log(self):
        gone = (self.folder / "gone.zip").as_uri()
        code, out = run_ps(f"try {{ Install-PrivatePython -Url '{gone}' }} catch {{ \"$_\" }}", self.folder)
        self.assertEqual(code, 0, out)
        self.assertIn("ตรวจอินเทอร์เน็ต", out)
        self.assertIn("gone.zip", (self.folder / "install.log").read_text(encoding="utf-8"))

    def test_the_installer_window_gets_marked_lines(self):
        code, out = run_ps("$script:FromSetup = $true; Write-Step 'กำลังทำ' 6>&1", self.folder)
        self.assertEqual(code, 0, out)
        self.assertIn("STEP|กำลังทำ", out)

    def test_nothing_is_installed_while_the_program_or_the_installer_is_busy(self):
        (self.folder / "data").mkdir()
        call = "try { $script:Lock = Lock-Program; 'free' } catch { \"$_\" }"
        self.assertIn("free", run_ps(call, self.folder)[1])
        handle = storage.lock_folder(self.folder / "data")
        self.assertIn("รอให้เสร็จก่อน", run_ps(call, self.folder)[1])
        os.close(handle)
        with held(self.folder / "build" / "setup.lock"):
            self.assertIn("รอให้เสร็จก่อน", run_ps(call, self.folder)[1])
        self.assertIn("free", run_ps(call, self.folder)[1])

    def test_a_package_installation_that_was_cut_off_is_done_again(self):
        stamp = self.folder / ".venv" / "requirements.installed"
        stamp.parent.mkdir()
        for path in (stamp, self.folder / "requirements.txt"):
            path.write_text("httpx\n", encoding="utf-8")
        venv = f"$script:Venv = '{fake_python(self.folder, 1)}'; $Venv = $script:Venv; "
        broken, works = "function Test-Packages { $false }; ", "function Test-Packages { $true }; "
        code, out = run_ps(venv + works + "Install-Packages; 'skipped'", self.folder)
        self.assertIn("skipped", out)       # nothing changed: no internet is needed
        self.assertFalse((self.folder / "args.txt").exists())
        code, out = run_ps(venv + broken + "try { Install-Packages } catch { \"$_\" }", self.folder)
        self.assertIn("ติดตั้งส่วนประกอบไม่สำเร็จ", out)
        self.assertIn("pip install", (self.folder / "args.txt").read_text())
        self.assertNotEqual(stamp.read_bytes(), (self.folder / "requirements.txt").read_bytes())

    def test_a_python_that_cannot_run_is_not_used(self):
        for code, wanted in ((1, "False"), (0, "True")):
            _, out = run_ps(f"Test-Python '{fake_python(self.folder, code)}'", self.folder)
            self.assertIn(wanted, out)


@unittest.skipUnless(POWERSHELL, "Windows PowerShell")
class LauncherTests(unittest.TestCase):
    """The .cmd itself, in a folder that holds a stand-in program and a real .venv without packages."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name) / "โปรแกรม ของฉัน"
        self.app.mkdir()
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(self.app / ".venv")], check=True, capture_output=True, timeout=60)
        for name in (LAUNCHER.name, "updater.py", "install.ps1"):
            shutil.copyfile(APP / name, self.app / name)
        for name, text in (("start.py", "print('new start')"), ("VERSION", "0.1.0"), ("requirements.txt", "httpx\n"),
                           (".venv/requirements.installed", "httpx\n")):
            (self.app / name).write_text(text, encoding="utf-8")

    def test_what_an_ai_asks_for_reaches_the_program(self):
        (self.app / "start.py").write_text("import sys; print('asked', sys.argv[1:])", encoding="utf-8")
        self.assertIn("asked ['--no-browser']", self.open("--no-browser"))
        self.assertIn("asked []", self.open())

    def open(self, *arguments):
        done = subprocess.run(["cmd.exe", "/c", str(self.app / LAUNCHER.name), *arguments], cwd=self.app, capture_output=True, timeout=60,
                              stdin=subprocess.DEVNULL, env=windows_env(PYTHONIOENCODING="utf-8"))
        return done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")

    def test_an_update_that_was_cut_off_is_undone_before_the_program_starts(self):
        backup = self.app / "build" / "backup"
        backup.mkdir(parents=True)
        (backup / "start.py").write_text("print('old start')", encoding="utf-8")
        (self.app / "build" / updater.INCOMPLETE).write_text('{"backup": "backup", "new": []}', encoding="utf-8")
        said = self.open()
        self.assertIn("old start", said)
        self.assertNotIn("new start", said)
        self.assertFalse((self.app / "build" / updater.INCOMPLETE).exists())

    def test_the_program_does_not_start_while_the_installer_works(self):
        (self.app / "build").mkdir()
        lock = self.app / "build" / "setup.lock"
        with held(lock):
            self.assertNotIn("new start", self.open())
        self.assertIn("new start", self.open())     # the file that stays behind does no harm


@unittest.skipUnless(POWERSHELL, "Windows PowerShell")
class UninstallTests(unittest.TestCase):
    """uninstall.ps1 on a made-up copy in a temporary folder with spaces and Thai letters."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.app = self.home / "โฟลเดอร์ ของฉัน" / "Shopee Affiliate Auto"
        self.outside = self.home / "outside"
        self.write(self.outside / "keep.txt", self.outside / "site-packages" / "keep.txt")
        self.listed = ["start.py", "assets/app.css", "phones/adb.py", "bin/adb/adb.exe", "VERSION"]
        self.write(*(self.app / rel for rel in self.listed), self.app / "data" / "state.sqlite",
                   self.app / "phones" / "__pycache__" / "adb.pyc", self.app / ".venv" / "Lib" / "x.py",
                   self.app / "python" / "python.exe", self.app / "build" / "backup" / "old.py", self.app / "install.log")

    @staticmethod
    def write(*paths):
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")

    def stamp(self, *more, slug="shopee-affiliate-auto"):
        files = {rel: "0" * 64 for rel in [*self.listed, *more]}
        (self.app / "build.json").write_text(json.dumps({"slug": slug, "files": files}), encoding="utf-8")

    def link(self, at, target):
        at.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(at), str(target)], check=True, capture_output=True)

    def remove(self):
        done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(UNINSTALL),
                               "-Root", str(self.app)], capture_output=True, timeout=60, cwd=self.home)
        return done.returncode, done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")

    def left(self):
        return {p.relative_to(self.app).as_posix() for p in self.app.rglob("*") if p.is_file()}

    def test_everything_of_the_program_goes_and_the_customers_things_stay(self):
        self.stamp()
        self.write(self.app / "phones" / "รูปของฉัน.png", self.app / "my notes.txt")
        code, out = self.remove()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.left(), {"data/state.sqlite", "phones/รูปของฉัน.png", "my notes.txt"})
        self.assertFalse((self.app / "assets").exists())

    def test_a_list_that_names_other_places_deletes_nothing_there(self):
        self.stamp("../outside/keep.txt", str(self.outside / "keep.txt"), "data/state.sqlite", "DATA/other.sqlite",
                   "data./state.sqlite", "assets/../../../outside/keep.txt", "assets//app.css")
        code, out = self.remove()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.left(), {"data/state.sqlite"})
        self.assertTrue((self.outside / "keep.txt").is_file())

    def test_a_file_that_cannot_be_removed_is_reported(self):
        self.stamp()
        with held(self.app / "start.py"):
            code, out = self.remove()
        self.assertEqual(code, 2, out)
        self.assertIn("start.py", self.left())

    def test_a_link_is_removed_but_never_followed(self):
        self.stamp("linked/keep.txt")
        self.link(self.app / "linked", self.outside)
        self.link(self.app / ".venv" / "Lib" / "site-packages", self.outside / "site-packages")
        shutil.rmtree(self.app / "python")
        self.link(self.app / "python", self.outside)
        code, out = self.remove()
        self.assertEqual(code, 0, out)
        self.assertTrue((self.outside / "keep.txt").is_file())
        self.assertTrue((self.outside / "site-packages" / "keep.txt").is_file())
        self.assertFalse((self.app / ".venv").exists())
        self.assertFalse((self.app / "python").exists())

    def test_any_other_folder_is_left_alone(self):
        cases = ((lambda: None, "no list"), (lambda: self.stamp(slug="mv-studio"), "another program"),
                 (lambda: (self.stamp(), self.write(self.app / "dev.py")), "the developer's checkout"))
        for prepare, why in cases:
            with self.subTest(why):
                prepare()
                before = self.left()
                code, out = self.remove()
                self.assertEqual(code, 1, out)
                self.assertIn("ไม่ลบอะไร", out)
                self.assertEqual(self.left(), before)

    def test_it_parses_and_reads_as_utf8(self):
        self.assertTrue(UNINSTALL.read_bytes().startswith(b"\xef\xbb\xbf"))


class SetupScriptTests(unittest.TestCase):
    """tools/installer/setup.iss, read as text. RealInstallTests runs what it makes."""
    def setUp(self):
        self.text = SETUP.read_text(encoding="utf-8-sig")
        self.code = "\n".join(line for line in self.text.splitlines() if not line.startswith(";"))

    def section(self, name):
        return re.search(rf"^\[{name}\]\n(.*?)(?=^\[|\Z)", self.code, re.M | re.S).group(1)

    def test_it_is_for_one_person_and_needs_no_administrator(self):
        self.assertIn("PrivilegesRequired=lowest", self.code)
        self.assertIn(r"DefaultDirName={localappdata}\Programs", self.code)
        self.assertNotRegex(self.code, r"(?i)HKLM|HKEY_LOCAL|\{(auto|common)|runas|PrivilegesRequiredOverridesAllowed")

    def test_a_folder_is_taken_for_ours_only_with_our_own_files_in_it(self):
        rule = self.code[self.code.index("function FolderProblem"):self.code.index("function NextButtonClick")]
        self.assertIn(r"HoldsOnly(Folder, '') or (FileExists(Folder + '\data\app.lock') and FileExists(Folder + '\data\state.sqlite'))", rule)
        # what an uninstallation could not clear may stay behind, but only in the folder this installer chooses itself
        default = rule.index(r"ExpandConstant('{localappdata}\Programs\{#App}')")
        self.assertLess(default, rule.index("HoldsOnly(Folder, '|data|build|bin|python|.venv|')"))
        self.assertEqual(rule.count("HoldsOnly("), 2)

    def test_the_customers_data_is_deleted_in_one_place_only(self):
        self.assertNotIn("data", self.section("UninstallDelete") + self.section("Files"))
        self.assertEqual(self.section("InstallDelete").strip(), 'Type: files; Name: "{app}\\build\\update.incomplete"')
        deletes = re.findall(r"(?:DelTree|DeleteFile|RemoveDir)\(.*", self.code)
        self.assertEqual(len(deletes), 2, deletes)
        self.assertIn("if DeleteData and not DelTree(ExpandConstant('{app}\\data')", self.code)

    def test_the_updater_knows_the_key_the_installer_makes(self):
        self.assertIn("Result := 'ShopeeAffiliateAuto';", self.code)
        self.assertTrue(updater.UNINSTALL_KEY.endswith(r"\Uninstall\ShopeeAffiliateAuto_is1"))

    def test_shortcuts_have_the_icon_and_open_the_launcher(self):
        icons = self.section("Icons")
        self.assertEqual(icons.count(r'Filename: "{app}\{#Launcher}"; WorkingDir: "{app}"; IconFilename: "{app}\assets\icon.ico"'), 2)
        self.assertIn(f'#define Launcher "{package.LAUNCHER}"', self.text)
        self.assertIn(f'#define Guide "{package.GUIDE}"', self.text)

    def test_the_icon_has_every_size_windows_asks_for(self):
        raw = (APP / "assets" / "icon.ico").read_bytes()
        count = int.from_bytes(raw[4:6], "little")
        sizes = {raw[6 + 16 * i] or 256 for i in range(count)}
        self.assertLessEqual({16, 32, 48, 256}, sizes)


@unittest.skipUnless(ffmpeg_bundle.installed(), "bin/ffmpeg: run tools/ffmpeg_bundle.py")
class BundledFfmpegTests(unittest.TestCase):
    """What the program asks of FFmpeg, done by the very files that are sold."""
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name) / "คลิป ทดสอบ"
        cls.folder.mkdir()
        cls.vp9 = cls.folder / "vp9.mp4"
        cls.make(cls.vp9, "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-c:a", "libopus")
        cls.h264 = cls.folder / "h264.mp4"
        cls.make(cls.h264, "-c:v", "h264_mf", "-b:v", "2M", "-pix_fmt", "yuv420p", "-c:a", "aac")

    @classmethod
    def make(cls, path, *codec):
        done = media_tools.run(media_tools.ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=2",
                               "-f", "lavfi", "-i", "sine=frequency=440:duration=2", *codec, "-shortest", path)
        assert not done.returncode, done.stderr.decode("utf-8", "replace")

    def look(self, path):
        done = media_tools.run(media_tools.ffprobe(), "-v", "error", "-show_streams", "-show_format", "-of", "json", path)
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(done.stdout)
        return {s["codec_type"]: s["codec_name"] for s in found["streams"]}, float(found["format"]["duration"])

    def test_the_programs_own_copy_is_the_one_used(self):
        self.assertEqual(Path(media_tools.ffmpeg()).parent, ffmpeg_bundle.DEST)
        self.assertTrue(media_tools.health()["ok"])

    def test_a_clip_no_phone_plays_becomes_h264_and_aac(self):
        path = self.folder / "convert.mp4"
        shutil.copyfile(self.vp9, path)
        self.assertEqual(self.look(path)[0], {"video": "vp9", "audio": "opus"})
        render_plan.make_playable(path)
        codecs, seconds = self.look(path)
        self.assertEqual(codecs, {"video": "h264", "audio": "aac"})
        self.assertAlmostEqual(seconds, 2, delta=0.2)

    def test_parts_are_joined_without_a_new_encode(self):
        out = self.folder / "joined.mp4"
        render_plan.join_parts([self.h264, self.h264], out)
        codecs, seconds = self.look(out)
        self.assertEqual(codecs, {"video": "h264", "audio": "aac"})
        self.assertAlmostEqual(seconds, 4, delta=0.3)

    def test_a_frame_is_saved_as_jpg(self):
        frame = self.folder / "frame.jpg"
        done = media_tools.run(media_tools.ffmpeg(), "-y", "-v", "error", "-ss", "1", "-i", self.h264, "-frames:v", "1", "-q:v", "2", frame)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(frame.read_bytes().startswith(b"\xff\xd8\xff"))


def windows_places():
    """Names on the real Desktop, in the real Start menu and in this person's uninstall list."""
    command = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
               "Get-ChildItem -Name ([Environment]::GetFolderPath('Desktop')), ([Environment]::GetFolderPath('Programs')); "
               "(Get-ChildItem HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall).PSChildName")
    done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, timeout=60)
    return sorted(done.stdout.decode("utf-8").splitlines())


TEST_KEY = updater.UNINSTALL_KEY.replace("Auto_is1", "Auto-TEST_is1")


@unittest.skipUnless(os.environ.get("SHOPEE_REAL_INSTALL") == "1" and POWERSHELL and setup_exe.compiler(),
                     "SHOPEE_REAL_INSTALL=1 runs the real installer (needs Inno Setup and the internet)")
class RealInstallTests(unittest.TestCase):
    """The life of one copy, with the real installer. Shortcuts go into the test folder and the uninstall entry has
    its own test key, so the real Desktop, Start menu and entry of this computer are not touched."""
    @classmethod
    def setUpClass(cls):
        cls.before = windows_places()
        temp = tempfile.TemporaryDirectory(prefix="ทดสอบ ติดตั้ง ", ignore_cleanup_errors=True)
        cls.addClassCleanup(temp.cleanup)
        cls.addClassCleanup(cls.forget)
        cls.home = Path(temp.name).resolve()        # TEMP may hold a short name (WINDOW~1)
        cls.app = cls.home / "คุณ สมชาย" / "Shopee Affiliate Auto"
        cls.log = cls.home / "log.txt"
        built = package.build(APP, cls.home / "out", require_tools=True)
        cls.version = built["version"]
        cls.setup = setup_exe.build(built["folder"], cls.home / "out", cls.version, "rc")
        cls.newer_version = updater_next(cls.version)
        cls.newer = cls.newer_setup(built["folder"])

    @classmethod
    def newer_setup(cls, folder):
        """The next version: another number and one more file."""
        out = cls.home / "newer"
        copy = shutil.copytree(folder, out / package.NAME)
        (copy / "VERSION").write_text(cls.newer_version + "\n", encoding="utf-8")
        (copy / "assets" / "new.css").write_text("/* new */", encoding="utf-8")
        stamp = json.loads((copy / package.STAMP).read_text(encoding="utf-8"))
        stamp["version"] = cls.newer_version
        stamp["files"] = {**stamp["files"], "assets/new.css": "0" * 64}
        (copy / package.STAMP).write_text(json.dumps(stamp), encoding="utf-8")
        return setup_exe.build(copy, out, cls.newer_version, "rc")

    @staticmethod
    def forget():
        """Take the test key away when a test stopped halfway."""
        import winreg
        with contextlib.suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)

    def install(self, setup, *more):
        started = time.monotonic()
        done = subprocess.run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={self.app}", f"/TESTROOT={self.home}",
                               f"/LOG={self.log}", *more], timeout=900)       # of two /DIR the last one counts
        print(f"\n{setup.name} {' '.join(more)}: exit {done.returncode} in {time.monotonic() - started:.0f}s")
        return done.returncode

    def uninstall(self, *more):
        done = subprocess.run([self.app / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", f"/TESTROOT={self.home}", *more], timeout=300)
        for _ in range(60):         # the uninstaller goes on in a copy of itself
            if done.returncode or not (self.app / "unins000.exe").exists():
                break
            time.sleep(0.5)
        time.sleep(1)
        left = self.left()
        print(f"\nuninstall {' '.join(more)}: exit {done.returncode}, {len(left)} files left {left[:6]}")
        return done.returncode

    def left(self):
        return sorted(p.relative_to(self.app).as_posix() for p in self.app.rglob("*") if p.is_file()) if self.app.exists() else []

    def entry(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as key:
                return {name: winreg.QueryValueEx(key, name)[0] for name in ("DisplayName", "DisplayVersion", "InstallLocation")}
        except FileNotFoundError:
            return None

    def shortcuts(self):
        return sorted(p.name for name in ("Desktop", "StartMenu") for p in (self.home / name).glob("*.lnk"))

    def start(self):
        """The installed program on a free port: no browser, workers, phone, internet or another program's folder."""
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        env = windows_env(SHOPEE_AUTO_ADB=self.home / "no-adb.exe", SHOPEE_AUTO_NO_UPDATE="1", SHOPEE_AUTO_API="https://127.0.0.1:9",
                          TRIPLE_TEMPLATE_CENTER="off", LOCALAPPDATA=self.home / "local", VDO_ENG_DATA_DIR=self.home / "local")
        program = subprocess.Popen([self.app / ".venv" / "Scripts" / "python.exe", "start.py", "--port", str(port), "--no-browser",
                                    "--ui-only"], cwd=self.app, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop, program)
        return program, f"http://127.0.0.1:{port}/"

    @staticmethod
    def stop(program):
        """The .venv's python.exe starts the real one, so the whole of this process tree is stopped."""
        if program.poll() is None:
            subprocess.run(["taskkill", "/PID", str(program.pid), "/T", "/F"], capture_output=True)
        program.communicate(timeout=30)

    def answer(self, program, url):
        for _ in range(120):
            try:
                with urllib.request.urlopen(url, timeout=5) as page:
                    return page.status, page.read().decode("utf-8")
            except OSError:
                if program.poll() is not None:
                    self.fail(program.stdout.read().decode("utf-8", "replace"))
                time.sleep(0.5)
        self.fail("the installed program did not answer")

    def test_install_open_upgrade_uninstall_and_install_again(self):
        # Arrange and act: a first installation.
        self.assertEqual(self.install(self.setup), 0, "see install.log")
        self.assertEqual(self.entry()["DisplayVersion"], self.version)
        self.assertEqual(len(self.shortcuts()), 4, self.shortcuts())
        self.assertFalse((self.app / "data").exists())

        # It opens and answers; nothing may replace or remove it meanwhile.
        program, url = self.start()
        status, page = self.answer(program, url)
        self.assertEqual(status, 200)
        for ref in re.findall(r'(?:href|src)="(assets/[^"?]+\.(?:js|css)[^"]*)"', page):
            self.assertEqual(self.answer(program, url + ref)[0], 200, ref)
        self.assertNotEqual(self.install(self.newer), 0)
        self.assertNotEqual(self.uninstall(), 0)
        self.assertEqual((self.app / "VERSION").read_text().strip(), self.version)
        self.assertEqual(self.answer(program, url)[0], 200)
        self.stop(program)

        # A folder with somebody's own files is refused, and nothing in it changes.
        for other in (self.home / "Work", self.home / "Work 2" / "Shopee Affiliate Auto"):      # our name is no proof
            (other / "python").mkdir(parents=True)
            (other / "python" / "mine.txt").write_text("x", encoding="utf-8")
            self.assertNotEqual(self.install(self.setup, f"/DIR={other}"), 0)
            self.assertEqual([p.name for p in other.rglob("*")], ["python", "mine.txt"])

        # A newer version over it, then the old one again.
        marker = self.app / "data" / "marker.txt"
        marker.write_text("งานของลูกค้า", encoding="utf-8")
        self.assertEqual(self.install(self.newer), 0)
        self.assertEqual((self.app / "VERSION").read_text().strip(), self.newer_version)
        self.assertEqual(self.entry()["DisplayVersion"], self.newer_version)
        self.assertTrue((self.app / "assets" / "new.css").is_file())
        self.assertNotEqual(self.install(self.setup), 0, "an older version must not go over a newer one")
        self.assertEqual((self.app / "VERSION").read_text().strip(), self.newer_version)

        # Uninstalled, data kept.
        self.assertEqual(self.uninstall(), 0)
        self.assertEqual([n for n in self.left() if not n.startswith("data/")], [])
        self.assertEqual(marker.read_text(encoding="utf-8"), "งานของลูกค้า")
        self.assertEqual((self.entry(), self.shortcuts()), (None, []))

        # Installed again with its own Python, on top of the kept data.
        self.assertEqual(self.install(self.newer, "/PRIVATEPYTHON=1"), 0)
        config = (self.app / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8")
        self.assertIn(str(self.app / "python"), config)
        self.assertEqual(marker.read_text(encoding="utf-8"), "งานของลูกค้า")
        program, url = self.start()
        self.assertEqual(self.answer(program, url)[0], 200)
        self.stop(program)

        # Uninstalled with the data. A link inside data is removed, not followed.
        outside = self.home / "outside" / "keep.txt"
        outside.parent.mkdir()
        outside.write_text("x", encoding="utf-8")
        subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(self.app / "data" / "link"), str(outside.parent)], check=True, capture_output=True)
        self.assertEqual(self.uninstall("/DELETEDATA=1"), 0)
        self.assertFalse(self.app.exists(), self.left())
        self.assertTrue(outside.is_file())
        self.assertEqual((self.entry(), self.shortcuts()), (None, []))
        self.assertEqual(windows_places(), self.before)


def updater_next(version):
    major, minor, patch_number = updater.version_tuple(version)
    return f"{major}.{minor}.{patch_number + 1}"


class RequirementsTests(unittest.TestCase):
    def test_every_package_the_program_imports_is_installed_by_requirements(self):
        names = {re.split(r"[<>=!~\[ ]", line.strip())[0].lower().replace("-", "_")
                 for line in (APP / "requirements.txt").read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.startswith("#")}
        local = {p.stem for p in APP.glob("*.py")} | {p.name for p in APP.iterdir() if p.is_dir()}
        # The shared chat kit loads its own files by path; "cloud" is a stub made by feedback_service.py and
        # "flow" belongs to MV Studio's job queue, which this program never runs.
        local |= {p.stem for p in (APP / "feedback_original").glob("*.py")} | {"cloud", "flow"}
        packages = {"PIL": "pillow"}        # import name -> name on PyPI
        shipped, _ = package.collect(APP)
        needed = set()
        for rel in shipped:
            if not rel.endswith(".py"):
                continue
            for node in ast.walk(ast.parse((APP / rel).read_text(encoding="utf-8-sig"))):
                if isinstance(node, ast.Import):
                    needed |= {a.name.split(".")[0] for a in node.names}
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    needed.add(node.module.split(".")[0])
        third_party = {packages.get(n, n) for n in needed if n not in sys.stdlib_module_names and n not in local}
        self.assertLessEqual(third_party, names, "add these to requirements.txt")
        allowed = release_checks.OUTSIDE - set(sys.stdlib_module_names) - {"cloud", "flow"}
        self.assertEqual({packages.get(n, n) for n in allowed}, names, "tools/release_checks.py, OUTSIDE")


class SignInPathTests(unittest.TestCase):
    def test_api_path_uses_this_programs_slug(self):
        self.assertEqual(desktop_auth.SLUG, "shopee-affiliate-auto")
        self.assertTrue(desktop_auth.API.endswith("/api/programs/shopee-affiliate-auto/auth"))

    def test_server_route_not_deployed_yet_says_not_open(self):
        """Express answers an unknown route with an HTML 404 page, not JSON."""
        with tempfile.TemporaryDirectory() as folder:
            account = desktop_auth.DesktopAccount(folder, 18025)
            page = httpx.Response(404, text="<!DOCTYPE html><pre>Cannot POST /api/programs/x/auth/login</pre>")
            with patch.object(desktop_auth.httpx, "post", return_value=page):
                with self.assertRaisesRegex(ValueError, "ยังไม่เปิด"):
                    account.remote("/login", {})

    def test_server_errors_are_shown_and_network_errors_explained(self):
        with tempfile.TemporaryDirectory() as folder:
            account = desktop_auth.DesktopAccount(folder, 18025)
            refused = httpx.Response(401, json={"error": "เข้าสู่ระบบ Shopee Affiliate Auto ใหม่อีกครั้ง"})
            with patch.object(desktop_auth.httpx, "post", return_value=refused):
                with self.assertRaisesRegex(ValueError, "ใหม่อีกครั้ง"):
                    account.remote("/refresh", token="offline-test")
            with patch.object(desktop_auth.httpx, "post", side_effect=httpx.ConnectError("offline")):
                with self.assertRaisesRegex(ValueError, "ติดต่อ Triple School ไม่สำเร็จ"):
                    account.remote("/refresh", token="offline-test")
            with patch.object(desktop_auth.httpx, "post", return_value=httpx.Response(502, text="Bad gateway")):
                with self.assertRaisesRegex(ValueError, "ติดต่อ Triple School ไม่สำเร็จ"):
                    account.remote("/refresh", token="offline-test")


class GoogleConfigTests(unittest.TestCase):
    CONFIG = {"schema_version": 1, "client_type": "google-desktop-public",
              "google_desktop_client_id": "123-abc.apps.googleusercontent.com",
              "google_desktop_client_secret": "public-desktop-secret"}

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name) / "shopee-affiliate-auto"
        self.app.mkdir()
        sibling = Path(temp.name) / "vdo-eng-post"
        sibling.mkdir()
        (sibling / "auth-config.local.json").write_text(json.dumps(self.CONFIG), encoding="utf-8")
        for name, value in (("GOOGLE_CONFIG", self.app / "auth-config.local.json"),
                            ("PACKAGED_CONFIG", self.app / "auth-config.json")):
            patcher = patch.object(desktop_google, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = patch.dict(os.environ, {"SHOPEE_AFFILIATE_AUTO_GOOGLE_DESKTOP_CLIENT_ID": "",
                                      "SHOPEE_AFFILIATE_AUTO_GOOGLE_DESKTOP_CLIENT_SECRET": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_sold_build_never_reads_another_programs_folder(self):
        self.assertEqual(desktop_google.google_client(), ("", ""))

    def test_development_checkout_shares_the_auto_motion_post_client(self):
        (self.app / "dev.py").write_text("", encoding="utf-8")
        self.assertEqual(desktop_google.google_client()[0], self.CONFIG["google_desktop_client_id"])

    def test_sold_build_reads_the_packaged_public_client(self):
        (self.app / "auth-config.json").write_text(json.dumps(self.CONFIG), encoding="utf-8")
        self.assertEqual(desktop_google.google_client()[1], "public-desktop-secret")


if __name__ == "__main__":
    unittest.main()
