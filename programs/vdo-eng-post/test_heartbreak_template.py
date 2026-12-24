"""Offline contract for the object-to-relationship template."""
from types import SimpleNamespace
from unittest import TestCase

import heartbreak_preset as preset
import motion_presets
import motion_style
import providers  # Configure the bundled runtime before importing the renderer.
import ref_stage


def storyboard(obj):
    parts = [(obj,), (obj,), ('turn',), ('search', 'chat'), ('delete',), ('heal', obj)]
    return SimpleNamespace(mode='cartoon', sections=[
        SimpleNamespace(shots=[SimpleNamespace(prop=cue) for cue in cues]) for cues in parts
    ])


class HeartbreakTemplateTests(TestCase):
    def test_catalogue_and_six_openings(self):
        text = next(t for t in motion_style.catalogue() if t.startswith('[HeartbreakClass]'))
        self.assertEqual(text, '[HeartbreakClass] ' + preset.VISUAL)
        self.assertEqual(motion_presets.mode(dict(template=text)), 'heartbreak')
        self.assertTrue(motion_presets.board('heartbreak').is_file())
        self.assertEqual(motion_presets.film_mode('heartbreak'), 'cartoon')
        self.assertEqual(len(preset.GUIDE), 6)
        for obj in preset.OBJECTS:
            with self.subTest(obj=obj):
                film = storyboard(obj)
                layout = preset.layout(film)
                self.assertEqual(layout['object'], obj)
                self.assertEqual(layout['frames'][-1]['cue'], 'loop')
                self.assertEqual(ref_stage.artwork(film, layout), {})
                layout['frames'].pop()
                with self.assertRaises(ValueError):
                    ref_stage.artwork(film, layout)

    def test_mixed_opening_and_missing_evidence_are_rejected(self):
        film = storyboard('key')
        film.sections[1].shots[0].prop = 'eraser'
        with self.assertRaises(ValueError):
            preset.layout(film)
        film = storyboard('tape')
        for section in film.sections[2:5]:
            for shot in section.shots:
                shot.prop = 'turn'
        with self.assertRaises(ValueError):
            preset.layout(film)
