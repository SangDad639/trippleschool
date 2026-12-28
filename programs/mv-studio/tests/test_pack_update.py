"""Installing the full pack: whole or not at all, and never for an account that already left."""
import json
import unittest
from unittest.mock import patch

import harness
import cloud


class Install(unittest.TestCase):
    def setUp(self):
        self.box = harness.Sandbox(self)

    def zip_file(self, data):
        path = self.box.root / "pack.zip"
        path.write_bytes(data)
        return path

    def test_a_good_pack_replaces_the_old_one_and_keeps_the_download_cache(self):
        harness.write_pack(self.box.pro)
        (self.box.pro / "bin").mkdir()
        (self.box.pro / "bin/yt-dlp.exe").write_text("cache", encoding="utf-8")
        (self.box.pro / "craft/old_only.py").write_text("old", encoding="utf-8")
        cloud.apply_pro(self.zip_file(harness.pack_bytes(extra={"craft/new.py": "new"})))
        self.assertTrue((self.box.pro / "craft/new.py").is_file())
        self.assertFalse((self.box.pro / "craft/old_only.py").exists())
        self.assertEqual((self.box.pro / "bin/yt-dlp.exe").read_text(encoding="utf-8"), "cache")
        self.assertFalse((self.box.root / "pro.new").exists() or (self.box.root / "pro.old").exists())

    def test_an_incomplete_download_leaves_the_working_pack_untouched(self):
        harness.write_pack(self.box.pro)
        (self.box.pro / "PRO.md").write_text("current", encoding="utf-8")
        with self.assertRaises(cloud.CloudError) as caught:
            cloud.apply_pro(self.zip_file(harness.pack_bytes(files=["PRO.md"])))
        self.assertEqual(caught.exception.code, "BAD_PACK")
        self.assertEqual((self.box.pro / "PRO.md").read_text(encoding="utf-8"), "current")
        self.assertFalse((self.box.root / "pro.new").exists())

    def test_a_first_install_works(self):
        cloud.apply_pro(self.zip_file(harness.pack_bytes()))
        self.assertEqual(cloud.pack_problem(), "")

    def test_a_zip_with_nothing_for_the_pack_is_refused(self):
        with self.assertRaises(cloud.CloudError):
            cloud.apply_pro(self.zip_file(harness.pack_bytes(top="other/")))
        self.assertFalse(self.box.pro.exists() and any(self.box.pro.iterdir()))


class Sync(unittest.TestCase):
    def setUp(self):
        self.box = harness.Sandbox(self)
        self.box.sign_in(pack=False)
        self.box.school.publish("pro", "2.0.0", harness.pack_bytes(extra={"VERSION": "2.0.0\n"}))
        self.installer = patch.object(cloud, "run_installer", side_effect=harness.finish_install).start()
        self.addCleanup(patch.stopall)

    def test_a_buyer_gets_the_pack(self):
        done = cloud.sync(include_app=False, log=lambda message: None)
        self.assertEqual(done["pro"], "2.0.0")
        self.assertEqual(cloud.pack_problem(), "")

    def test_a_free_account_gets_nothing(self):
        self.box.school.users["buyer@example.com"]["edition"] = "free"
        done = cloud.sync(include_app=False, log=lambda message: None)
        self.assertIsNone(done["pro"])
        self.assertFalse(self.box.pro.exists())

    def test_a_download_is_discarded_when_the_account_changed_meanwhile(self):
        other = self.box.school.add_user("second@example.com", "free")
        real = cloud.download

        def switch(info):
            path = real(info)
            self.box.account.write_text(json.dumps({"token": other, "email": "second@example.com"}),
                                        encoding="utf-8")
            return path
        with patch.object(cloud, "download", switch):
            done = cloud.sync(include_app=False, log=lambda message: None)
        self.assertIsNone(done["pro"])
        self.assertFalse(self.box.pro.exists())

    def test_logout_during_a_refresh_does_not_log_back_in(self):
        real = cloud.request

        def logout_first(method, path, body=None, token=None):
            answer = real(method, path, body, token)
            if path == "/auth/refresh":
                self.box.account.unlink()
            return answer
        with patch.object(cloud, "request", logout_first):
            self.assertIsNone(cloud.refresh())
        self.assertFalse(self.box.account.exists())


if __name__ == "__main__":
    unittest.main()
