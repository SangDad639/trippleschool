"""Add best-effort lip-sync instructions (actual lyric words per singing shot) to the 4 beat-synced part prompts."""
import json, pathlib, re, sys
sys.path.insert(0, "work")
from finalize import LYRICS
from beat_parts import PARTS

ROOT = pathlib.Path(__file__).resolve().parent.parent  # <project>/work/<script>
GLOBAL = ("LIP-SYNC: Audio1 is Yuki's own lead vocal. Whenever Yuki sings on screen her mouth movements are DRIVEN BY Audio1 — jaw, lips and breathing "
          "match each syllable on its exact timing; her mouth is closed when Audio1 has no vocal. Singing shots are face-forward close-ups or medium close-ups "
          "so the lips are clearly readable.\n")
SHOT = re.compile(r"^\[(\d+\.\d+)-(\d+\.\d+)s\](.*?)Lip-sync to Audio1\.$")

def words_in(a, b):
    return " / ".join(en for s, e, en, _ in LYRICS if s < b - 0.2 and e > a + 0.2)

for i, (t0, _) in enumerate(PARTS, 1):
    req = json.loads((ROOT / f"req/hw_beat_part{i}.json").read_text(encoding="utf-8"))
    out = []
    for line in req["input"]["prompt"].splitlines():
        m = SHOT.match(line)
        if m:
            a, b, body = float(m.group(1)), float(m.group(2)), m.group(3)
            lyric = words_in(t0 + a, t0 + b)
            line = f"[{m.group(1)}-{m.group(2)}s]{body}" + (f'Yuki sings: "{lyric}" — lips match Audio1 word for word.' if lyric else "Lip-sync to Audio1.")
        out.append(line)
    text = "\n".join(out)
    text = text.replace("\nWorld:", "\n" + GLOBAL + "World:", 1) if "\nWorld:" in text else GLOBAL + text
    req["input"]["prompt"] = text
    (ROOT / f"req/hw_lips_part{i}.json").write_text(json.dumps(req, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"part {i}: {text.count('Yuki sings:')} singing shots with lyrics")
