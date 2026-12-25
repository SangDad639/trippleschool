"""Installer, launcher, packages and the Triple School sign-in path. Local only: nothing is downloaded,
no package is installed and no Python environment is created."""
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import httpx

import desktop_auth
import desktop_google
from tools import package

APP = Path(__file__).resolve().parent
INSTALL = APP / "install.ps1"
LAUNCHER = APP / package.LAUNCHER
POWERSHELL = shutil.which("powershell.exe")


def run_ps(script, cwd, env=None):
    """Dot-source install.ps1 (defines its functions only) and run ``script``. -> (exit code, output)."""
    out = Path(cwd) / "result.txt"
    command = (f"$ErrorActionPreference='Stop'; . '{INSTALL}'; "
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
        self.assertIsNone(re.search(r"\b(rd|rmdir|del|erase)\b", text))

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


class RequirementsTests(unittest.TestCase):
    def test_every_package_the_program_imports_is_installed_by_requirements(self):
        names = {re.split(r"[<>=!~\[ ]", line.strip())[0].lower().replace("-", "_")
                 for line in (APP / "requirements.txt").read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.startswith("#")}
        local = {p.stem for p in APP.glob("*.py")} | {p.name for p in APP.iterdir() if p.is_dir()}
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
        third_party = {n for n in needed if n not in sys.stdlib_module_names and n not in local}
        self.assertLessEqual(third_party, names, "add these to requirements.txt")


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
