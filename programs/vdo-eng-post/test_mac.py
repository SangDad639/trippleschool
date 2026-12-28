"""The Mac side of the app, checked on any machine: macOS's own programs are faked, our code is real."""
import asyncio
import hashlib
import io
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, MagicMock, patch

import browser
import desktop_auth
import desktop_google
import engine
import launch
import launch_guard
import mac_env
import operations
import outside_job
import providers
import start
from triple_publish_runtime import config as publishing

MAC_DATA = Path.home() / "Library" / "Application Support" / "TripleSchool" / "VdoEngPost"
GOOGLE = desktop_google.GOOGLE_AUTH_URL + "?state=x"
IOREG = '''+-o J314sAP  <class IOPlatformExpertDevice, id 0x100000234>
    {
      "IOPlatformSerialNumber" = "C02XXXXXXX"
      "IOPlatformUUID" = "11111111-2222-3333-4444-555555555555"
    }'''


def on_mac():
    return patch.object(sys, "platform", "darwin")


class DataFolder(TestCase):
    def folders(self):
        return {engine.data_root(), launch.data_root(), launch_guard.data_root(), publishing.profile_data_dir().parent}

    def test_every_part_uses_the_same_folder(self):
        with patch.dict(os.environ):
            os.environ.pop("VDO_ENG_DATA_DIR", None)
            with on_mac():
                self.assertEqual(self.folders(), {MAC_DATA})
            if os.name == "nt":
                self.assertEqual(self.folders(),
                                 {Path(os.environ["LOCALAPPDATA"]) / "TripleSchool" / "VdoEngPost"})

    def test_a_chosen_folder_wins_on_a_mac_too(self):
        with patch.dict(os.environ, VDO_ENG_DATA_DIR="chosen"), on_mac():
            self.assertEqual(self.folders(), {Path("chosen")})


class ToolFolders(TestCase):
    """Opened from the Finder, an AI or at login, the app gets a PATH without Homebrew or the Codex app."""

    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.brew = self.home / "homebrew"
        self.codex = self.home / "Applications" / "Codex.app" / "Contents" / "Resources"
        for folder in (self.brew, self.codex):
            folder.mkdir(parents=True)
        self.enterContext(patch.object(mac_env, "TOOLS", self.home / "tools"))
        self.enterContext(patch.object(mac_env, "USUAL_FOLDERS", (self.brew, self.home / "missing")))
        self.enterContext(patch.object(mac_env, "APP_FOLDERS", (self.home / "Applications",)))

    def path_after(self, before):
        env = {"PATH": os.pathsep.join(before)}
        mac_env.extend_path(env)
        return env["PATH"].split(os.pathsep)

    def test_our_ffmpeg_first_then_the_customers_own_order_then_what_is_missing(self):
        (self.codex / "codex").write_text("")
        ours = str(self.home / "tools" / "bin")
        self.assertEqual(self.path_after(["/usr/bin", "/bin"]),
                         [ours, "/usr/bin", "/bin", str(self.brew), str(self.codex)])

    def test_nothing_is_added_twice_and_an_app_without_codex_is_left_out(self):
        once = self.path_after([str(self.brew), "/usr/bin"])
        self.assertEqual(once, [str(self.home / "tools" / "bin"), str(self.brew), "/usr/bin"])
        self.assertEqual(self.path_after(once), once)


class OpenFiles(TestCase):
    """macOS starts a program with room for 256 open files, and this one stays open for days."""

    def after(self, soft, hard):
        limits = SimpleNamespace(RLIMIT_NOFILE=8, getrlimit=lambda _: (soft, hard), setrlimit=MagicMock())
        with patch.dict(sys.modules, resource=limits):
            mac_env.allow_more_files()
        return limits.setrlimit.call_args and limits.setrlimit.call_args.args[1]

    def test_the_limit_is_raised_never_lowered_and_never_past_the_hard_one(self):
        unlimited = 2 ** 63 - 1
        self.assertEqual(self.after(256, unlimited), (4096, unlimited))
        self.assertEqual(self.after(256, 1024), (1024, 1024))
        self.assertIsNone(self.after(10240, unlimited))


class ThisMac(TestCase):
    def setUp(self):
        self.enterContext(patch.object(engine, "ROOT", Path(self.enterContext(TemporaryDirectory()))))
        self.enterContext(patch.object(engine, "GUIDE_SOURCE", None))

    def test_device_comes_from_the_macs_own_id_and_stays_the_same(self):
        with on_mac(), patch.object(mac_env.subprocess, "run", return_value=SimpleNamespace(stdout=IOREG)) as run:
            first = desktop_auth.device()
            self.assertEqual(desktop_auth.device(), first)
        self.assertRegex(first, "^[a-f0-9]{64}$")
        self.assertNotIn("11111111", (desktop_auth.directory() / "device.json").read_text())
        run.assert_called_once()
        self.assertTrue(run.call_args.args[0][0].endswith("ioreg"))

    def test_an_unreadable_id_gets_a_random_one_that_is_kept(self):
        with on_mac(), patch.object(mac_env.subprocess, "run", side_effect=OSError("no ioreg")):
            self.assertEqual(desktop_auth.device(), desktop_auth.device())


class Opening(TestCase):
    """The app itself runs hidden Chromes, so `open` alone could hand a page to one of those."""
    COMMAND = ["/usr/bin/open", "-n", "-b", "com.google.Chrome", "--args"]

    def chrome(self, code=0, **options):
        return patch.object(mac_env.subprocess, "run", return_value=SimpleNamespace(returncode=code), **options)

    def test_google_login_opens_in_the_customers_own_chrome(self):
        with on_mac(), self.chrome() as run:
            desktop_google.open_chrome(GOOGLE)
        self.assertEqual(run.call_args.args[0], [*self.COMMAND, GOOGLE])
        self.assertFalse(run.call_args.kwargs.get("shell"))

    def test_only_a_google_login_address_is_opened(self):
        with on_mac(), self.chrome() as run:
            for url in ("https://example.com/", "file:///etc/passwd", "--load-extension=x",
                        desktop_google.GOOGLE_AUTH_URL + ".evil.example/?x"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    desktop_google.open_chrome(url)
        run.assert_not_called()

    def test_a_mac_without_chrome_says_so(self):
        for broken in (self.chrome(1), self.chrome(side_effect=OSError("no open"))):
            with on_mac(), broken, self.assertRaisesRegex(ValueError, "Chrome"):
                desktop_google.open_chrome(GOOGLE)

    def test_the_apps_page_opens_in_chrome_and_elsewhere_only_without_it(self):
        with on_mac(), patch.object(launch_guard.webbrowser, "open") as browser:
            with self.chrome() as run:
                launch_guard.open_page(launch_guard.URL)
            self.assertEqual(run.call_args.args[0], [*self.COMMAND, launch_guard.URL])
            browser.assert_not_called()
            with self.chrome(1):
                launch_guard.open_page(launch_guard.URL)
            browser.assert_called_once_with(launch_guard.URL)

    def test_a_pc_keeps_its_usual_browser(self):
        with patch.object(sys, "platform", "win32"), patch.object(launch_guard.webbrowser, "open") as browser, \
                self.chrome() as run:
            launch_guard.open_page(launch_guard.URL)
        browser.assert_called_once_with(launch_guard.URL)
        run.assert_not_called()

    def test_the_results_folder_opens_in_the_finder(self):
        folder = Path("results")
        with on_mac(), patch.object(operations.subprocess, "run") as run:
            operations.open_folder(folder)
        self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "results"])

    def test_results_go_to_movies_which_macos_does_not_guard(self):
        with patch.dict(os.environ), on_mac():
            os.environ.pop("VDO_ENG_DATA_DIR", None)
            self.assertEqual(operations.results_folder().parent, Path.home() / "Movies")
        with patch.dict(os.environ), patch.object(sys, "platform", "win32"):
            os.environ.pop("VDO_ENG_DATA_DIR", None)
            self.assertEqual(operations.results_folder().parent, Path.home() / "Desktop")


class FacebookProfile(TestCase):
    """Signing in goes through Playwright, posting opens the same Chrome profile without it. Playwright normally
    locks a Mac's cookies with a made-up key: the next Chrome could not read them and would be signed out."""

    def flags(self, platform):
        started = MagicMock()
        with patch.object(sys, "platform", platform), patch.object(browser, "sync_playwright", return_value=started), \
                patch.object(browser, "facebook_browser", return_value="chrome"), TemporaryDirectory() as folder:
            with browser.channel(Path(folder)):
                pass
        launch = started.__enter__.return_value.chromium.launch_persistent_context
        return launch.call_args.kwargs.get("ignore_default_args")

    def test_a_mac_locks_the_sign_in_with_the_real_keychain(self):
        self.assertEqual(self.flags("darwin"), ["--use-mock-keychain"])

    def test_a_pc_starts_chrome_as_before(self):
        self.assertIsNone(self.flags("win32"))

    def test_playwright_still_has_the_flag_under_that_name(self):
        import playwright
        core = Path(playwright.__file__).parent / "driver" / "package" / "lib"
        self.assertTrue(any("--use-mock-keychain" in p.read_text("utf-8", "ignore") for p in core.rglob("*.js")))


class ReferenceLink(TestCase):
    def test_the_downloader_still_starts_after_the_folder_was_moved(self):
        """The yt-dlp script that pip makes names the folder it was made in."""
        run = AsyncMock()
        with on_mac(), patch.object(providers, "reference_command", run), self.assertRaises(ValueError):
            asyncio.run(providers.analyze("key", "https://www.tiktok.com/@a/video/1", None))
        self.assertEqual(run.call_args.args[:4], (sys.executable, "-m", "yt_dlp", "--ignore-config"))


class OnItsOwn(TestCase):
    def test_the_server_gets_its_own_session_and_no_windows_options(self):
        with on_mac(), patch.object(outside_job.subprocess, "Popen") as popen, \
                patch.object(outside_job, "_start_by_wmi", side_effect=AssertionError("Windows only")):
            popen.return_value.pid = 77
            self.assertEqual(outside_job.start(["python", "start.py"], cwd="."), 77)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertNotIn("creationflags", popen.call_args.kwargs)


class Sandbox(TestCase):
    """Codex runs an AI's commands in a macOS sandbox without internet, Keychain or our data folder."""

    def test_the_ai_is_told_to_ask_and_nothing_is_started_or_updated(self):
        with on_mac(), patch.dict(os.environ, CODEX_SANDBOX="seatbelt"), patch.object(launch, "update") as update, \
                patch.object(launch_guard, "main") as run, patch("builtins.print") as said:
            self.assertEqual(launch.main(), mac_env.SANDBOX_EXIT)
        update.assert_not_called()
        run.assert_not_called()
        self.assertIn("sandbox", " ".join(str(a) for call in said.call_args_list for a in call.args))

    def test_windows_and_a_plain_terminal_go_on(self):
        for platform, extra in (("win32", {"CODEX_SANDBOX": "seatbelt"}), ("darwin", {})):
            with self.subTest(platform=platform), patch.dict(os.environ, extra), \
                    patch.object(sys, "platform", platform), patch.object(launch, "update") as update, \
                    patch.object(launch, "fix_shortcuts"), patch.object(launch_guard, "main", return_value=0) as run:
                if platform == "darwin":
                    os.environ.pop("CODEX_SANDBOX", None)
                self.assertEqual(launch.main(), 0)
                update.assert_called_once()
                run.assert_called_once()


class Update(TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, VDO_ENG_DATA_DIR=str(self.dir)))
        account = self.dir / "desktop-account"
        account.mkdir()
        (account / "account.json").write_text(json.dumps({"email": "a@b.c", "token": "sealed"}))
        (account / "device.json").write_text(json.dumps({"id": "d" * 64}))

    def test_the_saved_login_is_opened_the_macs_way(self):
        opened = SimpleNamespace(decrypt=lambda value: f"opened {value}")
        with on_mac(), patch.object(launch, "beside", return_value=opened) as loaded:
            self.assertEqual(launch.account(), ("opened sealed", "d" * 64))
        loaded.assert_called_once_with("mac_secrets")

    def test_a_locked_keychain_is_an_update_error_not_a_crash(self):
        def locked(value):
            raise ValueError("locked")
        with on_mac(), patch.object(launch, "beside", return_value=SimpleNamespace(decrypt=locked)):
            with self.assertRaisesRegex(launch.UpdateError, "locked"):
                launch.account()

    def test_a_mac_only_takes_packages_that_need_no_compiling(self):
        for platform, wanted in (("darwin", True), ("win32", False)):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform), \
                    patch.object(launch.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
                launch.install_requirements(self.dir / "requirements.txt")
            command = run.call_args.args[0]
            self.assertEqual("--only-binary=:all:" in command, wanted)
            self.assertEqual(command[-2:], ["-r", str(self.dir / "requirements.txt")])

    def test_a_restart_for_an_update_leaves_a_trace_on_a_mac(self):
        """Nobody sees that process: without this, an app that does not come back says nothing."""
        for platform, log in (("darwin", self.dir / "build" / "update.log"), ("win32", None)):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform), \
                    patch.object(start.api, "HERE", self.dir), patch.object(start.app.state, "update_latest", "9.9.9", create=True), \
                    patch.object(start, "busy", return_value=False), patch.object(outside_job, "start") as started:
                asyncio.run(start.update_restart())
            self.assertEqual(started.call_args.kwargs.get("log"), log)
        self.assertTrue((self.dir / "build").is_dir())

    def test_helpers_are_not_kept_so_the_new_release_loads_its_own(self):
        before = sys.modules.pop("mac_env", None)
        try:
            helper = launch.beside("mac_env")
            self.assertEqual(helper.DATA_ROOT, mac_env.DATA_ROOT)
            self.assertNotIn("mac_env", sys.modules)
        finally:
            if before is not None:
                sys.modules["mac_env"] = before

    def release(self, version="9.9.9", *more):
        import zipfile
        path = self.dir / "r.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name in ("VERSION", "start.py", "launch.py", "requirements.txt", launch.CMD, "VDO ENG Post.command",
                         "install.command", *more):
                z.writestr(launch.PREFIX + name, version if name == "VERSION" else f"new {name}")
        return path

    def test_a_release_made_without_the_mac_files_is_not_installed_and_fetched_only_once(self):
        """Installed, it would leave a Mac with a program for Windows, which cannot even update itself again."""
        app = self.dir / "app"
        app.mkdir()
        (app / "VERSION").write_text("0.3.11\n")
        fetched = []

        def answer(request, timeout):
            if isinstance(request, str):
                fetched.append(request)
                return io.BytesIO(archive)
            return io.BytesIO(json.dumps({"latest": version, "url": f"https://s3.example/{version}.zip",
                                          "sha256": hashlib.sha256(archive).hexdigest()}).encode())
        self.enterContext(on_mac())
        self.enterContext(patch.object(launch, "HERE", app))
        self.enterContext(patch.object(launch, "running", return_value=False))
        self.enterContext(patch.object(launch, "account", return_value=("t", "d")))
        self.enterContext(patch.object(launch.urllib.request, "urlopen", side_effect=answer))
        pip = self.enterContext(patch.object(launch, "install_requirements"))
        self.enterContext(patch.object(Path, "chmod"))

        version, archive = "9.9.9", self.release().read_bytes()
        self.assertEqual(start.find_update(), "9.9.9")
        with self.assertRaisesRegex(launch.UpdateError, "9.9.9"):
            launch.update()
        self.assertEqual([p.name for p in app.iterdir() if p.is_file()], ["VERSION"])
        self.assertEqual((app / "VERSION").read_text(), "0.3.11\n")
        pip.assert_not_called()
        self.assertIsNone(launch.update())
        self.assertIsNone(start.find_update())  # the page stops offering it too
        self.assertEqual(len(fetched), 1)

        archive = self.release("9.9.9", "mac_setup.py").read_bytes()  # published again, now with them
        self.assertEqual(launch.update(), "9.9.9")
        self.assertEqual((app / "VERSION").read_text(), "9.9.9")

    def test_the_macs_opener_can_update_and_open_in_two_steps(self):
        for options, updates, opens in ((["--update"], 1, 0), (["--open", "--no-update"], 0, 1), (["--open"], 1, 1)):
            with self.subTest(options), patch.object(sys, "argv", ["launch.py", *options]), \
                    patch.dict(os.environ), patch.object(launch, "fix_shortcuts"), \
                    patch.object(launch, "update", side_effect=launch.UpdateError("offline")) as update, \
                    patch.object(launch_guard, "main", return_value=0) as guard:
                self.assertEqual(launch.main(), 0)
            self.assertEqual((update.call_count, guard.call_count), (updates, opens))

    def test_scripts_stay_runnable_after_an_update(self):
        marked = []
        with on_mac(), patch.object(Path, "chmod", autospec=True, side_effect=lambda p, mode: marked.append((p.name, mode))):
            launch.stage(self.release(), self.dir / "staging", "9.9.9")
        self.assertEqual(sorted(marked), [("VDO ENG Post.command", 0o755), ("install.command", 0o755)])

    def test_the_windows_opener_is_not_left_waiting_on_a_mac(self):
        launch.stage(self.release(), self.dir / "staging", "9.9.9")
        with on_mac():
            launch.swap(self.dir / "staging", self.dir / "app")
        self.assertEqual((self.dir / "app" / launch.CMD).read_text(), f"new {launch.CMD}")
        self.assertFalse((self.dir / "app" / (launch.CMD + ".next")).exists())

    def test_a_mac_asks_for_the_same_release_as_windows(self):
        seen = {}

        def answer(request, timeout):
            seen.update(request.headers)
            raise launch.urllib.error.HTTPError(launch.API, 403, "x", {}, None)
        with on_mac(), patch.object(launch.urllib.request, "urlopen", side_effect=answer):
            self.assertIsNone(launch.check("t", "d", "0.3.11"))
        self.assertEqual(seen["X-app-platform"], "win-x64")
