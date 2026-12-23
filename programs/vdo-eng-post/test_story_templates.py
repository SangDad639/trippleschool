"""Reusable pet/family presets: schema, planner and actual offline animation."""
import asyncio
import copy
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import providers
import motion_presets
import motion_style
import ref_director
import ref_stage

HERE = Path(__file__).resolve().parent
CASES = [('pet', 'PetStory', 'pet-story'), ('family', 'FamilyDoubleMeaning', 'family-double-meaning')]


def fixture(stem, suffix='film'):
    return json.loads((HERE / 'samples' / f'{stem}-{suffix}.json').read_text('utf8'))


class StoryTemplateTests(TestCase):
    def test_catalogue_assets_schema_and_new_topic_planner(self):
        for kind, tag, stem in CASES:
            with self.subTest(kind=kind):
                text = next(t for t in motion_style.catalogue() if t.startswith('[' + tag + ']'))
                cfg = dict(template=text, theme='เรื่องใหม่ของผู้ใช้', voice='keep')
                self.assertEqual(motion_presets.mode(cfg), kind)
                self.assertTrue(motion_presets.board(kind).is_file())
                self.assertTrue((HERE / ('docs/' + stem + '-template.md')).is_file())
                data = fixture(stem)
                film = ref_director.Film.model_validate(data)
                film.validate_story(60, '', False)
                motion_presets.validate(film, kind)
                task = dict(title='รักษาชื่อใหม่', story='รักษาเหตุการณ์ใหม่', seconds=60)
                with patch.object(ref_director.kie_reference, 'ask_json', return_value=data) as ask:
                    result = asyncio.run(ref_director.plan_episode('', cfg, task,
                        [motion_presets.board(kind)], lambda: None))
                brief = json.loads(ask.call_args.args[1])
                self.assertEqual(brief['story'], task['story'])
                self.assertEqual(brief['title'], task['title'])
                self.assertEqual(len(result.lines()), 6)
                self.assertEqual(len(result.shots()), 30)
                self.assertEqual(brief['targetShots'], 33)

    def test_reject_unmoving_or_missing_animal(self):
        for kind, _, stem in CASES:
            data = fixture(stem)
            for part in data['sections']:
                for shot in part['shots']:
                    shot.update(pose='rest', otherPose='rest', close=False, view='wide')
            with self.assertRaises(ValueError):
                motion_presets.validate(ref_director.Film.model_validate(data), kind)
        data = fixture('pet-story')
        data['cast']['puppy']['role'] = 'm'
        with self.assertRaises(ValueError):
            motion_presets.validate(ref_director.Film.model_validate(data), 'pet')

    def test_pet_camera_and_action_animation(self):
        data = fixture('pet-story')
        art = fixture('pet-story', 'art')
        for species in ('cat', 'dog'):
            variant = copy.deepcopy(data)
            variant['cast']['puppy']['role'] = species
            film = ref_director.Film.model_validate(variant)
            shot = dict(film.shots()[0].model_dump(), start=0, left='owner', right='puppy',
                        speaker='', focus='pet', close=True, otherPose='rest')
            target = dict(shot, speaker='puppy', focus='reaction')
            shots = [shot, target, dict(shot, otherPose='jump'), dict(shot, otherPose='scratch')]
            with ref_stage.stage(film, art, shots, [.3] * 1800) as frame:
                images = [frame(21, i) for i in range(4)]
            self.assertEqual(images[0], images[1])
            self.assertEqual(len(set(images)), 3)

    def test_new_covers_and_private_paths(self):
        import start
        with patch.object(start.api, 'HERE', HERE):
            for number in (100, 101, 102):
                self.assertEqual(start.static(f'previews/{number}.gif').status_code, 200)
            for path in ('previews/105.gif', 'previews/../state.json', 'preset-assets/family/yard.jpg'):
                self.assertEqual(start.static(path).status_code, 404)
