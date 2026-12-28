"""Release zips, the installer's agent rules and the skill texts: one paid edition, complete packs, no test code."""
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import harness  # noqa: F401  (puts tools/ on sys.path)

import build  # noqa: E402
import cloud  # noqa: E402
import install  # noqa: E402

APP_FILES = ["start.py", "install.py", "install.bat", "ui/index.html", "tools/cloud.py", "tools/entitlement.py",
             "tools/auth-config.json", "tests/harness.py", "tests/test_x.py", "skills/mv-studio/SKILL.md",
             ".env", ".account.json", "projects/job/status.json"]


def fake_app(folder, files=APP_FILES):
    for name in [*files, *[f"pro/{f}" for f in harness.PACK_FILES], "pro/VERSION", "pro/FILES.json"]:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {name}\n", encoding="utf-8")
    (folder / "build").mkdir(exist_ok=True)


class BuildTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for name, value in (("ROOT", self.root), ("OUT", self.root / "build"), ("VERSION", "2.0.0")):
            patcher = patch.object(build, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def names(self, target):
        with zipfile.ZipFile(target) as z:
            return z.namelist()

    def test_app_zip_leaves_out_the_pack_tests_and_private_files(self):
        fake_app(self.root)
        (self.root / ".account.json.123.ab.tmp").write_text("token", encoding="utf-8")
        names = self.names(build.build_app())
        self.assertIn("MV Studio/tools/entitlement.py", names)
        for part in ("/pro/", "/tests/", "/projects/", ".env", ".account.json"):
            self.assertFalse([n for n in names if part in n], part)

    def test_app_is_not_built_without_the_google_login_file(self):
        fake_app(self.root, [f for f in APP_FILES if f != "tools/auth-config.json"])
        with self.assertRaises(SystemExit) as stop:
            build.build_app()
        self.assertIn("tools/auth-config.json", str(stop.exception))

    def test_a_page_without_one_of_its_scripts_is_not_released(self):
        fake_app(self.root)
        page = '<link rel="stylesheet" href="editor/editor.css"><script src="wizard/output.js"></script><a href="https://kie.ai/x.js"></a>'
        (self.root / "ui/index.html").write_text(page, encoding="utf-8")
        with self.assertRaises(SystemExit) as stop:
            build.build_app()
        self.assertIn("ui/editor/editor.css, ui/wizard/output.js", str(stop.exception))
        for name in ("editor/editor.css", "wizard/output.js"):
            (self.root / "ui" / name).parent.mkdir(exist_ok=True)
            (self.root / "ui" / name).write_text("x", encoding="utf-8")
        self.assertIn("MV Studio/ui/wizard/output.js", self.names(build.build_app()))

    def test_pack_lists_every_file_so_the_app_can_check_it(self):
        fake_app(self.root)
        target = build.build_pro()
        names = self.names(target)
        self.assertEqual(len(names), len(set(names)), "duplicate entries")
        with zipfile.ZipFile(target) as z:
            listed = json.loads(z.read("pro/FILES.json"))
        self.assertEqual(sorted(listed), sorted(n[len("pro/"):] for n in names if n != "pro/FILES.json"))

        installed = self.root / "installed"
        with zipfile.ZipFile(target) as z:
            z.extractall(installed)
        self.assertEqual(cloud.pack_problem(installed / "pro"), "")
        (installed / "pro" / "tools" / "stems.py").unlink()
        self.assertEqual(cloud.pack_problem(installed / "pro"), "tools/stems.py")


class ServerTest(unittest.TestCase):
    def test_only_a_repo_checkout_can_be_pointed_at_another_server(self):
        with patch.dict(os.environ, {"MVSTUDIO_API": "http://127.0.0.1:9"}):
            self.assertEqual(cloud.api_base(False), cloud.PRODUCTION + "/api/mvstudio")
            self.assertEqual(cloud.api_base(True), "http://127.0.0.1:9/api/mvstudio")
        self.assertTrue(cloud.IS_DEV_COPY)  # these tests


class AgentRulesTest(unittest.TestCase):
    def agents_md(self, has_pack):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(install, "ROOT", Path(temp)), patch.object(install, "HAS_PACK", has_pack):
                install.write_agent_files()
            return (Path(temp) / "AGENTS.md").read_text(encoding="utf-8")

    def test_every_agent_is_told_to_check_access_first(self):
        for has_pack in (False, True):
            text = self.agents_md(has_pack)
            self.assertIn('/tools/entitlement.py" check', text)
            self.assertIn("pro/PRO.md", text)
            self.assertLess(text.index("entitlement.py"), text.index("--next-job"))

    def test_reference_analysis_skill_is_named_only_once_the_pack_is_installed(self):
        self.assertNotIn("mv-breakdown", self.agents_md(False))
        self.assertIn("mv-breakdown", self.agents_md(True))

    def test_skills_describe_one_paid_edition(self):
        root = harness.ROOT
        for name in ("skills/mv-studio/SKILL.md", "skills/ai-mv-builder/SKILL.md", "pro/PRO.md",
                     "skills/mv-studio/references/feedback.md", "install.py"):
            text = (root / name).read_text(encoding="utf-8")
            for leftover in ("free edition", "Free edition", "full edition", "ตัวฟรี", "ตัวเต็ม"):
                self.assertNotIn(leftover, text, name)
        for name in ("skills/mv-studio/SKILL.md", "skills/ai-mv-builder/SKILL.md"):
            self.assertIn('/tools/entitlement.py" check', (root / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
