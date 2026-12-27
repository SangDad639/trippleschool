from contextlib import nullcontext
import tempfile
import unittest
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

from meta_clip10 import media, meta_page, overlay
from meta_clip10.pipeline import NeedsConfirm, Pipeline
from meta_clip10.store import Store
from meta_clip10.video import _result_of, compose, prepare
from template_catalog import validate


class VideoTemplateTest(unittest.TestCase):
    def test_plan_is_persisted_and_does_not_call_ai_twice(self):
        template = dict(seconds=30, systemPrompt="สาธิต", titleStyle="ขอบหนา", wordingStyle="เป็นกันเอง")
        plan = dict(
            headline="กระดาษรอง", subline="หม้อทอดไร้น้ำมัน",
            caption="เลือกกระดาษรองให้พอดีกับตะกร้าหม้อทอด",
            image="A realistic kitchen and the exact original product",
            continuity="Same hand and same package",
            scenes=[
                dict(speech="ใครใช้หม้อทอดแล้วเจอเศษติดตะกร้าบ้างครับ นี่คือกระดาษรองหม้อทอด", action="Show the packaging"),
                dict(speech="ขอบกระดาษเป็นจีบครับ วางลงตะกร้าแล้วกดขอบให้เข้าที่ก่อนใช้งาน", action="Show the rim"),
                dict(speech="ก่อนซื้อ ลองวัดก้นตะกร้าหม้อทอดที่บ้านก่อนนะครับ จะได้เลือกแผ่นรองพอดี", action="Show both items"),
            ],
        )
        with tempfile.TemporaryDirectory() as temp:
            job = prepare(temp, template, {"name": "กระดาษรอง"}, lambda req, _: plan)
            saved = prepare(temp, template, {"name": "กระดาษรอง"}, lambda *_: self.fail("requested twice"))
            self.assertEqual(job, saved)
            self.assertEqual(len(saved["plan"]["scenes"]), 3)

    def test_schema_and_overlay_reject_untrusted_style(self):
        config = dict(seconds=30, exampleAssetId="ast_"+"0"*24, systemPrompt="วิดีโอ",
                      titleStyle="สีเหลือง", wordingStyle="เป็นกันเอง")
        payload = dict(imagePrompt="สินค้าอ้างอิง", captionGuide="สั้น", video=config)
        validate._payload("affiliate-link-post", payload, "item", 3)
        with self.assertRaises(validate.InvalidCatalog):
            validate._payload("affiliate-link-post", payload, "item", 2)
        html = overlay.build_html(dict(headline="<script>", subline="หม้อทอด", poster={"main": "red;evil"}))
        self.assertNotIn("red;evil", html)
        self.assertIn("&lt;script&gt;", html)

    def test_compose_preserves_audio_and_exact_thirty_seconds(self):
        tools = media.find_tools()
        if not tools.ffmpeg or not tools.ffprobe:
            self.skipTest("FFmpeg required")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            clip, poster, final = (folder / name for name in ("clip.mp4", "poster.png", "final.mp4"))
            result = media._run(tools.ffmpeg, ["-y", "-loglevel", "error", "-f", "lavfi", "-i",
                "color=gray:s=270x480:r=24", "-f", "lavfi", "-i", "sine=frequency=300",
                "-t", 10, "-threads", 2, "-c:v", "libx264", "-c:a", "aac", clip])
            self.assertEqual(result.returncode, 0, result.stderr)
            result = media._run(tools.ffmpeg, ["-y", "-loglevel", "error", "-f", "lavfi", "-i",
                "color=black@0:s=1080x1920,format=rgba,drawbox=x=0:y=0:w=300:h=100:c=yellow:t=fill:replace=1",
                "-frames:v", 1, "-update", 1, poster])
            self.assertEqual(result.returncode, 0, result.stderr)
            compose(tools, [clip]*3, poster, final)
            info = media.probe(tools, final)
            self.assertEqual((info["width"], info["height"], info["duration"], info["audio"]), (1080, 1920, 30, True))
            for at in (0, 15, 29.9):
                pixels = media._run(tools.ffmpeg, ["-v", "error", "-ss", at, "-i", final,
                    "-frames:v", 1, "-vf", "crop=2:2:20:20", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
                self.assertGreater(pixels.stdout[0], 200)
                self.assertGreater(pixels.stdout[1], 200)
                self.assertLess(pixels.stdout[2], 60)


class MetaRecoveryTests(unittest.TestCase):
    def test_homepage_without_response_leaves_the_request_pending(self):
        browser=meta_page.ChromeMetaPage(SimpleNamespace(url=meta_page.META_URL))
        state=dict(images=[],videos=[],busy=False,reply="")
        clock=iter((0,1,150,200))
        with patch.object(browser,"_look",return_value=state), patch.object(meta_page.time,"sleep"), \
             patch.object(meta_page.time,"monotonic",side_effect=lambda:next(clock)):
            with self.assertRaises(meta_page.MetaPending):
                browser.wait("image",0,180)

    def test_only_one_exact_history_match_is_reopened(self):
        old = meta_page.META_URL+"prompt/older"
        wrong = meta_page.META_URL+"prompt/unrelated"
        right = meta_page.META_URL+"prompt/correct"
        tab = Mock(url=meta_page.META_URL)
        def navigate(url, **kwargs):
            tab.url=url
        tab.goto.side_effect=navigate
        browser=meta_page.ChromeMetaPage(tab)
        with patch.object(browser,"history_chats",return_value=[old,wrong,right]), \
             patch.object(browser,"open",side_effect=lambda chat: navigate(chat or meta_page.META_URL)), \
             patch.object(browser,"_matching_prompt",side_effect=lambda text: tab.url==right):
            self.assertEqual(browser.recover_chat("Exact submitted text",before=[old]),right)
            self.assertNotIn(old,[call.args[0] for call in tab.goto.call_args_list])
        navigate(meta_page.META_URL)
        with patch.object(browser,"history_chats",return_value=[right,wrong]), \
             patch.object(browser,"open",side_effect=lambda chat: navigate(chat or meta_page.META_URL)), \
             patch.object(browser,"_matching_prompt",return_value=True):
            self.assertIsNone(browser.recover_chat("Exact submitted text"))

    def test_chrome_recovers_a_split_spoken_line_and_opens_only_the_existing_clip(self):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            self.skipTest("Playwright is needed for the offline Chrome fixture")
        url=meta_page.META_URL+"prompt/scene-one"
        prompt="Create a vertical video. Thai speech: «สวัสดีครับ». Use the original reference."
        with sync_playwright() as runtime:
            try:
                browser=runtime.chromium.launch(channel="chrome",headless=True)
            except Error as exc:
                self.skipTest(f"Chrome is needed for the offline fixture: {exc}")
            try:
                tab=browser.new_page()
                methods=[]
                def route_page(route):
                    methods.append(route.request.method)
                    html='<nav><a href="/prompt/scene-one">Scene one</a></nav>'
                    html+='<div data-testid="composer-input" contenteditable="true" style="min-height:40px"></div>'
                    if route.request.url==url:
                        html+="""
                        <article aria-label="Your message"><div>
                        <span>Create a vertical video. Thai speech: </span><div>สวัสดีครับ</div>
                        <span>. Use the original reference.</span>
                        </div><time>Today</time></article>
                        <article aria-label="Meta AI response">
                        <button onclick="const v=document.createElement('video');
                          v.src='/existing-scene.mp4';
                          Object.defineProperty(v,'duration',{value:10});
                          this.replaceWith(v)">View video</button></article>
                        """
                    route.fulfill(content_type="text/html; charset=utf-8",body=html)
                tab.route("https://www.meta.ai/**",route_page)
                tab.goto(meta_page.META_URL)
                page=meta_page.ChromeMetaPage(tab)
                with patch.object(meta_page.time,"sleep"):
                    self.assertEqual(page.recover_chat(prompt),url)
                    self.assertEqual(page.wait("video",0,10),meta_page.META_URL+"existing-scene.mp4")
                self.assertTrue(methods and all(method=="GET" for method in methods))
            finally:
                browser.close()

    def test_existing_request_without_chat_is_recovered_and_never_resent(self):
        with tempfile.TemporaryDirectory() as temp:
            store=Store(Path(temp))
            known=meta_page.META_URL+"prompt/correct"
            page=Mock()
            page.look.return_value={"mine":1}
            page.recover_chat.return_value=known
            page.download.return_value=b"mp4"
            host=SimpleNamespace(errors=meta_page,meta_page=lambda _:nullcontext(page))
            pipeline=Pipeline(host,store,threading.RLock())
            old_notice="Meta AI ตอบโดยไม่ทำคลิป"
            request=dict(id="old",key="video-key",state="refused",chat=None,kind="video",mineBefore=0,
                         mediaBefore=0,looks=0,note=old_notice)
            job=dict(id="1"*32,ledger=[request])
            store.save(job)
            selected=_result_of(pipeline,job,"video-key","video","Exact submitted text",[],lambda _:None)
            self.assertEqual(selected.read_bytes(),b"mp4")
            self.assertEqual(len(job["ledger"]),1)
            self.assertEqual(store.load(job["id"])["ledger"][0]["state"],"done")
            self.assertEqual(request["chat"],known)
            self.assertEqual(request["note"],old_notice)
            page.send.assert_not_called()
            page.recover_chat.return_value=None
            with self.assertRaises(NeedsConfirm):
                pipeline.check_turn(job,dict(request,chat=None),"Missing request")
            page.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
