"""What a post's own answer leaves behind: remarks a person should see, the link's fate, and why a round was missed."""
from datetime import datetime, timedelta, timezone
import unittest

import legs

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone(timedelta(hours=7)))


def leg(**value):
    return dict(dict(state="publish", attempts=1, retryAt=0, note="", deadline=(NOW + timedelta(hours=1)).timestamp()), **value)


class PostResultTests(unittest.TestCase):
    def test_every_remark_about_a_finished_post_is_kept(self):
        found = leg(submitted=True)
        remarks = " · ".join(["ยังไม่ได้ติดป้ายว่าทำด้วย AI ให้เปิดโพสต์แล้วติดเอง"] * 8)
        legs.apply_result(found, dict(state="done", receipt="1", url="https://x", note=remarks,
                                      link=dict(placement="caption", state="unconfirmed", note="ยังไม่เห็นลิงก์")), NOW)
        self.assertEqual(found["note"], remarks)
        self.assertEqual((found["state"], found["link"]["state"]), ("done", "unconfirmed"))

    def test_a_missed_round_says_what_kept_it_from_being_sent(self):
        late = leg(state="retry", note="ช่องนี้อัปโหลดครบจำนวนของวันนี้แล้ว", deadline=(NOW - timedelta(minutes=1)).timestamp())
        task = dict(stage="publish", intent="publish", legs=dict(yt=late))
        self.assertTrue(legs.expire(task, NOW))
        self.assertEqual((late["state"], late["note"]), ("missed", "ช่องนี้อัปโหลดครบจำนวนของวันนี้แล้ว"))


if __name__ == "__main__":
    unittest.main()
