"""What YouTube Studio's upload wizard is really showing — read, never assumed.

The CDP driver used to click Next a fixed three times, take a click for an advance and read a
hidden button as a closed dialog. A customer's channel sat 240 s on "🔘 กดปุ่ม Publish → timeout"
and nothing could say why. Everything here was measured on a real channel on 2026-11-04:

  · #done-button is hidden AND aria-disabled on every step but the last, and open on Visibility,
    so a Publish that never opens means the wizard never got there. The steps differ per channel
    (the four on a plain channel are not the only shape), which is why the walk reads the stepper
  · ``[id^="step-badge-"]`` carries the step's title, aria-selected and state
    (default/visited/completed/error)
  · ``.error-area`` holds Studio's own words for a failed upload ("Processing abandoned The video
    could not be processed. Learn more"); empty, it is only whitespace
  · ``ytcp-video-upload-progress`` carries an ``uploading`` attribute exactly while bytes are going
    up, whatever the page's language. Publish is open before that ends, and leaving then loses the
    video ("Keep this browser tab open until uploading completes")
  · a Short's link is https://youtube.com/shorts/<id> under the upload dialog; the page's URL never
    carries the id. It appears a few seconds in, and stays after Publish

Pure parsing and wording — no I/O, so the driver and its tests share one reading of the page.
[[multi-platform-publish]]
"""
from __future__ import annotations

import re

from .text_cut import cut_at_word

# Next clicks allowed on the way to Visibility. The walk stops as soon as it arrives; this only
# bounds a wizard that never lets go. It counts clicks, not steps, so a lost click costs one.
MAX_WIZARD_CLICKS = 12

# The characters Studio refuses in a title or description. Measured: either one flags the Details
# step in error and shuts Next, in the title and in the description alike.
_STUDIO_REFUSED_RE = re.compile(r"[<>]")
_SPACES_RE = re.compile(r"[ \t]{2,}")
TITLE_MAX = 100
DESCRIPTION_MAX = 5000  # characters, not bytes: 4,900 Thai characters passed, 5,100 did not

_LINK_ID_RE = re.compile(r"(?:/shorts/|youtu\.be/|[?&]v=|/video/)([A-Za-z0-9_-]{6,})")
_PERCENT_RE = re.compile(r"(\d{1,3})\s*%")
_DAILY_LIMIT_RE = re.compile(r"upload limit", re.IGNORECASE)

WIZARD_STATE_JS = r"""
(function(){
  var vis=function(e){ if(!e) return false; var r=e.getBoundingClientRect(); return r.width>0&&r.height>0; };
  var words=function(e){ return e?(e.innerText||e.textContent||'').replace(/\s+/g,' ').trim():''; };
  var button=function(sel){
    var e=document.querySelector(sel); if(!e) return null;
    return {disabled:e.getAttribute('aria-disabled')==='true'||!!e.disabled,
            hidden:e.hasAttribute('hidden')||!vis(e), text:words(e)};
  };
  var steps=[], selected=-1, badges=document.querySelectorAll('[id^="step-badge-"]');
  for(var i=0;i<badges.length;i++){
    steps.push({title:words(badges[i]), state:badges[i].getAttribute('state')||''});
    if(badges[i].getAttribute('aria-selected')==='true') selected=i;
  }
  var radios=document.querySelectorAll('#privacy-radios *[name]'), visibility=false;
  for(var j=0;j<radios.length;j++){ if(vis(radios[j])) visibility=true; }
  var progress=document.querySelector('ytcp-video-upload-progress');
  var link='', anchors=document.querySelectorAll('ytcp-uploads-dialog a[href]');
  for(var k=0;k<anchors.length;k++){
    if(/\/shorts\/|youtu\.be\/|watch\?v=/.test(anchors[k].href||'')){ link=anchors[k].href; break; }
  }
  return JSON.stringify({
    steps:steps, selected:selected, visibility:visibility,
    next:button('#next-button'), done:button('#done-button'),
    error:words(document.querySelector('.error-area')),
    uploading:!!(progress&&progress.hasAttribute('uploading')),
    progress:words(progress), link:link, url:location.href
  });
})()
"""


def video_id_in(link: object) -> str:
    """The video id in a Studio or watch link ('' when it holds none): the Shorts form, youtu.be,
    ?v= and Studio's /video/<id>."""
    match = _LINK_ID_RE.search(str(link or ""))
    return match.group(1) if match else ""


def upload_percent(state: dict) -> int:
    """How far the upload says it is, or -1 when its text carries no number."""
    match = _PERCENT_RE.search(str(state.get("progress") or ""))
    return int(match.group(1)) if match else -1


def step_title(state: dict) -> str:
    """The step the wizard is on, for the log and the row's note."""
    steps = state.get("steps") or []
    index = state.get("selected", -1)
    return str(steps[index].get("title") or "") if 0 <= index < len(steps) else ""


def is_upload_limit(state: dict) -> bool:
    """Studio refused for the day. Another upload now only adds to the count, so the hub stops."""
    return bool(_DAILY_LIMIT_RE.search(str(state.get("error") or "")))


def wizard_problem(state: dict) -> str:
    """Why this wizard cannot be published, in words for the row — '' when it can.

    Studio's own message wins: it is the only thing that says what actually happened, and the
    customer can search it. After that, the step the walk could not leave."""
    error = str(state.get("error") or "")
    if state.get("uploadStuck"):
        return f"อัปโหลดขึ้น YouTube ค้างอยู่ ({state.get('progress') or 'ไม่มีความคืบหน้า'}) — เน็ตอาจหลุด"
    if is_upload_limit(state):
        return f"YouTube แจ้งว่าอัปครบโควตาของวันนี้แล้ว ({error}) — รอครบ 24 ชั่วโมงแล้วกดโพสต์ใหม่"
    if error:
        return f"YouTube แจ้งว่า: {error}"
    if state.get("visibility"):
        return ""
    steps = state.get("steps") or []
    if not steps:
        return "ไม่เห็นขั้นตอนของหน้าอัปโหลด YouTube (หน้าอาจเปลี่ยนหรือถูกหน้าอื่นบัง)"
    index = int(state.get("selected", -1)) + 1
    flagged = [s.get("title") for s in steps if s.get("state") == "error"]
    where = f"ค้างที่ขั้น “{step_title(state)}” ({index}/{len(steps)})"
    if flagged:
        where += f" — YouTube ขึ้นเตือนที่ “{flagged[0]}”"
    return f"ไปไม่ถึงขั้นเลือกการมองเห็น: {where}"


def clean_studio_text(text: object, limit: int) -> str:
    """``text`` as Studio will take it: no < or >, within ``limit`` characters, cut between two
    words (by count the 12-09 title ended "…แสงอ"). A product name like "ขนาด <5 ซม" otherwise
    shuts Next for good, and the hybrid path has no page to say why."""
    cleaned = _SPACES_RE.sub(" ", _STUDIO_REFUSED_RE.sub(" ", str(text or ""))).strip()
    return cut_at_word(cleaned, limit)
