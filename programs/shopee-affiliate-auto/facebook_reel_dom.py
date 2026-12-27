"""What a posted Reel, its comments and a Page's own Reels tab show.

Ported from Triple Bot (read only, never imported): ``facebook_cdp_dom.py`` (``_POST_COLUMN_HELPERS``, the
comment tables, ``_VERIFY_JS``, all measured there on live reels), with "See more" and the Page's own addresses
from Thaimart Affiliate Auto 0.1.5 (``facebook_receipts.py``). Not yet run on a live account by this program.
  * A reel's page can hold the next reels too, each with its own video, caption and "Comment, 3 comments".
    What belongs to this reel is the widest part of the page around its video that holds one video only.
  * The comment box may be missing until "Comment" is pressed.
  * A comment still being sent carries links with ``comment_id=client:…``; Facebook may still refuse it.
"""
from facebook_dom import script

COMMENT_BOX, COMMENT_OPEN, COMMENT_SEND, MORE = ("data-saa-comment", "data-saa-comment-open",
                                                 "data-saa-comment-send", "data-saa-more")
_REEL = dict(
    MISSING=("this page isn't available", "the link may be broken", "this content isn't available", "content not found",
             "page not found", "ไม่สามารถดูหน้านี้ได้ในขณะนี้", "ไม่พบเนื้อหา", "เนื้อหานี้ไม่พร้อมใช้งาน",
             "ลิงก์นี้อาจใช้งานไม่ได้", "หน้านี้ไม่พร้อมใช้งาน"),
    SEE_MORE=("see more", "... see more", "… see more", "ดูเพิ่มเติม", "... ดูเพิ่มเติม", "… ดูเพิ่มเติม"),
    # Not measured: how the small audience sign is named on a reel's page.
    SHARED=("shared with ", "แชร์กับ"),
    OPEN_TO=("public", "สาธารณะ"),
    ONLY_ME=("only me", "เฉพาะฉัน"),
    SOME=("friends", "your friends", "close friends", "specific friends", "custom", "เพื่อน", "เพื่อนของคุณ",
          "เพื่อนสนิท", "เพื่อนที่ระบุ", "กำหนดเอง"),
    BOXES=("write a comment", "comment as", "เขียนความคิดเห็น", "แสดงความคิดเห็นในชื่อ"),
    CONTROL=("comment", "ความคิดเห็น", "แสดงความคิดเห็น"),
    SEND=("post comment", "โพสต์ความคิดเห็น", "ส่งความคิดเห็น"),
)
_COLUMN = r"""
const FRAME = '[role=navigation],[role=banner]';
const onScreen = e => { const r = e.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; };
const video = (() => {
  const all = [...document.querySelectorAll('video')].filter(vis);
  return all.find(v => v.closest('[role=dialog]')) || all.find(onScreen) || all[0] || null;
})();
const widen = keep => {
  let best = null;
  for (let n = video; n && n.tagName !== 'BODY' && !n.querySelector(FRAME) && keep(n); n = n.parentElement) best = n;
  return best;
};
const reel = widen(n => n.tagName === 'VIDEO' || n.querySelectorAll('video').length === 1);
const column = video && video.closest('[role=dialog]') || widen(() => true);
const inComment = e => { const a = e.closest('[role=article]'); return !!a && !a.querySelector('video'); };
const boxOf = root => [...root.querySelectorAll('div[role=textbox][contenteditable=true]')].filter(vis);
"""


def _reel(body):
    return script(_COLUMN + body, **_REEL)


# The Page's own reels, newest first, and the addresses Facebook gives for that Page.
TAB_JS = script(r"""
  const root = document.querySelector('[role=main]') || document;
  const ids = [...root.querySelectorAll('a[href]')].map(a => (a.href.match(/\/reel\/(\d{6,})/) || [])[1]).filter(Boolean);
  const meta = s => { const e = document.querySelector(s); return e ? e.getAttribute('href') || e.getAttribute('content') || '' : ''; };
  const body = document.body ? norm(document.body.innerText) : '';
  return {ids: [...new Set(ids)].slice(0, 30), missing: MISSING.some(l => body.includes(l)),
          addresses: [location.href, meta('link[rel=canonical]'), meta('meta[property="og:url"]')]};
""", **_REEL)

# Marks the next "See more" of this reel's own caption, never one inside a comment. -> true/false
MARK_MORE_JS = _reel(r"""
  const found = !reel ? [] : [...reel.querySelectorAll('[role=button],button,span,div')].filter(e =>
    vis(e) && exact(e, SEE_MORE) && !inComment(e) && !e.querySelector('[role=button],button'));
  tag('data-saa-more', found[0]);
  return found.length > 0;
""")

# Everything a receipt needs, read from the reel's own part of the page.
REEL_JS = _reel(r"""
  const body = document.body ? norm(document.body.innerText) : '';
  const missing = MISSING.find(l => body.includes(l)) || '';
  if (!reel) return {missing, video: false, text: '', links: [], owners: [], audience: ''};
  const own = [...reel.querySelectorAll('*')].filter(e => !inComment(e) && !e.closest('[role=textbox]'));
  const comments = [...reel.querySelectorAll('[role=article]')].filter(inComment);
  let text = reel.innerText || '';
  for (const c of comments) if (c.innerText) text = text.replace(c.innerText, ' ');
  for (const b of boxOf(reel)) if (b.innerText) text = text.replace(b.innerText, ' ');
  const links = own.filter(e => e.tagName === 'A' && e.href);
  const owners = links.filter(a => clean(a.innerText)).map(a => ({href: a.href, name: clean(a.innerText).slice(0, 120)}));
  const signs = own.filter(e => vis(e) || e.tagName === 'title').flatMap(e => {
    const said = [e.getAttribute('aria-label'), e.getAttribute('title'), e.getAttribute('alt')];
    if (!e.children.length) said.push(e.textContent);
    return said.map(norm).filter(s => s && s.length <= 60);
  });
  const audience = (() => {
    for (const s of signs) {
      const lead = SHARED.find(l => s.startsWith(l));
      const who = lead ? s.slice(lead.length).trim() : s;
      if (ONLY_ME.includes(who) || lead && SOME.includes(who)) return 'private';
      if (OPEN_TO.includes(who)) return 'public';
    }
    return '';
  })();
  return {missing, video: true, text: text.slice(0, 8000), links: links.map(a => a.href).slice(0, 80),
          owners: owners.slice(0, 40), audience};
""")

# Marks this reel's comment box. One that names itself wins; a single nameless one can only be it.
# -> 'box' | 'none' | 'many'
MARK_COMMENT_BOX_JS = _reel(r"""
  const all = column ? boxOf(column) : [];
  const called = all.filter(b => BOXES.some(l =>
    norm(b.getAttribute('aria-label')).includes(l) || norm(b.getAttribute('aria-placeholder')).includes(l)));
  const pick = called[0] || (all.length === 1 ? all[0] : null);
  tag('data-saa-comment', pick);
  return pick ? 'box' : all.length ? 'many' : 'none';
""")

# Marks the "Comment" button of THIS reel: another reel's would open that reel's box. -> true/false
MARK_COMMENT_CONTROL_JS = _reel(r"""
  const head = e => norm(String(e.getAttribute('aria-label') || '').split(',')[0]);       // "Comment, 3 comments"
  const mine = e => { for (let n = e; n; n = n.parentElement) { const v = n.querySelectorAll('video');
    if (v.length) return v.length === 1 && v[0] === video; } return false; };
  const pick = column && [...column.querySelectorAll('[role=button]')].find(e =>
    vis(e) && !off(e) && !inComment(e) && (exact(e, CONTROL) || CONTROL.includes(head(e))) && mine(e));
  tag('data-saa-comment-open', pick);
  return !!pick;
""")

# Marks the button that sends the comment, once it is enabled. -> 'ready' | 'disabled' | 'none'
MARK_COMMENT_SEND_JS = _reel(r"""
  tag('data-saa-comment-send', null);
  const box = document.querySelector('[data-saa-comment]');
  for (let n = box && box.parentElement; n && n !== document.body; n = n.parentElement) {
    const found = buttons(n, SEND);
    if (!found.length) { if (n === column) break; continue; }
    if (found.length !== 1 || off(found[0])) return 'disabled';
    tag('data-saa-comment-send', found[0]);
    return 'ready';
  }
  return 'none';
""")

# The comments under this reel that carry a link: who wrote them and whether Facebook has taken them.
COMMENTS_JS = _reel(r"""
  if (!column) return [];
  const blocks = new Set([...column.querySelectorAll('[role=article]')].filter(e => !e.querySelector('video')));
  for (const a of column.querySelectorAll('a[href*="shopee"]')) {       // a comment not marked as an article
    if (a.closest('[role=article]') || a.closest('[role=textbox]')) continue;
    for (let n = a.parentElement; n && n !== column && !n.querySelector('video'); n = n.parentElement)
      if ([...n.querySelectorAll('a[role=link]')].some(o => o !== a && clean(o.innerText))) { blocks.add(n); break; }
  }
  return [...blocks].filter(vis).slice(0, 80).map(b => {
    const links = [...b.querySelectorAll('a[href]')], who = links.find(a => clean(a.innerText));
    return {author: who ? {href: who.href, name: clean(who.innerText).slice(0, 120)} : null,
            text: (b.innerText || '').slice(0, 1200), links: links.map(a => a.href).slice(0, 20),
            pending: links.some(a => /comment_id=client(:|%3a)/i.test(a.getAttribute('href') || ''))};
  });
""")
