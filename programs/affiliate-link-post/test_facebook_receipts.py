"""Receipt selection uses disposable DOM fixtures and never contacts Facebook."""
import base64
import ast
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import urlencode

from facebook_pages import switch_page
from providers import prepare_video_post
from facebook_receipts import (
    READ_POSTS, DIAGNOSTIC_JS, capture_publication_hint, choose_candidate, create_response_url,
    find_existing_post, post_url, read_hint, profile_aliases, record_scan, wait_for_create_response, comment_textbox,
    affiliate_link_matches,
)


class FacebookReceiptTests(unittest.TestCase):
    def setUp(self):
        self.marker = "#ref12345678"
        self.caption = "แนะนำกล่องสำหรับจัดครัว"
        self.page_id = "1234567890123"
        self.url = "https://www.facebook.com/" + self.page_id + "/posts/9876543210123"
        self.item = dict(text=self.caption + "\n\n" + self.marker, author=self.page_id,
                         url=self.url, hasImage=True, tag="fixture")

    def test_reel_receipt_requires_video_identity_and_exact_marker(self):
        reel="https://www.facebook.com/reel/9876543210123?ref=share"
        footage={**self.item,"url":reel,"hasImage":False,"hasVideo":True}
        self.assertEqual(choose_candidate([footage],self.page_id,self.marker,self.caption,
                                          video=True)["url"],reel.split("?")[0])
        self.assertIsNone(choose_candidate([footage],self.page_id,self.marker,self.caption))
        self.assertIsNone(choose_candidate([{**footage,"hasVideo":False,"hasImage":True}],
                                           self.page_id,self.marker,self.caption,video=True))
        self.assertIsNone(choose_candidate([{**footage,"author":"222","hasVideo":True}],
                                           self.page_id,self.marker,self.caption,video=True))

    def test_affiliate_readback_accepts_facebook_click_tracking_only(self):
        link = "https://app.thaimart.com/p/zRJXGW8r"
        tracked = link + "?fbclid=facebook-click-id"
        for href in (link, tracked, "https://l.facebook.com/l.php?" + urlencode({"u": tracked, "h": "signature"})):
            with self.subTest(href=href):
                self.assertTrue(affiliate_link_matches(href, link))
        attributed = link + "?affiliate=our-id&offer=1"
        tracked = link + "?offer=1&fbclid=click-id&affiliate=our-id"
        self.assertTrue(affiliate_link_matches(tracked, attributed))
        self.assertFalse(affiliate_link_matches(tracked, link))
        self.assertFalse(affiliate_link_matches(link + "?affiliate=other-id&offer=1", attributed))

    def test_affiliate_readback_rejects_wrong_targets_and_ambiguous_redirects(self):
        link = "https://app.thaimart.com/p/zRJXGW8r"
        for href in (
                "https://app.thaimart.com/p/another?fbclid=click-id",
                "https://app.thaimart.com/p/zrjxgw8r",
                link + "?redirect=another", link + "#other",
                "http://app.thaimart.com/p/zRJXGW8r",
                "https://user@app.thaimart.com/p/zRJXGW8r",
                "https://app.thaimart.com:8443/p/zRJXGW8r",
                "https://app.thaimart.com:invalid/p/zRJXGW8r",
                "https://outside.example/l.php?" + urlencode({"u": link}),
                "https://l.facebook.com/other?" + urlencode({"u": link}),
                "https://user@l.facebook.com/l.php?" + urlencode({"u": link}),
                "https://l.facebook.com:8443/l.php?" + urlencode({"u": link}),
                "https://l.facebook.com/l.php?" + urlencode({"u": [link, link]}, doseq=True),
                "https://l.facebook.com/l.php?" + urlencode({"u": ["", link]}, doseq=True),
                "https://l.facebook.com/l.php?" + urlencode({"u": [link, ""]}, doseq=True),
                None, "not-a-url"):
            with self.subTest(href=href):
                self.assertFalse(affiliate_link_matches(href, link))
        self.assertFalse(affiliate_link_matches(link, "https://outside.example/p/zRJXGW8r"))

    def test_unique_candidate_requires_caption_marker_author_photo_and_url(self):
        self.assertEqual(choose_candidate([self.item], self.page_id, self.marker, self.caption)["url"], self.url)
        for changes in (dict(author="another-page"), dict(text=self.caption),
                        dict(text="unrelated " + self.marker), dict(text=self.item["text"] + "extra"),
                        dict(hasImage=False), dict(url="https://outside.example/posts/1")):
            with self.subTest(changes=changes):
                self.assertIsNone(choose_candidate([{**self.item, **changes}], self.page_id, self.marker, self.caption))

    def test_marker_in_comment_or_prefix_cannot_prove_our_post(self):
        for text in (self.caption + " " + self.marker + "0", self.caption + " x" + self.marker):
            self.assertIsNone(choose_candidate([{**self.item, "text": text}],
                                              self.page_id, self.marker, self.caption))

    def test_tracking_deduplicated_but_two_distinct_posts_rejected(self):
        duplicate = {**self.item, "url": self.url + "?__cft__=tracking"}
        self.assertEqual(choose_candidate([self.item, duplicate], self.page_id, self.marker, self.caption)["url"], self.url)
        with self.assertRaisesRegex(RuntimeError, "มากกว่าหนึ่ง"):
            choose_candidate([self.item, {**self.item, "url": self.url + "1"}],
                             self.page_id, self.marker, self.caption)

    def test_profile_aliases_only_accept_bound_page_urls(self):
        page = MagicMock()
        page.evaluate.return_value = [
            "https://www.facebook.com/profile.php?id=" + self.page_id,
            "https://www.facebook.com/Kitchen.Page",
            "https://www.facebook.com/999999999",
            "https://www.facebook.com/Kitchen.Page/posts/987654321",
            "https://outside.example/Other.Page",
            "https://www.facebook.com/settings",
        ]
        self.assertEqual(profile_aliases(page, self.page_id), sorted([self.page_id, "Kitchen.Page"]))

    def test_links_require_same_numeric_page_and_valid_post(self):
        for url in ("https://www.facebook.com/other", "https://user@www.facebook.com/123/posts/456",
                    "https://www.facebook.com:8443/123/posts/456", "https://outside.example/123/posts/456",
                    "https://www.facebook.com/999999999/posts/1234",
                    "https://www.facebook.com/story.php?id=9999&story_fbid=1234"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                post_url(url, self.page_id)
        self.assertEqual(post_url("/photo.php?fbid=987654321&set=a.123", self.page_id),
                         "https://www.facebook.com/photo.php?fbid=987654321")

    def test_readback_must_confirm_candidate_at_permalink(self):
        page = MagicMock()
        page.evaluate.side_effect = [[self.item], []]
        check = MagicMock()
        with self.assertRaisesRegex(RuntimeError, "ลิงก์โพสต์"):
            find_existing_post(page, self.page_id, self.marker, self.caption, check)
        page.goto.assert_called_once_with(self.url, wait_until="domcontentloaded")

    def test_poll_then_verify_without_any_submit(self):
        page = MagicMock()
        # The extra read follows an expansion pass, then direct permalink read-back.
        page.evaluate.side_effect = [[], [self.item], [self.item]]
        page.locator.return_value.get_by_role.return_value.count.return_value = 0
        page.locator.return_value.count.return_value = 1
        root, url = find_existing_post(page, self.page_id, self.marker, self.caption, MagicMock())
        self.assertEqual(url, self.url)
        self.assertIs(root, page.locator.return_value)
        page.get_by_role.assert_not_called()
        root.fill.assert_not_called()

    def test_create_response_uses_story_create_id_and_matches_encoded_author(self):
        token = base64.b64encode(("S:_I" + self.page_id + ":9876543210123").encode()).decode()
        payload = {"data": {"story_create": {"post_id": None, "story_id": token}}}
        self.assertEqual(create_response_url(json.dumps(payload), self.page_id), self.url)
        self.assertIsNone(create_response_url(json.dumps(payload), "999999999"))
        for payload in ({"data": {"viewer": {"id": "9876543210123"}}},
                        {"data": {"story_create": {"post_id": "9999_9876543210123"}}},
                        {"errors": [{"id": "9876543210123"}]}):
            self.assertIsNone(create_response_url(json.dumps(payload), self.page_id))

    def test_create_response_ambiguity_cannot_produce_receipt(self):
        body = "\n".join(json.dumps({"data": {"story_create": {"post_id": post}}})
                         for post in ("9876543210123", "9876543210124"))
        with self.assertRaises(ValueError):
            create_response_url(body, self.page_id)

    def test_only_matching_create_request_can_persist_a_hint(self):
        for actor, message, should_save in (
                (self.page_id, self.item["text"], True),
                ("9999999", self.item["text"], False),
                (self.page_id, "another message", False)):
            with self.subTest(actor=actor, message=message), TemporaryDirectory() as temp:
                page = MagicMock()
                response = MagicMock(url="https://www.facebook.com/api/graphql/")
                response.request.url = response.url
                response.status = 200
                response.request.post_data = urlencode({
                    "fb_api_req_friendly_name": "ComposerStoryCreateMutation",
                    "variables": json.dumps({"input": {"actor_id": actor, "message": {"text": message}}})})
                response.text.return_value = json.dumps({"data": {"story_create": {"post_id": "9876543210123"}}})
                with capture_publication_hint(page, temp, "task", self.page_id, self.marker, self.caption):
                    listener = page.on.call_args.args[1]
                    listener(response)
                path = Path(temp) / "publication-hint.json"
                self.assertEqual(path.exists(), should_save)
                self.assertFalse((Path(temp) / "publication-receipt.json").exists())
                if should_save:
                    self.assertEqual(read_hint(temp, "task", self.page_id, self.marker), self.url)
                    with self.assertRaises(RuntimeError):
                        read_hint(temp, "other-task", self.page_id, self.marker)
                self.assertEqual(page.remove_listener.call_count, 2)

    def test_conflicting_create_responses_preserve_first_hint_and_block_confirmation(self):
        with TemporaryDirectory() as temp:
            page = MagicMock()
            response = MagicMock(url="https://www.facebook.com/api/graphql/")
            response.request.url = response.url
            response.status = 200
            response.request.post_data = urlencode({
                "fb_api_req_friendly_name": "ComposerStoryCreateMutation",
                "variables": json.dumps({"input": {"actor_id": self.page_id,
                                                   "message": {"text": self.item["text"]}}})})
            with capture_publication_hint(page, temp, "task", self.page_id, self.marker, self.caption):
                listener = page.on.call_args.args[1]
                for identity in ("9876543210123", "9876543210124"):
                    response.text.return_value = json.dumps({"data": {"story_create": {"post_id": identity}}})
                    listener(response)
            hint = json.loads((Path(temp) / "publication-hint.json").read_text(encoding="utf-8"))
            self.assertEqual(hint["post_url"], self.url)
            self.assertEqual(len(hint["post_urls"]), 2)
            with self.assertRaisesRegex(RuntimeError, "มากกว่าหนึ่ง"):
                read_hint(temp, "task", self.page_id, self.marker)

    def test_diagnostic_snapshots_preserve_start_and_final_and_never_create_receipt(self):
        with TemporaryDirectory() as temp:
            page = MagicMock(url="https://www.facebook.com/profile.php?id=" + self.page_id)
            page.evaluate.return_value = {"counts": {"message": 1}, "messages": [{"text": "Fixture caption"}]}
            record_scan(page, temp, "task", self.marker, "start")
            record_scan(page, temp, "task", self.marker, "after-expand-1", {"clicked": 2})
            record_scan(page, temp, "task", self.marker, "final", reason="not found")
            diagnostic = json.loads((Path(temp) / "publication-check.json").read_text(encoding="utf-8"))
            self.assertEqual([item["phase"] for item in diagnostic["snapshots"]],
                             ["start", "after-expand-1", "final"])
            self.assertEqual(diagnostic["snapshots"][1]["actions"]["clicked"], 2)
            self.assertEqual(diagnostic["reason"], "not found")
            self.assertFalse((Path(temp) / "publication-receipt.json").exists())
            self.assertEqual([Path(call.kwargs["path"]).name for call in page.screenshot.call_args_list],
                             ["publication-check-start.png", "publication-check.png"])
            record_scan(page, temp, "task", self.marker, "start")
            diagnostic = json.loads((Path(temp) / "publication-check.json").read_text(encoding="utf-8"))
            self.assertEqual(len(diagnostic["snapshots"]), 1)

    def test_capture_wait_allows_delayed_create_response_and_has_a_deadline(self):
        page = MagicMock()
        state = {"scopedResponse": False}
        polls = []
        def delayed(_):
            polls.append(1)
            if len(polls) == 12:
                state["scopedResponse"] = True
        page.wait_for_timeout.side_effect = delayed
        with patch("facebook_receipts.time.monotonic", side_effect=range(100)):
            wait_for_create_response(page, state)
        self.assertEqual(len(polls), 12)
        self.assertTrue(state["scopedResponse"])
        page.wait_for_timeout.reset_mock()
        page.wait_for_timeout.side_effect = None
        with patch("facebook_receipts.time.monotonic", side_effect=[0, 1, 44, 45]):
            wait_for_create_response(page, {"scopedResponse": False})
        self.assertEqual(page.wait_for_timeout.call_count, 2)

    def test_network_diagnostic_retains_only_scoped_service_error_and_no_request_credentials(self):
        with TemporaryDirectory() as temp:
            page = MagicMock()
            response = MagicMock(url="https://www.facebook.com/api/graphql/")
            response.request.url = response.url
            response.status = 200
            response.request.headers = {"Cookie": "private-cookie"}
            response.request.post_data = urlencode({
                "fb_api_req_friendly_name": "ComposerStoryCreateMutation", "fb_dtsg": "private-token",
                "variables": json.dumps({"input": {"actor_id": self.page_id,
                                                   "message": {"text": self.item["text"]}}})})
            response.text.return_value = json.dumps({"errors": [{"message": "Upload has not finished", "code": 500}]})
            with capture_publication_hint(page, temp, "task", self.page_id, self.marker, self.caption) as state:
                listener = page.on.call_args.args[1]
                listener(response)
            raw = (Path(temp) / "publication-network.json").read_text(encoding="utf-8")
            self.assertNotIn("private-cookie", raw)
            self.assertNotIn("private-token", raw)
            self.assertIn("Upload has not finished", raw)
            self.assertTrue(state["scopedResponse"])
            self.assertFalse((Path(temp) / "publication-hint.json").exists())

    def test_comment_composer_fallback_requires_one_verified_post_in_its_dialog(self):
        post = MagicMock()
        post.get_by_role.return_value.count.return_value = 0
        dialog = post.locator.return_value
        dialog.count.return_value = 1
        dialog.locator.return_value.count.return_value = 1
        dialog.get_by_role.return_value.count.return_value = 1
        self.assertIs(comment_textbox(post), dialog.get_by_role.return_value.first)
        for posts in (0, 2):
            dialog.locator.return_value.count.return_value = posts
            with self.subTest(posts=posts), self.assertRaisesRegex(RuntimeError, "ระบุช่อง"):
                comment_textbox(post)


@unittest.skipUnless(os.environ.get("AFFILIATE_DOM_TEST") == "1", "Opt in to offline Chrome DOM fixtures")
class FacebookReceiptDomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import start
        from playwright.sync_api import sync_playwright
        from PIL import Image
        cls.runtime = sync_playwright().start()
        cls.browser = cls.runtime.chromium.launch(
            executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",
            headless=True, args=["--no-proxy-server", "--disable-background-networking"])
        cls.context = cls.browser.new_context()
        cls.context.route("**/*", lambda route: route.abort())
        buffer = BytesIO()
        Image.new("RGB", (200, 200), "red").save(buffer, format="PNG")
        cls.image = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
        tree = ast.parse((Path(__file__).parent / "providers.py").read_text(encoding="utf-8-sig"))
        function = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "affiliate_visible")
        cls.classify_links = function.body[0].value.args[0].value

    @classmethod
    def tearDownClass(cls):
        cls.context.close()
        cls.browser.close()
        cls.runtime.stop()

    def setUp(self):
        self.page = self.context.new_page()
        self.page_id = "1234567890123"
        self.marker = "#ref12345678"
        self.caption = "Example product caption"
        self.affiliate = "https://app.thaimart.com/p/product1"

    def tearDown(self):
        self.page.close()

    def test_video_uses_composers_button_instead_of_first_file_input(self):
        self.page.set_content("""
        <div role="dialog">
          <input type="file" accept="image/*" id="wrong" hidden>
          <input type="file" accept="video/*" id="clip" hidden>
          <button id="add-clip" hidden onclick="document.querySelector('#clip').click()">เพิ่มรูปภาพหรือวิดีโอ หรือลากแล้ววาง</button>
          <div id="reel"></div>
        </div>
        <script>
          setTimeout(() => { document.querySelector('#add-clip').hidden = false; }, 700);
          document.querySelector('#clip').onchange = () => {
            setTimeout(() => {
              const reel = document.querySelector('#reel');
              reel.innerHTML = '<textarea aria-label="อธิบายคลิป Reels ของคุณ..."></textarea>' +
                '<video src="data:video/mp4,fixture" width="300" height="500"></video>' +
                '<button aria-label="ลบวิดีโอออก"></button>' +
                '<button onclick="window.sent=true">โพสต์</button>';
              Object.defineProperty(reel.querySelector('video'), 'readyState', {value: 4});
            }, 500);
          };
        </script>""")
        with TemporaryDirectory() as folder:
            clip=Path(folder)/"clip.mp4"
            clip.write_bytes(b"offline file chooser fixture")
            button=prepare_video_post(self.page,self.page.get_by_role("dialog"),clip,self.caption+"\n\n"+self.marker,timeout=8)
        self.assertTrue(button.is_enabled())
        self.assertFalse(self.page.evaluate("!!window.sent"))
        self.assertIn(self.marker,self.page.locator('#reel textarea').input_value())
        self.assertEqual(self.page.locator("#wrong").evaluate("el=>el.files.length"),0)
        self.assertEqual(self.page.locator("#clip").evaluate("el=>el.files[0].name"),"clip.mp4")

    def test_video_post_keeps_evidence_in_the_matching_post(self):
        html=f"""<main role="main"><article role="article">
          <a href="https://www.facebook.com/profile.php?id={self.page_id}">Page</a>
          <p data-testid="post_message">{self.caption} {self.marker}</p>
          <a href="https://www.facebook.com/reel/9876543210123">Video</a>
          <video width="320" height="240" controls></video>
        </article></main>"""
        self.page.set_content(html)
        query={"pageId":self.page_id,"marker":self.marker,"video":True}
        posts=self.page.evaluate(READ_POSTS,query)
        self.assertIsNotNone(choose_candidate(posts,self.page_id,self.marker,self.caption,video=True))
        self.page.locator("video").evaluate("v=>v.remove()")
        posts=self.page.evaluate(READ_POSTS,query)
        self.assertIsNone(choose_candidate(posts,self.page_id,self.marker,self.caption,video=True))

    def test_reel_permalink_requires_scoped_caption_and_owner(self):
        from facebook_receipts import READ_REEL
        url="https://www.facebook.com/reel/9876543210123"
        html=f"""<div data-video-id="9876543210123">
            <video width="320" height="240" controls></video>
            <a href="https://www.facebook.com/profile.php?id={self.page_id}">Page</a>
            <p dir="auto">{self.caption} {self.marker}</p>
            <article role="article"><p dir="auto">Comment {self.marker}</p></article>
        </div>"""
        self.page.route(url, lambda route: route.fulfill(content_type="text/html", body=html))
        self.page.goto(url)
        query={"pageId":self.page_id,"marker":self.marker}
        def candidate():
            return choose_candidate(self.page.evaluate(READ_REEL,query),self.page_id,self.marker,self.caption,video=True)
        self.assertEqual(candidate()["url"],url)
        self.page.locator('div > p').evaluate("(p) => p.remove()")
        self.assertIsNone(candidate())
        self.page.locator('article').evaluate("(a,label) => a.innerText = label",self.caption+" "+self.marker)
        self.assertIsNone(candidate())

    def test_reel_comments_open_only_from_the_verified_reel_button(self):
        from facebook_receipts import reel_comment_links, reel_comment_panel
        url="https://www.facebook.com/reel/9876543210123"
        html=f"""<main>
          <div><div id="verified" data-video-id="9876543210123"></div>
            <div data-pagelet="ReelsUFIBar"><button onclick="openPanel()">แสดงความคิดเห็น</button></div>
          </div>
          <div><div data-video-id="9876543210124"></div>
            <div data-pagelet="ReelsUFIBar"><button onclick="window.wrong=true">แสดงความคิดเห็น</button></div>
          </div>
          <aside role="complementary"><div data-pagelet="ReelsCommentSection" hidden>
            <textarea aria-label="แสดงความคิดเห็นในชื่อ เพจ"></textarea>
            <article role="article"><a href="https://www.facebook.com/profile.php?id={self.page_id}">Page</a>
                <a href="{self.affiliate}">Link</a></article>
            <article role="article"><a href="https://www.facebook.com/profile.php?id={self.page_id}">Page</a>
                <a href="{url}?comment_id=client%3A123">Sending</a><a href="https://example.com/pending">Pending</a></article>
            <article role="article"><a href="https://www.facebook.com/profile.php?id=99">Someone else</a>
                <a href="https://example.com/other">Other link</a></article>
          </div></aside>
          <script>function openPanel(){{
            const panel=document.querySelector('[data-pagelet=ReelsCommentSection]');
            panel.hidden=!panel.hidden;
          }}</script>
        </main>"""
        self.page.route(url,lambda route:route.fulfill(content_type="text/html; charset=utf-8",body=html))
        self.page.goto(url)
        panel,box=reel_comment_panel(self.page,self.page.locator('#verified'))
        self.assertTrue(box.is_visible())
        self.assertFalse(self.page.evaluate("!!window.wrong"))
        links=reel_comment_links(panel,[self.page_id])
        self.assertIn(self.affiliate,links)
        self.assertNotIn("https://example.com/pending",links)
        self.assertNotIn("https://example.com/other",links)

    def switch_fixture(self, html, extra_pages=()):
        url = "https://www.facebook.com/profile.php?id=" + self.page_id
        self.page.route(url, lambda route: route.fulfill(content_type="text/html; charset=utf-8", body=html))
        self.page.goto(url)
        pages = [dict(id=self.page_id, name="Example (1)?"), *extra_pages]
        switch_page(self.page, pages, self.page_id,
                    lambda: self.page.evaluate("window.active === true"), lambda page: None)

    def test_delayed_switch_and_dialog_await_identity_not_button(self):
        self.switch_fixture("""
            <main><article><button onclick="window.wrong=true">Switch Now</button></article>
            <button hidden id="switcher" onclick="document.querySelector('dialog').showModal()">สลับเลย</button>
            </main>
            <dialog role="dialog"><button onclick="this.disabled=true; setTimeout(()=>window.active=true,2700)">สลับ</button></dialog>
            <script>setTimeout(()=>document.querySelector('#switcher').hidden=false,300)</script>""")
        self.assertFalse(self.page.evaluate("!!window.wrong"))

    def test_account_menu_expands_and_selects_only_exact_managed_name(self):
        self.switch_fixture("""
            <header><button aria-label="Your profile" onclick="document.querySelector('section').hidden=false">Me</button></header>
            <section hidden role="menu">
              <button onclick="document.querySelector('aside').hidden=false">ดูโปรไฟล์ทั้งหมด</button>
              <aside hidden><button role="menuitem" onclick="window.wrong=true">Example (1)? Extra</button>
              <button onclick="document.querySelector('#target').hidden=false">ดูโปรไฟล์เพิ่ม</button>
              <button hidden id="target" role="menuitem" aria-label="Example (1)?, 2 notifications"
                      onclick="window.active=true">Page</button></aside>
            </section>""")
        self.assertFalse(self.page.evaluate("!!window.wrong"))

    def test_managed_page_sidebar_uses_plain_thai_switch_button(self):
        self.switch_fixture("""
            <header><button aria-label="บัญชีของคุณ" onclick="window.wrong=true">Me</button></header>
            <nav aria-label="จัดการเพจ">
              <p>สลับไปใช้เพจ Example (1)? เพื่อดำเนินการเพิ่มเติม</p>
              <button onclick="document.querySelector('dialog').showModal()">สลับ</button>
            </nav>
            <main><article><button onclick="window.wrong=true">สลับ</button></article></main>
            <dialog role="dialog"><button onclick="window.active=true">สลับ</button></dialog>
        """)
        self.assertFalse(self.page.evaluate("!!window.wrong"))

    def test_account_menu_recognizes_thai_your_account_label(self):
        self.switch_fixture("""
            <header><button aria-label="บัญชีของคุณ"
                onclick="document.querySelector('[role=menu]').hidden=false">Me</button></header>
            <section hidden role="menu"><button onclick="window.active=true">สลับไปใช้ Example (1)?</button></section>
        """)

    def test_sidebar_switch_does_not_repeat_or_succeed_without_identity(self):
        with self.assertRaisesRegex(RuntimeError, "ยืนยันรหัสเพจ"):
            self.switch_fixture('''<aside><button
                onclick="window.clicks=(window.clicks||0)+1">Switch</button></aside>''')
        self.assertEqual(self.page.evaluate("window.clicks"), 1)

    def test_ambiguous_sidebar_switch_buttons_are_not_clicked(self):
        with self.assertRaisesRegex(RuntimeError, "ตัวเลือกสลับเพจซ้ำ"):
            self.switch_fixture('''<nav>
                <button onclick="window.wrong=true">สลับ</button>
                <button onclick="window.wrong=true">สลับ</button></nav>''')
        self.assertFalse(self.page.evaluate("!!window.wrong"))

    def test_ambiguous_managed_page_names_stop_before_menu(self):
        with self.assertRaisesRegex(RuntimeError,"ชื่อเพจ"):
            self.switch_fixture('<header><button onclick="window.wrong=true">Account</button></header>',
                                [dict(id="999",name="Example (1)?")])
        self.assertFalse(self.page.evaluate("!!window.wrong"))

    def test_switch_click_without_identity_is_never_success(self):
        with self.assertRaisesRegex(RuntimeError,"ยืนยันรหัสเพจ"):
            self.switch_fixture('<main><button onclick="window.clicks=(window.clicks||0)+1">Switch Now</button></main>')
        self.assertEqual(self.page.evaluate("window.clicks"), 1)

    def markup(self, author=None, role=True):
        author = author or self.page_id
        outer = '<div role="article">' if role else "<section>"
        close = "</div>" if role else "</section>"
        return ('<main role="main">' + outer + '<div class="story"><a href="https://www.facebook.com/' +
                author + '">Page author</a><a href="https://www.facebook.com/' + author +
                '/posts/9876543210123">Time</a><div data-ad-preview="message">' +
                self.caption + ' <a href="' + self.affiliate + '">Product</a> ' + self.marker +
                '</div><img width="200" src="' + self.image +
                '"></div><div role="article" aria-label="Comment by Stranger"><a href="https://other.example/comment">Comment</a></div>' +
                close + "</main>")

    def read(self, html, aliases=()):
        self.page.set_content(html)
        self.page.wait_for_function("() => [...document.images].every(image=>image.complete)")
        return choose_candidate(self.page.evaluate(READ_POSTS, {
            "pageId": self.page_id, "marker": self.marker, "aliases": aliases}),
            self.page_id, self.marker, self.caption)

    def test_inner_story_uses_post_scope_and_classifies_nested_comments(self):
        item = self.read(self.markup())
        self.assertIsNotNone(item)
        root = self.page.locator('[data-affiliate-receipt-root="' + item["tag"] + '"]')
        self.assertEqual(root.get_attribute("role"), "article")
        self.assertIn(self.affiliate, root.evaluate(self.classify_links, False))
        self.assertNotIn("https://other.example/comment", root.evaluate(self.classify_links, False))
        self.assertNotIn(self.affiliate, root.evaluate(self.classify_links, True))
        self.assertIn("https://other.example/comment", root.evaluate(self.classify_links, True))

    def test_post_without_role_article_keeps_own_links_separate_from_comments(self):
        item = self.read(self.markup(role=False))
        self.assertIsNotNone(item)
        root = self.page.locator('[data-affiliate-receipt-root="' + item["tag"] + '"]')
        self.assertEqual(root.get_attribute("role"), "main")
        self.assertIn(self.affiliate, root.evaluate(self.classify_links, False))
        self.assertNotIn(self.affiliate, root.evaluate(self.classify_links, True))

    def test_facebook_emoji_image_keeps_exact_caption_text(self):
        self.caption = "ราคา 1,290 บาท ✨ ใครกำลังหากระเป๋า"
        html = self.markup().replace("✨", '<img alt="✨" width="16" src="' + self.image + '">')
        item = self.read(html)
        self.assertIsNotNone(item)
        self.assertIn(self.caption, " ".join(item["text"].split()))
        diagnostic = self.page.evaluate(DIAGNOSTIC_JS, {"marker": self.marker})
        message = next(m for m in diagnostic["messages"] if m["hasMarker"])
        self.assertNotIn("✨", message["text"])
        self.assertIn("✨", message["textWithImages"])
        self.assertEqual(message["inlineImages"][0]["alt"], "✨")
        self.assertIsNone(self.read(html.replace('alt="✨"', 'alt="🚩"')))
        self.assertIsNone(self.read(html.replace("ใครกำลังหากระเป๋า", "สินค้าอื่น")))

    def test_only_alias_bound_from_page_profile_can_authorize_vanity_author(self):
        self.assertIsNone(self.read(self.markup(author="Kitchen.Page")))
        html = '<link rel="canonical" href="https://www.facebook.com/Kitchen.Page">' + self.markup(author="Kitchen.Page")
        self.page.set_content(html)
        aliases = profile_aliases(self.page, self.page_id)
        self.assertIsNotNone(self.read(html, aliases))
        self.assertIsNone(self.read(self.markup(author="Another.Page"), aliases))

    def test_comment_photo_cannot_stand_in_for_post_image(self):
        html = self.markup().replace('<img width="200" src="' + self.image + '">', "")
        html = html.replace("Comment</a>", 'Comment</a><img width="200" src="' + self.image + '">')
        self.assertIsNone(self.read(html))

    def test_diagnostic_distinguishes_selector_miss_and_div_expand_control(self):
        self.page.set_content('<main role="main"><p>' + self.caption + " " + self.marker +
                              '</p><div role="button">ดูเพิ่มเติม</div><div role="dialog">' +
                              '<div role="textbox">Pending caption</div><button>โพสต์</button></div></main>')
        snapshot = self.page.evaluate(DIAGNOSTIC_JS, {"marker": self.marker})
        self.assertEqual(snapshot["counts"]["visibleMessage"], 0)
        self.assertGreater(snapshot["counts"]["markerNodes"], 0)
        self.assertFalse(snapshot["markerNodes"][0]["insideMessage"])
        self.assertEqual(snapshot["expandButtons"][0]["tag"], "DIV")
        self.assertEqual(snapshot["dialogs"][0]["textboxes"], 1)
        self.assertIn("โพสต์", snapshot["dialogs"][0]["buttons"])

    def test_dialog_composer_sibling_belongs_to_only_verified_post(self):
        content = self.markup().removeprefix('<main role="main">').removesuffix("</main>")
        html = '<div role="dialog">' + content + '<div role="textbox" aria-label="Comment as Our Page"></div></div>'
        item = self.read(html)
        root = self.page.locator('[data-affiliate-receipt-root="' + item["tag"] + '"]')
        self.assertEqual(root.get_by_role("textbox").count(), 0)
        self.assertEqual(comment_textbox(root).get_attribute("aria-label"), "Comment as Our Page")
        self.page.set_content('<div role="dialog">' + content + content +
                              '<div role="textbox" aria-label="Comment as Our Page"></div></div>')
        self.page.wait_for_function("() => [...document.images].every(image=>image.complete)")
        self.page.evaluate(READ_POSTS, {"pageId": self.page_id, "marker": self.marker})
        root = self.page.locator("[data-affiliate-receipt-root]").first
        with self.assertRaisesRegex(RuntimeError, "ระบุช่อง"):
            comment_textbox(root)


if __name__ == "__main__":
    unittest.main()
