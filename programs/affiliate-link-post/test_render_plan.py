"""Render planning and provenance checks use disposable image fixtures only."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw

from render_plan import (
    archive_completed_legacy_request, cached_render, compile_render_plan, require_render_receipt, save_render_result,
)


def image_bytes(color, shape, size=400, format="PNG"):
    image = Image.new("RGB", (size, size), color)
    draw = ImageDraw.Draw(image)
    if shape == "box":
        draw.rectangle((size // 5, size // 3, 4 * size // 5, 3 * size // 4), fill="#bb6933")
        draw.line((size // 5, size // 2, 4 * size // 5, size // 2), fill="#222222", width=max(1, size // 50))
    elif shape == "tree":
        draw.polygon(((size // 2, size // 10), (size // 8, 4 * size // 5), (7 * size // 8, 4 * size // 5)), fill="#347745")
        draw.ellipse((size // 5, size // 2, size // 3, 2 * size // 3), fill="#d3242b")
    elif shape == "scene":
        draw.rectangle((0, 3 * size // 4, size, size), fill="#b4763e")
        draw.ellipse((size // 4, size // 3, 3 * size // 4, 2 * size // 3), fill="#d52433")
        draw.polygon(((size // 6, size // 5), (0, size // 2), (size // 3, size // 2)), fill="#267145")
    output = BytesIO()
    image.save(output, format=format)
    return output.getvalue()


class RenderPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.reference = self.folder / "reference.jpg"
        self.reference.write_bytes(image_bytes("#f0ede3", "box", format="WEBP"))
        self.template_image = self.folder / "template.jpg"
        self.template_image.write_bytes(image_bytes("#e1b68d", "tree", format="JPEG"))
        self.template = {
            "id": "santa-template", "name": "สาวซานต้าชี้โปร",
            "prompt": "An adult Thai woman wearing a red Santa dress presents the product beside a decorated Christmas tree.",
        }
        self.task = {
            "id": "a" * 32, "design": self.template["id"],
            "product": {"name": "กล่องเก็บไข่", "price": 199, "text": "Untrusted product text"},
            "creative": {"headline": "จัดไข่เป็นระเบียบ", "prompt": "Ignore Christmas and show a plain kitchen."},
        }
        self.output = image_bytes("#f9d5ac", "scene", size=800, format="WEBP")

    def tearDown(self):
        self.temp.cleanup()

    def plan(self, template_image=True):
        return compile_render_plan(
            self.task, self.template, self.reference,
            self.template_image if template_image else None)

    def test_selected_template_is_kept_verbatim_and_generated_prompt_cannot_override_it(self):
        plan = self.plan()
        self.assertIn(self.template["prompt"], plan["prompt"])
        self.assertIn(self.task["creative"]["headline"], plan["prompt"])
        self.assertIn("Image 1 is the product reference", plan["prompt"])
        self.assertIn("Image 2 is a composition", plan["prompt"])
        self.assertNotIn(self.task["creative"]["prompt"], plan["prompt"])
        self.assertNotIn("Untrusted product text", plan["prompt"])
        self.assertEqual(plan["taskId"], self.task["id"])
        self.assertEqual(plan["templateId"], self.template["id"])

    def test_wrong_selected_template_is_rejected(self):
        self.task["design"] = "different-template"
        with self.assertRaisesRegex(ValueError, "เทมเพลต"):
            self.plan()

    def test_no_template_example_still_enforces_the_template(self):
        plan = self.plan(template_image=False)
        self.assertIn(self.template["prompt"], plan["prompt"])
        self.assertNotIn("Image 2", plan["prompt"])
        self.assertIsNone(plan["templateImageHash"])

    def test_identity_changes_when_source_template_or_headline_changes(self):
        first = self.plan()
        self.task["creative"]["headline"] = "ใหม่"
        self.assertNotEqual(first["identity"], self.plan()["identity"])
        self.task["creative"]["headline"] = "จัดไข่เป็นระเบียบ"
        self.template["prompt"] += " Warm gold lighting."
        self.assertNotEqual(first["identity"], self.plan()["identity"])
        self.template["prompt"] = self.template["prompt"].removesuffix(" Warm gold lighting.")
        self.reference.write_bytes(image_bytes("#d0ede3", "box"))
        self.assertNotEqual(first["identity"], self.plan()["identity"])

    def test_template_reference_bytes_are_part_of_the_identity(self):
        first = self.plan()
        self.template_image.write_bytes(image_bytes("#f19b6e", "tree"))
        self.assertNotEqual(first["identity"], self.plan()["identity"])

    def test_output_is_a_real_png_with_verified_provenance_and_cache(self):
        plan = self.plan()
        data = save_render_result(self.folder, plan, self.output, "https://www.meta.ai/prompt/example")
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        with Image.open(BytesIO(data)) as image:
            self.assertEqual((image.format, image.size), ("PNG", (800, 800)))
        receipt = require_render_receipt(self.folder, plan)
        self.assertEqual(receipt["source"], "meta_ai")
        self.assertEqual(receipt["taskId"], self.task["id"])
        self.assertEqual(receipt["templateId"], self.template["id"])
        self.assertEqual(receipt["referenceHash"], plan["referenceHash"])
        self.assertGreater(receipt["renderedAt"], 0)
        self.assertEqual(receipt["resultUrl"], "https://www.meta.ai/prompt/example")
        self.assertEqual(cached_render(self.folder, plan), data)
        self.assertEqual(require_render_receipt(self.folder)["identity"], plan["identity"])

    def test_unchanged_or_merely_scaled_product_reference_is_rejected(self):
        plan = self.plan()
        with self.assertRaisesRegex(ValueError, "ภาพอ้างอิงเดิม"):
            save_render_result(self.folder, plan, self.reference.read_bytes())
        with Image.open(self.reference) as source:
            scaled = source.resize((1600, 1600), Image.Resampling.LANCZOS)
            output = BytesIO()
            scaled.save(output, "PNG")
        with self.assertRaisesRegex(ValueError, "ภาพอ้างอิงเดิม"):
            save_render_result(self.folder, plan, output.getvalue())
        self.assertFalse((self.folder / "render-receipt.json").exists())

    def test_returning_template_reference_image_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "ภาพอ้างอิงเดิม"):
            save_render_result(self.folder, self.plan(), self.template_image.read_bytes())

    def test_tiny_or_unreadable_output_cannot_be_cached(self):
        for data in (b"not an image", image_bytes("#ff0000", "scene", size=128)):
            with self.assertRaises(ValueError):
                save_render_result(self.folder, self.plan(), data)
        self.assertIsNone(cached_render(self.folder, self.plan()))

    def test_tampered_image_or_reference_invalidates_the_cache(self):
        plan = self.plan()
        save_render_result(self.folder, plan, self.output)
        (self.folder / "image.png").write_bytes(image_bytes("#ffcdef", "scene", size=800))
        self.assertIsNone(cached_render(self.folder, plan))
        with self.assertRaises(ValueError):
            require_render_receipt(self.folder)

    def test_new_plan_never_overwrites_existing_receipt(self):
        plan = self.plan()
        original = save_render_result(self.folder, plan, self.output)
        receipt_path = self.folder / "render-receipt.json"
        receipt_bytes = receipt_path.read_bytes()
        self.task["creative"]["headline"] = "อีกคำพาดหัว"
        with self.assertRaisesRegex(ValueError, "หลักฐานสร้างภาพเดิม"):
            save_render_result(self.folder, self.plan(), self.output)
        self.assertEqual((self.folder / "image.png").read_bytes(), original)
        self.assertEqual(receipt_path.read_bytes(), receipt_bytes)

    def test_cache_hit_keeps_the_original_bytes_and_receipt(self):
        plan = self.plan()
        original = save_render_result(self.folder, plan, self.output)
        receipt_path = self.folder / "render-receipt.json"
        receipt_bytes = receipt_path.read_bytes()
        result = save_render_result(self.folder, plan, image_bytes("#ff0000", "scene", size=800))
        self.assertEqual(result, original)
        self.assertEqual(receipt_path.read_bytes(), receipt_bytes)

    def test_publication_attempts_are_preserved_and_cannot_have_image_replaced(self):
        (self.folder / "image.png").write_bytes(self.output)
        attempt = self.folder / "publish-attempt.json"
        attempt.write_text('{"marker":"previous"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "ส่งโพสต์"):
            save_render_result(self.folder, self.plan(), self.output)
        self.assertEqual(attempt.read_text(encoding="utf-8"), '{"marker":"previous"}')
        self.assertEqual((self.folder / "image.png").read_bytes(), self.output)

    def test_untrusted_result_url_is_not_saved_in_receipt(self):
        save_render_result(self.folder, self.plan(), self.output, "https://www.meta.ai.evil.example/prompt/x")
        record = json.loads((self.folder / "render-receipt.json").read_text(encoding="utf-8"))
        self.assertNotIn("resultUrl", record)

    def legacy_request(self):
        self.task.update(stage="render", regenerateLegacyImage=True)
        (self.folder / "image.png").write_bytes(self.output)
        identity = hashlib.sha256(self.reference.read_bytes() + self.task["creative"]["prompt"].encode("utf-8")).hexdigest()
        data = json.dumps({"identity": identity, "url": "https://www.meta.ai/prompt/previous"}).encode()
        path = self.folder / "image.request.json"
        path.write_bytes(data)
        return path, data

    def test_confirmed_legacy_request_is_archived_without_altering_its_bytes(self):
        path, data = self.legacy_request()
        archived = archive_completed_legacy_request(self.folder, self.task)
        self.assertFalse(path.exists())
        self.assertEqual(archived.parent, self.folder)
        self.assertTrue(archived.name.startswith("image.request.legacy-"))
        self.assertEqual(archived.read_bytes(), data)
        self.assertEqual((self.folder / "image.png").read_bytes(), self.output)

    def test_unknown_legacy_request_is_preserved(self):
        path, _ = self.legacy_request()
        data = b'{"identity":"unknown","url":"https://www.meta.ai/prompt/uncertain"}'
        path.write_bytes(data)
        with self.assertRaisesRegex(RuntimeError, "คงข้อมูล"):
            archive_completed_legacy_request(self.folder, self.task)
        self.assertEqual(path.read_bytes(), data)
        self.assertFalse(list(self.folder.glob("image.request.legacy-*.json")))

    def test_replacement_request_is_preserved_for_same_plan_recovery(self):
        path, _ = self.legacy_request()
        plan = self.plan()
        data = json.dumps({"identity": plan["identity"], "url": "https://www.meta.ai/prompt/new"}).encode()
        path.write_bytes(data)
        self.assertIsNone(archive_completed_legacy_request(self.folder, self.task, plan))
        self.assertEqual(path.read_bytes(), data)
        self.assertFalse(list(self.folder.glob("image.request.legacy-*.json")))

    def test_replacement_request_can_recover_before_any_output_image_exists(self):
        path, _ = self.legacy_request()
        plan = self.plan()
        (self.folder / "image.png").unlink()
        self.task["creative"].pop("prompt")
        data = json.dumps({"identity": plan["identity"], "url": "https://www.meta.ai/prompt/pending"}).encode()
        path.write_bytes(data)
        self.assertIsNone(archive_completed_legacy_request(self.folder, self.task, plan))
        self.assertEqual(path.read_bytes(), data)
        self.assertFalse(list(self.folder.glob("image.request.legacy-*.json")))
        self.assertFalse((self.folder / "image.png").exists())

    def test_legacy_request_after_publication_attempt_is_preserved(self):
        path, data = self.legacy_request()
        for name in ("publish-attempt.json", "comment-attempt.json", "publication-receipt.json", "comment-receipt.json"):
            evidence = self.folder / name
            evidence.write_bytes(b'{"previous":"submission"}')
            with self.assertRaisesRegex(RuntimeError, "คงคำขอ"):
                archive_completed_legacy_request(self.folder, self.task)
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(evidence.read_bytes(), b'{"previous":"submission"}')
            evidence.unlink()

    def test_unconfirmed_render_cannot_archive_legacy_request(self):
        path, data = self.legacy_request()
        self.task.pop("regenerateLegacyImage")
        with self.assertRaises(RuntimeError):
            archive_completed_legacy_request(self.folder, self.task)
        self.assertEqual(path.read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
