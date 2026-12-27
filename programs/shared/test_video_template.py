import tempfile
import unittest
from pathlib import Path

from meta_clip10 import media, overlay
from meta_clip10.video import compose, prepare
from template_catalog import validate


class VideoTemplateTest(unittest.TestCase):
    def test_plan_is_persisted_and_does_not_call_ai_twice(self):
        template = dict(seconds=30, systemPrompt="สาธิต", titleStyle="ขอบหนา", wordingStyle="เป็นกันเอง")
        plan = dict(
            headline="กระดาษรอง", subline="หม้อทอดไร้น้ำมัน",
            caption="เลือกกระดาษรองให้พอดีกับตะกร้าหม้อทอด",
            image="A realistic kitchen and the exact original product",
            continuity="Same hand and same package",
            scenes=[
                dict(speech="ใครใช้หม้อทอดแล้วเจอเศษติดตะกร้าบ้างครับ นี่คือกระดาษรองหม้อทอด", action="Show the packaging"),
                dict(speech="ขอบกระดาษเป็นจีบครับ วางลงตะกร้าแล้วกดขอบให้เข้าที่ก่อนใช้งาน", action="Show the rim"),
                dict(speech="ก่อนซื้อ ลองวัดก้นตะกร้าหม้อทอดที่บ้านก่อนนะครับ จะได้เลือกแผ่นรองพอดี", action="Show both items"),
            ],
        )
        with tempfile.TemporaryDirectory() as temp:
            job = prepare(temp, template, {"name": "กระดาษรอง"}, lambda req, _: plan)
            saved = prepare(temp, template, {"name": "กระดาษรอง"}, lambda *_: self.fail("requested twice"))
            self.assertEqual(job, saved)
            self.assertEqual(len(saved["plan"]["scenes"]), 3)

    def test_schema_and_overlay_reject_untrusted_style(self):
        config = dict(seconds=30, exampleAssetId="ast_"+"0"*24, systemPrompt="วิดีโอ",
                      titleStyle="สีเหลือง", wordingStyle="เป็นกันเอง")
        payload = dict(imagePrompt="สินค้าอ้างอิง", captionGuide="สั้น", video=config)
        validate._payload("affiliate-link-post", payload, "item", 3)
        with self.assertRaises(validate.InvalidCatalog):
            validate._payload("affiliate-link-post", payload, "item", 2)
        html = overlay.build_html(dict(headline="<script>", subline="หม้อทอด", poster={"main": "red;evil"}))
        self.assertNotIn("red;evil", html)
        self.assertIn("&lt;script&gt;", html)

    def test_compose_preserves_audio_and_exact_thirty_seconds(self):
        tools = media.find_tools()
        if not tools.ffmpeg or not tools.ffprobe:
            self.skipTest("FFmpeg required")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            clip, poster, final = (folder / name for name in ("clip.mp4", "poster.png", "final.mp4"))
            result = media._run(tools.ffmpeg, ["-y", "-loglevel", "error", "-f", "lavfi", "-i",
                "color=gray:s=270x480:r=24", "-f", "lavfi", "-i", "sine=frequency=300",
                "-t", 10, "-threads", 2, "-c:v", "libx264", "-c:a", "aac", clip])
            self.assertEqual(result.returncode, 0, result.stderr)
            result = media._run(tools.ffmpeg, ["-y", "-loglevel", "error", "-f", "lavfi", "-i",
                "color=black@0:s=1080x1920,format=rgba,drawbox=x=0:y=0:w=300:h=100:c=yellow:t=fill:replace=1",
                "-frames:v", 1, "-update", 1, poster])
            self.assertEqual(result.returncode, 0, result.stderr)
            compose(tools, [clip]*3, poster, final)
            info = media.probe(tools, final)
            self.assertEqual((info["width"], info["height"], info["duration"], info["audio"]), (1080, 1920, 30, True))
            for at in (0, 15, 29.9):
                pixels = media._run(tools.ffmpeg, ["-v", "error", "-ss", at, "-i", final,
                    "-frames:v", 1, "-vf", "crop=2:2:20:20", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
                self.assertGreater(pixels.stdout[0], 200)
                self.assertGreater(pixels.stdout[1], 200)
                self.assertLess(pixels.stdout[2], 60)


if __name__ == "__main__":
    unittest.main()
