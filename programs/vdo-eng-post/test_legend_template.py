"""The shared preset works without an owner's reference, account or paid calls."""
import asyncio
import copy
import hashlib
import io
import json
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image,ImageStat
import core
import motion_presets
import motion_style
import providers  # Initialize the bundled rendering runtime before importing the stage.
import ref_director
import ref_stage
import studio_steps

HERE=Path(__file__).resolve().parent

def fixture():
    return core.read(HERE/'samples/legend-film.json')

def artwork():
    return core.read(HERE/'samples/legend-art.json')

def config():
    text=next(t for t in motion_style.catalogue() if t.startswith('[BuddhaLegend]'))
    return dict(template=text,theme='ตำนานพระพุทธรูป',voice='m')


class LegendTemplateTests(TestCase):
    def test_shared_catalogue_preview_and_distribution_are_complete(self):
        cfg=config();self.assertTrue(studio_steps.directed(cfg))
        self.assertEqual(motion_presets.mode(cfg),'legend')
        self.assertEqual(motion_style.catalogue()[cfg['template']]['name'],'เรื่องเล่าตำนานพระ')
        self.assertTrue(motion_presets.board('legend').is_file())
        files=runpy.run_path(str(HERE/'build.py'))['FILES']
        for name in ('previews/99.gif','previews/99.jpg','ref_paper_stage.js','ref_paper_motion.js',
                     'ref_legend_stage.js','docs/legend-template.md','samples/legend-film.json','samples/legend-art.json'):
            self.assertIn(name,files);self.assertTrue((HERE/name).is_file(),name)
        with Image.open(HERE/'previews/99.gif') as gif:
            self.assertEqual(gif.size,(216,384));self.assertEqual(gif.info['loop'],0)
            self.assertGreater(gif.n_frames,12)

    def test_new_story_plans_without_reading_a_channel_reference(self):
        cfg=config()|dict(motionReference='stale-owner-reference')
        task=dict(title='พระองค์อื่นมาจากไหน?',story='เรื่องสมมติสำหรับทดสอบการส่งโจทย์ใหม่',seconds=45)
        board=motion_presets.board('legend')
        with patch.object(ref_director.ref_flow,'style_images',side_effect=AssertionError), patch.object(
                ref_director.ref_flow,'shot_outline',side_effect=AssertionError), patch.object(
                ref_director.ref_flow,'idea_references',side_effect=AssertionError), patch.object(
                ref_director.kie_reference,'ask_json',return_value=fixture()) as ask:
            film=asyncio.run(ref_director.plan_episode('',cfg,task,[board],lambda:None))
        self.assertEqual(film.mode,'cartoon')
        instructions,brief=ask.call_args.args[:2];brief=json.loads(brief)
        self.assertIn('mode=cartoon',instructions);self.assertNotIn('mode=legend',instructions)
        self.assertEqual(brief['title'],task['title']);self.assertEqual(brief['story'],task['story'])
        self.assertEqual(brief['reference'],[]);self.assertEqual(len(brief['shotsFromRef']),6)
        self.assertIn('ไม่เปลี่ยนทุกองค์เป็นทอง',brief['visual'])

    def test_validate_story_actions_without_the_time_travel_clock(self):
        valid=fixture()
        ref_director._validate_plan(valid,45,'',False,'legend')
        self.assertNotIn('travel',{s['place'] for p in valid['sections'] for s in p['shots']})
        flat=copy.deepcopy(valid)
        for p in flat['sections']:
            for s in p['shots']:s['place']='river'
        with self.assertRaisesRegex(ValueError,'ฉาก'):
            ref_director._validate_plan(flat,45,'',False,'legend')
        with self.assertRaises(ValueError):
            ref_director._validate_plan(valid,45,'',False,'cartoon')
        legacy=copy.deepcopy(valid);legacy['sections'][0]['shots'][0]['place']='clinic'
        with self.assertRaisesRegex(ValueError,'sets'):
            ref_director._validate_plan(legacy,45,'',False,'legend')

    def test_weak_visual_approval_is_blocked_before_voice(self):
        self.assertFalse(motion_presets.approved(dict(ok=True),'legend'))
        checks=dict.fromkeys(motion_presets.CHECKS['legend'],True)
        self.assertTrue(motion_presets.approved(dict(ok=True,checks=checks),'legend'))
        checks['actions']=False
        self.assertFalse(motion_presets.approved(dict(ok=True,checks=checks),'legend'))

    def test_review_cache_tracks_renderer_and_stops_rejected_art_before_voice(self):
        film=ref_director.Film.model_validate(fixture());cfg=config()
        task=dict(id='fixture',title='เรื่องใหม่',story='เรื่องสมมติทดสอบ',seconds=45)
        checks=dict.fromkeys(motion_presets.CHECKS['legend'],True)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);run=studio_steps.run_folder(root,cfg,task,production=True)
            core.write(run/'drawing.json',artwork())
            renderer=root/'renderer';renderer.mkdir()
            for name in ('ref_paper_stage.js','ref_paper_motion.js','ref_legend_stage.js'):
                (renderer/name).write_bytes((HERE/name).read_bytes())
            with patch.object(ref_director,'plan_episode',return_value=film), patch.object(
                    ref_stage,'HERE',renderer), patch.object(ref_stage,'proof'), patch.object(
                    ref_stage,'encode',side_effect=ValueError('offline encode boundary')), patch.object(
                    ref_director.voice_jobs,'make_voice') as voice, patch.object(
                    ref_director.kie_reference,'ask_json',return_value=dict(ok=True,checks=checks)) as ask:
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError,'offline encode'):
                        asyncio.run(ref_director.make_clip('',cfg,task,root,lambda:None,lambda key:None))
                self.assertEqual(ask.await_count,1)
                source=renderer/'ref_legend_stage.js';source.write_bytes(source.read_bytes()+b'\n// changed\n')
                with self.assertRaisesRegex(ValueError,'offline encode'):
                    asyncio.run(ref_director.make_clip('',cfg,task,root,lambda:None,lambda key:None))
                self.assertEqual(ask.await_count,2)
                self.assertEqual(core.read(run/'drawing.json')['_referenceStyle'],'thai-legend-paper')
                voice.assert_awaited()
            (run/'review/style.json').unlink()
            changed=artwork();changed['sothorn']+='<circle cx="200" cy="370" r="2" fill="#D4AE74"/>'
            core.write(run/'drawing.json',changed)
            with patch.object(ref_director,'plan_episode',return_value=film), patch.object(
                    ref_stage,'proof'), patch.object(ref_director.kie_reference,'ask_json',
                    return_value=dict(ok=False,checks=checks,reason='fixture rejection')), patch.object(
                    ref_director.voice_jobs,'make_voice') as voice:
                with self.assertRaisesRegex(ValueError,'ตรวจภาพ'):
                    asyncio.run(ref_director.make_clip('',cfg,task,root,lambda:None,lambda key:None))
                voice.assert_not_awaited()

    def test_new_scene_ids_render_with_the_same_paper_actors(self):
        data=fixture();art=artwork()
        renames={key:'new_'+key for key in [*data['sets'],*data['props']]}
        for field in ('sets','props'):data[field]={renames[k]:v for k,v in data[field].items()}
        art={renames.get(k,k):v for k,v in art.items()}
        for p in data['sections']:
            for s in p['shots']:
                s['place']=renames[s['place']]
                s['prop']=renames.get(s.get('prop',''),s.get('prop',''))
                s['focus']={'sothon_pull':'pull','sothon_ceremony':'ceremony',
                    'sothon_arrival':'walk','sothon_hook':'reveal'}.get(s.get('focus'),'point')
        film=ref_director._validate_plan(data,45,'',False,'legend')
        shots=[dict(s.model_dump(),start=i*2) for i,s in enumerate(film.shots())]
        with ref_stage.stage(film,art,shots,[]) as frame:
            for i in range(len(shots)):
                raw=frame(round((i*2+.7)*30),i)
                with Image.open(io.BytesIO(raw)) as image:
                    self.assertEqual(image.size,(720,1280))
                    self.assertGreater(max(ImageStat.Stat(image.convert('RGB')).stddev),12)
            self.assertNotEqual(hashlib.sha256(frame(75,1)).hexdigest(),hashlib.sha256(frame(95,1)).hexdigest())
