"""No production accounts, speech requests, uploads or service restarts."""
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient
import desktop_auth
import launch
import launch_guard
import start

ROOT=Path(__file__).resolve().parent


class TemplateDistributionTests(TestCase):
    def test_build_metadata_is_available_but_work_stays_protected(self):
        with patch.object(desktop_auth,'session',dict(allowed=False,checked=0,user=None,error='fixture')):
            client=TestClient(start.app,base_url=start.URL,headers={"origin":start.URL})
            self.addCleanup(client.close)
            response=client.get('/build-info')
            self.assertEqual(response.status_code,200)
            self.assertEqual(set(response.json()),{'product','version','build','app'})
            self.assertEqual(response.json()['version'],'0.3.11')
            self.assertEqual(client.get('/state').status_code,401)
            self.assertEqual(client.post('/action/run',json={}).status_code,401)

    def test_updater_entrypoint_keeps_manual_and_startup_browser_preferences(self):
        for args,wants_open in [(['launch.py','--open'],True),(['launch.py'],False)]:
            with self.subTest(args=args),patch.object(sys,'argv',args),patch.object(launch,'update') as update,patch.object(launch_guard,'main',return_value=0) as guarded:
                self.assertEqual(launch.main(),0)
                update.assert_called_once()
                guarded.assert_called_once_with(open_browser=wants_open)
        self.assertIn('launch.py --open',(ROOT/'VDO ENG Post.cmd').read_text('utf8'))

    def test_offline_gallery_and_build_include_both_shared_templates(self):
        spec=importlib.util.spec_from_file_location('verified_builder',ROOT/'build.py')
        builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
        for name in ('launch.py','launch_guard.py','previews/105.gif','previews/105.jpg','previews/99.gif','previews/100.gif',
                     'heartbreak_preset.py','ref_heartbreak.js','previews/106.gif','previews/106.jpg',
                     'horror_preset.py','previews/103.gif','previews/103.jpg','docs/folk-horror-template.md',
                     'samples/folk-horror-film.json','samples/folk-horror-art.json',
                     'health_preset.py','ref_body_stage.js','previews/104.gif','previews/104.jpg',
                     'docs/body-mechanism-template.md','samples/body-mechanism-film.json','samples/body-mechanism-art.json',
                     'samples/body-lung-film.json','samples/body-lung-art.json',
                     'ref_business_template.js','ref_legend_stage.js','samples/business-film.json','samples/legend-film.json',
                     'previews/101.gif','previews/101.jpg','previews/102.gif','previews/102.jpg',
                     'ref_pet_story.js','ref_rural_stage.js','docs/pet-story-template.md',
                     'docs/family-double-meaning-template.md','preset-assets/family/yard.jpg',
                     'samples/pet-story-film.json','samples/family-double-meaning-film.json'):
            self.assertIn(name,builder.FILES)
        # Gallery checks must not depend on a locally downloaded release archive.
        # The production baseline digest check remains untouched.
        archive=BytesIO()
        with ZipFile(archive,'w') as fixture:
            fixture.writestr(builder.PREFIX+builder.DEMO,'let voiceChoices=[];')
        archive.seek(0)
        with patch.object(builder,'baseline',side_effect=lambda: ZipFile(archive)):
            html=builder.offline_demo()
        self.assertIn('เรื่องเล่าตำนานพระ',html)
        self.assertIn('เรื่องเล่าธุรกิจทำเงิน',html)
        self.assertIn('เรื่องหลอนวัดชนบท',html)
        self.assertIn('ไขความลับร่างกาย',html)
        self.assertIn('BodyMechanism',html)
        self.assertIn('สัตว์เลี้ยงคิดอะไรอยู่?',html)
        self.assertIn('ผัวเมียชวนคิดลึก',html)
        modes=re.search(r'const releasedModes=new Set\(\[([^\]]+)\]\)',html).group(1)
        self.assertEqual(len(re.findall("'([^']+)'",modes)),11)
        self.assertIn('BuddhaLegend',modes);self.assertIn('BusinessStory',modes)
        self.assertIn('ชีวิตติดเกรียน',html)
        self.assertIn('SchoolComedy',modes)
        self.assertIn('วิชาคนอกหัก',html)
        self.assertIn('HeartbreakClass',modes)
        self.assertIn('FolkHorror',modes)
        self.assertIn('PetStory',modes);self.assertIn('FamilyDoubleMeaning',modes)
        self.assertNotIn('AppData\\Local',html)
