"""Sanitise operator-facing TikTok text — two policies for two audiences.

The Shop product / cart name (the "Product name" CTA) and any on-video headline text must carry
NO emoji and NO decorative "special characters" (sparkles / fire / stars / hearts / arrows /
tildes / trademark signs) — an emoji garbles when the image model draws it, and a product name
should read clean. :func:`strip_special_chars` enforces that: ordinary punctuation a Thai selling
caption needs (``. , ! ? % - / ( ) :`` ...) and currency signs (baht / dollar / euro) are KEPT so
the copy still reads naturally — e.g. "ลด 50%" survives intact. [[tiktok-no-emoji-special-chars]]

The TikTok post CAPTION is the opposite: the operator wants it emoji-rich and scroll-stopping
(2026-07-25), so it is cleaned with :func:`sanitize_caption`, which KEEPS emoji/symbols and only
drops raw control code points. The caption is never drawn on the video (no ``CAPTION_PLACEHOLDER``),
so its emoji never reach the image model. [[tiktok-caption-emoji-allowed]]

Both are HARD backstops that run on the FINAL text right before it is typed into TikTok — so an
emoji the writer LLM wrote anyway (or one an operator pasted) is handled deterministically,
mirroring how ``clean_hashtags`` guarantees tag cleanliness regardless of the model output.

Pure and side-effect free, so it unit-tests without a network.
"""
from __future__ import annotations

import re
import unicodedata

# Emoji "glue" code points that don't classify as a Symbol on their own but exist only to
# build emoji sequences — ZWJ, the text/emoji variation selectors, the combining keycap.
# Dropped outright so no invisible fragment survives once its pictograph is removed.
_EMOJI_GLUE = frozenset({
    chr(0x200D),   # ZERO WIDTH JOINER (stitches multi-part emoji)
    chr(0xFE0E),   # VARIATION SELECTOR-15 (text presentation)
    chr(0xFE0F),   # VARIATION SELECTOR-16 (emoji presentation)
    chr(0x20E3),   # COMBINING ENCLOSING KEYCAP (box behind keycap emoji)
})

# Unicode general-category first letters we KEEP: Letter, Mark (Thai vowels/tone marks —
# dropping these would corrupt Thai words), Number, Punctuation. Symbols (S*) are dropped
# EXCEPT currency (Sc, handled below); Control/format (C*) and non-whitespace separators go.
_KEPT_CATEGORY_HEADS = frozenset("LMNP")

# Collapse runs of horizontal whitespace (space/tab/NBSP/...) left behind after a symbol is
# removed — but never newlines, so a multi-line caption stays multi-line.
_H_WS_RUN_RE = re.compile(r"[^\S\n]{2,}")


def _is_kept(ch: str) -> bool:
    """True for a character allowed in caption / product-name text: any whitespace, letters,
    Thai marks, digits, punctuation and currency signs. Emoji + decorative symbols and
    control/format code points are dropped."""
    if ch.isspace():
        return True
    if ch in _EMOJI_GLUE:
        return False
    cat = unicodedata.category(ch)
    return cat[0] in _KEPT_CATEGORY_HEADS or cat == "Sc"


def strip_special_chars(text: str) -> str:
    """Return ``text`` with emoji and decorative special characters removed, keeping ordinary
    punctuation, letters (incl. Thai marks), digits, currency and spacing.

    Collapses the horizontal-whitespace runs a removal leaves behind (newlines preserved),
    trims each line, and trims the whole string. Idempotent; returns ``''`` for falsy input.

    Still the rule for text that must stay emoji-free — the on-video headline text and the
    Shop product / cart name (the "Product name" CTA). The TikTok post CAPTION uses the
    emoji-KEEPING :func:`sanitize_caption` instead. [[tiktok-caption-emoji-allowed]]"""
    if not text:
        return ""
    kept = "".join(ch for ch in text if _is_kept(ch))
    collapsed = _H_WS_RUN_RE.sub(" ", kept)
    return "\n".join(line.strip() for line in collapsed.split("\n")).strip()


def _is_caption_safe(ch: str) -> bool:
    """True for a character allowed in the TikTok post CAPTION: everything EXCEPT raw control
    characters (C0/C1, category ``Cc``) that would break the DOM insert. Emoji, decorative
    symbols and the emoji "glue" (ZWJ / variation selectors — categories ``Cf``/``Mn``) are all
    KEPT, so a multi-part emoji survives intact. Tab/newline are preserved as whitespace."""
    if ch in ("\t", "\n"):
        return True
    return unicodedata.category(ch) != "Cc"


def sanitize_caption(text: str) -> str:
    """Return ``text`` cleaned for the TikTok post CAPTION, KEEPING emoji and decorative symbols.

    The operator wants an eye-catching, emoji-rich, scroll-stopping caption (2026-07-25), so —
    unlike :func:`strip_special_chars` — this keeps every pictograph/symbol and only drops raw
    control code points (null bytes / C0-C1 controls that would corrupt the DOM caption insert),
    then normalises whitespace (horizontal runs collapsed, newlines and per-line trims kept).
    Emoji stay ONLY in the caption body; the Shop product name / CTA and any on-video text still
    go through :func:`strip_special_chars`. Idempotent; ``''`` for falsy input.
    [[tiktok-caption-emoji-allowed]]"""
    if not text:
        return ""
    kept = "".join(ch for ch in text if _is_caption_safe(ch))
    collapsed = _H_WS_RUN_RE.sub(" ", kept)
    return "\n".join(line.strip() for line in collapsed.split("\n")).strip()
