import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from types import SimpleNamespace
from urllib.parse import urlencode
import chrome_session
from engine import Engine
from providers import Provider,write,read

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
    def test_legacy_catalog_and_styles_loaded(self):
        data=self.provider.catalog()
        self.assertEqual(len(data["templates"]),10)
        self.assertEqual(len(data["styles"]),10)
        self.assertTrue(all(t["prompt"] and t["preview"] for t in data["templates"]))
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

