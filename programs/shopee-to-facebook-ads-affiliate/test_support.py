"""Reports share the MV Studio endpoint and identify Shopee to Facebook Ads Affiliate."""
import base64
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import uuid

from PIL import Image
import core
import support
import start


class SupportReports(unittest.TestCase):
    def test_only_one_app_server_can_own_the_same_port(self):
        with start.StudioServer(("127.0.0.1",0),start.Handler) as first:
            with self.assertRaises(OSError):
                with start.StudioServer(first.server_address,start.Handler):
                    self.fail("A second live server acquired the app port")

    def setUp(self):
        temp=TemporaryDirectory(dir=core.ROOT/"check")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        for obj,name,value in ((support,"STORE",self.root/"feedback"),
                               (support,"MV_ROOT",self.root/"mv"),
                               (core,"DATA",self.root/"projects")):
            p=patch.object(obj,name,value)
            p.start()
            self.addCleanup(p.stop)
        core.write(support.MV_ROOT/".account.json",
            dict(email="fixture@example.test",token="private-fixture-token",device_id="fixture-device"))
        (support.MV_ROOT/"VERSION").write_text("1.1.19")
        self.report=dict(requestId=str(uuid.uuid4()),kind="bug",title="กดสร้างแล้วค้าง",
            text="สิ่งที่เจอ token=secret999",images=[],includeLog=False,
            project="f"*12,screen="ทำงาน")

    def test_program_name_and_endpoint_and_no_log_by_default(self):
        stream=BytesIO(b'{"id":123}')
        stream.__enter__=lambda:stream
        with patch.object(support.urllib.request,"urlopen",return_value=stream) as send:
            answer=support.send(self.report)
        request=send.call_args.args[0]
        self.assertEqual(request.full_url,support.API)
        payload=json.loads(request.data)
        self.assertTrue(payload["title"].startswith("[Shopee to Facebook Ads Affiliate]"))
        self.assertIn("Shopee to Facebook Ads Affiliate",payload["summary"])
        self.assertEqual(payload["log"],"")
        self.assertNotIn("secret999",json.dumps(payload))
        self.assertEqual(answer["id"],123)

    def test_retries_keep_request_id_and_success_is_not_sent_twice(self):
        with patch.object(support,"request",side_effect=[ValueError("offline"),dict(id=44)]) as send:
            with self.assertRaises(ValueError):
                support.send(self.report)
            self.assertEqual(support.status()["reports"][0]["state"],"pending")
            answer=support.retry(self.report["requestId"])
            self.assertEqual(answer["id"],44)
            support.send(self.report)
            support.retry(self.report["requestId"])
            self.assertEqual(send.call_count,2)
            self.assertEqual(send.call_args_list[0].args[1]["requestId"],
                             send.call_args_list[1].args[1]["requestId"])

    def test_changed_report_cannot_reuse_an_inflight_id(self):
        with patch.object(support,"request",side_effect=ValueError("offline")):
            with self.assertRaises(ValueError):support.send(self.report)
        with patch.object(support,"request") as send:
            with self.assertRaises(ValueError):support.send(dict(self.report,text="different"))
            send.assert_not_called()

    def test_account_isolation_and_missing_account(self):
        with patch.object(support,"request",return_value=dict(id=42)):
            support.send(self.report)
        core.write(support.MV_ROOT/".account.json",
            dict(email="other@example.test",token="other-token",device_id="device"))
        self.assertEqual(support.status()["reports"],[])
        with self.assertRaises(ValueError):support.retry(self.report["requestId"])
        (support.MV_ROOT/".account.json").unlink()
        self.assertFalse(support.status()["connected"])

    def test_images_are_validated_and_logs_require_consent(self):
        out=BytesIO()
        Image.new("RGB",(40,40),"red").save(out,format="PNG")
        picture=dict(type="image/png",data=base64.b64encode(out.getvalue()).decode())
        d=core.project(self.report["project"])
        d.mkdir(parents=True)
        (d/"events.jsonl").write_text('password=private\nBearer secret.jwt.value',encoding="utf8")
        with patch.object(support,"request",return_value=dict(id=47)) as send:
            support.send(dict(self.report,images=[picture],includeLog=True))
            payload=send.call_args.args[1]
            self.assertEqual(len(payload["images"]),1)
            self.assertNotIn("private",payload["log"])
            self.assertNotIn("secret.jwt",payload["log"])
        with self.assertRaises(ValueError):support.images([picture]*6)
        with self.assertRaises(ValueError):support.images([dict(picture,type="image/jpeg")])
        with self.assertRaises(ValueError):support.images([dict(type="text/plain",data="bad")])
