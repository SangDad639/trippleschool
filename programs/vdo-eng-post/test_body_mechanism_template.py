"""Reference-free body diagrams: real planner validation and offline Canvas rendering."""
import asyncio
import copy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image, ImageChops, ImageStat

import health_preset
import motion_presets
import ref_director
import ref_stage

HERE = Path(__file__).resolve().parent


def fixture(stem='body-mechanism', kind='film'):
    return json.loads((HERE / 'samples' / (stem + '-' + kind + '.json')).read_text('utf8'))


class BodyMechanismTests(unittest.TestCase):
    def test_both_body_systems_plan_without_a_reference(self):
        for stem in ('body-mechanism', 'body-lung'):
            cfg = dict(template='[BodyMechanism] ' + health_preset.VISUAL, theme='หัวข้อเฉพาะผู้ใช้',
                       narration='ภาษาที่ผู้ใช้เลือก', seriesNotes='ข้อแก้เฉพาะตอน', tone='กระชับ')
            task = dict(title='เรื่องใหม่ของผู้ใช้', story='ประเด็นที่ผู้ใช้เลือก', seconds=15)
            with patch.object(ref_director.kie_reference, 'ask_json', return_value=fixture(stem)) as ask:
                film = asyncio.run(ref_director.plan_episode('', cfg, task, [], lambda: None))
            film.validate_story(15, '', False)
            motion_presets.validate(film, 'health')
            brief = json.loads(ask.call_args.args[1])
            self.assertEqual(brief['title'], task['title'])
            self.assertEqual(brief['story'], task['story'])
            self.assertEqual(brief['narration'], cfg['narration'])
            self.assertEqual(brief['reference'], [])
            self.assertIn(health_preset.RULES, ask.call_args.args[0])
            self.assertEqual(film.mode, 'infographic')
            self.assertEqual(film.cast, {})

    def test_invalid_visual_semantics_are_rejected(self):
        variants = []
        data = fixture(); data['sections'][0]['shots'][0]['left'] = 'kidney_icon'; variants.append(data)
        data = fixture(); data['sections'][2]['shots'][0]['fact'] = 'ชื่อไม่ครบ'; variants.append(data)
        data = fixture(); data['sections'][2]['shots'][0]['left'] = 'bladder'; variants.append(data)
        data = fixture(); data['sections'][2]['shots'][0]['focus'] = 'person'; variants.append(data)
        data = fixture(); data['sections'][2]['shots'][0]['sound'] = 'pop'; variants.append(data)
        data = fixture(); data['sections'][2]['shots'][0]['effect'] = 'shock'; variants.append(data)
        data = fixture(); data['sections'][1]['shots'][0]['source'] = 'https://user:secret@example.com/'; variants.append(data)
        data = fixture(); data['sections'][1]['shots'][0]['source'] = ''; variants.append(data)
        data = fixture(); data['props']['unused'] = 'ไม่ใช้'; variants.append(data)
        for i, data in enumerate(variants):
            with self.subTest(i=i), self.assertRaises(ValueError):
                film = ref_director.Film.model_validate(data)
                film.validate_story(15, '', False)

    def test_explicit_split_and_change_need_valid_icon_roles(self):
        for focus in ('change', 'split'):
            data = fixture()
            data['sections'][2]['shots'][0]['focus'] = focus
            if focus == 'split':
                data['sections'][2]['shots'][0].update(left='', right='urine', fact='กระเพาะปัสสาวะ|ปัสสาวะ')
            film = ref_director.Film.model_validate(data)
            health_preset.validate(film)
            bad = copy.deepcopy(data)
            bad['sections'][2]['shots'][0]['right'] = ''
            bad['sections'][2]['shots'][0]['left'] = ''
            bad['sections'][2]['shots'][0]['fact'] = 'กระเพาะปัสสาวะ'
            with self.assertRaises(ValueError):
                health_preset.validate(ref_director.Film.model_validate(bad))

    def test_bad_citation_urls_fail_before_drawing(self):
        for source in ('https://example.org:99999/path', 'https://bad host.org/path',
                       'https://example.org/has space', 'https://example.org\\bad',
                       'https://%broken.org/', 'https://user:secret@example.org/'):
            data = fixture()
            data['sections'][1]['shots'][0]['source'] = source
            with self.subTest(source=source), self.assertRaises(ValueError):
                ref_director.Film.model_validate(data).validate_story(15, '', False)

    def test_real_stage_is_visible_and_moves_inside_the_diagram(self):
        for stem in ('body-mechanism', 'body-lung'):
            film = ref_director.Film.model_validate(fixture(stem))
            drawings = fixture(stem, 'art')
            shots = [dict(s.model_dump(), start=0) for s in film.shots()]
            with ref_stage.stage(film, drawings, shots, []) as frame:
                first = Image.open(io.BytesIO(frame(0, 0)))
                early = Image.open(io.BytesIO(frame(6, 3)))
                late = Image.open(io.BytesIO(frame(45, 3)))
                self.assertGreater(ImageStat.Stat(first.crop((0, 300, 720, 1050)).convert('L')).stddev[0], 8)
                delta = ImageChops.difference(early, late).crop((0, 300, 720, 1050))
                self.assertGreater(sum(ImageStat.Stat(delta).mean), .1)
                for i in range(len(shots)):
                    im = Image.open(io.BytesIO(frame(24, i)))
                    self.assertGreater(ImageStat.Stat(im.convert('L')).stddev[0], 8)

    def test_review_requires_every_body_check(self):
        verdict = dict(ok=True, checks=dict.fromkeys(health_preset.CHECKS, True))
        self.assertTrue(motion_presets.approved(verdict, 'health'))
        verdict['checks']['mechanism'] = False
        self.assertFalse(motion_presets.approved(verdict, 'health'))

    def test_layouts_and_explicit_anatomy_regions_render(self):
        # Synthetic renderer probes, not additional medical episodes.
        for focus in health_preset.LAYOUTS:
            data = fixture()
            index = 3
            if focus in health_preset.ANATOMY:
                for shot in data['sections'][0]['shots']:
                    shot['focus'] = focus
                index = 0
            else:
                shot = data['sections'][2]['shots'][0]
                shot.update(focus=focus, left='', right='', prop='bladder', fact='กระเพาะปัสสาวะ')
                if focus in ('flow', 'blocked', 'recap', 'factors', 'change'):
                    shot.update(left='kidney_icon', fact='ไต|กระเพาะปัสสาวะ')
                elif focus == 'split':
                    shot.update(right='urine', fact='กระเพาะปัสสาวะ|ปัสสาวะ')
            film = ref_director.Film.model_validate(data)
            health_preset.validate(film)
            shots = [dict(s.model_dump(), start=0) for s in film.shots()]
            with ref_stage.stage(film, fixture(kind='art'), shots, []) as frame:
                for n in (0, 18, 45):
                    im = Image.open(io.BytesIO(frame(n, index)))
                    self.assertGreater(ImageStat.Stat(im.convert('L')).stddev[0], 8)

    def test_anatomy_requires_a_region_and_stays_in_the_opening(self):
        for focus in ('hook', 'hook_leg', 'person'):
            data = fixture()
            data['sections'][0]['shots'][0]['focus'] = focus
            with self.subTest(focus=focus), self.assertRaises(ValueError):
                ref_director.Film.model_validate(data).validate_story(15, '', False)
        data = fixture()
        data['sections'][2]['shots'][0]['focus'] = 'hook_chest'
        with self.assertRaises(ValueError):
            ref_director.Film.model_validate(data).validate_story(15, '', False)

    def test_old_modes_and_serialization_remain_compatible(self):
        film = ref_director.Film.model_validate(fixture())
        self.assertEqual(set(film.model_dump()), {'mode', 'cast', 'map', 'sets', 'props', 'sections', 'caption'})
        for tag, kind in [('BuddhaLegend', 'legend'),
                          ('BusinessStory', 'business'), ('TimeTravelToon', 'cartoon'), ('MapDocumentary', 'map')]:
            self.assertEqual(motion_presets.mode(dict(template='[' + tag + '] unchanged')), kind)
        self.assertEqual(motion_presets.mode(dict(template='[BodyMechanism] preset')), 'health')

    def test_program_pipeline_uses_body_renderer_review_and_six_voice_sections(self):
        film = ref_director.Film.model_validate(fixture())
        cfg = dict(template='[BodyMechanism] ' + health_preset.VISUAL, voice='m')
        task = dict(title='ตัวอย่างทดสอบ', story='การกรองและเก็บปัสสาวะ', seconds=15)
        verdict = dict(ok=True, checks=dict.fromkeys(health_preset.CHECKS, True))
        with TemporaryDirectory() as temporary:
            run = Path(temporary)

            async def fake_stage(_run, stage, *_args):
                return dict(art=fixture(kind='art')) if stage == 'drawing' else verdict

            def fake_encode(_film, drawings, folder, seconds, stopped):
                self.assertEqual(drawings['_referenceStyle'], 'body-infographic')
                self.assertEqual(seconds, 15)
                (folder / 'partial.mp4').write_bytes(b'OFFLINE TEST ONLY')
                return dict(seconds=15, shots=9)

            with patch('studio_steps.run_folder', return_value=run), \
                    patch.object(ref_director, 'plan_episode', new=AsyncMock(return_value=film)), \
                    patch.object(ref_director, '_stage_reply', new=AsyncMock(side_effect=fake_stage)) as review, \
                    patch('chat_clip.VoiceClient', return_value=SimpleNamespace(source={})), \
                    patch('chat_clip.voice_id', return_value='offline-voice'), \
                    patch.object(ref_director.voice_jobs, 'make_voice', new=AsyncMock()) as voices, \
                    patch.object(ref_stage, 'encode', side_effect=fake_encode):
                movie = asyncio.run(ref_director.make_clip('', cfg, task, run, lambda: None, AsyncMock()))
            self.assertTrue(Path(movie).is_file())
            self.assertTrue((run / 'review/proof.jpg').is_file())
            self.assertEqual(review.await_count, 2)
            self.assertTrue(review.await_args.args[1].startswith('style-health-'))
            self.assertIn('ไม่มีคน', review.await_args.args[2])
            voices.assert_awaited_once()
            self.assertEqual(len(voices.await_args.args[1]), 6)
            cached = json.loads((run / 'review/style.json').read_text('utf8'))
            self.assertIn('cartoonFingerprint', cached)
            self.assertIn('presetFingerprint', cached)


if __name__ == '__main__':
    unittest.main()
