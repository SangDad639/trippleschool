"""TikTok Studio native-schedule driver.

The big ``_SCHEDULE_JS`` IIFE below is the LIVE-VERIFIED schedule driver PORTED VERBATIM from the
main branch's ``cdp_publish.py`` (verified against TikTok Studio 2026-06-18): tick the Schedule
radio, accept the one-time "Allow scheduled posting" consent modal, set the DATE via the calendar
(month arrows + ``span.day``) then the TIME via the wheel time-picker (WheelEvent nudging — handles
both 12h + 24h locales). It stops once both read back as asked: pressing the (relabelled "Schedule")
finalize button and judging the result is the post flow's job, the same as for a public post, and
TikTok's own answer decides (tiktok_post_flow). Kept in its own module so the ~290-line IIFE doesn't
bloat ``cdp_publish.py``.
[[drama-schedule-post-existing-clip]] [[tiktok-schedule-time-12h-24h]] [[tiktok-schedule-allow-consent]]
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta


# Accept the ISO-ish "YYYY-MM-DDTHH:MM" the hub emits (datetime.strftime("%Y-%m-%dT%H:%M")).
_SCHEDULE_AT_FORMATS = ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S")


def split_schedule_at(value: str) -> tuple[str, str]:
    """Split "YYYY-MM-DDTHH:MM" into the ("YYYY-MM-DD", "HH:MM") pair the TikTok pickers want, with
    the minute rounded UP to the next multiple of 5 (TikTok's time picker only offers 5-min steps,
    and ceil keeps the slot >= the requested time). ("", "") when it doesn't parse."""
    text = (value or "").strip()
    dt: datetime | None = None
    for fmt in _SCHEDULE_AT_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            break
        except ValueError:
            continue
    if dt is None:
        return "", ""
    remainder = dt.minute % 5
    if remainder:
        dt = dt + timedelta(minutes=5 - remainder)
    return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")


_SCHEDULE_JS = r"""
(function(){
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var DATE = __DATE__, TIME = __TIME__;          // DATE "YYYY-MM-DD", TIME "HH:MM"
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var click = function(el){ el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window})); };
  // Realistic tap: a bare synthetic 'click' scrolls the time-picker option into view but does
  // NOT select it (TikTok's wheel picker listens on pointer/mouse-down, unlike the calendar's
  // span.day which selects on click). Fire the full sequence so the selection actually commits.
  var tap = function(el){
    if(!el) return;
    var r = el.getBoundingClientRect();
    var o = {bubbles:true, cancelable:true, view:window, clientX:r.left+r.width/2, clientY:r.top+r.height/2, button:0, pointerId:1, pointerType:'mouse', isPrimary:true};
    ['pointerover','pointerenter','pointerdown','mousedown','pointerup','mouseup','click'].forEach(function(type){
      try{ el.dispatchEvent(new PointerEvent(type, o)); }
      catch(e){ el.dispatchEvent(new MouseEvent(type.replace('pointer','mouse'), o)); }
    });
  };
  var MONTHS = {january:1,february:2,march:3,april:4,may:5,june:6,july:7,august:8,september:9,october:10,november:11,december:12,jan:1,feb:2,mar:3,apr:4,jun:6,jul:7,aug:8,sep:9,sept:9,oct:10,nov:11,dec:12,
    // Thai month names (full + the ม.ค. style abbreviations) for a Thai-UI calendar header
    'มกราคม':1,'กุมภาพันธ์':2,'มีนาคม':3,'เมษายน':4,'พฤษภาคม':5,'มิถุนายน':6,'กรกฎาคม':7,'สิงหาคม':8,'กันยายน':9,'ตุลาคม':10,'พฤศจิกายน':11,'ธันวาคม':12,
    'ม.ค.':1,'ก.พ.':2,'มี.ค.':3,'เม.ย.':4,'พ.ค.':5,'มิ.ย.':6,'ก.ค.':7,'ส.ค.':8,'ก.ย.':9,'ต.ค.':10,'พ.ย.':11,'ธ.ค.':12};
  var pad = function(n){ return ('0'+n).slice(-2); };
  // ── time picker (`.tiktok-timepicker`) ──────────────────────────────────────
  // TikTok's time picker is LOCALE-dependent: some accounts show 24-hour columns
  // (hour 00-23, minute 00-55), others 12-hour (hour 1-12, minute 00-55 + an AM/PM
  // column — the content list then shows e.g. "5:45 PM"). Classify columns by content
  // and match by NUMERIC value (so 9/09/19 all match). The old exact-"19" string match
  // silently failed on a 12-hour picker → TikTok kept its default time. [[publish-mode-selector]]
  var optText = function(it){ var t=it.querySelector('.tiktok-timepicker-option-text'); return ((t?t.textContent:it.textContent)||'').trim(); };
  var timeCols = function(){
    var items = [].slice.call(document.querySelectorAll('.tiktok-timepicker-option-item')).filter(isVisible);
    var groups = {};
    items.forEach(function(it){ var k = Math.round(it.getBoundingClientRect().left/8)*8; (groups[k]=groups[k]||[]).push(it); });
    return Object.keys(groups).map(Number).sort(function(a,b){return a-b;}).map(function(k){return groups[k];}); // left→right cols
  };
  var isAmPmText = function(t){ return /^(a\.?m\.?|p\.?m\.?)$/i.test((t||'').replace(/\s/g,'')) || /เที่ยง|บ่าย|เย็น|เช้า/.test(t||''); };
  // classify the visible columns → {hour, minute, ampm} (any may be undefined)
  var classifyCols = function(){
    var info = timeCols().map(function(col){
      var texts = col.map(optText);
      var nums = texts.map(function(t){ return parseInt(t,10); });
      var allNum = nums.length>0 && nums.every(function(n){ return !isNaN(n); });
      return { col: col, texts: texts, allNum: allNum,
        allMult5: allNum && nums.every(function(n){ return n%5===0; }),   // minute col = 00,05,…,55
        isAmPm: texts.some(isAmPmText) };
    });
    var ampm=null, minute=null, hour=null;
    info.forEach(function(c){
      if(c.isAmPm){ if(!ampm) ampm=c; }
      else if(c.allNum && c.allMult5){ if(!minute) minute=c; }
      else if(c.allNum){ if(!hour) hour=c; }            // 0-23 or 1-12 (has non-mult-of-5)
    });
    if(!hour && info[0] && !info[0].isAmPm) hour=info[0];                       // fallback by position
    if(!minute){ for(var i=0;i<info.length;i++){ if(info[i]!==hour && !info[i].isAmPm){ minute=info[i]; break; } } }
    return { info: info, hour: hour, minute: minute, ampm: ampm };
  };
  var pickNum = function(col, n){
    if(!col) return false;
    for(var i=0;i<col.length;i++){ if(parseInt(optText(col[i]),10)===n){ col[i].scrollIntoView({block:'center'}); tap(col[i]); return true; } }
    return false;
  };
  var pickAmPm = function(col, want){ // want 'AM' | 'PM'
    if(!col) return false;
    for(var i=0;i<col.length;i++){
      var raw=optText(col[i]), t=raw.replace(/[\s.]/g,'').toUpperCase();
      var isPm = t==='PM' || /หลัง|บ่าย|เย็น/.test(raw), isAm = t==='AM' || /ก่อน|เช้า/.test(raw);
      if((want==='PM'&&isPm)||(want==='AM'&&isAm)){ col[i].scrollIntoView({block:'center'}); tap(col[i]); return true; }
    }
    return false;
  };
  // ── calendar (`.calendar-wrapper`) ──────────────────────────────────────────
  // The 2026-10 redesign's picker (`button.DatePicker__day` cells, no .calendar-wrapper) had no
  // header or arrows the old selectors could see, so it could only ever set a day of the month it
  // OPENED on: a customer's schedule for 1 Nov, set on 29 Oct, failed with headerReached=false
  // (2026-10-29). Found by shape instead: the smallest box holding the day cells AND a leaf whose
  // text reads as "<month> <year>". Unverified live — gotoMonth still only clicks once the header
  // parses, and the date read-back still decides. [[tiktok-schedule-ui-2026-10]]
  var newPickerRoot = function(){
    var cell = [].slice.call(document.querySelectorAll('[class*="DatePicker__day"]')).filter(isVisible)[0];
    for(var p = cell ? cell.parentElement : null, n=0; p && p!==document.body && n<8; p=p.parentElement, n++){
      if(newPickerHeaderEl(p)) return p;
    }
    return null;
  };
  var newPickerHeaderEl = function(root){
    var xs = root.querySelectorAll('*');
    for(var i=0;i<xs.length;i++){
      if(xs[i].children.length || !isVisible(xs[i])) continue;
      var t=(xs[i].textContent||'').trim();
      // "29 Oct 2026" is the date FIELD (the chosen day), not the month on show.
      if(t.length<=24 && parseHeader(t) && !parseDateText(t)) return xs[i];
    }
    return null;
  };
  var calHeader = function(){
    var w=document.querySelector('.calendar-wrapper');
    if(w) return (w.textContent||'').trim().split('\n')[0]||'';
    var r=newPickerRoot(), h=r ? newPickerHeaderEl(r) : null;
    return h ? (h.textContent||'').trim() : '';
  };
  // Header "June / 2026" (EN) or "มิถุนายน / 2026" (TH). LIVE-VERIFIED 2026-06-18: TikTok's
  // Thai calendar header uses the GREGORIAN year (e.g. "มิถุนายน / 2026"), NOT Buddhist 2569,
  // so the y>=2500 branch below is defensive/dead in practice. Match Thai chars too, allow an
  // optional slash, and still convert a Buddhist year (>=2500) back to Gregorian just in case.
  var parseHeader = function(h){
    var m=h.match(/([A-Za-z฀-๿.]+)\s*\/?\s*(\d{4})/);
    if(!m) return null;
    var y=+m[2]; if(y>=2500) y-=543;
    var mon = MONTHS[m[1].toLowerCase()] || MONTHS[m[1]] || 0;
    // An unrecognised month name used to come back as mon:0, which every comparison below reads as
    // "earlier than the target" — so the nav loop clicked "next" 18 times and the day-click landed
    // in whatever month it stopped on. Unknown means unknown: refuse to navigate rather than guess.
    if(!mon){ return null; }
    return {mon: mon, year:y};
  };
  // [prev, next]. On the redesign: the picker's controls that are not day cells and carry no words
  // (an icon) or only an arrow glyph, left→right — exactly two, or none: a third would mean we do
  // not know which is which, and a wrong click is a wrong month.
  var calArrows = function(){
    var old=[].slice.call(document.querySelectorAll('.calendar-wrapper .arrow')).filter(isVisible);
    if(old.length) return old;
    var r=newPickerRoot(); if(!r) return [];
    var bs=[].slice.call(r.querySelectorAll('button,[role="button"]')).filter(function(b){
      if(!isVisible(b) || /DatePicker__day/.test(b.className||'')) return false;
      var t=(b.textContent||'').replace(/\s+/g,'');
      return !t || /^[<>‹›«»←→〈〉❮❯]+$/.test(t);
    });
    bs = bs.filter(function(b){ return !bs.some(function(o){ return o!==b && b.contains(o); }); });
    if(bs.length!==2) return [];
    return bs.sort(function(a,b){ return a.getBoundingClientRect().left-b.getBoundingClientRect().left; });
  };
  // A padded month grid shows the SAME day-number TWICE: the target month's own cell, and the
  // greyed neighbour-month cell filling the first/last row. August 2026 opens on a Saturday, so
  // its grid literally starts with July 26,27,28,29,30,31 — which is why scheduling 26-30 broke
  // while every other day worked. TikTok gives those pad cells no machine-readable marker we can
  // count on, so isDisabledDay is a PREFERENCE for ordering, NEVER a filter: discarding a cell we
  // merely *believe* is dead is exactly how the day-click silently missed.
  // [[tiktok-schedule-adjacent-month-day-twin]] [[tiktok-schedule-date-not-verified-lands-today]]
  var isDisabledDay = function(el){
    if(/disabled|gray|grey|other|outside|not-current|inactive/i.test(el.className||'')) return true;
    if(el.getAttribute('aria-disabled')==='true' || el.hasAttribute('disabled')) return true;
    try{ if(getComputedStyle(el).pointerEvents==='none') return true; }catch(e){}
    return false;
  };
  // Every cell showing day-number `d`, BEST-FIRST. A high number's twin is the PREVIOUS month's
  // tail, which renders BEFORE the real cell → walk the grid backwards. A low number's twin is the
  // NEXT month's head, which renders AFTER it → walk forwards. The split is safe at 15: a leading
  // pad run can only ever be 23..31, a trailing one only 1..14, so one grid never holds both twins
  // of the same number. Enabled-looking cells sort first; nothing is dropped — the caller clicks
  // them in order and VERIFIES the read-back.
  var genericDayCells = function(){
    var xs = document.querySelectorAll('[role="gridcell"],[role="grid"] button,td,[class*="day" i],[class*="date-cell" i]');
    return [].slice.call(xs).filter(function(el){
      return el.children.length<=1 && /^\d{1,2}$/.test((el.textContent||'').trim()) && !el.closest('.tiktok-timepicker');
    });
  };
  var dayCandidates = function(d){
    var want = String(d), all = [];
    var days = document.querySelectorAll('.calendar-wrapper span.day');
    // The 2026-10 schedule redesign (date shown as a "22 Oct 2026" dropdown) may not render the old
    // .calendar-wrapper — fall back to any leaf day cell of an open picker. Unverified live; the
    // read-back gate below still decides whether a click counted. [[tiktok-schedule-ui-2026-10]]
    if(!days.length){ days = genericDayCells(); }
    for(var i=0;i<days.length;i++){
      if((days[i].textContent||'').trim()===want && isVisible(days[i])) all.push(days[i]);
    }
    if(d>=15) all.reverse();
    var open=[], shut=[];
    for(var j=0;j<all.length;j++){ (isDisabledDay(all[j]) ? shut : open).push(all[j]); }
    return open.concat(shut);
  };
  // Read the schedule time input back as minutes-since-midnight (-1 if none) — handles
  // 24h "21:30" and 12h "9:30 PM". Used to VERIFY the picker actually took before we commit.
  // A dropdown's text carries its icon and caret ("📅 22 Oct 2026 ▾") — keep only what lies
  // between the first and last letter/digit (Thai included).
  var trimGlyphs = function(v){
    return (v||'').replace(/\s+/g,' ').replace(/^[^0-9A-Za-z฀-๿]+|[^0-9A-Za-z.฀-๿]+$/g,'').trim();
  };
  var TIME_RE = /^(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?$/i;
  var timeMinutesOf = function(v){
    var m = trimGlyphs(v).match(TIME_RE);
    if(!m) return -1;
    var h=+m[1], mi=+m[2], ap=(m[3]||'').toLowerCase().replace(/[\s.]/g,'');
    if(ap==='pm' && h<12) h+=12; if(ap==='am' && h===12) h=0; return h*60+mi;
  };
  // The control that shows the schedule time: the old <input>, else (2026-10 redesign: a "22:25"
  // dropdown) the smallest visible control whose own text is a time. [[tiktok-schedule-ui-2026-10]]
  var findTimeField = function(){
    var inputs = [].slice.call(document.querySelectorAll('input')).filter(isVisible);
    for(var i=0;i<inputs.length;i++){
      if(timeMinutesOf(inputs[i].value)>=0) return {el:inputs[i], box:inputs[i].closest('[class*="TUXTextInput" i]')||inputs[i], text:inputs[i].value};
    }
    // Only on the date field's row (they sit side by side), so the preview player's "0:16" can
    // never pass for the schedule time.
    var df=findDateField(); if(!df) return null;
    var dr=df.box.getBoundingClientRect(), dcy=dr.top+dr.height/2;
    var best=null, bestArea=Infinity;
    var cs=document.querySelectorAll('button,[role="button"],[role="combobox"],[aria-haspopup],[class*="select" i],[class*="picker" i],[class*="dropdown" i]');
    for(var j=0;j<cs.length;j++){
      if(cs[j].closest('.tiktok-timepicker-time-scroll-container')) continue;  // a wheel option, not the field
      var cr=cs[j].getBoundingClientRect(); if(Math.abs(cr.top+cr.height/2-dcy)>40) continue;
      var t=(cs[j].innerText||cs[j].textContent||'').trim();
      if(!t || t.length>12 || !isVisible(cs[j]) || timeMinutesOf(t)<0) continue;
      var r=cs[j].getBoundingClientRect(), a=r.width*r.height;
      if(a<bestArea){ best={el:cs[j], box:cs[j], text:t}; bestArea=a; }
    }
    return best;
  };
  var readTimeMinutes = function(){ var f=findTimeField(); return f ? timeMinutesOf(f.text) : -1; };
  // The 2026-10-24 redesign's time popup (opened from a `span.Picker__value` "20:50") is two plain
  // number columns — hours, then minutes in 5s — with none of the `.tiktok-timepicker-*` classes.
  // Read it by shape instead: the innermost visible number cells (0-59) beside the time field,
  // grouped left→right by x. Returns [{cells, nums}] per column. [[tiktok-schedule-ui-2026-10]]
  var genericTimeCols = function(field){
    if(!field) return [];
    var fr = field.box.getBoundingClientRect();
    var cands = [].slice.call(document.querySelectorAll('li,div,span,button,p,[role="option"]')).filter(function(el){
      if(el.children.length>1 || field.box.contains(el) || el.closest('.calendar-wrapper')) return false;
      var t=(el.textContent||'').trim();
      if(!/^\d{1,2}$/.test(t) || +t>59 || !isVisible(el)) return false;
      var r=el.getBoundingClientRect(), cx=r.left+r.width/2, cy=r.top+r.height/2;
      return cx>=fr.left-60 && cx<=fr.right+300 && Math.abs(cy-(fr.top+fr.height/2))<=520;
    });
    cands = cands.filter(function(el){ return !cands.some(function(o){ return o!==el && el.contains(o); }); });
    var groups = {};
    cands.forEach(function(el){ var r=el.getBoundingClientRect(); var k=Math.round((r.left+r.width/2)/24)*24; (groups[k]=groups[k]||[]).push(el); });
    return Object.keys(groups).map(Number).sort(function(a,b){return a-b;}).map(function(k){
      return { cells: groups[k], nums: groups[k].map(function(el){ return +(el.textContent||'').trim(); }) };
    }).filter(function(c){ return c.cells.length>=3; });
  };
  var scrollParentOf = function(el){
    for(var p=el.parentElement; p && p!==document.body; p=p.parentElement){
      if(p.scrollHeight>p.clientHeight+4) return p;
    }
    return null;
  };
  // A 2026-10 picker popup still up: a visible dialog/listbox of picker cells (the time popup's
  // role=option "00".."55", the calendar's DatePicker__day). [[tiktok-schedule-new-ui-ab-flag]]
  var pickerPopupOpen = function(){
    var ds = document.querySelectorAll('[role="dialog"],[role="listbox"]');
    for(var i=0;i<ds.length;i++){
      if(isVisible(ds[i]) && ds[i].querySelector('[role="option"],[class*="DatePicker__day"],[class*="TimePicker__"]')) return true;
    }
    return false;
  };
  // TikTok shows a one-time "Allow your video to be saved for scheduled posting?" consent
  // modal when Schedule is first ticked; the date/time pickers stay blocked behind it until
  // it's accepted. clickScheduleAllow() dismisses it — best-effort (absent once consent is
  // granted). [[tiktok-schedule-allow-consent]]
  var btnText = function(b){ return (b.innerText||b.textContent||'').trim(); };
  var isCancelText = function(t){ return /^(cancel|ยกเลิก|ปิด|close|not now|ภายหลัง)$/i.test(t); };
  // NARROW affirmative = the literal Allow label (EN + TH). Safe to match page-wide because the
  // consent button itself is labelled exactly this, so it's the reliable backstop if the modal
  // isn't detected. BROAD adds generic accept/confirm aliases (incl. the ตกลง/เปิด/ยืนยัน TikTok
  // uses on its other confirm modals) — only trusted INSIDE a confirmed modal, where over-match
  // is harmless; page-wide they'd risk clicking an unrelated accept/OK button.
  var isAllowNarrow = function(t){ return /^(allow|อนุญาต)$/i.test(t); };
  var isAllowBroad  = function(t){ return /^(allow|อนุญาต|ยินยอม|ยอมรับ|ตกลง|ดำเนินการต่อ|continue|เปิด|เปิดใช้งาน|turn on|ยืนยัน|confirm|ok|got it)$/i.test(t); };
  var visBtns = function(scope){ return [].slice.call(scope.querySelectorAll('button,[role="button"]')).filter(function(b){ return isVisible(b) && !b.disabled; }); };
  var findConsentModal = function(){
    var dlgs=[].slice.call(document.querySelectorAll('[role="dialog"],[class*="modal" i],[class*="Modal" i],[class*="TUXModal" i]'));
    for(var i=0;i<dlgs.length;i++){ if(isVisible(dlgs[i]) && /scheduled posting|saved for|ตั้งเวลา|บันทึก.*วิดีโอ|วิดีโอ.*บันทึก|allow.*sav|sav.*schedul|อนุญาต/i.test(dlgs[i].textContent||'')){ return dlgs[i]; } }
    return null;
  };
  var clickScheduleAllow = function(){
    var modal=findConsentModal();
    if(modal){
      var mbtns=visBtns(modal);
      for(var i=0;i<mbtns.length;i++){ if(isAllowBroad(btnText(mbtns[i]))){ click(mbtns[i]); return true; } }
      // 2-button [Cancel][Affirmative] dialog: click the affirmative (the one that isn't Cancel).
      // Restrict to exactly two labelled buttons so a 3rd option / "Learn more" link can't be hit.
      var named=mbtns.filter(function(b){ return btnText(b); });
      if(named.length===2){
        var ci = isCancelText(btnText(named[0])) ? 0 : (isCancelText(btnText(named[1])) ? 1 : -1);
        if(ci!==-1){ click(named[1-ci]); return true; }
      }
      return false;
    }
    // No consent modal detected → page-wide, but ONLY the NARROW label so a missing modal can't
    // trip a generic accept/OK button elsewhere on the page.
    var btns=visBtns(document);
    for(var j=0;j<btns.length;j++){ if(isAllowNarrow(btnText(btns[j]))){ click(btns[j]); return true; } }
    return false;
  };
  // "2026-10-22" (the old input), "22 Oct 2026" (the 2026-10 redesign), "Oct 22, 2026", Thai month
  // names and a Buddhist year → "YYYY-MM-DD"; '' when it is not a date. [[tiktok-schedule-ui-2026-10]]
  var parseDateText = function(v){
    v = trimGlyphs(v);
    var m = v.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if(m) return v;
    var y=0, mo=0, d=0, mon=function(t){ t=(t||'').toLowerCase(); return MONTHS[t] || MONTHS[t.replace(/\.$/,'')] || 0; };
    if((m = v.match(/^(\d{1,2})\s+([^\s\d,]+)\s*,?\s+(\d{4})$/))){ d=+m[1]; mo=mon(m[2]); y=+m[3]; }
    else if((m = v.match(/^([^\s\d,]+)\s+(\d{1,2})\s*,?\s+(\d{4})$/))){ mo=mon(m[1]); d=+m[2]; y=+m[3]; }
    if(!mo || !d || d>31) return '';
    if(y>=2500) y-=543;
    return y+'-'+pad(mo)+'-'+pad(d);
  };
  // The control that shows the schedule date: the old <input value="YYYY-MM-DD">, else (redesign)
  // the smallest visible control whose own text is a date. {el, box, value} or null.
  var findDateField = function(){
    var xs=[].slice.call(document.querySelectorAll('input')).filter(isVisible);
    for(var i=0;i<xs.length;i++){
      var v=parseDateText(xs[i].value);
      if(v) return {el:xs[i], box:xs[i].closest('[class*="TUXTextInput" i]')||xs[i], value:v};
    }
    var best=null, bestArea=Infinity;
    var cs=document.querySelectorAll('button,[role="button"],[role="combobox"],[aria-haspopup],[class*="select" i],[class*="picker" i],[class*="dropdown" i]');
    for(var j=0;j<cs.length;j++){
      var t=(cs[j].innerText||cs[j].textContent||'').trim();
      if(!t || t.length>30 || !isVisible(cs[j])) continue;
      var pv=parseDateText(t); if(!pv) continue;
      var r=cs[j].getBoundingClientRect(), a=r.width*r.height;
      if(a<bestArea){ best={el:cs[j], box:cs[j], value:pv}; bestArea=a; }
    }
    return best;
  };
  var describe = function(el){
    if(!el) return 'none';
    return el.tagName.toLowerCase()+(el.getAttribute('role')?'[role='+el.getAttribute('role')+']':'')+'.'+String(el.className||'').replace(/\s+/g,'.').slice(0,60);
  };
  var dateInputPresent = function(){ return !!findDateField(); };
  return (async function(){
    var out = {ok:true, scheduledSet:false, allowClicked:false, hourSet:false, minuteSet:false, daySet:false, dateVerified:false, dateRead:'', dateDefault:'', headerReached:false, dayCandidates:0, dayClicks:0, dateLostOnCommit:false, timeVerified:false};
    try{
      // 1) tick Schedule
      var radio = document.querySelector('input[name="postSchedule"][value="schedule"]');
      var radioBox = radio ? (radio.closest('label')||radio) : null;
      if(radioBox){ click(radioBox); out.scheduledSet=true; await sleep(900); }
      // 1b) accept the "Allow your video to be saved for scheduled posting?" consent modal if it
      // appears — the date/time pickers won't render until it's dismissed. Poll up to ~2s, but
      // break the instant the date input is already present (consent was previously granted → no
      // modal, no added delay on the common path). [[tiktok-schedule-allow-consent]]
      for(var ca=0; ca<8; ca++){
        if(clickScheduleAllow()){ out.allowClicked=true; break; }
        if(dateInputPresent()) break;          // already granted: pickers rendered, no consent needed
        await sleep(250);
      }
      // After accepting consent TikTok REMOUNTS the schedule panel — wait for the date input to
      // actually render before the date step. A fixed sleep can be too short on a slow remount →
      // null input → date/time steps skipped → schedule silently lost (STAGED). No-op otherwise.
      if(out.allowClicked){ for(var dw=0; dw<14 && !dateInputPresent(); dw++){ await sleep(250); } }
      var H = parseInt(TIME.split(':')[0],10), M = parseInt(TIME.split(':')[1],10);
      var targetMin = H*60+M;
      // Close an open picker by clicking OUTSIDE it (re-click the Schedule radio — a no-op for
      // an already-selected radio). NEVER press Escape: on TikTok's time picker Escape REVERTS
      // the selection (that's why the log said success but the time stayed at TikTok's default).
      // The 2026-10 panel's pickers ignore that click: they close on a pointer PRESS outside them
      // (MEASURED 2026-11-03: a tap outside, a tap on the trigger, or Escape all close the time
      // popup with the value kept; the bare click leaves it up — and the confirm finder then met
      // its role=dialog of "00".."55" cells instead of "Post now"). So press while one is open.
      var commit = function(){
        if(radioBox){ click(radioBox); } else { document.body.click(); }
        if(pickerPopupOpen()){ tap(radioBox || document.body); }
      };

      // 2) DATE FIRST — choosing a date can reset the time on TikTok, so set the date before
      // the time (the old TIME→DATE order let the date step clobber the just-picked time).
      var dp = DATE.split('-'); var ty=+dp[0], tm=+dp[1], td=+dp[2];
      var readDate = function(){ var f=findDateField(); return f ? f.value : ''; };
      var openDate = function(){ var f=findDateField(); if(f){ click(f.box); } return f; };
      // Walk the month arrows until the header shows the target month. true = it does; false = the
      // header couldn't be parsed or the arrows ran out (we still try the day cells — the calendar
      // may already be sitting on the right month).
      var gotoMonth = async function(){
        for(var n=0; n<18; n++){
          var ph = parseHeader(calHeader());
          if(!ph){ return false; }
          if(ph.year===ty && ph.mon===tm){ return true; }
          var arrows = calArrows();
          var goNext = (ph.year<ty) || (ph.year===ty && ph.mon<tm);
          var a = goNext ? arrows[arrows.length-1] : arrows[0];
          if(!a){ return false; }
          click(a); await sleep(450);
        }
        return false;
      };
      var dateInp = openDate();
      out.dateUi = dateInp ? describe(dateInp.el) : 'none';
      if(dateInp){
        await sleep(700);
        // What TikTok itself proposes before we touch anything — i.e. "today" in the ACCOUNT's
        // timezone, not the PC's. Logged every run: if it ever disagrees with the machine date, the
        // account is on another timezone and every scheduled time is offset by that much.
        out.dateDefault = readDate();
        out.headerReached = await gotoMonth();
        // COMMIT-AND-VERIFY, candidate by candidate. The old code clicked the FIRST cell carrying
        // the right number and hoped; when that was the neighbour-month twin (a past day TikTok
        // simply ignores) the input kept its default — today — and the whole schedule failed the
        // date gate. Now every click is proved against the input read-back, and a miss falls
        // through to the next candidate, so no assumption about TikTok's grid markup is load-
        // bearing. Clicking a pad cell can also NAVIGATE the grid, hence the re-open + re-seek
        // between attempts. [[tiktok-schedule-adjacent-month-day-twin]]
        out.dayCandidates = dayCandidates(td).length;
        // What the open picker is made of, for the failure message: whether the old calendar
        // rendered, and the first cell carrying the target day. [[tiktok-schedule-ui-2026-10]]
        var firstCell = dayCandidates(td)[0];
        out.calUi = (document.querySelector('.calendar-wrapper') ? 'calendar-wrapper' : 'no-calendar-wrapper')+' cell='+describe(firstCell);
        for(var att=0; att<4 && !out.dateVerified; att++){
          var cands = dayCandidates(td);
          if(att >= cands.length){ break; }
          click(cands[att]); out.dayClicks++;
          await sleep(400);
          if(readDate()===DATE){ out.dateVerified=true; break; }  // some builds commit immediately
          commit();                               // close the calendar without Escape
          await sleep(400);
          if(readDate()===DATE){ out.dateVerified=true; break; }  // others only on close
          dateInp = openDate();                                   // re-open for the next candidate
          await sleep(500);
          // If the header was readable before, losing it (or the month) means the calendar is
          // gone → stop. If it was never readable we can't navigate anyway, so just try the next
          // cell; the candidate count still bounds the loop.
          if(out.headerReached && !(await gotoMonth())){ break; }
        }
        var loopVerified = out.dateVerified;
        commit();
        await sleep(400);
        // Read the committed date back (symmetric to the time read-back below). A mis-clicked or
        // ignored day silently leaves TikTok's DEFAULT date (usually TODAY) — so without this a
        // schedule for e.g. the 29th posts on the current day with the correct time.
        // [[tiktok-schedule-date-not-verified-lands-today]]
        out.dateRead = readDate();
        out.dateVerified = (out.dateRead === DATE);
        // The post-close read stays authoritative — we never finalize on a date we cannot see. But
        // if the loop HAD the date and closing the picker lost it, that is the picker reverting,
        // not a missed day-click, and the diagnostic should say so instead of blaming the cell.
        out.dateLostOnCommit = loopVerified && !out.dateVerified;
        // daySet now means "the calendar actually committed the target day", not "a click was
        // dispatched" — the old meaning is what made a wrong-date run report a set day.
        out.daySet = out.dateVerified;
      }
      // 3) TIME — TikTok's time picker is a hidden-overflow WHEEL (`overflowY:hidden`) that only
      // commits its value from real WheelEvents — click / scrollTop / mouse-drag / touch-swipe /
      // arrow-keys / typing ALL fail (verified live via CDP). So NUDGE each column with
      // WheelEvent(deltaY ±120) one step at a time, reading the input back after each, until it
      // matches. Pure JS → works for 12h + 24h (we compare the input's minutes-since-midnight,
      // which already encodes AM/PM). [[tiktok-schedule-time-12h-24h]]
      var timeInp = findTimeField();
      if(timeInp){ click(timeInp.box); }
      out.timeInputFound = !!timeInp;
      out.timeUi = timeInp ? describe(timeInp.el) : 'none';
      if(timeInp){
        await sleep(700);
        var optTxt = function(it){ var t=it.querySelector('.tiktok-timepicker-option-text'); return ((t?t.textContent:it.textContent)||'').trim(); };
        var cols2 = [].slice.call(document.querySelectorAll('.tiktok-timepicker-time-scroll-container'));
        var hasOpt = function(c,want){ return [].slice.call(c.querySelectorAll('.tiktok-timepicker-option-item')).some(function(it){return optTxt(it)===want;}); };
        var ampmC = cols2.find(function(c){ return [].slice.call(c.querySelectorAll('.tiktok-timepicker-option-item')).some(function(it){return isAmPmText(optTxt(it));}); });
        var minC  = cols2.find(function(c){ return c!==ampmC && hasOpt(c,'55'); });       // minutes 00..55
        var hourC = cols2.find(function(c){ return c!==ampmC && c!==minC; });             // hours 0-23 or 1-12
        out.format = ampmC ? '12h' : '24h';
        out.colN = cols2.length;
        if(!cols2.length){
          // Redesigned popup: pick each column's cell by CLICK (scrolling it into view first; if
          // the list is virtualised, scroll its container toward the target and look again), and
          // fall back to wheel steps on that container. Every step is judged by reading the field.
          var gcols = genericTimeCols(timeInp);
          out.colN = gcols.length;
          out.timeUi += ' generic';
          var minG = gcols.find(function(c){ return c.nums.every(function(n){ return n%5===0; }) && c.nums.some(function(n){ return n>=30; }); });
          var hourG = gcols.find(function(c){ return c!==minG; });
          var pickG = async function(colIdx, getCur, target){
            for(var round=0; round<30; round++){
              if(getCur()===target) return true;
              var col = genericTimeCols(timeInp).filter(function(c,i){ return colIdx(c,i); })[0];
              if(!col) return false;
              var hit = col.cells[col.nums.indexOf(target)];
              if(hit){
                hit.scrollIntoView({block:'center'}); await sleep(200);
                tap(hit); await sleep(400);
                if(getCur()===target) return true;
              }
              var sc = scrollParentOf(col.cells[0]);
              if(!sc) return getCur()===target;
              var cur = getCur(), dir = (hit ? (cur<target?1:-1) : (target<col.nums[0]?-1:1));
              var step = col.cells[0].getBoundingClientRect().height || 40;
              if(hit){ sc.dispatchEvent(new WheelEvent('wheel',{deltaY:dir*120, bubbles:true, cancelable:true})); }
              else { sc.scrollTop += dir*step*4; }
              await sleep(250);
            }
            return getCur()===target;
          };
          var isMinCol = function(c){ return c.nums.every(function(n){ return n%5===0; }) && c.nums.some(function(n){ return n>=30; }); };
          if(hourG){ out.hourSet = await pickG(function(c){ return !isMinCol(c); }, function(){ var v=readTimeMinutes(); return v<0?-1:Math.floor(v/60); }, H); }
          if(minG){ out.minuteSet = await pickG(isMinCol, function(){ var v=readTimeMinutes(); return v<0?-1:(v%60); }, M); }
        }
        var nudge = async function(container, getCur, target){
          if(!container) return false;
          for(var k=0;k<80;k++){
            var cur=getCur();
            if(cur===target) return true;
            container.dispatchEvent(new WheelEvent('wheel',{deltaY:(cur<target?120:-120), bubbles:true, cancelable:true}));
            await sleep(130);                       // let the wheel handler commit (1 event = 1 step)
          }
          return getCur()===target;
        };
        // 12h: set AM/PM first so the 1-12 hour wheel maps to the right half of the day
        if(cols2.length && ampmC){ out.ampmSet = await nudge(ampmC, function(){ var v=readTimeMinutes(); return v<0?-1:(v>=720?1:0); }, (H>=12?1:0)); }
        if(cols2.length) out.hourSet   = await nudge(hourC, function(){ var v=readTimeMinutes(); return v<0?-1:Math.floor(v/60); }, H);
        if(cols2.length) out.minuteSet = await nudge(minC,  function(){ var v=readTimeMinutes(); return v<0?-1:(v%60); }, M);
        await sleep(250);
        out.timeRead = readTimeMinutes();
        out.timeVerified = (out.timeRead === targetMin);
        commit();                                   // close the popup (value already committed)
        await sleep(400);
        // Judge it again with the popup closed: a picker that reverts on close must not pass.
        var timeClosed = readTimeMinutes();
        if(out.timeVerified && timeClosed !== targetMin){ out.timeVerified=false; out.timeLostOnClose=true; out.timeRead=timeClosed; }
      }
      // GATE (date): the calendar DAY must actually commit. Unlike the time wheel, a mis-clicked
      // day silently leaves TikTok's DEFAULT date (usually TODAY), so a schedule for the 29th
      // would post on the current day with the right time. If the date read-back didn't match,
      // leave the window open (STAGED) for a manual pick rather than posting the wrong day.
      // [[tiktok-schedule-date-not-verified-lands-today]]
      if(!out.dateVerified){
        out.ok=false;
        out.error='date not applied (read '+out.dateRead+' want '+DATE+') daySet='+out.daySet+' headerReached='+out.headerReached+' cands='+out.dayCandidates+' clicks='+out.dayClicks+(out.dateLostOnCommit?' lostOnCommit=true':'')+' dateUi='+(out.dateUi||'none')+(out.calUi?' calUi='+out.calUi:'');
        return out;
      }
      // GATE: only finalize if the time actually took. A wrong-time auto-schedule is worse
      // than a manual one — leave the window open (STAGED) so the operator sets it by hand.
      if(!out.timeVerified){
        out.ok=false;
        // capture the option-item structure so a still-failing picker is debuggable from the
        // log (className tells us if it's click-selectable vs a scroll-snap wheel).
        var items = [].slice.call(document.querySelectorAll('.tiktok-timepicker-option-item')).slice(0,4);
        var diag = items.map(function(it){ return (it.className||'').slice(0,40)+'="'+optText(it)+'"'; });
        if(!items.length){
          genericTimeCols(timeInp).forEach(function(c){ diag.push(describe(c.cells[0])+'×'+c.cells.length+'['+c.nums.slice(0,3).join(',')+']'); });
        }
        // surface the consent state too — a blocked/unaccepted consent modal also lands here
        // (pickers never render → time never reads), and the time-picker blame alone is misleading.
        out.error = 'time not applied (read '+out.timeRead+' want '+targetMin+' '+(out.format||'?')+')'+(out.timeLostOnClose?' lostOnClose=true':'')+' timeUi='+(out.timeUi||'none')+' cols='+(out.colN||0)+' allowClicked='+out.allowClicked+' items=['+diag.join(' | ')+']';
        return out;
      }
      // 4) leave no picker popup over the finalize button: the post flow presses it next, and the
      // popup is a role=dialog of its own.
      if(pickerPopupOpen()){ tap(document.body); await sleep(300); }
      return out;
    }catch(e){ out.ok=false; out.error=String((e&&e.message)||e); return out; }
  })();
})()
"""


def schedule_js(date_str: str, time_str: str) -> str:
    """Substitute the date and time into :data:`_SCHEDULE_JS`."""
    return (
        _SCHEDULE_JS
        .replace("__DATE__", json.dumps(str(date_str)))
        .replace("__TIME__", json.dumps(str(time_str)))
    )
