"""The sold folder and zip: only program files, no developer data, secrets or profiles. Local only."""
import ast
import contextlib
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

import capabilities
import incidents
import publish
from tools import adb_bundle
from tools import ime_bundle
from tools import package
from tools import release_checks
from tools import setup_exe
import updater

APP = Path(__file__).resolve().parent
NO_GOOGLE = ("", "")
GOOGLE = ("123-abc.apps.googleusercontent.com", "public-desktop-secret")
TOKEN = "ghp_" + "A1b2C3d4E5" * 4


def tree(root, files):
    for rel, text in files.items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def program(root, **extra):
    """A small program folder with everything a sold build needs, plus development clutter."""
    files = {name: "# program\n" for name in package.REQUIRED}
    files.update({"VERSION": "9.9.9\n", "assets/app.css": "body{}", "features/__init__.py": ""})
    client = "# shared client\n"
    files.update({
        "AGENTS.md": "# กฎผู้พัฒนา\n\n" + package.AGENT_GUIDE + "\n\nรันคำสั่งนี้\n",
        "assets/feedback-source.json": json.dumps({"files": {"feedback_service.py": sha(files["feedback_service.py"])}}),
        "template_catalog/client.py": client,
        "template_catalog/SOURCE.json": json.dumps({"files": {"client.py": sha(client)}}),
        "meta_clip10/video.py": client,
        "meta_clip10/SOURCE.json": json.dumps({"files": {"video.py": sha(client)}}),
    })
    files.update({
        "dev.py": "", "simulate.py": "", "test_engine.py": "", "tests/test_x.py": "",
        "design/index.html": "", "AGENTS-BRIEF.md": "", "PLAN.md": "", "README.md": "", "publish.py": "",
        "publish.local.env": "S3_SECRET_KEY=" + TOKEN, ".gitattributes": "", "bin/ime/tb-ime.apk": "theirs",
        "auth-config.local.json": "{}", "codex.local.txt": "", "app.local.js": "",
        "__pycache__/start.cpython-313.pyc": "", ".venv/Scripts/python.exe": "",
        "profiles/Default/Cookies": "", "bin/adb/adb.exe": "not the pinned build",
        # Never read: a secret here must not fail the build, and must not ship.
        "dev-data/accounts.json": TOKEN, ".test-data/screens/x.txt": TOKEN, "data/state.sqlite": TOKEN,
    })
    files.update(extra)
    tree(root, files)
    return Path(root)


def evidence(keys=capabilities.KEYS):
    """What release-evidence.json looks like once a person has seen these work for real."""
    return json.dumps({k: {"at": "2026-12-01T10:00:00+07:00", "version": "9.9.9", "what": "ทดสอบกับบริการจริงแล้วได้ผล"} for k in keys})


@contextlib.contextmanager
def pinned_tools(app):
    """bin/ as if every part were there and matched its pin."""
    names = [f"adb/{n}" for n in [*adb_bundle.pinned_files(), adb_bundle.STAMP, adb_bundle.NOTICE]]
    names += [f"ffmpeg/{n}" for n in package.ffmpeg_bundle.names()] + [f"ime/{ime_bundle.NAME}"]
    tree(app, {f"bin/{n}": "pinned" for n in names})
    with patch.object(adb_bundle, "installed", return_value=True), patch.object(adb_bundle, "has_notice", return_value=True), \
            patch.object(package.ffmpeg_bundle, "installed", return_value=True), \
            patch.object(ime_bundle, "installed", return_value=True):
        yield


class SyntheticBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = program(Path(temp.name) / "app")
        self.out = Path(temp.name) / "out"
        google = patch.object(package.desktop_google, "google_client", return_value=NO_GOOGLE)
        google.start()
        self.addCleanup(google.stop)

    def shipped(self, folder):
        return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}

    def test_only_program_files_ship(self):
        result = package.build(self.app, self.out)
        names = self.shipped(result["folder"])
        self.assertEqual(names, set(package.REQUIRED) | {"assets/app.css", "features/__init__.py",
                                                         "template_catalog/client.py", "meta_clip10/video.py", package.STAMP, package.GUIDE})
        stamp = json.loads((result["folder"] / package.STAMP).read_text(encoding="utf-8"))
        self.assertEqual((stamp["edition"], stamp["version"], stamp["adb"]), ("sold", "9.9.9", False))
        self.assertFalse(incidents.development_checkout(result["folder"]))
        with zipfile.ZipFile(result["zip"]) as archive:
            members = archive.namelist()
        self.assertEqual(result["zip"].name, "shopee-affiliate-auto-9.9.9.zip")
        self.assertEqual({m.split("/", 1)[1] for m in members}, names)
        self.assertTrue(all(m.startswith("shopee-affiliate-auto/") for m in members))
        self.assertFalse(any(m.split("/")[1] == "data" for m in members), "an upgrade must not overwrite data")

    def test_a_secret_stops_the_build_and_keeps_the_last_good_one(self):
        good = package.build(self.app, self.out)
        tree(self.app, {"assets/config.js": f'const key = "{TOKEN}";'})
        with self.assertRaises(package.PackageError) as caught:
            package.build(self.app, self.out)
        self.assertIn("assets/config.js", caught.exception.problems[0])
        self.assertTrue((good["folder"] / "start.py").is_file())
        self.assertFalse((self.out / ".shopee-affiliate-auto.partial").exists())

    def test_developer_paths_tokens_and_profile_files_stop_the_build(self):
        cases = {
            "notes.md": "เปิดจาก " + str(Path.home()) + "\\Desktop",
            "setup.json": json.dumps({"client_secret": "x" * 24}),
            "auth.py": "TOKEN = 'eyJhbGciOiJIUzI1NiJ9.eyJ1c2VySWQiOjQyfQ.c2lnbmF0dXJlLXZhbHVl'",
            "owner.txt": "ติดต่อ somebody@gmail.com",
            "assets/Login Data": "",
            "state.sqlite": "",
        }
        for rel, text in cases.items():
            with self.subTest(rel), tempfile.TemporaryDirectory() as folder:
                app = program(Path(folder) / "app", **{rel: text})
                with self.assertRaises(package.PackageError) as caught:
                    package.build(app, Path(folder) / "out")
                self.assertTrue(any(p.startswith(rel) for p in caught.exception.problems), caught.exception.problems)

    def test_the_release_files_say_what_the_updater_and_publish_need(self):
        result = package.build(self.app, self.out, now=0)
        digest = hashlib.sha256(result["zip"].read_bytes()).hexdigest()
        manifest = json.loads(result["manifest"].read_text(encoding="utf-8"))
        self.assertEqual((manifest["latest"], manifest["sha256"], manifest["size"], manifest["platform"]),
                         ("9.9.9", digest, result["zip"].stat().st_size, "win-x64"))
        self.assertEqual(manifest["key"], f"shopee-affiliate-auto/9.9.9/{digest}/shopee-affiliate-auto-9.9.9.zip")
        self.assertEqual(manifest["published_at"], "1970-01-01T00:00:00+00:00")
        line = (self.out / "shopee-affiliate-auto-9.9.9.zip.sha256").read_text(encoding="ascii")
        self.assertEqual(line.split(), [digest, "shopee-affiliate-auto-9.9.9.zip"])
        with patch.object(publish, "OUT", self.out), patch.object(publish, "ROOT", self.app):
            version, uploads = publish.plan()
            self.assertEqual((version, [key for _, key, _ in uploads]),
                             ("9.9.9", [manifest["key"], "shopee-affiliate-auto/staging/manifest.json"]))
            result["zip"].write_bytes(b"changed after the build")
            with self.assertRaisesRegex(SystemExit, "Stale"):
                publish.plan()

    def test_the_updater_takes_every_file_of_the_zip(self):
        result = package.build(self.app, self.out)
        staging = self.out / "staging"
        updater.stage(result["zip"], staging, "9.9.9")
        self.assertEqual(self.shipped(staging), self.shipped(result["folder"]))

    def test_a_shared_file_that_changed_stops_the_build(self):
        for rel in ("feedback_service.py", "template_catalog/client.py"):
            with self.subTest(rel):
                before = (self.app / rel).read_bytes()
                (self.app / rel).write_bytes(before + b"# edited here\n")
                with self.assertRaisesRegex(package.PackageError, re.escape(rel) + ".*ชุดกลาง"):
                    package.build(self.app, self.out)
                (self.app / rel).write_bytes(before)
        (self.app / "template_catalog/client.py").unlink()
        with self.assertRaisesRegex(package.PackageError, "template_catalog/client.py"):
            package.build(self.app, self.out)
        tree(self.app, {"template_catalog/SOURCE.json": "[]"})
        with self.assertRaisesRegex(package.PackageError, "อ่านรายการไฟล์ชุดกลางไม่ได้"):
            package.build(self.app, self.out)

    def test_a_version_the_updater_cannot_compare_stops_the_build(self):
        tree(self.app, {"VERSION": "9.9-beta"})
        with self.assertRaisesRegex(package.PackageError, "x.y.z"):
            package.build(self.app, self.out)

    def test_only_the_message_guide_of_agents_md_ships(self):
        text = (package.build(self.app, self.out)["folder"] / "AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# รับข้อความแจ้งปัญหา"), text)
        self.assertNotIn("กฎผู้พัฒนา", text)

    def test_the_customers_ai_is_told_how_to_open_the_page_in_its_own_window(self):
        guide = package.agent_guide()
        for needed in (package.LAUNCHER, "--no-browser", "start.py --link"):
            self.assertIn(needed, guide)

    def test_missing_program_file_stops_the_build(self):
        (self.app / "install.ps1").unlink()
        with self.assertRaisesRegex(package.PackageError, "install.ps1"):
            package.build(self.app, self.out)

    def test_adb_ships_only_when_it_matches_the_pin(self):
        self.assertNotIn("bin/adb/adb.exe", self.shipped(package.build(self.app, self.out)["folder"]))
        tree(self.app, {f"bin/adb/{n}": "pinned" for n in [*adb_bundle.pinned_files(), adb_bundle.STAMP]})
        with patch.object(package.adb_bundle, "installed", return_value=True):
            result = package.build(self.app, self.out)
        self.assertTrue(result["adb"])
        self.assertTrue({"bin/adb/adb.exe", "bin/adb/AdbWinApi.dll", "bin/adb/bundle.json"} <= self.shipped(result["folder"]))

    def test_google_sign_in_ships_the_public_client_only(self):
        with patch.object(package.desktop_google, "google_client", return_value=GOOGLE):
            result = package.build(self.app, self.out)
        config = json.loads((result["folder"] / "auth-config.json").read_text(encoding="utf-8"))
        self.assertEqual(set(config), {"schema_version", "client_type", "google_desktop_client_id",
                                       "google_desktop_client_secret"})
        self.assertTrue(result["googleLogin"])

    def test_output_never_lands_inside_the_program_files(self):
        for out in (self.app, self.app.parent, self.app / "assets", self.app / "data"):
            with self.assertRaises(package.PackageError):
                package.build(self.app, out)
        self.assertTrue(package.build(self.app, self.app / "dist")["zip"].is_file())

    def test_a_crashed_build_does_not_block_the_next_one(self):
        tree(self.out, {".shopee-affiliate-auto.partial/start.py": "half written"})
        self.assertTrue(package.build(self.app, self.out)["zip"].is_file())
        self.assertFalse((self.out / ".shopee-affiliate-auto.partial").exists())

    def test_nested_folders_named_like_top_level_ones_still_ship(self):
        tree(self.app, {"phones/data/models.json": "{}"})
        self.assertIn("phones/data/models.json", self.shipped(package.build(self.app, self.out)["folder"]))

    def test_a_folder_it_did_not_make_is_not_deleted(self):
        tree(self.out, {"shopee-affiliate-auto/keep.txt": "person's file"})
        with self.assertRaises(package.PackageError):
            package.build(self.app, self.out)
        self.assertTrue((self.out / "shopee-affiliate-auto" / "keep.txt").is_file())


    def test_a_build_is_a_test_build_unless_final_is_asked_for(self):
        stamp = json.loads((package.build(self.app, self.out, now=0)["folder"] / package.STAMP).read_text(encoding="utf-8"))
        self.assertEqual((stamp["edition"], stamp["channel"], stamp["version"]), ("sold", "rc", "9.9.9"))
        self.assertEqual(datetime.fromisoformat(stamp["builtAt"]).timestamp(), 0)
        self.assertEqual(capabilities.channel(self.out / package.NAME), "rc")
        self.assertIn("start.py", stamp["files"])

    def test_final_is_refused_while_anything_is_unproven(self):
        tree(self.app, {"release-evidence.json": evidence(capabilities.KEYS[1:])})
        with pinned_tools(self.app), self.assertRaises(package.PackageError) as caught:
            package.build(self.app, self.out, channel="final")
        self.assertEqual(len(caught.exception.problems), 1)
        self.assertTrue(caught.exception.problems[0].startswith(capabilities.KEYS[0]))
        self.assertFalse(self.out.exists())

    def test_final_is_refused_when_nothing_can_say_what_is_proven(self):
        with patch.object(package, "capabilities", SimpleNamespace()):
            with self.assertRaisesRegex(package.PackageError, r"unproven_for_release\(\)"):
                package.build(self.app, self.out, channel="final")

    def test_final_is_refused_without_every_tool(self):
        tree(self.app, {"release-evidence.json": evidence()})
        with self.assertRaises(package.PackageError) as caught:
            package.build(self.app, self.out, channel="final")
        for part in ("adb", "ffmpeg", "typingHelper"):
            self.assertTrue(any(part in p for p in caught.exception.problems), part)

    def test_final_ships_the_evidence_and_has_everything_on(self):
        tree(self.app, {"release-evidence.json": evidence()})
        with pinned_tools(self.app):
            result = package.build(self.app, self.out, channel="final")
        self.assertIn("release-evidence.json", self.shipped(result["folder"]))
        self.assertEqual(capabilities.channel(result["folder"]), "final")
        self.assertTrue(all(c["on"] for c in capabilities.production(result["folder"]).values()))

    def test_an_unknown_channel_is_refused(self):
        with self.assertRaisesRegex(package.PackageError, "beta"):
            package.build(self.app, self.out, channel="beta")

    def test_every_tool_ships_with_its_licence_texts(self):
        with pinned_tools(self.app):
            result = package.build(self.app, self.out, require_tools=True)
        self.assertLessEqual({"bin/ime/tb-ime.apk", "bin/ffmpeg/ffmpeg.exe", "bin/ffmpeg/ffprobe.exe", "bin/adb/NOTICE.txt",
                              "bin/ffmpeg/LICENSE.LGPLv3.txt", "bin/ffmpeg/COPYING.GPLv3.txt", "bin/ffmpeg/SOURCE.txt"},
                             self.shipped(result["folder"]))

    def test_a_missing_or_changed_typing_helper_stops_the_build_command(self):
        helper = self.app / "bin" / "ime" / ime_bundle.NAME
        helper.unlink()
        with patch.object(adb_bundle, "installed", return_value=True), patch.object(adb_bundle, "has_notice", return_value=True), \
                patch.object(package.ffmpeg_bundle, "installed", return_value=True), contextlib.redirect_stdout(io.StringIO()):
            with patch.object(ime_bundle, "find", return_value=None):
                with self.assertRaisesRegex(package.PackageError, "Triple-Bot/app/ime/dist/tb-ime.apk"):
                    package.restore_tools(self.app)
            wrong = self.app / "wrong.apk"
            wrong.write_bytes(b"another build")
            with patch.object(ime_bundle, "find", return_value=wrong):
                with self.assertRaisesRegex(package.PackageError, "APK_SHA256"):
                    package.restore_tools(self.app)
        self.assertFalse(helper.exists())

    def test_a_file_the_program_needs_but_the_package_leaves_out_stops_the_build(self):
        cases = {"steps/core.py": ("import dev\n", "dev.py"),
                 "steps/more.py": ("from tools import maker\n", "tools/maker.py"),
                 "steps/gone.py": ("import never_written\n", "never_written"),
                 "steps/near.py": ("from .lost import run\n", "steps.lost"),
                 "assets/page.html": ('<img src="assets/gone.svg">', "assets/gone.svg")}
        for rel, (text, missing) in cases.items():
            with self.subTest(rel), tempfile.TemporaryDirectory() as folder:
                app = program(Path(folder) / "app", **{"tools/maker.py": "", rel: text})
                with self.assertRaisesRegex(package.PackageError, re.escape(missing)):
                    package.build(app, Path(folder) / "out")

    def test_only_the_pinned_screen_reader_can_ship_as_a_jar(self):
        reader = "phones/tb-type.jar"
        files = {"phones/screen_reader.py": APP / "phones/screen_reader.py"}
        self.assertIn(reader, package.kind_problems(files)[0])
        files[reader] = self.app / "VERSION"
        self.assertIn("SHA-256", package.kind_problems(files)[0])
        files[reader] = APP / reader
        self.assertEqual(package.kind_problems(files), [])
        files["other.jar"] = APP / reader
        self.assertIn("other.jar", package.kind_problems(files)[0])

    def test_a_capture_or_dump_left_in_the_folder_stops_the_build(self):
        for rel, text in (("capture.har", "{}"), ("steps/out.jsonl", "{}"), ("notes", "x")):
            with self.subTest(rel), tempfile.TemporaryDirectory() as folder:
                with self.assertRaisesRegex(package.PackageError, re.escape(rel)):
                    package.build(program(Path(folder) / "app", **{rel: text}), Path(folder) / "out")

    def test_a_secret_in_a_utf16_file_is_found(self):
        (self.app / "said.txt").write_text(TOKEN, encoding="utf-16")
        with self.assertRaisesRegex(package.PackageError, "said.txt.*GitHub token"):
            package.build(self.app, self.out)

    def test_final_is_made_from_committed_files_only(self):
        files, _ = package.collect(self.app)
        self.assertEqual(package.uncommitted(files, self.app), [])      # a folder outside git has nothing to compare
        (self.app / ".git").mkdir()
        answers = {"status": f"?? sub/app.js\0 M sub/start.py\0 M sub/{package.LAUNCHER}\0?? sub/dev.py\0 M other/index.html\0"
                             "!! sub/index.html\0!! sub/.venv/\0",       # a file git was told to ignore is not in git either
                   "rev-parse": "sub/\n"}

        def git(args, **kw):
            text = next(answer for name, answer in answers.items() if name in args)
            return subprocess.CompletedProcess(args, 0 if text else 128, text.encode("utf-8"), b"")
        with patch.object(package.subprocess, "run", git):
            said = package.uncommitted(files, self.app)
            self.assertEqual({line.split(":")[0] for line in said}, {"app.js", "start.py", package.LAUNCHER, "index.html"})
            answers["status"] = ""
            self.assertEqual(len(package.uncommitted(files, self.app)), 1, "git that cannot answer is not a yes")

    def test_program_code_named_like_a_developer_file_still_ships(self):
        tree(self.app, {"phones/publish.py": "# posts to Shopee Video\n"})
        names = self.shipped(package.build(self.app, self.out)["folder"])
        self.assertIn("phones/publish.py", names)
        self.assertNotIn("publish.py", names)

    def test_the_guide_beside_the_program_is_plain_text(self):
        tree(self.app, {"docs/INSTALL-TH.md": "# ติดตั้ง\n\nกด **เปิด** แล้วอ่าน [วิธีแก้](TROUBLESHOOTING-TH.md)\n",
                        "docs/USER-GUIDE-TH.md": "| สถานะ | ความหมาย |\n| --- | --- |\n| สำเร็จ | โพสต์แล้ว |\n",
                        "docs/TROUBLESHOOTING-TH.md": "## เปิดไม่ได้\n\nดูไฟล์ `install.log`\n"})
        text = (package.build(self.app, self.out)["folder"] / package.GUIDE).read_text(encoding="utf-8-sig")
        self.assertEqual(text.splitlines()[0], "Shopee Affiliate Auto 9.9.9")
        self.assertIn("กด เปิด แล้วอ่าน วิธีแก้", text)
        self.assertIn("ดูไฟล์ install.log", text)
        self.assertIn("- สถานะ · ความหมาย\n- สำเร็จ · โพสต์แล้ว\n", text)


class ReleaseCheckTests(unittest.TestCase):
    def test_private_names_are_recognised_anywhere(self):
        private = ["data/state.sqlite", "dev-data/x.json", "Data/x", ".venv/pyvenv.cfg", "phones/__pycache__/a.pyc",
                   "assets/Profile/x", "User Data/Default/Cookies", "a/cookies.json", ".env", "x/.env.local", "prod.env",
                   "publish.local.env", "a/test_x.py", "tests/x.py", "key.pem", "a/app.lock", "docs/PLAN.md", "docs/RELEASE-CHECKLIST.md",
                   *(f"{name}.md" for name in ("MASTER-PLAN", "IMPLEMENTATION-STATUS", "FEATURE-PARITY", "TEST-REPORT", "PLAN", "PLAN-v1",
                                               "RELEASE-CHECKLIST", "CLAUDE-HANDOFF", "AGENTS-BRIEF", "README")),
                   "tools/package.py", "tools/installer/setup.iss", "install.log"]
        self.assertEqual(len(release_checks.private_problems(private)), len(private))
        fine = ["start.py", "phones/data/models.json", "docs/INSTALL-TH.md", "AGENTS.md", "tools/adb_bundle.py", "bin/ime/tb-ime.apk"]
        self.assertEqual(release_checks.private_problems(fine), [])

    def test_leaving_out_any_module_the_program_imports_is_noticed(self):
        """On the real program: every module start.py and engine.py import by name, one at a time."""
        files, _ = package.collect(APP)
        self.assertEqual(release_checks.runtime_problems(files, APP), [])
        for user in ("start.py", "engine.py"):
            tree = ast.parse((APP / user).read_text(encoding="utf-8"))
            ours = {f"{a.name}.py" for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} & set(files)
            self.assertGreater(len(ours), 3)
            for name in ours:
                without = {rel: source for rel, source in files.items() if rel != name}
                self.assertTrue(any(name in p for p in release_checks.import_problems(without, APP)), name)

    def test_the_installer_must_hold_exactly_the_package(self):
        output = "   Compressing: C:\\x\\app\\start.py\n   Compressing: C:\\x\\app\\assets\\a.ico   (1.0)\n"
        with patch.object(setup_exe.Path, "resolve", lambda self: self):
            self.assertEqual(setup_exe.packed(output, "C:\\x\\app"), {"start.py", "assets/a.ico"})

    def test_a_test_installer_says_so_in_its_name(self):
        self.assertEqual(setup_exe.file_name("1.2.3", "rc"), "ShopeeAffiliateAuto-Setup-1.2.3-rc")
        self.assertEqual(setup_exe.file_name("1.2.3", "final"), "ShopeeAffiliateAuto-Setup-1.2.3")

    def test_no_inno_setup_is_a_clear_error(self):
        with patch.object(setup_exe, "compiler", return_value=None):
            with self.assertRaisesRegex(setup_exe.SetupError, "Inno Setup"):
                setup_exe.build("x", "y", "1.0.0", "rc")


class PublishTests(unittest.TestCase):
    """publish.py on packages made here. Nothing is uploaded: the credentials are never even read."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app, self.out = program(Path(temp.name) / "app"), Path(temp.name) / "out"
        tree(self.app, {"release-evidence.json": evidence()})
        for target, name, value in ((package.desktop_google, "google_client", lambda: NO_GOOGLE), (publish, "OUT", self.out),
                                    (publish, "ROOT", self.app)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = patch.object(publish, "load_env_file")
        self.env = env.start()
        self.addCleanup(env.stop)

    def package(self, channel, setup=True):
        with pinned_tools(self.app):
            result = package.build(self.app, self.out, channel=channel)
        if setup:
            installer = self.out / (setup_exe.file_name("9.9.9", channel) + ".exe")
            installer.write_bytes(b"installer")
            package.write_manifest(self.out, result["zip"], "9.9.9", setup=installer)
        return result

    def publish(self, *args):
        said = io.StringIO()
        said.reconfigure = lambda **kw: None
        with patch.object(publish.sys, "argv", ["publish.py", *args]), contextlib.redirect_stdout(said):
            publish.main()
        return said.getvalue()

    def test_a_test_build_is_refused_in_a_dry_run_too(self):
        self.package("rc")
        for args in ((), ("--go",)):
            with self.assertRaisesRegex(SystemExit, "(?s)NOT RELEASED.*channel 'rc'"):
                self.publish(*args)
        self.env.assert_not_called()

    def test_a_final_build_shows_every_upload_and_the_manifest_last(self):
        self.package("final")
        lines = [line for line in self.publish().splitlines() if line.startswith("would upload")]
        self.assertEqual([line.split()[2] for line in lines],
                         ["shopee-affiliate-auto-9.9.9.zip", "ShopeeAffiliateAuto-Setup-9.9.9.exe", "manifest.json"])

    def test_a_build_without_channel_tools_or_installer_is_refused(self):
        self.package("final", setup=False)
        with self.assertRaisesRegex(SystemExit, "installer is missing"):
            self.publish()
        archive = self.out / "other.zip"
        for stamp, why in (({"edition": "sold", "version": "9.9.9"}, "channel None"), ([], "cannot be read"),
                           ({"channel": "final", "edition": "sold", "version": "9.9.9", "adb": True, "ffmpeg": True}, "typingHelper"),
                           ({"channel": "final", "edition": "sold", "version": "9.9.8"}, "not the sold build of 9.9.9")):
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("shopee-affiliate-auto/build.json", json.dumps(stamp))
            self.assertTrue(any(why in p for p in publish.release_blockers("9.9.9", [(archive, "", "")])), why)

    def test_an_installer_changed_after_the_build_is_refused(self):
        self.package("final")
        (self.out / "ShopeeAffiliateAuto-Setup-9.9.9.exe").write_bytes(b"replaced!")
        with self.assertRaisesRegex(SystemExit, "installer"):
            self.publish()


class RealProgramTests(unittest.TestCase):
    def test_this_folder_packages_cleanly(self):
        with tempfile.TemporaryDirectory() as out, \
                patch.object(package.desktop_google, "google_client", return_value=NO_GOOGLE):
            try:
                result = package.build(APP, out)
            except package.PackageError as exc:
                self.fail("\n".join(exc.problems))
            names = {p.relative_to(result["folder"]).as_posix() for p in result["folder"].rglob("*") if p.is_file()}
            staging = Path(out) / "staging"
            updater.stage(result["zip"], staging, (APP / "VERSION").read_text(encoding="utf-8").strip())
            staged = {p.relative_to(staging).as_posix() for p in staging.rglob("*") if p.is_file()}
        self.assertEqual(staged, names)
        self.assertIn("phones/tb-type.jar", staged)
        page = (APP / "index.html").read_text(encoding="utf-8")
        loaded = {ref.split("?")[0] for ref in re.findall(r'(?:href|src)="([^"]+)"', page)}
        self.assertLessEqual(loaded | {"app.js", "assets/account-view.html", "assets/feedback.html"}, names)
        for banned in ("dev.py", "simulate.py", "AGENTS-BRIEF.md", "PLAN.md", "README.md", "tools/package.py", "publish.py"):
            self.assertNotIn(banned, names)
        top = {n.split("/")[0] for n in names}
        self.assertFalse(top & {"design", "dev-data", ".test-data", "data", ".venv", "__pycache__"}, top)
        self.assertFalse([n for n in names if Path(n).name.startswith("test_") or ".local." in n])
        self.assertEqual("bin" in top, adb_bundle.installed(APP / "bin" / "adb"))
        self.assertTrue({"start.py", "install.ps1", package.LAUNCHER, "issue_report.py"} <= names)
        self.assertEqual({n for n in names if n.endswith(".md") and n.count("/") <= 1}, release_checks.CUSTOMER_DOCS)
        self.assertEqual("bin/ime/tb-ime.apk" in names, ime_bundle.installed(APP / "bin" / "ime"))


if __name__ == "__main__":
    unittest.main()
