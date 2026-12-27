"""YouTube Shorts posting rules with a fake browser layer. Nothing leaves this process."""
import unittest

import facebook_publish as flow
import youtube_publish as yt
from test_facebook_publish import CHANNEL, LINK, TASK, YT, PostCase, fresh_leg


class YouTubePostTests(PostCase):
    STEP = "yt"
    MODULE = "youtube_publish"

    def channels(self, *items):
        self.state["accounts"][1]["channels"] = [dict(id=i, name=i) for i in items]

    def test_short_goes_up_once_with_its_own_title_and_the_link_note(self):
        first = self.attempt()
        self.assertEqual((first["state"], first["link"]["state"]), ("comment", "pending"))
        post = self.site.posts[0]
        self.assertEqual(post["title"], "แก้ว เย็น นาน", "Studio refuses angle brackets")
        self.assertIn(flow.marker_for(TASK), post["text"])
        self.assertNotIn(LINK, post["text"])
        self.assertIn("กดไม่ได้", first["note"])
        self.assertIn("คอมเมนต์", first["link"]["note"])
        second = self.attempt()
        self.assertEqual(second["state"], "done")
        self.assertEqual(self.site.count("upload"), 1)
        self.assertEqual(self.site.comments["1000"], [flow.LINK_LEAD + LINK])
        self.assertEqual(self.opened[0].name, YT)

    def test_link_in_description_is_said_to_be_not_clickable(self):
        self.task["config"]["dest"]["yt"]["link"] = "caption"
        result = self.attempt()
        self.assertEqual(result["state"], "done")
        self.assertIn(LINK, self.site.posts[0]["text"])
        self.assertIn("ลิงก์อยู่ในคำอธิบาย", result["note"])
        self.assertIn(yt.SHORTS_NOTE, result["note"])
        self.assertEqual(self.site.count("comment"), 0)

    def test_crash_after_upload_before_the_result_is_saved_finds_the_short(self):
        self.site.crash = "after-upload"
        self.attempt()
        self.site.crash = None
        result = self.attempt()
        self.assertEqual((result["state"], result["receipt"]), ("comment", "1000"))
        self.assertEqual(self.site.count("upload"), 1)

    def test_upload_left_private_is_never_uploaded_again(self):
        self.site.private, self.site.crash = True, "after-upload"
        self.attempt()
        self.site.crash = None
        error = self.attempt()
        self.assertFalse(error.nothing_sent)
        self.assertIn("ยังไม่เผยแพร่", str(error))
        self.assertEqual(self.site.count("upload"), 1)
        self.leg.update(checkOnly=True)
        self.assertEqual(self.attempt(), dict(state="absent", pressed=True))
        self.assertEqual(self.leg["state"], "check", "the button was pressed: a person decides, it is not passed over")

    def test_the_only_channel_is_used_when_none_is_chosen(self):
        self.assertEqual(self.attempt()["state"], "comment")

    def test_missing_or_unclear_channel_holds_this_account_only(self):
        cases = ((), (CHANNEL, "UC" + "y" * 22), ("UC" + "z" * 22,))
        for items in cases:
            self.channels(*items)
            if len(items) == 1:
                self.task["config"]["dest"]["yt"]["channel"] = CHANNEL
            error = self.attempt()
            self.assertEqual((error.kind, error.nothing_sent), ("target", True), items)
            self.assertIn("ช่อง", str(error))
        self.assertEqual(self.opened, [])

    def test_chosen_channel_among_several_is_used(self):
        self.channels("UC" + "y" * 22, CHANNEL)
        self.task["config"]["dest"]["yt"]["channel"] = CHANNEL
        self.assertEqual(self.attempt()["state"], "comment")
        self.assertEqual(self.site.posts[0]["target"], CHANNEL)

    def test_channel_the_browser_cannot_open_holds_before_upload(self):
        self.site.targets = set()
        error = self.attempt()
        self.assertEqual((error.kind, error.nothing_sent), ("login", True))
        self.assertNotIn("upload", self.site.calls)

    def test_check_only_absent_when_nothing_was_uploaded(self):
        self.leg.update(submitted=True, checkOnly=True)
        self.assertEqual(self.attempt(), dict(state="absent"))
        self.assertNotIn("upload", self.site.calls)

    def test_check_only_tells_a_pressed_publish_from_a_file_only_handed_over(self):
        self.site.hidden, self.site.fail = True, "upload-after-send"
        self.attempt()
        self.assertTrue((self.folder / "yt-post-intent.json").is_file())
        self.leg.update(checkOnly=True)
        self.assertEqual(self.attempt(), dict(state="absent"), "at most a draft: Publish was never reached")
        (self.folder / "yt-post-intent.json").unlink()
        self.task["legs"]["yt"] = fresh_leg()
        self.site.fail, self.site.crash = None, "after-upload"
        self.attempt()
        self.site.crash = None
        self.leg.update(checkOnly=True)
        self.assertEqual(self.attempt(), dict(state="absent", pressed=True))
        self.assertEqual(len(self.site.posts), 1)

    def test_title_falls_back_to_the_first_line_and_is_cut_to_the_limit(self):
        self.task["creative"]["captions"]["yt"] = "ก" * 150 + "\nบรรทัดสอง"
        self.attempt()
        self.assertEqual(self.site.posts[0]["title"], "ก" * yt.TITLE_MAX)


if __name__ == "__main__":
    unittest.main()
