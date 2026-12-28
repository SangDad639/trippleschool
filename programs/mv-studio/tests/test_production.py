"""Offline production checks, with a temporary project and synthetic media."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pro/tools")]
import clips
import flow
import harness
import sheet
import songform
import vocal_sync


class Production(unittest.TestCase):
    def setUp(self):
        harness.entitled(self)  # these tests are about production output; access is covered by test_gates
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name).resolve() / "test-job"
        for folder in ("clips", "song", "video", "reference"):
            (self.d / folder).mkdir(parents=True)
        self.job = dict(id=self.d.name, song=dict(mode="new", songForm="reference"),
                        checkpoints=dict(vocalTiming=True, eachVideo=True, propSides=True),
                        budget=dict(capCredits=1000))
        self.write("job.json", self.job)

    def write(self, name, data):
        (self.d / name).write_text(json.dumps(data), encoding="utf8")

    def test_structure(self):
        self.write("reference/form.json", dict(possibleRepeats=[[44, 105], [106, 154]]))
        hook = "[Chorus]\nยังจำได้ไหม\n"
        verse = "[Verse]\nวันนั้น\n"
        with self.assertRaises(SystemExit):
            songform.prepare(self.d, (verse + hook)*2, 180, "folk")
        with self.assertRaises(SystemExit):
            songform.prepare(self.d, verse*13 + hook*3, 180, "folk")
        with self.assertRaises(SystemExit):
            songform.prepare(self.d, verse + hook*3, 180, "folk")
        self.assertIn("folk", songform.prepare(self.d, (verse + hook)*3, 180, "folk"))
        self.job["song"]["lyrics"] = "ของฉัน"
        self.write("job.json", self.job)
        songform.prepare(self.d, "ของฉัน", 180, "folk")

    def test_prop(self):
        left = Image.new("RGB", (320, 210), "blue")
        left.paste("yellow", (40, 40, 100, 110))
        a, b = self.d / "left.png", self.d / "right.png"
        left.save(a)
        out = self.d / "design/props/helmet.jpg"
        args = SimpleNamespace(out=out, title="หมวก", imgs=[a, b], labels="ใหม่",
                               axis="lr", anchor="Yellow sticker on left only")
        for wrong in (left, ImageOps.mirror(left)):
            wrong.save(b)
            with self.assertRaises(SystemExit):
                sheet.sides(args)
        Image.new("RGB", left.size, "blue").save(b)
        sheet.sides(args)
        desc = clips.refs_for(self.d, dict(id="c01", props=["helmet"]))[0][3]
        self.assertIn(args.anchor, desc)
        out.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            clips.prop_direction(out)

    def test_lyrics(self):
        text = '[0.3-2.3s] Shot 1 (CU): Mali sings: "กลับมา"'
        words = [(3, 4, "กลับ"), (4, 5, "มา"), (5, 6, "นะ")]
        def check(line):
            return vocal_sync.cues(line, dict(start=3, end=6), 2.7, words)
        self.assertIn("0.30-1.30s", check(text)[0][1])
        for wrong in ("กลับมานะ", "มา", "ไป"):
            with self.assertRaises(ValueError):
                check(text.replace("กลับมา", wrong))
        with self.assertRaises(ValueError):
            check(text.replace("2.3", "1.3").replace("กลับมา", "กลับ"))
        self.assertFalse(check("Shot 1 (CU): smiles"))

    def test_one_approval_for_all_clips(self):
        d = self.d
        rows = [dict(id=f"c0{i+1}", start=i*3, end=i*3+3, dur=3, state="todo", version=0)
                for i in range(2)]
        self.write("clips/clips.json", dict(total=6, clips=rows))
        self.write("song/lyrics_words.json", [dict(start=0, end=2, word="กลับมา")])
        (d / "clips/c01.txt").write_text('[0-3s] Shot 1 (CU): Mali sings: "กลับมา"', encoding="utf8")
        (d / "clips/c02.txt").write_text('[0-3s] Shot 1 (WS): forest', encoding="utf8")
        (d / "song/song.mp3").write_bytes(b"test")
        st = dict(state="running", flowEnabled=True, creditsUsed=0,
                  tasks=[dict(key="video", state="run")])
        sent = []
        def submit(args):
            chosen = clips.pick(clips.load(d / "clips/clips.json")["clips"], args.ids)
            clips.validate_vocal_cues(d, chosen)
            if args.dry:
                return
            sent.append([c["id"] for c in chosen])
            for c in chosen:
                clips.set_clip(d, c["id"], state="done", head=0, version=1, credits=40)
        with patch.object(flow.status, "PROJECTS", d.parent), patch("kie.request", return_value={"data":1000}), \
                patch.object(clips, "run", submit), patch.object(flow, "launch"), patch.object(flow.status, "ack"):
            self.write(".cmd_cursor", 0)
            self.write("status.json", st)
            flow.review(d, "")
            self.assertEqual(sent, [])
            st = clips.load(d / "status.json")
            gate = st["gate"]
            cmd = dict(action="approve", gate=gate["key"], token=gate["token"], at="test")
            gate["answered"] = dict(at="test", note="", pick=None)
            self.write("commands.jsonl", cmd)
            self.write("status.json", st)
            self.assertEqual(flow.consume(d, 1, cmd), "video")
            step = clips.load(d / "status.json")["flowStep"]
            self.assertFalse(flow.video(d, step))
            self.assertEqual(sent, [["c01", "c02"]])
            self.assertEqual(clips.load(d / "status.json")["gate"]["auto"], "assemble")
