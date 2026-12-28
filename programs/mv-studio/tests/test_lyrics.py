"""Thai Lyric Studio: the words the owner wrote, timed by line and word, checked, and written as subtitle files."""
import tempfile
import unittest
from pathlib import Path

import fixtures_jobs as jobs
import harness  # noqa: F401
import lyric_edit
import lyric_files
import reviews
import statusio
import timeline

WORDS = [dict(word="[Verse]\nคืน", start=0.5, end=0.9), dict(word="นี้ ", start=0.9, end=1.4), dict(word="ไม่มีใคร\n", start=1.4, end=2.6),
         dict(word="ฝน", start=4, end=4.6), dict(word="ตก", start=4.6, end=5.4)]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = jobs.legacy_job(Path(tmp.name).resolve(), "clips", media=False)
        statusio.write(self.d / "song/lyrics_words.json", WORDS)

    def save(self, lines=None, rev=None, **kw):
        doc = lyric_edit.load(self.d)
        return lyric_edit.save(self.d, rev=doc["rev"] if rev is None else rev, lines=lines or doc["lines"], style=kw.get("style", doc["style"]),
                               names=kw.get("names", doc["names"]))

    def why(self, lines, names=()):
        return {(p["id"], p["why"]) for p in lyric_edit.check(lines, 12.011, names)}


class Loading(Case):
    def test_lines_come_from_the_song_with_word_times(self):
        doc = lyric_edit.load(self.d)
        self.assertEqual([(line["text"], line["start"], line["end"]) for line in doc["lines"]], [("คืนนี้ ไม่มีใคร", 0.5, 2.6), ("ฝนตก", 4, 5.4)])
        self.assertEqual([w["text"] for w in doc["lines"][0]["words"]], ["คืน", "นี้ ", "ไม่มีใคร"])
        self.assertFalse((self.d / "edit/lyrics.json").exists())

    def test_songs_with_line_times_only_work_too(self):
        (self.d / "song/lyrics_words.json").unlink()
        statusio.write(self.d / "song/lines.json", [dict(start=1, end=3, text="สวัสดี")])
        self.assertEqual(lyric_edit.load(self.d)["lines"][0]["words"], [])

    def test_a_song_without_words_is_empty_not_broken(self):
        (self.d / "song/lyrics_words.json").unlink()
        self.assertEqual(lyric_edit.load(self.d)["lines"], [])


class Saving(Case):
    def test_the_originals_stay_and_undo_brings_back_the_words(self):
        before = (self.d / "song/lyrics_words.json").read_bytes()
        lines = lyric_edit.load(self.d)["lines"]
        lines[0]["text"] = "คืนนี้ ไม่มีเธอ"
        self.save(lines)
        self.assertEqual(lyric_edit.load(self.d)["lines"][0]["text"], "คืนนี้ ไม่มีเธอ")
        self.assertEqual((self.d / "song/lyrics_words.json").read_bytes(), before)
        doc = lyric_edit.undo(self.d, rev=1)
        self.assertEqual(doc["lines"][0]["text"], "คืนนี้ ไม่มีใคร")

    def test_word_times_that_no_longer_fit_the_text_are_dropped(self):
        lines = lyric_edit.load(self.d)["lines"]
        lines[0]["text"] = "คำใหม่ทั้งบรรทัด"
        doc = self.save(lines)
        self.assertEqual(doc["lines"][0]["words"], [])
        self.assertEqual(len(doc["lines"][1]["words"]), 2)

    def test_typing_mistakes_the_eye_cannot_see_are_repaired(self):
        lines = lyric_edit.load(self.d)["lines"]
        lines[1]["text"] = "  เเสง นํ้า\u200b  ตา "
        self.assertEqual(self.save(lines)["lines"][1]["text"], "แสง น้ำ ตา")

    def test_an_old_page_cannot_overwrite_newer_words(self):
        self.save()
        with self.assertRaises(timeline.Stale):
            self.save(rev=0)

    def test_nonsense_is_refused(self):
        good = lyric_edit.load(self.d)["lines"]
        for bad in ([{**good[0], "start": "0"}], [{**good[0], "end": float("nan")}], [{"id": "l01"}], "x", [{**good[0], "text": "ก" * 2000}],
                    [{**good[0], "start": 3, "end": 2}], [good[0], good[0]]):
            with self.subTest(bad=str(bad)[:60]), self.assertRaises(reviews.Blocked):
                self.save(bad)
        for style in ({"preset": "x"}, {"preset": "clean", "accent": "red"}, {"preset": "clean", "size": 9}):
            with self.subTest(style=style), self.assertRaises(reviews.Blocked):
                self.save(style=style)


class Checking(Case):
    def line(self, i, start, end, text):
        return dict(id=f"l{i}", start=start, end=end, text=text, words=[])

    def test_each_kind_of_problem_is_named(self):
        found = self.why([self.line(1, 0, 3, "ปกติดี"), self.line(2, 2.5, 4, "ทับกัน"), self.line(3, 5, 5.2, "สั้น"),
                          self.line(4, 6, 7, "คำเยอะ มาก " * 5), self.line(6, 8, 9, "กี่่"), self.line(5, 11, 15, "เลยเพลง")])
        self.assertEqual(found, {("l2", "overlap"), ("l3", "short"), ("l4", "fast"), ("l5", "outside"), ("l6", "marks")})

    def test_a_name_must_be_spelled_the_way_it_was_locked(self):
        lines = [self.line(1, 0, 2, "รอ ใบเตย อยู่"), self.line(2, 3, 5, "รอ ใบเต๋ย อยู่"), self.line(3, 6, 8, "ไม่มีชื่อ")]
        self.assertEqual(self.why(lines, ["ใบเตย"]), {("l2", "spelling")})

    def test_a_line_too_wide_for_a_phone_is_named(self):
        self.assertEqual(self.why([self.line(1, 0, 9, "ก" * 90)]), {("l1", "wide")})
        self.assertEqual(self.why([self.line(1, 0, 9, "กขคงจ " * 9)]), set())  # can be broken at a space


class Originals(Case):
    def test_the_owners_words_replace_what_was_heard_and_keep_the_times(self):
        lines = [dict(id=f"l{i}", start=i * 2, end=i * 2 + 1.5, text=t, words=[]) for i, t in enumerate(
            ["คืนนี้ไม่มีใคร", "ฝนตกลงมาก", "อย่าเพิ่งไป", "ลาก่อน"])]
        got = lyric_edit.use_original(lines, "[Verse]\nคืนนี้ไม่มีใคร\nฝนตกลงมา\n\n[Chorus]\nอย่าเพิ่งไปนะ\nบรรทัดที่ไม่ได้ร้องเลย\nลาก่อน\n")
        self.assertEqual([line["text"] for line in got["lines"]], ["คืนนี้ไม่มีใคร", "ฝนตกลงมา", "อย่าเพิ่งไปนะ", "ลาก่อน"])
        self.assertEqual([line["start"] for line in got["lines"]], [0, 2, 4, 6])
        self.assertEqual(got["missing"], ["บรรทัดที่ไม่ได้ร้องเลย"])

    def test_a_repeated_hook_can_differ_in_the_last_round(self):
        lines = [dict(id=f"l{i}", start=i * 2, end=i * 2 + 1.5, text=t, words=[]) for i, t in enumerate(["รักเธอ", "รักเธอ", "รักเธอตลอดไป"])]
        got = lyric_edit.use_original(lines, "รักเธอ\nรักเธอ\nรักเธอตลอดกาล")
        self.assertEqual([line["text"] for line in got["lines"]], ["รักเธอ", "รักเธอ", "รักเธอตลอดกาล"])


class Files(Case):
    def test_srt_and_lrc_carry_the_same_times(self):
        made = lyric_files.export(self.d)
        srt = made["srt"].read_text(encoding="utf-8")
        self.assertIn("1\n00:00:00,500 --> 00:00:02,600\nคืนนี้ ไม่มีใคร\n", srt)
        self.assertIn("[00:04.00]ฝนตก", made["lrc"].read_text(encoding="utf-8"))

    def test_the_highlight_follows_the_sung_words(self):
        doc = lyric_edit.load(self.d)
        ass = lyric_files.ass_text(doc, (1920, 1080), {**doc["style"], "preset": "karaoke"})
        self.assertIn(r"{\kf40}คืน{\kf50}นี้ {\kf120}ไม่มีใคร", ass)
        self.assertIn("PlayResX: 1920", ass)

    def test_a_vowel_never_leaves_its_letter(self):
        parts = lyric_files.syllables("น้ำตาที่รู้")
        self.assertEqual("".join(parts), "น้ำตาที่รู้")
        self.assertTrue(all(not lyric_edit.MARK.match(p) for p in parts))

    def test_a_long_line_is_broken_at_a_space_and_shrunk_when_there_is_none(self):
        two = lyric_files.fitted("คืนนี้ไม่มีใครอยู่ตรงนี้ แต่ฉันยังรอเธออยู่ที่เดิมเสมอ", 900, 80)
        self.assertEqual(two[0].count("\n"), 1)
        one = lyric_files.fitted("คืนนี้ไม่มีใครอยู่ตรงนี้แต่ฉันยังรอเธอ", 700, 80)
        self.assertLess(one[1], 80)

    def test_text_cannot_smuggle_in_commands(self):
        lines = lyric_edit.load(self.d)["lines"]
        lines[0]["text"] = r"{\pos(0,0)}ฮา\N"
        doc = self.save(lines)
        ass = lyric_files.ass_text(doc, (1280, 720), doc["style"])
        self.assertNotIn(r"{\pos(0,0)}", ass)

    def test_every_preset_renders(self):
        for name in lyric_files.PRESETS:
            with self.subTest(preset=name):
                picture = lyric_files.sample(self.d, (640, 360), {"preset": name}, 1.5)
                self.assertGreater(len(set(picture)), 4)  # something was drawn


class CarriedTimes(unittest.TestCase):
    """A corrected word keeps the times of the words around it."""
    WORDS = [{"text": "ฝน", "start": 1.0, "end": 1.4}, {"text": "ตก", "start": 1.5, "end": 1.9}, {"text": "ลงมา", "start": 2.0, "end": 3.0}]

    def carried(self, text):
        line = {"id": "a", "start": 1.0, "end": 3.0, "text": text, "words": self.WORDS}
        return lyric_edit._line(line)["words"]

    def test_a_corrected_word(self):
        self.assertEqual([(w["text"], w["start"]) for w in self.carried("ฝนตกลงม่า")], [("ฝน", 1.0), ("ตก", 1.5), ("ลงม่า", 2.0)])

    def test_a_word_put_in(self):
        got = self.carried("ฝนก็ตกลงมา")
        self.assertEqual("".join(w["text"] for w in got), "ฝนก็ตกลงมา")
        self.assertEqual(got[-1], self.WORDS[-1])

    def test_a_word_taken_out(self):
        self.assertEqual([(w["text"], w["start"], w["end"]) for w in self.carried("ฝนลงมา")], [("ฝน", 1.0, 1.4), ("ลงมา", 2.0, 3.0)])

    def test_marks_stay_on_their_letter(self):
        for w in self.carried("ฝนต๊กลงม้า"):
            self.assertFalse(lyric_edit.MARK.match(w["text"][0]), w)

    def test_other_words_get_no_times(self):
        self.assertEqual(self.carried("เธออยู่ที่ไหน"), [])

    def test_the_owners_text_keeps_them_too(self):
        got = lyric_edit.use_original([{"id": "a", "start": 1.0, "end": 3.0, "text": "ฝนตกลงมา", "words": self.WORDS}], "ฝนก็ตกลงมา")
        self.assertTrue(got["lines"][0]["words"])


if __name__ == "__main__":
    unittest.main()
