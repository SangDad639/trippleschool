"""clips/<id>.txt <-> shots. A file is a few lines about the whole clip, then one block per shot:

  [0.000-2.000s] Shot 1 (CU, 85mm): what happens
  more lines about shot 1

Times count from the start of the clip's audio (the spare handle included). Clips with one shot have no times.
"""
import re

TIMED_SHOT = re.compile(r"^\s*\[\s*(\d+(?:\.\d+)?)\s*[-–]\s*\d+(?:\.\d+)?\s*s?\s*\]\s*\[?\s*Shot\s*(\d+)", re.I)
SHOT_LINE = re.compile(r"^\s*(?:\[[^\]]*\]\s*)?\[?\s*Shot\s*\d+\s*\]?[ \t]*", re.I)
SINGS = re.compile(r"\bsings?\b[^\n]{0,40}:\s*[\"“]", re.I)


def parse(text, valid):
    """(lines before the first shot, [{"at": seconds or None, "n", "text"}]). valid(seconds, last) tells whether a timed
    line really starts a new shot; the other lines continue the shot above them."""
    before, blocks = [], []
    for line in text.splitlines():
        head = SHOT_LINE.match(line)
        timed = TIMED_SHOT.match(line)
        at = float(timed.group(1)) if timed else None
        if head and (not blocks or (timed and valid(at, blocks[-1]["at"]))):
            blocks.append({"at": at, "n": int(timed.group(2)) if timed else 1, "text": line[head.end():].rstrip()})
        elif blocks:
            blocks[-1] = {**blocks[-1], "text": f"{blocks[-1]['text']}\n{line.rstrip()}"}
        else:
            before.append(line.rstrip())
    return before, [{**b, "text": b["text"].rstrip()} for b in blocks]


def line_of(n, text, window=None):
    stamp = f"[{window[0]:.3f}-{window[1]:.3f}s] " if window else ""
    return f"{stamp}Shot {n}{'' if text.startswith((':', ',', '.')) or not text else ' '}{text}"


def label(text):
    """(camera words, what happens) of a shot, for people."""
    first = text.split("\n", 1)[0].strip()
    m = re.match(r"^\(([^)]*)\)\s*:?\s*(.*)$", first, re.S)
    camera, action = (m.group(1), m.group(2)) if m else ("", first.lstrip(": "))
    camera = re.sub(r"\bref\s*#\s*\d+\s*[;,]?\s*", "", camera, flags=re.I).strip(" ;,")
    return camera, action
