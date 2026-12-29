from contextlib import nullcontext
import tempfile
import unittest
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

from meta_clip10 import media, meta_page, overlay, reference_style, rules, titles, video
from meta_clip10.pipeline import NeedsConfirm, Pipeline
from meta_clip10.store import ClipError, Store
from meta_clip10.video import _result_of, compose, prepare
from template_catalog import validate


class ReferenceStyleTest(unittest.TestCase):
    def test_reuse_brief_in_worker_without_sending_example_as_product(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            asset = "ast_" + "a"*24
            cfg = dict(exampleAssetId=asset, seconds=30)
            center = Mock(credentials=None)
            center.account.return_value = "account"
            center.items.return_value = [dict(payload=dict(video=cfg), id="id")]
            center.store.dir.return_value = home
            directory = home / "video-guides" / asset
            directory.mkdir(parents=True)
            (directory / "frames.jpg").write_bytes(b"example")
            brief = dict(cast="man and mascot", composition="left and right",
                         movement="points", graphics="white and yellow")
            ask = Mock(side_effect=[brief, "plan1", "plan2"])
            plan = reference_style.planner(ask, center, dict(video=cfg, name="Mascot"), None)
            self.assertEqual(plan({}, home), "plan1")
            self.assertEqual(plan({}, home), "plan2")
            self.assertEqual(ask.call_count, 3)
            self.assertEqual(ask.call_args_list[0].args[2], [home / "template-frames.jpg"])
            self.assertEqual(ask.call_args.args[2], [home / "reference.jpg"])
            self.assertEqual(ask.call_args.args[0]["referenceGuide"], brief)
            self.assertEqual(ask.call_args.args[0]["templateName"], "Mascot")
            center.video_example.assert_not_called()

    def test_asset_change_cannot_poison_previous_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            cfg = dict(exampleAssetId="ast_"+"a"*24)
            center = Mock()
            center.account.return_value = "account"
            center.store.dir.return_value = home
            center.items.return_value = [dict(payload=dict(video=cfg), id="id")]
            center.item.return_value = dict(payload=dict(video={}), id="id")
            with patch.object(reference_style, "extract") as extract:
                reference_style.warm(center, cfg, None)
                extract.assert_not_called()
            self.assertFalse((home / "video-guides").exists())

    def test_poster_is_secondary_and_only_for_matching_asset(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            cfg = dict(exampleAssetId="ast_"+"a"*24)
            center = Mock(credentials=None)
            center.store.dir.return_value = home
            poster = home / "poster.jpg"
            poster.write_bytes(b"poster")
            center.preview_file.return_value = poster
            center.items.return_value = [dict(payload=dict(video=cfg), id="id")]
            ask = Mock()
            plan = reference_style.planner(ask, center, dict(video=cfg, captionGuide="guide"), None)
            plan({"task":"plan"}, home)
            self.assertEqual(ask.call_args.args[0]["captionGuide"], "guide")
            self.assertEqual(ask.call_args.args[2], [home / "reference.jpg", home / "template-poster.jpg"])
            center.items.return_value = []
            plan({"task":"plan"}, home)
            self.assertEqual(ask.call_args.args[2], [home / "reference.jpg"])

    def test_delivery_and_exact_colors_reach_meta_and_legacy_prompt_is_stable(self):
        answer = dict(image="host at table", continuity="same host and mascot", headline="เลือกยังไง",
                      subline="กระดาษรอง", caption="เลือกขนาดให้เหมาะ",
                      delivery="Thai on-camera lip sync, silent mascot", lettering="orange underline",
                      colors=dict(main="#FFFFFF", secondary="#FFDF00", outline="#000000"),
                      scenes=[dict(action="mascot points", speech="เลือกกระดาษรองที่มีขนาดพอดีกับตะกร้าหม้อทอดที่บ้านนะครับ",
                                   effects="golden arc", callouts=["ขอบจีบ"])])
        plan = video._validate_plan(answer, 1)
        job = dict(plan=plan, titleVersion=2)
        prompt = video._motion_prompt(job, 0, None)
        for phrase in (answer["delivery"], answer["lettering"], "#FFFFFF", "#FFDF00", "#000000",
                       "mascot points", "golden arc", "ขอบจีบ"):
            self.assertIn(phrase, prompt)
        self.assertNotIn("by second 9", prompt)
        self.assertNotIn("ขอบจีบ", video._motion_prompt(job, 0, "local"))
        self.assertIn("finished by second 9", video._motion_prompt(dict(job, titleVersion=1), 0, None))
        answer["scenes"][0]["callouts"] = ["ส่งฟรี"]
        with self.assertRaises(ClipError):
            video._validate_plan(answer, 1)

    def test_side_label_transcription_cannot_hide_unapproved_words(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            store = Store(folder)
            clip = folder / "clip.mp4"
            job = dict(id="b"*32, titleVersion=2, plan=dict(
                headline="เลือกยังไง", subline="กระดาษรอง", scenes=[dict(callouts=["ขอบจีบ"])]))
            host = Mock()
            for labels, expected in [(["ขอบจีบ"], "meta"), (["ขอบจืบ"], "invalid"),
                                     (["ขอบจีบ", "ลดราคา"], "invalid"), ([], "invalid")]:
                clip.write_bytes(str(labels).encode())
                host.review_titles.return_value = dict(state="title", lines=["เลือกยังไง","กระดาษรอง"],
                                                       callouts=labels)
                with patch.object(titles, "_sheets", return_value=[clip]):
                    self.assertEqual(titles.inspect_clip(host, None, job, store, clip, 0, None), expected)
                self.assertNotIn("ขอบจีบ", str(host.review_titles.call_args.args[0]))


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

    def test_only_fixed_copy_goes_into_title_direction(self):
        plan = dict(image="Product", continuity="same table", scenes=[dict(action="pan")],
                    headline="ชุดไหว้เจ้าที่", subline="จัดโต๊ะให้เป็นระเบียบ")
        titles.validate_directions(plan)
        first = titles.instruction(plan, True, None)
        self.assertIn(plan["headline"], first)
        self.assertIn(plan["subline"], first)
        self.assertIn("first frame already has this title", titles.instruction(plan, False, "meta"))
        self.assertNotIn(plan["headline"], titles.instruction(plan, False, "local"))
        plan["continuity"] += " วางพาดหัวสองบรรทัดในขั้นตอนตัดต่อ"
        with self.assertRaises(ClipError):
            titles.validate_directions(plan)
        self.assertTrue(rules.claim_problems("ชุดไหว้เจ้าที่ 6 ถ้วย", {"name": "ถาดไหว้ 5 ใบ/ชุด"}))

    def test_blind_title_readback_is_cached_and_must_match_every_word(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp))
            job = {"id": "1"*32, "plan": {"headline": "ชุดไหว้เจ้าที่", "subline": "จัดโต๊ะง่าย"}}
            clip = Path(temp) / "raw.mp4"
            clip.write_bytes(b"first")
            host = Mock()
            host.review_titles.return_value = {"state": "title", "lines": ["ชุดไหว้เจ้าที่", "จัดโต๊ะง่าย"]}
            with patch.object(titles, "_sheets", return_value=[clip]):
                def read(index, source):
                    return titles.inspect_clip(host, None, job, store, clip, index, source)
                self.assertEqual(read(0, None), "meta")
                self.assertNotIn("จัดโต๊ะง่าย", str(host.review_titles.call_args.args[0]))
                self.assertEqual(read(0, None), "meta")
                host.review_titles.assert_called_once()
                clip.write_bytes(b"incorrect")
                host.review_titles.return_value = {"state": "title", "lines": ["ชุดไหว้เจ้าที่", "จัดโต๊ะงาย"]}
                self.assertEqual(read(1, "meta"), "invalid")
                clip.write_bytes(b"absent")
                host.review_titles.return_value = {"state": "clear", "lines": []}
                self.assertEqual(read(1, "meta"), "invalid")
                self.assertEqual(read(1, "local"), "local")
                host.review_titles.return_value = {}
                with self.assertRaises(ClipError):
                    read(2, "meta")
                host.review_titles.return_value = {"state": "invalid", "lines": []}
                self.assertEqual(read(2, "meta"), "invalid")

    def test_generate_resumes_review_without_another_meta_turn(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            store = Store(folder / "video-state")
            plan = dict(image="demo", continuity="same table", headline="ถาดแดง", subline="จัดโต๊ะง่าย",
                        scenes=[dict(action="show", speech="จัดโต๊ะไหว้ด้วยถาดสีแดง")])
            job = dict(id="b"*32, plan=plan, titleVersion=1, ledger=[])
            store.save(job)
            reference = folder / "reference.jpg"
            reference.write_bytes(b"demo")
            host = Mock()
            host.review_titles.side_effect = [RuntimeError("offline"), {"state":"title", "lines":["ถาดแดง","จัดโต๊ะง่าย"]}]

            def turn(job, kind, key, prompt, files):
                request = dict(key=key, kind=kind, state="sent")
                job["ledger"].append(request)
                return (b"\xff\xd8\xffreference" if kind=="image" else b"video"), request

            def compose(tools, clips, title, output):
                self.assertIsNone(title)
                output.write_bytes(b"only Meta")

            with patch.object(Pipeline, "meta_turn", side_effect=turn) as send, \
                 patch.object(media, "probe", return_value={"width":720, "height":1280}), \
                 patch.object(media, "raw_review", return_value=(None, [], [])), \
                 patch.object(titles, "_sheets", return_value=[reference]), \
                 patch.object(overlay, "render") as render, patch.object(video, "compose", side_effect=compose):
                with self.assertRaisesRegex(RuntimeError, "offline"):
                    video.generate(host, folder, job, reference, folder / "clip.mp4")
                result = video.generate(host, folder, job, reference, folder / "clip.mp4")
                self.assertEqual(result.read_bytes(), b"only Meta")
                self.assertEqual(send.call_count, 2)
                self.assertEqual(store.load(job["id"])["titleSource"], "meta")
                render.assert_not_called()

    def test_clean_fallback_requires_two_first_scene_title_failures_and_no_labels(self):
        plan = dict(continuity="same table", headline="ถาดแดง", subline="จัดโต๊ะง่าย",
                    colors=dict(main="#FFFFFF", secondary="#FFDF00", outline="#000000", weight=900,
                                stroke=12, backing="none"), scenes=[dict(action="show", speech="ดูถาด")])
        job = dict(titleVersion=2, plan=plan, ledger=[])
        image = Mock()
        image.read_bytes.return_value = b"first"
        original = video.digest(0, b"first", video._motion_prompt(job, 0, None))
        failed = dict(key=original, state="invalid", titleError="wrong title")
        job["ledger"].append(failed)
        self.assertIsNone(video._initial_title_source(job, image))
        job["ledger"].append(dict(key=original, state="sent"))
        self.assertIsNone(video._initial_title_source(job, image))
        job["ledger"][1] = dict(failed)
        self.assertEqual(video._initial_title_source(job, image), "local")
        clean = video.digest(0, b"first", video._motion_prompt(job, 0, "local"))
        self.assertNotEqual(clean, original)
        job["ledger"].append(dict(key=clean, state="sent"))
        self.assertEqual(video._initial_title_source(job, image), "local")
        plan["scenes"].append(dict(action="show", speech="ดูถาด", callouts=["ขอบมน"]))
        self.assertIsNone(video._initial_title_source(job, image))
        job["titleVersion"] = 1
        self.assertIsNone(video._initial_title_source(job, image))

    def test_disappearing_title_retries_only_that_scene_and_never_composes_mixed_clip(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            store = Store(folder / "video-state")
            plan = dict(image="demo", continuity="same table", headline="ถาดแดง", subline="จัดโต๊ะง่าย",
                        scenes=[dict(action=action, speech="ดูถาด") for action in ("lift", "lower")])
            job = dict(id="a"*32, plan=plan, titleVersion=1, ledger=[])
            store.save(job)
            reference = folder / "reference.jpg"
            reference.write_bytes(b"demo")
            host = Mock()
            host.review_titles.side_effect = [{"state":"title", "lines":["ถาดแดง","จัดโต๊ะง่าย"]},
                                              {"state":"clear", "lines":[]}, {"state":"invalid", "lines":[]}]

            def turn(job, kind, key, prompt, files):
                request = dict(key=key, kind=kind, state="sent")
                job["ledger"].append(request)
                data = b"\xff\xd8\xffimage" if kind == "image" else str(len(job["ledger"])).encode()
                return data, request

            def fake_frame(tools, *args):
                Path(args[-1]).write_bytes(b"last frame")

            with patch.object(Pipeline, "meta_turn", side_effect=turn) as send, \
                 patch.object(media, "probe", return_value={"width":720, "height":1280}), \
                 patch.object(media, "raw_review", return_value=(None, [], [])), \
                 patch.object(titles, "_sheets", return_value=[reference]), \
                 patch.object(video, "_run", side_effect=fake_frame), patch.object(video, "compose") as combine:
                for _ in range(2):
                    with self.assertRaisesRegex(ClipError, "ฉาก 2"):
                        video.generate(host, folder, job, reference, folder / "clip.mp4")
                self.assertEqual(send.call_count, 4)
                self.assertEqual(send.call_args_list[2].args[2], send.call_args_list[3].args[2])
                combine.assert_not_called()
                self.assertFalse((folder / "clip.mp4").exists())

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
            sample = folder / "without-extra-title.mp4"
            compose(tools, [clip], None, sample)
            self.assertEqual(media.probe(tools, sample)["duration"], 10)
            pixels = media._run(tools.ffmpeg, ["-v", "error", "-i", sample,
                "-frames:v", 1, "-vf", "crop=2:2:20:20", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            self.assertLess(max(pixels.stdout[:3])-min(pixels.stdout[:3]), 5)
            for at in (0, 15, 29.9):
                pixels = media._run(tools.ffmpeg, ["-v", "error", "-ss", at, "-i", final,
                    "-frames:v", 1, "-vf", "crop=2:2:20:20", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
                self.assertGreater(pixels.stdout[0], 200)
                self.assertGreater(pixels.stdout[1], 200)
                self.assertLess(pixels.stdout[2], 60)


class MetaRecoveryTests(unittest.TestCase):
    def test_navigation_during_meta_send_retries_reads_and_clicks_send_once(self):
        from playwright.sync_api import Error as BrowserError

        wait_for_page = BrowserError("Page.evaluate: Execution context was destroyed, most likely because of a navigation")
        ready = {"host": "www.meta.ai", "composer": True}
        tab = Mock(url=meta_page.META_URL)
        locators = {selector: Mock() for selector in ("a[href]", meta_page._COMPOSER, meta_page._SEND)}
        tab.locator.side_effect = locators.__getitem__
        page = meta_page.ChromeMetaPage(tab)
        tab.evaluate.side_effect = [wait_for_page, ready, {"typed": "Test prompt"}, wait_for_page, {"typed": ""}]
        history = tab.locator("a[href]").evaluate_all
        history.side_effect = [wait_for_page, []]
        send = tab.locator(meta_page._SEND).first

        def navigate_to_chat():
            tab.url = meta_page.META_URL + "prompt/saved"

        send.click.side_effect = navigate_to_chat
        with patch.object(meta_page.time, "sleep"):
            page.open()
            page.send("Test prompt")

        self.assertEqual(page.chat(), meta_page.META_URL + "prompt/saved")
        send.click.assert_called_once_with()
        tab.keyboard.insert_text.assert_called_once_with("Test prompt")
        self.assertEqual(history.call_count, 2)
        self.assertEqual(tab.evaluate.call_count, 5)

    def test_closed_tab_error_is_not_retried(self):
        from playwright.sync_api import Error as BrowserError

        read = Mock(side_effect=BrowserError("Target page, context or browser has been closed"))
        with self.assertRaises(BrowserError):
            meta_page.ChromeMetaPage._read_after_navigation(read)
        read.assert_called_once_with()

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
