import base64
from io import BytesIO
import json
from pathlib import Path
import secrets
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
import time
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from engine import Engine
from providers import Provider
from start import Server,Handler
from template_hub import Handler as HubHandler
from http.server import ThreadingHTTPServer

class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.engine=Engine(self.temp.name)
        self.engine.provider=Provider(self.engine)
        self.server=Server(("127.0.0.1",0),Handler)
        self.server.engine=self.engine
        self.server.account=Mock()
        self.server.account.allowed.return_value=True
        self.server.account.check.return_value={"allowed":True}
        self.server.token=secrets.token_urlsafe(32)
        self.server.connecting=set()
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base="http://127.0.0.1:"+str(self.server.server_port)
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.engine.close();self.temp.cleanup()
    def test_locked_account_blocks_reads_and_actions(self):
        self.server.account.allowed.return_value=False
        for path in ("/api/state","/api/catalog","/api/product-preview","/media/"+"a"*32+"/image.png"):
            with self.assertRaises(HTTPError) as err:urlopen(self.base+path)
            self.assertEqual(err.exception.code,401)
        headers={"X-App-Token":self.server.token}
        with self.assertRaises(HTTPError) as err:
            urlopen(Request(self.base+"/api/action",data=b'{"action":"add"}',headers=headers))
        self.assertEqual(err.exception.code,401)
        with self.assertRaises(HTTPError) as err:
            urlopen(Request(self.base+"/api/account/login",data=b'{}'))
        self.assertEqual(err.exception.code,403)
        self.server.account.action.assert_not_called()
        self.assertEqual(self.engine.snapshot()["rows"],[])

    def test_page_load_burst_is_queued_instead_of_refused(self):
        import socket
        busy=Server(("127.0.0.1",0),Handler)   # ยังไม่เริ่มรับงาน = เครื่องกำลังยุ่ง
        calls=[]
        try:
            for _ in range(24):calls.append(socket.create_connection(("127.0.0.1",busy.server_port),timeout=5))
        finally:
            for call in calls:call.close()
            busy.server_close()
        self.assertEqual(len(calls),24)

    def test_page_files_are_never_reused_after_an_update(self):
        for path in ("/","/app.js","/assets/account.js","/assets/affiliate-layout.css"):
            with urlopen(self.base+path) as res:self.assertEqual(res.headers["Cache-Control"],"no-store",path)

    def test_page_files_carry_the_release_version(self):
        """An updated customer must not get the previous script from the browser cache."""
        version=(Path(__file__).parent/"VERSION").read_text(encoding="utf-8").strip()
        with urlopen(self.base+"/") as res:page=res.read().decode()
        for name in ("account.js","affiliate-layout.css"):self.assertIn(f'assets/{name}?v={version}"',page)
        with urlopen(self.base+"/assets/account.js") as res:self.assertNotIn(b"app.js?v=",res.read())

    def test_requires_token_and_protects_private_files(self):
        with urlopen(self.base+"/api/state") as res:data=json.load(res)
        self.assertIn("token",data)
        for path in ("/engine.py","/data/state.sqlite","/.deps/test.py"):
            with self.assertRaises(HTTPError) as result:urlopen(self.base+path)
            self.assertEqual(result.exception.code,404)
        with self.assertRaises(HTTPError) as result:
            urlopen(Request(self.base+"/api/action",data=b'{"action":"add"}',headers={"Content-Type":"application/json"}))
        self.assertEqual(result.exception.code,403)
        with urlopen(Request(self.base+"/api/action",data=b'{"action":"add"}',headers={"X-App-Token":data["token"],"Content-Type":"application/json"})) as res:
            self.assertTrue(json.load(res)["ok"])
        self.assertEqual(len(self.engine.snapshot()["rows"]),1)
    def test_serves_only_the_four_photos_of_a_task(self):
        folder=self.engine.root/"tasks"/("a"*32)
        for part in ("","shot-2","shot-3","shot-4","shot-5"):
            (folder/part).mkdir(parents=True,exist_ok=True);(folder/part/"image.png").write_bytes(b"photo"+part.encode())
        (folder/"shot-2"/"render-receipt.json").write_text("{}")
        base=self.base+"/media/"+"a"*32+"/"
        for part in ("","shot-2/","shot-3/","shot-4/"):
            with urlopen(base+part+"image.png") as response:self.assertEqual(response.read(),b"photo"+part.strip("/").encode())
        for path in ("shot-1/image.png","shot-5/image.png","shot-2/render-receipt.json","shot-2/../render-plan.json","shot-2//image.png"):
            with self.assertRaises(HTTPError,msg=path) as result:urlopen(base+path)
            self.assertEqual(result.exception.code,404,path)
    def test_rejects_foreign_host(self):
        with self.assertRaises(HTTPError) as result:urlopen(Request(self.base+"/api/state",headers={"Host":"evil.example"}))
        self.assertEqual(result.exception.code,403)
    def test_no_site_can_put_the_screen_in_a_frame(self):
        for path in ("/","/api/state"):
            with urlopen(self.base+path) as response:
                self.assertEqual(response.headers["X-Frame-Options"],"DENY",path)
    def test_settings_mode_cannot_start_workers(self):
        self.server.ui_only=True
        with urlopen(self.base+"/api/state") as response:
            self.assertEqual(json.load(response)["state"]["runtimeMode"],"settings")
        for action in ("run","test","resume","connect","reloadPages","importAccounts"):
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(self.base+"/api/action",data=json.dumps({"action":action}).encode(),
                    headers={"Content-Type":"application/json","X-App-Token":self.server.token}))
            self.assertEqual(error.exception.code,400)
        self.assertEqual(self.engine.snapshot()["tasks"],[])
    def test_wait_for_run_exposes_readiness_and_reuses_explicit_test(self):
        self.engine.wait_for_run=True
        self.engine.action(dict(action="add"))
        state=self.engine.snapshot()
        row=state["rows"][0]
        for key in ("tm","fb","ai"):
            state["accounts"].append(dict(id=key,service=key,name=key,connected=True,
                                          pages=[dict(id="123",name="Page")]))
        self.engine.commit(state)
        self.engine.action(dict(action="row",id=row["id"],value=dict(tm="tm",fb="fb",ai="ai",page="123",
                           rule="kitchen",designs=["template"],styles=["friend"])))
        state=self.engine.snapshot()
        state["rows"][0]["active"]=True
        self.engine.commit(state)
        with urlopen(self.base+"/api/state") as response:
            data=json.load(response)
        self.assertEqual(data["state"]["runtimeMode"],"running")
        self.assertTrue(data["state"]["rows"][0]["waitingForRun"])
        self.assertTrue(data["state"]["rows"][0]["scheduleWaitingForRun"])
        self.assertNotIn("waitingForRun",self.engine.snapshot()["rows"][0])
        self.assertNotIn("scheduleWaitingForRun",self.engine.snapshot()["rows"][0])
        def post_test(publish):
            body=json.dumps(dict(action="test",id=row["id"],publish=publish)).encode()
            return urlopen(Request(self.base+"/api/action",data=body,
                           headers={"Content-Type":"application/json","X-App-Token":data["token"]}))
        with post_test(False) as response:first=json.load(response)
        with post_test(False) as response:second=json.load(response)
        self.assertFalse(first["reused"])
        self.assertTrue(second["reused"])
        self.assertEqual(first["taskId"],second["taskId"])
        with self.assertRaises(HTTPError) as error:
            with post_test(True):pass
        self.assertEqual(error.exception.code,400)
        with urlopen(self.base+"/api/state") as response:
            state=json.load(response)["state"]
        self.assertFalse(state["rows"][0]["waitingForRun"])
        self.assertEqual(len(state["tasks"]),1)
        self.assertFalse(state["tasks"][0]["publish"])
        # An individually selected preview can finish while the saved daily
        # schedule still waits for its own Run action.
        state=self.engine.snapshot()
        state["tasks"][0]["stage"]="review"
        self.engine.commit(state)
        with urlopen(self.base+"/api/state") as response:
            state=json.load(response)["state"]
        self.assertFalse(state["rows"][0]["waitingForRun"])
        self.assertTrue(state["rows"][0]["scheduleWaitingForRun"])
        self.assertTrue(state["rows"][0]["active"])
        body=json.dumps(dict(action="run",id=row["id"])).encode()
        with urlopen(Request(self.base+"/api/action",data=body,
                     headers={"Content-Type":"application/json","X-App-Token":data["token"]})) as response:
            self.assertTrue(json.load(response)["ok"])
        with urlopen(self.base+"/api/state") as response:
            state=json.load(response)["state"]
        self.assertFalse(state["rows"][0]["scheduleWaitingForRun"])
    def test_product_preview_reads_only_same_row_task_artifacts(self):
        self.engine.action({"action":"add"})
        row=self.engine.snapshot()["rows"][0]
        with urlopen(self.base+"/api/product-preview?row="+row["id"]) as response:
            self.assertEqual(json.load(response)["items"],[])
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"]=[dict(id="d"*32,row=row["id"])]
            self.engine.commit(state)
        folder=Path(self.temp.name)/"tasks"/("d"*32)
        folder.mkdir(parents=True)
        preview={"items":[{"name":"ชั้นวาง","price":299,"rate":10,"payout":29.9,"reason":""}],
                 "updatedAt":"2026-12-18T13:00:00+07:00","message":""}
        (folder/"product-preview.json").write_text(json.dumps(preview),encoding="utf8")
        with patch.object(self.engine.provider,"perform",side_effect=AssertionError("Preview cannot run a task")):
            with urlopen(self.base+"/api/product-preview?row="+row["id"]) as response:
                self.assertEqual(json.load(response),preview)
        # A retry can update an older task after the newest queued task searched.
        older=Path(self.temp.name)/"tasks"/("e"*32)
        older.mkdir(parents=True)
        (older/"product-preview.json").write_text(json.dumps({"items":[],"message":"stale"}),encoding="utf8")
        import os
        os.utime(older/"product-preview.json",(1,1))
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"].append(dict(id="e"*32,row=row["id"]))
            self.engine.commit(state)
        with urlopen(self.base+"/api/product-preview?row="+row["id"]) as response:
            self.assertEqual(json.load(response),preview)
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base+"/api/product-preview?row=../state.sqlite")
        self.assertEqual(error.exception.code,404)
    def test_remove_pending_login_cancels_without_resurrecting_account(self):
        account=self.engine.action(dict(action="account",service="tm",name="Pending"))
        started=threading.Event()
        def login(a,progress,cancel):
            progress("login")
            started.set()
            cancel.wait(3)
            return {}
        def post(value):
            with urlopen(Request(self.base+"/api/action",data=json.dumps(value).encode(),
                headers={"Content-Type":"application/json","X-App-Token":self.server.token})) as response:
                return json.load(response)
        with patch.object(self.engine.provider,"login_thaimart",side_effect=login):
            post(dict(action="connect",id=account["id"]))
            self.assertTrue(started.wait(1))
            post(dict(action="deleteAccount",id=account["id"]))
            limit=time.monotonic()+2
            while self.engine.busy and time.monotonic()<limit:time.sleep(.01)
        state=self.engine.snapshot()
        self.assertEqual(state["accounts"],[])
        self.assertFalse(state["removedAccounts"][0]["connected"])
        self.assertFalse(self.server.login_status)
        self.assertFalse(self.engine.busy)
        post(dict(action="restoreAccount",id=account["id"]))
        self.assertEqual(self.engine.snapshot()["accounts"][0]["id"],account["id"])
    def test_template_hub_admin_and_catalog(self):
        root=Path(self.temp.name)/"hub";(root/"assets").mkdir(parents=True)
        sample=dict(id="sample",name="ตัวอย่าง",prompt="Sample prompt",preview="assets/sample.jpg")
        (root/"catalog.json").write_text(json.dumps(dict(templates=[sample],styles=[])),"utf8")
        hub=ThreadingHTTPServer(("127.0.0.1",0),HubHandler)
        hub.root=root;hub.lock=threading.Lock();hub.token="test-token";hub.public_url="https://templates.example"
        thread=threading.Thread(target=hub.serve_forever,daemon=True);thread.start()
        base="http://127.0.0.1:"+str(hub.server_port)
        try:
            with urlopen(base+"/catalog") as response:data=json.load(response)
            self.assertTrue(data["templates"][0]["preview"].startswith("https://templates.example/assets/"))
            original=data["templates"][0]
            body=json.dumps(dict(id=original["id"],name="Updated",prompt="Updated prompt",image="")).encode()
            with self.assertRaises(HTTPError) as result:urlopen(Request(base+"/template",data=body))
            self.assertEqual(result.exception.code,403)
            with urlopen(Request(base+"/template",data=body,headers={"Authorization":"Bearer test-token"})) as res:self.assertEqual(json.load(res)["id"],original["id"])
            saved=json.loads((root/"catalog.json").read_text("utf8"))
            self.assertEqual(next(x for x in saved["templates"] if x["id"]==original["id"])["prompt"],"Updated prompt")
        finally:
            hub.shutdown();hub.server_close();thread.join()
if __name__=="__main__":unittest.main()

