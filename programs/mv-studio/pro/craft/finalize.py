"""Concat the video parts, lay the original song on top, grade, burn subtitles.

  py finalize.py <out_dir> <part1.mp4> [<part2.mp4> …] --song <song.mp3> [--title MV]
        [--durations 45,45,45,43.8] [--size 854x480] [--lyrics lyrics.json] [--thai] [--grade work/grade.txt]

  --size       output frame (default: the first part's own size, from ffprobe — 9:16 parts stay 9:16).
  --durations  trim each part to this length (default: keep the full part).
  --lyrics     [{"start","end","en"|"text","th"?}, …] (e.g. transcribe.py output). Default subtitles = English
               only (the user removed Thai subs); --thai adds the Thai line under it.
  --grade      ffmpeg filter file (templates/grade_teal_orange_muted_sharp.txt). Its 1280:720 upscale is
               turned into 720:1280 for vertical and 960:960 for square videos automatically.
Writes <out_dir>/<Title>_MV_nosub.mp4, _graded_nosub.mp4 (with --grade) and _EN.mp4 (with --lyrics).
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import entitlement
import processutil as subprocess

FPS = 24
BASE_H = 480   # ASS font sizes below are tuned for a 480-line frame


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if r.returncode != 0:
        sys.exit(f"ffmpeg failed ({Path(cmd[0]).name}): {r.stderr.strip()[-1500:]}")
    return r.stdout


def probe_size(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
               "-of", "csv=p=0:s=x", str(path)]).strip()
    w, h = (int(v) for v in out.split("x")[:2])
    return w, h


def ts(t):
    """ASS timestamp H:MM:SS.cc — rounded in centiseconds first so 59.996 becomes 0:01:00.00, not 0:00:60.00."""
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def concat_line(p):
    """One ffmpeg concat-demuxer line; a ' inside the path is written as '\\''."""
    return "file '" + Path(p).resolve().as_posix().replace("'", "'\\''") + "'\n"


def ass_text(s):
    return str(s).replace("\n", " ").replace("{", "(").replace("}", ")")


def write_ass(path, lyrics, w, h, thai):
    k = min(w, h) / BASE_H
    en_size, th_size = round(21 * k), round(22 * k)
    mv_en, mv_th, side = round(24 * k) + (round(26 * k) if thai else 0), round(18 * k), round(30 * k)
    if h > w:  # leave room for vertical player controls and captions
        offset = round(h * 0.15) - mv_th
        mv_en += offset
        mv_th += offset
        side = max(side, round(w * 0.1))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: EN,Georgia,{en_size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,1,0,0,100,100,0.5,0,1,{1.6 * k:.1f},{0.8 * k:.1f},2,{side},{side},{mv_en},1
Style: KO,Malgun Gothic,{en_size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,{1.6 * k:.1f},{0.8 * k:.1f},2,{side},{side},{mv_en},1
Style: JA,Yu Gothic UI,{en_size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,{1.6 * k:.1f},{0.8 * k:.1f},2,{side},{side},{mv_en},1
Style: THMAIN,Leelawadee UI,{th_size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,{1.6 * k:.1f},{0.8 * k:.1f},2,{side},{side},{mv_en},1
Style: TH,Leelawadee UI,{th_size},&H00F5E6B4,&H00F5E6B4,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,{1.6 * k:.1f},{0.8 * k:.1f},2,{side},{side},{mv_th},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for ln in lyrics:
        if isinstance(ln, (list, tuple)):
            ln = dict(zip(("start", "end", "en", "th"), ln))
        en, th = ln.get("en") or ln.get("text") or "", ln.get("th") or ""
        if en:
            rows.append(f"Dialogue: 0,{ts(ln['start'])},{ts(ln['end'])},{style_for(en)},,0,0,0,,{{\\fad(120,120)}}{ass_text(en)}")
        if thai and th:
            rows.append(f"Dialogue: 0,{ts(ln['start'])},{ts(ln['end'])},TH,,0,0,0,,{{\\fad(120,120)}}{ass_text(th)}")
    path.write_text(head + "\n".join(rows) + "\n", encoding="utf-8-sig")


def style_for(text):
    """Main subtitle line: a font that has the song's alphabet (Georgia has no Hangul/Kana/Thai -> boxes)."""
    if re.search(r"[가-힯ᄀ-ᇿ㄰-㆏]", text):
        return "KO"  # Korean - Malgun Gothic (Windows built-in)
    if re.search(r"[぀-ヿ一-鿿]", text):
        return "JA"  # Japanese / CJK - Yu Gothic UI
    if re.search(r"[฀-๿]", text):
        return "THMAIN"
    return "EN"


def grade_filter(path, w, h):
    f = Path(path).read_text(encoding="utf-8").replace("\r", "").replace("\n", "")
    target = "720:1280" if h > w else "960:960" if h == w else "1280:720"
    if min(w, h) >= 1080:
        target = f"{w}:{h}"
    return re.sub(r"scale=1280:720", f"scale={target}", f)


def main():
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir"); ap.add_argument("parts", nargs="+")
    ap.add_argument("--song", required=True); ap.add_argument("--title", default="MV")
    ap.add_argument("--durations"); ap.add_argument("--size"); ap.add_argument("--lyrics")
    ap.add_argument("--thai", action="store_true"); ap.add_argument("--grade")
    a = ap.parse_args()
    try:
        entitlement.require("assemble")
    except entitlement.Denied as e:
        sys.exit(entitlement.cli_text(e))
    out = Path(a.out_dir); tmp = out / "final_parts"
    tmp.mkdir(parents=True, exist_ok=True)
    w, h = (int(v) for v in a.size.lower().split("x")) if a.size else probe_size(a.parts[0])
    w, h = w - w % 2, h - h % 2
    durs = [float(x) for x in a.durations.split(",")] if a.durations else []
    if durs and len(durs) != len(a.parts):
        sys.exit(f"--durations has {len(durs)} values for {len(a.parts)} parts")
    trimmed = []
    for i, src in enumerate(a.parts, 1):
        dst = tmp / f"part{i}.mp4"
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src)] + (["-t", f"{durs[i - 1]}"] if durs else [])
        run(cmd + ["-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={FPS},setsar=1",
                   "-an", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", str(dst)])
        trimmed.append(dst)
    lst = tmp / "list.txt"
    lst.write_text("".join(concat_line(p) for p in trimmed), encoding="utf-8")
    cur = out / f"{a.title}_MV_nosub.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(a.song),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(cur)])
    made = [cur]
    if a.grade:
        graded = out / f"{a.title}_MV_graded_nosub.mp4"
        run(["ffmpeg", "-v", "error", "-y", "-i", str(cur), "-vf", grade_filter(a.grade, w, h), "-c:v", "libx264",
             "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy", str(graded)])
        cur = graded; made.append(cur)
    if a.lyrics:
        lyrics = json.loads(Path(a.lyrics).read_text(encoding="utf-8"))
        gw, gh = probe_size(cur)
        write_ass(tmp / "lyrics.ass", lyrics, gw, gh, a.thai)
        final = out / f"{a.title}_MV{'_graded' if a.grade else ''}_EN.mp4"
        # cwd=tmp + a bare file name: the ass filter can't take Windows drive colons/Thai paths reliably
        run(["ffmpeg", "-v", "error", "-y", "-i", str(cur.resolve()), "-vf", "ass=lyrics.ass", "-c:v", "libx264", "-crf", "17",
             "-pix_fmt", "yuv420p", "-c:a", "copy", str(final.resolve())], cwd=tmp)
        made.append(final)
    print("saved", " | ".join(str(p) for p in made))


if __name__ == "__main__":
    main()
