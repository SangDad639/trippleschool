"""Publication uses completed posts without another Shopee search or browser."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import core
import post_review
import studio


class PublishWithoutShopee(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name) / ("e" * 12)
        self.job = dict(id=self.d.name, mode="codex", wizard=True,
                        created="2020-01-01T00:00:00+07:00", review_required=True,
                        autopublish=True, publish_request={"old":True}, rules=None)
        self.plan = dict(initial=80, sets=[], start_at=None)
        core.write(self.d/"job.json",self.job)
        core.write(self.d/"campaign.json",self.plan)
        core.update(self.d,state="error",stage="preflight",phase="offers",
                    error_code="offer_session",message="Shopee ขอให้ยืนยัน CAPTCHA")

    def test_approved_posts_go_directly_to_meta_without_shopee_or_same_day_gate(self):
        cfg = dict(ads=dict(driver="meta-ui"))
        with patch.object(studio,"authority",return_value=(cfg,{})), \
                patch.object(post_review,"require_approval") as approval, \
                patch.object(studio,"SHOP") as shop, \
                patch.object(studio,"triple") as triple, \
                patch.object(studio.browser,"session") as session, \
                patch.object(studio.browser,"publish") as publish, \
                patch.object(studio.scaling,"next_check",return_value=None):
            studio.launch(self.d,self.job)
            approval.assert_called_once_with(self.d)
            publish.assert_called_once_with(self.d,self.plan,cfg["ads"])
            shop.__enter__.assert_not_called()
            session.assert_not_called()
            triple.assert_not_called()

    def test_removing_product_check_does_not_bypass_post_approval(self):
        with patch.object(post_review,"require_approval",side_effect=ValueError("approval")), \
                patch.object(studio.browser,"publish") as publish:
            with self.assertRaisesRegex(ValueError,"approval"):
                studio.launch(self.d,self.job)
            publish.assert_not_called()

    def test_failed_check_returns_to_review_without_publishing(self):
        for stage in ("preflight", "publish"):
            core.update(self.d,state="error",stage=stage,phase="offers")
            core.write(self.d/"post-approval.json",dict(digest="old"))
            core.verification_request(self.d,"offers")
            with patch.object(studio.browser,"publish") as publish:
                studio.retire_offer_check(self.d)
                publish.assert_not_called()
            status = core.read(self.d/"status.json")
            self.assertEqual((status["state"],status["stage"]),("ready","review"))
            self.assertIsNone(core.pending_verification(self.d))
            self.assertFalse((self.d/"post-approval.json").exists())
            self.assertFalse(core.read(self.d/"job.json")["autopublish"])

    def test_ongoing_or_uncertain_publication_is_never_reset(self):
        for marker in ("published.json","publishing.lock"):
            core.write(self.d/marker,{})
            studio.retire_offer_check(self.d)
            self.assertEqual(core.read(self.d/"status.json")["state"],"error")
            (self.d/marker).unlink()
        with patch.object(studio,"ACTIVE",{self.d.name}):
            studio.retire_offer_check(self.d)
            self.assertEqual(core.read(self.d/"status.json")["state"],"error")
