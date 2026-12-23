"""Horror template defaults, reference-free planning and visible shot coverage."""
import asyncio
import copy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, ImageChops, ImageStat

import horror_preset
import motion_presets
import motion_style
import ref_director
import ref_stage

HERE = Path(__file__).resolve().parent


def fixture():
    return json.loads((HERE / 'samples/folk-horror-film.json').read_text('utf8'))


class FolkHorrorTemplateTests(TestCase):
    def test_catalogue_and_new_story_without_reference(self):
        text = next(t for t in motion_style.catalogue() if t.startswith('[FolkHorror]'))
        cfg = dict(template=text, theme='เรื่องใหม่ของผู้ใช้', voice='keep')
        self.assertEqual(motion_presets.mode(cfg), 'horror')
        self.assertTrue(motion_presets.board('horror').is_file())
        data = fixture()
        film = ref_director.Film.model_validate(data)
        film.validate_story(30, '', False)
        motion_presets.validate(film, 'horror')
        art = json.loads((HERE / 'samples/folk-horror-art.json').read_text('utf8'))
        self.assertTrue(ref_stage.artwork(film, art))
        task = dict(title='ชื่อใหม่', story='เหตุการณ์ใหม่ที่ผู้ใช้เลือก', seconds=30)
        with patch.object(ref_director.kie_reference, 'ask_json', return_value=data) as ask:
            asyncio.run(ref_director.plan_episode('', cfg, task,
                [motion_presets.board('horror')], lambda: None))
        brief = json.loads(ask.call_args.args[1])
        self.assertEqual(brief['story'], task['story'])
        self.assertEqual(brief['title'], task['title'])
        self.assertEqual(brief['reference'], [])
        self.assertIn(horror_preset.RULES, ask.call_args.args[0])

    def test_requires_clues_and_solo_reactions(self):
        for target in ('clue', 'reaction'):
            data = fixture()
            for section in data['sections']:
                for shot in section['shots']:
                    if shot['focus'] == target:
                        shot['focus'] = 'wide'
            with self.subTest(target=target), self.assertRaises(ValueError):
                motion_presets.validate(ref_director.Film.model_validate(data), 'horror')
        data = fixture()
        for shot in (s for part in data['sections'] for s in part['shots']):
            if shot['focus'] == 'reaction':
                shot['left'], shot['right'] = 'helper', 'templeboy'
        with self.assertRaisesRegex(ValueError, 'ปฏิกิริยา'):
            motion_presets.validate(ref_director.Film.model_validate(data), 'horror')

    def test_counts_only_visible_poses(self):
        data = fixture()
        for i, shot in enumerate(s for part in data['sections'] for s in part['shots']):
            if shot.get('right') and not shot.get('left'):
                shot['left'] = shot['right']
            shot['right'], shot['pose'] = '', 'rest'
            shot['otherPose'] = 'walk' if i % 2 else 'point'
        with self.assertRaisesRegex(ValueError, 'การกระทำ'):
            motion_presets.validate(ref_director.Film.model_validate(data), 'horror')

    def test_rejects_unsupported_animal_cast(self):
        data = copy.deepcopy(fixture())
        data['cast']['helper']['role'] = 'dog'
        with self.assertRaisesRegex(ValueError, 'ตัวละครคน'):
            motion_presets.validate(ref_director.Film.model_validate(data), 'horror')

    def test_requires_all_visual_checks(self):
        checks = {key: True for key in horror_preset.CHECKS}
        self.assertTrue(motion_presets.approved(dict(ok=True, checks=checks), 'horror'))
        del checks['blocking']
        self.assertFalse(motion_presets.approved(dict(ok=True, checks=checks), 'horror'))

    def test_actual_renderer_shows_opening_clue_and_reaction(self):
        film = ref_director.Film.model_validate(fixture())
        art = json.loads((HERE / 'samples/folk-horror-art.json').read_text('utf8'))
        art['_referenceStyle'] = 'thai-folk-mystery'
        shots = [dict(shot.model_dump(), start=0) for shot in film.shots()]
        indices = {0, *(next(i for i, shot in enumerate(shots) if shot['focus'] == focus)
                         for focus in ('clue', 'reaction'))}
        with ref_stage.stage(film, art, shots, []) as render:
            for index in indices:
                first = Image.open(io.BytesIO(render(0, index))).convert('RGB')
                later = Image.open(io.BytesIO(render(30, index))).convert('RGB')
                self.assertGreater(ImageStat.Stat(first.convert('L')).stddev[0], 8)
                self.assertIsNotNone(ImageChops.difference(first, later).getbbox())

    def test_new_job_model_binding_preserves_existing_paid_work(self):
        async def stop_after_profile(*args, **kwargs):
            raise LookupError('test stops before provider work')
        cfg = dict(template='[FolkHorror] visual', voice='keep')
        for existing in ('new', 'drawing-abc-request.json', 'plan.json', 'render-model.json'):
            with self.subTest(existing=existing), TemporaryDirectory() as temporary:
                run = Path(temporary)
                if existing != 'new':
                    (run / existing).write_text('{"unchanged":true}', encoding='utf8')
                with patch('studio_steps.run_folder', return_value=run), patch.object(
                        ref_director, 'plan_episode', side_effect=stop_after_profile):
                    with self.assertRaises(LookupError):
                        asyncio.run(ref_director.make_clip('', cfg, dict(seconds=30), run, lambda: None, lambda: None))
                override = run / 'render-model.json'
                if existing == 'new':
                    self.assertEqual(json.loads(override.read_text('utf8')), {'version': 1, 'model': 'gpt-6-2-sol'})
                elif existing == 'render-model.json':
                    self.assertEqual(override.read_text('utf8'), '{"unchanged":true}')
                else:
                    self.assertFalse(override.exists())
                    self.assertEqual((run / existing).read_text('utf8'), '{"unchanged":true}')
