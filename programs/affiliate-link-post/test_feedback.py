import base64
from io import BytesIO
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
import uuid
from PIL import Image
from feedback_service import FeedbackService


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.email='one@example.com'
        self.remote=Mock(return_value={'id':8})
        self.chat=FeedbackService(self.temp.name,name='Thaimart',slug='affiliate-link-post',version='0.1.2',
                                  identity=lambda:self.email,remote=self.remote)

    def message(self,**values):
        return self.chat.add_user(dict(scope=self.chat.scope(),text='โพสต์ไม่ได้',**values))['n']

    def report(self):
        n=self.message()
        chat=self.chat.current()
        result=chat.append({'from':'ai','text':'ตรวจแล้ว','requestId':str(uuid.uuid4()),
                           'report':{'about':n,'kind':'bug','title':'สลับเพจไม่ได้','summary':'สลับตัวตนไม่สำเร็จ','steps':'','tried':''}})
        chat.ack(n)
        return result['n']

    def image(self):
        data=BytesIO()
        Image.new('RGB',(30,30)).save(data,'PNG')
        return self.chat.upload(dict(scope=self.chat.scope(),name='test.png',data=base64.b64encode(data.getvalue()).decode()))

    def test_original_source_is_copied_without_changes(self):
        app=Path(__file__).parent
        # Compare against the frozen MV snapshot used at release, even when
        # MV Studio evolves independently after Thaimart has shipped.
        source=app.parent/'desktop-feedback'
        manifest=json.loads((source/'ORIGINAL.json').read_text())
        for name,digest in manifest['files'].items():
            reference=(source/name).read_bytes()
            self.assertEqual(hashlib.sha256(reference).hexdigest(),digest,name)
            shipped=app/name.replace('mvstudio-original/','feedback_original/')
            self.assertEqual(shipped.read_bytes(),reference,name)
        js=(source/'assets/feedback-original.js').read_bytes()
        self.assertIn(js,(app/'assets/feedback.js').read_bytes())

    def test_only_active_listener_for_current_account_is_online(self):
        import time
        self.message()
        chat=self.chat.current()
        self.assertFalse(self.chat.state()['aiOnline'])
        self.assertFalse(chat.claim.exists())
        heartbeat=chat.folder/'.listener'
        heartbeat.write_text(json.dumps({'t':time.time(),'agent':'codex'}))
        self.assertTrue(self.chat.state()['aiOnline'])
        self.email='other@example.com'
        self.assertFalse(self.chat.state()['aiOnline'])
        self.email='one@example.com'
        heartbeat.write_text(json.dumps({'t':time.time()-31}))
        self.assertFalse(self.chat.state()['aiOnline'])
        self.assertEqual(chat.pending()[0]['text'],'โพสต์ไม่ได้')

    def test_original_chat_stays_local_until_user_sends(self):
        n=self.report()
        self.remote.assert_not_called()
        messages=self.chat.state()['messages']
        self.assertNotIn('requestId',messages[-1])
        self.assertEqual(self.chat.send(dict(scope=self.chat.scope(),n=n)),{'ok':True,'id':8})
        self.assertEqual(self.remote.call_args.args[2]['title'],'[Thaimart] สลับเพจไม่ได้')
        self.assertEqual(self.remote.call_args.args[2]['log'],'')

    def test_original_claim_and_ack_handle_one_message_at_a_time(self):
        n=self.message()
        chat=self.chat.current()
        self.assertFalse(chat.handled())
        self.assertEqual(chat.pending()[0]['n'],n)
        self.assertEqual(chat.pending(),[])
        chat.ack(n)
        self.assertTrue(chat.handled())

    def test_accounts_cannot_read_or_send_each_others_chat_and_images(self):
        old=self.chat.scope()
        image=self.image()
        n=self.report()
        self.email='two@example.com'
        self.assertEqual(self.chat.state()['messages'],[])
        with self.assertRaises(ValueError):self.chat.send(dict(scope=old,n=n))
        with self.assertRaises(ValueError):self.chat.image(self.chat.scope(),Path(image['path']).name)
        with self.assertRaises(ValueError):self.chat.upload(dict(scope=old,data=''))
        self.remote.assert_not_called()

    def test_original_reports_are_sent_once_under_concurrency(self):
        n=self.report()
        threads=[threading.Thread(target=self.chat.send,args=(dict(scope=self.chat.scope(),n=n),)) for _ in range(3)]
        for thread in threads:thread.start()
        for thread in threads:thread.join()
        self.remote.assert_called_once()

    def test_failed_delivery_keeps_original_request_id(self):
        n=self.report()
        self.remote.side_effect=[ValueError('offline'),{'id':9}]
        body=dict(scope=self.chat.scope(),n=n)
        with self.assertRaises(ValueError):self.chat.send(body)
        self.chat.send(body)
        self.assertEqual(self.remote.call_args_list[0].args[2]['requestId'],self.remote.call_args_list[1].args[2]['requestId'])

    def test_original_images_are_unchanged_in_report_payload(self):
        image=self.image()
        n=self.message(images=[image])
        chat=self.chat.current()
        report=chat.append({'from':'ai','text':'report','requestId':str(uuid.uuid4()),
                            'report':{'about':n,'kind':'bug','title':'ภาพ','summary':'ภาพทดสอบ'}})
        self.chat.send(dict(scope=chat.scope,n=report['n']))
        payload=self.remote.call_args.args[2]
        self.assertEqual(payload['images'][0]['type'],'image/png')
        self.assertEqual(base64.b64decode(payload['images'][0]['data']),Path(image['path']).read_bytes())
        self.assertNotIn('path',chat.ui_messages()[0]['images'][0])

    def test_invalid_images_paths_and_limits_are_rejected(self):
        for identifier in ['../secret.jpg',{},'/etc/passwd']:
            with self.subTest(identifier=identifier),self.assertRaises(ValueError):self.chat.image(self.chat.scope(),identifier)
        with self.assertRaises(ValueError):self.chat.upload(dict(scope=self.chat.scope(),data='!invalid'))
        with self.assertRaises(ValueError):self.message(images=[{}]*6)
        with self.assertRaises(ValueError):self.chat.add_user(dict(scope=self.chat.scope(),text='x'*4001))

    def test_original_history_survives_restart(self):
        self.message()
        other=FeedbackService(self.temp.name,name='Thaimart',slug='affiliate-link-post',version='0.1.2',identity=lambda:self.email,remote=self.remote)
        self.assertEqual(other.state()['messages'][0]['text'],'โพสต์ไม่ได้')
        self.assertFalse(other.state()['handled'])
        self.assertFalse((Path(self.temp.name)/'feedback/chat.sqlite').exists())

    def test_remote_status_only_contains_sent_reports(self):
        n=self.report()
        self.chat.send(dict(scope=self.chat.scope(),n=n))
        self.remote.return_value=[{'id':8,'status':'approved'},{'id':99}]
        self.assertEqual(self.chat.remote_status(),[{'id':8,'status':'approved'}])

    def test_original_secret_scrubbing_is_used(self):
        text=self.chat.original.scrub('token=abc password=xyz Authorization: Bearer sensitive')
        self.assertNotIn('abc',text)
        self.assertNotIn('xyz',text)
        self.assertNotIn('sensitive',text)


if __name__=='__main__':
    unittest.main()
