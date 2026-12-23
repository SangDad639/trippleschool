"""Offline checks for the reference workflow. No KIE calls or project writes."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import clips
import suno


@unittest.skipUnless(clips.IS_PRO, "reference analysis requires Pro")
class ReferenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d = Path(self.temp.name)
        (self.d / "reference").mkdir()
        (self.d / "clips").mkdir()
        self.maps = clips.reference_map

    def write(self, name, data):
        (self.d / name).write_text(json.dumps(data), encoding="utf-8")

    def test_length_priority(self):
        song = dict(mode="new", seconds=180, referenceMode="match", lengthMode="reference")
        self.write("job.json", dict(song=song))
        with self.assertRaises(SystemExit):
            suno.target_seconds(self.d, 180)
        self.write("reference/song.json", dict(duration=337.2))
        self.assertEqual(suno.target_seconds(self.d, 180), 337)
        song["lengthMode"] = "manual"
        self.write("job.json", dict(song=song))
        self.assertEqual(suno.target_seconds(self.d, 337), 180)
        del song["referenceMode"]
        self.write("job.json", dict(song=song))
        self.assertFalse(clips.match_reference(self.d))
        self.assertEqual(suno.target_seconds(self.d, 90), 90)

    def test_every_cut_and_prompt(self):
        look = dict.fromkeys(self.maps.FIELDS, "none")
        look.update(size="CU", angle="eye", lens_feel="normal", move="pan left", transition="hard cut")
        edges = [0, 3, 3.5, 8, 14]
        shots = [dict(n=i, start=a, end=b, look=look)
                 for i, (a, b) in enumerate(zip(edges, edges[1:]), 1)]
        self.write("reference/shots.json", shots)
        source = self.maps.timeline(self.d, 7)
        rows = clips.clips_from_bounds([], self.maps.bounds(source, 4))
        cj = dict(clips=rows, handle=clips.HANDLE, total=7)
        self.maps.write_match(self.d, cj, source)
        mapping = clips.load(self.d / "clips/_shotmap.json")
        self.assertEqual(mapping, {"c01": [1, 2, 3], "c02": [4]})
        for chunk in (self.d / "clips/_shotmap.txt").read_text(encoding="utf-8").strip().split("\n\n"):
            title, text = chunk.split("\n", 1)
            (self.d / f"clips/{title.split()[0]}.txt").write_text(text, encoding="utf-8")
        clips.check_reference(self.d, cj, mapping)
        self.assertTrue((self.d / "clips/c02.txt").read_text(encoding="utf-8").startswith("[0.300-3.300s]"))
        path = self.d / "clips/c01.txt"
        text = path.read_text(encoding="utf-8")
        for bad in (text.split("\n", 1)[1], text.replace("#1;", "#2;"), text.replace("pan left", "static"),
                    text.replace("0.000-", "0.500-"), text.replace("wardrobe:", "missing:")):
            path.write_text(bad, encoding="utf-8")
            with self.assertRaises(ValueError):
                clips.check_reference(self.d, cj, mapping)

    def test_long_take_keeps_continuity(self):
        edges = self.maps.bounds([dict(start=0, end=92)], 44)
        self.assertEqual(edges[-1], 92)
        self.assertTrue(all(0 < b - a <= 44 for a, b in zip(edges, edges[1:])))
