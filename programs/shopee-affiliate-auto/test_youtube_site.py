"""The YouTube browser layer in a real headless Chrome, against hand-written Studio and watch pages.
Every request is answered here or refused: nothing reaches the internet, no account or profile is used."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import facebook_publish as flow
from test_facebook_site import BrowserCase, LINK, MARKER, TASK
import youtube_account
from youtube_site import TWO_POSTS, Waits, YouTubeSite, shown_public
import youtube_studio

CHANNEL, OTHER = "UC" + "a" * 22, "UC" + "b" * 22
OLD = "oldvideo001"
# Ends of waits are generous, for a busy computer; a test that is about one running out shortens it.
FAST = Waits(settle=10, poll=25, again=50, click=3000, step=3, window=5, next=3, stall=3, upload=8, ready=3, taken=3,
             landed=4)

WORDS = dict(
    th=dict(steps=["รายละเอียด", "องค์ประกอบวิดีโอ", "การตรวจสอบ", "การเปิดเผย"], next="ถัดไป", publish="เผยแพร่", more="แสดงเพิ่มเติม",
            yes="ใช่", no="ไม่", altered="เนื้อหาที่มีการดัดแปลง", uploading="กำลังอัปโหลด", checking="เรายังตรวจสอบเนื้อหาของคุณอยู่",
            anyway="เผยแพร่ต่อไป", back="ย้อนกลับ", public="สาธารณะ", private="ส่วนตัว", draft="ฉบับร่าง",
            off="ปิดความคิดเห็น", full="ถึงขีดจำกัดการอัปโหลดรายวันแล้ว", phone="ยืนยันหมายเลขโทรศัพท์ของคุณ",
            banned="ช่องนี้ถูกระงับ"),
    en=dict(steps=["Details", "Monetization", "Video elements", "Checks", "Visibility"], next="Next", publish="Publish",
            more="Show more", yes="Yes", no="No", altered="Altered content", uploading="Uploading",
            checking="We're still checking your content", anyway="Publish anyway", back="Go back", public="Public",
            private="Private", draft="Draft", off="Comments are turned off.", full="Daily upload limit reached",
            phone="Verify your phone number", banned="This channel is suspended"))

STUDIO = """<!doctype html><title>Studio</title><style>ytcp-uploads-dialog,ytcp-video-row,ytcp-confirmation-dialog,
ytcp-button,tp-yt-paper-radio-button,ytcp-video-upload-progress,ytcp-video-metadata-visibility,ytcp-video-share-dialog
{display:block;min-width:60px;min-height:12px} [id=textbox]{min-height:20px;white-space:pre-wrap}</style>
<script>window.ytcfg = {get: k => ({CHANNEL_ID: 'OPENCHANNEL'})[k]};</script><body>BODY</body>"""

UPLOAD = r"""<ytcp-uploads-dialog id=dlg></ytcp-uploads-dialog><script>
const O = OPTIONS, W = WORDS, dlg = document.getElementById('dlg'), did = s => (window.done = window.done || []).push(s);
const el = html => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; };
const ask = async (path, body) => (await fetch(path, {method: 'POST', body: JSON.stringify(body)})).json();
// Studio's own buttons ignore a made-up mouse press (measured in Triple Bot): only a plain click() has no detail.
const button = (tag, id, name, act) => { const b = el(`<${tag} id="${id}">${name}</${tag}>`);
  b.onclick = e => e.detail === 0 && b.getAttribute('aria-disabled') !== 'true' && act(); return b; };
let video = null, uploading = true, at = 0, privacy = O.start || 'PRIVATE', kids = null, altered = null;
const radio = (name, label, act) => { const r = el(`<tp-yt-paper-radio-button role=radio aria-checked=false name="${name}">${label}</tp-yt-paper-radio-button>`);
  r.onclick = () => { if (!act()) return; r.parentNode.querySelectorAll('[role=radio]').forEach(o => o.setAttribute('aria-checked', o === r)); };
  return r; };
function complain(where, text) {
  if (where === 'over') document.body.append(el(`<div role=dialog style="position:fixed;top:0;width:300px;height:80px">${text}</div>`));
  else dlg.append(el(`<div class=error-area style="height:20px">${text}</div>`));
}
function pick() {
  const input = el('<input type=file>');
  input.onchange = async () => {
    did('file');
    if (O.refuse) return complain(O.where || 'over', O.refuse);
    const got = await ask('/upload/studio?authuser=0', {file: input.files[0].name});
    video = got.id; details(input.files[0].name.replace(/\.\w+$/, ''));
    if (!O.stuck) setTimeout(() => { uploading = false; draw(); }, O.uploadMs);
    if (O.refuseLater) setTimeout(() => complain('over', O.refuseLater), 30);
  };
  dlg.append(input);
}
const parts = {};
function details(name) {
  dlg.replaceChildren(...['steps', 'one', 'two', 'link', 'progress'].map(k => parts[k] = el(`<div id=${k}></div>`)));
  parts.steps.append(...W.steps.map((s, n) => button('button', 'step-badge-' + n, s, () => {})));
  for (const text of [name, '']) { const b = el('<div id=textbox contenteditable=true></div>'); b.innerText = text; parts.one.append(b); }
  if (O.cut) parts.one.lastChild.addEventListener('input', e => { e.target.innerText = e.target.innerText.slice(0, O.cut); });
  const group = el('<div></div>');
  group.append(radio('VIDEO_MADE_FOR_KIDS_MFK', 'kids', () => (kids = true)), radio('VIDEO_MADE_FOR_KIDS_NOT_MFK', 'not', () => (kids = false, true)));
  parts.one.append(group);
  parts.one.append(button('ytcp-button', 'toggle-button', W.more, () => {
    if (!O.altered) return;
    const more = el(`<section><h3>${W.altered}</h3><div></div></section>`), names = O.altered === 'named';
    more.lastChild.append(radio(names ? 'VIDEO_HAS_ALTERED_CONTENT_YES' : 'a', W.yes, () => (altered = true)),
                          radio(names ? 'VIDEO_HAS_ALTERED_CONTENT_NO' : 'b', W.no, () => (altered = false, true)));
    parts.one.append(more); document.getElementById('toggle-button').remove();
  }));
  dlg.append(button('ytcp-button', 'next-button', W.next, () => { if (at < W.steps.length - 1) { at++; draw(); } }),
             button('ytcp-button', 'done-button', W.publish, publish));
  if (!O.hideLink) setTimeout(() => { parts.link.append(el(`<a href="https://youtube.com/shorts/${video}?feature=share">link</a>`)); }, 40);
  draw();
}
function draw() {
  const last = at === W.steps.length - 1;
  [...parts.steps.children].forEach((b, n) => { b.setAttribute('aria-selected', n === at);
    if (O.claim && n === W.steps.length - 2) b.setAttribute('state', 'error'); });
  parts.one.hidden = at > 0;
  document.getElementById('next-button').toggleAttribute('hidden', last);
  document.getElementById('done-button').toggleAttribute('hidden', !last);
  if (last && !parts.two.firstChild) {
    const group = el('<div id=privacy-radios></div>');
    group.append(...['PRIVATE', 'UNLISTED', 'PUBLIC'].map(p => radio(p, p, () => !O.locked && (privacy = p))));
    parts.two.append(group);
  }
  parts.progress.replaceChildren(el(`<ytcp-video-upload-progress ${uploading ? 'uploading' : ''}>${uploading ? W.uploading : 'ok'}</ytcp-video-upload-progress>`));
}
function publish() {
  did('publish');
  if (uploading) did('too early');
  if (!O.checking) return finish();
  const ask_ = el(`<ytcp-confirmation-dialog><p>${W.checking}</p></ytcp-confirmation-dialog>`);
  ask_.append(button('ytcp-button', 'x1', W.back, () => did('back')), button('ytcp-button', 'x2', W.anyway, () => { did('anyway'); ask_.remove(); finish(); }));
  document.body.append(ask_);
}
async function finish() {
  const [title, text] = [...document.querySelectorAll('[id=textbox]')].map(b => b.innerText);
  await ask('/youtubei/v1/video_manager/metadata_update', {id: video, title, text, privacy, kids, altered});
  document.getElementById('done-button').remove();
  document.body.append(el('<ytcp-video-share-dialog>ok</ytcp-video-share-dialog>'));
}
pick();
</script>"""

WATCH = r"""<!doctype html><title>watch</title><style>ytd-comments,ytd-commentbox,ytd-comment-thread-renderer,#placeholder-area,
#contenteditable-root,ytd-author-comment-badge-renderer{display:block;min-height:20px;min-width:80px}</style>
<script>var ytInitialPlayerResponse = PLAYER; window.ytcfg = {get: k => (CONFIG)[k]};</script>
<body>MASTHEAD<div style="height:1500px">player</div><div id=slot></div><script>
const O = OPTIONS, W = WORDS, slot = document.getElementById('slot');
const el = html => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; };
const row = c => { const r = el(`<ytd-comment-thread-renderer><a id=author-text href="${c.author}">who</a>
  ${c.creator ? '<ytd-author-comment-badge-renderer>c</ytd-author-comment-badge-renderer>' : ''}<div id=content-text></div></ytd-comment-thread-renderer>`);
  r.querySelector('#content-text').innerHTML = c.text.replace(/https:\S+/g, u => `<a href="https://www.youtube.com/redirect?q=${encodeURIComponent(u)}">${u.slice(0, 14)}...</a>`);
  return r; };
addEventListener('scroll', () => {
  if (slot.firstChild) return;
  const all = el('<ytd-comments></ytd-comments>'); slot.append(all);
  if (O.off) { all.textContent = W.off; return; }
  const closed = el('<div id=placeholder-area>Add a comment</div>'); all.append(closed);
  COMMENTS.forEach(c => all.append(row(c)));
  closed.onclick = () => {
    closed.remove();
    const box = el('<ytd-commentbox><div id=contenteditable-root contenteditable=true></div><div id=submit-button><button disabled>go</button></div></ytd-commentbox>');
    const text = box.firstChild, go = box.querySelector('button');
    text.oninput = () => { go.disabled = !text.innerText.trim(); };
    go.onclick = async () => {
      (window.done = window.done || []).push('send');
      if (O.swallow) return;
      const said = text.innerText; text.innerText = '';
      const r = await fetch('/youtubei/v1/comment/create_comment', {method: 'POST', body: JSON.stringify({text: said})});
      const c = await r.json(); if (c.text) box.after(row(c));
    };
    all.prepend(box);
  };
});
</script>"""


class FakeYouTube:
    """Answers studio.youtube.com and www.youtube.com, and keeps the videos and comments sent to them."""

    def __init__(self, lang="th"):
        self.words, self.videos, self.comments, self.sent, self.blocked = WORDS[lang], {}, [], [], []
        self.options = dict(uploadMs=80, altered="named")
        self.watch = {}
        self.channel = self.open = CHANNEL          # signed in as this one; Studio shows that one
        self.menu = [CHANNEL]
        self.signed_out = self.no_channel = self.drop = False
        self.visible = True             # Studio says the visibility on the video's page
        self.add(OLD, title="คลิปเก่า", text="เก่า")

    def add(self, video_id, privacy="PUBLIC", title="แก้วเย็น", text="", channel=CHANNEL, **values):
        self.videos[video_id] = dict(id=video_id, privacy=privacy, title=title, text=text, channel=channel, **values)
        return self.videos[video_id]

    def _shown(self, video):
        return self.words[dict(PUBLIC="public", PRIVATE="private").get(video["privacy"], "draft")]

    def _fill(self, page, options=(), **parts):
        for name, value in dict(parts, OPTIONS=json.dumps(options), WORDS=json.dumps(self.words)).items():
            page = page.replace(name, value)
        return page

    def studio(self, parts):
        path = parts.path.strip("/").split("/")
        if path[0] == "video" and path[1] not in self.videos:
            body = "<h1>Oops, something went wrong.</h1>"
        elif path[0] == "video":
            video = self.videos[path[1]]
            body = "".join(f"<div id=textbox contenteditable=true>{video[k]}</div>" for k in ("title", "text"))
            body += f"<ytcp-video-metadata-visibility>Visibility\n{self._shown(video)}</ytcp-video-metadata-visibility>" * self.visible
        elif "d=ud" in parts.query:
            body = self._fill(UPLOAD, self.options)
        elif path[-1] in ("short", "upload"):
            mine = [v for v in reversed(self.videos.values()) if v["channel"] == self.open]
            where = dict(short="/video/{}/edit", upload="/videos/upload?d=ud&udvid={}")[path[-1]]
            body = "".join(f"<ytcp-video-row><a href='{where.format(v['id'])}'>{v['title']}</a><p>{self._shown(v)}</p></ytcp-video-row>"
                           for v in mine if (v["privacy"] == "DRAFT") == (path[-1] == "upload"))
        else:
            body = "<h1>Dashboard</h1>"
        return STUDIO.replace("BODY", body).replace("OPENCHANNEL", self.open)

    def watch_page(self, parts):
        video = self.videos[parse_qs(parts.query)["v"][0]]
        player = dict(videoDetails=dict(videoId=video["id"], channelId=video["channel"], isPrivate=video["privacy"] != "PUBLIC"),
                      microformat=dict(playerMicroformatRenderer=dict(isUnlisted=False)))
        config = dict(LOGGED_IN=True, INNERTUBE_API_KEY="k", INNERTUBE_CONTEXT=dict(client={}))
        masthead = "<ytd-masthead><div id=buttons><a href='https://accounts.google.com/ServiceLogin'>เข้าสู่ระบบ</a></div></ytd-masthead>"
        return self._fill(WATCH, self.watch, PLAYER=json.dumps(player), CONFIG=json.dumps(config),
                          COMMENTS=json.dumps(self.comments), MASTHEAD=masthead if self.signed_out else "")

    def api(self, parts, body):
        name = parts.path.rsplit("/", 1)[-1]
        if name in ("account_menu", "accounts_list"):
            if name == "account_menu":
                return {}
            return dict(items=[dict(accountName=dict(simpleText="ช่อง " + c[2]), isSelected=c == self.channel,
                                    token=dict(clientCacheKey=c[2:])) for c in self.menu])
        self.sent.append(name)
        if name == "studio":
            return self.add(f"newvideo{len(self.videos):03}", "DRAFT", body["file"].rsplit(".")[0], file=body["file"])
        if name == "metadata_update":
            self.videos[body["id"]].update(body)
            return {}
        if self.drop:
            return {}
        self.comments.append(dict(author="https://www.youtube.com/@main", creator=False, text=body["text"]))
        return self.comments[-1]

    def handle(self, route):
        request = route.request
        parts = urlsplit(request.url)
        if parts.hostname not in ("studio.youtube.com", "www.youtube.com") or parts.path == "/favicon.ico":
            self.blocked.append(request.url)
            return route.abort()
        if request.method == "POST":
            answer = self.api(parts, json.loads(request.post_data or "{}"))
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))
        if parts.hostname == "studio.youtube.com" and parts.path == "/":
            to = "/create_channel" if self.no_channel else f"/channel/{self.channel}"
            page = f"<script>history.replaceState(null, '', '{to}')</script>"
            return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=page)
        page = (self.studio(parts) if parts.hostname == "studio.youtube.com" else
                self.watch_page(parts) if parts.path == "/watch" else "<h1>YouTube</h1>")
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=page)


class YouTubeCase(BrowserCase):
    def setUp(self):
        super().setUp()
        self.serve("th")

    def serve(self, lang):
        self.yt = FakeYouTube(lang)
        self.answer(self.yt.handle)

    def site(self, **waits):
        return YouTubeSite(self.page, replace(FAST, **waits))

    def job(self, placement="caption", leg=None, **values):
        text = "แก้วเก็บความเย็น 🔥 12 ชั่วโมง" + (f"\n\n{flow.LINK_LEAD}{LINK}" if placement == "caption" else "") + "\n\n" + MARKER
        channels = [dict(id=c, name="ช่อง", handle="@main") for c in self.yt.menu]
        return flow.Job(**{**dict(dest="yt", task_id=TASK, account=dict(id="y", channels=channels), folder=self.folder,
                                  target=dict(id=CHANNEL, name="ช่องหลัก", handle="@main"), leg=leg or {}, title="แก้วเย็นนาน",
                                  placement=placement, link=LINK, caption=text, clip=lambda: self.clip), **values})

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

    def new(self):
        return [v for v in self.yt.videos.values() if v["id"] != OLD]


class PostingTests(YouTubeCase):
    def test_a_short_goes_out_once_with_its_answers_and_its_own_id(self):
        for lang, altered in (("th", "named"), ("en", "words")):
            with self.subTest(lang=lang, altered=altered):
                self.serve(lang)
                self.yt.options.update(altered=altered, checking=lang == "en")
                for file in self.folder.glob("yt-*"):
                    file.unlink()
                result = self.done(self.post())
                [video] = self.new()
                self.assertEqual((result["receipt"], result["url"]), (video["id"], "https://www.youtube.com/shorts/" + video["id"]))
                self.assertEqual(result["link"]["state"], "inCaption")
                self.assertNotIn("warnings", result)
                self.assertEqual((video["title"], video["privacy"], video["kids"], video["altered"]), ("แก้วเย็นนาน", "PUBLIC", False, True))
                self.assertIn(MARKER, video["text"])
                self.assertIn(LINK, video["text"])
                self.assertEqual(video["file"], MARKER.lstrip("#") + ".mp4", "a draft is called after its file")
                self.assertEqual(self.files(video["file"]), [], "only for the upload")
                self.assertTrue(self.clip.is_file())
                self.assertEqual(self.yt.sent, ["studio", "metadata_update"])
                intent = self.saved("yt-post-intent.json")
                self.assertEqual((intent["hint"], intent["pressed"]), (video["id"], True))
                self.yt.videos.pop(video["id"])         # Studio does not list it (yet)
                look = self.post(self.job(leg=dict(submitted=True, checkOnly=True)), step=1)
                self.assertEqual(look, dict(state="absent", pressed=True))

    def test_publish_waits_until_the_whole_file_is_up(self):
        self.yt.options["uploadMs"] = 900
        site, pressed = self.site(), []
        with patch.object(site, "find_post", side_effect=lambda *a, **k: pressed.extend(
                self.page.evaluate("() => window.done")) or dict(id="x", public=True)):
            flow.publish(site, self.job())
        self.assertEqual(pressed, ["file", "publish"])

    def test_an_ai_answer_that_is_not_there_is_said(self):
        self.yt.options["altered"] = ""
        result = self.done(self.post(step=1.5))
        self.assertEqual(result["warnings"], [youtube_studio.NO_AI_ANSWER])
        self.assertIn("ทำด้วย AI", result["note"])

    def test_a_copyright_remark_is_passed_on_and_is_no_failure(self):
        self.yt.options["claim"] = True
        result = self.done(self.post())
        self.assertEqual(result["warnings"], [youtube_studio.CHECKS])
        self.assertEqual(self.new()[0]["privacy"], "PUBLIC")

    def test_an_upload_that_stops_moving_is_never_published_nor_sent_again(self):
        self.yt.options["stuck"] = True
        error = self.post(stall=.4)
        self.assertFalse(error.nothing_sent, "YouTube keeps a draft")
        self.assertIn("ค้างอยู่", str(error))
        again = self.post(self.job(leg=dict(submitted=True)))
        self.assertIn("ยังไม่เผยแพร่", str(again))
        self.assertEqual((self.yt.sent, len(self.new())), (["studio"], 1))

    def test_public_that_does_not_stick_or_a_cut_description_is_not_published(self):
        for options, said in ((dict(locked=True), "สาธารณะ"), (dict(cut=10), "อ่านกลับไม่ครบ")):
            with self.subTest(said=said):
                self.serve("th")
                self.yt.options.update(options)
                for file in self.folder.glob("yt-*"):
                    file.unlink()
                self.assertIn(said, str(self.post(step=.6)))
                self.assertEqual(self.new()[0]["privacy"], "DRAFT")

    def test_stopped_while_uploading_stays_a_draft(self):
        asked = []
        error = self.post(self.job(refuse=lambda: asked.append(1) or ("ยกเลิกแล้ว" if len(asked) > 1 else "")))
        self.assertFalse(error.nothing_sent, "the draft is there")
        self.assertIn("ฉบับร่าง", str(error))
        self.assertEqual(self.yt.sent, ["studio"])


class RefusalTests(YouTubeCase):
    def test_what_studio_refuses_is_said_in_the_right_kind_and_nothing_was_sent(self):
        cases = (("full", "technical", youtube_studio.FULL_WAIT), ("phone", "captcha", None), ("banned", "target", None))
        for lang in ("th", "en"):
            for word, kind, wait in cases:
                with self.subTest(lang=lang, word=word):
                    self.serve(lang)
                    self.yt.options.update(refuse=self.yt.words[word], where="error" if lang == "en" else "over")
                    error = self.post()
                    self.assertEqual((error.kind, error.nothing_sent, error.wait), (kind, True, wait), error)
                    self.assertEqual(self.files("yt-post-intent.json", "yt-post-intent.not-sent.json"), ["yt-post-intent.not-sent.json"])
                    self.assertEqual(self.yt.sent, [])
        self.serve("th")
        self.done(self.post())                  # the next day: one Short, with nothing in its way

    def test_a_refusal_after_the_clip_got_its_address_still_counts_as_sent(self):
        self.yt.options.update(refuseLater=self.yt.words["full"], stuck=True)
        error = self.post(stall=.4)
        self.assertFalse(error.nothing_sent, error)
        self.assertEqual(self.files("yt-post-intent.json"), ["yt-post-intent.json"])
        self.assertNotIn("pressed", self.saved("yt-post-intent.json"))

    def test_a_phone_check_over_the_details_does_not_prove_that_nothing_was_kept(self):
        self.yt.options.update(refuseLater=self.yt.words["phone"], stuck=True, hideLink=True)
        error = self.post(step=.6)
        self.assertEqual((error.kind, error.nothing_sent), ("captcha", False), error)
        self.assertEqual(self.files("yt-post-intent.json"), ["yt-post-intent.json"])

    def test_no_channel_or_another_one_open_sends_nothing(self):
        self.yt.no_channel = True
        self.assertEqual(self.post().kind, "target")
        self.serve("th")
        self.yt.open = OTHER                    # the address still names the chosen one
        error = self.post()
        self.assertEqual((error.kind, error.nothing_sent), ("target", True))
        self.serve("th")
        self.yt.open = ""                       # Studio does not say: nothing goes out on a guess
        error = self.post(step=.6)
        self.assertTrue(error.nothing_sent, error)
        self.assertIn("ยังยืนยันไม่ได้", str(error))
        self.assertEqual((self.yt.sent, self.files("yt-post-intent.json")), ([], []))

    def test_a_channel_changed_during_the_upload_is_not_published_to(self):
        def refuse():
            self.page.evaluate("id => { window.ytcfg = {get: () => id}; }", OTHER)
            return ""
        error = self.post(self.job(refuse=refuse))
        self.assertEqual((error.kind, self.yt.sent), ("target", ["studio"]))


class ReadBackTests(YouTubeCase):
    def test_a_draft_cut_off_before_its_text_is_found_by_its_name_and_not_uploaded_twice(self):
        class Dead(BaseException):
            pass
        site = self.site()
        with patch.object(youtube_studio.Wizard, "_details", side_effect=Dead), self.assertRaises(Dead):
            flow.publish(site, self.job())
        self.assertEqual([(v["privacy"], v["text"]) for v in self.new()], [("DRAFT", "")])
        self.yt.videos[self.new()[0]["id"]].pop("file")
        error = self.post(self.job(leg=dict(submitted=True)))
        self.assertIn("ยังไม่เผยแพร่", str(error))
        self.assertEqual((self.yt.sent, self.files("yt-post-check.json")), (["studio"], []))
        self.assertEqual(self.post(self.job(leg=dict(submitted=True, checkOnly=True))), dict(state="absent"))

    def look(self, hint=None, wait=0):
        site = self.site(step=1.5)
        site.sign_in(dict(id="y"))
        site.use_target(dict(id=CHANNEL, name="ช่องหลัก"), self.folder)
        return site.find_post(site.channel, MARKER, hint=hint, wait=wait)

    def test_a_video_of_another_channel_is_never_a_receipt(self):
        self.yt.add("foreign0001", text=MARKER, channel=OTHER)
        self.assertIsNone(self.look())
        self.yt.visible = False                 # and its own page names the other channel
        self.assertIsNot((self.look(hint="foreign0001") or {}).get("public"), True)

    def test_public_is_read_from_studio_or_from_the_videos_own_page(self):
        self.yt.add("newvideo001", text=MARKER)
        for visible in (True, False):
            self.yt.visible = visible
            self.assertIs(self.look()["public"], True, visible)
        self.yt.videos["newvideo001"]["privacy"] = "PRIVATE"
        for visible in (True, False):
            self.yt.visible = visible
            self.assertIs(self.look()["public"], False, visible)

    def test_two_public_ones_are_not_chosen_between_and_a_late_one_is_waited_for(self):
        self.yt.add("newvideo001", "PRIVATE", text=MARKER)
        looked, original = [], self.yt._shown

        def shown(video):
            looked.append(1)
            if len(looked) > 6:
                self.yt.videos["newvideo001"]["privacy"] = "PUBLIC"
            return original(video)
        self.yt._shown = shown
        self.assertIs(self.look(wait=8)["public"], True)
        self.yt.add("newvideo002", text=MARKER)
        with self.assertRaises(flow.ServiceError) as caught:
            self.look()
        self.assertEqual(str(caught.exception), TWO_POSTS)

    def test_the_words_for_the_visibility(self):
        said = {"Visibility\nPublic": True, "สาธารณะ": True, "Private": False, "ฉบับร่าง": False, "Publicity": None, "": None,
                "Public\nDraft": False}
        self.assertEqual({text: shown_public(text) for text in said}, said)


class CommentTests(YouTubeCase):
    def setUp(self):
        super().setUp()
        self.yt.add("newvideo001", text=MARKER)

    def comment(self, **waits):
        leg = dict(receipt="newvideo001", url="https://www.youtube.com/shorts/newvideo001")
        return self.post(self.job("comment", leg=leg), **dict(dict(step=1.5), **waits))

    def test_one_comment_goes_in_and_is_seen_again(self):
        self.yt.comments = [dict(author="https://www.youtube.com/@fan", creator=False, text="อยู่ที่ " + LINK)]
        self.assertEqual(self.done(self.comment())["link"]["state"], "done")
        self.assertEqual([c["text"] for c in self.yt.comments[1:]], [flow.LINK_LEAD + LINK])
        self.done(self.comment())
        self.assertEqual(self.yt.sent, ["create_comment"], "someone else's is not ours, and ours is sent once")

    def test_a_comment_that_never_left_may_be_sent_later(self):
        self.yt.watch["swallow"] = True
        error = self.comment(landed=.3)
        self.assertTrue(error.nothing_sent, error)
        self.assertEqual(self.files("yt-comment-intent.json"), [])
        self.yt.watch["swallow"] = False
        self.done(self.comment())
        self.assertEqual(self.yt.sent, ["create_comment"])

    def test_a_comment_that_left_but_does_not_show_is_only_looked_for(self):
        self.yt.drop = True
        self.assertFalse(self.comment(landed=.3).nothing_sent)
        self.assertIn("ไม่แปะซ้ำ", str(self.comment(landed=.3)))
        self.assertEqual(self.yt.sent, ["create_comment"])

    def test_comments_off_signed_out_or_another_channel_open_sends_nothing(self):
        self.yt.watch["off"] = True
        self.assertIn("ปิดคอมเมนต์", str(self.comment()))
        self.yt.watch["off"], self.yt.signed_out = False, True
        self.assertEqual(self.comment().kind, "login")
        self.yt.signed_out = False
        self.yt.menu = [CHANNEL, OTHER]
        real, self.yt.watch_page = self.yt.watch_page, lambda parts: (setattr(self.yt, "channel", OTHER), real(parts))[1]
        error = self.comment()                  # Studio is on the chosen channel, youtube.com is not
        self.assertEqual((error.kind, error.nothing_sent), ("target", True), error)
        self.assertIn("สลับช่อง", str(error))
        self.yt.channel, one = CHANNEL, [dict(id=CHANNEL, name="ช่อง", handle="@main")]
        error = self.post(self.job("comment", leg=dict(receipt="newvideo001"), account=dict(id="y", channels=one)), step=1.5)
        self.assertEqual(error.kind, "target", "the saved list knew one channel, YouTube has another one open")
        self.assertEqual((self.yt.sent, self.files("yt-comment-intent.json")), ([], []))


class ChannelMenuTests(YouTubeCase):
    def test_the_channel_menu_gives_ids_and_the_open_one(self):
        self.yt.menu = [CHANNEL, OTHER]
        self.page.goto("https://www.youtube.com/watch?v=" + OLD)
        found = youtube_account.channels_from(self.page.evaluate(youtube_account.CHANNELS_JS))
        self.assertEqual([(c["id"], c["selected"]) for c in found], [(CHANNEL, True), (OTHER, False)])


if __name__ == "__main__":
    unittest.main()
