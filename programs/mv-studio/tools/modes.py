"""What a project makes: a story MV, or one of the other outputs. Every kind has its own settings and steps.

  py modes.py brief .            what this job makes and how, for the AI that works on it
  py modes.py cut . [start]      short clip and teaser: keep only the chosen seconds of the song (after the analysis,
                                 before the clips are planned). Without a start the catchiest part is used.

kind "video"     clips are filmed for the whole song
kind "part"      clips are filmed for a few seconds of it
kind "pictures"  nothing is filmed: one picture (the owner's, or a new one) with words or moving bars
"""
import shutil
import sys
from pathlib import Path

import processutil as subprocess
import reviews
import statusio

SHAPES = [["16:9", "แนวนอน"], ["9:16", "แนวตั้ง"], ["1:1", "จัตุรัส"]]
MODES = {
    "story": {"name": "MV เล่าเรื่อง", "what": "มีเรื่องราว ตัวละคร และฉากตามเพลง", "kind": "video", "settings": {}, "guide": "The normal pipeline."},
    "live": {"name": "เวทีคอนเสิร์ต", "what": "ศิลปินเล่นสดบนเวที เห็นวงและคนดู", "kind": "video", "settings": {
        "venue": {"label": "สถานที่", "options": [["hall", "คอนเสิร์ตใหญ่"], ["club", "ผับหรือไลฟ์เฮาส์"], ["outdoor", "เวทีกลางแจ้ง"]]},
        "crowd": {"label": "คนดู", "options": [["full", "คนแน่น"], ["few", "คนน้อย"], ["none", "ไม่มีคนดู"]]}},
        "guide": "One stage is the only location (4 angles of the same stage: front, side, from behind the band, from the crowd). The story is the arc of the show, not a plot: "
                 "arrival, first line, the hook with the crowd, a quiet verse, the last note. Every sung line is performed to camera or to the crowd with a microphone; "
                 "instrumental lines are the band, hands on instruments, lights and crowd. Same outfit and same instruments from start to end."},
    "studio": {"name": "ร้องในสตูดิโอ", "what": "เห็นศิลปินร้องและเล่นดนตรีชัด ฉากน้อย", "kind": "video", "settings": {
        "room": {"label": "ห้อง", "options": [["record", "ห้องอัดเสียง"], ["white", "ฉากขาวล้วน"], ["rehearsal", "ห้องซ้อม"], ["loft", "ห้องแสงธรรมชาติ"]]},
        "camera": {"label": "กล้อง", "options": [["calm", "นิ่งและช้า"], ["moving", "เคลื่อนตามเพลง"]]}},
        "guide": "One room, one light setup, at most 2 locations (the room and a close corner of it). No plot: write the story as how closeness and light change through the song. "
                 "Long takes, close-ups of face, hands and instrument. Prefer parts of 45 s so the light stays the same."},
    "animation": {"name": "แอนิเมชัน", "what": "ภาพวาดหรือ 3 มิติแทนคนจริง", "kind": "video", "settings": {
        "art": {"label": "ลายเส้น", "options": [["anime", "อนิเมะ 2 มิติ"], ["toon3d", "การ์ตูน 3 มิติ"], ["clay", "ดินปั้น"], ["paper", "กระดาษตัด"], ["water", "สีน้ำ"]]}},
        "guide": "Every sheet, location and clip prompt starts with the same art-style sentence (write it once in story.md under '## ลายเส้น' and copy it word for word). Not photoreal: leave out "
                 "camera brands, skin texture and film grain from the photoreal rules. Draw the character sheet in this style first and gate it. Do not imitate a named studio or a living artist."},
    "short": {"name": "คลิปเพลงสั้น", "what": "ถ่ายใหม่เฉพาะท่อนเด่น สำหรับ TikTok และ Reels", "kind": "part", "settings": {
        "seconds": {"label": "ความยาว", "options": [[15, "15 วินาที"], [30, "30 วินาที"], [45, "45 วินาที"]]}},
        "guide": "After the song analysis run `modes.py cut .`: song/song.mp3 becomes only the chosen part (the whole song stays in song/full.mp3). Then the normal pipeline on those seconds. "
                 "The first shot must already show the singer or the strongest picture: no slow opening."},
    "teaser": {"name": "ทีเซอร์เปิดตัวเพลง", "what": "สร้างภาพใหม่จากเพลงเต็มเฉพาะช่วงที่จะใช้เป็นทีเซอร์", "kind": "part", "settings": {
        "seconds": {"label": "ความยาว", "options": [[15, "15 วินาที"], [20, "20 วินาที"], [30, "30 วินาที"]]},
        "end": {"label": "ตอนจบ", "options": [["title", "ชื่อเพลงและวันปล่อย"], ["cut", "ตัดจบก่อนฮุก"]]}},
        "guide": "After the song analysis run `modes.py cut .` (see short). Show moods and questions, never the whole story. For end=title put the title and date on the last 3 s with "
                 "`outputs.py clip . shape=<aspect> start=0 end=<seconds> title=\"…\" closing=\"ปล่อย …\"`."},
    "lyric": {"name": "Lyric Video", "what": "เนื้อร้องเด่นบนภาพเดียว ใช้ภาพที่มีได้ ไม่ต้องสร้างวิดีโอ", "kind": "pictures", "settings": {
        "letters": {"label": "ตัวอักษร", "options": [["big", "ตัวใหญ่กลางจอ"], ["karaoke", "คาราโอเกะ"], ["neon", "นีออน"], ["luktung", "ลูกทุ่ง"], ["float", "ลอยขึ้น"], ["clean", "เรียบ"]]}},
        "guide": "Steps: song, analyze, picture, finish. Check the words first (`lyric_edit` rules: the owner's own lyrics win). Then `outputs.py lyric . picture=<file> shape=<aspect>`."},
    "visualizer": {"name": "Visualizer", "what": "ภาพเดียวกับแถบเสียงที่ขยับตามเพลง ไม่ต้องสร้างวิดีโอ", "kind": "pictures", "settings": {
        "words": {"label": "เนื้อร้อง", "options": [["no", "ไม่ใส่"], ["yes", "ใส่กลางภาพ"]]}},
        "guide": "Steps: song, analyze, picture, finish. Then `outputs.py visualizer . picture=<file> shape=<aspect> title=\"…\" lyrics=<true|false>`."},
}
PICTURE_TASKS = [("song", "เพลง"), ("analyze", "วิเคราะห์เพลง"), ("scenes", "ภาพพื้นหลัง"), ("finish", "ทำวิดีโอ")]


def listing():
    """For the page: everything but the notes for the AI."""
    return [{"id": k, **{f: v for f, v in m.items() if f != "guide"}} for k, m in MODES.items()]


def of(job):
    """{"id", kind, ..., "chosen": {setting: value}} of a job. Jobs from before 2.0 are story MVs."""
    style = job.get("style") or {}
    mode_id = style.get("output") or "story"
    mode = MODES.get(mode_id) or MODES["story"]
    given = style.get("outputSettings") or {}
    return {"id": mode_id if mode_id in MODES else "story", **mode, "chosen": {k: given.get(k, s["options"][0][0]) for k, s in mode["settings"].items()}}


def check(style):
    """The mode of a new job, or Blocked when the page sent something else."""
    mode_id, given = style.get("output", "story"), style.get("outputSettings", {})
    if not isinstance(mode_id, str) or mode_id not in MODES or not isinstance(given, dict):
        raise reviews.Blocked("เลือกประเภทผลงานอีกครั้ง")
    settings = MODES[mode_id]["settings"]
    if set(given) - set(settings) or any(v not in [o[0] for o in settings[k]["options"]] or isinstance(v, bool) for k, v in given.items()):
        raise reviews.Blocked("ตัวเลือกของประเภทผลงานไม่ถูกต้อง กรุณาเลือกใหม่")
    if "picture" in style and (not isinstance(style["picture"], str) or not style["picture"].startswith(("/library/uploads/", "assets/"))):
        raise reviews.Blocked("เลือกรูปพื้นหลังอีกครั้ง")
    return of({"style": style})


def _job(d):
    path = Path(d) / "job.json"
    return statusio.read(path) if path.exists() else {}


def size_of(d):
    """The size of the main film when it is not the size of the clips, else None."""
    import outputs
    job = _job(d)
    return outputs.SHAPES[(job.get("style") or {}).get("aspect") or "16:9"] if of(job)["kind"] == "pictures" else None


def brief(d):
    job = _job(d)
    mode = of(job)
    chosen = [f"{s['label']}: {next(name for value, name in s['options'] if value == mode['chosen'][k])} ({k}={mode['chosen'][k]})" for k, s in mode["settings"].items()]
    lines = [f"OUTPUT {mode['id']} · {mode['name']} · {mode['what']}", *chosen, mode["guide"]]
    if mode["kind"] == "pictures":
        picture = (job.get("style") or {}).get("picture")
        lines += [f"Picture chosen by the owner: {picture} -> copy it to design/locations/." if picture else
                  "No picture was given: use one that is already in this project, or make ONE with the image model of the job (its price is in the estimate).",
                  "Tasks: " + " ".join(f'{k}:"{label}"' for k, label in PICTURE_TASKS), "No story, cast, clips or video steps, and nothing of kind video is bought."]
    return "\n".join(lines)


def _shift(items, start, end):
    """Timed entries inside start..end, counted from start."""
    return [{**x, "start": round(max(0.0, x["start"] - start), 3), "end": round(min(end, x["end"]) - start, 3)} for x in items if x["start"] < end and x["end"] > start]


def cut(d, start=None):
    """Keep only the wanted seconds of the song. The whole song and its words stay beside it (song/full*)."""
    import clips
    import hook
    d = Path(d)
    mode, song = of(_job(d)), d / "song/song.mp3"
    if mode["kind"] != "part":
        raise reviews.Blocked("this kind of job uses the whole song")
    if (d / "song/full.mp3").exists():
        raise reviews.Blocked("the song was cut before; song/full.mp3 is the whole song")
    if (d / "clips/clips.json").exists():
        raise reviews.Blocked("clips are planned already")
    if not song.exists():
        raise reviews.Blocked("analyze the song first")
    total, seconds = clips.duration(song), float(mode["chosen"]["seconds"])
    seconds = min(seconds, total)
    if start is None:
        found = hook.windows(d, total, (seconds * .7, seconds, seconds + .01))
        start = found[0][0][0] if found else total * .4
    start = max(0.0, min(float(start), total - seconds))
    end = start + seconds
    fresh = d / "song/part.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", str(song), "-map", "0:a:0", "-af",
                    f"afade=t=in:d=0.05,afade=t=out:st={max(0, seconds - .8):.3f}:d=0.8", "-b:a", "320k", str(fresh)], check=True, capture_output=True)
    for name in ("lines.json", "lyrics_words.json"):
        path = d / "song" / name
        if path.exists():
            shutil.copy2(path, d / "song" / f"full_{name}")
            statusio.write(path, _shift(statusio.read(path), start, end))
    beats = d / "work/beatmap.json"
    if beats.exists():
        data = statusio.read(beats)
        shutil.copy2(beats, d / "work/full_beatmap.json")
        inside = lambda times: [round(t - start, 3) for t in times or [] if start <= t < end]  # noqa: E731
        before = [s for s in data.get("sections") or [] if s[0] <= start][-1:]
        sections = [[0, *s[1:]] for s in before] + [[round(s[0] - start, 3), *s[1:]] for s in data.get("sections") or [] if start < s[0] < end]
        statusio.write(beats, {**data, "beats": inside(data.get("beats")), "downbeats": inside(data.get("downbeats")), **({"sections": sections} if sections else {})})
    song.replace(d / "song/full.mp3")
    fresh.replace(song)
    return round(start, 3), round(end, 3)


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["brief"]:
            print(brief(sys.argv[2]))
        elif sys.argv[1:2] == ["cut"]:
            print("kept {} - {} s".format(*cut(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else None)))
        else:
            sys.exit(__doc__)
    except (reviews.Blocked, ValueError, IndexError) as e:
        sys.exit(str(e))
