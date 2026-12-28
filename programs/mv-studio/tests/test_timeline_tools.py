"""Song waveform and the timeline as a file for other editing programs."""
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import fixtures_jobs as jobs
import harness  # noqa: F401
import dressing
import reviews
import timeline
import timeline_file
import wave_peaks
from test_timeline import Case


class Wave(unittest.TestCase):
    def test_loud_and_quiet_places_are_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            song = Path(tmp) / "a.mp3"
            jobs.subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=duration=4", "-af", "volume='if(lt(t,2),0,1)':eval=frame", str(song)], **jobs.QUIET)
            peaks = wave_peaks.of(song)
        self.assertAlmostEqual(len(peaks), 4 * wave_peaks.PER_SECOND, delta=4)
        self.assertLess(max(peaks[:35]), 5)
        self.assertGreater(min(peaks[45:75]), 60)
        self.assertLessEqual(max(peaks), 100)

    def test_a_broken_song_gives_no_wave_instead_of_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.mp3").write_bytes(b"nothing")
            self.assertEqual(wave_peaks.of(Path(tmp) / "a.mp3"), [])


class Export(Case):
    def test_every_cut_is_in_both_files_at_the_right_frame(self):
        self.do(timeline.move, self.ids()[3], 1)
        self.do(dressing.dress, self.ids()[2], {"into": {"type": "dissolve", "frames": 6}, "rate": 0.5})
        tl = timeline.view(self.d)
        made = timeline_file.write(self.d)
        self.assertEqual([p.suffix for p in made["files"]], [".xml", ".edl"])
        root = ET.parse(made["files"][0]).getroot()
        clips = root.findall(".//video//clipitem")
        self.assertEqual([(int(c.findtext("start")), int(c.findtext("end"))) for c in clips], [(s["start"], s["end"]) for s, _ in timeline.runs(tl)])
        first = clips[0]
        take = tl["takes"][tl["shots"][0]["take"]]
        self.assertEqual(int(first.findtext("in")), round(take["head"] * 24) + tl["shots"][0]["in"])
        self.assertTrue(all(c.find("file").get("id") for c in clips))
        self.assertTrue(root.find(".//audio//clipitem") is not None)
        edl = made["files"][1].read_text(encoding="utf-8")
        self.assertEqual(edl.count(" V     "), len(clips))
        self.assertIn("M2 ", edl)  # the slow shot

    def test_what_another_program_must_redo_by_hand_is_listed(self):
        self.do(dressing.dress, self.ids()[2], {"look": {"preset": "bw"}})
        self.assertTrue(any("สี" in line for line in timeline_file.write(self.d)["notes"]))

    def test_a_cut_without_pictures_is_not_exported(self):
        self.do(timeline.lock, [self.ids()[0]], True)
        (self.d / "clips/c02.mp4").unlink()
        with self.assertRaises(reviews.Blocked):
            timeline_file.write(self.d)


del Case

if __name__ == "__main__":
    unittest.main()
