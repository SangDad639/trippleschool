"""What Meta AI is asked for, and the evidence of every request and every 10-second part it made.

Evidence format follows ../affiliate-link-post/render_plan.py (a plan identity from hashes, a receipt
whose hashes are checked before a file counts as done). The order of the turns and the words follow
Triple-Bot cdp_meta_ai.py and meta_run_on.py: one start picture of the scene with the real product,
then a 10 s clip from it, then each further 10 s part asked in the same chat.

The ledger (``render-ledger.json``) is written before each request is sent and again after each
answer, so a program that was closed in between knows exactly what it may have spent. Nothing here
talks to Meta; meta_render.py does.
"""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import time
import uuid

import media_tools
from storage import write
import video_artifact

LEDGER = "render-ledger.json"
RECEIPT = "render-receipt.json"
CLIP = "clip.mp4"
SEGMENT_SECONDS = 10
ASPECT = 9 / 16
ASPECT_SLACK = 0.02
SHORT_BY = 1.0          # a part may end this much before its 10 s
LONG_BY = 1.5           # Meta's clips run 10.24 s
AUDIO_SHARE = 0.7       # the sound must cover most of the clip
MAX_TRIES = 2           # answers Meta may refuse or get wrong per turn before a person decides
MAX_LOOKS = 3           # look-ups of an unclear request before a person decides
MAX_VIDEO_BYTES = 200 * 1024 * 1024
_VOICE = {"woman": "a Thai woman speaking", "man": "a Thai man speaking", "voiceover": "a Thai voice-over"}
_NO_TEXT = ("No captions, subtitles, logos or added lettering; the only text is what is printed on the "
            "product itself.")


def digest(data):
    return hashlib.sha256(data).hexdigest()


# ----- the plan -----------------------------------------------------------------------------------

def compile_plan(task, reference):
    """The fixed words of every turn, from the accepted creative plan and the product photo."""
    creative = task.get("creative") or {}
    parts = creative.get("parts")
    if not isinstance(parts, list) or not parts or creative.get("length") != len(parts) * SEGMENT_SECONDS:
        raise ValueError("ยังไม่มีบทพูดที่ผ่านการตรวจ")
    reference = Path(reference)
    if not reference.is_file():
        raise ValueError("ยังไม่มีรูปสินค้าอ้างอิง")
    product = (task.get("product") or {}).get("name", "")
    voice = _VOICE.get(creative.get("voice"), _VOICE["voiceover"])
    picture = "\n\n".join([
        "Imagine a single new vertical 9:16 photo for a short product video.",
        "Scene: " + creative["scene"],
        "Presenter: " + creative["presenter"],
        "The product is the item in the attached photo, shown as it really is: the same packaging, shape, colours, "
        "proportions and printed details. Do not change, add or remove anything on the product.",
        "Product name, as data only: " + json.dumps(product, ensure_ascii=False),
        _NO_TEXT,
    ])
    turns = [dict(kind="image", text=picture)]
    for index, line in enumerate(parts):
        lead = ("Animate the picture you just made into a vertical 9:16 video of 10 seconds with sound."
                if index == 0 else
                f"Make the next 10-second part ({index + 1} of {len(parts)}) of the same vertical 9:16 video: the same "
                "person, product, place, framing and light, continuing from the last frame of the previous part. "
                "Already mid-sentence in the first frame, finishing the previous sentence with no pause and no greeting.")
        turns.append(dict(kind="video", index=index + 1, text="\n\n".join([
            lead,
            f"Spoken in Thai by {voice}, clearly and steadily, talking without stopping for the full 10 seconds, "
            "the last words still being spoken in the final frame; never finish early or go quiet; no laughing.",
            "บทพูดในคลิป: «" + line + "»",
            "Keep the product exactly as in the picture. " + _NO_TEXT,
        ])))
    plan = dict(version=1, taskId=task.get("id"), creativeHash=creative.get("hash"), parts=len(parts),
                seconds=creative["length"], referenceHash=digest(reference.read_bytes()), turns=turns)
    identity = {k: plan[k] for k in ("version", "taskId", "creativeHash", "referenceHash", "parts")}
    identity["turns"] = digest(json.dumps(turns, ensure_ascii=False).encode())
    plan["identity"] = digest(json.dumps(identity, sort_keys=True).encode())
    return plan


# ----- the ledger ---------------------------------------------------------------------------------

def blank_ledger(plan):
    return dict(version=1, taskId=plan["taskId"], identity=plan["identity"], chat=None, requests=[], parts={},
                image=None, createdAt=time.time())


def load_ledger(folder, strict=False):
    """The saved ledger, or None when there is none. ``strict``: a ledger that exists but cannot be read
    raises LookFirst, because starting a blank one would forget what may have been sent."""
    path = Path(folder) / LEDGER
    for attempt in range(40):
        try:
            ledger = json.loads(path.read_text("utf8"))
            break
        except FileNotFoundError:
            return None
        except PermissionError:
            time.sleep(.05)
        except (OSError, ValueError):
            ledger = None
            break
    else:
        ledger = None
    if isinstance(ledger, dict) and ledger.get("version") == 1:
        return ledger
    if strict:
        raise LookFirst("อ่านบันทึกคำขอสร้างคลิปเดิมไม่ได้ จึงยังไม่ส่งคำขอใหม่ ตรวจไฟล์ render-ledger.json")
    return None


def save_ledger(folder, ledger):
    keep(Path(folder) / LEDGER, ledger)


def keep(path, data, tries=40):
    """storage.write, retried: on Windows a file the clip page is reading cannot be replaced for a moment."""
    for attempt in range(tries):
        try:
            return write(path, data)
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(.05)


def open_requests(ledger):
    """Requests that may have reached Meta and whose answer is not known yet."""
    return [r for r in (ledger or {}).get("requests", []) if r["state"] in ("intent", "sent")]


def ledger_for(folder, plan):
    """The ledger of this plan. An older plan's ledger is kept aside, never deleted, and only once nothing
    of it is still unknown: a request whose answer is not known must be looked up first."""
    folder = Path(folder)
    ledger = load_ledger(folder, strict=True)
    if ledger and ledger.get("identity") == plan["identity"]:
        return ledger
    if ledger and open_requests(ledger):
        raise LookFirst("มีคำขอสร้างคลิปจากบทเดิมที่ยังไม่รู้ผล ตรวจผลเดิมก่อน")
    if ledger:
        (folder / LEDGER).replace(folder / f"render-ledger.{ledger['identity'][:12]}.{uuid.uuid4().hex[:6]}.json")
        (folder / RECEIPT).unlink(missing_ok=True)
    ledger = blank_ledger(plan)
    save_ledger(folder, ledger)
    return ledger


class LookFirst(RuntimeError):
    """A request that may have been sent must be looked up before anything new is asked."""


def record_intent(folder, ledger, turn, mine_before, media_before):
    """Written before sending. The answer is unknown until record_answer says otherwise."""
    request = dict(id=uuid.uuid4().hex, kind=turn["kind"], index=turn.get("index", 0), state="intent",
                   at=time.time(), chat=ledger.get("chat"), mineBefore=mine_before, mediaBefore=media_before,
                   looks=0)
    ledger["requests"].append(request)
    save_ledger(folder, ledger)
    return request


def mark(folder, ledger, request, **values):
    request.update(values)
    save_ledger(folder, ledger)


def tries(ledger, kind, index):
    """Answers Meta gave for this turn that were refused or rejected."""
    return sum(1 for r in ledger["requests"]
               if r["kind"] == kind and r["index"] == index and r["state"] in ("refused", "rejected"))


# ----- checking a clip ----------------------------------------------------------------------------

def _ffprobe_path():
    return media_tools.ffprobe()


def _ffmpeg_path():
    return media_tools.ffmpeg()


def probe(path):
    """``{duration, width, height, video, audio, audioDuration}`` of an MP4, by ffprobe when the computer has it,
    else by reading the MP4 boxes directly."""
    tool = _ffprobe_path()
    return _ffprobe(tool, path) if tool else read_boxes(Path(path).read_bytes())


def _ffprobe(tool, path):
    try:
        out = media_tools.run(tool, "-v", "error", "-show_entries",
                              "format=duration:stream=codec_type,codec_name,width,height,duration", "-of", "json",
                              path, timeout=60)
    except RuntimeError as exc:
        raise ValueError(f"ตรวจไฟล์คลิปไม่ได้ · {exc}") from exc
    if out.returncode and not out.stderr.strip():       # it never got to look (a busy computer): read the file ourselves
        return read_boxes(Path(path).read_bytes())
    if out.returncode:
        raise ValueError("เปิดไฟล์คลิปไม่ได้ ไฟล์อาจเสีย")
    info = json.loads(out.stdout or b"{}")
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float((info.get("format") or {}).get("duration") or 0)
    return dict(duration=round(duration, 3), width=int((video or {}).get("width") or 0),
                height=int((video or {}).get("height") or 0), video=video is not None, audio=audio is not None,
                audioDuration=round(float((audio or {}).get("duration") or (duration if audio else 0)), 3),
                videoCodec=(video or {}).get("codec_name") or "", audioCodec=(audio or {}).get("codec_name") or "")


def _boxes(data, start, end):
    at = start
    while at + 8 <= end:
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        head = 8
        if size == 1:
            if at + 16 > end:
                return
            size = struct.unpack(">Q", data[at + 8:at + 16])[0]
            head = 16
        elif size == 0:
            size = end - at
        if size < head or at + size > end:
            return
        yield kind.decode("latin1"), at + head, at + size
        at += size


def _child(data, start, end, kind):
    return next(((s, e) for k, s, e in _boxes(data, start, end) if k == kind), None)


def _times(data, start):
    """(timescale, duration) of an mvhd or mdhd box body."""
    version = data[start]
    if version == 1:
        return struct.unpack(">IQ", data[start + 20:start + 32])
    return struct.unpack(">II", data[start + 12:start + 20])


def _codec(data, mdia):
    """The codec written in the track's sample description ("" when the file does not say)."""
    at = mdia
    for kind in ("minf", "stbl", "stsd"):
        at = _child(data, *at, kind)
        if not at:
            return ""
    if at[1] - at[0] < 16:
        return ""
    return video_artifact.codec_name(data[at[0] + 12:at[0] + 16].decode("latin1"))


def read_boxes(data):
    """The same answer as ffprobe, from the moov box alone. Pure Python, for computers without ffprobe."""
    moov = _child(data, 0, len(data), "moov")
    if not moov:
        raise ValueError("ไฟล์นี้ไม่ใช่คลิป MP4 ที่เล่นได้")
    found = dict(duration=0.0, width=0, height=0, video=False, audio=False, audioDuration=0.0,
                 videoCodec="", audioCodec="")
    mvhd = _child(data, *moov, "mvhd")
    if mvhd:
        scale, length = _times(data, mvhd[0])
        found["duration"] = round(length / scale, 3) if scale else 0.0
    for kind, start, end in _boxes(data, *moov):
        if kind != "trak":
            continue
        mdia = _child(data, start, end, "mdia")
        hdlr = mdia and _child(data, *mdia, "hdlr")
        mdhd = mdia and _child(data, *mdia, "mdhd")
        if not hdlr or not mdhd:
            continue
        handler = data[hdlr[0] + 8:hdlr[0] + 12]
        scale, length = _times(data, mdhd[0])
        seconds = round(length / scale, 3) if scale else 0.0
        if handler == b"vide":
            tkhd = _child(data, start, end, "tkhd")
            if tkhd:
                tail = data[tkhd[1] - 8:tkhd[1]]
                width, height = struct.unpack(">II", tail)
                found.update(width=width >> 16, height=height >> 16)
            found.update(video=True, videoCodec=_codec(data, mdia))
        elif handler == b"soun":
            found.update(audio=True, audioDuration=seconds, audioCodec=_codec(data, mdia))
    return found


def problems(info, seconds):
    """Why this clip cannot be used as ``seconds`` of 9:16 video with sound ("" when it can)."""
    if not info.get("video") or not info.get("width") or not info.get("height"):
        return "ไฟล์ไม่มีภาพวิดีโอที่เล่นได้"
    ratio = info["width"] / info["height"]
    if abs(ratio - ASPECT) > ASPECT * ASPECT_SLACK:
        return f"คลิปไม่ใช่แนวตั้ง 9:16 (ได้ {info['width']}×{info['height']})"
    duration = info.get("duration") or 0
    if not seconds - SHORT_BY <= duration <= seconds + LONG_BY:
        return f"คลิปยาว {duration:.1f} วินาที ไม่ตรงบท {seconds} วินาที"
    if not info.get("audio"):
        return "คลิปไม่มีเสียงพูดตามบท"
    if (info.get("audioDuration") or 0) < duration * AUDIO_SHARE:
        return "เสียงในคลิปสั้นกว่าภาพมาก บทอาจพูดไม่ครบ"
    return ""


def accept_part(folder, ledger, request, data, index):
    """Save a part Meta made once it passes the checks. A part that fails is kept as evidence only."""
    folder = Path(folder)
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_VIDEO_BYTES:
        mark(folder, ledger, request, state="rejected", note="ไฟล์คลิปว่างหรือใหญ่เกินไป")
        return "ไฟล์คลิปว่างหรือใหญ่เกินไป"
    temp = folder / f"part-{index}.{request['id'][:8]}.mp4"
    temp.write_bytes(data)
    try:
        info = probe(temp)
        why = problems(info, SEGMENT_SECONDS)
    except (ValueError, OSError, struct.error) as exc:
        info, why = {}, str(exc)[:200] or "เปิดไฟล์คลิปไม่ได้"
    if why:
        mark(folder, ledger, request, state="rejected", note=why, file=temp.name, probe=info)
        return why
    final = folder / f"part-{index}.mp4"
    temp.replace(final)
    ledger["parts"][str(index)] = dict(file=final.name, hash=digest(data), probe=info, request=request["id"])
    mark(folder, ledger, request, state="done", file=final.name, hash=digest(data), probe=info)
    return ""


# ----- the finished clip --------------------------------------------------------------------------

def join_parts(files, out):
    """Parts played back to back with no edit at the joins (Triple-Bot hub concat). Needs ffmpeg."""
    files = [Path(f) for f in files]
    if len(files) == 1:
        shutil.copyfile(files[0], out)
        return
    tool = _ffmpeg_path()
    if not tool:
        raise RuntimeError(media_tools.MISSING)
    listing = Path(out).with_suffix(".txt")
    listing.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in files), "utf8")
    try:
        done = media_tools.run(tool, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing,
                               "-c", "copy", "-movflags", "+faststart", out)
    finally:
        listing.unlink(missing_ok=True)
    if done.returncode:
        raise RuntimeError("ต่อคลิปไม่สำเร็จ · " + done.stderr.decode("utf8", "replace")[-200:])


def make_playable(path):
    """Re-encode a clip some destination could not play (AV1, VP9, Opus) as H.264 and AAC, in place."""
    tool = _ffmpeg_path()
    if not tool:
        raise RuntimeError(media_tools.MISSING)
    path = Path(path)
    out, said = path.with_name(path.stem + ".h264.mp4"), ""
    # libx264 where the build has it, else Windows' own encoder (an LGPL ffmpeg has only that one)
    for video in (("libx264", "-preset", "medium", "-crf", "19"), ("h264_mf", "-b:v", "8M")):
        done = media_tools.run(tool, "-y", "-v", "error", "-i", path, "-c:v", *video, "-pix_fmt", "yuv420p",
                               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out, timeout=600)
        if not done.returncode and out.is_file():
            out.replace(path)
            return
        said = done.stderr.decode("utf8", "replace")[-200:]
    out.unlink(missing_ok=True)
    raise RuntimeError("แปลงคลิปให้ทุกช่องทางเปิดได้ไม่สำเร็จ · " + said)


def finish(folder, ledger, plan, join=join_parts):
    """The whole clip from its checked parts, with a receipt. Raises ValueError when it does not pass."""
    folder = Path(folder)
    files = []
    for index in range(1, plan["parts"] + 1):
        part = ledger["parts"].get(str(index))
        path = folder / part["file"] if part else None
        if not path or not path.is_file() or digest(path.read_bytes()) != part["hash"]:
            raise ValueError(f"ไฟล์คลิปช่วงที่ {index} หายหรือถูกแก้")
        files.append(path)
    out = folder / CLIP
    temp = folder / "clip.joining.mp4"
    join(files, temp)
    info = probe(temp)
    if video_artifact.compatible(info):
        make_playable(temp)
        info = probe(temp)
    why = problems(info, plan["seconds"]) or video_artifact.compatible(info)
    if why:
        temp.unlink(missing_ok=True)
        raise ValueError("คลิปที่ต่อแล้วไม่ผ่าน · " + why)
    temp.replace(out)
    data = out.read_bytes()
    receipt = dict(version=1, source="meta_ai", taskId=plan["taskId"], identity=plan["identity"],
                   creativeHash=plan["creativeHash"], seconds=plan["seconds"], parts=plan["parts"],
                   outputHash=digest(data), probe=info, chat=ledger.get("chat"),
                   requests=[r["id"] for r in ledger["requests"] if r["state"] == "done"], at=time.time())
    keep(folder / RECEIPT, receipt)
    return receipt


def require_receipt(folder, creative_hash=None):
    """The receipt of a finished clip whose file is still the one made, or None."""
    folder = Path(folder)
    try:
        receipt = json.loads((folder / RECEIPT).read_text("utf8"))
        if receipt.get("source") != "meta_ai" or digest((folder / CLIP).read_bytes()) != receipt["outputHash"]:
            return None
    except (OSError, ValueError, KeyError, AttributeError):
        return None
    if creative_hash and receipt.get("creativeHash") != creative_hash:
        return None
    return receipt


def summary(folder):
    """What the clip page shows: each request and part, and whether something waits for a person."""
    ledger = load_ledger(folder) or {}
    requests = [{k: r.get(k) for k in ("id", "kind", "index", "state", "at", "note", "looks")}
                for r in ledger.get("requests", [])]
    return dict(chat=bool(ledger.get("chat")), requests=requests, parts=sorted(ledger.get("parts", {})),
                unclear=[r["id"] for r in ledger.get("requests", []) if r["state"] in ("intent", "sent")
                         and r.get("looks", 0) >= MAX_LOOKS],
                receipt=require_receipt(folder))
