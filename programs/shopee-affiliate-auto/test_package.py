"""The sold folder and zip: only program files, no developer data, secrets or profiles. Local only."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import incidents
from tools import adb_bundle
from tools import package

APP = Path(__file__).resolve().parent
NO_GOOGLE = ("", "")
GOOGLE = ("123-abc.apps.googleusercontent.com", "public-desktop-secret")
TOKEN = "ghp_" + "A1b2C3d4E5" * 4


def tree(root, files):
    for rel, text in files.items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def program(root, **extra):
    """A small program folder with everything a sold build needs, plus development clutter."""
    files = {name: "# program\n" for name in package.REQUIRED}
    files.update({"VERSION": "9.9.9\n", "assets/app.css": "body{}", "features/__init__.py": ""})
    files.update({
        "dev.py": "", "simulate.py": "", "test_engine.py": "", "tests/test_x.py": "",
        "design/index.html": "", "AGENTS-BRIEF.md": "", "PLAN.md": "", "README.md": "",
        "auth-config.local.json": "{}", "codex.local.txt": "", "app.local.js": "",
        "__pycache__/start.cpython-313.pyc": "", ".venv/Scripts/python.exe": "",
        "profiles/Default/Cookies": "", "bin/adb/adb.exe": "not the pinned build",
        # Never read: a secret here must not fail the build, and must not ship.
        "dev-data/accounts.json": TOKEN, ".test-data/screens/x.txt": TOKEN, "data/state.sqlite": TOKEN,
    })
    files.update(extra)
    tree(root, files)
    return Path(root)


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
                                                         package.STAMP, package.GUIDE})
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


class RealProgramTests(unittest.TestCase):
    def test_this_folder_packages_cleanly(self):
        with tempfile.TemporaryDirectory() as out, \
                patch.object(package.desktop_google, "google_client", return_value=NO_GOOGLE):
            try:
                result = package.build(APP, out)
            except package.PackageError as exc:
                self.fail("\n".join(exc.problems))
            names = {p.relative_to(result["folder"]).as_posix() for p in result["folder"].rglob("*") if p.is_file()}
        for banned in ("dev.py", "simulate.py", "AGENTS-BRIEF.md", "PLAN.md", "README.md", "tools/package.py"):
            self.assertNotIn(banned, names)
        top = {n.split("/")[0] for n in names}
        self.assertFalse(top & {"design", "dev-data", ".test-data", "data", ".venv", "__pycache__"}, top)
        self.assertFalse([n for n in names if Path(n).name.startswith("test_") or ".local." in n])
        self.assertEqual("bin" in top, adb_bundle.installed(APP / "bin" / "adb"))
        self.assertTrue({"start.py", "install.ps1", package.LAUNCHER, "issue_report.py"} <= names)


if __name__ == "__main__":
    unittest.main()
