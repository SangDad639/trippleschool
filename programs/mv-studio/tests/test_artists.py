"""AI Artist Studio: profiles that start new songs, and never change a job that was started before."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import harness
import artists
import reviews
import statusio

ASSETS = Path(__file__).resolve().parents[1] / "ui/assets"


def member(name="มีนา", **extra):
    return {"name": name, "role": "ร้องนำ", "sings": True, "hair": "บ็อบสั้นไล่สีเงิน", "body": "ตัวเล็ก", "personality": "นิ่ง พูดน้อย",
            "face": "/library/uploads/face.jpg", "outfits": [{"name": "หนังดำ", "img": "/library/uploads/black.jpg"}, {"name": "ฮั่นฝู", "img": "assets/outfit3.jpg"}], **extra}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.library, self.projects = self.root / "library", self.root / "projects"
        (self.library / "uploads").mkdir(parents=True)
        self.projects.mkdir()
        for name, source in (("face.jpg", "char1.jpg"), ("black.jpg", "outfit1.jpg")):
            shutil.copy2(ASSETS / source, self.library / "uploads" / name)

    def solo(self, **extra):
        return artists.save(self.library, {"kind": "solo", "name": "มีนา", "members": [member()], "colors": ["#101820", "#C0392B"], "music": "ป็อปร็อก เสียงหม่น",
                                           "note": "ไม่ยิ้มกว้าง", **extra})


class Profiles(Case):
    def test_solo_and_band(self):
        a = self.solo()
        b = artists.save(self.library, {"kind": "band", "name": "กี่ฤดู", "members": [member(), member("ฝน", role="กลอง", sings=False)]})
        self.assertEqual({x["name"] for x in artists.listing(self.library, self.projects)}, {"มีนา", "กี่ฤดู"})
        self.assertEqual((a["rev"], len(b["members"])), (1, 2))

    def test_editing_needs_the_newest_version(self):
        a = self.solo()
        b = artists.save(self.library, {**a, "music": "โฟล์ก"})
        self.assertEqual(b["rev"], 2)
        with self.assertRaises(reviews.Blocked):
            artists.save(self.library, {**a, "music": "แจ๊ส"})

    def test_nonsense_is_refused(self):
        for bad in ({"kind": "x"}, {"name": ""}, {"name": 5}, {"members": []}, {"members": [member()] * 5}, {"colors": ["red"]}, {"colors": "x"},
                    {"members": [member(face="../../secret.jpg")]}, {"members": [member(face="/projects/x/job.json")]}, {"members": [member(face="https://x/y.jpg")]},
                    {"members": [member(outfits=[{"name": "a", "img": "C:/x.jpg"}])]}, {"id": "../x"}):
            with self.subTest(bad=bad), self.assertRaises(reviews.Blocked):
                self.solo(**bad)
        with self.assertRaises(reviews.Blocked):
            self.solo(kind="solo", members=[member(), member("สอง")])

    def test_a_removed_profile_can_come_back(self):
        a = self.solo()
        artists.remove(self.library, a["id"])
        self.assertEqual(artists.listing(self.library, self.projects), [])
        self.assertTrue(list((self.library / "artists" / "removed").glob("*.json")))

    def test_a_damaged_profile_does_not_hide_the_others(self):
        self.solo()
        (self.library / "artists" / "zz.json").write_text("{", encoding="utf-8")
        self.assertEqual(len(artists.listing(self.library, self.projects)), 1)


class Songs(Case):
    def job(self, name, artist):
        d = self.projects / name
        d.mkdir()
        job = artists.attach(self.library, self.projects, d, {"id": name, "title": name, "artist": artist})
        statusio.write(d / "job.json", job)
        return d, job

    def test_a_job_keeps_its_own_copy(self):
        a = self.solo()
        d, job = self.job("one", {"id": a["id"], "outfits": {"มีนา": "ฮั่นฝู"}})
        face = d / job["artist"]["members"][0]["face"]
        before = face.read_bytes()
        artists.save(self.library, {**a, "name": "ชื่อใหม่", "music": "แจ๊ส"})
        shutil.copy2(ASSETS / "char2.jpg", self.library / "uploads/face.jpg")
        again = json.loads((d / "job.json").read_text(encoding="utf-8"))["artist"]
        self.assertEqual((again["name"], again["music"], again["rev"]), ("มีนา", "ป็อปร็อก เสียงหม่น", 1))
        self.assertEqual(face.read_bytes(), before)
        self.assertEqual(again["members"][0]["outfit"]["name"], "ฮั่นฝู")
        self.assertTrue((d / again["members"][0]["outfit"]["img"]).is_file())

    def test_the_history_lists_every_song(self):
        a = self.solo()
        self.job("one", {"id": a["id"]})
        self.job("two", {"id": a["id"]})
        got = artists.listing(self.library, self.projects)[0]
        self.assertEqual([s["title"] for s in got["songs"]], ["two", "one"])

    def test_the_sheet_of_the_last_song_is_offered_again(self):
        a = self.solo()
        d, _ = self.job("one", {"id": a["id"]})
        (d / "design/cast").mkdir(parents=True)
        shutil.copy2(ASSETS / "char1.jpg", d / "design/cast/มีนา.jpg")
        d2, job = self.job("two", {"id": a["id"]})
        sheet = job["artist"]["members"][0]["sheet"]
        self.assertTrue((d2 / sheet).is_file())
        self.assertEqual(job["artist"]["from"], "one")

    def test_a_job_without_an_artist_stays_as_it_is(self):
        d = self.projects / "x"
        d.mkdir()
        self.assertEqual(artists.attach(self.library, self.projects, d, {"title": "x"}), {"title": "x"})

    def test_a_missing_profile_is_told(self):
        with self.assertRaises(reviews.Blocked):
            self.job("one", {"id": "a0123456789"})


if __name__ == "__main__":
    unittest.main()
