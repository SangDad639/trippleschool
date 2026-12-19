"""The team's inbox tells Auto Motion Post reports from MV Studio's by `product`, not by the title."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import support_chat


class SupportProduct(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        patcher = patch.object(support_chat, "folder", return_value=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        support_chat.save([
            {"id": "u1", "role": "user", "text": "โพสต์ไม่ขึ้น", "images": [], "context": {"version": "0.3.7"}},
            {"id": "a1", "role": "assistant", "about": "u1", "kind": "bug", "requestId": "r-1",
             "report": {"title": "โพสต์ไม่ขึ้น", "summary": "s"}},
        ])

    def test_payload_names_the_product_and_keeps_the_title_plain(self):
        data = support_chat.payload("a1")
        self.assertEqual(data["product"], "vdo-eng-post")
        self.assertEqual(data["title"], "โพสต์ไม่ขึ้น")

    def test_status_asks_only_for_auto_motion_reports(self):
        remote = AsyncMock(return_value=[])
        with patch.object(support_chat, "account", return_value={"token": "t", "email": "e"}), \
                patch.object(support_chat.providers, "secret", return_value="tok"), \
                patch.object(support_chat, "remote", remote):
            asyncio.run(support_chat.status())
        self.assertEqual(remote.await_args.args[:2], ("GET", "/mvstudio/feedback/mine?product=vdo-eng-post"))


if __name__ == "__main__":
    unittest.main()
