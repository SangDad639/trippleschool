"""Facebook composer DOM — selectors + the JS that :mod:`facebook_cdp` injects.

Kept in its own module (same reason as :mod:`tiktok_schedule`): the composer IIFEs are long
and would bury the driver. Everything here is a PURE string/builder, so the label tables and
the URL/plan helpers are unit-testable without a browser.

WHY THIS FILE LOOKS NOTHING LIKE ``youtube_publish``'s selector block
--------------------------------------------------------------------
studio.youtube.com hands you stable ids (``#next-button``, ``#done-button``). facebook.com
does NOT: every class is a per-build hash (``x1i10hfl x1qjc9v5 …``) and there are almost no
ids, so an id/class selector is dead the day Facebook redeploys. The three things Facebook
*does* keep stable are:

  1. ARIA — ``div[role="button"]``, ``div[role="dialog"]``, ``div[role="textbox"]``.
     Facebook builds its own controls out of divs; a real ``<button>`` is rare.
  2. ``aria-label`` on those controls.
  3. The visible label text.

So every selector below is (role → aria-label/text) and each label is listed in BOTH Thai and
English: the operator's accounts run a Thai UI, but a freshly-created profile or a Business
Suite tab often falls back to English mid-flow. ``__LABELS__`` matching is substring +
case-insensitive so "โพสต์" also matches "โพสต์เลย" and "Post" matches "Post now".

VERIFICATION STATUS (2026-08-08, live session via app/verify_facebook.py)
------------------------------------------------------------------------
Anything marked ✅ below was OBSERVED on the real site. The rest is still inferred.

  ✅ PERSONAL_REEL_URL — the guessed /reel/create does not exist ("This page isn't available");
     the real one is /reelS/create.
  ✅ ADD_VIDEO_LABELS — "Add Video / or drag and drop", "Upload video for reel".
  ✅ The composer is a DIALOG STACKED ON THE LIVE REELS FEED. That feed's own Like / React /
     Comment / Share controls are in the same document, so every action here is scoped to the
     topmost dialog (``composerRoot()``) — a document-wide search for "share" would have
     clicked somebody else's reel, and a document-wide <video> lookup would have reported
     their clip as our finished upload.
  ✅ _NOT_FOUND_LABELS — the English wording, read off a deliberately bad URL.
  ✅ The discovery rules (see _DISCOVER_JS) — replayed against a real capture.
  ✅ NEXT_LABELS — <div role="button"> with text and aria-label "Next"; ONE click, so the
     personal wizard is two steps (attach → settings → Post).
  ✅ POST_LABELS — the step-2 button is "Post" (text and aria), enabled.
  ✅ The caption box exists only AFTER "Next", which is why the driver advances first.
  ❌ STILL UNOBSERVED: the copyright wording (this clip triggered no scan), what follows the
     Post click, and every Business Suite control (page schedule pickers, page composer).

  ✅ The step-2 audience list: Public · Friends · Close friends · Don't show to… · Only show
     to… · Only me · Custom · <named lists> · Done. Public is the arrival default. The radios
     carry no text or aria-label, so an option is chosen by clicking its ROW.
  ✅ NO SCHEDULING on the personal surface. Step 2 was scanned for schedule/ตั้งเวลา/later and
     had zero hits — supports_native_schedule(personal)=False is measured, not assumed.

  ⚠️ POLICY, not a selector: step 2 offers "Add AI label — We require you to label certain
     realistic content that's made with AI." Drama posts AI-generated clips, so that toggle is
     squarely relevant. The driver does NOT touch it today; the operator has to decide whether
     it should be set, the same call TikTok's AI-label toggle already represents.

Until those land the driver treats a selector miss as "leave it for a human", never as
"assume it worked". [[facebook-cdp-page-vs-personal-profile]]
"""
from __future__ import annotations

import base64
import contextlib
import re
from urllib.parse import urlsplit

import json

from .facebook_reel_schedule import SCHEDULED_POST_LABELS

# ---- post targets ------------------------------------------------------------------------
# THREE surfaces. They are NOT one flow with a parameter — different host, different composer,
# different DOM, different capabilities. See the module docstring of :mod:`facebook_cdp`.
TARGET_PERSONAL = "personal"
TARGET_PAGE = "page"
TARGET_GROUP = "group"
TARGETS = (TARGET_PERSONAL, TARGET_PAGE, TARGET_GROUP)

# Personal-profile Reel composer. The only surface that can post to a person (Graph cannot —
# publish_actions was revoked in 2018), which is the whole reason the CDP path exists.
# ✅ OBSERVED 2026-08-08 by probing candidates against a live session. "reelS" — the singular
# /reel/create that was guessed here renders "This page isn't available", so the entire
# personal-profile path could never have worked. The plural loads title "Create reel | Facebook"
# with TWO video-capable file inputs already mounted.
PERSONAL_REEL_URL = "https://www.facebook.com/reels/create"
# ⚠️ NO LONGER USED FOR COMPOSING. The Page Reel composer in Business Suite exists and works
# (it was driven end to end on 2026-08-08), but it has NO "Add AI label" control, and the
# operator requires that label. Facebook's profile switch gives a Page the ORDINARY composer
# below, which has the label AND a native scheduler — so a page now composes at
# PERSONAL_REEL_URL while the session is switched into it. See facebook_identity.
PAGE_REEL_URL = "https://business.facebook.com/latest/reels_composer?asset_id={page_id}"
# A GROUP has no standalone composer URL — you land on the group and open its own composer.
# Scheduling in a group is admin-only and not exposed consistently, so facebook_schedule treats
# a group like a personal profile (app-side queue), never a native schedule.
GROUP_URL = "https://www.facebook.com/groups/{group_id}"
# Where a post is read back for verification (see facebook_cdp.verify).
PERMALINK_URL = "https://www.facebook.com/{post_id}"
REEL_PERMALINK_URL = "https://www.facebook.com/reel/{post_id}"
GROUP_POST_URL = "https://www.facebook.com/groups/{group_id}/posts/{post_id}/"


def composer_url(target: str, target_id: str = "") -> str:
    """The composer URL for ``target``.

    A PAGE returns the SAME url as a personal profile. That is not a simplification — on
    Facebook the author is the SESSION, not the address: once the browser is switched into the
    Page (see :mod:`facebook_identity`), /reels/create composes as that Page. This is why the
    personal composer has no author dropdown, which earlier read as "a Page cannot post here".

    ``target_id`` is still required for a page — the switch needs the page's PROFILE id (the one
    in facebook.com/profile.php?id=..., NOT the Business Suite asset id) — and is the group id
    for a group. Raises ValueError on an unknown target, or on a page/group with no id."""
    if target == TARGET_PERSONAL:
        return PERSONAL_REEL_URL
    if target == TARGET_PAGE:
        if not target_id:
            raise ValueError("page target needs the page's profile id (for the identity switch)")
        return PERSONAL_REEL_URL
    if target == TARGET_GROUP:
        if not target_id:
            raise ValueError("group target needs a group id")
        return GROUP_URL.format(group_id=target_id)
    raise ValueError(f"unknown facebook post target: {target!r}")


def target_label(target: str) -> str:
    """Thai display name for a post target (logs + UI)."""
    return {
        TARGET_PERSONAL: "โปรไฟล์ส่วนตัว",
        TARGET_PAGE: "เพจ",
        TARGET_GROUP: "กลุ่ม",
    }.get(target, target)


def permalink(post_id: str, *, reel: bool = False, group_id: str = "") -> str:
    """Public URL for a captured post id ('' when there's no id).

    THE BARE FORM, not /reel/<id>, and this was measured rather than reasoned. The id the create
    mutation gives us is the STORY id (see :func:`_id_from_story_token`), and on 2026-08-10 a
    real post proved the two shapes are not interchangeable:

        facebook.com/reel/3327409544099407  →  "This page isn't available"
        facebook.com/3327409544099407       →  redirects to /reel/1046887028194730 and loads

    Facebook resolves the bare id to whatever canonical URL the post actually has — a different
    number for a reel — so building /reel/ ourselves guessed a number we were never given.
    ``reel=True`` still forces the reel form for an id already known to be one.

    ⚠️ A GROUP POST IS NOT IN THAT NAMESPACE, measured the hard way on 2026-08-10. The bare form
    of a group post id resolved to a COMPLETELY DIFFERENT person's post — the read-back reported
    the author as a stranger and refused to confirm, which is the verifier doing its job over a
    link the driver built wrong. (An earlier group post happened to redirect correctly, so the
    bare form looked fine once; one success is not a namespace.) A group post is addressed
    inside its group, so pass ``group_id`` and it is built explicitly instead of hoping Facebook
    resolves the number."""
    if not post_id:
        return ""
    if group_id:
        return GROUP_POST_URL.format(group_id=group_id, post_id=post_id)
    return (REEL_PERMALINK_URL if reel else PERMALINK_URL).format(post_id=post_id)


_REEL_PATH_RE = re.compile(r"/reel/(\d+)")


def facebook_watch_url(post_url: str) -> str:
    """The same reel on Facebook's Watch page, or "" when ``post_url`` is not a reel.

    ✅ MEASURED 2026-11-07 on a fresh Page reel: /watch/?v=<reel id> stays on Watch and shows the
    post with its comments and its own "Comment as <page>" box, built from a different DOM than
    the reel viewer — which is why it is the second door when the viewer gives no box. Only the
    number in a /reel/ URL is a video id: a post's story id means something else here, and a
    group post lives inside its group (see :func:`permalink`)."""
    parts = urlsplit(post_url or "")
    found = _REEL_PATH_RE.match(parts.path)
    return f"{parts.scheme}://{parts.netloc}/watch/?v={found.group(1)}" if found else ""


# ---- discovering which Pages / Groups this session can post to -----------------------------
# Asking the operator to paste a numeric Page or Group id is a terrible ask — nobody knows it by
# heart and Facebook hides it behind vanity URLs. With a logged-in session we can just read the
# lists.
#
# The extraction deliberately keys on URL SHAPE, not on DOM structure. Classes are per-build
# hashes and aria-labels move, but `facebook.com/groups/<digits>` is a routable address Facebook
# cannot casually change — it is the single most stable thing on the page. Everything here is
# therefore best-effort *breadth* (scan several list pages, keep whatever parses) rather than a
# precise selector.
GROUPS_LIST_URL = "https://www.facebook.com/groups/joins/"
PAGES_LIST_URL = "https://www.facebook.com/pages/?category=your_pages"
# business.facebook.com/latest/home is DELIBERATELY NOT scanned. It is an application SHELL, not
# a list: Business Suite appends `?asset_id=<id>` to essentially every internal nav link so the
# SPA knows which asset a section applies to. Matching on asset_id there harvests NAVIGATION
# ("Messages", "Business portfolio"), not page identity — which is exactly what it did.
BUSINESS_HOME_URL = "https://business.facebook.com/latest/home"  # kept for the raw dump only

_DISCOVER_JS = r"""
(function(){
  __PRELUDE__
  // ---- WRITTEN FROM A REAL CAPTURE, not inferred. Observed shapes (verify_facebook.py
  // --dump-targets, 2026-08-08):
  //
  //   your_pages row:
  //     profile.php?id=61566180994475   text=""            aria="Profile picture for Triple Next"
  //     profile.php?id=61566180994475   text="Triple Next" aria=""
  //     /latest/home?asset_id=399464673258616               text="25 notifications"
  //
  //   groups/joins row:
  //     /groups/118632722251108/  text=""                        aria=""
  //     /groups/118632722251108/  text="HOSTIFY.IN.TH - Support" aria=""
  //     /groups/118632722251108/  text="View group"              aria="View group"
  //
  // THE RULE THAT FALLS OUT: the name is the anchor's own innerText. aria-label is NEVER the
  // name — it belongs to the avatar link ("Profile picture for X") or an action ("View group").
  // Reading aria FIRST is what produced "Profile picture for Triple Next" and "Messages", and
  // because those are non-empty they also suppressed the title-lookup fallback that would have
  // fixed them. So aria is not consulted at all here.
  // Walk every anchor and classify it by the URL SHAPE. A link's own text is the best available
  // name; when it is empty (an image-only avatar link) we fall back to the container's text.
  var out = [], idx = {};
  // The row's PICTURE: the avatar link that opens each row holds an <img> (or an SVG <image>) of the page or group.
  // Facebook's CDN address (signed, good for days) — shown in the app's list of what a scan found (operator
  // 2026-12-02: "สรุปเป็นตารางและรูป + ชื่อ"). Only an https address on Facebook's own hosts is kept.
  var picOf = function(a){
    if(!a || !a.querySelector) return '';
    var img = a.querySelector('img[src]');
    var src = img ? img.getAttribute('src') : '';
    if(!src){
      var im = a.querySelector('image');
      if(im) src = im.getAttribute('xlink:href') || im.getAttribute('href') || '';
    }
    return /^https:\/\/[^\/?#]*(fbcdn\.net|facebook\.com)\//i.test(src || '') ? src : '';
  };
  // UPGRADE, don't first-wins. Facebook renders each row as an AVATAR link (no text) followed
  // by the TITLE link, so a keep-the-first rule reliably captures the empty one and throws the
  // real name away — which is exactly how a scan comes back full of "กลุ่ม 59136458764".
  // The picture is the other way round: the avatar link has it, the title link does not.
  var add = function(kind, id, name, pic){
    if(!id) return;
    var key = kind + ':' + id;
    var have = idx[key];
    if(have){
      if(!have.name && name) have.name = name;
      if(!have.picture && pic) have.picture = pic;
      return;
    }
    var item = {kind: kind, id: String(id), name: name};
    if(pic) item.picture = pic;
    idx[key] = item;
    out.push(item);
  };
  // Best available name for a link, cleaned. Facebook appends live status to the row text
  // ("… Last active 4 minutes ago"), which would otherwise become part of the group's name.
  var nameOf = function(a){
    // innerText ONLY. See the note above: aria-label is the avatar's or an action's label.
    var t = (a.innerText || '').trim();
    t = String(t).split('\n')[0];                              // rows put status on line 2
    t = t.replace(/\s*[·|-]?\s*Last active.*$/i, '');           // EN activity suffix
    t = t.replace(/\s*[·|-]?\s*(ใช้งานล่าสุด|ออนไลน์อยู่).*$/, '');  // TH
    t = t.replace(/\s*[·|-]?\s*\d+\s*(members|สมาชิก).*$/i, '');
    t = t.replace(/\s+/g,' ').trim().slice(0,80);
    // REJECT junk. The same asset_id is linked from several chrome elements — a notification
    // badge, an unread counter, a bare "Edit" — and taking the first non-empty text made a
    // page called "23 notifications". A name that is only digits, or is one of these UI
    // words, is worse than no name: no name falls back to a re-lookup, a wrong name sticks.
    if(!t) return '';
    if(/^\d+$/.test(t)) return '';
    // "25 notifications" / "8 messages" — the counters Business Suite hangs off asset_id links.
    if(/^\d+\s*(notifications?|unread|messages?|การแจ้งเตือน|ข้อความ)/i.test(t)) return '';
    // Bare UI words. "Messages" and "View group" are BOTH observed in the capture — the first
    // as an inbox link, the second as the row's action button.
    if(/^(notifications?|messages?|inbox|home|edit|settings|menu|see all|view group|view page|join|joined|ดูทั้งหมด|หน้าแรก|แก้ไข|ตั้งค่า|กล่องข้อความ|การแจ้งเตือน|ดูกลุ่ม|เข้าร่วม)$/i.test(t)) return '';
    return t;
  };
  // A PAGE's Business-Suite asset id is a DIFFERENT number from its profile id — observed:
  // profile.php?id=61566180994475 belongs to the page whose Business Suite links say
  // asset_id=399464673258616. The Reels composer is addressed by the ASSET id, so a page whose
  // asset id we never saw cannot be posted to via Business Suite even though we know its name.
  // Rows are emitted in order, so the asset_id links that follow a page belong to that page.
  var lastPageKey = '';
  // A page with a USERNAME is linked by it — facebook.com/<username>/ — and nothing in its row
  // carries a number, so none of the id shapes below match it. 2026-10-15: a customer with 8+
  // pages got "พบ 3 เพจ" on every scan, because every page that had a username was dropped right
  // here without a word. That link shape is all over the site (nav, the viewer's own profile…),
  // so it is only a CANDIDATE until its row's asset_id link follows — only a page you manage has
  // one. The entry then carries the username and an EMPTY id: the numeric profile id is read
  // afterwards by opening the page (pick_page_profile_id).
  var RESERVED = __RESERVED__;
  var usernameOf = function(href){
    var m = href.match(/^(?:https?:\/\/(?:www\.|web\.|m\.)?facebook\.com)?\/([^\/?#]+)\/?(?:[?#]|$)/i);
    if(!m) return '';
    var slug = m[1];
    if(!/^[A-Za-z0-9.\-]{2,80}$/.test(slug) || !/[A-Za-z]/.test(slug)) return '';
    if(/\.php$/i.test(slug) || RESERVED.indexOf(slug.toLowerCase()) >= 0) return '';
    return slug;
  };
  var slugKey = function(s){ return s.toLowerCase().replace(/[^0-9a-z]/g, ''); };  // = vanity_key
  var pending = null;  // {slug, key, name}: a username link waiting for its row's asset_id link
  var links = document.querySelectorAll('a[href]');
  for(var i=0;i<links.length && out.length<200;i++){
    var a = links[i];
    var href = a.getAttribute('href') || '';
    var label = nameOf(a);
    var m;
    // groups/<id> — but NOT the standing sub-pages (joins / feed / discover / create…)
    if((m = href.match(/\/groups\/(\d{6,})/))) {
      add('group', m[1], label, picOf(a)); lastPageKey=''; pending=null; continue;
    }
    // A PAGE, addressed by its profile id. THIS is the row's identity: the name lives here.
    // ✅ /p/<Name>-<profile id>/ OBSERVED 2026-10-15 as Facebook's canonical address for a page
    // with no username (Triple Next → /p/Triple-Next-61566180994475/, its profile.php id).
    // Anchored to facebook.com: instagram.com/p/<shortcode>/ has the same shape.
    if((m = href.match(/profile\.php\?id=(\d{6,})/))
       || (m = href.match(/\/pages\/[^\/]+\/(\d{6,})/))
       || (m = href.match(/^(?:https?:\/\/(?:www\.|web\.|m\.)?facebook\.com)?\/p\/[^\/?#]*-(\d{6,})\/?(?:[?#]|$)/i))) {
      add('page', m[1], label, picOf(a));
      lastPageKey = 'page:' + m[1];
      pending = null;
      continue;
    }
    // asset_id NEVER creates an entry on its own — on Business Suite every nav link carries one,
    // which is how "Messages" and "Business portfolio" became pages. It ATTACHES the composer's
    // addressing id to the page row it follows, or confirms the username link that opened it.
    if((m = href.match(/[?&]asset_id=(\d{6,})/))) {
      var cur = lastPageKey ? idx[lastPageKey] : null;
      if(cur) {
        if(!cur.assetId) cur.assetId = m[1];
      } else if(pending) {
        var key = 'page:@' + pending.key;
        if(!idx[key]) {
          var item = {kind: 'page', id: '', vanity: pending.slug, name: pending.name, assetId: m[1]};
          if(pending.pic) item.picture = pending.pic;
          idx[key] = item;
          out.push(item);
        }
        lastPageKey = key;
        pending = null;
      }
      continue;
    }
    var slug = usernameOf(href);
    if(slug) {
      var k = slugKey(slug);
      var seen = idx['page:@' + k];
      if(seen) {
        if(!seen.name && label) seen.name = label;
        if(!seen.picture && picOf(a)) seen.picture = picOf(a);
        lastPageKey = 'page:@' + k;
        pending = null;
        continue;
      }
      // The avatar link opens the row with no text; the title link — same page — names it.
      if(pending && pending.key === k) {
        if(!pending.name && label) pending.name = label;
        if(!pending.pic) pending.pic = picOf(a);
      }
      else pending = {slug: slug, key: k, name: label, pic: picOf(a)};
      lastPageKey = '';
    }
  }
  return JSON.stringify(out);
})()
"""

# First path segments of facebook.com routes that are never a username. Only a first pass — a
# username link still has to be confirmed by its row's asset_id link and then resolve to a page
# on its own address — but it keeps the obvious nav out of both.
_RESERVED_ROUTES = (
    "about", "ads", "adsmanager", "apps", "bookmarks", "business", "careers", "checkpoint",
    "community", "composer", "creatorstudio", "dating", "developers", "dialog", "events",
    "feeds", "friends", "fundraisers", "games", "gaming", "groups", "hashtag", "help", "home",
    "insights", "jobs", "latest", "legal", "lite", "live", "login", "logout", "marketplace",
    "me", "media", "memories", "messages", "notifications", "offers", "page", "pages",
    "payments", "people", "permalink", "photo", "photos", "places", "plugins", "policies",
    "privacy", "profile", "recover", "reel", "reels", "saved", "search", "settings", "share",
    "sharer", "stories", "story", "terms", "video", "videos", "watch",
)


# ✅ OBSERVED 2026-08-08: a Page's Business Suite home renders its follower count as a plain
# control labelled "273.4K followers". This corrects an earlier conclusion in this codebase that
# a follower count needs a Graph token — that is true of the EXISTING code paths
# (facebook_publish.page_info, and the OAuth backend's /me/accounts), but the number is on screen
# for any logged-in session that can open the page's dashboard.
#
# The one real difference is PRECISION: Business Suite shows a ROUNDED display string ("273.4K"),
# while Graph returns an exact integer. So a scanned count is stored as the display TEXT, never
# parsed into a number that would imply accuracy it does not have.
PAGE_HOME_URL = "https://business.facebook.com/latest/home?asset_id={asset_id}"

_FOLLOWERS_JS = r"""
(function(){
  __PRELUDE__
  // ⚠️ TWO ORDERS, both observed on real pages in the same account:
  //     "273.4K followers"        — count BEFORE the word (large page)
  //     "Facebook followers 2"    — count AFTER  the word (small page)
  // Matching only the first is why five of six pages came back with no count at all.
  // The same reader runs on a page's OWN header too ("55 followers", Thai "ผู้ติดตาม 55 คน" / "ผู้ติดตาม 2.6 พัน คน"),
  // so a Thai unit word belongs to the number — without it 2.6 พัน read as 2.6.
  var before=/([\d][\d.,]*\s*(?:[KMB]|พัน|หมื่น|แสน|ล้าน)?)\s*(?:facebook\s+)?(?:followers|ผู้ติดตาม)/i;
  var after=/(?:facebook\s+)?(?:followers|ผู้ติดตาม)\s*([\d][\d.,]*\s*(?:[KMB]|พัน|หมื่น|แสน|ล้าน)?)/i;
  var best='';
  var all=document.querySelectorAll('[role="button"],a,span,div');
  for(var i=0;i<all.length && i<4000;i++){
    var e=all[i];
    if(!vis(e)) continue;
    var t=(e.innerText||'').replace(/\s+/g,' ').trim();
    if(!t || t.length>40) continue;              // the label itself, not a container
    var m=t.match(before) || t.match(after);
    if(m){ best=m[1].replace(/\s+/g,''); break; }
  }
  return best;
})()
"""


# Facebook's home, where the person's own picture sits in the top bar and the left column.
FACEBOOK_HOME_URL = "https://www.facebook.com/"
# The person's own picture, off a facebook.com page while acting as them (operator 2026-12-03: "Facebook โปรไฟล์
# ส่วนตัวก็ไม่ถูกดึงมา" — the picker's โปรไฟล์ row, with its picture as the pages and groups have theirs): the top
# bar's account button ("Your profile" / "โปรไฟล์ของคุณ", or "Account controls and settings") carries it, and so does
# the left column's first link, named after them. Only an https picture on Facebook's own hosts (as discover_js keeps
# them). ``{picture, how}`` — ``how`` says which of these matched, for the log.
_PERSON_PICTURE_JS = r"""
(function(NAME){
  var ok=function(u){ return /^https:\/\/([a-z0-9-]+\.)*(fbcdn\.net|facebook\.com)\//i.test(String(u||'')); };
  var picIn=function(el){
    var ims=el.querySelectorAll('image');
    for(var i=0;i<ims.length;i++){
      var u=ims[i].getAttribute('xlink:href')||ims[i].getAttribute('href');
      if(ok(u)) return u;
    }
    var im=el.querySelector('img[src]');
    return im&&ok(im.src)?im.src:'';
  };
  var LABELS=['your profile','โปรไฟล์ของคุณ','account controls and settings','การควบคุมและการตั้งค่าบัญชี'];
  var name=String(NAME||'').replace(/\s+/g,' ').trim().toLowerCase();
  var els=document.querySelectorAll('[aria-label]');
  for(var i=0;i<els.length;i++){
    var a=(els[i].getAttribute('aria-label')||'').replace(/\s+/g,' ').trim().toLowerCase();
    if(LABELS.indexOf(a)>=0 || (name && a===name)){
      var u=picIn(els[i]);
      if(u) return JSON.stringify({picture:u, how:'label:'+a});
    }
  }
  if(name){
    var links=document.querySelectorAll('a[href]');
    for(var j=0;j<links.length;j++){
      var t=(links[j].innerText||'').replace(/\s+/g,' ').trim().toLowerCase();
      if(t===name){ var v=picIn(links[j]); if(v) return JSON.stringify({picture:v, how:'link'}); }
    }
  }
  return JSON.stringify({picture:'', how:''});
})(__NAME__)
"""


def person_picture_js(name: str) -> str:
    """JS reading the signed-in person's own picture off the page — ``{picture, how}`` as JSON ("" for none)."""
    return _PERSON_PICTURE_JS.replace("__NAME__", json.dumps(name or ""))


def followers_js() -> str:
    """JS reading a Page's follower count off its Business Suite home as DISPLAY TEXT.

    Returns e.g. "273.4K" or "" — deliberately not a number: Business Suite rounds, and
    presenting a rounded value as an exact count would be a lie the UI can't walk back."""
    return _FOLLOWERS_JS.replace("__PRELUDE__", _PRELUDE)


def target_home_url(kind: str, target_id: str) -> str:
    """The page whose TITLE is the target's real name — the fallback when a list row gave no
    usable name (an avatar-only skeleton, or nothing but a notification badge)."""
    if kind == TARGET_GROUP:
        return GROUP_URL.format(group_id=target_id)
    return f"https://www.facebook.com/{target_id}"


# `document.title` on a Page/Group is its NAME plus a site suffix. That is a far better source
# than the list row: it is what Facebook itself calls the thing, and it needs no selector at all.
_TITLE_JS = r"""
(function(){
  var t = (document.title || '').trim();
  t = t.replace(/\s*[|\-–]\s*Facebook\s*$/i, '');
  t = t.replace(/^\(\d+\)\s*/, '');            // "(3) ชื่อเพจ" — unread count prefix
  t = t.replace(/\s+/g,' ').trim();
  if(/^facebook$/i.test(t)) return '';         // a redirect/interstitial, not the thing
  return t.slice(0,80);
})()
"""


def title_js() -> str:
    """JS reading the current page's own name from ``document.title`` ('' when it's a shell)."""
    return _TITLE_JS


# ---- a username page's numeric profile id ---------------------------------------------------
# A page the list linked by its USERNAME has no number in its row, and a username is useless to
# the profile switch: FacebookIdentity.switch_to verifies i_user against the page's numeric
# PROFILE id. The page's own address carries it twice — ✅ OBSERVED 2026-10-15 on three public
# pages (logged out, headless Chrome):
#   <meta property="al:android:url" content="fb://profile/100064277875532">   (also al:ios:url)
#   "props":{…,"userID":"100064277875532","userVanity":"Coca-Cola","viewerID":"0",…}
# For Triple Next, whose id we already knew from its profile.php link, both said 61566180994475 —
# so this IS the id the switch checks. The JS only gathers evidence; pick_page_profile_id decides.
_PAGE_IDENTITY_JS = r"""
(function(){
  var out = {href: String(location.href || ''), canonical: '', meta: [], route: []};
  var c = document.querySelector('link[rel="canonical"]');
  if(c) out.canonical = c.getAttribute('href') || '';
  if(!out.canonical){
    var og = document.querySelector('meta[property="og:url"]');
    if(og) out.canonical = og.getAttribute('content') || '';
  }
  var metas = document.querySelectorAll('meta[property="al:android:url"],meta[property="al:ios:url"]');
  for(var i=0;i<metas.length;i++){
    var m = (metas[i].getAttribute('content') || '').match(/^fb:\/\/profile\/(\d{6,})/);
    if(m && out.meta.indexOf(m[1]) < 0) out.meta.push(m[1]);
  }
  var h = document.documentElement ? (document.documentElement.innerHTML || '') : '';
  var seen = {}, r;
  var keep = function(id, vanity){
    if(seen[id + '|' + vanity] || out.route.length >= 20) return;
    seen[id + '|' + vanity] = 1;
    out.route.push([id, vanity]);
  };
  var idFirst = /"userID":"(\d{6,})","userVanity":"((?:[^"\\]|\\.)*)"/g;
  while((r = idFirst.exec(h))) keep(r[1], r[2]);
  var vanityFirst = /"userVanity":"((?:[^"\\]|\\.)*)","userID":"(\d{6,})"/g;
  while((r = vanityFirst.exec(h))) keep(r[2], r[1]);
  return JSON.stringify(out);
})()
"""


def page_identity_js() -> str:
    """JS gathering the evidence of WHICH profile the open page is (JSON object):
    ``{href, canonical, meta: [id…], route: [[id, username]…]}``."""
    return _PAGE_IDENTITY_JS


_USERNAME_RE = re.compile(r"[A-Za-z0-9.\-]{2,80}")
# ASCII digits only — str.isdigit() would also pass Thai or Arabic-Indic numerals.
_PROFILE_ID_RE = re.compile(r"[0-9]{6,}")


def vanity_key(slug: object) -> str:
    """Facebook usernames ignore case and periods, and an old page's username keeps hyphens its
    address may drop (/cocacola is served as "Coca-Cola" — observed 2026-10-15), so two
    spellings of one username compare equal on their letters and digits alone."""
    return re.sub(r"[^0-9a-z]", "", str(slug or "").lower())


def vanity_url(slug: object) -> str:
    """The address of the page a username names ('' for anything that is not a username)."""
    slug = str(slug or "")
    return f"https://www.facebook.com/{slug}/" if _USERNAME_RE.fullmatch(slug) else ""


def _address_key(url: object) -> str:
    """vanity_key of a URL's first path segment ('' when there is none)."""
    path = urlsplit(str(url or "")).path
    return vanity_key(next((p for p in path.split("/") if p), ""))


def pick_page_profile_id(evidence: object, slug: str, *, viewer: str = "") -> tuple[str, str]:
    """PURE: the numeric profile id of the page ``slug`` names, from :func:`page_identity_js`.

    Returns ``(id, "ok")`` or ``("", why)`` — ``"none"``, ``"ambiguous"`` or ``"viewer"``. Only
    evidence that names THIS username counts: right after Page.navigate the previous document
    can still answer, and its id belongs to another page. The route props name their username
    themselves; the app-link meta counts once the document's own address is this page. Two
    different ids mean no id — a guessed one would put a post under the wrong page — and the
    viewer's own profile is the person, never one of their pages."""
    want = vanity_key(slug)
    if not want or not isinstance(evidence, dict):
        return "", "none"
    ids: set[str] = set()
    route = evidence.get("route")
    for pair in route if isinstance(route, list) else []:
        if isinstance(pair, list | tuple) and len(pair) == 2 and vanity_key(pair[1]) == want:
            ids.add(str(pair[0]))
    if want in (_address_key(evidence.get("href")), _address_key(evidence.get("canonical"))):
        meta = evidence.get("meta")
        ids.update(str(x) for x in (meta if isinstance(meta, list) else []))
    ids = {i for i in ids if _PROFILE_ID_RE.fullmatch(i) and i.strip("0")}
    if viewer and viewer in ids:
        return "", "viewer"
    if len(ids) == 1:
        return ids.pop(), "ok"
    return "", ("ambiguous" if ids else "none")


# Raw capture for WRITING the extractor, not for running it. Three guesses at Facebook's page
# names have now been wrong (first-wins lost the name, chrome text became the name, aria-labels
# gave "Profile picture for X"), each time because the rule was inferred rather than observed.
# This dumps what is actually on the page so the next rule is written from evidence.
_DUMP_TARGETS_JS = r"""
(function(){
  var out = {url: location.href, title: document.title, anchors: [], jsonHits: []};
  var links = document.querySelectorAll('a[href]');
  for(var i=0;i<links.length && out.anchors.length<400;i++){
    var a = links[i];
    var href = a.getAttribute('href') || '';
    // Only anchors that could plausibly address a page/group — otherwise the dump is all nav.
    if(!/\/groups\/\d|asset_id=\d|profile\.php\?id=\d|\/pages\//.test(href)) continue;
    out.anchors.push({
      href: href.slice(0,200),
      text: (a.innerText || '').trim().slice(0,120),
      aria: (a.getAttribute('aria-label') || '').slice(0,120),
      parentText: (a.parentElement ? (a.parentElement.innerText || '') : '').trim().slice(0,160),
      // How deep is the anchor? A title link and an avatar link sit at different depths, which
      // may be the discriminator the text-based rules kept missing.
      depth: (function(){ var d=0,n=a; while(n && d<40){ n=n.parentElement; d++; } return d; })(),
    });
  }
  // Structured data the page already holds. The account NAME came from exactly this kind of
  // blob (CurrentUserInitialData), so the page list may be here too — worth looking before
  // scraping anything. Record only KEY CONTEXT, never whole payloads (they carry session data).
  var KEYS = ['fan_count','follower_count','followers_count','subscriber','page_id','pageID',
              'ADMINED_PAGES','adminedPages','profile_picture','name'];
  var scripts = document.querySelectorAll('script');
  for(var s=0;s<scripts.length && out.jsonHits.length<60;s++){
    var t = scripts[s].textContent || '';
    if(t.length < 40 || t.length > 4000000) continue;
    for(var k=0;k<KEYS.length;k++){
      var key = KEYS[k];
      var at = t.indexOf('"' + key + '"');
      if(at < 0) continue;
      out.jsonHits.push({key: key, scriptIndex: s, sample: t.slice(Math.max(0,at-90), at+170)});
      break;
    }
  }
  return JSON.stringify(out);
})()
"""


# A COMPOSER SNAPSHOT, sampled repeatedly while a human posts one clip by hand. One post then
# answers every question the DOM probe cannot: what the terminal button is really called and
# whether it actually disables during the copyright scan, the exact Thai wording of that scan,
# and how long ingest/processing really takes. Those are guesses today
# (POST_LABELS / COPYRIGHT_*_LABELS / the `held` logic / UPLOAD_READY_TIMEOUT_S).
_COMPOSER_STATE_JS = r"""
(function(){
  __PRELUDE__
  var out = {t: Date.now(), url: location.href, buttons: [], dialogs: 0, video: null, body: ''};
  var all = document.querySelectorAll('[role="button"],button');
  for(var i=0;i<all.length && out.buttons.length<40;i++){
    var el = all[i];
    if(!vis(el)) continue;
    var label = ((el.getAttribute('aria-label') || '') + '|' + (el.innerText || '')).trim();
    if(!label || label === '|') continue;
    out.buttons.push({
      label: label.replace(/\s+/g,' ').slice(0,60),
      // THE question for the `held` logic: does the terminal button actually go disabled while
      // Facebook checks the clip? Both spellings are recorded because either can be used.
      ariaDisabled: el.getAttribute('aria-disabled'),
      disabled: !!el.disabled,
    });
  }
  out.dialogs = document.querySelectorAll('div[role="dialog"]').length;
  var v = document.querySelector('video');
  if(v) out.video = {duration: (isFinite(v.duration) ? v.duration : null), readyState: v.readyState};
  // Visible text is where the copyright notice lives. Capped, and only ever the composer's own
  // chrome — enough to read the real Thai wording off a real run.
  out.body = (document.body ? (document.body.innerText || '') : '').replace(/\s+/g,' ').slice(0,1200);
  return JSON.stringify(out);
})()
"""


def composer_state_js() -> str:
    """JS snapshotting the composer: visible buttons + their disabled state, dialog count, the
    video preview's readiness, and the first 1.2k of visible text."""
    return _COMPOSER_STATE_JS.replace("__PRELUDE__", _PRELUDE)


# After a real post exists, read the STRUCTURE the verifier depends on: is the first
# a[role="link"] really the author, and is there a <video>? verify_js asserts both today on
# nothing but reasoning.
_POST_STRUCTURE_JS = r"""
(function(){
  __PRELUDE__
  var out = {url: location.href, title: document.title, hasVideo: !!document.querySelector('video'),
             links: [], bodyHead: ''};
  var links = document.querySelectorAll('a[role="link"]');
  for(var i=0;i<links.length && out.links.length<12;i++){
    var t = (links[i].innerText || '').trim();
    out.links.push({i: i, text: t.slice(0,60), href: (links[i].getAttribute('href')||'').slice(0,90)});
  }
  out.bodyHead = (document.body ? (document.body.innerText || '') : '').replace(/\s+/g,' ').slice(0,600);
  return JSON.stringify(out);
})()
"""


def post_structure_js() -> str:
    """JS dumping a live post's author-link structure — the ground truth for verify_js."""
    return _POST_STRUCTURE_JS.replace("__PRELUDE__", _PRELUDE)


def dump_targets_js() -> str:
    """JS dumping the RAW evidence needed to write a trustworthy page/group extractor.

    Returns every plausibly-addressing anchor (href + text + aria-label + parent text + DOM
    depth) plus short samples around page-ish keys in the page's own JSON blobs. Samples are
    windowed, never whole payloads, because those carry session data."""
    return _DUMP_TARGETS_JS


def discover_js() -> str:
    """JS that lists every Page/Group id reachable from the current page.

    Resolves a JSON array of ``{kind, id, name}``. Keyed on URL shape (see above), so it works
    on ANY Facebook page that happens to link to groups/pages — which is why the driver simply
    visits several list pages and unions the results. A page linked only by its username comes
    back as ``{kind: "page", id: "", vanity, name, assetId}`` — see :func:`pick_page_profile_id`."""
    return (_DISCOVER_JS.replace("__PRELUDE__", _PRELUDE)
            .replace("__RESERVED__", json.dumps(list(_RESERVED_ROUTES))))


# ---- label tables (Thai + English; substring, case-insensitive) ---------------------------
# Each entry is a control the driver has to find. Thai first — the operator's accounts run a
# Thai UI, and the matcher returns the FIRST hit, so the common case is also the cheapest.
FILE_INPUT_SEL = 'input[type="file"]'
# Facebook mounts several file inputs (avatar, attachments…). Prefer one that declares video.
VIDEO_FILE_INPUT_SEL = 'input[type="file"][accept*="video"]'
CAPTION_BOX_SEL = 'div[role="textbox"][contenteditable="true"]'
DIALOG_SEL = 'div[role="dialog"]'

# The button that opens the file chooser when the composer starts empty.
# ✅ OBSERVED on /reels/create: "Add Video\nor drag and drop" and "Upload video for reel".
# ✅ Thai MEASURED 2026-08-08: the composer reads "เพิ่มวิดีโอ" with an "อัพโหลด" button.
# Note the spelling — Facebook writes "อัพโหลด", not the "อัปโหลด" that used to be guessed here.
# Both are kept: the two spellings are both current Thai and other surfaces may differ.
ADD_VIDEO_LABELS = (
    "add video", "upload video", "เพิ่มวิดีโอ", "อัพโหลด", "อัปโหลด", "รูปภาพ/วิดีโอ", "upload",
    "photo/video",
)
# A GROUP lands on the group page, not a composer — this opens it. The box is a button whose
# label is the "write something" prompt; after clicking it a dialog with the real composer opens.
# ✅ BOTH LANGUAGES MEASURED on a live group 2026-08-08: the entry box reads
# "Write something..." / "เขียนอะไรสักหน่อย....". The Thai guess here was "เขียนอะไรสักอย่าง"
# (สักอย่าง, not สักหน่อย) — close enough to look right in review and wrong enough that the
# group path never opened a composer in Thai at all.
GROUP_COMPOSER_LABELS = (
    "เขียนอะไรสักหน่อย", "เขียนอะไรสักอย่าง", "คุณคิดอะไรอยู่", "เขียนโพสต์", "สร้างโพสต์",
    "write something", "what's on your mind", "create post",
)
# ✅ OBSERVED live mid-post: once a video is attached the add-video control RELABELS itself from
# "Add Video" to "Replace Video". That is the most reliable "the clip is loaded" signal there is
# — better than looking for a <video>, which is NOT inside the composer dialog (checked on a
# live run: the dialog contains Close / Replace Video / Next / Pause video / Mute, and no
# <video> element at all).
# ✅ Thai MEASURED: "แทนที่วิดีโอ" (the guess "เปลี่ยนวิดีโอ" is kept as a second chance only).
# ✅ MEASURED 2026-10-17 on the PAGE composer (a full page, not a dialog): it says "Replace media
# or drag and drop" instead, next to a "Cover" tile.
REPLACE_VIDEO_LABELS = ("replace video", "replace media", "แทนที่วิดีโอ", "เปลี่ยนวิดีโอ")
# ✅ A GROUP has no "Replace video" — its composer instead grows a remove-attachment control and
# an edit-media control once a clip is in. MEASURED in both languages 2026-08-08. This matters
# because the group's Post button is enabled even with NO media (a group post can be text), so
# without these the readiness check answered "ready" the instant the dialog opened and told us
# nothing at all.
ATTACHED_MEDIA_LABELS = (
    "remove post attachment", "edit media", "ลบไฟล์แนบโพสต์", "แก้ไขสื่อ",
)
# Advance through the composer's steps (personal Reels is a 2-3 step wizard).
# ✅ OBSERVED: the advance control is <div role="button"> with BOTH text and aria-label "Next".
# ✅ Thai MEASURED: "ถัดไป".
# ⚠️ AND IT IS A SUBSTRING OF THE FEED'S OWN CONTROL. The reels feed behind the composer has
# "รายการถัดไป" ("next items"); a document-wide substring match on "ถัดไป" clicks THAT and the
# composer never advances — observed while capturing the Thai UI. This is why advance_js scopes
# to composerRoot(); the English word "next" has the same problem with "next items".
NEXT_LABELS = ("ถัดไป", "ต่อไป", "next")
# The terminal action.
# ✅ OBSERVED on the step-2 settings screen of a real staged reel: <div role="button"> with both
# text and aria-label "Post", NOT disabled. "post" already matched, so this table is confirmed
# for the personal surface. (Page/Business Suite still unobserved.)
# ⚠️ "share" WAS in this table and is now deliberately gone. /reels/create renders the composer
# as a DIALOG on top of the live Reels FEED, and the capture shows that feed's own controls in
# the same document: Like · React · Comment · Share, twice over. A document-wide search for
# "share" would have clicked SOMEBODY ELSE'S reel instead of publishing. For the same reason the
# driver scopes this lookup to the open dialog (see post_js) rather than the whole page.
# ✅ Thai MEASURED on the settings screen: the terminal button is aria-label/text "โพสต์".
POST_LABELS = ("เผยแพร่", "โพสต์", "publish", "post")
# ✅ MEASURED 2026-08-10: once a slot is armed the terminal button is no longer "Post" — it reads
# "Schedule" (aria-label and text both). These are kept SEPARATE from POST_LABELS rather than
# merged so the two states cannot be confused in either direction: a publish-now run can never
# click "Schedule", and a scheduled run can never fall back to publishing immediately, which is
# the failure that actually matters — a clip going out now instead of at the operator's slot.
# ✅ Thai MEASURED 2026-08-10: "กำหนดเวลา" (aria-label and text both). "ตั้งเวลา" was the other
# guess and is gone — it never appears, and an unmeasured entry in an exact-match table is just a
# claim nobody checked. Note it does NOT collide with the panel's confirm
# ("กำหนดเวลาเริ่มเป็นภายหลัง") or the mode row ("ตัวเลือกการกำหนดเวลา วันนี้ เวลา 17:45 น.") —
# whole-label matching is what keeps those three apart.
# ✅ MEASURED 2026-10-17: on the PAGE composer (a full page now) the armed terminal reads
# "Schedule Post", while a plain "Schedule" there is the button that OPENS the panel — which is
# why a scheduled post is only ever clicked after the slot has been read back off that bar.
# Thai, same day: "กำหนดเวลาโพสต์" (and its opener is "กำหนดเวลา", the old composer's terminal).
SCHEDULE_POST_LABELS = ("schedule", "กำหนดเวลา", *SCHEDULED_POST_LABELS)
# NOTE: the Business Suite scheduling controls used to live here as a naive "set input.value"
# driver. The Business Suite scheduler is no longer driven at all — a page composes through the
# ordinary reel composer now (see facebook_identity), whose scheduler lives in
# :mod:`facebook_reel_schedule`. What used to be here read every
# field back — because if those fields are NOT plain inputs, the naive version silently did
# nothing and the confirm click published immediately. [[facebook-cdp-page-vs-personal-profile]]

# ---- copyright check (ข้อ 3) --------------------------------------------------------------
# Facebook runs a copyright/rights-manager scan inside the composer. It can hold a Reel for up
# to ~1h. The hold is NOT a failure — the post is queued and usually goes live on its own — so
# the driver must report it as "still processing", never FAILED. These are the phrases the
# composer shows while the scan is running or when it has flagged something.
#
# ⚠️ "CHECKING FOR COPYRIGHTED CONTENT" IS NOT ONE OF THEM, and finding that out took four live
# runs (2026-08-10). It reads exactly like a status and it is a DISCLAIMER: it is on the reel
# composer for every clip, on both the upload and the settings screen, and it does not go away.
# Measured with an AI-generated clip that cannot possibly match anything — 45 seconds of watching,
# still there. (One earlier run appeared to show it vanishing; that was my own text extractor
# losing the region after a re-layout, not the notice clearing. The anomaly was the reading.)
#
# Matching it made every single post report "held for a copyright check" AND spend 45s waiting —
# strictly worse than the bug it replaced, which was a loop that answered CLEAR before the notice
# even mounted and so never observed anything at all. Two opposite bugs, one wrong assumption.
#
# So: the composer offers NO per-clip pending signal that has ever been observed. The entries
# below are what remains, and every one of them is still a guess — kept only because they are
# specific enough not to fire on the standing text. Nothing here should be trusted until a real
# hold is seen in the wild; see _check_copyright, which now logs the composer's text when a post
# fails so the first real one gets captured instead of guessed at.
COPYRIGHT_PENDING_LABELS = (
    "กำลังตรวจสอบลิขสิทธิ์",     # ⚠️ unverified
    "copyright check",            # ⚠️ unverified — NOT "checking for copyrighted content"
    "checking your video",        # ⚠️ unverified
)
# ⚠️ NO HARD BLOCK EXISTS ON THIS SURFACE — settled by publishing one, 2026-08-10, with the
# operator's explicit go-ahead after being told the risk. A reel carrying Billie Jean (Wikipedia's
# public encyclopedic sample, looped over our own footage) was posted to the 0-follower test page.
# Facebook's own words, captured second by second around the click:
#     "Posting"
#     "Your post has successfully been shared with EVERYONE"
#     "Your reel is being processed. We'll let you know when it's ready to view."
#     "Your reel is ready to view. Share with your followers."
# No warning, no dialog, no refusal, at any point. The post was deleted about four minutes later
# and the Page still reads "Fff Page has no issues".
#
# So Meta does not adjudicate music rights in the composer OR at publish — it acts afterwards
# (muting, regional restriction, takedown), which lands on the PUBLISHED post, not on anything
# this driver can read while composing. The table below is therefore still unverified and
# probably unverifiable from here: if a rights action ever shows up, it will show up in the
# read-back of a live post, which is where a future check belongs.
# Kept as-is rather than deleted, because a genuine composer-side refusal (a rights-managed VIDEO
# rather than audio, say) has not been ruled out — only music has.
# A HARD copyright block (match found, post refused). This one IS a failure.
COPYRIGHT_BLOCKED_LABELS = (
    "ละเมิดลิขสิทธิ์",
    "ถูกจำกัด",
    "ไม่สามารถใช้เพลง",
    "copyright match",
    "can't use this audio",
    "cannot use this audio",
    "blocked",
    "restricted",
)


def _js_labels(labels: tuple[str, ...] | list[str]) -> str:
    """Serialise a label table into a JS array literal (lower-cased for the matcher)."""
    return json.dumps([str(x).lower() for x in labels], ensure_ascii=False)


# ---- shared JS helper prelude -------------------------------------------------------------
# Injected at the top of every IIFE below. Deliberately small and dependency-free.
#
# Two details that matter and are easy to get wrong:
#  * PLAIN .click(). A synthetic mousedown before the click makes React's synthetic-event layer
#    treat it as a ghost click and swallow it — the same trap already documented in
#    youtube_publish's _YT_SCHEDULE_JS.
#  * Visibility is checked via getBoundingClientRect, not offsetParent: Facebook's controls sit
#    inside transformed/fixed containers where offsetParent is null while the node is on screen.
_PRELUDE = r"""
var sleep=function(ms){return new Promise(function(r){setTimeout(r,ms);});};
var vis=function(el){
  if(!el) return false;
  var r=el.getBoundingClientRect();
  if(r.width<=0||r.height<=0) return false;
  var s=window.getComputedStyle(el);
  return s.visibility!=='hidden' && s.display!=='none' && s.opacity!=='0';
};
var txt=function(el){
  if(!el) return '';
  var a=el.getAttribute&&(el.getAttribute('aria-label')||'');
  return ((a||'')+' '+(el.innerText||el.textContent||'')).toLowerCase();
};
var hit=function(el,labels){
  var t=txt(el);
  if(!t) return false;
  for(var i=0;i<labels.length;i++){ if(t.indexOf(labels[i])>=0) return true; }
  return false;
};
// WHOLE-LABEL match, for controls where hitting a longer neighbour is not a mistake we can take
// back. ✅ MEASURED 2026-08-10 on a PAGE reel: the settings screen carries a control reading
// "Scheduling options Publish now", which sits BEFORE the real "Post" in DOM order and contains
// the substring "publish". The substring matcher picked it every time, so the driver opened the
// scheduling panel, reported 'clicked', and published nothing — the page's own admin view said
// "You haven't created any reels yet" while the job claimed success. A personal profile cannot
// schedule at all, so that control does not exist there and the personal path had been passing
// for exactly the wrong reason.
// aria-label and text are compared SEPARATELY: the real button carries both ("Post"/"Post"),
// and concatenating them first would make an exact comparison impossible.
var norm=function(s){ return (s||'').replace(/\s+/g,' ').trim().toLowerCase(); };
var hitExact=function(el,labels){
  var a=norm(el.getAttribute&&el.getAttribute('aria-label'));
  var t=norm(el.innerText||el.textContent||'');
  for(var i=0;i<labels.length;i++){
    if((a&&a===labels[i]) || (t&&t===labels[i])) return true;
  }
  return false;
};
// Find a visible, ENABLED control of `role` whose aria-label/text matches any label.
// `exact` compares the whole label instead of searching inside it.
var findCtl=function(role,labels,root,exact){
  var scope=root||document;
  var all=scope.querySelectorAll('[role="'+role+'"]');
  for(var i=0;i<all.length;i++){
    var el=all[i];
    if(!vis(el)) continue;
    if(el.getAttribute('aria-disabled')==='true') continue;
    if(el.disabled) continue;
    if(exact?hitExact(el,labels):hit(el,labels)) return el;
  }
  return null;
};
// Same, but ignores the disabled filter — used to tell "not there yet" from "there but greyed".
var findCtlAny=function(role,labels,root,exact){
  var scope=root||document;
  var all=scope.querySelectorAll('[role="'+role+'"]');
  for(var i=0;i<all.length;i++){
    var el=all[i];
    if(vis(el)&&(exact?hitExact(el,labels):hit(el,labels))) return el;
  }
  return null;
};
// SCOPE. /reels/create renders the composer as a dialog OVER the live Reels feed, and that
// feed's Like/React/Comment/Share controls are in the same document (observed 2026-08-08). Any
// terminal-action lookup must therefore run inside the dialog, never across the page.
var composerDialog=function(){
  // On the PAGE composer the form IS the composer, and nothing laid over it is: the audience
  // picker and the "Scheduling options" strip are dialogs there (measured), and so is anything
  // else Facebook pops over a page. Taken as "the composer", a stray one brought the original
  // "ไม่พบช่องอัปโหลด" back — or, carrying a file input of its own, would have been handed the clip.
  return reelPageComposer() || overlayRoot();
};
// BIGGEST visible dialog, not the last one. "Last in DOM order = topmost" is a guess, and on a
// real group page it picked the wrong element every time: Facebook renders the group composer
// as TWO overlapping dialogs — the real 500x450 body ("Create post … Add to your post … Post")
// and, AFTER it in the DOM, a 500x60 header strip whose aria-label is also "Create post" and
// which contains eleven nodes and no controls. The driver kept resolving to the header, so the
// composer looked permanently empty and the group path could never attach anything.
// Sub-panels (audience, schedule) render INSIDE the person's composer rather than as stacked
// dialogs, so preferring area does not cost us the "topmost" behaviour that mattered elsewhere.
// Off the page composer this IS the composer; on it, this is whatever sits on top (the audience
// step reads its picker here).
var overlayRoot=function(){
  var dlgs=document.querySelectorAll('div[role="dialog"]'), best=null, bestArea=-1;
  for(var i=0;i<dlgs.length;i++){
    if(!vis(dlgs[i])) continue;
    var r=dlgs[i].getBoundingClientRect(), area=r.width*r.height;
    if(area>=bestArea){ bestArea=area; best=dlgs[i]; }   // >= so a later tie still wins
  }
  return best;
};
// THE PAGE COMPOSER IS NOT A DIALOG. ✅ MEASURED 2026-10-17 on the operator's test page, after a
// customer's page posts all failed with "ไม่พบช่องอัปโหลด": acting as a PAGE, /reels/create is a
// FULL PAGE — a <form> under the site banner holding [role=main] → [role=form] → the file input,
// the caption box, Next, and later the settings and Post — with no role=dialog anywhere. Every
// lookup here went through the dialog, so the driver saw "no composer" and waited out its two
// minutes. (As the person, the same URL still opens the old dialog over the Reels feed.)
// Kept to /reels/create on purpose: a group page has a form and a [role=main] too, and off this
// URL "no dialog" must keep meaning "no composer" — see the Messenger warning below.
var reelPageComposer=function(){
  if(String(location.pathname||'').indexOf('/reels/create')!==0) return null;
  var forms=document.querySelectorAll('form'), best=null, bestArea=-1;
  for(var i=0;i<forms.length;i++){
    if(!vis(forms[i]) || !forms[i].querySelector('[role="main"]')) continue;
    var r=forms[i].getBoundingClientRect(), area=r.width*r.height;
    if(area>bestArea){ bestArea=area; best=forms[i]; }
  }
  return best;
};
// READS may fall back to the document; CLICKS must not — see the warning below.
var composerRoot=function(){ return composerDialog() || document; };
// ⚠️ THE FALLBACK IS DANGEROUS FOR ACTIONS, measured on a real group page 2026-08-08:
// with no composer open, composerRoot() is the whole document, and a document-wide match for
// POST_LABELS hit "Actions for this post by <stranger>" — a menu button on somebody else's
// feed post. The same page also carried an open Messenger window whose "Thread composer"
// file input was picked up as if it were the composer's. So anything that CLICKS or ATTACHES
// resolves through composerDialog() and refuses when there is no dialog, rather than acting on
// whatever the feed happens to contain.
var bodyText=function(){ return (document.body?(document.body.innerText||''):'').toLowerCase(); };
var anyText=function(labels){
  var t=bodyText();
  for(var i=0;i<labels.length;i++){ if(t.indexOf(labels[i])>=0) return labels[i]; }
  return '';
};
// Same, but inside a given element. The document-wide version cannot be used for composer state:
// the reels feed behind the dialog has its own words, and "uploading" is a common enough one.
var anyTextIn=function(el,labels){
  if(!el) return '';
  var t=((el.innerText||el.textContent||'')+'').toLowerCase();
  for(var i=0;i<labels.length;i++){ if(t.indexOf(labels[i])>=0) return labels[i]; }
  return '';
};
"""


# ---- open the composer / reach the file input ---------------------------------------------
# The Reel composer sometimes lands already showing a drop zone with a mounted <input type=file>,
# and sometimes needs "เพิ่มวิดีโอ / Add video" clicked first. Click it when present, then report
# whether a video-capable input exists. The DRIVER does the actual attach (DOM.setFileInputFiles);
# JS can't set a file input's files from a non-user gesture.
_OPEN_COMPOSER_JS = r"""
(async function(){
  __PRELUDE__
  var ADD=__ADD__, GROUP=__GROUP__, IS_GROUP=__IS_GROUP__;
  // ⚠️ "IS THERE A FILE INPUT?" IS NOT A SAFE READINESS TEST, and on a group it is actively
  // wrong. Measured on a real group page 2026-08-08: with an open Messenger window and a feed
  // Reels widget, document.querySelector('input[type=file]') already matched TWO inputs that
  // belong to neither the group nor us — one of them inside a "Thread composer", i.e. a private
  // chat. The old code checked for that first, so it returned 'ready' WITHOUT EVER CLICKING the
  // group's "Write something…" box, and the caller then attached the clip to the chat's input.
  // So: the composer DIALOG is the readiness test, and the input is only ever looked for inside
  // it. A stray input elsewhere on the page is now invisible to this driver.
  var inDialog=function(){
    var d=composerDialog();
    return d ? d.querySelector(__ANY_INPUT__) : null;
  };
  if(IS_GROUP){
    // A group lands on its FEED, not a composer. The "write something" box opens the real one.
    for(var g=0; g<4; g++){
      if(inDialog()) return 'ready';
      var gb=findCtl('button',GROUP);
      if(gb){ gb.click(); await sleep(2200); }
      else { await sleep(1200); }
    }
    // The dialog may be up with its media picker still collapsed — fall through and click Add.
  }
  for(var pass=0; pass<4; pass++){
    if(inDialog()) return 'ready';
    // Prefer a control INSIDE the open dialog; the page behind it can carry a same-labelled
    // button that does something else entirely.
    var dlg=composerDialog();
    var b=(dlg?findCtl('button',ADD,dlg):null) || (dlg?null:findCtl('button',ADD));
    if(b){ b.click(); await sleep(1400); continue; }
    await sleep(900);
  }
  if(inDialog()) return 'ready';
  return composerDialog() ? 'no-input' : 'no-composer';
})()
"""


def open_composer_js(target: str = TARGET_PERSONAL) -> str:
    """JS that reveals the composer's file input.

    Resolves 'ready' | 'no-input' (a composer is open but has no input) | 'no-composer' (nothing
    opened at all). The last one used to be reported as 'ready', because the check was a
    document-wide file-input lookup that matched an open chat window's attach control.

    ``target`` matters because a GROUP needs its post dialog opened first — the other two
    surfaces navigate straight into a composer."""
    return (
        _OPEN_COMPOSER_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__ADD__", _js_labels(ADD_VIDEO_LABELS))
        .replace("__GROUP__", _js_labels(GROUP_COMPOSER_LABELS))
        .replace("__IS_GROUP__", "true" if target == TARGET_GROUP else "false")
        .replace("__VIDEO_INPUT__", json.dumps(VIDEO_FILE_INPUT_SEL))
        .replace("__ANY_INPUT__", json.dumps(FILE_INPUT_SEL))
        .replace("__DIALOG__", json.dumps(DIALOG_SEL))
    )


# ---- caption ------------------------------------------------------------------------------
# Facebook's composer uses Lexical. Like YouTube's Polymer boxes, a naive textContent= is
# ignored — the editor state never updates and the text vanishes on the next keystroke. So JS
# only FOCUSES the box; the driver commits the text with a real Input.insertText key event.
_FOCUS_CAPTION_JS = r"""
(function(){
  __PRELUDE__
  var boxes=composerRoot().querySelectorAll(__BOX__);
  for(var i=0;i<boxes.length;i++){
    if(!vis(boxes[i])) continue;
    boxes[i].focus();
    // Put the caret at the end so insertText appends rather than overwriting a placeholder.
    try{
      var r=document.createRange(); r.selectNodeContents(boxes[i]); r.collapse(false);
      var s=window.getSelection(); s.removeAllRanges(); s.addRange(r);
    }catch(e){}
    return true;
  }
  return false;
})()
"""


def focus_caption_js() -> str:
    """JS that focuses the composer's caption box. Resolves true/false."""
    return _FOCUS_CAPTION_JS.replace("__PRELUDE__", _PRELUDE).replace(
        "__BOX__", json.dumps(CAPTION_BOX_SEL)
    )


# ---- leaving the composer -------------------------------------------------------------------
# ✅ MEASURED 2026-10-17 on the page composer: with a clip attached, navigating away raises
# Facebook's "Leave site?" — a beforeunload prompt from four listeners on window — and
# Page.navigate then waits for an answer that never comes. The driver leaves a composer on
# purpose (to read a post back, or to switch the session back to the person after a failure), so
# the page is RELEASED first: the two things a beforeunload listener can do to raise the prompt
# (preventDefault, or setting returnValue) are made no-ops on BeforeUnloadEvent, and the
# property handler is cleared. Verified live: released, the same navigation returns at once with
# no dialog; unreleased, it hung until the prompt was accepted over CDP.
_RELEASE_UNLOAD_JS = r"""
(function(){
  // Marks the document being LEFT, so a slow navigation can be told from an arrived one: the
  // marker is gone exactly when the next document is up (see LEFT_DOCUMENT_GONE_JS).
  try{ window.__tbLeaving=true; }catch(e){}
  try{ window.onbeforeunload=null; }catch(e){}
  try{
    var P=window.BeforeUnloadEvent && BeforeUnloadEvent.prototype;
    if(P){
      Object.defineProperty(P,'returnValue',
        {configurable:true, get:function(){ return ''; }, set:function(v){}});
      P.preventDefault=function(){};
    }
  }catch(e){ return false; }
  return true;
})()
"""


def release_unload_js() -> str:
    """JS that stops the current page from raising a "Leave site?" prompt. true/false."""
    return _RELEASE_UNLOAD_JS


# true once the document release_unload_js() marked has been replaced by the next one.
LEFT_DOCUMENT_GONE_JS = "typeof window.__tbLeaving === 'undefined'"


_CAPTION_BOX_JS = r"""
(function(){
  __PRELUDE__
  var d=composerDialog();
  if(!d) return false;
  var boxes=d.querySelectorAll(__BOX__);
  for(var i=0;i<boxes.length;i++){ if(vis(boxes[i])) return true; }
  return false;
})()
"""


def caption_box_js() -> str:
    """JS: is the composer's caption box on THIS screen? true/false, focuses nothing.

    The page composer shows it on its first screen and the person's dialog only after Next, so
    the driver asks rather than assuming either. Through composerDialog(): with no composer open
    the answer is false, never a comment box elsewhere on the page."""
    return _CAPTION_BOX_JS.replace("__PRELUDE__", _PRELUDE).replace(
        "__BOX__", json.dumps(CAPTION_BOX_SEL)
    )


# ⚠️ SCOPED, and it was not always. This read scanned the whole document and returned the first
# visible box it found — which on a GROUP page is the "Comment as <name>" box sitting under the
# feed, not the composer. So a group post whose caption went in perfectly read back as empty, and
# the driver announced "ใส่แคปชันไม่สำเร็จ" over a post that carried its caption fine (confirmed
# on the live post afterwards). A reel composer has no comment box in front of it, which is why
# the personal surface never showed this. The focus half was already scoped; only the read-back
# was looking somewhere else, so the two disagreed about which box they meant.
_CAPTION_TEXT_JS = r"""
(function(){
  __PRELUDE__
  var boxes=composerRoot().querySelectorAll(__BOX__);
  for(var i=0;i<boxes.length;i++){
    if(vis(boxes[i])) return (boxes[i].innerText||boxes[i].textContent||'');
  }
  return '';
})()
"""


def caption_text_js() -> str:
    """JS that reads back the caption actually committed (proves insertText landed)."""
    return _CAPTION_TEXT_JS.replace("__PRELUDE__", _PRELUDE).replace(
        "__BOX__", json.dumps(CAPTION_BOX_SEL)
    )


# ---- upload progress ----------------------------------------------------------------------
# Attaching the file starts an ingest. The Post button stays disabled until it finishes, so the
# driver waits on THIS rather than on a fixed sleep.
# ✅ MEASURED 2026-08-10 — the composer says this outright while the file is still arriving, and
# the driver was ignoring it. Captured verbatim, two seconds after attaching:
#     "Create reel  Uploading  Video or drag and drop  Next"
# then four seconds later:
#     "Create reel  Replace Video  or drag and drop  Checking for copyrighted content  Next"
# The "Next" button is rendered THE WHOLE TIME, so the NEXT fallback below fired instantly and
# every post has been advancing out of the upload screen mid-upload. It survived because Facebook
# tolerates it — the settings screen waits for the ingest anyway — but it made the ingest wait a
# lie, and it silently defeated any check that needs a finished file (the copyright probe was
# reading a screen the clip had not finished arriving on).
UPLOADING_LABELS = ("uploading", "กำลังอัปโหลด", "กำลังอัพโหลด")

_UPLOAD_READY_JS = r"""
(function(){
  __PRELUDE__
  var root=composerRoot();
  // Facebook saying so beats any inference from which buttons exist.
  if(anyTextIn(root,__UPLOADING__)) return 'uploading';
  // "Replace Video" — the add-video control renames itself once a clip is loaded. Observed on a
  // live run and far more dependable than a <video> lookup: the preview element is NOT inside
  // the dialog, so scoping a querySelector('video') here finds nothing and the wait would burn
  // its whole timeout. (Scoping is still right for everything else — the feed behind the dialog
  // is full of other people's <video>s.)
  if(findCtl('button',__REPLACE__,root)) return 'ready';
  // A group says it differently — see ATTACHED_MEDIA_LABELS.
  if(findCtl('button',__ATTACHED__,root)) return 'ready';
  // Or the wizard has already moved on / the terminal button is live.
  if(findCtl('button',__NEXT__,root)) return 'ready';
  // Exact, for the same reason post_js is: a page's "Scheduling options Publish now" contains
  // "publish", and treating it as the terminal button would call an upload finished while the
  // clip is still ingesting.
  if(findCtl('button',__POST__,root,true)) return 'ready';
  if(findCtlAny('button',__POST__,root,true) || findCtlAny('button',__NEXT__,root)) return 'uploading';
  var p=document.querySelector('[role="progressbar"]');
  if(p) return 'uploading';
  return 'unknown';
})()
"""


def upload_ready_js() -> str:
    """JS that reports ingest state: 'ready' | 'uploading' | 'unknown'."""
    return (
        _UPLOAD_READY_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__UPLOADING__", _js_labels(UPLOADING_LABELS))
        .replace("__REPLACE__", _js_labels(REPLACE_VIDEO_LABELS))
        .replace("__ATTACHED__", _js_labels(ATTACHED_MEDIA_LABELS))
        .replace("__NEXT__", _js_labels(NEXT_LABELS))
        .replace("__POST__", _js_labels(POST_LABELS))
    )


# ---- ข้อ 3: copyright check ----------------------------------------------------------------
# Distinguishes the three states the scan can be in. The driver maps them to:
#   'blocked' → FAILED (a real refusal),
#   'pending' → HELD   (still processing; NOT a failure — recheck later),
#   'clear'   → carry on.
_COPYRIGHT_JS = r"""
(function(){
  __PRELUDE__
  var blocked=anyText(__BLOCKED__);
  if(blocked) return JSON.stringify({state:'blocked', phrase:blocked});
  var pending=anyText(__PENDING__);
  if(pending) return JSON.stringify({state:'pending', phrase:pending});
  return JSON.stringify({state:'clear', phrase:''});
})()
"""


def copyright_js() -> str:
    """JS reporting the copyright-scan state as JSON: {state, phrase}."""
    return (
        _COPYRIGHT_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__BLOCKED__", _js_labels(COPYRIGHT_BLOCKED_LABELS))
        .replace("__PENDING__", _js_labels(COPYRIGHT_PENDING_LABELS))
    )


# ---- advance + post -----------------------------------------------------------------------
# The personal Reel composer is a wizard (ถัดไป → ถัดไป → เผยแพร่); Business Suite is usually
# one screen. Clicking Next when it exists covers both without branching.
_ADVANCE_JS = r"""
(async function(){
  __PRELUDE__
  var clicked=0;
  for(var i=0;i<__MAX__;i++){
    var dlg=composerDialog();
    if(!dlg) break;          // no composer open — never click the feed's "next items"
    var n=findCtl('button',__NEXT__,dlg);
    if(!n) break;
    n.click(); clicked++;
    await sleep(1500);
  }
  return clicked;
})()
"""


# ---- AI label -------------------------------------------------------------------------------
# ✅ OBSERVED on the step-2 settings screen: the row is a <div role="button"> containing a REAL
#   <input role="switch" aria-label="Add AI label" aria-checked="false">
# and clicking the row flips aria-checked to "true". Default is OFF.
#
# Drama posts AI-generated clips and the operator asked for the label to be set, so this is not
# best-effort: the switch is clicked and then READ BACK, and a failure to confirm is reported to
# the caller. Posting AI content unlabelled when the operator asked for it labelled is worse than
# not posting. [[facebook-cdp-page-vs-personal-profile]]
# ✅ Thai MEASURED: the switch's aria-label is exactly "เพิ่มป้าย AI" — NOT the
# "เพิ่มป้ายกำกับ AI" that was guessed here, which never would have matched. The operator
# requires this label ticked, so a miss is not cosmetic.
AI_LABEL_SWITCH_LABELS = ("add ai label", "เพิ่มป้าย ai", "ป้ายกำกับ ai", "เพิ่มป้ายกำกับ ai")

# ✅ MEASURED 2026-10-17 on the PAGE composer: the same row ("Add AI label / We require you to
# label certain realistic content that's made with AI.") holds an <input type=checkbox
# role=switch> whose aria-label is its STATE — "Off", then "On" — so the name has to be read off
# the ROW. The Boost-post row beside it carries an identical "Off" switch, which is why the row is
# matched by its text and the switch is only ever taken from inside that row.
#
# ✅ MEASURED 2026-12-04 on the PAGE composer (Fff), after a customer's post went out with
# "⚠️ ติดป้ายกำกับ AI ไม่สำเร็จ": the row is now itself a
#   <div role="switch" aria-checked aria-labelledby=<title span>> … <input type=checkbox
#   role="switch" aria-checked aria-labelledby=<the same span>>
# — no aria-label on either, and no role=button anywhere around them, so both ways above came up
# empty ("no-switch"). The NAME is what aria-labelledby points at, as a screen reader reads it.
# A click on the row, its text or the input each flips the pair once (measured on all three);
# Boost's row has the identical shape. The person's dialog still names its input by aria-label.
_AI_LABEL_JS = r"""
(async function(){
  __PRELUDE__
  var root=composerRoot();
  var LBL=__LBL__;
  var named=function(s){
    s=(s||'').toLowerCase();
    for(var j=0;j<LBL.length;j++){ if(s.indexOf(LBL[j])>=0) return true; }
    return false;
  };
  var clean=function(s){ return (s||'').replace(/\s+/g,' ').trim(); };
  // The accessible name: aria-labelledby's text wins over aria-label, as ARIA has it — the page
  // composer's old switches said only their state ("Off") in aria-label.
  var nameOf=function(el){
    var ids=(el.getAttribute('aria-labelledby')||'').split(/\s+/), parts=[];
    for(var i=0;i<ids.length;i++){
      var n=ids[i] ? document.getElementById(ids[i]) : null;
      if(n) parts.push(n.innerText||n.textContent||'');
    }
    return clean(parts.join(' ')) || clean(el.getAttribute('aria-label'));
  };
  var SEL='[role="switch"],input[type="checkbox"]';
  // The switches a node holds, a row-switch and its own input counted ONCE (outermost kept).
  var switchesIn=function(node){
    var all=[].slice.call(node.querySelectorAll(SEL));
    return all.filter(function(e){
      for(var j=0;j<all.length;j++){ if(all[j]!==e && all[j].contains(e)) return false; }
      return true;
    });
  };
  var isOn=function(e){ return !!e && (e.getAttribute('aria-checked')==='true' || e.checked===true); };
  var seen=function(){
    return switchesIn(root).slice(0,8).map(function(e){
      var row=e.closest('[role="button"],label');
      return {name: (nameOf(e) || clean(row ? row.innerText : '')).slice(0,60), on: isOn(e)};
    });
  };
  // 1) The switch carries its own name — by aria-label on the person's dialog, by
  //    aria-labelledby on the page composer since 2026-12.
  var sw=null;
  var cands=root.querySelectorAll(SEL);
  for(var i=0;i<cands.length;i++){
    if(named(nameOf(cands[i])) || named(cands[i].getAttribute('aria-label'))){ sw=cands[i]; break; }
  }
  // 2) Otherwise the SMALLEST row naming it that holds exactly ONE switch — never a container
  //    of several rows, which would hand back whichever switch comes first (Boost's, say).
  if(!sw){
    var rows=root.querySelectorAll('[role="button"],[role="switch"],label'), bestLen=1e9;
    for(var k=0;k<rows.length;k++){
      if(!vis(rows[k])) continue;
      var t=clean(rows[k].innerText);
      if(!named(t) || t.length>=bestLen) continue;
      var inner=switchesIn(rows[k]);
      if(rows[k].getAttribute('role')==='switch'){
        if(inner.length>1) continue;
        sw=rows[k];
      } else {
        if(inner.length!==1) continue;
        sw=inner[0];
      }
      bestLen=t.length;
    }
  }
  if(!sw) return JSON.stringify({ok:false, reason:'no-switch', seen:seen()});
  // A row-switch and the input inside it move together; either one reading ON is ON.
  var inp=sw.tagName==='INPUT' ? null : sw.querySelector(SEL);
  var on=function(){ return isOn(sw) || isOn(inp); };
  if(on()) return JSON.stringify({ok:true, already:true});
  // The switch first; then its input, then the clickable row around it (Facebook has wired the
  // handler to each of them at one time or another). Each click is given time to land before
  // the next — a second click on a switch that was only slow would turn it OFF again.
  var targets=[], add=function(el){ if(el && targets.indexOf(el)<0) targets.push(el); };
  add(sw); add(inp); add(sw.parentElement ? sw.parentElement.closest('[role="button"],label') : null);
  for(var a=0; a<targets.length; a++){
    if(on()) return JSON.stringify({ok:true, already:false});
    try{ targets[a].click(); }catch(e){}
    for(var w=0; w<10; w++){
      await sleep(200);
      if(on()) return JSON.stringify({ok:true, already:false});
    }
  }
  return JSON.stringify({ok:false, reason:'did-not-stick', seen:seen()});
})()
"""


def ai_label_js() -> str:
    """JS that turns the "Add AI label" switch ON and CONFIRMS it. Resolves JSON {ok, reason?}."""
    return (
        _AI_LABEL_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__LBL__", _js_labels(AI_LABEL_SWITCH_LABELS))
    )


# ---- audience / visibility ------------------------------------------------------------------
# ✅ OBSERVED. Clicking the "Public / Anyone on or off Facebook" row on step 2 opens a
# "Select audience" panel listing, in order:
#   Public · Friends · Close friends · Don't show to… · Only show to… · Only me · Custom ·
#   <named lists> · [Done]
# The radios themselves carry NO text or aria-label — the label sits in a sibling — so an
# option is selected by clicking the ROW whose text starts with the option name, never the
# radio. Public is already the default (its radio reads aria-checked="true" on arrival).
VISIBILITY_PUBLIC = "public"
VISIBILITY_ONLY_ME = "only_me"
VISIBILITY_FRIENDS = "friends"
_VISIBILITY_LABELS = {
    VISIBILITY_PUBLIC: ("public", "สาธารณะ"),
    VISIBILITY_ONLY_ME: ("only me", "เฉพาะฉัน"),
    VISIBILITY_FRIENDS: ("friends", "เพื่อน"),
}
_VISIBILITY_THAI = {
    VISIBILITY_PUBLIC: "สาธารณะ",
    VISIBILITY_ONLY_ME: "เฉพาะฉัน",
    VISIBILITY_FRIENDS: "เพื่อน",
}


def visibility_label(choice: str) -> str:
    """Thai name for a visibility, for operator-facing messages."""
    return _VISIBILITY_THAI.get(choice, choice)


VISIBILITY_ROW_LABELS = ("anyone on or off", "public", "only me", "friends", "สาธารณะ", "เฉพาะฉัน")
AUDIENCE_DONE_LABELS = ("done", "เสร็จสิ้น", "เสร็จ")

_VISIBILITY_JS = r"""
(async function(){
  __PRELUDE__
  var WANT=__WANT__, OPEN=__OPEN__, DONE=__DONE__;
  var root=composerRoot();
  var current=function(){
    var r=composerRoot();
    var b=findCtlAny('button',OPEN,r);
    return b ? (b.innerText||'').replace(/\s+/g,' ').trim().toLowerCase() : '';
  };
  var wants=function(s){ for(var i=0;i<WANT.length;i++){ if(s.indexOf(WANT[i])>=0) return true; } return false; };
  // WAIT for step 2 to render. Measured on a live run: this step fired ~2s after the Next
  // click and found nothing, while the AI-label step a second later worked fine — the settings
  // screen simply had not mounted yet. Poll instead of assuming.
  var opener=null;
  for(var w=0; w<20; w++){
    root=composerRoot();
    opener=findCtl('button',OPEN,root);
    if(opener) break;
    await sleep(700);
  }
  var before=current();
  if(wants(before)) return JSON.stringify({ok:true, already:true, seen:before.slice(0,60)});
  if(!opener) return JSON.stringify({ok:false, reason:'no-opener', seen:before.slice(0,60)});
  opener.click();
  // POLL FOR THE ROW ITSELF, not for the panel's heading. Waiting for "Select audience" to
  // appear and then searching once was measured to fail: the heading renders before the option
  // rows do, so the search ran against an empty panel and reported 'no-option' for an option
  // that was there a moment later. Reproduced live — the identical search, run by hand four
  // seconds after the click, finds "Only me" in a <label> every time.
  //
  // Three other steps in this driver already made this mistake. Anything waiting on Facebook to
  // render polls for THE THING IT NEEDS, never for a proxy for it.
  var row=null;
  for(var w2=0; w2<25; w2++){
    await sleep(500);
    // The picker: inside the person's composer dialog, but a dialog of its OWN over the page
    // composer (measured 2026-10-17: "Select audience" … Done) — overlayRoot() is both.
    var panel=overlayRoot()||composerRoot();
    var all=panel.querySelectorAll('*'), bestLen=1e9;
    row=null;
    for(var i=0;i<all.length;i++){
      var e=all[i];
      if(!vis(e)) continue;
      var t=(e.innerText||'').replace(/\s+/g,' ').trim().toLowerCase();
      if(!t || t.length>90) continue;                  // a row, never the whole panel
      var ok=false;
      // STARTS-WITH: "Only me" must not match "Only show to...", nor "Friends" "Close friends".
      for(var j=0;j<WANT.length;j++){ if(t.indexOf(WANT[j])===0){ ok=true; break; } }
      if(!ok) continue;
      if(t.length<bestLen){ bestLen=t.length; row=e; } // smallest match = the label itself
    }
    if(row) break;
  }
  if(row){
    // Click the row, not the bare text node's element — Facebook wires the handler upward, and
    // the label is a <label> with the radio as a sibling.
    var clickable=row.closest('[role="radio"],[role="menuitemradio"],[role="button"],label') || row;
    row=clickable;
  }
  // ALWAYS close the panel again, success or not. Measured: a half-finished audience step left
  // "Select audience" open on top, and the caption step then found no textbox and silently
  // posted an empty caption. A step that fails must not leave the composer in a state that
  // breaks the steps after it.
  // Only ever inside the panel: with no picker up on the PAGE composer there is no overlay, and
  // the form's own "Back" would take the whole composer back a step.
  var closePanel=async function(){
    var o=overlayRoot();
    var d=o?findCtl('button',DONE,o):null;
    if(d){ d.click(); await sleep(1500); return; }
    var b=o?findCtl('button',['back','ย้อนกลับ'],o):null;
    if(b){ b.click(); await sleep(1200); return; }
    try{ document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})); }catch(e){}
    await sleep(900);
  };
  if(!row){ await closePanel(); return JSON.stringify({ok:false, reason:'no-option'}); }
  row.click();
  await sleep(1200);
  await closePanel();
  var after=current();
  return JSON.stringify({ok:wants(after), already:false, seen:after.slice(0,60)});
})()
"""


def visibility_js(choice: str) -> str:
    """JS that sets the reel's audience and CONFIRMS it by reading the settings row back.

    Resolves JSON ``{ok, already?, seen, reason?}``. Raises ValueError on an unknown choice so a
    typo can never silently leave the post Public."""
    labels = _VISIBILITY_LABELS.get(choice)
    if not labels:
        raise ValueError(f"unknown facebook visibility: {choice!r}")
    return (
        _VISIBILITY_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__WANT__", _js_labels(labels))
        .replace("__OPEN__", _js_labels(VISIBILITY_ROW_LABELS))
        .replace("__DONE__", _js_labels(AUDIENCE_DONE_LABELS))
    )


def advance_js(max_steps: int = 3) -> str:
    """JS that clicks through the composer's Next steps. Resolves the click count."""
    return (
        _ADVANCE_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__NEXT__", _js_labels(NEXT_LABELS))
        .replace("__MAX__", str(int(max_steps)))
    )


# Clicks the terminal button, waiting for it to ENABLE first. Returns a status string rather
# than a bare bool so the driver can tell "never appeared" from "appeared but stayed disabled"
# — the second means the upload/copyright check is still running and is NOT a failure.
_POST_JS = r"""
(async function(){
  __PRELUDE__
  var deadline=Date.now()+__WAIT_MS__;
  while(Date.now()<deadline){
    // composerDialog(), never composerRoot(): with no dialog open the fallback is the whole
    // document, where "post" matches "Actions for this post by <stranger>" on the feed behind
    // us. Publishing must never be able to click something outside our own composer.
    var root=composerDialog();
    if(!root){ await sleep(1000); continue; }
    // EXACT (the 4th argument). On a page this is the difference between publishing and opening
    // the scheduling panel — see hitExact. FIRST, when given, wins over the rest wherever it sits:
    // on the page composer a bare "Schedule" is the panel's opener and comes before the armed
    // "Schedule Post" in DOM order.
    var FIRST=__FIRST__;
    var b=(FIRST.length?findCtl('button',FIRST,root,true):null) || findCtl('button',__POST__,root,true);
    if(b){ b.click(); return 'clicked'; }
    if(!findCtlAny('button',__POST__,root,true)) { await sleep(1000); continue; }
    await sleep(1000);   // present but disabled — still ingesting/checking
  }
  var last=composerDialog();
  if(!last) return 'no-composer';
  return findCtlAny('button',__POST__,last,true) ? 'disabled' : 'missing';
})()
"""


def post_js(wait_ms: int = 240_000, *, scheduled: bool = False) -> str:
    """JS that clicks the terminal button once enabled. 'clicked' | 'disabled' | 'missing'.

    ``scheduled`` selects "Schedule" instead of "Post" — the button really is a different one,
    and each set excludes the other so neither state can trigger the wrong action. A scheduled
    post tries the page composer's armed terminal (SCHEDULED_POST_LABELS) before anything else."""
    labels = SCHEDULE_POST_LABELS if scheduled else POST_LABELS
    first = SCHEDULED_POST_LABELS if scheduled else ()
    return (
        _POST_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__FIRST__", _js_labels(first))
        .replace("__POST__", _js_labels(labels))
        .replace("__WAIT_MS__", str(int(wait_ms)))
    )


# A SALES POP-UP LAID OVER THE COMPOSER. Seen on a customer's PAGE reel 2026-10-29: right after
# Post, Facebook put up "ช่วยให้ติดต่อคุณได้ง่ายขึ้น — เพิ่มปุ่ม WhatsApp [เพิ่มปุ่ม WhatsApp]
# [ไม่ใช่ตอนนี้]", and the reel did not go until it was answered — thirteen minutes later the clip
# was still in the composer, and the job had said "จับรหัสโพสต์ไม่ได้". Only ever DECLINED: the
# whole-label "not now" is the one answer that adds nothing to the page. A dialog that holds the
# page composer (or a file input — the person's composer) is never touched.
UPSELL_DECLINE_LABELS = ("ไม่ใช่ตอนนี้", "not now")

_DECLINE_UPSELL_JS = r"""
(function(){
  __PRELUDE__
  var composer=reelPageComposer();
  var dlgs=document.querySelectorAll('div[role="dialog"]');
  for(var i=0;i<dlgs.length;i++){
    var d=dlgs[i];
    if(!vis(d)) continue;
    if(composer && (d.contains(composer)||composer.contains(d))) continue;
    if(d.querySelector('input[type="file"]')) continue;
    var b=findCtl('button',__NO__,d,true);
    if(!b) continue;
    var said=((d.innerText||'')+'').replace(/\s+/g,' ').trim().slice(0,160);
    b.click();
    return said||'(dialog)';
  }
  return '';
})()
"""


def decline_upsell_js() -> str:
    """JS that answers a pop-up laid over the composer with its "not now". Returns the pop-up's
    words when it clicked one, '' otherwise."""
    return _DECLINE_UPSELL_JS.replace("__PRELUDE__", _PRELUDE).replace(
        "__NO__", _js_labels(UPSELL_DECLINE_LABELS)
    )


# ---- ข้อ 1: native scheduling -------------------------------------------------------------
# MOVED. The reel composer's schedule driver lives in :mod:`facebook_reel_schedule` — it grew
# from "set two input values" into a full picker driver (native input → typed text → calendar
# grid / time dropdown) that READS EVERY FIELD BACK before confirming. It is kept out of this
# module both for size and because it is the one piece where a wrong guess could publish a clip
# hours early instead of scheduling it. See facebook_cdp.supports_native_schedule for which
# targets can schedule at all (Page only — a personal profile and a group cannot).


# ---- verification (the "100% ถูกต้อง" requirement) ------------------------------------------
# Read a post back in the SAME logged-in session and prove three things at once: the permalink
# resolves to a real post (not a 404/"content isn't available" shell), it carries a video, and
# the owner shown matches the account we posted as. A DOM "success toast" proves none of these
# — see [[post-confirmation-is-dom-signal-not-verified-live]].
# ✅ OBSERVED 2026-08-08. Navigating to a URL Facebook does not serve renders exactly:
#   "This page isn't available
#    The link may be broken, or the page may have been removed. Check to see if the link
#    you're trying to open is correct."
# The first two lines are the stable part and are now matched verbatim. The Thai variants are
# still inferred — the capture ran on an English-rendered session — so they stay as extra
# candidates rather than being trusted alone.
# ✅ OBSERVED 2026-11-04 on a reel opened right after posting, in both languages: "This page isn't
# available at the moment" / "ไม่สามารถดูหน้านี้ได้ในขณะนี้". Unmatched, the Thai page read as a post
# with no video and was waited on for the whole poll.
_NOT_FOUND_LABELS = (
    "this page isn't available",          # ✅ observed
    "the link may be broken",             # ✅ observed
    "ไม่สามารถดูหน้านี้ได้ในขณะนี้",           # ✅ observed
    "this content isn't available",
    "content not found",
    "page not found",
    "ไม่พบเนื้อหา",
    "เนื้อหานี้ไม่พร้อมใช้งาน",
    "ลิงก์นี้อาจใช้งานไม่ได้",
    "หน้านี้ไม่พร้อมใช้งาน",
)

_VERIFY_JS = r"""
(function(){
  __PRELUDE__
  var missing=anyText(__NOTFOUND__);
  if(missing) return JSON.stringify({found:false,reason:'not-found',phrase:missing});
  var hasVideo=!!document.querySelector('video');
  var owner=__OWNER__;
  var ownerOk=true, ownerSeen='';
  if(owner){
    // SCOPE FIRST. This used to take the first a[role="link"] in the whole document, which is
    // the author on a reel permalink and the left NAVIGATION on a group post page — a correct
    // group post read back as authored by "See all" and could never be confirmed (measured
    // 2026-08-10).
    //
    // The tempting repair is to search every link for the owner's name. That is WORSE than the
    // bug: Facebook's own left rail carries the logged-in user's name, so every page would
    // match — including the stranger's post that a wrongly-built link pointed at, which this
    // check is the only thing that caught.
    //
    // So find the POST's own column: walk out from the video and stop at the last ancestor that
    // does NOT yet contain the site chrome. Nav/banner mark where the post ends and Facebook
    // begins, which is a property of the page rather than a level count.
    var col=postColumn(), inDialog=!!col&&col.getAttribute('role')==='dialog';
    // ✅ MEASURED 2026-11-07: Watch keeps the comments in the post's column too, each in its own
    // [role=article] ("Comment by Fff …"), and the post's author link in none.
    var commentsInColumn=inDialog||location.pathname.indexOf('/watch')===0;
    var links=(col||document).querySelectorAll('a[role="link"]');
    var low=owner.toLowerCase();
    for(var i=0;i<links.length && i<60;i++){
      // Our name on a comment says nothing about who wrote the post: a link that resolved to a
      // stranger's post must not pass on that.
      if(commentsInColumn&&links[i].closest('[role="article"]')) continue;
      var t=(links[i].innerText||'').replace(/\s+/g,' ').trim();
      if(!t) continue;
      if(!ownerSeen) ownerSeen=t;
      if(t.toLowerCase().indexOf(low)>=0){ ownerOk=true; ownerSeen=t; break; }
      ownerOk=false;
    }
    if(!ownerSeen) ownerOk=false;
  }
  return JSON.stringify({
    found:true, hasVideo:hasVideo, ownerOk:ownerOk, ownerSeen:ownerSeen,
    url:location.href
  });
})()
"""


def verify_js(owner_name: str = "") -> str:
    """JS that reads a permalink back. Resolves JSON
    {found, reason?, hasVideo, ownerOk, ownerSeen, url}.

    ``owner_name`` (the saved account's display name) is compared against the post's author
    link so a permalink that resolves to somebody ELSE's post can never count as confirmed."""
    return (
        _VERIFY_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__NOTFOUND__", _js_labels(_NOT_FOUND_LABELS))
        .replace("__OWNER__", json.dumps(owner_name or ""))
    )


# ---- post-id extraction from the network tap -----------------------------------------------
# The authoritative id comes from the composer's own create mutation, not the DOM. Facebook
# spells it differently per surface, so accept every shape and take the first that looks like a
# Facebook numeric id. Mirrors cdp_publish's "Method B: the authoritative video id".
_ID_KEYS = (
    "story_fbid",
    "post_id",
    "video_id",
    "creation_story_id",
    "legacy_story_hideable_id",
    "id",
)
# Facebook ids are long numeric strings; "123" style values in unrelated JSON are rejected.
_MIN_ID_DIGITS = 9


def _id_from_story_token(value: object) -> str:
    """Pull the post id out of a base64 ``story_id``.

    MEASURED on the real ComposerStoryCreateMutation response, 2026-08-10. The composer answers:

        {"data":{"story_create":{"story_id":"UzpfSTEwMDAwNDkxMTgyMjc1NTozMzI3NDA5NTQ0MDk5NDA3",
                                 "post_id":null, "story":null, "feed_story_edge":null, ...}}}

    ``post_id`` IS NULL — which is why two real posts came back with no id and no permalink,
    while the id was sitting in ``story_id`` the whole time, base64-encoded as

        S:_I<author id>:<post id>

    The same id appears again in ``logging_token`` (``{"feed_fbids":["…"]}``), so the value is
    cross-checkable rather than a lucky parse."""
    if not isinstance(value, str) or len(value) < 16:
        return ""
    token = value.strip()
    with contextlib.suppress(Exception):
        decoded = base64.b64decode(token + "=" * (-len(token) % 4)).decode("utf-8", "replace")
        # Take the LAST numeric run: the first is the author, the last is the post.
        parts = [p for p in re.split(r"[^0-9]+", decoded) if len(p) >= _MIN_ID_DIGITS]
        if parts:
            return parts[-1]
    return ""


def extract_post_id(payload: object) -> str:
    """PURE (unit-tested): pull a Facebook post/video id out of a create-mutation response.

    Walks the decoded JSON (dict/list, any depth) looking for the id keys above and returns the
    first plausible one. A composite ``"<page>_<post>"`` id is kept whole — that IS the
    permalink-addressable form. Returns '' when nothing convincing is found, so the caller can
    fall back to the DOM-derived id and mark the result UNCONFIRMED rather than inventing one."""
    found: list[str] = []

    def _plausible(v: object) -> str:
        if not isinstance(v, (str, int)):
            return ""
        s = str(v).strip()
        if not s:
            return ""
        if "_" in s:  # "<owner>_<post>" composite
            left, _, right = s.partition("_")
            if left.isdigit() and right.isdigit() and len(right) >= _MIN_ID_DIGITS:
                return s
            return ""
        return s if s.isdigit() and len(s) >= _MIN_ID_DIGITS else ""

    def _walk(node: object, depth: int = 0) -> None:
        if depth > 12 or found:
            return
        if isinstance(node, dict):
            for key in _ID_KEYS:  # preference order, not dict order
                if key in node:
                    got = _plausible(node[key])
                    if got:
                        found.append(got)
                        return
            # ...then the encoded form. Checked AFTER the plain keys so a real post_id still
            # wins, and only here because Facebook returns post_id: null on this mutation.
            for key in ("story_id", "logging_token"):
                if key in node:
                    got = _id_from_story_token(node[key])
                    if got:
                        found.append(got)
                        return
            for value in node.values():
                _walk(value, depth + 1)
                if found:
                    return
        elif isinstance(node, list):
            for value in node[:200]:
                _walk(value, depth + 1)
                if found:
                    return

    _walk(payload)
    return found[0] if found else ""


# ---- comment + pin under a published post (Shopee-mode product link) ------------------------
# After a confirmed post the tab is on the permalink. The driver types ONE comment (the product
# link) and tries to pin it. Nothing here has been measured on a live post yet: the tables below
# are Thai/English guesses to be replaced from ``verify_facebook.py --url <permalink>
# --open-comment-menu`` output. Every builder scopes to ``postColumn()`` — the post's own column,
# located from its <video> the same way verify_js does — because a document-wide textbox search
# on a group page found the FEED's "Comment as <name>" box once already
# [[facebook-group-verify-scope-and-permalink]]. Names are read from innerText, never aria-label
# [[facebook-names-come-from-innertext-not-aria]].
#
# ⚠️ UNVERIFIED — aria-label / aria-placeholder of the comment textbox. "comment as <name>" was
# seen ONCE (English, group page, 2026-08-10) as the box under the feed; the rest is inferred.
# ✅ MEASURED 2026-09-22 on a personal-profile REEL permalink: the box is NOT on the page until
# the Comment control is clicked, and it then carries aria-label AND aria-placeholder
# "Comment as <ชื่อ>". ("write a comment" is the feed-post wording, still unverified here.)
COMMENT_BOX_LABELS = (
    "write a comment", "comment as", "เขียนความคิดเห็น", "แสดงความคิดเห็นในชื่อ",
)
# ✅ MEASURED: aria-label "Comment", and clicking it is REQUIRED on a reel permalink (0 textboxes
# before, 1 after). Exact match only — the same page carries "Comment with a GIF" and "Comment
# with a sticker", which a substring match would hit first.
# ✅ MEASURED 2026-11-02 on a Page reel, English AND Thai: the label now carries the count —
# "Comment, 1 comment" / "ความคิดเห็น, ความคิดเห็น 1 รายการ" — so the match is exact on the part
# BEFORE the first comma (click_comment_control_js). The Thai word is ความคิดเห็น; แสดงความคิดเห็น
# was a guess (it is the box's "แสดงความคิดเห็นในชื่อ …" and the "…ด้วย GIF" neighbour) and is kept
# only for surfaces that may still use it. The reel's comments panel is usually open on arrival
# (box already there); collapsed, this control is the ONLY way to the box — a customer's Page
# reel failed "ไม่พบช่องคอมเมนต์" exactly so.
COMMENT_CONTROL_LABELS = ("comment", "ความคิดเห็น", "แสดงความคิดเห็น")
# ✅ MEASURED: the explicit submit button beside the box. Preferred over Enter when present.
COMMENT_SUBMIT_LABELS = ("post comment", "โพสต์ความคิดเห็น", "ส่งความคิดเห็น")
# ✅ PARTLY MEASURED — the overflow (⋯) button on a comment, revealed on hover. On SOMEBODY
# ELSE'S comment (on our own reel) it is "Hide or report this"; the wording on OUR OWN comment
# is still ⚠️ UNVERIFIED, so the older guesses stay in the table.
COMMENT_MENU_LABELS = (
    "hide or report this", "edit or delete this", "more options",
    "ซ่อนหรือรายงาน", "แก้ไขหรือลบ", "ตัวเลือกเพิ่มเติม",
)
# ⚠️ UNVERIFIED on desktop — and the live evidence says it may not exist there at all: on a
# personal-profile REEL the comment menu held ONLY "Hide comment" / "Report comment", matching
# Meta help 978841523812074 ("not available on computer"). Kept because the wording would still
# be right on a surface that does offer it (a Page/group POST), and a missing Pin is reported as
# "commented but not pinned", never as an error. Exact match only, UNPIN checked FIRST.
PIN_COMMENT_LABELS = ("pin comment", "ปักหมุดความคิดเห็น")
UNPIN_COMMENT_LABELS = ("unpin comment", "เลิกปักหมุดความคิดเห็น")
# ⚠️ UNVERIFIED — text Facebook renders inside a pinned comment's block.
PINNED_BADGE_LABELS = ("pinned by", "pinned", "ปักหมุดโดย", "ปักหมุดแล้ว")

# Extra helpers for the comment IIFEs, on top of _PRELUDE.
_POST_COLUMN_HELPERS = r"""
// THE POST'S OWN COLUMN — the same walk verify_js does: out from the <video> until the next
// ancestor would contain the site chrome. Everything below searches inside this, never the
// document, so the feed / left rail / Messenger can never be mistaken for the post.
// ✅ MEASURED 2026-11-04: a group permalink opens the post in a dialog over the group's page, last
// in the document. The first <video> is then the Stories tray ("Create story"), and even from the
// right video the walk ends short of the box in the dialog's footer: the dialog IS the column.
var postColumn=function(){
  var shown=document.querySelectorAll('[role="dialog"] video');
  for(var d=0;d<shown.length;d++){
    if(vis(shown[d])) return shown[d].closest('[role="dialog"]');
  }
  var scope=document.querySelector('video'), best=null;
  for(var k=0;k<24&&scope;k++){
    if(scope.tagName==='BODY') break;
    if(scope.querySelector('[role="navigation"],[role="banner"]')) break;
    best=scope; scope=scope.parentElement;
  }
  return best;
};
var inTextbox=function(el){ return !!(el && el.closest && el.closest('[role="textbox"]')); };
var firstLine=function(s){ return norm(String(s||'').split('\n')[0]); };
// hitExact plus the FIRST LINE of the text: a menu item may carry a description under its
// label ("Pin comment\nShow this at the top"), which is still a whole label, not a substring.
var hitExactLine=function(el,labels){
  if(hitExact(el,labels)) return true;
  var t=firstLine(el.innerText||el.textContent||'');
  for(var i=0;i<labels.length;i++){ if(t&&t===labels[i]) return true; }
  return false;
};
// A COMMENT BLOCK around a text hit: walk up until an ancestor holds an author link, stopping
// short of the column itself. role=article is what Facebook wraps comments in (⚠️ unverified).
var commentBlock=function(el,col){
  var n=el;
  for(var k=0;k<12&&n&&n!==col;k++){
    if(n.getAttribute&&n.getAttribute('role')==='article') return n;
    if(n.querySelector&&n.querySelector('a[role="link"]')) return n;
    n=n.parentElement;
  }
  return null;
};
// Author = innerText of the block's first a[role=link]. NEVER aria-label.
var authorOf=function(block){
  var a=block?block.querySelector('a[role="link"]'):null;
  return a?norm(a.innerText||''):'';
};
// Emoji never decide a text match. ✅ MEASURED 2026-11-17 on a real reel: Facebook draws a
// comment's emoji as a picture, which innerText leaves out — our "ทดสอบ 👉 https://…" read back
// as "ทดสอบ https://…" and was never found, though it was under the post. A seller's own emoji in
// a product name does the same. So both sides drop them before comparing (dropped, not spaced:
// "ครีม🔥กันแดด" reads back as "ครีมกันแดด").
var EMOJI=/\p{Extended_Pictographic}|[\u{1F1E6}-\u{1F1FF}\u{1F3FB}-\u{1F3FF}\u{FE0F}\u{200D}\u{20E3}]/gu;
var bare=function(s){ return norm(String(s||'').replace(EMOJI,'')); };
// OUR comment: the smallest visible node in the column whose text contains NEEDLE, outside any
// textbox, inside a block that has no <video> (so the post body cannot match) and whose author
// starts with OWNER. Returns the block, or null.
var ownBlock=function(needle,owner){
  var col=postColumn(); if(!col) return null;
  var p=bare(needle), o=norm(owner);
  if(!p) return null;
  var all=col.querySelectorAll('div,span'), best=null, bestLen=1e9;
  for(var i=0;i<all.length&&i<8000;i++){
    var e=all[i];
    if(!vis(e)||inTextbox(e)) continue;
    var t=bare(e.innerText||'');
    if(!t||t.indexOf(p)<0||t.length>p.length+600||t.length>=bestLen) continue;
    var b=commentBlock(e,col);
    if(!b||b.querySelector('video')) continue;
    if(o&&authorOf(b).indexOf(o)!==0) continue;
    best=b; bestLen=t.length;
  }
  return best;
};
var centre=function(el){
  var r=el.getBoundingClientRect();
  return {ok:true, x:Math.round(r.left+r.width/2), y:Math.round(r.top+r.height/2)};
};
var visibleMenus=function(){
  var m=document.querySelectorAll('[role="menu"]'), n=0;
  for(var i=0;i<m.length;i++){ if(vis(m[i])) n++; }
  return n;
};
// A comment Facebook has NOT taken yet. ✅ MEASURED 2026-11-17 on a real Page reel: while it reads
// "Posting…" every link in it carries comment_id=client:<uuid>, an id the page made up; about four
// seconds later Facebook's own ids replace it (a base64 "comment:…" one, and the timestamp's
// number). The id, not the word, so it holds in every language. Without one it was counted as up
// the moment it was drawn — before Facebook could still refuse it.
var pending=function(block){
  var art=block.closest('[role="article"]')||block;
  var as=art.querySelectorAll('a[href*="comment_id="]');
  for(var i=0;i<as.length;i++){
    var h=(as[i].getAttribute('href')||'').toLowerCase();
    if(h.indexOf('comment_id=client%3a')>=0||h.indexOf('comment_id=client:')>=0) return true;
  }
  return false;
};
"""
_COMMENT_PRELUDE = _PRELUDE + _POST_COLUMN_HELPERS

# Is the product link already under the post, authored by us? Then nothing is typed at all.
_EXISTING_LINK_COMMENT_JS = r"""
(function(){
  __PRELUDE__
  var LINK=__LINK__, OWNER=__OWNER__;
  var col=postColumn(); if(!col||!LINK) return false;
  var low=LINK.toLowerCase(), o=norm(OWNER);
  var cands=col.querySelectorAll('a[href],div,span');
  for(var i=0;i<cands.length&&i<8000;i++){
    var e=cands[i];
    if(!vis(e)||inTextbox(e)) continue;
    var href=(e.getAttribute&&e.getAttribute('href')||'').toLowerCase();
    var t=norm(e.innerText||'');
    if(href.indexOf(low)<0 && t.indexOf(low)<0) continue;
    if(t.length>low.length+600) continue;             // a container, not the comment
    var b=commentBlock(e,col);
    if(!b||b.querySelector('video')) continue;        // the post body is not a comment
    if(o&&authorOf(b).indexOf(o)!==0) continue;
    return true;
  }
  return false;
})()
"""


def existing_link_comment_js(link: str, owner_name: str = "") -> str:
    """JS: true when a comment by ``owner_name`` containing ``link`` is already under the post.

    The duplicate guard runs BEFORE anything is typed, so a retried job can never stack a second
    link comment on a post that already has one."""
    return (
        _EXISTING_LINK_COMMENT_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__LINK__", json.dumps(link or ""))
        .replace("__OWNER__", json.dumps(owner_name or ""))
    )


_FOCUS_COMMENT_BOX_JS = r"""
(function(){
  __PRELUDE__
  var LBL=__LBL__;
  var col=postColumn(); if(!col) return 'no-column';
  var boxes=col.querySelectorAll(__BOX__), seen=[], pick=null;
  for(var i=0;i<boxes.length;i++){
    var b=boxes[i];
    if(!vis(b)) continue;
    seen.push(b);
    var lab=((b.getAttribute('aria-label')||'')+' '+(b.getAttribute('aria-placeholder')||'')+' '+
             (b.innerText||'')).toLowerCase();
    for(var j=0;j<LBL.length;j++){ if(lab.indexOf(LBL[j])>=0){ pick=b; break; } }
    if(pick) break;
  }
  // No labelled box, but exactly one editable in the post column: on a permalink page that can
  // only be the comment box (the composer is not on this page). Two or more → refuse to guess.
  var how='focused';
  if(!pick){ if(seen.length===1){ pick=seen[0]; how='focused-unlabelled'; } else return 'no-box'; }
  pick.focus();
  try{
    var r=document.createRange(); r.selectNodeContents(pick); r.collapse(false);
    var s=window.getSelection(); s.removeAllRanges(); s.addRange(r);
  }catch(e){}
  return how;
})()
"""


def focus_comment_box_js() -> str:
    """JS that focuses the post's comment box (caret at the end, for Input.insertText).

    Resolves 'focused' | 'focused-unlabelled' | 'no-box' | 'no-column'."""
    return (
        _FOCUS_COMMENT_BOX_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__LBL__", _js_labels(COMMENT_BOX_LABELS))
        .replace("__BOX__", json.dumps(CAPTION_BOX_SEL))
    )


_CLICK_COMMENT_CONTROL_JS = r"""
(function(){
  __PRELUDE__
  var LBL=__LBL__;
  var col=postColumn(); if(!col) return JSON.stringify({ok:false, why:'no-column'});
  // EXACT. "comment" is inside "12 comments", "Comment as …" and every comment's own text. The
  // whole label, or its head before the first comma: the control reads "Comment, 1 comment" now
  // (measured). "Comment with a GIF" has no comma, so it can never pass as "comment".
  var head=function(el){ return norm((el.getAttribute('aria-label')||'').split(',')[0]); };
  // And THIS post's control. The reel viewer keeps the next reels — each with its own "Comment,
  // N comments" — in the same column; measured, a control's nearest ancestor holding a <video>
  // holds exactly one: its own reel's. Another reel's control opens THAT reel's box, and the link
  // would go under a stranger's post: no control of ours means no click at all. "Exactly one" is
  // the guard for a neighbour whose own <video> has not mounted — its nearest video-holder is a
  // container of several reels, and that is no proof of ownership.
  var postVideo=col.querySelector('video');
  var ownsPost=function(el){
    for(var n=el; n && n!==col.parentElement; n=n.parentElement){
      var v=n.querySelectorAll?n.querySelectorAll('video'):[];
      if(v.length) return v.length===1 && v[0]===postVideo;
    }
    return false;
  };
  var all=col.querySelectorAll('[role="button"]'), b=null;
  for(var i=0;i<all.length&&!b;i++){
    var el=all[i];
    if(!vis(el)||el.getAttribute('aria-disabled')==='true'||el.disabled) continue;
    if((hitExact(el,LBL)||LBL.indexOf(head(el))>=0) && ownsPost(el)) b=el;
  }
  if(!b) return JSON.stringify({ok:false, why:'no-control'});
  return JSON.stringify(centre(b));
})()
"""


def click_comment_control_js() -> str:
    """JS locating the post's "Comment" control (exact label) — resolves JSON ``{ok, x, y}``.

    The driver clicks the point with a real mouse event; a JS .click() on Facebook's controls is
    swallowed as a ghost click often enough that the pointer path is the dependable one."""
    return (
        _CLICK_COMMENT_CONTROL_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__LBL__", _js_labels(COMMENT_CONTROL_LABELS))
    )


_SUBMIT_COMMENT_JS = r"""
(function(){
  __PRELUDE__
  var LBL=__LBL__;
  var col=postColumn(); if(!col) return JSON.stringify({ok:false, why:'no-column'});
  // EXACT, and only when it is actually enabled: Facebook renders "Post comment" greyed out
  // (aria-disabled) until the box has text, and clicking it then does nothing while the caller
  // believes the comment was sent.
  var b=findCtl('button',LBL,col,true);
  if(!b) return JSON.stringify({ok:false, why:'no-button'});
  if(b.getAttribute('aria-disabled')==='true'||b.disabled)
    return JSON.stringify({ok:false, why:'disabled'});
  return JSON.stringify(centre(b));
})()
"""


def submit_comment_js() -> str:
    """JS locating the comment box's own "Post comment" button — resolves ``{ok, x, y}``.

    ✅ MEASURED 2026-09-22 on a reel permalink (aria-label "Post comment"). The driver clicks
    the point and only presses Enter when this resolves ``ok:false``, so a comment is submitted
    exactly once either way."""
    return (
        _SUBMIT_COMMENT_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__LBL__", _js_labels(COMMENT_SUBMIT_LABELS))
    )


_COMMENT_BOX_TEXT_JS = r"""
(function(){
  __PRELUDE__
  var col=postColumn(); if(!col) return '';
  var boxes=col.querySelectorAll(__BOX__);
  var active=document.activeElement;
  for(var i=0;i<boxes.length;i++){
    if(vis(boxes[i]) && (boxes[i]===active || boxes[i].contains(active)))
      return (boxes[i].innerText||boxes[i].textContent||'');
  }
  for(var j=0;j<boxes.length;j++){
    if(vis(boxes[j])) return (boxes[j].innerText||boxes[j].textContent||'');
  }
  return '';
})()
"""


def comment_box_text_js() -> str:
    """JS reading back what the comment box holds (proves Input.insertText landed)."""
    return (
        _COMMENT_BOX_TEXT_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__BOX__", json.dumps(CAPTION_BOX_SEL))
    )


_COMMENT_LANDED_JS = r"""
(function(){
  __PRELUDE__
  var PREFIX=__PREFIX__, OWNER=__OWNER__;
  var own=ownBlock(PREFIX,OWNER), waiting=!!own&&pending(own);
  var landed=!!own&&!waiting;
  var col=postColumn(), boxCleared=true;
  if(col){
    var boxes=col.querySelectorAll(__BOX__), p=norm(PREFIX);
    for(var i=0;i<boxes.length;i++){
      if(vis(boxes[i]) && p && norm(boxes[i].innerText||'').indexOf(p)>=0){ boxCleared=false; break; }
    }
  }
  return JSON.stringify({landed:landed, pending:waiting, boxCleared:boxCleared});
})()
"""


def comment_landed_js(prefix: str, owner_name: str = "") -> str:
    """JS: is OUR comment (text starts with ``prefix``, emoji aside; author ``owner_name``) under
    the post AND taken by Facebook? Resolves JSON ``{landed, pending, boxCleared}`` — ``pending``
    is our comment still drawn with the page's own temporary id ("Posting…"), which is not
    ``landed``: Facebook can still refuse it."""
    return (
        _COMMENT_LANDED_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__PREFIX__", json.dumps(prefix or ""))
        .replace("__OWNER__", json.dumps(owner_name or ""))
        .replace("__BOX__", json.dumps(CAPTION_BOX_SEL))
    )


_OWN_COMMENT_RECT_JS = r"""
(function(){
  __PRELUDE__
  var b=ownBlock(__PREFIX__,__OWNER__);
  if(!b) return JSON.stringify({ok:false});
  return JSON.stringify(centre(b));
})()
"""


def own_comment_rect_js(prefix: str, owner_name: str = "") -> str:
    """JS: the centre of our own comment block, for the hover that reveals its overflow button.
    Resolves JSON ``{ok, x, y}``."""
    return (
        _OWN_COMMENT_RECT_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__PREFIX__", json.dumps(prefix or ""))
        .replace("__OWNER__", json.dumps(owner_name or ""))
    )


_OWN_COMMENT_MENU_BUTTON_JS = r"""
(function(){
  __PRELUDE__
  var LBL=__LBL__;
  var b=ownBlock(__PREFIX__,__OWNER__);
  if(!b) return JSON.stringify({ok:false, why:'no-comment'});
  // aria-label only, and only INSIDE our comment: the post's own "Actions for this post" and
  // every other comment's overflow are the same control with the same label.
  var btns=b.querySelectorAll('[role="button"]');
  for(var i=0;i<btns.length;i++){
    var el=btns[i];
    if(!vis(el)) continue;
    var a=(el.getAttribute('aria-label')||'').toLowerCase();
    for(var j=0;j<LBL.length;j++){
      if(a.indexOf(LBL[j])>=0){ var c=centre(el); c.menus=visibleMenus(); return JSON.stringify(c); }
    }
  }
  return JSON.stringify({ok:false, why:'no-button', menus:visibleMenus()});
})()
"""


def own_comment_menu_button_js(prefix: str, owner_name: str = "") -> str:
    """JS: the overflow (⋯) button inside our own comment. Resolves JSON ``{ok, x, y, menus}``
    where ``menus`` counts the menus already open, so the pin step can tell a menu it opened
    from one that was there before."""
    return (
        _OWN_COMMENT_MENU_BUTTON_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__LBL__", _js_labels(COMMENT_MENU_LABELS))
        .replace("__PREFIX__", json.dumps(prefix or ""))
        .replace("__OWNER__", json.dumps(owner_name or ""))
    )


# Menus are PORTALS (rendered at the document root), so this is the one comment lookup that is
# document-wide — and that is exactly why it matches whole labels only and checks UNPIN first.
_PIN_MENUITEM_JS = r"""
(function(){
  __PRELUDE__
  var PIN=__PIN__, UNPIN=__UNPIN__, BEFORE=__BEFORE__;
  if(visibleMenus()<=BEFORE) return 'no-menu';
  // ✅ MEASURED 2026-09-22: a comment's own menu renders its entries as role="button" INSIDE the
  // [role=menu], not as role="menuitem" (the Page-reel menu was literally Edit | Delete as two
  // buttons). Searching menuitem alone found nothing on a real menu, so both roles are read —
  // scoped to an open menu so a page full of buttons can never match.
  var items=[], menus=document.querySelectorAll('[role="menu"]'), m, j;
  for(m=0;m<menus.length;m++){
    if(!vis(menus[m])) continue;
    var kids=menus[m].querySelectorAll('[role="menuitem"],[role="button"]');
    for(j=0;j<kids.length;j++) items.push(kids[j]);
  }
  var i;
  for(i=0;i<items.length;i++){ if(vis(items[i]) && hitExactLine(items[i],UNPIN)) return 'unpin-present'; }
  for(i=0;i<items.length;i++){
    if(vis(items[i]) && hitExactLine(items[i],PIN)){ items[i].click(); return 'clicked'; }
  }
  return 'missing';
})()
"""


def pin_menuitem_js(menus_before: int = 0) -> str:
    """JS that clicks "Pin comment" in the menu OUR click opened.

    Resolves 'clicked' | 'unpin-present' (already pinned — nothing clicked) | 'missing' (a new
    menu is open but has no pin item) | 'no-menu' (no menu beyond the ``menus_before`` that were
    already open, keep polling)."""
    return (
        _PIN_MENUITEM_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__PIN__", _js_labels(PIN_COMMENT_LABELS))
        .replace("__UNPIN__", _js_labels(UNPIN_COMMENT_LABELS))
        .replace("__BEFORE__", str(int(menus_before)))
    )


_PINNED_BADGE_JS = r"""
(function(){
  __PRELUDE__
  var b=ownBlock(__PREFIX__,__OWNER__);
  if(!b) return false;
  return !!anyTextIn(b,__LBL__);
})()
"""


def pinned_badge_js(prefix: str, owner_name: str = "") -> str:
    """JS: does our comment block now carry a "Pinned" badge? Resolves true/false."""
    return (
        _PINNED_BADGE_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__LBL__", _js_labels(PINNED_BADGE_LABELS))
        .replace("__PREFIX__", json.dumps(prefix or ""))
        .replace("__OWNER__", json.dumps(owner_name or ""))
    )


# PROBE ONLY. Opens the overflow menu of the FIRST comment in the post column so probe_js can
# record the real menu-item labels ("Pin comment" / "ปักหมุดความคิดเห็น" / …). Never used by a
# publish run — it does not know whose comment it is opening.
_OPEN_FIRST_COMMENT_MENU_JS = r"""
(async function(){
  __PRELUDE__
  var LBL=__LBL__;
  var col=postColumn(); if(!col) return JSON.stringify({ok:false, why:'no-column'});
  var btns=col.querySelectorAll('[role="button"]'), labels=[];
  for(var i=0;i<btns.length;i++){
    var el=btns[i];
    var a=(el.getAttribute('aria-label')||'');
    if(a) labels.push(a.slice(0,60));
    if(!vis(el)) continue;
    var low=a.toLowerCase(), ok=false;
    for(var j=0;j<LBL.length;j++){ if(low.indexOf(LBL[j])>=0){ ok=true; break; } }
    if(!ok) continue;
    el.click();
    await sleep(1200);
    return JSON.stringify({ok:true, clicked:a, menus:visibleMenus()});
  }
  return JSON.stringify({ok:false, why:'no-button', buttonLabels:labels.slice(0,60)});
})()
"""


def open_first_comment_menu_js() -> str:
    """JS (probe only) that opens the first comment overflow menu it can find, so the menu
    items land in the probe dump. Resolves JSON ``{ok, clicked?, menus?, buttonLabels?}``."""
    return (
        _OPEN_FIRST_COMMENT_MENU_JS.replace("__PRELUDE__", _COMMENT_PRELUDE)
        .replace("__LBL__", _js_labels(COMMENT_MENU_LABELS))
    )


# ---- probe (how the selectors above get VERIFIED) ------------------------------------------
# Dumps every candidate control from a live composer so the label tables can be replaced with
# real values. This is the tool that turns this file from "structural guess" into "verified".
# Run via ``app/verify_facebook.py`` (which calls FacebookCdpPublish.probe); it writes JSON
# the operator can hand back.
_PROBE_JS = r"""
(function(){
  __PRELUDE__
  var out={url:location.href, title:document.title, controls:[], inputs:[], textboxes:[], dialogs:0};
  // 'combobox' matters: the reel composer's schedule date/time are comboboxes, and a probe
  // that omits the role reports "no schedule fields" for a scheduler that is right there.
  var roles=['button','textbox','dialog','radio','switch','menuitem','tab','combobox','option'];
  for(var r=0;r<roles.length;r++){
    var all=document.querySelectorAll('[role="'+roles[r]+'"]');
    for(var i=0;i<all.length && out.controls.length<300;i++){
      var el=all[i];
      if(!vis(el)) continue;
      out.controls.push({
        role:roles[r],
        label:(el.getAttribute('aria-label')||''),
        text:((el.innerText||'').trim().slice(0,80)),
        disabled:(el.getAttribute('aria-disabled')==='true'||!!el.disabled),
        tag:el.tagName.toLowerCase()
      });
    }
  }
  var ins=document.querySelectorAll('input');
  for(var k=0;k<ins.length && out.inputs.length<80;k++){
    out.inputs.push({
      type:(ins[k].type||''), accept:(ins[k].getAttribute('accept')||''),
      label:(ins[k].getAttribute('aria-label')||''), placeholder:(ins[k].placeholder||''),
      name:(ins[k].name||''), visible:vis(ins[k])
    });
  }
  var tb=document.querySelectorAll(__BOX__);
  for(var m=0;m<tb.length && m<20;m++){
    // aria-placeholder too: a comment box's "Write a comment…" may live there, not in aria-label.
    out.textboxes.push({visible:vis(tb[m]), label:(tb[m].getAttribute('aria-label')||''),
                        placeholder:(tb[m].getAttribute('aria-placeholder')||''),
                        text:((tb[m].innerText||'').trim().slice(0,60))});
  }
  out.dialogs=document.querySelectorAll(__DIALOG__).length;
  out.bodyHead=(document.body?(document.body.innerText||'').slice(0,1500):'');
  return JSON.stringify(out);
})()
"""


def probe_js() -> str:
    """JS that dumps every visible control on the current composer as JSON.

    The output is what replaces the guessed label tables in this module with verified ones:
    every ``role`` + ``aria-label`` + visible text, which file inputs exist (and their
    ``accept``), which textboxes are mounted, and the first 1.5k of body text (so the Thai
    wording of the copyright notice can be read off a real run)."""
    return (
        _PROBE_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__BOX__", json.dumps(CAPTION_BOX_SEL))
        .replace("__DIALOG__", json.dumps(DIALOG_SEL))
    )


# ---- attaching, scoped ----------------------------------------------------------------------
_MARK_INPUT_JS = r"""
(function(){
  __PRELUDE__
  var d=composerDialog();
  if(!d) return 'no-composer';
  var el=d.querySelector(__VIDEO_INPUT__) || d.querySelector(__ANY_INPUT__);
  if(!el) return 'no-input';
  el.setAttribute(__ATTR__, '1');
  return 'marked';
})()
"""


def mark_composer_input_js(attr: str) -> str:
    """JS that tags the composer's OWN file input with ``attr``. 'marked' | 'no-input' |
    'no-composer'.

    Exists because DOM.querySelector from the driver searches the whole document, and a real
    group page had two file inputs that were not ours — one of them a Messenger thread's. Tagging
    the right node in JS (where the dialog is known) and then querying the tag is the only way to
    hand CDP a node that is provably inside our composer."""
    return (
        _MARK_INPUT_JS.replace("__PRELUDE__", _PRELUDE)
        .replace("__VIDEO_INPUT__", json.dumps(VIDEO_FILE_INPUT_SEL))
        .replace("__ANY_INPUT__", json.dumps(FILE_INPUT_SEL))
        .replace("__ATTR__", json.dumps(attr))
    )


_SCOPE_JS = r"""
(function(){
  __PRELUDE__
  var d=composerDialog();
  if(!d) return 'none';
  var r=d.getBoundingClientRect();
  return (d.getAttribute('role')||d.tagName.toLowerCase())
    +' '+Math.round(r.width)+'x'+Math.round(r.height)
    +' label='+(d.getAttribute('aria-label')||'')
    +' inputs='+d.querySelectorAll('input[type="file"]').length
    +' text='+((d.innerText||'').replace(/\s+/g,' ').trim().slice(0,300));
})()
"""


def composer_scope_js() -> str:
    """JS naming the element every composer lookup is scoped to — for the failure report. A post
    that fails because the driver scoped itself to the wrong element (a header strip, a pane
    that misses the Post button) looks, from the error alone, like a missing selector."""
    return _SCOPE_JS.replace("__PRELUDE__", _PRELUDE)
