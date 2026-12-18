import asyncio
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse, parse_qs

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

import core
import engine
import providers
import desktop_auth as auth
import start

FULL = dict(token="test-token",user=dict(id=42,email="paid@example.com",edition="full"))
FREE = dict(token="test-token",user=dict(id=42,email="paid@example.com",edition="free"))


class DesktopAuthTests(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(engine,"ROOT",root))
        self.enterContext(patch.object(engine,"channels",{}))
        self.enterContext(patch.object(auth,"session",dict(allowed=False,checked=0.0,user=None,error="เข้าสู่ระบบ")))
        self.enterContext(patch.object(providers,"secret",side_effect=lambda v,decrypt=False:v))
        self.remote=self.enterContext(patch.object(auth,"remote",AsyncMock(return_value=FULL)))
        self.client=TestClient(start.app,base_url=start.URL,headers={"origin":start.URL})
        self.addCleanup(self.client.close)

    def login(self):
        return self.client.post("/api/account/login",json={"email":"paid@example.com","password":"test-password"})

    def test_no_account_cannot_access_apis_files_or_start_workers(self):
        for path in ("/state","/ops/dashboard","/videos","/clip/a/b","/api/support"):
            self.assertEqual(self.client.get(path).status_code,401,path)
        self.assertEqual(self.client.post("/action/run",json={}).status_code,401)
        with patch.object(engine,"launch") as launch:
            engine.tick(dict(tasks=[],active=False,id="x"),time.time())
            engine.schedule_drafts(dict(tasks=[],active=False,id="x"))
            launch.assert_not_called()
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertEqual(self.client.get("/account.js").status_code,200)
        self.remote.assert_not_awaited()

    def test_paid_login_never_returns_token_and_logout_blocks_again(self):
        result=self.login()
        self.assertEqual(result.status_code,200,result.text)
        self.assertTrue(result.json()["allowed"])
        self.assertNotIn("test-token",result.text)
        self.assertNotIn("test-password",(auth.directory()/"account.json").read_text())
        self.assertEqual(self.client.get("/state").status_code,200)
        self.assertEqual(len(self.remote.await_args.args[2]["device_id"]),64)
        self.client.post("/api/account/logout",json={})
        self.assertEqual(self.client.get("/state").status_code,401)
        self.assertFalse((auth.directory()/"account.json").exists())

    def test_free_expired_and_offline_do_not_grant_saved_access(self):
        self.remote.return_value=FREE
        self.assertFalse(self.login().json()["allowed"])
        self.assertEqual(self.client.get("/state").status_code,401)
        self.remote.return_value=FULL
        self.assertTrue(self.login().json()["allowed"])
        self.remote.return_value=FREE
        self.assertFalse(self.client.post("/api/account/recheck",json={}).json()["allowed"])
        self.remote.side_effect=ValueError("offline")
        self.assertFalse(asyncio.run(auth.check(force=True))["allowed"])
        self.assertEqual(self.client.get("/state").status_code,401)
        self.assertTrue((auth.directory()/"account.json").exists())

    def test_lost_entitlement_pauses_active_queue_and_cancels_render(self):
        self.login()
        channel=dict(id="a",active=True,tasks=[])
        task=dict(id="b",state="making",preview="working")
        channel["tasks"].append(task)
        engine.channels["a"]=channel
        self.remote.return_value=FREE
        with patch.object(engine,"save"):
            asyncio.run(auth.check(force=True))
            self.assertFalse(channel["active"])
            self.assertTrue(task["stopRequested"])
            with self.assertRaises(asyncio.CancelledError):
                engine.production_checkpoint(channel,task)
            self.assertEqual(task["preview"],"paused")

    def test_startup_and_stale_cache_require_remote_verification(self):
        self.login()
        auth.session.update(allowed=False,checked=0)
        self.remote.side_effect=ValueError("offline")
        self.assertFalse(asyncio.run(auth.check())["allowed"])
        auth.session.update(allowed=True,checked=time.monotonic()-auth.MAX_AGE-1)
        self.assertEqual(self.client.get("/state").status_code,401)

    def test_browser_gate_paid_login_and_mobile_layout(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",headless=True)
            page=browser.new_page(viewport={"width":390,"height":844})
            errors=[]
            page.on("pageerror",lambda error:errors.append(str(error)))
            def serve(route):
                req=route.request
                if not req.url.startswith(start.URL):
                    route.abort();return
                path=req.url[len(start.URL):]
                res=(self.client.get(path) if req.method=="GET" else
                     self.client.post(path,content=req.post_data_buffer,headers={"Content-Type":"application/json"}))
                route.fulfill(status=res.status_code,body=res.content,
                              headers={"Content-Type":res.headers.get("Content-Type","application/json")})
            page.route("**/*",serve)
            page.goto(start.URL)
            expect(page.locator("#loginModal")).to_be_visible()
            expect(page.get_by_role("button",name="เข้าสู่ระบบด้วย Google")).to_be_visible()
            self.assertTrue(page.locator("#aff9").evaluate("el=>el.inert"))
            box=page.locator("#loginModal .login-sheet").bounding_box()
            self.assertGreaterEqual(box["x"],0)
            self.assertLessEqual(box["x"]+box["width"],390)
            page.locator("#loginEmail").fill("paid@example.com")
            page.locator("#loginPass").fill("test-password")
            page.locator("#loginBtn").click()
            expect(page.locator("#loginModal")).to_be_hidden()
            expect(page.locator("#aff9")).to_be_visible()
            expect(page.locator("#acctPill")).to_contain_text("paid@example.com")
            page.on("dialog",lambda d:d.accept())
            page.locator("#acctPill").click()
            expect(page.locator("#loginModal")).to_be_visible()
            self.assertTrue(page.locator("#aff9").evaluate("el=>el.inert"))
            self.assertEqual(errors,[])
            browser.close()

    def test_google_pkce_callback_is_single_use_and_scoped_to_motion(self):
        with patch.object(auth.desktop_google,"google_client",return_value=("test.apps.googleusercontent.com","test-secret")):
            start_google=self.client.get("/api/account/google")
        self.assertEqual(start_google.status_code,200,start_google.text)
        query=parse_qs(urlparse(start_google.json()["url"]).query)
        self.assertEqual(query["scope"],["openid email"])
        self.assertEqual(query["code_challenge_method"],["S256"])
        self.assertEqual(query["redirect_uri"],["http://127.0.0.1:8863/oauth/google/callback"])
        state=query["state"][0]
        with patch.object(auth,"exchange_google",AsyncMock(return_value="google-id-token")) as exchange:
            result=self.client.get("/oauth/google/callback",params={"state":state,"code":"test-code"})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(self.remote.await_args.args[1],"/google")
            self.assertEqual(self.remote.await_args.args[2]["credential"],"google-id-token")
            self.assertTrue(auth.API.endswith("/api/programs/vdo-eng-post/auth"))
            replay=self.client.get("/oauth/google/callback",params={"state":state,"code":"test-code"})
            self.assertEqual(replay.status_code,400)
            exchange.assert_awaited_once()
        self.assertTrue(auth.allowed())

    def test_google_expired_or_forged_state_does_not_log_in(self):
        auth.google_pending["expired"]={"at":time.monotonic()-auth.GOOGLE_TTL-1,"verifier":"v","redirect":"r"}
        with patch.object(auth,"exchange_google",AsyncMock()) as exchange:
            for value in ("forged","expired"):
                response=self.client.get("/oauth/google/callback",params={"state":value,"code":"x"})
                self.assertEqual(response.status_code,400)
            exchange.assert_not_awaited()
        self.assertFalse(auth.allowed())
        self.remote.assert_not_awaited()
