"""The reel composer's own scheduler — the one that appears when acting as a PAGE.

This is the THIRD distinct Facebook scheduler shape met in this codebase, and none of the other
two transfer:

  personal profile      no scheduler at all (measured: the settings screen was scanned for
                        schedule/ตั้งเวลา/later and had zero hits)
  Business Suite        a typed dd/mm/yyyy text input + two spinbuttons, free minutes
  THIS ONE (page)       two role=combobox fields opening a calendar GRID and a 5-MINUTE
                        SLOT LISTBOX

Measured live 2026-08-08 on www.facebook.com/reels/create while switched into a Page:

✅ "Scheduling options" starts on "Publish now"; clicking it reveals the two fields.
✅ DATE — ``input[role=combobox]`` reading e.g. "8 Aug 2026". Clicking it opens a grid with
   ``aria-label="Choose date"``. Each day is a ``div[role=gridcell]`` whose innerText is the
   FULL date followed by the day number — "Monday 10 August 2026 10" — because the cell holds a
   1x1 visually-hidden label next to the visible number. Past days carry
   ``aria-disabled="true"``. There is no aria-label on the cell itself, so the match is on TEXT.
✅ TIME — ``input[role=combobox][aria-haspopup=listbox]``. Its options are ``role=option``
   entries at FIVE MINUTE granularity: 00:00, 00:05, 00:10 …
✅ ORDER MATTERS, and getting it wrong looks like a selector bug: **the time list is scoped to
   the date currently selected.** With the date still on today, only today's slots exist, so a
   morning time is simply absent and the pick silently fails. Measured: 91 options with today
   selected, 289 (a full day) once the date moved to a future day. The date is therefore always
   set first.
⚠️ An arbitrary minute CANNOT be expressed here. A requested time is mapped onto a slot, and
   always UPWARD — a post nudged earlier than the operator asked for cannot be taken back.
✅ THAI MEASURED 2026-08-08 (the account was switched to Thai for exactly this). The labels are
   translated AND SO IS THE CALENDAR, which is the dangerous part — this module BUILDS date
   strings to match the DOM rather than reading them, so a language change breaks it while
   looking like a broken selector:
       cell   "Monday 10 August 2026 10"  →  "วันจันทร์ที่ 10 สิงหาคม 2026 10"
       field  "8 Aug 2026"                →  "8 ส.ค. 2026"
   Note the YEAR: Facebook renders 2026, NOT the Buddhist-era 2569 a Thai UI might be expected
   to use. That was checked rather than assumed — the codebase already carries a buddhist_year()
   helper written for a Thai calendar that, here, does not apply.
   Both languages are generated and either is accepted, so the driver survives the operator
   changing their Facebook language without a code change.

[[facebook-page-composer-is-business-suite]]
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

# ✅ The mode row: "Scheduling options / Publish now".
# ✅ Thai MEASURED: "ตัวเลือกการกำหนดเวลา" / "เผยแพร่เลย" — the guess "ตัวเลือกการตั้งเวลา"
# (ตั้ง, not กำหนด) would never have matched.
SCHEDULING_LABELS = ("scheduling options", "publish now",
                     "ตัวเลือกการกำหนดเวลา", "เผยแพร่เลย")
# ✅ MEASURED 2026-10-17 — the PAGE composer is now a full page (see facebook_cdp_dom's
# reelPageComposer) and has no mode row at all. Its bottom bar reads "Save as draft · Schedule ·
# Post"; "Schedule" opens the SAME panel as before (date + time comboboxes, "Schedule for later")
# under a 500x60 "Scheduling options" dialog strip. Matched WHOLE: once armed the same button
# reads the slot ("19 Oct at 10:00") and the terminal reads "Schedule Post", and a substring
# "schedule" would find that terminal — the one button that publishes.
# ✅ Thai MEASURED the same day: "กำหนดเวลา" — the very word the OLD composer used for its armed
# terminal. No collision: on that composer the mode-row branch above matches first, and its
# terminal only reads "กำหนดเวลา" after arming, by which time this opener has done its job.
SCHEDULE_OPEN_LABELS = ("schedule", "กำหนดเวลา")
# ✅ MEASURED 2026-10-17: the page composer's terminal once a slot is armed. facebook_cdp_dom's
# SCHEDULE_POST_LABELS carries these too (pinned by a test) — they are the button post_js clicks
# for a scheduled reel, and armed_row_js reads the slot off the buttons beside it.
# ✅ Thai MEASURED 2026-10-17: armed, the bar reads "19 ต.ค. เวลา 10:00 น." · "กำหนดเวลาโพสต์".
SCHEDULED_POST_LABELS = ("schedule post", "กำหนดเวลาโพสต์")
# ✅ MEASURED 2026-08-10, and it was MISSING ENTIRELY. Filling the date and time does NOT arm the
# schedule: the panel has its own confirm, "Schedule for later", and until it is pressed the
# composer is still in publish-now mode. The driver used to fill both fields, read them back —
# both correct — and go straight for the Post button, which by then does not exist, so a real
# scheduled page post failed with "ไม่พบปุ่มเผยแพร่". The read-back was true and the conclusion
# was wrong: reading your own input back proves you typed it, not that the site accepted it.
#
# Pressing it changes TWO things, both used here:
#   · the mode row becomes "Scheduling options Today at 15:55" — Facebook stating the slot back
#     in its own words, which is a far better confirmation than re-reading our own fields
#   · the terminal button changes from "Post" to "Schedule"
# ✅ Thai MEASURED 2026-08-10 (account switched to ภาษาไทย and back to English (UK), which is
# what it was): "กำหนดเวลาเริ่มเป็นภายหลัง". Not a translation anyone would have guessed — and the
# panel renders TWO of it, one disabled, which is why confirm_schedule_js only takes an enabled
# one. The armed mode row reads "ตัวเลือกการกำหนดเวลา วันนี้ เวลา 17:45 น." — the prefix already
# matched and the time is still a plain "17:45" inside it, so the read-back works unchanged.
CONFIRM_SCHEDULE_LABELS = ("schedule for later", "กำหนดเวลาเริ่มเป็นภายหลัง")
# ✅ MEASURED 2026-12-10 on Fff (English UK UI), after a real Page schedule stopped at the confirm:
# the panel was rebuilt. "Schedule for later" is no longer a button but a RADIO — a "When to
# publish" radiogroup of input[type=radio] valued PUBLISH_NOW / SCHEDULE_FOR_LATER, the latter
# already checked when the panel is opened from the bar's "Schedule" — and the panel's confirm is
# a role=button "Done" (aria-label "Done"). Pressing Done arms the slot exactly as the old confirm
# did: the panel closes, the bar reads "Today at 15:35" · "Schedule Post" (what armed_row_js
# reads), nothing is published. The radio's VALUE is language-free; "Done" is not.
# ✅ Thai MEASURED the same day (the account switched to ภาษาไทย and back to English (UK)): Done is
# "เสร็จสิ้น" (aria-label too); the radios read "เผยแพร่ทันที" / "กำหนดเวลาเป็นภายหลัง" — not the old
# panel's "กำหนดเวลาเริ่มเป็นภายหลัง" — and the bar's opener is still "กำหนดเวลา".
SCHEDULE_LATER_RADIO = 'input[type="radio"][value="SCHEDULE_FOR_LATER"]'
PANEL_DONE_LABELS = ("done", "เสร็จสิ้น")
# ✅ The calendar container.
DATE_GRID_LABELS = ("choose date", "เลือกวันที่")   # ⚠️ Thai grid aria-label not read directly

DATE_FIELD_SEL = 'input[role="combobox"]'
TIME_FIELD_SEL = 'input[role="combobox"][aria-haspopup="listbox"]'

# ✅ MEASURED: the slot list steps by five minutes.
SLOT_MINUTES = 5

_EN_MONTHS = ("January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November", "December")
_EN_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# Thai, as Facebook renders them (measured). The weekday is glued into "วัน…ที่": a cell reads
# "วันจันทร์ที่ 10 สิงหาคม 2026", not "วันจันทร์ ที่ 10 …".
_TH_MONTHS = ("มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
              "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม")
_TH_MONTHS_SHORT = ("ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
                    "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.")
_TH_DAYS = ("จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์")


def day_cell_text(when: datetime) -> tuple[str, ...]:
    """Every form a day cell may carry, e.g. ``Monday 10 August 2026`` / ``วันจันทร์ที่ 10 สิงหาคม 2026``.

    Built rather than parsed because the cell has no aria-label — the visible number alone is
    ambiguous (three different months' "3" can be on screen at once). Returns ALL languages so
    the driver keeps working when the account's Facebook language changes."""
    return (
        f"{_EN_DAYS[when.weekday()]} {when.day} {_EN_MONTHS[when.month - 1]} {when.year}",
        f"วัน{_TH_DAYS[when.weekday()]}ที่ {when.day} {_TH_MONTHS[when.month - 1]} {when.year}",
    )


def date_readback(when: datetime) -> tuple[str, ...]:
    """Every form the date field may show once a day is picked: ``10 Aug 2026`` / ``10 ส.ค. 2026``."""
    return (
        f"{when.day} {_EN_MONTHS[when.month - 1][:3]} {when.year}",
        f"{when.day} {_TH_MONTHS_SHORT[when.month - 1]} {when.year}",
    )


def slot_for(when: datetime) -> datetime:
    """Round UP to the next selectable slot.

    Upward only: the list cannot express the exact minute, and rounding down would publish
    before the operator asked for."""
    when = when.replace(second=0, microsecond=0)
    remainder = when.minute % SLOT_MINUTES
    return when if not remainder else when + timedelta(minutes=SLOT_MINUTES - remainder)


def slot_text(when: datetime) -> str:
    """The option label for a slot, e.g. ``09:45``."""
    return f"{when.hour:02d}:{when.minute:02d}"


def _labels(values: tuple[str, ...]) -> str:
    # ensure_ascii=False so Thai lands in the generated JS as Thai. Escape sequences are
    # valid JS and behave identically, but they make a capture or a log unreadable.
    return json.dumps([v.lower() for v in values], ensure_ascii=False)


_PRELUDE = r"""
var vis=function(el){
  if(!el) return false;
  var r=el.getBoundingClientRect();
  return r.width>0 && r.height>0;
};
var norm=function(s){ return String(s||'').replace(/\s+/g,' ').trim(); };
// ✅ MEASURED 2026-10-17: on the PAGE composer (a full page now, not a dialog) Facebook's own
// "Search Facebook" box is on screen, and it is an input[role=combobox] too — first in the DOM.
// Taken as the date field it was clicked instead of the calendar, so the day pick found no grid.
// It lives in the site banner; the scheduler's fields never do.
var siteChrome=function(el){ return !!(el.closest && el.closest('[role="banner"]')); };
"""


# ---- opening the scheduler -------------------------------------------------------------------
_OPEN_JS = r"""
(function(){
  __PRELUDE__
  var LABELS=__LABELS__, WHOLE=__WHOLE__;
  var els=document.querySelectorAll('[role="button"]');
  for(var i=0;i<els.length;i++){
    var el=els[i];
    if(!vis(el)) continue;
    var t=((el.getAttribute('aria-label')||'')+' '+(el.innerText||'')).toLowerCase();
    for(var j=0;j<LABELS.length;j++){
      if(t.indexOf(LABELS[j])>=0){ el.click(); return JSON.stringify({opened:norm(el.innerText)}); }
    }
  }
  // The page composer's bottom-bar "Schedule" (see SCHEDULE_OPEN_LABELS) — whole label only, and
  // only inside a form: that page composer IS a form (its bar included, measured), so nothing
  // elsewhere on the page that happens to read "Schedule" can be clicked.
  for(var k=0;k<els.length;k++){
    var b=els[k];
    if(!vis(b) || siteChrome(b) || !b.closest('form') || b.getAttribute('aria-disabled')==='true') continue;
    var a=norm(b.getAttribute('aria-label')).toLowerCase(), x=norm(b.innerText).toLowerCase();
    for(var w=0;w<WHOLE.length;w++){
      if(a===WHOLE[w] || x===WHOLE[w]){ b.click(); return JSON.stringify({opened:norm(b.innerText)}); }
    }
  }
  return JSON.stringify(null);
})()
"""


def open_scheduling_js() -> str:
    """JS that reveals the date/time fields. ``{opened}`` or ``null``."""
    return (
        _OPEN_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__LABELS__", _labels(SCHEDULING_LABELS))
        .replace("__WHOLE__", _labels(SCHEDULE_OPEN_LABELS))
    )


# ---- the two fields --------------------------------------------------------------------------
_FIELDS_JS = r"""
(function(){
  __PRELUDE__
  var out=[];
  document.querySelectorAll(__SEL__).forEach(function(el){
    if(!vis(el) || siteChrome(el)) return;
    var r=el.getBoundingClientRect();
    out.push({value:el.value||'', popup:el.getAttribute('aria-haspopup')||'',
              x:r.left+r.width/2, y:r.top+r.height/2});
  });
  return JSON.stringify(out);
})()
"""


def fields_js() -> str:
    """JS listing the scheduler's comboboxes in DOM order: [date, time]."""
    return _FIELDS_JS.replace("__PRELUDE__", _PRELUDE).replace("__SEL__", json.dumps(DATE_FIELD_SEL))


_STATE_JS = r"""
(function(){
  __PRELUDE__
  var out={date:'', time:'', fields:0};
  var els=document.querySelectorAll(__SEL__);
  var seen=[];
  for(var i=0;i<els.length;i++){ if(vis(els[i]) && !siteChrome(els[i])) seen.push(els[i]); }
  out.fields=seen.length;
  if(seen.length>0) out.date=seen[0].value||'';
  if(seen.length>1) out.time=seen[1].value||'';
  return JSON.stringify(out);
})()
"""


def state_js() -> str:
    """JS resolving to ``{date, time, fields}`` — the scheduler's committed values."""
    return _STATE_JS.replace("__PRELUDE__", _PRELUDE).replace("__SEL__", json.dumps(DATE_FIELD_SEL))


_CONFIRM_JS = r"""
(function(){
  __PRELUDE__
  var LABELS=__LABELS__, DONE=__DONE__, RADIO=__RADIO__;
  var live=function(el){ return vis(el) && el.getAttribute('aria-disabled')!=='true'; };
  var named=function(el, list){
    var a=norm(el.getAttribute('aria-label')).toLowerCase(), t=norm(el.innerText).toLowerCase();
    for(var j=0;j<list.length;j++){ if(a===list[j]||t===list[j]) return list[j]; }
    return '';
  };
  // The panel up to 2026-11: its own "Schedule for later" BUTTON. EXACT, and enabled-only — it
  // rendered several controls carrying this same text (measured: two "Schedule for later" and two
  // "Publish now", one of each disabled), so a loose match can pick a dead one and report success
  // over a schedule that was never armed.
  var els=document.querySelectorAll('[role="button"]');
  for(var i=0;i<els.length;i++){
    if(!live(els[i])) continue;
    var hit=named(els[i], LABELS);
    if(hit){ els[i].click(); return JSON.stringify({clicked:hit}); }
  }
  // The panel since 2026-12: "Schedule for later" is a radio and "Done" confirms. "Done" is a word
  // any dialog may use, so only the one INSIDE the panel counts: the panel is the smallest box
  // around the radio that also holds both scheduler fields (measured: radio → "When to publish"
  // radiogroup → the box with Done and the date/time fields), and it never holds the composer's
  // file input — a box that does is the whole composer, where any Done could be.
  var radio=document.querySelector(RADIO);
  if(!radio) return JSON.stringify(null);
  if(!radio.checked) radio.click();
  if(!radio.checked) return JSON.stringify(null);
  var fields=function(box){
    var n=0;
    box.querySelectorAll('input[role="combobox"]').forEach(function(f){ if(vis(f) && !siteChrome(f)) n++; });
    return n;
  };
  var panel=radio.parentElement;
  while(panel && fields(panel)<2) panel=panel.parentElement;
  if(!panel || panel.querySelector('input[type="file"]')) return JSON.stringify(null);
  var bs=panel.querySelectorAll('[role="button"]');
  for(var k=0;k<bs.length;k++){
    if(!live(bs[k])) continue;
    var d=named(bs[k], DONE);
    if(d){ bs[k].click(); return JSON.stringify({clicked:d}); }
  }
  return JSON.stringify(null);
})()
"""


def confirm_schedule_js() -> str:
    """JS clicking the scheduling panel's own confirm. ``{clicked}`` or ``null``.

    Either panel: the old one's "Schedule for later" button, or the December 2026 one's "Done"
    (inside the panel only) once its "Schedule for later" radio is checked."""
    return (
        _CONFIRM_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__LABELS__", _labels(CONFIRM_SCHEDULE_LABELS))
        .replace("__DONE__", _labels(PANEL_DONE_LABELS))
        .replace("__RADIO__", json.dumps(SCHEDULE_LATER_RADIO))
    )


_ARMED_JS = r"""
(function(){
  __PRELUDE__
  // The mode row after confirming: "Scheduling options Today at 15:55". Facebook restating the
  // slot in its own words — evidence, unlike re-reading the fields we typed.
  var MODE=__MODE__, TERM=__TERM__;
  var els=document.querySelectorAll('[role="button"]');
  for(var i=0;i<els.length;i++){
    if(!vis(els[i])) continue;
    var t=((els[i].getAttribute('aria-label')||'')+' '+(els[i].innerText||''))
            .replace(/\s+/g,' ').trim().toLowerCase();
    for(var j=0;j<MODE.length;j++){
      if(t.indexOf(MODE[j])>=0) return JSON.stringify({row:t.slice(0,80)});
    }
  }
  // The PAGE composer has no mode row (see SCHEDULED_POST_LABELS): armed, its bar reads
  // "19 Oct at 10:00 · Schedule Post" — the button that opened the panel now states the slot.
  // So: find the armed terminal, and read every OTHER button on its row. No terminal = not armed.
  var term=null;
  for(var k=0;k<els.length && !term;k++){
    var e=els[k];
    if(!vis(e) || e.getAttribute('aria-disabled')==='true') continue;
    var a=norm(e.getAttribute('aria-label')).toLowerCase(), x=norm(e.innerText).toLowerCase();
    for(var m=0;m<TERM.length;m++){ if(a===TERM[m] || x===TERM[m]){ term=e; break; } }
  }
  if(!term) return JSON.stringify(null);
  var tr=term.getBoundingClientRect(), mid=tr.top+tr.height/2, parts=[];
  for(var n=0;n<els.length;n++){
    var o=els[n];
    if(o===term || !vis(o) || o.contains(term) || term.contains(o)) continue;
    var r=o.getBoundingClientRect();
    if(Math.abs((r.top+r.height/2)-mid) > tr.height/2) continue;
    var s=norm(o.innerText);
    if(s) parts.push(s);
  }
  return parts.length ? JSON.stringify({row:parts.join(' · ').toLowerCase().slice(0,80)})
                      : JSON.stringify(null);
})()
"""


def armed_row_js() -> str:
    """JS reading the armed slot back in Facebook's own words: the mode row
    (``scheduling options today at 15:55``) or, on the page composer, the bar beside the armed
    terminal (``19 oct at 10:00``). ``{row}`` or ``null``."""
    return (
        _ARMED_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__MODE__", _labels(("scheduling options", "ตัวเลือกการกำหนดเวลา")))
        .replace("__TERM__", _labels(SCHEDULED_POST_LABELS))
    )


# ---- picking a day ---------------------------------------------------------------------------
_PICK_DAY_JS = r"""
(function(){
  __PRELUDE__
  var WANTS=__WANT__, GRIDS=__GRIDS__;
  var grid=null;
  document.querySelectorAll('[role="grid"],[role="application"],[role="dialog"]').forEach(function(el){
    if(!vis(el)) return;
    var a=(el.getAttribute('aria-label')||'').toLowerCase();
    for(var i=0;i<GRIDS.length;i++){ if(a.indexOf(GRIDS[i])>=0) grid=el; }
  });
  if(!grid) return JSON.stringify({ok:false, why:'no-grid'});
  // The cell text is "<Weekday> <D> <Month> <YYYY> <D>" — the full date lives in a 1x1 hidden
  // label beside the visible number. Match the CELL, not the hidden label: clicking a 1x1
  // element works but is a coin flip if the layout shifts by a pixel.
  var cells=grid.querySelectorAll('[role="gridcell"]');
  for(var k=0;k<cells.length;k++){
    var c=cells[k];
    if(!vis(c)) continue;
    var ct=norm(c.innerText).toLowerCase(), ok=false;
    for(var w=0;w<WANTS.length;w++){ if(ct.indexOf(WANTS[w])===0){ ok=true; break; } }
    if(!ok) continue;
    if(c.getAttribute('aria-disabled')==='true')
      return JSON.stringify({ok:false, why:'disabled', text:norm(c.innerText).slice(0,40)});
    c.click();
    return JSON.stringify({ok:true, text:norm(c.innerText).slice(0,40)});
  }
  return JSON.stringify({ok:false, why:'not-in-view',
                         head:norm(grid.innerText).slice(0,120)});
})()
"""


def pick_day_js(cell_texts: tuple[str, ...]) -> str:
    """JS clicking the day whose cell text starts with ANY of ``cell_texts`` (one per language).

    Resolves ``{ok, why?, text?}``. ``why='disabled'`` means Facebook will not accept that day
    (it is in the past); ``why='not-in-view'`` means the month on screen does not contain it."""
    return (
        _PICK_DAY_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__WANT__", json.dumps([t.lower() for t in cell_texts], ensure_ascii=False))
        .replace("__GRIDS__", _labels(DATE_GRID_LABELS))
    )


# ---- picking a time slot ---------------------------------------------------------------------
_SLOTS_JS = r"""
(function(){
  __PRELUDE__
  var out=[];
  document.querySelectorAll('[role="option"]').forEach(function(el){
    if(vis(el)) out.push(norm(el.innerText));
  });
  return JSON.stringify(out);
})()
"""


def slots_js() -> str:
    """JS listing the offered time slots — scoped to the SELECTED DATE, so set the date first."""
    return _SLOTS_JS.replace("__PRELUDE__", _PRELUDE)


_PICK_SLOT_JS = r"""
(function(){
  __PRELUDE__
  var WANT=__WANT__;
  var els=document.querySelectorAll('[role="option"]');
  for(var i=0;i<els.length;i++){
    if(!vis(els[i])) continue;
    if(norm(els[i].innerText)===WANT){ els[i].click(); return JSON.stringify({ok:true}); }
  }
  var offered=[];
  for(var k=0;k<els.length && offered.length<4;k++){
    if(vis(els[k])) offered.push(norm(els[k].innerText));
  }
  return JSON.stringify({ok:false, count:els.length, first:offered});
})()
"""


def pick_slot_js(text: str) -> str:
    """JS clicking the slot whose label is exactly ``text``. ``{ok}`` or ``{ok:false, count, first}``."""
    return _PICK_SLOT_JS.replace("__PRELUDE__", _PRELUDE).replace("__WANT__", json.dumps(text))
