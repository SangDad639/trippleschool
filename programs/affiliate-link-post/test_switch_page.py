"""Offline Facebook profile layouts. No accounts or network traffic."""
import os
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright
from facebook_pages import switch_page
from providers import facebook_composer_dialog, facebook_publish_button


class Profile:
    url = "https://www.facebook.com/profile.php?id=123"

    def __init__(self, page):
        self.page = page

    def __getattr__(self, name):
        return getattr(self.page, name)

    def wait_for_timeout(self, ms):
        pass


class SwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        chrome = Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe"
        browser = api.chromium.launch(executable_path=str(chrome) if chrome.is_file() else None)
        cls.addClassCleanup(browser.close)
        cls.tab = browser.new_page(offline=True)

    def setUp(self):
        self.profile = Profile(self.tab)

    def load(self, html):
        self.tab.set_content(html + """<script>
            window.clicked=[];
            document.onclick=e=>window.clicked.push(e.target.closest('button,[role=button]').id)
        </script>""")

    def switch(self, verify=True):
        switch_page(self.profile, [], "123", lambda:verify and bool(self.clicked()), lambda page:None)

    def clicked(self):
        return self.tab.evaluate("window.clicked")

    def test_profile_pair_and_untrusted_feed(self):
        for plain, strong in [("สลับ","สลับเลย"),("สลับ","สลับตอนนี้"),("Switch","Switch now")]:
            self.load(f'<div role="navigation"><button id="side">{plain}</button></div>'
                      f'<div role="main"><div role="button" id="banner">{strong}</div>'
                      f'<div role="feed"><button id="untrusted">{strong}</button></div></div>')
            self.switch()
            self.assertEqual(self.clicked(),["banner"])

    def test_ambiguity_and_other_profiles_block_click(self):
        for html in ['<main><button>สลับเลย</button><button>สลับเลย</button></main>',
                     '<aside><button>Switch</button></aside><main><button>Switch</button></main>',
                     '<main><button>Switch now</button></main><div role="dialog"><button>Switch</button></div>']:
            self.load(html)
            with self.assertRaisesRegex(RuntimeError,"ซ้ำ"):self.switch()
            self.assertFalse(self.clicked())
        for url in ["https://www.facebook.com/profile.php?id=456",
                    "https://www.facebook.com/profile.php?id=123&id=456",
                    "https://example.org/profile.php?id=123"]:
            self.profile.url=url
            self.load('<aside><button>สลับ</button></aside><main><button>สลับเลย</button></main>')
            with self.assertRaises(RuntimeError):self.switch()
            self.assertFalse(self.clicked())

    def test_switch_requires_session_identity(self):
        self.load('<aside><button id="single">สลับ</button></aside>')
        with self.assertRaisesRegex(RuntimeError,"ยืนยันรหัสเพจ"):self.switch(verify=False)
        self.assertEqual(self.clicked(),["single"])

    def test_album_next_ignores_image_arrow_and_does_not_submit(self):
        for label in ("Next","ถัดไป"):
            self.load(f"""<div role="dialog">
              <div role="textbox" aria-label="คุณกำลังคิดอะไรอยู่"></div>
              <button id="arrow" aria-label="{label}"><svg></svg></button>
              <button id="advance" onclick="document.querySelector('#end').hidden=false"><span>{label}</span></button>
              </div><div role="dialog" id="end" hidden><button id="submit">โพสต์</button></div>""")
            final=facebook_publish_button(self.tab,facebook_composer_dialog(self.tab))
            self.assertEqual(final.get_attribute("id"),"submit")
            self.assertEqual(self.clicked(),["advance"])

    def test_two_text_buttons_remain_blocked(self):
        self.load("""<div role="dialog"><div role="textbox" aria-label="คุณกำลังคิดอะไรอยู่"></div>
            <button>ถัดไป</button><button>ถัดไป</button></div>""")
        with self.assertRaisesRegex(RuntimeError,"แยกปุ่ม"):
            facebook_publish_button(self.tab,facebook_composer_dialog(self.tab))
        self.assertFalse(self.clicked())

    def test_album_hidden_label_does_not_look_like_a_second_action(self):
        self.load("""<div role="dialog" style="width:480px;height:420px;position:relative">
            <div role="textbox" aria-label="คุณกำลังคิดอะไรอยู่"></div>
            <button aria-label="ถัดไป" id="arrow" style="height:40px;width:40px">
              <span style="position:absolute;clip:rect(0,0,0,0);height:1px;width:1px">ถัดไป</span>
            </button>
            <button aria-label="ถัดไป" style="width:448px;position:absolute;bottom:10px;left:16px;height:38px"
              onclick="document.querySelector('#end').hidden=false" id="advance">ถัดไป</button>
            </div><div role="dialog" id="end" hidden><button id="submit">โพสต์</button></div>""")
        facebook_publish_button(self.tab,facebook_composer_dialog(self.tab))
        self.assertEqual(self.clicked(),["advance"])

    def test_two_aria_only_arrows_are_not_submission_controls(self):
        self.load("""<div role="dialog"><div role="textbox" aria-label="คุณกำลังคิดอะไรอยู่"></div>
          <button aria-label="Next"></button><button aria-label="Next"></button></div>""")
        with self.assertRaisesRegex(RuntimeError,"แยกปุ่ม"):
            facebook_publish_button(self.tab,facebook_composer_dialog(self.tab))
        self.assertEqual(self.clicked(),[])

    def test_fullscreen_album_ignores_both_carousels_and_only_trials_post(self):
        for next_label,post_label in [("ถัดไป","โพสต์"),("Next","Post")]:
            self.load(f"""<div role="dialog"><button>{post_label}</button></div>
             <div role="dialog" aria-label="สร้างโพสต์">
              <div role="textbox" contenteditable="true" aria-label="คุณกำลังคิดอะไรอยู่"></div>
              <div><button id="media" aria-label="{next_label}">›</button></div>
              <div><button id="contact" aria-label="{next_label}">›</button></div>
              <article><button>{post_label}</button></article>
              <button>กำหนดเวลา</button>
              <div role="button" id="direct" tabindex="0"><span>{post_label}</span></div>
             </div>""")
            final=facebook_publish_button(self.tab,facebook_composer_dialog(self.tab))
            self.assertEqual(final.get_attribute("id"),"direct")
            self.assertEqual(self.clicked(),[])

    def test_ambiguous_post_buttons_block_all_actions(self):
        self.load("""<div role="dialog"><div role="textbox" aria-label="คุณกำลังคิดอะไรอยู่"></div>
          <button aria-label="ถัดไป">›</button><button>โพสต์</button><button>โพสต์</button></div>""")
        with self.assertRaisesRegex(RuntimeError,"หลายปุ่ม"):
            facebook_publish_button(self.tab,facebook_composer_dialog(self.tab))
        self.assertEqual(self.clicked(),[])
