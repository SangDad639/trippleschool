"""Only a page the program opened itself may ask it anything (page_key.py), and that page loads nothing from elsewhere."""
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from playwright.sync_api import sync_playwright

import page_key
import shopee_chrome
from simulate import LocalAccount, SimProvider, SimScanner
from start import build_server, page_url
from test_ui_phones import STAY_HERE, until


class KeyCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.server = build_server(0, temp.name, account_factory=LocalAccount, provider_factory=SimProvider,
                                   scanner_factory=SimScanner)
        self.key = self.server.page_key = page_key.make(temp.name)
        self.port = self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.phones.close()
        self.server.engine.close()

    def ask(self, path, headers=None, body=None):
        link = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            link.request("POST" if body is not None else "GET", path, body, headers or {})
            answer = link.getresponse()
            return answer.status, answer.headers, answer.read()
        finally:
            link.close()


class PageKeyTests(KeyCase):
    def test_a_stranger_on_this_computer_gets_neither_the_token_nor_the_data(self):
        for path in ("/api/account", "/api/state", "/api/update", "/api/feedback", "/media/" + "a" * 32 + "/image.png",
                     "/library/uploads/x.png"):
            status, _, raw = self.ask(path)
            self.assertEqual(status, 401, path)
            self.assertNotIn(self.server.token.encode(), raw)
        self.assertEqual(json.loads(raw)["code"], "PAGE_KEY")

    def test_the_token_alone_is_not_enough_to_give_a_command(self):
        body = json.dumps({"action": "add"}).encode()
        self.assertEqual(self.ask("/api/action", {"X-App-Token": self.server.token}, body)[0], 401)
        self.assertEqual(self.server.engine.snapshot()["rows"], [])
        self.assertEqual(self.ask("/api/action", {"X-App-Token": self.server.token, page_key.HEADER: self.key}, body)[0], 200)

    def test_the_address_the_program_opens_leaves_the_key_in_a_cookie_only(self):
        status, headers, _ = self.ask(page_url(self.port, self.key).split(str(self.port), 1)[1])
        self.assertEqual(status, 302)
        self.assertNotIn(self.key, headers["Location"])
        cookie = headers["Set-Cookie"]
        for part in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(part, cookie)
        self.assertEqual(self.ask("/api/state", {"Cookie": "other=1; " + cookie.split(";")[0]})[0], 200)

    def test_a_wrong_key_opens_nothing(self):
        status, headers, _ = self.ask("/?k=" + "x" * 43)
        self.assertEqual((status, headers["Set-Cookie"]), (302, None))
        self.assertEqual(self.ask("/api/state", {"Cookie": f"shopee-auto-{self.port}=" + "x" * 43})[0], 401)
        self.assertEqual(self.ask("/api/state", {"Cookie": f"shopee-auto-{self.port}=ไทย".encode()})[0], 401)

    def test_each_start_makes_a_new_key_and_everybody_else_only_reads_it(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(page_key.read(folder), "")
            self.assertFalse((Path(folder) / page_key.FILE).exists())
            first = page_key.make(folder)
            self.assertEqual(page_key.read(folder), first)
            self.assertNotEqual(page_key.make(folder), first)
            self.assertEqual(page_key.port_of(folder, 8875), 8875)
            page_key.keep_port(folder, 8876)
            self.assertEqual(page_key.port_of(folder, 8875), 8876)
            for broken in ("", "x", "0", "70000"):
                (Path(folder) / page_key.PORT_FILE).write_text(broken, "ascii")
                self.assertEqual(page_key.port_of(folder, 8875), 8875)
            (Path(folder) / page_key.FILE).write_text("cut", "ascii")
            self.assertEqual(page_key.read(folder), "")

    def test_a_cookie_of_another_local_program_does_not_lock_the_person_out(self):
        ours = f"shopee-auto-{self.port}={self.key}"
        for other in ('prefs={"theme":"dark"}', "a b=c d", "flag", "me@home=1", f"shopee-auto-{self.port}=old", "x=ก"):
            for held in (f"{other}; {ours}", f"{ours}; {other}"):
                self.assertEqual(self.ask("/api/state", {"Cookie": held.encode()})[0], 200, held)


class BrowserTests(KeyCase):
    def open(self, address):
        self.refused = []
        self.play = sync_playwright().start()
        self.addCleanup(self.play.stop)
        browser = self.play.chromium.launch(executable_path=shopee_chrome.chrome_path(), headless=True,
                                            args=[STAY_HERE])
        self.addCleanup(browser.close)
        page = browser.new_page()
        page.on("console", lambda m: "Content Security Policy" in m.text and self.refused.append(m.text))
        page.goto(address)
        return page

    def test_the_page_works_from_the_icon_and_goes_on_working_after_a_reload(self):
        page = self.open(page_url(self.port, self.key))
        page.wait_for_selector("nav button")
        self.assertNotIn(self.key, page.url)
        page.goto(f"http://127.0.0.1:{self.port}/")
        page.wait_for_selector("nav button")
        page.evaluate("document.querySelector('.scene').insertAdjacentHTML('beforeend', '<div id=probe></div>')")
        self.assertEqual(page.evaluate("document.cookie"), "")
        self.assertEqual(self.refused, [])

    def test_a_strange_cookie_already_in_the_browser_changes_nothing(self):
        page = self.open(f"http://127.0.0.1:{self.port}/style.css")
        page.context.add_cookies([dict(name="prefs", value='{"theme":"dark"}', domain="127.0.0.1", path="/")])
        page.goto(page_url(self.port, self.key))
        page.wait_for_selector("nav button")
        self.assertEqual(page.evaluate("fetch('/api/account').then(r=>r.status)"), 200)

    def test_the_bare_address_says_how_to_open_the_program(self):
        page = self.open(f"http://127.0.0.1:{self.port}/")
        until(page, "document.body.innerText.includes('ไอคอน')")

    def test_the_page_cannot_send_data_to_another_site(self):
        page = self.open(page_url(self.port, self.key))
        page.wait_for_selector("nav button")
        self.assertEqual(page.evaluate("fetch('https://example.invalid/x').then(()=>'sent',()=>'refused')"), "refused")
        self.assertTrue(any("connect-src" in text for text in self.refused), self.refused)


if __name__ == "__main__":
    unittest.main()
