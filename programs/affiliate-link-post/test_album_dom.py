"""ตัวอ่านหน้าจอของโพสต์หลายรูป บน Chrome กับหน้าเว็บจำลอง (ไม่ติดต่อ Facebook)"""
import base64
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from facebook_receipts import COUNT_PHOTOS, READ_POSTS, choose_candidate, post_url, require_post_photos
from providers import attach_photos

PAGE, MARKER, CAPTION = "1234567890123", "#ref12345678", "Example product caption"
POST = f"https://www.facebook.com/{PAGE}/posts/9876543210123"


@unittest.skipUnless(os.environ.get("AFFILIATE_DOM_TEST") == "1", "Opt in to offline Chrome DOM fixtures")
class AlbumDomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.runtime = sync_playwright().start()
        cls.browser = cls.runtime.chromium.launch(executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",
                                                  headless=True, args=["--no-proxy-server", "--disable-background-networking"])
        cls.context = cls.browser.new_context()
        cls.context.route("**/*", lambda route: route.abort())
        cls.temp = TemporaryDirectory()
        cls.files, cls.src = [], []
        for n, color in enumerate(("red", "green", "blue", "gold"), 1):
            path = Path(cls.temp.name) / f"{n}.png"
            Image.new("RGB", (300, 300), color).save(path)
            cls.files.append(path)
            cls.src.append("data:image/png;base64," + base64.b64encode(path.read_bytes()).decode())

    @classmethod
    def tearDownClass(cls):
        cls.context.close()
        cls.browser.close()
        cls.runtime.stop()
        cls.temp.cleanup()

    def setUp(self):
        self.page = self.context.new_page()
        self.addCleanup(self.page.close)

    # ---------------------------------------------------------------- โพสต์ที่ขึ้นแล้ว

    def post(self, count, story=True, comment_photo=False):
        tiles = "".join(f'<a href="https://www.facebook.com/photo/?fbid=55500{n}&set=pcb.9876543210123"><img width="200" src="{self.src[n]}"></a>'
                        for n in range(count))
        comment = (f'<div role="article" aria-label="Comment by Stranger"><a href="https://www.facebook.com/photo/?fbid=999">'
                   f'<img width="200" src="{self.src[3]}"></a></div>') if comment_photo else ""
        avatar = f'<a href="https://www.facebook.com/photo/?fbid=111"><img width="36" src="{self.src[0]}"></a>'
        self.page.set_content(f'<main role="main"><div role="article"><div>{avatar}<a href="https://www.facebook.com/{PAGE}">Page</a>'
                              + (f'<a href="{POST}">Time</a>' if story else "")
                              + f'<div data-ad-preview="message">{CAPTION} {MARKER}</div>{tiles}</div>{comment}</div></main>')
        self.page.wait_for_function("() => [...document.images].every(image=>image.complete)")

    def read(self, post_only):
        found = self.page.evaluate(READ_POSTS, dict(pageId=PAGE, marker=MARKER, aliases=[], postOnly=post_only))
        return choose_candidate(found, PAGE, MARKER, CAPTION, post_only=post_only)

    def test_album_uses_the_post_link_and_counts_only_its_own_tiles(self):
        self.post(4, comment_photo=True)
        item = self.read(True)
        self.assertEqual(item["url"], POST)
        root = self.page.locator(f'[data-affiliate-receipt-root="{item["tag"]}"]')
        self.assertEqual(root.evaluate(COUNT_PHOTOS), 4)
        self.assertEqual(require_post_photos(self.page, root, 4, timeout=1), 4)

    def test_three_tiles_are_refused(self):
        self.post(3)
        root = self.page.locator('[role="article"]').first
        with self.assertRaisesRegex(RuntimeError, "3 จาก 4"):
            require_post_photos(self.page, root, 4, timeout=1)

    def test_without_a_post_link_an_album_waits_instead_of_guessing(self):
        self.post(4, story=False)
        with self.assertRaisesRegex(RuntimeError, "มากกว่าหนึ่ง"):
            self.read(False)
        self.assertIsNone(self.read(True))
        with self.assertRaises(ValueError):
            post_url("/photo.php?fbid=555001", PAGE, post_only=True)

    # ---------------------------------------------------------------- หน้าต่างสร้างโพสต์

    def composer(self, shown, delay=300, busy_until=0):
        self.page.set_content(f'''<div role="dialog"><img width="80" src="{self.src[0]}"><input type="file" multiple>
          <div id="busy" role="progressbar" style="width:80px;height:9px" hidden></div><div id="tiles"></div></div><script>
          document.querySelector('input').onchange=e=>{{
            window.names=[...e.target.files].map(f=>f.name);
            const busy=document.querySelector('#busy');busy.hidden=!{busy_until};setTimeout(()=>busy.hidden=true,{busy_until});
            [...e.target.files].slice(0,{shown}).forEach((f,i)=>setTimeout(()=>{{
              const img=new Image(120,120);img.src=URL.createObjectURL(f);document.querySelector('#tiles').append(img)}},{delay}*(i+1)));
          }}</script>''')
        return self.page.locator('[role="dialog"]')

    def attach(self, dialog, timeout):
        attach_photos(self.page, dialog, dialog.locator('input[type="file"]').first, self.files, timeout=timeout)

    def test_waits_for_all_four_previews_in_order(self):
        dialog = self.composer(4)
        self.attach(dialog, 15)
        self.assertEqual(self.page.evaluate("window.names"), ["1.png", "2.png", "3.png", "4.png"])
        self.assertEqual(self.page.locator("#tiles img").count(), 4)

    def test_stops_when_facebook_shows_only_three(self):
        with self.assertRaisesRegex(RuntimeError, "3 จาก 4"):
            self.attach(self.composer(3), 4)

    def test_does_not_continue_while_an_upload_is_running(self):
        with self.assertRaisesRegex(RuntimeError, "ยังไม่กดโพสต์"):
            self.attach(self.composer(4, delay=50, busy_until=60000), 4)


if __name__ == "__main__":
    unittest.main()
