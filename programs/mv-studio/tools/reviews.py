"""Shared approval rules for the UI, task runner and production tools."""
import json
import uuid
from pathlib import Path

import statusio


class Blocked(ValueError):
    pass


ORDER = ("song", "analyze", "story", "cast", "scenes", "props", "clips", "video", "assemble", "finish")
LABEL = dict(song="เลือกเพลง", story="ตรวจเรื่องราว", cast="ตรวจนักแสดง", scenes="ตรวจฉากและพร็อพ",
             video="ยืนยันสร้างวิดีโอ", assemble="ตรวจคลิปก่อนประกอบ MV")


def required(job):
    import modes
    checks = job.get("checkpoints") or {}
    steps = ["story", "video"]
    if modes.of(job)["kind"] == "pictures":  # nothing is filmed: only a new song is chosen
        return ["song"] if job["song"]["mode"] == "new" and checks.get("song", True) else []
    if job["song"]["mode"] == "new" and checks.get("song", True):
        steps.append("song")
    for name, flag in (("cast", "cast"), ("scenes", "scenes"), ("assemble", "eachVideo")):
        if checks.get(flag, True):
            steps.append(name)
    return [key for key in ORDER if key in steps]


def stage(gate):
    return {"analysis": "song", "assemble": "assemble", "video": "video"}.get(
        gate.get("auto"), gate.get("stage", gate.get("key")))


def require(st, target, *, include=False):
    """Check earlier decisions even if the agent never opened their gates."""
    if st.get("gate"):
        raise Blocked("รอคุณกดยืนยันในโปรแกรม · " + st["gate"]["title"])
    if target not in ORDER:
        return
    # Props are reviewed together with locations.
    limit = ORDER.index("scenes" if target == "props" else target) + int(include)
    for key in st.get("reviewSteps", []):
        if ORDER.index(key) < limit and key not in st.get("approvals", {}):
            raise Blocked("ต้องเปิดจุดตรวจและรอคุณกดยืนยันก่อน · " + LABEL[key])


def check_project(d, target, *, include=False):
    path = Path(d) / "status.json"
    if path.exists():
        require(statusio.read(path), target, include=include)


def invalidate(st, key):
    if key in ORDER:
        for k in ORDER[ORDER.index(key):]:
            st.get("approvals", {}).pop(k, None)


def open_gate(st, gate):
    key = stage(gate)
    old = st.get("gate")
    if old and (stage(old) != key or old.get("answered")):
        raise Blocked("กรุณาจัดการจุดตรวจเดิมก่อน · " + old["title"])
    require(dict(st, gate=None), key)
    if key == "song" and "song" in st.get("reviewSteps", []) and not gate.get("pick"):
        raise Blocked("เปิดตัวเลือกเพลงด้วย --pick")
    if gate.get("pick") and not gate.get("items"):
        raise Blocked("ไม่มีรายการให้เลือก")
    invalidate(st, key)
    gate["token"] = uuid.uuid4().hex
    st.update(gate=gate, state="waiting", message=gate["title"])


def record(st):
    gate = st.get("gate") or {}
    answer = gate.get("answered")
    if not answer or not answer.get("at"):
        raise Blocked("ยังไม่ได้กดยืนยันจุดตรวจนี้ในโปรแกรม")
    key = stage(gate)
    if key in LABEL:
        price = {"credits": gate["credits"], "used": st.get("creditsUsed") or 0} if "credits" in gate else {}
        st.setdefault("approvals", {})[key] = dict(answer, token=gate.get("token"), **price)


def _sent(log, request):
    """A command with this click id is already in the log."""
    if not log.exists():
        return False
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            if json.loads(line).get("request") == request:
                return True
        except (ValueError, AttributeError):
            continue
    return False


def submit(d, cmd):
    """Serialize buttons across tabs. Only acknowledge a decision with a saved command."""
    path, log = d / "status.json", d / "commands.jsonl"
    with statusio.lock(path):
        st = statusio.read(path)
        gate = st.get("gate") or {}
        if cmd.get("request") and _sent(log, cmd["request"]):  # the same click twice
            return {"ok": True, "duplicate": True}
        approval = cmd["action"] == "approve"
        if approval:
            if (not gate or st.get("state") != "waiting" or cmd.get("gate") != gate.get("key")
                    or cmd.get("token") != gate.get("token")):
                raise Blocked("จุดตรวจเปลี่ยนแล้ว กรุณาดูข้อมูลล่าสุด")
            if gate.get("stale"):
                raise Blocked("แผนเปลี่ยนหลังคิดราคา กดคิดราคาใหม่ก่อนยืนยัน")
            pick = cmd.get("pick")
            if gate.get("pick"):
                if type(pick) is not int or not 1 <= pick <= len(gate["items"]):
                    raise Blocked("กรุณาเลือกจากรายการที่แสดง")
                cmd["note"] = "เลือก " + (gate["items"][pick-1].get("label") or f"อันที่ {pick}")
            elif pick is not None:
                raise Blocked("จุดตรวจนี้ไม่ต้องเลือกเวอร์ชัน")
            else:
                cmd["note"] = ""
            if cmd.get("files") or cmd.get("clip"):
                raise Blocked("ยืนยันจุดตรวจแยกจากคำสั่งแก้ไข")
            if gate.get("answered"):
                if gate["answered"].get("pick") != pick:
                    raise Blocked("เลือกเวอร์ชันอื่นไปแล้ว กรุณาดูข้อมูลล่าสุด")
                return {"ok": True, "duplicate": True}
        with log.open("ab", buffering=0) as f:
            pos = f.tell()
            try:
                data = (json.dumps(cmd, ensure_ascii=False) + "\n").encode()
                if f.write(data) != len(data):
                    raise OSError("Incomplete command")
                if approval:
                    gate["answered"] = dict(at=cmd["at"], pick=pick, note=cmd["note"])
                    statusio.write(path, st)
            except Exception:
                f.truncate(pos)
                raise
        return {"ok": True, "auto": bool(approval and gate.get("auto") and st.get("flowEnabled"))}
