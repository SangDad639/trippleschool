"""Validate vocal cues against song time before submitting any video."""
import json
import re
import unicodedata


PERFORMANCE = re.compile(r'\b(?:sings?|singing|lip[- ]?sync(?:s|ing)?)\b|ร้องเพลง|ร้องตาม|ลิปซิง[กค]์?|ร้อง(?=\s*[:：])', re.I)
QUOTED = re.compile(r'[:：]\s*["“]([^"”]+)["”]')
WINDOW = re.compile(r'\[(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)s?\]')


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold()
                   if unicodedata.category(c)[0] in "LMN")


def alignment(d):
    path = d / "song/lyrics_words.json"
    words = path.exists()
    if not words:
        path = d / "song/lines.json"
    if not path.exists():
        return []
    chunks = []
    tag = False
    for row in json.loads(path.read_text(encoding="utf-8-sig")):
        text = ""
        for char in row["word" if words else "text"]:
            if char == "[":
                tag = True
            elif char == "]":
                tag = False
            elif not tag:
                text += char
        if normalize(text) and row["end"] > row["start"]:
            chunks.append((row["start"], row["end"], text.strip()))
    return chunks


def cues(text, clip, head, chunks):
    result = []
    lines = [line for line in text.splitlines() if re.search(r'\bShot\s*\d+', line, re.I)]
    for line in lines:
        action = line.split("subject_action:")[-1].split("|")[0]
        match = PERFORMANCE.search(action)
        if not match or re.search(r"(?:never|not|no|without)\s+$", action[:match.start()], re.I):
            continue
        quote = QUOTED.search(action[match.end():])
        timing = WINDOW.search(line)
        if not quote or (not timing and len(lines) > 1):
            raise ValueError('ระบุ [เวลาเริ่ม-สิ้นสุดs] และ sings: "คำร้องจริง" ในช็อตร้อง')
        a, b = (map(float, timing.groups()) if timing else
                (clip["start"] - head, clip["end"] - head))
        start, end = max(head+a, clip["start"]), min(head+b, clip["end"])
        if end-start < 1.5:
            raise ValueError(f"ช็อตร้อง {start:.2f}–{end:.2f} สั้นกว่า 1.5 วินาที ใช้ภาพเล่าเรื่องหรือเลือกช็อตยาวขึ้น")
        if re.search(r"\b(?:E?WS|wide shot|profile|rear angle|insert|back to camera)\b", line, re.I):
            raise ValueError("เลือกภาพเห็นปากชัดจากด้านหน้า")
        selected = [(s, e, t) for s, e, t in chunks if s >= start-.15 and e <= end+.15
                    and e > start and s < end]
        expected = normalize("".join(t for _, _, t in selected))
        if not expected or normalize(quote[1]) != expected:
            hint = " ".join(t for _, _, t in selected) or "ไม่มีวลีครบช่วง ให้เปลี่ยนเป็นภาพเล่าเรื่อง"
            raise ValueError(f"คำร้องไม่ตรงเวลา {start:.2f}–{end:.2f} วินาที ตรวจช่วงเสียงจริง {hint}")
        result.append((end-start, " ".join(
            f"{max(a,s-head):.2f}-{min(b,e-head):.2f}s {t}" for s, e, t in selected)))
    return result


def directions(cues):
    if not cues:
        return "Narrative only. Vocals are off camera. No character mouths lyrics or dialogue."
    return ("Audio1 drives visible singing only at these local times. Match each onset and release. "
            "Keep lips relaxed in gaps. No other speaker. " + " / ".join(t for _, t in cues))
