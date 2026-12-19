"""Reading a TikTok Studio dialog: what it is, and the ONE button in it this app may ever press.

TikTok interrupts the finalize click with a modal whenever its content/copyright check is still
running — "Continue to post? / We're still checking your video for potential issues." with
[Cancel] [Post now]. Every finalize mode (post / private / schedule) hits the SAME modal.

The finder used to fall back to "the primary, else the last, button of any dialog", so that an
unseen Thai label would still commit. That fallback is gone, because of what it pressed instead:

* **Appeal.** A refused post opens "Post not created" with an Appeal button. The finder pressed it,
  then pressed Appeal again in "Submit an appeal", which POSTs
  ``/api/moderation/penalties/submitappeal``. TikTok allows ONE appeal per restriction, so a
  customer's only appeal was spent by a robot with no reason written. MEASURED 2026-11-05.
* **Replace video**, in "Content may be restricted" (read in TikTok's Form bundle: on a flagged clip
  the first Post click only opens that popup).
* **Upload**, in the success popup of the ``async_post`` = 0 flow: it reset the form, which read as
  "the Post button is gone" = posted. **Stop posting** sat one click away in the same flow.
* **"55"**, a cell of the schedule time popup, in place of "Post now" (MEASURED 2026-11-03).

So a button is pressed only when its label is a known way to say "post it", in a dialog that is not
about a violation. Anything else is read out to the operator and nothing is pressed. Every mode
shares this one finder, and :func:`classify_dialog` names what it refuses.
[[tiktok-post-truth-project-post-v1]] [[tiktok-schedule-confirm-missing-post-now]]
"""
from __future__ import annotations

import re
from enum import Enum

# JS snippet (ES5, no dependencies) injected via the ``__CONFIRM_HELPER__`` placeholder. Defines
# ``findConfirmPrimary(finalizeSel)`` -> the element to press, or null when no confirm dialog is
# up (the caller keeps polling — the modal only appears when TikTok's check is still running).
#
# Guarantees, in order:
#   * SCOPED — only ever returns a button INSIDE a visible ``[role="dialog"]`` / TUXModal, so the
#     page's own finalize button can never be mistaken for the confirm.
#   * NEWEST-FIRST — a portal-mounted dialog is appended LAST, so walk backwards; a lingering
#     product/consent dialog can't shadow the confirm that just opened.
#   * NEVER the finalize button — excluded explicitly by selector even if TikTok were to render it
#     inside the dialog.
#   * NEVER Cancel — by label (EN + TH) and by class (secondary/ghost/dismiss).
#   * NEVER inside a dialog about a violation or an appeal, whatever its buttons say.
#   * NO GUESSING — a label it does not know returns null. The labels are TikTok's own strings
#     (creator_center i18n, en-GB + th-TH): contentCheckLite_postPg_postNow_button,
#     copyright_check_post_popup_post.
CONFIRM_PRIMARY_JS = r"""
  var TB_AFFIRM = /^(post now|post anyway|post|schedule now|schedule anyway|schedule|continue to post|โพสต์ตอนนี้|โพสต์เลย|โพสต์ทันที|โพสต์|กำหนดเวลา|ตั้งเวลา)$/i;
  var TB_CANCEL = /^(cancel|back|not now|later|close|discard|ยกเลิก|แก้ไข|กลับ|ปิด|ภายหลัง|ไว้ก่อน)$/i;
  var TB_NEVER = /appeal|violat|community guideline|post not created|อุทธรณ์|ละเมิด|หลักเกณฑ์ชุมชน/i;
  // ``within`` (optional, server-side only): look in that one dialog instead of every dialog.
  var findConfirmPrimary = function(finalizeSel, within){
    var vis = function(el){
      if(!el) return false;
      var r = el.getBoundingClientRect();
      return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
    };
    var txt = function(el){ return ((el.innerText||el.textContent||'')).trim(); };
    var isFinalize = function(el){
      if(!finalizeSel) return false;
      try{ return (el.matches && el.matches(finalizeSel)) || (el.closest && !!el.closest(finalizeSel)); }
      catch(e){ return false; }
    };
    var dlgs = within ? [within] : document.querySelectorAll('[role="dialog"],[class*="TUXModal" i]');
    for (var i=dlgs.length-1; i>=0; i--){          // newest (portal-appended) dialog first
      if(!vis(dlgs[i])) continue;
      if(TB_NEVER.test(txt(dlgs[i]))) continue;
      var cand = dlgs[i].querySelectorAll('button,[role="button"]');
      for (var j=0;j<cand.length;j++){
        var b = cand[j];
        if(!vis(b) || b.disabled || b.getAttribute('aria-disabled')==='true') continue;
        if(isFinalize(b)) continue;                 // never the button we just clicked
        if(/secondary|cancel|ghost|back|dismiss/i.test(b.className||'')) continue;
        var t = txt(b);
        if(TB_CANCEL.test(t)) continue;
        // A schedule picker's own cell is never a confirm: the 2026-10 panel's time popup is a
        // role=dialog of role=option buttons "00".."55", and its day grid is bare numbers.
        if(b.getAttribute('role')==='option' || /^\d{1,2}$/.test(t)) continue;
        if(TB_AFFIRM.test(t)) return b;
      }
    }
    return null;
  };
"""


class DialogKind(str, Enum):
    """What a dialog on the upload page is. The strings are TikTok's own (i18n en-GB + th-TH)."""

    VIOLATION = "violation"      # "Post not created": refused, with an appeal on offer
    RESTRICTED = "restricted"    # "Content may be restricted": the first Post click opens this
    CONSENT = "consent"          # "Allow your video to be saved for scheduled posting?"
    SOUND = "sound"              # "Do you have permission to use the sound in your video?"
    GUIDANCE = "guidance"        # "New editing features added": a tour stop, it asks nothing
    PROGRESS = "progress"        # "Posting...": the post is on its way
    SUCCESS = "success"          # "Your video has been uploaded" / "Video scheduled!"
    FAILED = "failed"            # "Your video was not uploaded"
    OTHER = "other"              # something this app has never met


# Order matters: "Content may be restricted" carries the words "Violation reason" too.
_DIALOG_PATTERNS: tuple[tuple[DialogKind, re.Pattern[str]], ...] = (
    (DialogKind.RESTRICTED, re.compile(r"content may be restricted|เนื้อหาอาจถูกจำกัด", re.I)),
    (
        DialogKind.VIOLATION,
        re.compile(
            r"post not created|violation reason|submit an appeal|you can submit an appeal|"
            r"ไม่ได้สร้างโพสต์|ยื่นอุทธรณ์|เหตุผลการละเมิด",
            re.I,
        ),
    ),
    (DialogKind.FAILED, re.compile(r"your video was not uploaded|ยังไม่ได้อัปโหลดวิดีโอของคุณ", re.I)),
    (
        DialogKind.SUCCESS,
        re.compile(
            r"your video has been uploaded|video scheduled|อัปโหลดวิดีโอของคุณแล้ว|ตั้งเวลาวิดีโอแล้ว",
            re.I,
        ),
    ),
    (
        DialogKind.PROGRESS,
        re.compile(
            r"posting\.\.\.|leaving the page does not interrupt|stop posting|กำลังโพสต์|"
            r"การออกจากหน้าจะไม่ทำให้|หยุดโพสต์",
            re.I,
        ),
    ),
    (
        DialogKind.CONSENT,
        re.compile(r"scheduled posting|saved for schedul|ตั้งเวลาโพสต์|บันทึกวิดีโอ", re.I),
    ),
)


_DIALOG_PATTERNS += (
    (DialogKind.SOUND, re.compile(r"permission to use the sound|ได้รับอนุญาตให้ใช้เสียง", re.I)),
    (DialogKind.GUIDANCE, re.compile(r"new editing features added|เพิ่มฟีเจอร์การตัดต่อใหม่", re.I)),
)


def classify_dialog(text: str) -> DialogKind:
    """Name a dialog from its text. Only the finder may press anything, and only "Post now"-like
    labels: this names the rest, so they can be read out, waited on, or stopped at."""
    for kind, pattern in _DIALOG_PATTERNS:
        if pattern.search(text or ""):
            return kind
    return DialogKind.OTHER


def with_confirm_helper(js: str) -> str:
    """Substitute ``__CONFIRM_HELPER__`` in a page script with :data:`CONFIRM_PRIMARY_JS`."""
    return js.replace("__CONFIRM_HELPER__", CONFIRM_PRIMARY_JS)
