import json
import hashlib
import unittest
from zipfile import ZipFile

import build


def has_client():
    return (build.desktop_google.GOOGLE_CONFIG.exists()
            or (build.ROOT.parent / "vdo-eng-post" / "auth-config.local.json").exists())


@unittest.skipUnless(has_client(), "auth-config.local.json is local only")
class BuildTests(unittest.TestCase):
    def test_zip_carries_the_google_client_and_no_tests_or_data(self):
        build.main()
        version = (build.ROOT / "VERSION").read_text(encoding="utf-8").strip()
        target = build.ROOT / "build" / f"affiliate-link-post-{version}.zip"
        self.assertEqual(target.with_suffix(".zip.sha256").read_text().split()[0],
                         hashlib.sha256(target.read_bytes()).hexdigest())
        with ZipFile(target) as archive:
            names = archive.namelist()
            config = json.loads(archive.read("affiliate-link-post/auth-config.local.json"))
            for module in ("triple_bot_app/cdp_meta_ai", "facebook/facebook_cdp_dom", "meta_media", "core"):
                self.assertIn(f"affiliate-link-post/runtime/{module}.py", names)
            for module in ("flow_auth", "labs"):
                self.assertIn(b'_API_KEY = ""', archive.read(f"affiliate-link-post/runtime/triple_bot_app/{module}.py"))
            self.assertNotIn("affiliate-link-post/USER_PREFERENCES.md", names)
            self.assertIn("affiliate-link-post/เริ่มใช้งาน.txt", names)
        self.assertEqual(config["client_type"], "google-desktop-public")
        self.assertEqual(set(config), {"schema_version", "client_type", "google_desktop_client_id",
                                       "google_desktop_client_secret"})
        self.assertIn("affiliate-link-post/start.py", names)
        self.assertIn("affiliate-link-post/catalog.json", names)
        self.assertTrue(any(n.startswith("affiliate-link-post/assets/") for n in names))
        for name in names:
            base = name.rsplit("/", 1)[-1]
            self.assertFalse(base.startswith(("test_", "verify_")), name)
            self.assertNotIn("/data/", name)
            self.assertNotIn("/.venv/", name)


if __name__ == "__main__":
    unittest.main()
