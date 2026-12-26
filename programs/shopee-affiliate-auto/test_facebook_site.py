"""The Facebook browser layer in a real headless Chrome, against hand-written pages that act like Facebook's.
Every request is answered here or refused: nothing reaches the internet, no account or profile is used."""
import base64
from dataclasses import replace
import html
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import facebook_account
import facebook_publish as flow
from facebook_site import FacebookSite, TWO_POSTS, Waits, profile_key
import shopee_chrome

PERSON, PAGE_ID, OTHER = "100000000000111", "100000000000222", "100000000000333"
LINK = "https://s.shopee.co.th/abc123"
TASK = "a" * 32
MARKER = flow.marker_for(TASK)
# Ends of waits are generous, for a busy computer; a test that is about one running out shortens it.
FAST = Waits(settle=10, poll=25, again=50, click=2000, step=3, looks=2, upload=5, ready=4, create=5, landed=4)

WORDS = dict(
    th=dict(next="ถัดไป", post="โพสต์", uploading="กำลังอัปโหลด", replace="แทนที่วิดีโอ", box="อธิบายรีลของคุณ...",
            ai="เพิ่มป้าย AI", public="สาธารณะ", onlyme="เฉพาะฉัน", done="เสร็จสิ้น", decline="ไม่ใช่ตอนนี้",
            schedule="ตัวเลือกการตั้งเวลา เผยแพร่ทันที", share="แชร์", more="ดูเพิ่มเติม", comment="ความคิดเห็น",
            commentbox="แสดงความคิดเห็นในชื่อ เพจร้าน", send="โพสต์ความคิดเห็น", shared="แชร์กับ",
            gone="ไม่สามารถดูหน้านี้ได้ในขณะนี้"),
    en=dict(next="Next", post="Post", uploading="Uploading", replace="Replace Video", box="Describe your reel...",
            ai="Add AI label", public="Public", onlyme="Only me", done="Done", decline="Not now",
            schedule="Scheduling options Publish now", share="Share", more="See more", comment="Comment",
            commentbox="Comment as เพจร้าน", send="Post comment", shared="Shared with ",
            gone="This page isn't available"))

COMPOSER = r"""<!doctype html><title>Reels</title><body>
<div role=banner><a href="/shop">เพจร้าน</a></div>
<div role=dialog aria-label="Chat" style="position:fixed;right:0;bottom:0;width:90px;height:40px"><input type=file accept="video/*" id=chat></div>
<form style="width:700px;height:500px"><div role=main id=root></div></form>
<div role=feed><div role=button>POSTWORD</div><div role=button>SHAREWORD</div></div>
<script>
const O = OPTIONS, W = WORDS, root = document.getElementById('root'), say = s => (window.done = window.done || []).push(s);
const el = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; };
let text = '', file = null, audience = O.audience, posts = 0;
const box = () => {
  const b = el(`<div role=textbox contenteditable=true aria-label="${W.box}" style="min-height:40px;white-space:pre-wrap"></div>`);
  b.addEventListener('input', () => { if (O.cut) b.innerText = b.innerText.slice(0, O.cut); text = b.innerText; });
  return b;
};
const button = (name, act, off) => { const b = el(`<div role=button aria-label="${name}" ${off ? 'aria-disabled=true' : ''}>${name}</div>`);
  b.addEventListener('click', () => b.getAttribute('aria-disabled') === 'true' || act(b)); return b; };
function first() {
  root.replaceChildren(el('<h1>Create reel</h1>'));
  const input = el('<input type=file accept="video/*">'), state = el('<p></p>');
  input.addEventListener('change', () => {
    file = input.files[0].name; window.onbeforeunload = e => { e.preventDefault(); return 'stay'; };
    if (O.refuse) { state.textContent = O.refuse; return; }
    state.textContent = W.uploading;
    if (!O.stuck) setTimeout(() => { state.replaceChildren(O.quiet ? '' : button(W.replace, () => {})); }, O.uploadMs);
  });
  root.append(input, state);
  if (O.captionOn === 'first') root.append(box());
  root.append(button(W.next, last));
}
function row(name, on) { return `<div role=switch aria-checked=${on} aria-labelledby="${name}"><span id="${name}">TITLE</span>
  <input type=checkbox role=switch aria-labelledby="${name}"></div>`; }
function last() {
  if (!file) return;
  root.replaceChildren(el('<h1>Reel settings</h1>'));
  if (O.captionOn === 'last') root.append(box());
  const boost = el(row('boost', false).replace('TITLE', 'Boost post')); boost.onclick = () => say('boost');
  root.append(boost);
  if (O.ai !== 'missing') {
    const ai = el(row('ailabel', false).replace('TITLE', W.ai));
    if (O.ai === 'broken') ai.querySelector('input').onclick = e => e.preventDefault();
    else ai.onclick = () => { const on = ai.getAttribute('aria-checked') !== 'true';
      ai.setAttribute('aria-checked', on); say('ai:' + on); };
    root.append(ai);
  }
  if (audience !== 'none') {
    const who = button(audience, () => {
      const d = el(`<div role=dialog style="position:fixed;left:50px;top:50px;width:300px;height:300px;background:#fff"><h2>Select</h2></div>`);
      for (const name of [W.public, 'Friends', W.onlyme]) {
        const choice = el(`<label>${name}</label>`);
        choice.onclick = () => { if (!O.locked) { audience = name; who.textContent = name; who.setAttribute('aria-label', name); } };
        d.append(choice);
      }
      d.append(button(W.done, () => d.remove())); document.body.append(d);
    });
    root.append(who);
  }
  root.append(button(W.schedule, () => say('schedule')));
  const post = button(W.post, send, O.postMs > 0);
  if (O.postMs > 0) setTimeout(() => post.removeAttribute('aria-disabled'), O.postMs);
  root.append(post);
  if (O.twoPosts) root.append(button(W.post, send));
  if (O.upsell === 'before') upsell(() => {});
}
function upsell(then) {
  const d = el('<div role=dialog style="position:fixed;inset:0;background:#fffc"><p>Add a WhatsApp button</p></div>');
  d.append(button('WhatsApp', () => say('whatsapp')), button(W.decline, () => { d.remove(); say('declined'); then(); }));
  document.body.append(d);
}
window.cover = () => document.body.append(el('<div id=cover style="position:fixed;inset:0;background:#0008;z-index:9">x</div>'));
async function send() {
  posts += 1; say('post');
  if (O.swallow) return;
  if (O.upsell === 'after' && posts === 1) return upsell(create);
  create();
}
async function create() {
  root.append(el('<p>Posting</p>'));
  const body = new URLSearchParams({fb_api_req_friendly_name: 'ComposerStoryCreateMutation',
    variables: JSON.stringify({input: {message: {text}, audience, file}})});
  try { await (await fetch('/api/graphql/', {method: 'POST', body})).text(); } catch (e) { return; }
  window.onbeforeunload = null; document.querySelector('form').remove();
  setTimeout(() => location.href = '/', 40);
}
first();
</script>"""

REEL = r"""<!doctype html><title>Reel</title><body>
<div role=banner><a role=link href="/shop">เพจร้าน</a></div>
<div id=all><section id=mine><video style="width:200px;height:250px;background:#333"></video>
  <a role=link href="OWNERHREF">OWNERNAME</a><span aria-label="AUDIENCE">•</span>
  <div id=caption></div><div role=button aria-label="COMMENTWORD, 3 COMMENTWORD" id=open>💬</div><div id=panel></div></section>
NEXTREEL</div>
<script>
const O = OPTIONS, W = WORDS, whole = CAPTION, cap = document.getElementById('caption'), panel = document.getElementById('panel');
const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
const rich = s => esc(s).replace(/https:\/\/\S+/g, u => `<a href="https://l.facebook.com/l.php?u=${encodeURIComponent(u)}&h=1">${u}</a>`);
const full = () => { cap.innerHTML = rich(whole).replace(/\n/g, '<br>'); };
if (whole.length > 30 && O.collapsed) {
  cap.innerHTML = `<span>${esc(whole.slice(0, 20))}… </span><div role=button>${W.more}</div>`;
  cap.querySelector('[role=button]').onclick = full;
} else full();
const add = (c, sending) => { const d = document.createElement('div'); d.setAttribute('role', 'article');
  d.innerHTML = `<a role=link href="${c.href}${sending ? '?comment_id=client:9' : '?comment_id=88'}">${c.name}</a> <span>${rich(c.text)}</span>`;
  panel.append(d); return d; };
const show = () => {
  if (panel.childNodes.length) return;
  for (const c of COMMENTS) add(c, false);
  const b = document.createElement('div');
  b.innerHTML = `<div role=textbox contenteditable=true aria-label="${W.commentbox}" style="min-height:30px"></div>
    ${O.button ? `<div role=button aria-label="${W.send}" aria-disabled=true>➤</div>` : ''}`;
  panel.append(b);
  const box = b.querySelector('[role=textbox]'), btn = b.querySelector('[role=button]');
  box.addEventListener('input', () => btn && btn.setAttribute('aria-disabled', !box.innerText.trim()));
  const send = async how => {
    (window.done = window.done || []).push(how);
    if (O.swallow) return;
    const text = box.innerText; box.innerText = '';
    const mine = add({href: '/shop', name: 'เพจร้าน', text}, true);
    const body = new URLSearchParams({fb_api_req_friendly_name: 'useCometUFICreateCommentMutation', variables: JSON.stringify({text})});
    await fetch('/api/graphql/', {method: 'POST', body});
    if (!O.stuck) { mine.remove(); add({href: '/shop', name: 'เพจร้าน', text}, false); }
  };
  if (btn) btn.onclick = () => btn.getAttribute('aria-disabled') !== 'true' && send('button');
  box.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); send('enter'); } });
};
document.getElementById('open').onclick = show;
if (!O.hiddenBox) show();
</script>"""


class FakeFacebook:
    """Answers www.facebook.com the way the measured pages do, and keeps what was posted."""

    def __init__(self, lang="th"):
        self.words = WORDS[lang]
        self.posts, self.comments, self.requests, self.blocked = [], [], [], []
        self.options = dict(captionOn="first", uploadMs=60, audience=self.words["public"], ai="switch", postMs=0)
        self.reel = dict(collapsed=True, button=True, hiddenBox=True)
        self.audience, self.owner, self.listed, self.answer_id, self.drop = "public", PAGE_ID, True, True, False
        self.vanity = "shop"

    def add(self, text, reel_id="900000000001", **values):
        self.posts.append(dict(id=reel_id, story=str(int(reel_id) + 5), text=text, owner=self.owner, listed=self.listed,
                               audience=self.audience, **values))
        return self.posts[-1]

    # ----- the pages -------------------------------------------------------------------------------

    def _fill(self, page, options, **parts):
        for name, value in dict(parts, OPTIONS=json.dumps(options), WORDS=json.dumps(self.words)).items():
            page = page.replace(name, value)
        return page

    def reel_page(self, post):
        owner = f"/{self.vanity}?__cft__=1" if post["owner"] == PAGE_ID else f"/profile.php?id={post['owner']}"
        name = "เพจร้าน" if post["owner"] == PAGE_ID else "เพจอื่น"
        nearby = ('<section><video style="width:200px;height:250px"></video><a role=link href="/profile.php?id=777777777">'
                  'คนอื่น</a><div role=button aria-label="Comment, 9 comments">💬</div></section>')
        sign = self.words["shared"] + self.words["public" if post["audience"] == "public" else "onlyme"]
        return self._fill(REEL, self.reel, OWNERHREF=owner, OWNERNAME=name, AUDIENCE=sign, NEXTREEL=nearby,
                          CAPTION=json.dumps(post["text"]), COMMENTWORD=self.words["comment"],
                          COMMENTS=json.dumps(self.comments))

    def tab_page(self):
        links = "".join(f'<a href="/reel/{p["id"]}/?s=tab">รีล</a>' for p in reversed(self.posts)
                        if p["listed"] and p["owner"] == PAGE_ID)
        return (f'<link rel=canonical href="https://www.facebook.com/{self.vanity}/reels/"><div role=main>{links}</div>'
                '<div><a href="/reel/123123123">คนอื่น</a></div>')

    def page(self, url):
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        if parts.path.startswith("/reels/create"):
            return self._fill(COMPOSER, self.options, POSTWORD=self.words["post"], SHAREWORD=self.words["share"])
        if parts.path == "/profile.php":
            return self.tab_page() if "sk" in query else "<h1>เพจร้าน</h1>"
        wanted = (query.get("v") or [parts.path.strip("/").split("/")[-1]])[0]
        for post in self.posts:
            if wanted == post["id"]:
                return self.reel_page(post)
            if wanted == post["story"] and "/reel/" not in parts.path:
                return f"<script>location.replace('/reel/{post['id']}/')</script>"
        return f"<p>{html.escape(self.words['gone'])}</p>" if wanted else "<div role=feed>ฟีด</div>"

    def graphql(self, body):
        form = {key: values[0] for key, values in parse_qs(body).items()}
        name, data = form["fb_api_req_friendly_name"], json.loads(form["variables"])
        self.requests.append(name)
        if "CreateComment" in name:
            if not self.drop:
                self.comments.append(dict(href="/shop", name="เพจร้าน", text=data["text"]))
            return "{}"
        post = self.add(data["input"]["message"]["text"], str(900000000001 + len(self.posts)), file=data["input"]["file"])
        token = base64.b64encode(f"S:_I{PAGE_ID}:{post['story']}".encode()).decode()
        story = dict(story_id=token, post_id=None) if self.answer_id else dict(story_id=None)
        return 'for (;;);' + json.dumps(dict(data=dict(story_create=story)))

    def handle(self, route):
        request = route.request
        parts = urlsplit(request.url)
        if parts.hostname != "www.facebook.com" or parts.path == "/favicon.ico":
            self.blocked.append(request.url)
            return route.abort()
        if request.method == "POST":
            body = self.graphql(request.post_data or "")
            return route.fulfill(status=200, content_type="application/json", body=body)
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=self.page(request.url))


class BrowserCase(unittest.TestCase):
    """One headless Chrome per class, a fresh context per test, and a task folder."""
    DEST = "fb"

    @classmethod
    def setUpClass(cls):
        try:
            path = shopee_chrome.chrome_path()
            from playwright.sync_api import sync_playwright
        except (RuntimeError, ImportError) as exc:
            raise unittest.SkipTest(str(exc))
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        # No name can be looked up either: a request that slipped past the routes (a redirect does) goes nowhere.
        cls.browser = cls.playwright.chromium.launch(executable_path=path, headless=True,
                                                     args=["--host-resolver-rules=MAP * ~NOTFOUND"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.clip = self.folder / "clip.mp4"
        self.clip.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
        self.context = self.browser.new_context(viewport=dict(width=1000, height=800), locale="th-TH")
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(3000)
        self.page = self.context.new_page()
        self.waits(4, 0)

    def answer(self, handle):
        """Every request goes to ``handle``. A fixture that fails would leave the page waiting for ever: it is
        refused instead, and the test fails with the reason."""
        broken = []

        def safely(route):
            try:
                handle(route)
            except Exception as exc:            # noqa: BLE001
                broken.append(f"{route.request.method} {route.request.url}: {exc!r}")
                route.abort()
        self.context.unroute_all()
        self.context.route("**/*", safely)
        self.addCleanup(lambda: self.assertEqual(broken, []))

    def waits(self, post, comment):
        """How long publish() waits for the service: seconds, shortened for these pages."""
        for name, value in (("POST_WAIT", post), ("COMMENT_WAIT", comment)):
            started = patch.object(flow, name, value)
            started.start()
            self.addCleanup(started.stop)

    def files(self, *names):
        return [name for name in names if (self.folder / name).is_file()]

    def saved(self, name):
        return json.loads((self.folder / name).read_text("utf-8"))


class FacebookCase(BrowserCase):
    def setUp(self):
        super().setUp()
        self.serve("th")
        self.act_as(PAGE_ID)

    def serve(self, lang):
        self.fb = FakeFacebook(lang)
        self.answer(self.fb.handle)

    def act_as(self, page_id):
        where = dict(domain="www.facebook.com", path="/", secure=True)
        self.context.clear_cookies()
        self.context.add_cookies([dict(name="c_user", value=PERSON, **where)]
                                 + ([dict(name="i_user", value=page_id, **where)] if page_id else []))

    def site(self, **waits):
        return FacebookSite(self.page, replace(FAST, **waits))

    def job(self, placement="caption", leg=None, **values):
        text = "แก้วเก็บความเย็น 🔥 12 ชั่วโมง" + (f"\n\n{flow.LINK_LEAD}{LINK}" if placement == "caption" else "") + "\n\n" + MARKER
        return flow.Job(**{**dict(dest="fb", task_id=TASK, account=dict(id="f", pages=[]), folder=self.folder,
                                  target=dict(id=PAGE_ID, name="เพจร้าน"), leg=leg or {}, placement=placement, link=LINK,
                                  caption=text, clip=lambda: self.clip), **values})

    def post(self, job=None, **waits):
        """-> the answer of publish(), or its ServiceError."""
        try:
            return flow.publish(self.site(**waits), job or self.job())
        except flow.ServiceError as error:
            return error

    def done(self, result):
        self.assertNotIsInstance(result, Exception, result)
        self.assertEqual(result["state"], "done", result)
        return result

    def pressed(self):
        return self.page.evaluate("() => window.done || []")


class PostingTests(FacebookCase):
    def test_a_reel_goes_out_once_labelled_and_is_proven_on_the_page(self):
        for lang, where in (("th", "first"), ("en", "last")):
            with self.subTest(lang=lang, caption=where):
                self.serve(lang)
                self.fb.options["captionOn"] = where
                for file in self.folder.glob("fb-*"):
                    file.unlink()
                result = self.done(self.post())
                self.assertEqual(result["receipt"], "900000000001")
                self.assertEqual(result["url"], "https://www.facebook.com/reel/900000000001")
                self.assertEqual(result["link"], dict(placement="caption", state="inCaption"))
                self.assertNotIn("note", result, "labelled, public and proven: nothing to look at")
                self.assertEqual(len(self.fb.posts), 1)
                self.assertIn(MARKER, self.fb.posts[0]["text"])
                self.assertEqual(self.fb.posts[0]["file"], "clip.mp4", "not the chat window's input")
                self.assertEqual(self.saved("fb-post-intent.json")["hint"], "900000000006", "a story id, only a hint")

    def test_the_composer_is_driven_by_whole_names_and_nothing_else_is_pressed(self):
        self.fb.options["swallow"] = True               # stay on the screen after Post, to read what was pressed
        self.waits(0, 0)
        self.post(create=.2)
        self.page.wait_for_timeout(30)
        site = self.site(create=.2)
        site.target, site.owner, site.folder = dict(id=PAGE_ID, name="เพจร้าน"), PERSON, self.folder
        site.upload(site.target, self.clip, self.job(), lambda: None)
        self.assertEqual(self.pressed(), ["ai:true", "post"], "no schedule, no boost, Post one time")

    def test_a_file_facebook_refuses_sends_nothing_and_says_why(self):
        self.fb.options["refuse"] = "Your video couldn't be uploaded"
        error = self.post()
        self.assertTrue(error.nothing_sent, error)
        self.assertIn("Facebook ไม่รับคลิปนี้", str(error))
        self.assertIn("couldn't be uploaded", str(error))
        self.assertEqual(self.files("fb-post-intent.json", "fb-post-check.json", "fb-post-check.jpg"),
                         ["fb-post-check.json", "fb-post-check.jpg"])

    def test_an_upload_that_never_ends_is_given_up_before_sending(self):
        self.fb.options["stuck"] = True                 # "Next" is there the whole time
        error = self.post(upload=.4)
        self.assertTrue(error.nothing_sent, error)
        self.assertIn("รับคลิปไม่เสร็จ", str(error))
        self.assertEqual(self.fb.requests, [])

    def test_ready_is_also_understood_without_a_replace_button(self):
        self.fb.options["quiet"] = True
        self.done(self.post())

    def test_a_caption_that_does_not_go_in_whole_sends_nothing(self):
        self.fb.options["cut"] = 12
        error = self.post()
        self.assertTrue(error.nothing_sent, error)
        self.assertIn("อ่านกลับไม่ครบ", str(error))
        self.assertEqual(self.fb.requests, [])

    def test_a_missing_ai_label_is_said_and_remembered(self):
        for shape in ("missing", "broken"):
            with self.subTest(shape=shape):
                self.fb.posts.clear()
                for file in self.folder.glob("fb-*"):
                    file.unlink()
                self.fb.options["ai"] = shape
                result = self.done(self.post(step=1))
                self.assertIn("ติดป้าย AI", result["note"])
                self.assertEqual(len(result["warnings"]), 1)
                self.assertNotIn("note", result["link"], "it is about the post, not the link")
        again = self.done(self.post(self.job(leg=dict(submitted=True))))
        self.assertIn("ติดป้าย AI", again["note"], "a later try that only looks still says it")
        self.assertEqual(len(self.fb.posts), 1)

    def test_an_only_me_audience_is_changed_to_public_first(self):
        self.fb.options["audience"] = self.fb.words["onlyme"]
        self.done(self.post())

    def test_an_audience_that_cannot_be_public_sends_nothing(self):
        self.fb.options.update(audience=self.fb.words["onlyme"], locked=True)
        error = self.post()
        self.assertTrue(error.nothing_sent, error)
        self.assertIn("สาธารณะ", str(error))
        self.assertEqual(self.fb.requests, [])

    def test_sales_pop_ups_are_declined_before_and_after_the_button(self):
        for when in ("before", "after"):
            with self.subTest(when=when):
                self.fb.posts.clear()
                for file in self.folder.glob("fb-*"):
                    file.unlink()
                self.fb.options["upsell"] = when
                self.done(self.post())
                self.assertEqual(len(self.fb.posts), 1)

    def test_a_button_that_never_opens_or_is_there_twice_sends_nothing(self):
        for options, said in ((dict(postMs=60000), "ยังกดไม่ได้"), (dict(twoPosts=True), "มากกว่าหนึ่ง"),
                              (dict(postMs=0), "มากกว่าหนึ่ง")):
            with self.subTest(said=said):
                self.fb.options.update(options)
                error = self.post(ready=.4)
                self.assertTrue(error.nothing_sent, error)
                self.assertIn(said, str(error))
        self.assertEqual(self.files("fb-post-intent.json"), [])

    def test_another_page_chosen_meanwhile_sends_nothing(self):
        site = self.site()
        original = site.upload

        def upload(*args):
            composer_ready = self.fb.page

            def page(url):
                if "/reels/create" in url:
                    self.act_as(OTHER)          # another program switched the shared profile
                return composer_ready(url)
            self.fb.page = page
            return original(*args)
        site.upload = upload
        with self.assertRaises(flow.ServiceError) as caught:
            flow.publish(site, self.job())
        self.assertTrue(caught.exception.nothing_sent)
        self.assertIn("เพจที่เลือกไม่ได้", str(caught.exception))
        self.assertEqual((self.fb.requests, self.files("fb-post-intent.json")), ([], []))
        self.assertEqual(self.saved("fb-post-check.json")["acting"], OTHER)


class ClickProofTests(FacebookCase):
    """What a failed click may and may not be taken for."""

    def setUp(self):
        super().setUp()
        self.waits(0, 0)            # what was not posted is not waited for

    def cover(self):
        """Lay something over the button after the practice click, at the moment the intent is written."""
        self.page.evaluate("() => window.cover()")
        return ""

    def test_a_click_that_never_happened_takes_the_intent_back(self):
        error = self.post(self.job(refuse=self.cover), click=700)
        self.assertTrue(error.nothing_sent, error)
        self.assertFalse(error.withdrawn, "it counts as a try, or it could go on for ever")
        self.assertEqual(self.files("fb-post-intent.json", "fb-post-intent.not-sent.json"), ["fb-post-intent.not-sent.json"])
        self.assertEqual(self.post(self.job(leg=dict(checkOnly=True))), dict(state="absent"), "never pressed")
        self.assertEqual(self.fb.requests, [])
        self.waits(4, 0)
        self.done(self.post())                          # the queue simply tries again
        self.assertEqual(len(self.fb.posts), 1)

    def test_a_covered_button_with_a_changed_screen_stays_sent(self):
        def refuse():
            self.page.evaluate("() => { document.querySelector('h1').textContent = 'Posting'; window.cover(); }")
            return ""
        error = self.post(self.job(refuse=refuse), click=700, create=.2)
        self.assertFalse(error.nothing_sent, "not the same screen: it cannot be proven")
        self.assertEqual(self.files("fb-post-intent.json"), ["fb-post-intent.json"])

    def test_a_covered_button_with_a_request_on_the_wire_stays_sent(self):
        def refuse():
            self.page.evaluate("() => { window.cover(); setTimeout(() => fetch('/api/graphql/', {method: 'POST', body: "
                               "new URLSearchParams({fb_api_req_friendly_name: 'ReelsCreationMutation', variables: "
                               "'{\"input\":{\"message\":{\"text\":\"x\"},\"file\":\"f\"}}'})}), 200); }")
            return ""
        error = self.post(self.job(refuse=refuse), click=700, create=.2)
        self.assertFalse(error.nothing_sent, error)
        self.assertEqual(self.files("fb-post-intent.json"), ["fb-post-intent.json"])

    def test_a_click_that_went_in_but_shows_nothing_is_never_sent_again(self):
        self.fb.options["swallow"] = True
        first = self.post(create=.2)
        self.assertFalse(first.nothing_sent, first)
        self.fb.options["swallow"] = False
        second = self.post(self.job(leg=dict(submitted=True)))
        self.assertIn("ไม่ส่งซ้ำ", str(second))
        self.assertEqual(self.post(self.job(leg=dict(submitted=True, checkOnly=True))), dict(state="absent", pressed=True))
        self.assertEqual(self.fb.requests, [])

    def test_stopped_right_before_sending_leaves_no_trace_of_a_failure(self):
        error = self.post(self.job(refuse=lambda: "ยกเลิกแล้ว"))
        self.assertTrue(error.nothing_sent and error.withdrawn)
        self.assertEqual(self.files("fb-post-intent.json", "fb-post-check.json"), [])

    def test_sent_then_closed_is_found_again_and_not_posted_twice(self):
        class Dead(BaseException):
            pass
        site = self.site()
        with patch.object(site, "find_post", side_effect=Dead), self.assertRaises(Dead):
            flow.publish(site, self.job())
        self.assertEqual(len(self.fb.posts), 1)
        result = self.done(self.post(self.job(leg=dict(submitted=True))))
        self.assertEqual((result["receipt"], len(self.fb.posts)), ("900000000001", 1))


class ReadBackTests(FacebookCase):
    TEXT = "แก้วเก็บความเย็น 12 ชั่วโมง\n\n" + flow.LINK_LEAD + LINK + "\n\n" + MARKER

    def look(self, hint=None, wait=0):
        site = self.site()
        site.sign_in(dict(id="f"))
        site.use_target(dict(id=PAGE_ID, name="เพจร้าน"), self.folder)
        return site.find_post(site.target, MARKER, hint=hint, wait=wait)

    def test_see_more_is_opened_before_the_marker_is_looked_for(self):
        for lang in ("th", "en"):
            with self.subTest(lang=lang):
                self.serve(lang)
                self.fb.add("รีลเก่า", "900000000000")
                self.fb.add(self.TEXT)
                found = self.look()
                self.assertEqual((found["id"], found["public"]), ("900000000001", True))
                self.assertTrue(any(flow.same_link(link, LINK) for link in found["links"]))

    def test_a_story_id_leads_to_the_reel_even_before_the_page_lists_it(self):
        self.fb.listed = False
        post = self.fb.add(self.TEXT)
        self.assertIsNone(self.look(), "not listed and no hint")
        self.assertEqual(self.look(hint=post["story"])["id"], post["id"])

    def test_the_same_marker_under_another_page_is_never_a_receipt(self):
        self.fb.owner = OTHER
        post = self.fb.add(self.TEXT)
        with self.assertRaises(flow.ServiceError) as caught:
            self.look(hint=post["story"])
        self.assertIn("ไม่ได้ว่าอยู่ในเพจที่เลือก", str(caught.exception))
        self.assertEqual(self.saved("fb-find-check.json")["scan"][0]["owned"], False)

    def test_a_private_reel_is_not_reported_as_posted(self):
        for lang in ("th", "en"):
            with self.subTest(lang=lang):
                self.serve(lang)
                self.fb.audience = "private"
                self.fb.add(self.TEXT)
                self.assertIs(self.look()["public"], False)
        error = self.post(self.job(leg=dict(submitted=True)))
        self.assertIn("ยังไม่เป็นสาธารณะ", str(error))
        self.assertEqual(self.post(self.job(leg=dict(submitted=True, checkOnly=True))), dict(state="absent"))

    def test_two_posts_with_the_marker_are_not_chosen_between(self):
        self.fb.add(self.TEXT)
        self.fb.add(self.TEXT, "900000000002")
        with self.assertRaises(flow.ServiceError) as caught:
            self.look()
        self.assertEqual(str(caught.exception), TWO_POSTS)

    def test_a_link_missing_from_the_caption_is_said_and_the_post_still_counts(self):
        self.fb.add("แก้วเก็บความเย็น 12 ชั่วโมง รุ่นใหม่ล่าสุด\n\n" + MARKER)
        result = self.post(self.job(leg=dict(submitted=True)))
        self.assertEqual((result["state"], result["link"]["state"]), ("done", "unconfirmed"))
        self.assertIn("ยังไม่เห็นลิงก์", result["link"]["note"])
        self.assertIn("ยังไม่เห็นลิงก์", result["note"])

    def test_a_reel_that_shows_up_late_is_waited_for(self):
        rounds = []
        original = self.fb.tab_page

        def tab():
            rounds.append(1)
            if len(rounds) == 3:
                self.fb.add(self.TEXT)
            return original()
        self.fb.tab_page = tab
        self.assertEqual(self.look(wait=5)["id"], "900000000001")

    def test_the_diagnostic_is_small_and_holds_no_page_or_cookie(self):
        self.assertIsNone(self.look())
        raw = (self.folder / "fb-find-check.json").read_bytes()
        self.assertLess(len(raw), 20000)
        self.assertLess((self.folder / "fb-find-check.jpg").stat().st_size, 400000)
        for secret in (b"<div", b"<script", PERSON.encode(), b"c_user"):
            self.assertNotIn(secret, raw)


class CommentTests(FacebookCase):
    def comment(self, **waits):
        return self.post(self.job("comment", leg=dict(receipt=self.kept["id"], url=f"https://www.facebook.com/reel/{self.kept['id']}")),
                         **waits)

    def serve(self, lang):
        super().serve(lang)
        self.kept = self.fb.add("แก้วเก็บความเย็น 12 ชั่วโมง\n\n" + MARKER)

    def test_one_comment_goes_in_through_the_hidden_box(self):
        for lang, button in (("th", True), ("en", False)):
            with self.subTest(lang=lang, button=button):
                self.serve(lang)
                self.fb.reel["button"] = button
                for file in self.folder.glob("fb-*"):
                    file.unlink()
                self.assertEqual(self.done(self.comment())["link"]["state"], "done")
                self.assertEqual([c["text"] for c in self.fb.comments], [flow.LINK_LEAD + LINK])
                self.assertEqual(len(self.fb.requests), 1, "the button or Enter, never both")
                self.done(self.comment())
                self.assertEqual(len(self.fb.requests), 1, "already there: nothing is sent again")

    def test_someone_elses_comment_with_the_link_is_not_ours(self):
        self.fb.comments = [dict(href="/profile.php?id=777777777", name="ลูกค้า", text="อยู่ที่ " + LINK)]
        self.done(self.comment())
        self.assertEqual(len(self.fb.comments), 2)

    def test_a_comment_that_never_left_the_box_may_be_sent_later(self):
        self.fb.reel["swallow"] = True
        error = self.comment(landed=.3, step=1)
        self.assertTrue(error.nothing_sent, error)
        self.assertIn("ขึ้นแล้ว", str(error))
        self.assertEqual(self.files("fb-comment-intent.json"), [])
        self.fb.reel["swallow"] = False
        self.done(self.comment())
        self.assertEqual(len(self.fb.comments), 1)

    def test_a_comment_that_left_but_does_not_show_is_only_looked_for(self):
        self.fb.reel["stuck"], self.fb.drop = True, True        # still "Posting…", then gone
        first = self.comment(landed=.3, step=.6)
        second = self.comment(landed=.3, step=.6)
        self.assertFalse(first.nothing_sent, first)
        self.assertIn("ไม่แปะซ้ำ", str(second))
        self.assertEqual(len(self.fb.requests), 1)

    def test_a_post_of_another_page_gets_no_comment(self):
        self.kept["owner"] = OTHER
        error = self.comment()
        self.assertTrue(error.nothing_sent, error)
        self.assertIn("ไม่ใช่ของเพจที่เลือก", str(error))
        self.assertEqual(self.fb.requests, [])


class SignInTests(FacebookCase):
    def test_signed_out_or_another_person_holds_the_account(self):
        site = self.site()
        self.context.clear_cookies()
        with self.assertRaises(flow.ServiceError) as caught:
            site.sign_in(dict(id="f"))
        self.assertEqual(caught.exception.kind, "login")
        self.act_as(PAGE_ID)
        with self.assertRaises(flow.ServiceError) as caught:
            site.sign_in(dict(id="f", owner="999999999"))
        self.assertEqual(caught.exception.kind, "login")

    def test_addresses_are_compared_the_way_facebook_writes_them(self):
        same = {f"https://www.facebook.com/profile.php?id={PAGE_ID}&__tn__=R": PAGE_ID, "https://www.facebook.com/My.Shop?x=1": "myshop",
                f"https://www.facebook.com/people/Shop/{PAGE_ID}/": PAGE_ID, f"https://www.facebook.com/p/Shop-{PAGE_ID}/": PAGE_ID,
                "https://www.facebook.com/reel/900000000001/": "", "https://l.facebook.com/l.php?u=x": "",
                "https://shop.example/myshop": "", "https://www.facebook.com/": ""}
        self.assertEqual({url: profile_key(url) for url in same}, same)


LIST_PAGE = """<!doctype html><body style="margin:0"><div role=main id=list style="min-height:900px"></div><script>
const list = document.getElementById('list'), TOTAL = %d, STEP = 9;
let next = 0;
const more = () => { for (let n = 0; n < STEP && next < TOTAL; n++, next++) list.insertAdjacentHTML('beforeend',
  `<div style="height:110px"><a href="/groups/${800000000 + next}">กลุ่ม ${next}</a>` +
  `<a href="/profile.php?id=${600000000 + next}">เพจที่ ${next}</a></div>`); };
more(); addEventListener('scroll', () => { if (innerHeight + scrollY > document.body.scrollHeight - 400) more(); });
</script>"""


class ManyPagesTests(BrowserCase):
    """Owners here manage 171 Pages and more: the whole list is read, or it is said not to be."""

    def read(self, total):
        self.context.route("**/*", lambda route: route.fulfill(
            status=200, content_type="text/html; charset=utf-8", body=LIST_PAGE % total))
        self.page.goto("https://www.facebook.com/pages/?category=your_pages")
        real = self.page.wait_for_timeout
        drawn = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
        with patch.object(self.page, "wait_for_timeout", lambda ms: (real(5), self.page.evaluate(drawn))):
            return facebook_account.collect_pages(self.page, PERSON)

    def test_four_hundred_pages_that_load_while_scrolling_are_all_read(self):
        found = self.read(400)
        self.assertEqual(len(found["pages"]), 400)
        self.assertEqual(len({p["id"] for p in found["pages"]}), 400)
        self.assertTrue(found["pagesScanComplete"])

    def test_a_list_cut_short_by_a_bound_is_never_called_complete(self):
        with patch.object(facebook_account, "MAX_ROUNDS", 10):
            found = self.read(400)
        self.assertLess(len(found["pages"]), 400)
        self.assertFalse(found["pagesScanComplete"])
        short = facebook_account.DISCOVER_JS.replace(f"out.length>={facebook_account.LIST_MAX}", "out.length>=20")
        self.assertNotEqual(short, facebook_account.DISCOVER_JS)
        with patch.object(facebook_account, "DISCOVER_JS", short):
            found = self.read(60)
        self.assertEqual((len(found["pages"]), found["pagesScanComplete"]), (20, False))


if __name__ == "__main__":
    unittest.main()
