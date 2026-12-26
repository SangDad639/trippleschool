"""โพสต์ชุด 4 ภาพ: แนบครบก่อนกด ไม่โพสต์ซ้ำ นับรูปครบก่อนคอมเมนต์ (ออฟไลน์ ไม่ติดต่อ Facebook)"""
import unittest
from unittest.mock import patch

import test_link_placement
from providers import read, write

Base = next(v for v in vars(test_link_placement).values() if isinstance(v, type) and issubclass(v, unittest.TestCase) and v is not unittest.TestCase)
HASHES = ["1" * 64, "2" * 64, "3" * 64, "4" * 64]


class AlbumPublishTests(Base):
    for _name in [n for n in dir(Base) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def setUp(self):
        super().setUp()
        self.task.update(format="album", config=dict(page="123", linkPlacement="comment"))
        self.files = [self.folder / "image.png"] + [self.folder / f"shot-{n}" / "image.png" for n in (2, 3, 4)]
        self.verified = patch("album.verified", return_value=(self.files, HASHES)).start()
        self.attach = patch("providers.attach_photos").start()
        self.count = patch("facebook_receipts.require_post_photos", return_value=4).start()

    def test_four_files_in_order_are_attached_before_the_attempt_is_recorded(self):
        self.attach.side_effect = lambda *a: self.assertFalse((self.folder / "publish-attempt.json").exists())
        self.assertEqual(self.perform()["stage"], "publish")
        self.assertEqual(self.attach.call_args.args[3], self.files)
        attempt = read(self.folder / "publish-attempt.json")
        self.assertEqual((attempt["format"], attempt["imageCount"], attempt["imageHashes"]), ("album", 4, HASHES))

    def test_check_mode_attaches_photos_but_never_posts(self):
        with patch.dict("os.environ", {"AFFILIATE_STOP_BEFORE_POST": "1"}):
            self.assertEqual(self.perform(), dict(stage="review", retryAt=0))
        self.attach.assert_called_once()
        self.submit.click.assert_called_once_with(trial=True)
        self.assertFalse((self.folder / "publish-attempt.json").exists())

    def test_incomplete_upload_never_clicks_post_and_can_be_retried(self):
        self.attach.side_effect = RuntimeError("Facebook แสดงรูปที่แนบ 3 จาก 4 รูป")
        with self.assertRaisesRegex(RuntimeError, "3 จาก 4"):
            self.perform()
        self.submit.click.assert_not_called()
        self.assertFalse((self.folder / "publish-attempt.json").exists())
        self.attach.side_effect = None
        self.assertEqual(self.perform()["stage"], "publish")

    def test_missing_photo_goes_back_to_render_without_touching_facebook_composer(self):
        self.verified.side_effect = ValueError("ขาดภาพ")
        self.assertEqual(self.perform(), dict(stage="render", retryAt=0, shotsDone=0))
        self.caption_box.fill.assert_not_called()

    def test_confirmed_post_records_four_photos_for_post_and_comment(self):
        self.perform()
        self.marked = True
        self.assertEqual(self.perform()["stage"], "comment")
        receipt = read(self.folder / "publication-receipt.json")
        self.assertEqual((receipt["imageCount"], receipt["imageHashes"]), (4, HASHES))
        self.assertTrue(self.find_post.call_args.kwargs["post_only"])
        self.task.update(stage="comment", post_url=self.url)
        self.comment_hrefs = [self.link]
        self.assertEqual(self.perform()["stage"], "done")
        self.assertEqual(read(self.folder / "comment-receipt.json")["imageCount"], 4)

    def test_post_with_fewer_photos_is_not_confirmed_commented_or_reposted(self):
        self.perform()
        self.submit.click.reset_mock()
        self.marked = True
        self.count.side_effect = RuntimeError("พบโพสต์แล้วแต่เห็นรูป 3 จาก 4 รูป")
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "3 จาก 4"):
                self.perform()
        self.assertFalse((self.folder / "publication-receipt.json").exists())
        self.submit.click.assert_not_called()
        self.comment_box.fill.assert_not_called()

    def test_photo_link_is_not_accepted_as_the_album_post(self):
        self.permalinks.first.get_attribute.return_value = "https://www.facebook.com/photo.php?fbid=987654321"
        self.marked = True
        with self.assertRaisesRegex(RuntimeError, "ลิงก์โพสต์"):
            self.perform()


if __name__ == "__main__":
    unittest.main()
