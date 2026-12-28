"""Render a cinematic teaser with one soundtrack and a separate picture edit."""
import io
import json
import math
import os
import shutil
from pathlib import Path

import lyric_files
import outputs
import processutil as subprocess
import reviews
import teaser_title
from timeline_ops import FPS

WIDTH, HEIGHT = outputs.SHAPES["16:9"]
AUDIO_RATE = 48000


def _font_path(display, text="", metal=False):
    """Use installed display fonts without copying them into the project or release."""
    files = []
    if display and metal:
        latin = all(ord(char) < 0x250 for char in text)
        if windows := os.environ.get("WINDIR"):
            files.extend(Path(windows) / "Fonts" / (name + ".ttf") for name in
                         (("PERTIBD", "timesbd") if latin else ("LeelawUI",)))
        if not latin and (local := os.environ.get("LOCALAPPDATA")):
            files.insert(0, Path(local) / "Microsoft/Windows/Fonts/ChulabhornLikitDisplay-Medium.otf")
        files.extend(Path(name) for name in ("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
                                              "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf") if latin)
        files.append(lyric_files.FONTS / "Kanit-SemiBold.ttf")
    if display:
        for name in ("LOCALAPPDATA", "WINDIR"):
            if base := os.environ.get(name):
                folder = Path(base) / ("Microsoft/Windows/Fonts" if name == "LOCALAPPDATA" else "Fonts")
                files.append(folder / "TH Charmonman Bold.ttf")
        files.append(Path.home() / "AppData/Local/Microsoft/Windows/Fonts/TH Charmonman Bold.ttf")
        files.append(lyric_files.FONTS / "Kanit-SemiBold.ttf")
    else:
        files.append(lyric_files.FONTS / "Kanit-Light.ttf")
    files.append(lyric_files.FONTS / lyric_files.FONT_FILE)
    if windows := os.environ.get("WINDIR"):
        files.extend(Path(windows) / "Fonts" / name for name in ("LeelawUI.ttf", "tahoma.ttf"))
    files.extend(Path(font) for font in ("/System/Library/Fonts/Supplemental/Thonburi.ttc",
                                         "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf"))
    for file in files:
        if file.is_file():
            return file
    raise reviews.Blocked("ยังไม่พบฟอนต์ภาษาไทยของ MV Studio กรุณาติดตั้งชุดฟอนต์ของโปรแกรม")


def _raster_type(folder, text, display, *, metal=False):
    """Use libass's Thai shaper, including on Windows Pillow builds without RAQM."""
    from PIL import Image, ImageFont

    font_path = _font_path(display, text, metal)
    fonts = folder / "fonts"
    fonts.mkdir(exist_ok=True)
    shutil.copyfile(font_path, fonts / font_path.name)
    font = ImageFont.truetype(str(font_path), 220)
    family, style_name = font.getname()

    if display and font.getlength(text) > 3640 and " " in text:
        breaks = [text[:at] + "\n" + text[at + 1:] for at, char in enumerate(text) if char == " "]
        text = min(breaks, key=lambda candidate: max(font.getlength(part) for part in candidate.split("\n")))
    estimate = max(font.getlength(part) for part in text.split("\n"))
    size = min(425, round(220 * 5500 / max(1, estimate)))
    width = min(8192, 2 * math.ceil((estimate * size / 220 * 1.25 + 300) / 2))
    height = 1280
    bold = -1 if "bold" in style_name.casefold() else 0
    style = (f"Style: EndCard,{family},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
             f"{bold},0,0,0,100,100,0,0,1,0,0,5,0,0,0,1")
    ass = lyric_files.HEAD.format(w=width, h=height, styles=style)
    ass += f"Dialogue: 0,0:00:00.00,0:00:01.00,EndCard,,0,0,0,,{lyric_files._safe(text)}\n"
    (folder / "end-card.ass").write_text(ass, encoding="utf-8-sig")
    args = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c=black@0:s={width}x{height}:r=1,format=rgba",
            "-filter_threads", "2", "-vf", "ass=end-card.ass:fontsdir=fonts:alpha=1", "-pix_fmt", "rgba",
            "-frames:v", "1", "-threads", "2", "-c:v", "png", "-f", "image2pipe", "pipe:1"]
    result = subprocess.run(args, cwd=folder, capture_output=True, timeout=20)
    if result.returncode:
        raise reviews.Blocked("เรนเดอร์ตัวอักษรไตเติลภาษาไทยไม่สำเร็จ")
    with Image.open(io.BytesIO(result.stdout)) as image:
        mask = image.getchannel("A")
    if box := mask.getbbox():
        return mask.crop(box)
    raise reviews.Blocked("ข้อความไตเติลใช้รูปอักษรที่เรนเดอร์ไม่ได้")


def _picture_chain(index, shot, seek):
    skip = shot["source"] - seek * FPS
    count = shot["end"] - shot["frame"]
    # Use a whole-second input seek with preroll so all picture seeks share the 24 fps frame clock.
    return (f"[{index}:v:0]fps={FPS}:start_time=0,trim=start_frame={skip}:end_frame={skip + count},"
            f"setpts=PTS-STARTPTS,scale='trunc(min({WIDTH},{HEIGHT}*dar)/2)*2':"
            f"'trunc(min({HEIGHT},{WIDTH}/dar)/2)*2':flags=lanczos,setsar=1,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:"
            f"color=0x050e10,format=yuv420p[v{index}]")


def _verify(file, frames):
    command = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,nb_frames,duration",
               "-of", "json", str(file)]
    result = subprocess.run(command, capture_output=True, check=True, timeout=20, text=True)
    tracks = {track["codec_type"]: track for track in json.loads(result.stdout)["streams"]}
    try:
        video_ok = int(tracks["video"]["nb_frames"]) == frames
        audio_ok = abs(float(tracks["audio"]["duration"]) - frames / FPS) <= 1 / FPS
    except (KeyError, ValueError):
        video_ok = audio_ok = False
    if not video_ok or not audio_ok:
        raise reviews.Blocked("ความยาวภาพและเสียงของทีเซอร์ไม่ตรงแผน ลองเปลี่ยนช็อตแล้วส่งออกใหม่")


def render(film, plan, title, closing, target, report, *, style="metal", secondary="", plate=None,
           source_frames=None):
    """Render an already validated edit plan to the caller's temporary file."""
    film, target = Path(film).resolve(), Path(target).resolve()
    folder = target.parent
    total = plan["frames"]
    tail = total - plan["titleFrame"]
    last = plan["shots"][-1] if plan["shots"] else None
    lead_frames = min(11, last["end"] - last["frame"] - 1) if last and style == "metal" else 0
    teaser_title.make(film, folder, plan, title, secondary, closing, style, plate, source_frames,
                      lead_frames, _raster_type, report)
    report(.25)

    inputs, chains, labels = [], [], []
    for index, shot in enumerate(plan["shots"]):
        if lead_frames and index == len(plan["shots"]) - 1:
            shot = {**shot, "end": shot["end"] - lead_frames}
        seek = max(0, shot["source"] // FPS - 1)
        inputs.extend(["-ss", str(seek), "-threads", "2", "-i", str(film)])
        chains.append(_picture_chain(index, shot, seek))
        labels.append(f"[v{index}]")

    card = len(plan["shots"])
    inputs.extend(["-framerate", str(FPS), "-threads", "2", "-i", "card-%03d.png"])
    chains.append(f"[{card}:v:0]trim=end_frame={tail + lead_frames},scale={WIDTH}:{HEIGHT}:flags=lanczos,format=yuv420p,setsar=1[card]")
    labels.append("[card]")
    chains.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,settb=1/{FPS},setpts=N[v]")

    audio = card + 1
    inputs.extend(["-ss", f"{plan['startFrame'] / FPS:.9f}", "-i", str(film)])
    samples = total * AUDIO_RATE // FPS
    fade_in = min(3000, samples // 6)
    fade_out = min(36000, samples // 5)
    chains.append(f"[{audio}:a:0]aresample={AUDIO_RATE},apad=whole_len={samples},atrim=end_sample={samples},"
                  f"asetpts=N/SR/TB,afade=in:ns={fade_in},afade=out:ss={samples - fade_out}:ns={fade_out}:curve=qsin[a]")
    graph = folder / "teaser-filter.txt"
    graph.write_text(";\n".join(chains), encoding="ascii")
    outputs._ffmpeg([*inputs, "-filter_complex_threads", "2", "-filter_complex_script", graph.name,
                     "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-threads:v", "4", "-preset", "fast",
                     "-crf", "18", "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
                     "-video_track_timescale", "12288", *outputs.SOUND, "-map_metadata", "-1",
                     "-movflags", "+faststart", str(target)], folder, total / FPS, lambda share: report(.25 + share * .73))
    _verify(target, total)
    return target
