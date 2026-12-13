"""Concat the 4 HappyWan parts, lay the original song on top, burn EN/TH subtitles."""
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent  # <project>/work/<script>
OUT = ROOT / "output"
PARTS = [(OUT / f"hw_beat_part{i}.mp4", d) for i, d in enumerate([45.0, 45.0, 45.0, 43.8], 1)]
W, H = 854, 480
THAI_SUBS = False  # user prefers English-only subtitles

HATE = ("I hate that you're the one that I want", "เกลียดที่นายคือคนที่ฉันต้องการ")
PRE = [("I'm not your princess, I'm not your prize", "ฉันไม่ใช่เจ้าหญิงของนาย ไม่ใช่รางวัลของใคร"),
       ("So quit pretending you can read my mind", "เลิกทำเป็นรู้ใจฉันซะที")]
CHORUS = [("Don't smile at me like you know what I hide", "อย่ามายิ้มให้ฉัน เหมือนรู้ว่าฉันซ่อนอะไร"),
          ("Don't you break the walls that I built with my pride", "อย่ามาพังกำแพงที่ฉันสร้างด้วยศักดิ์ศรี"),
          ("I'm the ice queen, babe, and you're playing with fire", "ฉันคือราชินีน้ำแข็ง และนายกำลังเล่นกับไฟ"),
          ("Hey! Hey! " + HATE[0], "เฮ้! เฮ้! " + HATE[1])]
# (start, end, en, th) — verse 1 timing estimated from verse 2 spacing (vocals masked by guitars)
LYRICS = [
    (6.52, 9.90, "Rain on the windows, ink on my sleeve", "ฝนกระทบหน้าต่าง หมึกเปื้อนแขนเสื้อ"),
    (9.90, 12.96, "You strut in late like you own the whole scene", "นายเดินมาสาย เหมือนเป็นเจ้าของทุกอย่าง"),
    (12.96, 16.04, "Your friends are laughing, I roll my eyes", "เพื่อนนายหัวเราะ ฉันได้แต่กลอกตา"),
    (16.04, 19.20, "I got a black tie heart and a frozen smile", "หัวใจผูกเนกไทดำ กับรอยยิ้มที่เย็นชา"),
    (19.40, 22.90, *PRE[0]), (23.10, 26.60, *PRE[1]),
    (29.12, 32.14, *CHORUS[0]), (32.14, 35.22, *CHORUS[1]), (35.22, 38.46, *CHORUS[2]), (38.46, 42.40, *CHORUS[3]),
    (43.98, 48.60, "Yeah, " + HATE[0], "ใช่ " + HATE[1]), (50.28, 54.70, "Yeah, " + HATE[0], "ใช่ " + HATE[1]),
    (56.80, 60.18, 'My crew in black whispering, "Girl, don\'t you dare"', 'แก๊งชุดดำกระซิบ "อย่าแม้แต่จะคิดนะ"'),
    (60.18, 63.24, "You flip a coin, and you toss back your hair", "นายโยนเหรียญ แล้วสะบัดผม"),
    (63.24, 66.32, "I swore I'd never let you win this game", "ฉันสาบานว่าจะไม่ยอมให้นายชนะเกมนี้"),
    (66.32, 69.32, "So why my heart skips when you say my name?", "แล้วทำไมใจฉันสะดุด ตอนนายเรียกชื่อฉัน"),
    (69.68, 72.72, *PRE[0]), (72.72, 75.90, *PRE[1]),
    (78.46, 81.54, *CHORUS[0]), (81.54, 84.62, *CHORUS[1]), (84.62, 87.78, *CHORUS[2]), (87.78, 91.82, *CHORUS[3]),
    (92.92, 97.96, "Yeah, " + HATE[0], "ใช่ " + HATE[1]), (100.90, 104.06, "Yeah, " + HATE[0], "ใช่ " + HATE[1]),
    (104.06, 107.18, "What if I drop the crown in the rain?", "ถ้าฉันทิ้งมงกุฎไว้กลางสายฝนล่ะ"),
    (107.56, 110.22, "What if I let you say my name?", "ถ้าฉันยอมให้นายเรียกชื่อฉันล่ะ"),
    (110.68, 113.22, "Two different sides, one broken sky", "คนละฝั่ง ใต้ฟ้าที่แตกร้าวผืนเดียวกัน"),
    (113.22, 116.10, "Maybe I'm wrong... just for tonight", "บางทีฉันอาจผิด... แค่คืนนี้"),
    (120.34, 121.98, "One, two, three, four!", "หนึ่ง สอง สาม สี่!"), (123.38, 128.00, "One, two, three, four!", "หนึ่ง สอง สาม สี่!"),
    (128.08, 130.72, "So smile at me 'cause you know what I hide", "ยิ้มให้ฉันสิ เพราะนายรู้ว่าฉันซ่อนอะไร"),
    (130.72, 133.92, "Go and wreck the walls that I built with my pride", "พังกำแพงที่ฉันสร้างด้วยศักดิ์ศรีไปเลย"),
    (133.92, 137.04, "I'm the ice queen, babe, and I'm burning tonight", "ฉันคือราชินีน้ำแข็ง และคืนนี้ฉันลุกเป็นไฟ"),
    (137.04, 141.02, *CHORUS[3]),
    (144.38, 148.50, "Yeah, you're the only one that I want", "ใช่ นายคือคนเดียวที่ฉันต้องการ"),
    (156.28, 158.80, "I don't love you...", "ฉันไม่ได้รักนายหรอก..."),
    (161.80, 164.20, "Not even a little.", "ไม่เลยสักนิด"),
]


def ts(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def write_ass(path):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: EN,Georgia,21,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,1,0,0,100,100,0.5,0,1,1.6,0.8,2,30,30,24,1
Style: TH,Leelawadee UI,22,&H00F5E6B4,&H00F5E6B4,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,1.6,0.8,2,30,30,18,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for a, b, en, th in LYRICS:
        rows.append(f"Dialogue: 0,{ts(a)},{ts(b)},EN,,0,0,0,,{{\\fad(120,120)}}{en}")
        rows.append(f"Dialogue: 0,{ts(a)},{ts(b)},TH,,0,0,0,,{{\\fad(120,120)}}{th}")
    path.write_text(head + "\n".join(rows) + "\n", encoding="utf-8-sig")


def main():
    tmp = OUT / "final_parts"
    tmp.mkdir(exist_ok=True)
    trimmed = []
    for i, (src, dur) in enumerate(PARTS, 1):
        dst = tmp / f"part{i}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-t", f"{dur}", "-vf", f"scale={W}:{H},fps=24,setsar=1",
                        "-an", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", str(dst)], check=True)
        trimmed.append(dst)
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in trimmed))
    nosub = OUT / "IceQueenAnthem_MV_480p_nosub.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(ROOT / "audio/song.mp3"),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(nosub)], check=True)
    ass = tmp / "lyrics.ass"
    write_ass(ass)
    graded = OUT / "IceQueenAnthem_MV_720p_graded_nosub.mp4"
    grade = (ROOT / "work/grade.txt").read_text().replace(chr(10), "")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(nosub), "-vf", grade, "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy", str(graded)], check=True)
    nosub = graded
    final = OUT / "IceQueenAnthem_MV_720p_graded_EN.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(nosub), "-vf", "ass=lyrics.ass", "-c:v", "libx264", "-crf", "17",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", str(final)], check=True, cwd=tmp)
    print("saved", nosub, "and", final)


if __name__ == "__main__":
    main()
