"""Changed visuals receive a new review; unchanged paid reviews remain reusable."""
import asyncio
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, patch

import core
import motion_presets
import ref_director
import ref_stage

HERE = Path(__file__).resolve().parent


class TemplateReviewCacheTests(TestCase):
    def exercise(self, kind, tag, stem, extension=None):
        film = ref_director.Film.model_validate(json.loads((HERE / 'samples' / (stem + '-film.json')).read_text('utf8')))
        art = json.loads((HERE / 'samples' / (stem + '-art.json')).read_text('utf8'))
        cfg = dict(template='[' + tag + '] visual', voice='m')
        task = dict(title='offline cache test', story='preserve selected episode', seconds=30)
        verdict = dict(ok=True, checks=dict.fromkeys(motion_presets.CHECKS[kind], True))
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            run, renderer = root / 'run', root / 'renderer'
            run.mkdir(); renderer.mkdir()
            core.write(run / 'drawing.json', art)
            for name in ('ref_stage.js', *([extension] if extension else [])):
                shutil.copyfile(HERE / name, renderer / name)
            if kind == 'family':
                shutil.copytree(HERE / 'preset-assets/family', renderer / 'preset-assets/family')
            with patch('studio_steps.run_folder', return_value=run), \
                    patch.object(ref_director, 'plan_episode', new=AsyncMock(return_value=film)), \
                    patch.object(ref_stage, 'HERE', renderer), patch.object(ref_stage, 'proof'), \
                    patch('chat_clip.VoiceClient', return_value=SimpleNamespace(source={})), \
                    patch('chat_clip.voice_id', return_value='offline-voice'), \
                    patch.object(ref_director.voice_jobs, 'make_voice', new=AsyncMock()), \
                    patch.object(ref_stage, 'encode', side_effect=ValueError('offline encode boundary')), \
                    patch.object(ref_director.kie_reference, 'ask_json', new=AsyncMock(return_value=verdict)) as ask:
                def attempt():
                    with self.assertRaisesRegex(ValueError, 'offline encode boundary'):
                        asyncio.run(ref_director.make_clip('', cfg, task, root, lambda: None, AsyncMock()))
                attempt()
                receipts = {p: p.read_bytes() for p in run.glob('style-*-request.json')}
                self.assertEqual(len(receipts), 1)
                self.assertEqual(ask.await_count, 1)
                attempt()
                self.assertEqual(ask.await_count, 1)
                for index, name in enumerate(('ref_stage.js', *([extension] if extension else [])), start=2):
                    path = renderer / name
                    path.write_bytes(path.read_bytes() + b'\n// changed renderer\n')
                    attempt()
                    self.assertEqual(ask.await_count, index)
                    self.assertEqual(len(list(run.glob('style-*-request.json'))), index)
                    for old_path, original in receipts.items():
                        self.assertEqual(old_path.read_bytes(), original)
                    attempt()
                    self.assertEqual(ask.await_count, index)

    def test_horror_renderer_invalidates_the_paid_review_stage(self):
        self.exercise('horror', 'FolkHorror', 'folk-horror')

    def test_pet_renderer_invalidates_the_paid_review_stage(self):
        self.exercise('pet', 'PetStory', 'pet-story', 'ref_pet_story.js')

    def test_family_renderer_invalidates_the_paid_review_stage(self):
        self.exercise('family', 'FamilyDoubleMeaning', 'family-double-meaning', 'ref_rural_stage.js')
