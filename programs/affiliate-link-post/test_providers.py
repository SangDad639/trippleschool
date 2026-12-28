import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from types import SimpleNamespace
from urllib.parse import urlencode
import chrome_session
from central_fixture import plant_library
from engine import Engine
from providers import CHROME, Provider, facebook_composer_dialog, facebook_publish_button, record_unsubmitted_publish, write, read

class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.engine=Engine(self.temp.name)
        self.provider=Provider(self.engine)
    def tearDown(self):
        self.engine.close();self.temp.cleanup()
    def simulate_login(self,url,text):
        account=self.engine.action(dict(action="account",service="tm",name="TM"))
        page=MagicMock(url=url)
        page.locator.return_value.inner_text.return_value=text
        page.goto.return_value.ok=True
        progress=[]
        runtime=MagicMock()
        runtime.chromium.connect_over_cdp.return_value.contexts[0].pages=[page]
        runtime.chromium.connect_over_cdp.return_value.is_connected.return_value=False
        manager=MagicMock()
        manager.__enter__.return_value=runtime
        module=SimpleNamespace(sync_playwright=lambda:manager,Error=RuntimeError)
        with patch("providers.open_login",return_value="http://127.0.0.1:9222"),patch.dict("sys.modules",{"playwright.sync_api":module}),patch("providers.time.sleep"):
            self.provider.connect(account,progress.append)
            self.assertEqual(progress[0],"login")
            runtime.chromium.connect_over_cdp.return_value.close.assert_not_called()
            if self.provider.thaimart_url(url) and "แก้ไขโปรไฟล์" in text:
                self.assertEqual(progress,["login","checking"])
            else:
                self.assertFalse(self.engine.snapshot()["accounts"][0]["connected"])
        return self.engine.snapshot()["accounts"][0]
    def test_detects_login_without_waiting_for_chrome_to_close(self):
        self.assertTrue(self.simulate_login("https://thaimart.com/profile","แก้ไขโปรไฟล์")["connected"])
    def test_signed_in_storefront_opens_profile_before_connecting(self):
        account=self.engine.action(dict(action="account",service="tm",name="TM"))
        page=MagicMock(url="https://thaimart.com/")
        page.locator.return_value.inner_text.return_value="THM7179602074 ร้านค้า"
        def go_to_profile(url,**kwargs):
            page.url=url
            page.locator.return_value.inner_text.return_value="THM7179602074 ออกจากระบบ"
        page.goto.side_effect=go_to_profile
        runtime=MagicMock()
        runtime.chromium.connect_over_cdp.return_value.contexts[0].pages=[page]
        manager=MagicMock()
        manager.__enter__.return_value=runtime
        module=SimpleNamespace(sync_playwright=lambda:manager,Error=RuntimeError)
        progress=[]
        with patch("providers.open_login",return_value="http://127.0.0.1:9222"),patch.dict("sys.modules",{"playwright.sync_api":module}):
            self.provider.connect(account,progress.append)
        page.goto.assert_called_once_with("https://thaimart.com/profile",wait_until="domcontentloaded",timeout=10000)
        self.assertEqual(progress,["login","checking"])
        self.assertTrue(self.engine.snapshot()["accounts"][0]["connected"])
    def test_login_redirect_not_connected(self):
        self.assertFalse(self.simulate_login("https://thaimart.com/login","ขอรหัสยืนยัน OTP")["connected"])
    def test_google_error_not_connected(self):
        self.assertFalse(self.simulate_login("https://accounts.google.com/profile","ออกจากระบบ")["connected"])
    def test_unrelated_tabs_are_not_read(self):
        page=MagicMock(url="https://claude.ai/login")
        self.assertFalse(self.provider.thaimart_authenticated(page))
        page.locator.assert_not_called()
    def test_guest_storefront_is_not_a_logged_in_account(self):
        page=MagicMock(url="https://thaimart.com/")
        page.locator.return_value.inner_text.return_value="ลงชื่อเข้าใช้ / สมัครสมาชิก คำสั่งซื้อของฉัน"
        self.assertFalse(self.provider.thaimart_authenticated(page))
        result=self.simulate_login("https://thaimart.com/","ลงชื่อเข้าใช้ / สมัครสมาชิก คำสั่งซื้อของฉัน")
        self.assertFalse(result["connected"])
    def test_facebook_composer_uses_dialog_containing_editor(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=CHROME,headless=True)
            try:
                page=browser.new_page()
                page.set_content('''<div role="dialog" aria-label="Other"><div role="textbox">Other</div></div>
                    <div role="dialog" aria-label="Create post">
                      <div role="dialog" aria-label="Create post header"><h2>Create post</h2></div>
                      <div role="textbox" contenteditable="true" aria-label="คุณกำลังคิดอะไรอยู่"></div>
                      <input type="file">
                    </div>''')
                dialog=facebook_composer_dialog(page)
                dialog.get_by_role("textbox",name="คุณกำลังคิดอะไรอยู่").fill("Test caption")
                self.assertEqual(dialog.get_attribute("aria-label"),"Create post")
                self.assertEqual(dialog.locator('input[type="file"]').count(),1)
            finally:
                browser.close()
    def test_facebook_publish_button_advances_without_submitting(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=CHROME,headless=True)
            try:
                page=browser.new_page()
                page.set_content('''<div role="dialog" aria-label="Create post">
                    <div role="dialog" aria-label="Create post header">Create post</div>
                    <div role="textbox" contenteditable="true" aria-label="คุณกำลังคิดอะไรอยู่"></div>
                    <button onclick="document.querySelector('#finish').hidden=false">ถัดไป</button>
                  </div>
                  <div id="finish" role="dialog" aria-label="Finish post" hidden>
                    <button onclick="document.body.dataset.submitted='yes'">โพสต์</button>
                  </div>''')
                button=facebook_publish_button(page,facebook_composer_dialog(page))
                self.assertEqual(button.inner_text(),"โพสต์")
                self.assertIsNone(page.locator("body").get_attribute("data-submitted"))
            finally:
                browser.close()
    def test_pre_submit_failure_keeps_attempt_and_requires_network_proof(self):
        import time
        task={"id":"a"*32,"row":"row-1","stage":"publish","config":{"page":"1234567890123"}}
        folder=Path(self.temp.name)/"tasks"/task["id"]
        marker=hashlib.sha256(task["id"].encode()).hexdigest()[:8]
        now=time.time()
        original={"at":now-30,"marker":marker,"linkPlacement":"comment"}
        network={"taskId":task["id"],"pageId":task["config"]["page"],"marker":"#ref"+marker,
                 "at":now,"scopedResponse":False,"events":[]}
        result={"kind":"technical","error":'Locator.click: Timeout 30000ms exceeded.\n'
                'Call log:\n  - waiting for get_by_role("dialog").first.get_by_role("button", '
                'name=re.compile(r"^(Post|โพสต์)$"))'}
        write(folder/"publish-attempt.json",original)
        write(folder/"publication-network.json",network)
        write(folder/"worker-result.json",result)
        record_unsubmitted_publish(folder,task)
        marked=read(folder/"publish-attempt.json")
        self.assertEqual(marked["marker"],marker)
        self.assertEqual(marked["preSubmitFailure"]["reason"],"post_button_not_found")
        write(folder/"publish-attempt.json",original)
        network["events"]=[{"phase":"request"}]
        write(folder/"publication-network.json",network)
        record_unsubmitted_publish(folder,task)
        self.assertEqual(read(folder/"publish-attempt.json"),original)
    def test_normal_chrome_flags_and_existing_profile(self):
        account=self.engine.action(dict(action="account",service="tm",name="TM"))
        folder=self.provider.folder(account)
        with patch("chrome_session.endpoint",return_value=None),patch("chrome_session.probe",return_value=("http://127.0.0.1:9222","ws://127.0.0.1:9222/devtools/browser/test")),patch("chrome_session.subprocess.Popen") as launch:
            self.assertEqual(chrome_session.open_login("chrome",folder,"https://thaimart.com/profile"),"http://127.0.0.1:9222")
            args=launch.call_args.args[0]
            self.assertIn("--user-data-dir="+str(folder.resolve()),args)
            self.assertIn("--remote-debugging-address=127.0.0.1",args)
            self.assertNotIn("--enable-automation",args)
            self.assertNotIn("--remote-debugging-port=0",args)
            launch.return_value.wait.assert_not_called()
    def test_pre_update_chrome_produces_actionable_error(self):
        account=self.engine.action(dict(action="account",service="tm",name="TM"))
        with patch("chrome_session.endpoint",return_value=None),patch("chrome_session.probe",return_value=None),patch("chrome_session.subprocess.Popen") as launch:
            launch.return_value.poll.return_value=0
            with self.assertRaisesRegex(RuntimeError,"รุ่นเดิม"):
                chrome_session.open_login("chrome",self.provider.folder(account),"https://thaimart.com/profile")
    def test_fresh_worker_failure_is_not_success(self):
        task=dict(id="a"*32,stage="creative")
        def fake_run(*args,**kwargs):
            write(Path(self.temp.name)/"tasks"/task["id"]/"worker-result.json",{"error":"quota","kind":"credit"})
            return type("Result",(),{"returncode":0})()
        with patch("providers.subprocess.run",side_effect=fake_run):
            with self.assertRaisesRegex(Exception,"quota"):
                self.provider.perform(task,self.engine.snapshot())
    def test_technical_handoff_stays_pending_if_cli_missing(self):
        task=dict(id="b"*32,stage="search")
        folder=Path(self.temp.name)/"tasks"/task["id"];folder.mkdir(parents=True)
        with patch("providers.shutil.which",return_value=None),patch.object(self.provider,"latest_thread",return_value=None):
            self.provider.incident(task,"RuntimeError")
        self.assertEqual(read(folder/"repair.json")["delivery"],"pending")
    def test_sent_incident_is_not_queued_again_after_code_changes(self):
        task=dict(id="b"*32,stage="publish")
        folder=Path(self.temp.name)/"tasks"/task["id"]
        original=dict(kind="ServiceError",stage="publish",version="old-code",delivery="sent",at=1)
        write(folder/"repair.json",original)
        with patch("providers.subprocess.run") as queue:
            self.provider.incident(task,"ServiceError")
        queue.assert_not_called()
        self.assertEqual(read(folder/"repair.json"),original)
    def test_resolve_incident_requires_matching_publication_and_comment_receipts(self):
        task=dict(id="b"*32,stage="done",post_url="https://www.facebook.com/123/posts/456",
                  affiliate="https://app.thaimart.com/p/product",config=dict(linkPlacement="comment"))
        folder=Path(self.temp.name)/"tasks"/task["id"]
        write(folder/"repair.json",dict(kind="ServiceError",stage="publish",delivery="sent"))
        receipt=dict(post_url=task["post_url"],affiliate=task["affiliate"])
        write(folder/"publication-receipt.json",receipt)
        self.provider.resolve_incident(task)
        self.assertNotIn("resolvedAt",read(folder/"repair.json"))
        write(folder/"comment-receipt.json",{**receipt,"affiliate":"https://app.thaimart.com/p/other"})
        self.provider.resolve_incident(task)
        self.assertNotIn("resolvedAt",read(folder/"repair.json"))
        write(folder/"comment-receipt.json",receipt)
        self.provider.resolve_incident(task)
        self.assertIn("resolvedAt",read(folder/"repair.json"))

    def test_page_switch_failure_records_diagnostic_without_sending_or_changing_receipts(self):
        task = dict(id="d"*32, stage="publish", affiliate="https://app.thaimart.com/p/zRJXGW8r",
                    config=dict(page="1234567890123", linkPlacement="comment"))
        folder = self.provider.root/"tasks"/task["id"]
        originals = {name: dict(at=123) for name in (
            "publish-attempt.json", "publication-receipt.json", "comment-attempt.json", "comment-receipt.json")}
        for name, value in originals.items():
            write(folder/name, value)
        original_bytes = {name: (folder/name).read_bytes() for name in originals}
        context, page = MagicMock(), MagicMock()
        context.cookies.return_value = [{"name": "c_user", "value": "owner"}]
        browser = MagicMock()
        browser.__enter__.return_value = context, page
        failure = RuntimeError("ยังสลับเพจไม่ได้ เพราะไม่พบเมนูบัญชี Facebook")
        with patch.object(self.provider, "browser", return_value=browser), patch("providers.check"), \
             patch("providers.switch_page", side_effect=failure), \
             patch("facebook_receipts.record_scan") as diagnostic, \
             patch("facebook_receipts.find_existing_post") as reconcile, \
             patch("providers.facebook_composer_dialog") as composer, \
             patch("providers.facebook_publish_button") as publish:
            with self.assertRaises(RuntimeError) as caught:
                self.provider.facebook(task, dict(owner="owner"), folder)
            self.assertIs(caught.exception, failure)
            self.assertEqual(diagnostic.call_args.args[4], "final")
            self.assertEqual(diagnostic.call_args.kwargs["reason"], "ยังสลับตัวตนเป็นเพจที่เลือกไม่ได้")
            diagnostic.assert_called_once()
            reconcile.assert_not_called()
            composer.assert_not_called()
            publish.assert_not_called()
        page.get_by_text.assert_not_called()
        page.get_by_role.assert_not_called()
        page.locator.assert_not_called()
        self.assertEqual({path.name for path in folder.iterdir()}, set(originals))
        for name, content in original_bytes.items():
            self.assertEqual((folder/name).read_bytes(), content)

    def test_comment_retry_reconciles_existing_tracked_link_without_resubmitting(self):
        self.check_comment_retry("https://app.thaimart.com/p/zRJXGW8r?fbclid=facebook-click-id", True)

    def test_comment_retry_with_other_product_remains_blocked(self):
        self.check_comment_retry("https://app.thaimart.com/p/other?fbclid=facebook-click-id", False)

    def check_comment_retry(self, target, matches):
        task = dict(id="c"*32, stage="comment", affiliate="https://app.thaimart.com/p/zRJXGW8r",
                    config=dict(page="1234567890123", linkPlacement="comment"),
                    creative=dict(caption="Kitchen product"),
                    post_url="https://www.facebook.com/1234567890123/posts/9876543210123")
        folder = self.provider.root/"tasks"/task["id"]
        originals = {"comment-attempt.json": dict(at=123), "publication-receipt.json": dict(at=122, post_url=task["post_url"])}
        for name, value in originals.items():
            write(folder/name, value)
        original_bytes = {name: (folder/name).read_bytes() for name in originals}
        account = dict(owner="owner")
        context, page, article = MagicMock(), MagicMock(), MagicMock()
        context.cookies.return_value = [{"name": "c_user", "value": "owner"},
                                        {"name": "i_user", "value": task["config"]["page"]}]
        article.evaluate.return_value = ["https://l.facebook.com/l.php?" + urlencode({"u": target, "h": "signature"})]
        browser = MagicMock()
        browser.__enter__.return_value = context, page
        with patch.object(self.provider, "browser", return_value=browser), patch("providers.check"), \
             patch("facebook_receipts.profile_aliases", return_value=[]), \
             patch("facebook_receipts.find_existing_post", return_value=(article, task["post_url"])), \
             patch("facebook_receipts.comment_textbox") as composer:
            if matches:
                self.assertEqual(self.provider.facebook(task, account, folder), dict(stage="done"))
                receipt = read(folder/"comment-receipt.json")
                self.assertEqual(receipt["post_url"], task["post_url"])
                self.assertEqual(receipt["affiliate"], task["affiliate"])
            else:
                with self.assertRaisesRegex(RuntimeError, "กำลังยืนยันคอมเมนต์เดิม"):
                    self.provider.facebook(task, account, folder)
                self.assertFalse((folder/"comment-receipt.json").exists())
            composer.assert_not_called()
        article.fill.assert_not_called()
        article.press.assert_not_called()
        for name, content in original_bytes.items():
            self.assertEqual((folder/name).read_bytes(), content)
    def test_private_template_url_rejected(self):
        with self.engine.lock:
            s=self.engine.get("state");s["settings"]["template_url"]="https://127.0.0.1/catalog";self.engine.commit(s)
        with self.assertRaisesRegex(ValueError,"สาธารณะ"):self.provider.sync_catalog()
    def test_image_templates_come_from_server_and_video_has_a_fallback(self):
        data = self.provider.catalog()
        self.assertEqual([t["id"] for t in data["templates"]], ["local-agate-pov-30"])
        self.assertEqual(len(data["styles"]), 10)
        plant_library(self.provider.root)
        data = self.provider.catalog()
        images = [t for t in data["templates"] if not t.get("video")]
        self.assertEqual(len(images), 20)
        self.assertTrue(all(t["prompt"] and t["preview"] and t["source"] == "template-center" for t in images))
        self.assertEqual(sum(t.get("photoFormat") == "album" for t in images), 10)
    def test_shared_login_opens_visible_browser_and_refresh_stays_passive(self):
        account=self.engine.action(dict(action="account",service="ai",name="Meta AI"))
        account["sharedProfile"]=str(self.provider.root/"original-profile")
        progress=MagicMock()
        with patch.object(self.provider,"connect_social",return_value={}) as login, \
             patch.object(self.provider,"verify_shared",return_value={}) as refresh:
            self.provider.connect(account,progress,interactive=True)
            login.assert_called_once_with(account,None,progress)
            refresh.assert_not_called()
            self.provider.connect(account,progress)
            refresh.assert_called_once_with(account,progress,None)

    def test_shared_facebook_refresh_reads_pages_instead_of_only_cookies(self):
        page=MagicMock()
        page.context.cookies.return_value=[{"name":"c_user","value":"123"}]
        account={"id":"a"*32,"service":"fb","owner":"123","pages":[{"id":"456","name":"Old"}]}
        progress=MagicMock()
        result={"pages":[{"id":"789","name":"New"}],"pagesScanComplete":True,"pagesUnresolved":0}
        with patch("providers.collect_pages",return_value=result) as scan:
            found=self.provider.facebook_inventory(page,account,progress,None)
        scan.assert_called_once_with(page,"123",progress,None)
        self.assertEqual(found["pages"],[{"id":"789","name":"New"}])
        self.assertIn("pagesCheckedAt",found)
    def test_partial_scan_preserves_known_valid_pages(self):
        page=MagicMock()
        page.context.cookies.return_value=[{"name":"c_user","value":"123"}]
        account={"id":"a"*32,"service":"fb","owner":"123","pages":[{"id":"456","name":"Old"}]}
        with patch("providers.collect_pages",return_value={"pages":[{"id":"789","name":"New"}],"pagesScanComplete":False,"pagesUnresolved":0}):
            found=self.provider.facebook_inventory(page,account,lambda status:None,None)
        self.assertEqual({p["id"] for p in found["pages"]},{"456","789"})
if __name__=="__main__":unittest.main()

