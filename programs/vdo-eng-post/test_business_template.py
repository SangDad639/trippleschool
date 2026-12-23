"""The shared business preset stays independent of a channel or sample IDs."""
import asyncio
import copy
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import motion_presets
import motion_style
import ref_director
import studio_steps

HERE=Path(__file__).resolve().parent
def fixture():return json.loads((HERE/'samples/business-film.json').read_text('utf8'))
def config():return dict(template=next(t for t in motion_style.catalogue() if t.startswith('[BusinessStory]')),
                         theme='ธุรกิจใกล้ตัว',voice='m',motionReference='stale-owner-reference')

class BusinessTemplateTests(TestCase):
    def test_shared_catalogue_and_six_part_story(self):
        cfg=config()
        self.assertTrue(studio_steps.directed(cfg))
        self.assertEqual(motion_presets.mode(cfg),'business')
        self.assertEqual(motion_style.catalogue()[cfg['template']]['name'],'เรื่องเล่าธุรกิจทำเงิน')
        self.assertTrue(motion_presets.board('business').is_file())
        film=ref_director._validate_plan(fixture(),60,'',False,'business')
        self.assertEqual(len(film.lines()),6)

    def test_new_story_never_reads_an_owners_reference(self):
        task=dict(title='ร้านน้ำแข็ง',story='เรื่องใหม่สำหรับทดสอบ',seconds=60)
        with patch.object(ref_director.ref_flow,'idea_references',side_effect=AssertionError),patch.object(
                ref_director.ref_flow,'shot_outline',side_effect=AssertionError),patch.object(
                ref_director.kie_reference,'ask_json',return_value=fixture()) as ask:
            asyncio.run(ref_director.plan_episode('',config(),task,[motion_presets.board('business')],lambda:None))
        instructions,brief=ask.call_args.args[:2];brief=json.loads(brief)
        self.assertEqual(brief['reference'],[])
        self.assertEqual(brief['title'],task['title'])
        self.assertIn('mode=cartoon',instructions)
        self.assertNotIn('mode=business',instructions)

    def test_flat_staging_and_unattributed_amounts_are_rejected(self):
        data=fixture()
        for section in data['sections']:
            for shot in section['shots']:shot['focus']='person'
        with self.assertRaises(ValueError):ref_director._validate_plan(data,60,'',False,'business')
        data=fixture();data['sections'][0]['shots'][0]['source']=''
        with self.assertRaises(ValueError):ref_director._validate_plan(data,60,'',False,'business')

    def test_each_visual_check_is_required(self):
        checks=dict.fromkeys(motion_presets.CHECKS['business'],True)
        self.assertFalse(motion_presets.approved(dict(ok=True),'business'))
        self.assertTrue(motion_presets.approved(dict(ok=True,checks=checks),'business'))
        checks['amounts']=False
        self.assertFalse(motion_presets.approved(dict(ok=True,checks=checks),'business'))

    def test_new_preview_is_served_without_expanding_private_paths(self):
        import start
        with patch.object(start.api,'HERE',HERE):
            self.assertEqual(start.static('previews/100.gif').status_code,200)
            self.assertEqual(start.static('previews/private.gif').status_code,404)
            self.assertEqual(start.static('previews/../state.json').status_code,404)
            self.assertEqual(start.static('previews/105.gif').status_code,404)
