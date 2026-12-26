"""What Facebook's Reel composer shows, and the few things done to it from inside the page.

Ported from Triple Bot (read only, never imported): ``facebook_cdp_dom.py``. "Measured" below means seen on
live Facebook there, in 2026; nothing here has been run on a live account by this program yet.
  * Acting as a Page, /reels/create is a full page: a <form> holding [role=main], no dialog. As the person it
    is a dialog over the Reels feed. Every lookup stays inside that composer, because the feed, a chat window
    and other people's posts are in the same document with the same words.
  * "Next" is drawn from the start, also while the file is still going up, so "Uploading" is read first.
  * The last button is matched by its whole name: "Scheduling options Publish now" stands before the real
    "Post" on a Page and contains "publish". "Share" is left out on purpose: the feed is full of them.
  * "Checking for copyrighted content" is a standing remark, not a state.
Functions take one argument and are run with ``page.evaluate(JS, argument)``.
"""
import json

NEXT = ("next", "ถัดไป", "ต่อไป")
POST = ("post", "publish", "โพสต์", "เผยแพร่")
_LABELS = dict(
    ADD=("add video", "upload video", "เพิ่มวิดีโอ", "อัพโหลดวิดีโอ", "อัปโหลดวิดีโอ"),
    UPLOADING=("uploading", "กำลังอัปโหลด", "กำลังอัพโหลด"),
    REPLACE=("replace video", "replace media", "แทนที่วิดีโอ", "เปลี่ยนวิดีโอ"),
    # Not measured: the words Facebook uses when it will not take a file.
    REFUSED=("couldn't upload", "couldn't be uploaded", "can't upload", "can't be uploaded", "upload failed",
             "problem uploading", "file type isn't supported", "isn't a supported", "video is too short",
             "video is too long", "อัปโหลดไม่สำเร็จ", "อัพโหลดไม่สำเร็จ", "ไม่สามารถอัปโหลด", "ไม่สามารถอัพโหลด",
             "ไม่รองรับไฟล์", "วิดีโอสั้นเกินไป", "วิดีโอยาวเกินไป"),
    AI=("add ai label", "เพิ่มป้าย ai", "ป้ายกำกับ ai", "เพิ่มป้ายกำกับ ai"),
    AUDIENCE=("anyone on or off", "public", "only me", "friends", "สาธารณะ", "เฉพาะฉัน"),
    PUBLIC=("public", "สาธารณะ"),
    DONE=("done", "เสร็จสิ้น", "เสร็จ"),
    BACK=("back", "ย้อนกลับ"),
    DECLINE=("ไม่ใช่ตอนนี้", "not now"),
)

# Shared by every script here and in facebook_reel_dom.py.
PRELUDE = r"""
const sleep = ms => new Promise(r => setTimeout(r, ms));
const vis = e => {
  if (!e) return false;
  const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0';
};
const clean = s => String(s || '').replace(/\s+/g, ' ').trim();
const norm = s => clean(s).toLowerCase();
const names = e => [norm(e.getAttribute('aria-label')), norm(e.innerText || e.textContent)];
const exact = (e, labels) => names(e).some(n => n && labels.includes(n));
const holds = (e, labels) => names(e).some(n => labels.some(l => n.includes(l)));
const off = e => e.getAttribute('aria-disabled') === 'true' || !!e.disabled;
const buttons = (root, labels, match = exact) => {
  const all = [...root.querySelectorAll('[role=button],button')].filter(e => vis(e) && match(e, labels));
  return all.filter(e => !all.some(o => o !== e && o.contains(e)));     // a button inside a button is one button
};
const biggest = list => list.filter(vis).map(e => [e, e.getBoundingClientRect()])
  .sort((a, b) => b[1].width * b[1].height - a[1].width * a[1].height).map(p => p[0])[0] || null;
const pageComposer = () => !location.pathname.startsWith('/reels/create') ? null
  : biggest([...document.querySelectorAll('form')].filter(f => f.querySelector('[role=main]')));
const overlay = () => biggest([...document.querySelectorAll('div[role=dialog]')]);
const composer = () => pageComposer() || overlay();
const tag = (name, e) => {
  document.querySelectorAll('[' + name + ']').forEach(o => o.removeAttribute(name));
  if (e) e.setAttribute(name, '1');
};
"""


def script(body, **tables):
    """One ``(arg) => …`` function with the helpers above and the label tables it names."""
    used = {name: list(labels) for name, labels in {**_LABELS, **tables}.items() if name in body}
    consts = "".join(f"const {name} = {json.dumps(labels, ensure_ascii=False)};\n" for name, labels in used.items())
    return "async (arg) => {" + PRELUDE + consts + body + "}"


INPUT, BOX, PRESS = "data-saa-clip", "data-saa-caption", "data-saa-press"      # what the driver then acts on

# Marks the composer's own file input. ``arg`` true: press its "Add video" when it shows no input yet.
MARK_INPUT_JS = script("""
  const root = composer();
  if (!root) return 'no-composer';
  const input = root.querySelector('input[type=file][accept*=video]') || root.querySelector('input[type=file]');
  if (input) { tag('data-saa-clip', input); return 'ready'; }
  const add = arg && buttons(root, ADD, holds)[0];
  if (add) add.click();
  return 'no-input';
""")

# One reading of the composer, for every step. ``text`` leaves the caption box out of the state words.
SCREEN_JS = script(r"""
  const root = composer();
  if (!root) return {open: false};
  const boxes = [...root.querySelectorAll('div[role=textbox][contenteditable=true]')].filter(vis);
  let words = root.innerText || '';
  for (const b of boxes) if (b.innerText) words = words.replace(b.innerText, ' ');
  const state = norm(words);
  const over = [...document.querySelectorAll('[role=alert],[role=alertdialog],[role=dialog]')]
    .filter(e => vis(e) && !e.contains(root)).map(e => e.innerText || '');
  const refused = [words, ...over].flatMap(t => t.split('\n')).map(clean)
    .find(line => REFUSED.some(l => line.toLowerCase().includes(l))) || '';
  const count = (labels, how) => { const f = buttons(root, labels); return f.filter(e => off(e) === how).length; };
  return {
    open: true, box: boxes.length > 0, caption: boxes.length ? boxes[0].innerText : '',
    uploading: UPLOADING.some(l => state.includes(l)), replaced: buttons(root, REPLACE, holds).length > 0,
    refused: refused.slice(0, 160), next: count(arg.next, false), nextOff: count(arg.next, true),
    post: count(arg.post, false), postOff: count(arg.post, true), text: state.slice(0, 4000)};
""")

# Marks the visible caption box of this screen (the first one, as measured). -> true/false
MARK_BOX_JS = script("""
  const root = composer();
  const box = root && [...root.querySelectorAll('div[role=textbox][contenteditable=true]')].filter(vis)[0];
  tag('data-saa-caption', box);
  return !!box;
""")

# Marks the composer's button with one of these names: the only one there is, or with ``last`` the last one, and
# only while it can be pressed. -> {all: how many there are, marked}
MARK_BUTTON_JS = script("""
  const root = composer();
  const found = root ? buttons(root, arg.labels) : [];
  const pick = (found.length === 1 || arg.last) && found.filter(e => !off(e)).pop() || null;
  tag('data-saa-press', pick);
  return {all: found.length, marked: !!pick};
""")

# Turns "Add AI label" on and reads it back. Measured shapes: an input named by aria-label (the person's dialog),
# a row whose text names it around an input that only says "Off", and a role=switch row named by aria-labelledby.
# The "Boost post" row beside it holds the same switch, so a row must name the label and hold exactly one switch.
# ``arg.looks``: how many fifths of a second one press is given to show.
AI_LABEL_JS = script(r"""
  const root = composer();
  if (!root) return {ok: false, reason: 'no-composer'};
  const SEL = '[role=switch],input[type=checkbox]';
  const named = s => AI.some(l => norm(s).includes(l));
  const nameOf = e => (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
    .map(id => clean((document.getElementById(id) || {}).innerText)).join(' ').trim() || clean(e.getAttribute('aria-label'));
  const switches = n => { const all = [...n.querySelectorAll(SEL)];
    return all.filter(e => !all.some(o => o !== e && o.contains(e))); };
  const on1 = e => !!e && (e.getAttribute('aria-checked') === 'true' || e.checked === true);
  let sw = [...root.querySelectorAll(SEL)].find(e => named(nameOf(e)) || named(e.getAttribute('aria-label')));
  if (!sw) {
    const rows = [...root.querySelectorAll('[role=button],[role=switch],label')].filter(e => vis(e) && named(e.innerText))
      .sort((a, b) => a.innerText.length - b.innerText.length);
    for (const row of rows) {
      const inner = switches(row);
      if (row.getAttribute('role') === 'switch' && inner.length <= 1) sw = row;
      else if (row.getAttribute('role') !== 'switch' && inner.length === 1) sw = inner[0];
      if (sw) break;
    }
  }
  if (!sw) return {ok: false, reason: 'no-switch'};
  const inner = sw.tagName === 'INPUT' ? null : sw.querySelector(SEL);
  const on = () => on1(sw) || on1(inner);
  const targets = [sw, inner, sw.parentElement && sw.parentElement.closest('[role=button],label')];
  for (const target of targets.filter((e, n) => e && targets.indexOf(e) === n)) {
    if (on()) break;
    target.click();
    for (let n = 0; n < arg.looks && !on(); n++) await sleep(200);      // a second press on a slow switch turns it off
  }
  return on() ? {ok: true} : {ok: false, reason: 'did-not-stick'};
""")

# Chooses Public and reads the row back. -> {ok, reason?, seen}. ``arg.tries``: half seconds for the row and the
# picker to be drawn.
# The picker is a dialog of its own over a Page's composer and part of the person's dialog.
AUDIENCE_JS = script(r"""
  const row = () => composer() && buttons(composer(), AUDIENCE, holds)[0];
  const says = () => { const r = row(); return r ? norm(r.innerText || r.getAttribute('aria-label')) : ''; };
  const open = s => PUBLIC.some(l => s.includes(l));
  for (let n = 0; n < arg.tries && !row(); n++) await sleep(500);
  const before = says();
  if (!before) return {ok: false, reason: 'no-opener', seen: ''};
  if (open(before)) return {ok: true, seen: before.slice(0, 60)};
  row().click();
  let choice = null;
  for (let n = 0; n < arg.tries && !choice; n++) {
    await sleep(500);
    const panel = overlay() || composer();
    choice = [...panel.querySelectorAll('*')].filter(e => vis(e) && !(row() && row().contains(e)))
      .map(e => [e, norm(e.innerText)]).filter(p => p[1] && p[1].length <= 90 && PUBLIC.some(l => p[1].startsWith(l)))
      .sort((a, b) => a[1].length - b[1].length).map(p => p[0])[0];
  }
  if (choice) { (choice.closest('[role=radio],[role=menuitemradio],[role=button],label') || choice).click(); await sleep(400); }
  const panel = overlay();                                    // closed again either way: it covers the next steps
  const close = panel && (buttons(panel, DONE)[0] || buttons(panel, BACK)[0]);
  if (close) close.click();
  for (let n = 0; n < arg.looks && !open(says()); n++) await sleep(200);
  return {ok: open(says()), reason: choice ? 'did-not-stick' : 'no-option', seen: says().slice(0, 60)};
""")

# Answers a sales pop-up laid over the composer ("Add a WhatsApp button") with its own "Not now". Measured: it
# comes right after Post, and the reel does not go out until it is answered. Never touches the composer itself.
DECLINE_JS = script("""
  const page = pageComposer();
  for (const d of [...document.querySelectorAll('div[role=dialog]')].filter(vis)) {
    if (page && (d.contains(page) || page.contains(d)) || d.querySelector('input[type=file]')) continue;
    const no = buttons(d, DECLINE).find(e => !off(e));
    if (no) { const said = clean(d.innerText).slice(0, 160); no.click(); return said || '(pop-up)'; }
  }
  return '';
""")

# Measured: with a clip attached, leaving raises "Leave site?" and the next page never opens.
RELEASE_JS = """() => {
  window.onbeforeunload = null;
  const P = window.BeforeUnloadEvent && BeforeUnloadEvent.prototype;
  if (P) {
    Object.defineProperty(P, 'returnValue', {configurable: true, get: () => '', set: () => {}});
    P.preventDefault = () => {};
  }
}"""
