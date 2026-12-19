"""Cut a product name or a video title to a length without splitting a word.

Thai is written without spaces between words, so a cut by count lands in the middle of one: on
2026-12-09 a YouTube comment read "…LED ไฟโซลาร์เ…" and the video's title "…โคมไฟพลังงานแสงอ".
A seller's name does put spaces between its phrases, so the cut goes to the last of them that
keeps enough of the room. Only a long run with no space is cut by count, and then never between
a Thai letter and what is read with it. There is no word segmenter here, so a hard cut can still
part two words; it no longer parts a syllable.
"""
from __future__ import annotations

import unicodedata

# Written before the consonant they are read after (เซ = "se"): never the last of a cut.
_THAI_LEADING_VOWELS = frozenset("เแโใไ")
# Read with the letter before them: never the first of what is cut off. Thai vowel and tone
# marks are Unicode marks (category M) and are caught as such.
_THAI_FOLLOWING = frozenset("ะาำๅๆฯ")


def _keeps_its_syllable(text: str, cut: int) -> bool:
    nxt = text[cut]
    if unicodedata.category(nxt)[0] == "M" or nxt in _THAI_FOLLOWING:
        return False
    return cut == 0 or text[cut - 1] not in _THAI_LEADING_VOWELS


def cut_at_word(text: str, max_chars: int, *, min_keep: int | None = None) -> str:
    """``text`` in at most ``max_chars`` characters, cut at the last whitespace at or just past
    the limit so no word is split. When that would keep fewer than ``min_keep`` characters
    (default: half the limit), the cut is by count instead, moved back to the start of a
    syllable."""
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    keep = max_chars // 2 if min_keep is None else min_keep
    window = text[: max_chars + 1]  # one more: a space right AFTER the limit ends a whole word
    space = max((i for i, ch in enumerate(window) if ch.isspace()), default=0)
    if space > 0 and space >= keep:
        return text[:space].rstrip()
    cut = max_chars
    while cut > 0 and not _keeps_its_syllable(text, cut):
        cut -= 1
    return text[:cut].rstrip()
