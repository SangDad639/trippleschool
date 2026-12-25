"""Publication verification with mocked browser surfaces and disposable receipts."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, call, patch
from urllib.parse import urlencode

from providers import Provider, ServiceError, read, write


class LinkPlacementTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.folder=Path(self.temp.name)
        self.provider=Provider(SimpleNamespace(root=self.folder))
        self.link="https://app.thaimart.com/p/product-example"
        self.url="https://www.facebook.com/123/posts/456"
        self.task=dict(id="a"*32,design="chosen-template",config=dict(page="123",linkPlacement="caption"),
                       stage="publish",affiliate=self.link,creative=dict(caption="ตัวอย่างสินค้า"))
        self.account=dict(owner="owner")
        self.marked=False
        self.post_hrefs=[]
        self.comment_hrefs=[]
        self.page=MagicMock()
        self.article=MagicMock()
        self.articles=MagicMock()
        self.articles.filter.return_value=self.articles
        self.articles.count.side_effect=lambda:int(self.marked)
        self.articles.first=self.article
        self.article.evaluate.side_effect=lambda script,comments:self.comment_hrefs if comments else self.post_hrefs
        self.permalinks=MagicMock()
        self.permalinks.count.return_value=1
        self.permalinks.first.get_attribute.return_value=self.url
        self.article.locator.return_value=self.permalinks
        self.comment_box=MagicMock()
        self.article.get_by_role.return_value.first=self.comment_box
        self.article.get_by_role.return_value.count.return_value=1
        self.dialog=MagicMock()
        self.caption_box=MagicMock()
        self.submit=MagicMock()
        next_button=MagicMock()
        next_button.count.return_value=0
        def control(role, name):
            if role=="textbox":return self.caption_box
            return next_button if name.match("Next") else self.submit
        self.dialog.get_by_role.side_effect=control
        self.dialog.locator.return_value.first.count.return_value=1
        dialogs=MagicMock()
        dialogs.filter.return_value.first=self.dialog
        self.page.get_by_role.side_effect=lambda role,**kw:self.articles if role=="article" else dialogs
        self.context=MagicMock()
        self.context.cookies.return_value=[dict(name="c_user",value="owner"),dict(name="i_user",value="123")]
        @contextmanager
        def browser(account):
            yield self.context,self.page
        self.provider.browser=browser
        self.check=patch("providers.check").start()
        self.render_check=patch("render_plan.require_render_receipt",
                                return_value={"taskId":self.task["id"],"templateId":self.task["design"]}).start()
        self.find_post=patch("facebook_receipts.find_existing_post",
                             side_effect=lambda *args,**kwargs:(self.article,self.permalinks.first.get_attribute("href")) if self.marked else None).start()
        self.capture_wait=patch("facebook_receipts.wait_for_create_response").start()
        self.addCleanup(patch.stopall)
        self.addCleanup(self.temp.cleanup)

    def test_product_detail_urls_cannot_be_published_as_affiliate_links(self):
        for invalid in ("https://thaimart.com/affiliate/products/abc",
                        "https://app.thaimart.com/p/", "https://app.thaimart.com.evil.example/p/abc"):
            self.task["affiliate"]=invalid
            with self.assertRaisesRegex(RuntimeError,"Affiliate"):
                self.provider.facebook(self.task,self.account,self.folder)
        self.page.goto.assert_not_called()
    def test_new_task_cannot_submit_without_generated_image_receipt(self):
        self.task.update(renderVersion=2,design="chosen-template")
        self.render_check.side_effect=RuntimeError("Missing generated image")
        self.assertEqual(self.provider.facebook(self.task,self.account,self.folder)["stage"],"render")
        self.caption_box.fill.assert_not_called()
        self.submit.click.assert_not_called()
        self.assertFalse((self.folder/"publish-attempt.json").exists())
    def test_legacy_unsubmitted_image_is_regenerated_before_first_submit(self):
        self.render_check.side_effect=ValueError("Legacy image has no template provenance")
        self.assertNotIn("renderVersion",self.task)
        self.assertEqual(self.provider.facebook(self.task,self.account,self.folder)["stage"],"render")
        self.submit.click.assert_not_called()

    def perform(self):
        return self.provider.facebook(self.task,self.account,self.folder)

    def test_switch_returns_to_selected_profile_and_reconciles_before_submit(self):
        target=self.context.cookies.return_value
        self.context.cookies.side_effect=[target[:1],target]
        self.marked=True
        self.post_hrefs=[self.link]
        with patch("providers.switch_page") as switch:
            self.assertEqual(self.perform(),dict(post_url=self.url,stage="done"))
        switch.assert_called_once()
        self.assertEqual(self.page.goto.call_count,2)
        self.assertEqual(self.page.goto.call_args.args[0],"https://www.facebook.com/profile.php?id=123")
        self.find_post.assert_called_once()
        self.submit.click.assert_not_called()
        self.context.cookies.assert_called_with(["https://www.facebook.com/"])

    def test_switch_must_survive_reload_with_original_owner(self):
        target=self.context.cookies.return_value
        for cookies,error in [([dict(name="c_user",value="other"),target[1]],ServiceError),
                              (target+[dict(name="i_user",value="456")],RuntimeError)]:
            self.context.cookies.side_effect=[target[:1],cookies]
            with patch("providers.switch_page"), self.assertRaises(error):
                self.perform()
        self.find_post.assert_not_called()
        self.submit.click.assert_not_called()

    def test_identity_change_while_composing_blocks_both_actions(self):
        target=self.context.cookies.return_value
        self.context.cookies.side_effect=[target,target,target[:1]]
        with self.assertRaisesRegex(RuntimeError,"ตัวตน"):
            self.perform()
        self.submit.click.assert_called_once_with(trial=True)
        self.assertFalse((self.folder/"publish-attempt.json").exists())
        self.task.update(stage="comment",post_url=self.url)
        self.marked=True
        self.context.cookies.side_effect=[target,target,[dict(name="c_user",value="other"),target[1]]]
        with self.assertRaises(ServiceError) as raised:
            self.perform()
        self.assertEqual(raised.exception.kind,"login")
        self.comment_box.press.assert_not_called()
        self.assertFalse((self.folder/"comment-attempt.json").exists())

    def test_confirmed_receipts_block_repeat_even_without_attempt_files(self):
        receipt=dict(at=1,post_url=self.url,affiliate=self.link)
        write(self.folder/"publication-receipt.json",receipt)
        with self.assertRaisesRegex(RuntimeError,"รอตรวจซ้ำ"):
            self.perform()
        self.submit.click.assert_not_called()
        self.task.update(stage="comment",post_url=self.url)
        self.marked=True
        write(self.folder/"comment-receipt.json",receipt)
        with self.assertRaisesRegex(RuntimeError,"คอมเมนต์เดิม"):
            self.perform()
        self.comment_box.fill.assert_not_called()
        for kind in ("publication","comment"):
            self.assertEqual(read(self.folder/(kind+"-receipt.json")),receipt)

    def test_caption_submit_remains_pending_until_verified(self):
        result=self.perform()
        full=self.caption_box.fill.call_args.args[0]
        self.assertIn(self.link,full)
        self.assertLess(full.index(self.link),full.index("#ref"))
        self.assertEqual(result["stage"],"publish")
        self.assertIn("retryAt",result)
        self.assertEqual(read(self.folder/"publish-attempt.json")["linkPlacement"],"caption")
        self.assertFalse((self.folder/"publication-receipt.json").exists())
        self.comment_box.fill.assert_not_called()
        self.assertEqual(self.submit.click.call_args_list,[call(trial=True),call()])
        self.marked=True;self.post_hrefs=[self.link]
        confirmed=self.perform()
        self.assertEqual(confirmed,dict(post_url=self.url,stage="done"))
        self.assertEqual(read(self.folder/"publication-receipt.json")["affiliate"],self.link)
        self.assertEqual(self.submit.click.call_args_list,[call(trial=True),call()])
        self.comment_box.fill.assert_not_called()

    def test_caption_existing_post_requires_its_own_link(self):
        self.marked=True
        self.comment_hrefs=[self.link]
        with self.assertRaisesRegex(RuntimeError,"ในโพสต์"):
            self.perform()
        self.article.evaluate.assert_called_once()
        self.assertIs(self.article.evaluate.call_args.args[1],False)
        self.submit.click.assert_not_called()
        self.comment_box.fill.assert_not_called()
        self.assertFalse((self.folder/"publication-receipt.json").exists())

    def test_caption_accepts_only_exact_facebook_redirect_target(self):
        self.marked=True
        self.post_hrefs=["https://l.facebook.com/l.php?"+urlencode(dict(u=self.link))]
        self.assertEqual(self.perform()["stage"],"done")
        for href in [
            "https://outside.example/l.php?"+urlencode(dict(u=self.link)),
            "https://l.facebook.com/lookalike?"+urlencode(dict(u=self.link)),
            "https://l.facebook.com/l.php?"+urlencode(dict(u=self.link+"?other=1")),
            "https://l.facebook.com/l.php?"+urlencode(dict(u=[self.link,self.link]),doseq=True),
        ]:
            with self.subTest(href=href):
                self.post_hrefs=[href]
                with self.assertRaisesRegex(RuntimeError,"ในโพสต์"):self.perform()

    def test_uncertain_publish_attempt_is_preserved_and_never_repeated(self):
        receipt=dict(marker="old-marker",at=1)
        write(self.folder/"publish-attempt.json",receipt)
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError,"รอตรวจซ้ำ"):
                self.perform()
        self.assertEqual(read(self.folder/"publish-attempt.json"),receipt)
        self.caption_box.fill.assert_not_called()
        self.submit.click.assert_not_called()

    def test_legacy_publish_keeps_comment_flow(self):
        self.task["config"].pop("linkPlacement")
        self.perform()
        self.assertNotIn(self.link,self.caption_box.fill.call_args.args[0])
        self.marked=True
        self.assertEqual(self.perform(),dict(post_url=self.url,stage="comment"))
        self.assertEqual(read(self.folder/"publication-receipt.json")["linkPlacement"],"comment")

    def test_comment_stage_verifies_only_own_posts_nested_comments(self):
        self.task.update(stage="comment",post_url=self.url)
        self.marked=True
        self.post_hrefs=[self.link]
        result=self.perform()
        self.assertEqual(result["stage"],"comment")
        self.assertTrue(all(call.args[1] is True for call in self.article.evaluate.call_args_list))
        self.article.get_by_role.assert_called_once()
        self.comment_box.fill.assert_called_once_with("พิกัดสินค้า (ลิงก์ Affiliate) "+self.link)
        self.comment_box.press.assert_called_once_with("Enter")
        self.assertFalse((self.folder/"comment-receipt.json").exists())
        self.comment_hrefs=[self.link]
        self.assertEqual(self.perform(),dict(stage="done"))
        self.assertEqual(read(self.folder/"comment-receipt.json")["affiliate"],self.link)
        self.assertEqual(read(self.folder/"comment-receipt.json")["linkPlacement"],"comment")
        self.comment_box.press.assert_called_once()

    def test_existing_comment_attempt_blocks_duplicate(self):
        self.task.update(stage="comment",post_url=self.url)
        self.marked=True
        existing=dict(at=1)
        write(self.folder/"comment-attempt.json",existing)
        with self.assertRaisesRegex(RuntimeError,"คอมเมนต์เดิม"):self.perform()
        self.assertEqual(read(self.folder/"comment-attempt.json"),existing)
        self.comment_box.fill.assert_not_called()
        self.comment_hrefs=["https://lm.facebook.com/l.php?"+urlencode(dict(u=self.link))]
        self.assertEqual(self.perform()["stage"],"done")
        self.comment_box.fill.assert_not_called()

    def test_comment_stage_requires_original_post_marker(self):
        self.task.update(stage="comment",post_url=self.url)
        self.comment_hrefs=[self.link]
        with self.assertRaisesRegex(RuntimeError,"โพสต์เดิม"):self.perform()
        self.article.evaluate.assert_not_called()
        self.comment_box.fill.assert_not_called()

    def test_confirmed_receipt_is_never_overwritten(self):
        self.marked=True;self.post_hrefs=[self.link]
        existing=dict(at=1,post_url=self.url,affiliate=self.link,linkPlacement="caption")
        write(self.folder/"publication-receipt.json",existing)
        self.assertEqual(self.perform()["stage"],"done")
        self.assertEqual(read(self.folder/"publication-receipt.json"),existing)

    def test_external_or_profile_link_cannot_be_a_post_receipt(self):
        self.marked=True;self.post_hrefs=[self.link]
        for url in ["https://outside.example/posts/456","https://www.facebook.com/profile.php?id=123","//outside.example/posts/456"]:
            self.permalinks.first.get_attribute.return_value=url
            with self.subTest(url=url):
                with self.assertRaises(RuntimeError):self.perform()
        self.submit.click.assert_not_called()


if __name__=="__main__":unittest.main()
