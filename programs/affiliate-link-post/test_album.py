"""โพสต์ชุด 4 ภาพ: แผน การทำต่อจากที่ค้าง ภาพซ้ำ หลักฐาน และการสร้างทีละภาพ (ออฟไลน์ทั้งหมด)"""
from io import BytesIO
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

import album
from central_fixture import plant_library
from providers import Provider, ServiceError, read
from render_plan import compile_render_plan

COLORS = [(200, 70, 20), (20, 160, 60), (30, 60, 210), (240, 220, 40)]
SCENES = ["ฉากสอง ใกล้", "ฉากสาม ใช้งาน", "ฉากสี่ มุมกว้าง"]


def png(color):
    out = BytesIO()
    Image.new("RGB", (512, 512), color).save(out, format="PNG")
    return out.getvalue()


class AlbumTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.id = "a" * 32
        self.folder = self.root / "tasks" / self.id
        self.folder.mkdir(parents=True)
        Image.new("RGB", (400, 400), (10, 40, 90)).save(self.folder / "reference.jpg")
        self.template_image = self.folder / album.TEMPLATE_IMAGE
        Image.new("RGB", (400, 400), (120, 10, 120)).save(self.template_image)
        self.template = {"id": "tpl", "name": "ครัว", "prompt": "ครัวไม้ แสงเช้า", "albumScenes": SCENES}
        self.task = dict(id=self.id, stage="render", design="tpl", format="album", test=False, publish=False,
                         product={"name": "กล่องเก็บไข่"}, creative={"headline": "จัดครัวให้เป็นระเบียบ", "caption": "แนะนำ"})

    def plans(self, **change):
        return album.compile_plans(self.task, dict(self.template, **change), self.folder, self.template_image)

    def fill(self, *shots):
        plans = self.plans()
        for n in shots:
            album.save_shot(self.folder, n, plans[n], png(COLORS[n - 1]))
        return plans

    def test_cover_is_the_single_image_plan_and_others_have_no_headline(self):
        plans = self.plans()
        self.assertEqual(plans[1], compile_render_plan(self.task, self.template, self.folder / "reference.jpg", self.template_image))
        self.assertEqual(len({p["identity"] for p in plans.values()}), 4)
        for n, scene in enumerate(SCENES, 2):
            self.assertIn(scene, plans[n]["prompt"])
            self.assertIn("ครัวไม้ แสงเช้า", plans[n]["prompt"])
            self.assertIn("Never a collage", plans[n]["prompt"])
            self.assertNotIn("จัดครัวให้เป็นระเบียบ", plans[n]["prompt"])

    def test_missing_or_broken_scenes_use_the_defaults(self):
        for value in (None, [], ["หนึ่ง"], ["ก", "ข", " "], "ข้อความ"):
            self.assertEqual(album.scenes(dict(self.template, albumScenes=value)), album.DEFAULT_SCENES)

    def test_only_missing_photos_are_left_after_an_interruption(self):
        plans = self.fill(1, 3)
        self.assertEqual(album.missing(self.folder, plans), [2, 4])

    def test_duplicate_photo_is_refused_and_asks_for_a_new_one_with_a_limit(self):
        plans = self.fill(1)
        home = album.shot_folder(self.folder, 2)
        for n in range(1, album.MAX_REJECTED + 2):
            album.require_new_request(home)
            (home / album.REQUEST_FILE).write_text("{}", encoding="utf-8")
            with self.assertRaises(album.DuplicateShot):
                album.save_shot(self.folder, 2, plans[2], png(COLORS[0]))
            album.retire_request(home)
            self.assertFalse((home / album.REQUEST_FILE).exists())
        self.assertEqual(album.missing(self.folder, plans), [2, 3, 4])
        with self.assertRaisesRegex(RuntimeError, "ภาพซ้ำ"):
            album.require_new_request(home)

    def test_verified_needs_all_four_in_order_and_survives_a_moved_data_folder(self):
        self.fill(1, 2, 3)
        with self.assertRaises(ValueError):
            album.verified(self.folder, self.task)
        self.fill(4)
        files, hashes = album.verified(self.folder, self.task)
        self.assertEqual([p.parent.name for p in files], [self.id, "shot-2", "shot-3", "shot-4"])
        self.assertEqual(len(set(hashes)), 4)
        moved = self.root / "moved"
        shutil.move(self.folder, moved)
        self.assertEqual(album.verified(moved, self.task)[1], hashes)
        (moved / "shot-3" / "image.png").write_bytes(png((1, 2, 3)))
        with self.assertRaises(ValueError):
            album.verified(moved, self.task)

    def test_photos_are_frozen_once_a_publication_exists(self):
        plans = self.plans()
        (self.folder / "publish-attempt.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "คงภาพเดิม"):
            album.save_shot(self.folder, 2, plans[2], png(COLORS[1]))


class AlbumRenderTests(AlbumTests):
    """ผ่าน Provider._perform จริง โดยแทนเฉพาะ Meta AI"""

    def setUp(self):
        super().setUp()
        self.template_image.unlink()  # รอบแรก provider ต้องเตรียมภาพตัวอย่างเอง
        plant_library(self.root)
        self.provider = Provider(SimpleNamespace(root=self.root))
        accounts = [{"id": str(n) * 32, "service": key} for n, key in enumerate(("tm", "fb", "ai"), 1)]
        self.state = {"accounts": accounts}
        self.task.update(design="c0aee1000004", config={key: a["id"] for key, a in zip(("tm", "fb", "ai"), accounts)})
        self.api = SimpleNamespace(MetaAiSessionExpired=type("Expired", (Exception,), {}), MetaAiQuotaExhausted=type("Quota", (Exception,), {}))
        self.client = SimpleNamespace()
        self.media = SimpleNamespace(configure=MagicMock(), make_client=MagicMock(return_value=self.client), recover=AsyncMock(return_value=None),
                                     validate_image=MagicMock(), generate=AsyncMock(side_effect=[SimpleNamespace(data=png(c), url=None) for c in COLORS]))
        for target in (patch("providers.TRIPLE", self.root),
                       patch.dict("sys.modules", {"triple_bot_app": SimpleNamespace(cdp_meta_ai=self.api), "meta_media": self.media})):
            target.start()
            self.addCleanup(target.stop)

    # ชุดเทสต์แผนรันแล้วในคลาสแม่
    for _name in [n for n in dir(AlbumTests) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def step(self):
        return self.provider._perform(self.task, self.state)

    def test_one_photo_per_round_then_publish(self):
        for done in (1, 2, 3):
            result = self.step()
            self.assertEqual((result["stage"], result["retryAt"], result["shotsDone"]), ("render", 0, done))
            self.assertNotIn("image", result, "ยังไม่ครบชุดห้ามขึ้นเป็นผลงาน")
            self.assertEqual(self.media.generate.await_count, done)
        final = self.step()
        self.assertEqual((final["stage"], final["shotsDone"], len(final["images"])), ("publish", 4, 4))
        self.assertEqual(final["image"], f"/media/{self.id}/image.png")
        self.assertEqual(final["images"][3], f"/media/{self.id}/shot-4/image.png")
        attachments = self.media.generate.call_args.kwargs["attachments"]
        self.assertEqual([Path(p).name for p in attachments], ["reference.jpg", "template-reference.jpg"])
        self.assertEqual(self.client.frame_file.parent.name, "shot-4")
        self.assertEqual(self.step(), final, "ทำซ้ำต้องไม่สร้างเพิ่ม")
        self.assertEqual(self.media.generate.await_count, 4)

    def test_test_without_posting_stops_at_review(self):
        self.task["test"] = True
        for _ in range(4):
            result = self.step()
        self.assertEqual(result["stage"], "review")

    def test_quota_mid_way_keeps_finished_photos(self):
        good = SimpleNamespace(data=png(COLORS[0]), url=None)
        more = [SimpleNamespace(data=png(c), url=None) for c in COLORS[1:]]
        self.media.generate = AsyncMock(side_effect=[good, self.api.MetaAiQuotaExhausted(), *more])
        self.step()
        with self.assertRaises(ServiceError) as failed:
            self.step()
        self.assertEqual(failed.exception.kind, "credit")
        self.assertEqual(self.step()["shotsDone"], 2, "หลังเติมเครดิตทำภาพที่ 2 ต่อ ไม่เริ่มใหม่")

    def test_template_image_is_not_fetched_again_mid_album(self):
        self.step()
        before = (self.folder / album.TEMPLATE_IMAGE).read_bytes()
        with patch.object(self.provider, "template_reference", side_effect=AssertionError("ภาพตัวอย่างต้องคงเดิมทั้งชุด")):
            self.assertEqual(self.step()["shotsDone"], 2)
        self.assertEqual((self.folder / album.TEMPLATE_IMAGE).read_bytes(), before)

    def test_duplicate_from_an_old_chat_cannot_loop_forever(self):
        self.step()
        home = album.shot_folder(self.folder, 2)
        home.mkdir(exist_ok=True)
        chat = home / album.CHAT_FILE
        chat.write_text("{}", encoding="utf-8")
        same = SimpleNamespace(data=png(COLORS[0]), url=None)
        self.media.recover = AsyncMock(side_effect=lambda client, api, folder, prompt: same if (folder / album.CHAT_FILE).exists() else None)
        self.assertEqual(self.step()["shotsDone"], 1)
        self.assertFalse(chat.exists(), "แชตที่ให้ภาพซ้ำต้องไม่ถูกอ่านซ้ำ")
        self.assertEqual(album.rejected(home), 1, "นับแม้ไม่มีไฟล์คำขอ")
        self.assertEqual(self.step()["shotsDone"], 2)

    def test_duplicate_result_retires_the_request(self):
        same = SimpleNamespace(data=png(COLORS[0]), url=None)
        self.media.generate = AsyncMock(side_effect=[same, same, SimpleNamespace(data=png(COLORS[1]), url=None)])
        self.step()
        again = self.step()
        self.assertEqual((again["stage"], again["shotsDone"]), ("render", 1), "ภาพซ้ำไม่ใช่ error จึงไม่ปลุกระบบแก้โค้ดอัตโนมัติ")
        self.assertIn("ซ้ำ", again["note"])
        self.assertGreater(again["retryAt"], time.time())
        self.assertEqual(self.step()["shotsDone"], 2)


if __name__ == "__main__":
    unittest.main()
