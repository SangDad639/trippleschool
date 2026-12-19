import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import accounts
import browser
import page_setup
from playwright.sync_api import sync_playwright


class Pages(unittest.TestCase):
    def test_no_duplicate_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            token = browser.ROOT.set(Path(folder))
            self.addCleanup(browser.ROOT.reset, token)
            page_setup.write(page_setup.folder("แมว") / "done.json", {"id": "123456"})
            with patch.object(page_setup, "create") as create:
                result = page_setup.setup("แมว", "เรื่องเล่า", "ครีเอเตอร์", print)
                create.assert_not_called()
                self.assertEqual(result["id"], "123456")

    def test_read_managed_pages(self):
        with sync_playwright() as pw:
            chrome = pw.chromium.launch(executable_path=str(browser.facebook_browser()), headless=True)
            page = chrome.new_page()
            page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="""
              <a href="/profile.php?id=123456789"><img src="https://test.fbcdn.net/cat.jpg"></a>
              <a href="/profile.php?id=123456789">Cat channel</a>
              <a href="/profile.php?id=555555555">Owner</a>
              <a href="/groups/99999999/">Group</a>
              <a href="/localcat/">Local Cat</a>
              <a href="/manage?asset_id=888888888">Manage</a>"""))
            page.context.add_cookies([dict(name="c_user", value="555555555", url="https://www.facebook.com/")])
            page.goto(browser.SERVICES["ads"][1])
            accounts.assert_connected(page, "ads")
            with patch.object(accounts, "resolve_profile", return_value="777777777"):
                rows = accounts.read_pages(page)
            self.assertEqual(rows[0], {"id": "123456789", "name": "Cat channel",
                                       "picture": "https://test.fbcdn.net/cat.jpg"})
            self.assertEqual([p["id"] for p in rows], ["123456789", "777777777"])
            chrome.close()


    def test_borrowed_disconnect_never_logs_shopee_out(self):
        with patch.object(browser, "channel") as channel:
            result = accounts.connect(Path("."), "disconnectFacebook", {"shared": True})
            channel.assert_not_called()
            self.assertFalse(result["shared"])

    def test_codex_preview_reuses_both_images(self):
        import asyncio
        from unittest.mock import AsyncMock
        from PIL import Image
        async def render(items):
            return {kind: Image.new("RGBA", (box[2], box[3]), "orange") for kind, box, _, _ in items}
        with tempfile.TemporaryDirectory() as root, patch("chat_agent.ask_json", AsyncMock(
                return_value={"art": "<rect width='100%' height='100%'/>"})) as asked, patch(
                "chat_clip.raster", side_effect=render):
            for _ in range(2):
                result = asyncio.run(page_setup.preview(Path(root), None, "name", "bio", "category"))
                self.assertEqual(set(result), {"cover", "profile"})
            self.assertEqual(asked.await_count, 2)

    def test_shared_pages_only_metadata(self):
        import shared_facebook
        with tempfile.TemporaryDirectory() as root, patch.object(shared_facebook, "SHOPEE", Path(root)):
            self.assertIsNone(shared_facebook.snapshot())
            profiles = Path(root) / "profiles"
            (profiles / "ads/Default").mkdir(parents=True)
            page_setup.write(profiles / "connections-state.json", {"ads": {
                "connected": True, "accounts": ["private"], "pages": [{"name": "Page", "id": "123"}]}})
            data = shared_facebook.snapshot()
            self.assertTrue(data["shared"])
            self.assertEqual(data["pages"][0]["name"], "Page")
            self.assertNotIn("accounts", data)
