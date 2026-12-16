"""Checks for page setup, without contacting Facebook or Meta AI."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
import page_setup as f
import connections
import browser


class PageSetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(f, "LIBRARY", Path(temp.name)))
        self.d = f.folder("เพจใหม่")
        self.d.mkdir()
        self.state = {"ads": dict(connected=True, accounts=["test"], pages=[])}
        self.enterContext(patch.object(connections, "STATES", self.state))

    def test_existing_result_is_selected_without_resubmission(self):
        f.write(self.d / "done.json", dict(name="เพจใหม่", id="123"))
        with (
            patch.object(f, "cleanup") as cleanup,
            patch.object(f, "create") as create,
            patch.object(f, "artwork") as art,
        ):
            f.run("เพจใหม่", "คำอธิบาย", "ร้าน")
            cleanup.assert_called_once_with("123")
            art.assert_not_called()
            create.assert_not_called()
            self.assertEqual(self.state["ads"]["newPage"], "123")
            self.assertEqual(self.state["ads"]["accounts"], ["test"])

    def test_uncertain_submission_stops(self):
        (self.d / "submitted").touch()
        self.pictures()
        with (
            patch.object(browser, "session"),
            patch.object(f.accounts, "read_pages", return_value=[]),
            patch.object(f, "cleanup") as cleanup,
            patch.object(f, "create") as create,
        ):
            with self.assertRaisesRegex(ValueError, "ส่งคำขอ"):
                f.run("เพจใหม่", "คำอธิบาย", "ร้าน")
            create.assert_not_called()
            cleanup.assert_not_called()

    def pictures(self):
        for kind, size in f.SIZES.items():
            Image.new("RGB", size, "orange").save(self.d / (kind + ".jpg"))

    def test_upload_inputs_not_swapped(self):
        self.pictures()
        with browser.session() as p:
            p.route(
                "**/*",
                lambda route: route.fulfill(
                    content_type="text/html; charset=utf-8",
                    body="""<body><div><span>เพิ่มรูปภาพหน้าปก</span><input type=file onchange="this.previousElementSibling.hidden=true"></div><div><span>เพิ่มรูปโปรไฟล์</span><input type=file onchange="this.previousElementSibling.hidden=true"></div></body>""",
                ),
            )
            p.goto(f.CREATE_URL)
            for kind in f.SIZES:
                f.upload(p, self.d, kind)
            self.assertEqual(
                p.locator("input").evaluate_all("xs=>xs.map(x=>x.files[0].name)"),
                ["cover.jpg", "profile.jpg"],
            )

    def test_cleanup_scope(self):
        self.assertTrue(
            f.task_tab("https://www.facebook.com/profile.php?id=123", "123")
        )
        for url in (
            "https://www.facebook.com/profile.php?id=456",
            "https://www.meta.ai/p/other",
            "https://www.facebook.com/messages",
            "https://google.com",
            "https://other.example/pages/create",
        ):
            self.assertFalse(f.task_tab(url, "123"))
