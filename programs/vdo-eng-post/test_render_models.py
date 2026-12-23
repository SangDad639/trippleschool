"""Offline checks for explicit rendering model selection and strict provenance."""
import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase, main
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

import core
import kie_reference as kie
import ref_director as director


def reply(model):
    return dict(model=model,status='completed',output=[dict(type='message',content=[
        dict(type='output_text',text='{"ok":true}')])])


class ProviderTests(IsolatedAsyncioTestCase):
    async def test_default_pin_and_explicit_render_model(self):
        with TemporaryDirectory() as temp:
            sheet=Path(temp)/'ref.jpg';Image.new('RGB',(20,20)).save(sheet)
            for model in (kie.MODEL,kie.RENDER_MODEL):
                received=[]
                def handle(request):
                    received.append(json.loads(request.content))
                    return httpx.Response(200,json=reply(model))
                client=httpx.AsyncClient(transport=httpx.MockTransport(handle))
                kwargs={} if model==kie.MODEL else dict(model=model)
                with patch.object(kie.httpx,'AsyncClient',return_value=client):
                    result=await kie.ask_json('test','evidence',[sheet],api_key='test-only',**kwargs)
                self.assertEqual(result,{'ok':True})
                self.assertEqual(received[0]['model'],model)
                self.assertIs(received[0]['stream'],False)
                self.assertNotIn('test-only',json.dumps(received))

    async def test_unlisted_model_rejected_before_network(self):
        with patch.object(kie.httpx,'AsyncClient') as client:
            with self.assertRaises(ValueError):
                await kie.ask_json('test','test',[],api_key='test',text_only=True,model='arbitrary')
            client.assert_not_called()

    def test_response_model_must_match_request(self):
        for requested,wrong in ((kie.MODEL,kie.RENDER_MODEL),(kie.RENDER_MODEL,kie.MODEL)):
            with self.assertRaises(ValueError):kie.parse(reply(wrong),model=requested)
            self.assertEqual(kie.parse(reply(requested),model=requested),{'ok':True})
        self.assertEqual(kie.parse(reply('gpt-6.2-sol'),model=kie.RENDER_MODEL),{'ok':True})
        self.assertIn('GPT 6.2 Sol',str(kie.failure(500,model=kie.RENDER_MODEL)))


class StageModelTests(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.run=Path(self.temp.name)
        self.args=(self.run,'drawing-test','test instructions','test brief',[Path('ref.jpg')],'test-only')

    def call(self):return asyncio.run(director._stage_reply(*self.args))

    def test_explicit_model_is_saved_and_reply_reused(self):
        core.write(self.run/'render-model.json',dict(version=1,model=kie.RENDER_MODEL))
        with patch.object(kie,'ask_json',new_callable=AsyncMock,return_value={'art':{}}) as ask:
            self.assertEqual(self.call(),self.call())
            ask.assert_awaited_once()
            self.assertEqual(ask.call_args.kwargs['model'],kie.RENDER_MODEL)
        record=core.read(self.run/'drawing-test-request.json')
        self.assertEqual(record['context']['model'],kie.RENDER_MODEL)
        self.assertEqual(record['model'],kie.RENDER_MODEL)
        self.assertNotIn('test-only',(self.run/'drawing-test-request.json').read_text('utf8'))

    def test_model_change_does_not_bypass_old_unknown_request(self):
        with patch.object(kie,'ask_json',new_callable=AsyncMock,side_effect=ValueError('unavailable')) as ask:
            with self.assertRaises(ValueError):self.call()
            core.write(self.run/'render-model.json',dict(version=1,model=kie.RENDER_MODEL))
            with self.assertRaisesRegex(ValueError,'ไม่ตรง'):self.call()
            ask.assert_awaited_once()

    def test_bad_run_override_is_rejected(self):
        for choice in (dict(version=True,model=kie.RENDER_MODEL),dict(version=1,model='unlisted'),
                       dict(version=1,model=kie.RENDER_MODEL,instructions='untrusted')):
            core.write(self.run/'render-model.json',choice)
            with patch.object(kie,'ask_json',new_callable=AsyncMock) as ask:
                with self.assertRaises(ValueError):self.call()
                ask.assert_not_awaited()


if __name__=='__main__':main()
