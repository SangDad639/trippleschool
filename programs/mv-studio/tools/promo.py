"""The weeks around the release day: what to post when, which files it needs, and what the owner films with a phone.

Every entry is a number of days from the release date (edit/release.json), so moving the date moves the whole table.
Nothing is posted from here: the table can be saved as CSV or ICS for a calendar app.
"""
import csv
import datetime
import io
from pathlib import Path

import release_pack
import reviews

# id: (days from the release, time, where, what, needed files, how to film it)
PLAN = {
    "tease": (-14, "19:00", "ทุกช่องทาง", "บอกว่าเพลงใหม่กำลังมา ลงโปสเตอร์พร้อมวันปล่อย", ("poster",), ()),
    "story": (-11, "12:00", "TikTok / Reels", "คลิปถ่ายเอง: เพลงนี้มาจากเรื่องอะไร", (), (
        "ถือมือถือแนวตั้ง หันหน้าเข้าหาแสงหน้าต่าง ถ่าย 20–30 วินาที", "ประโยคแรกเล่าเหตุการณ์จริงที่ทำให้เขียนเพลงนี้ ไม่ต้องแนะนำตัว", "จบด้วยร้องท่อนฮุกสด ๆ หนึ่งประโยค แล้วบอกวันปล่อย")),
    "teaser": (-9, "19:00", "YouTube / Facebook", "ปล่อยทีเซอร์", ("teaser",), ()),
    "hook_first": (-6, "18:00", "TikTok / Reels / Shorts", "คลิปฮุก 15 วินาที ให้คนจำทำนองก่อน", ("hook15",), ()),
    "behind": (-4, "12:00", "Story / Reels", "คลิปถ่ายเอง: ตอนทำเพลง", (), (
        "ถ่ายหน้าจอโปรแกรมทำเพลงหรือสมุดเนื้อเพลงใกล้ ๆ 5 วินาที", "ถ่ายตัวเองฟังเพลงนี้ด้วยหูฟัง 5 วินาที แล้วสลับกลับไปที่เนื้อเพลง", "ใส่ท่อนที่ชอบที่สุดเป็นเสียงประกอบ พิมพ์บนจอว่าทำไมถึงชอบท่อนนี้")),
    "cover": (-2, "19:00", "ทุกช่องทาง", "เปิดปกซิงเกิล ให้คนเลือกปก YouTube ที่ชอบ", ("single", "covers"), ()),
    "eve": (-1, "20:00", "Story", "นับถอยหลังวันสุดท้าย ใช้ลูปสั้นเป็นพื้นหลัง", ("canvas",), ()),
    "release": (0, "19:00", "YouTube และทุกช่องทาง", "ปล่อย MV เต็มเพลง ใส่คำบรรยายและแฮชแท็ก ปักหมุดคอมเมนต์แรก", ("mv", "covers", "texts"), ()),
    "thanks": (1, "12:00", "Story / Reels", "คลิปถ่ายเอง: อ่านคอมเมนต์แรก ๆ", (), (
        "อัดหน้าจอคอมเมนต์ที่คนพูดถึงท่อนในเพลง 3–4 อัน", "ถ่ายหน้าตัวเองตอนอ่าน ตอบสั้น ๆ ทีละอัน", "ชวนให้คนบอกท่อนที่ชอบในคอมเมนต์")),
    "sing_along": (3, "18:00", "YouTube / Facebook", "ลง MV พร้อมเนื้อร้องให้ร้องตาม", ("mv_sub",), ()),
    "hook_second": (5, "18:00", "TikTok / Reels / Shorts", "คลิปฮุก 30 วินาที", ("hook30",), ()),
    "duet": (8, "18:00", "TikTok / Reels", "คลิปถ่ายเอง: ร้องท่อนฮุกแล้วเว้นที่ให้คนร้องต่อ", (), (
        "ยืนครึ่งซ้ายของจอ เว้นครึ่งขวาว่างไว้ให้คนมาดูเอ็ต", "ร้องครึ่งแรกของฮุก แล้วเงียบให้คนร้องต่อ", "พิมพ์บนจอว่า “ร้องต่อท่อนนี้ให้หน่อย”")),
    "week_two": (14, "19:00", "ทุกช่องทาง", "สรุปสองสัปดาห์แรก ขอบคุณคนฟัง และลงคลิปฮุกที่คนดูเยอะที่สุดอีกครั้ง", ("hook15",), ()),
}


def day(iso):
    return datetime.date.fromisoformat(iso)


def calendar(d, today=None):
    """{"rev", "date", "days": [{id, date, time, where, what, note, needs, missing, film, done, late}]}, in order of date."""
    doc, today = release_pack.load(d), today or datetime.date.today()
    if not doc["date"]:
        return {"rev": doc["rev"], "date": "", "days": []}
    items = {i["id"]: i for i in release_pack.offer(d)["items"]}
    out = []
    for key, (offset, time, where, what, needs, film) in PLAN.items():
        when = day(doc["date"]) + datetime.timedelta(days=offset + doc["moved"].get(key, 0))
        out.append({"id": key, "date": when.isoformat(), "time": time, "where": where, "what": what, "note": doc["notes"].get(key, ""), "needs": list(needs),
                    "missing": [{"id": n, "name": items[n]["name"]} for n in needs if n in items and not items[n]["ready"]], "film": list(film),
                    "done": key in doc["done"], "late": when < today and key not in doc["done"]})
    return {"rev": doc["rev"], "date": doc["date"], "days": sorted(out, key=lambda x: (x["date"], x["time"]))}


def _cell(text):
    """Excel must show words that begin like a formula as words."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _fold(line):
    """ICS lines are at most 75 bytes; a Thai letter is three and must stay whole."""
    out, now = [], ""
    for ch in line:
        if len((now + ch).encode()) > 73:
            out.append(now)
            now = " "
        now += ch
    return "\r\n".join([*out, now])


def _ics_text(text):
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics(title, days):
    stamp = f"{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%M%SZ}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MV Studio//Release calendar//TH", "CALSCALE:GREGORIAN"]
    for x in days:
        start = datetime.datetime.fromisoformat(f"{x['date']}T{x['time']}")
        lines += ["BEGIN:VEVENT", f"UID:{x['id']}-{x['date']}@mvstudio", f"DTSTAMP:{stamp}", f"DTSTART:{start:%Y%m%dT%H%M%S}",
                  f"DTEND:{start + datetime.timedelta(minutes=30):%Y%m%dT%H%M%S}", f"SUMMARY:{_ics_text(title + ' · ' + x['what'])}",
                  f"DESCRIPTION:{_ics_text(chr(10).join(p for p in (x['where'], x['note'], *x['film']) if p))}", "END:VEVENT"]
    return "\r\n".join(map(_fold, [*lines, "END:VCALENDAR"])) + "\r\n"


def export(d):
    """Write the table as CSV (opens in Excel) and ICS (for a calendar app)."""
    days, doc = calendar(d)["days"], release_pack.load(d)
    if not days:
        raise reviews.Blocked("เลือกวันปล่อยเพลงก่อน")
    folder = release_pack.folder_of(d)
    folder.mkdir(parents=True, exist_ok=True)
    table = io.StringIO()
    rows = csv.writer(table, lineterminator="\r\n")
    rows.writerow(["วันที่", "เวลา", "ช่องทาง", "สิ่งที่ลง", "ไฟล์ที่ใช้", "ไฟล์ที่ยังขาด", "วิธีถ่ายเอง", "โน้ต", "เสร็จแล้ว"])
    names = {k: v[0] for k, v in release_pack.ITEMS.items()}
    for x in days:
        rows.writerow([x["date"], x["time"], *map(_cell, (x["where"], x["what"], ", ".join(names[n] for n in x["needs"]), ", ".join(m["name"] for m in x["missing"]),
                                                           " / ".join(x["film"]), x["note"])), "ใช่" if x["done"] else ""])
    files = {"csv": folder / "ปฏิทินโปรโมต.csv", "ics": folder / "ปฏิทินโปรโมต.ics"}
    files["csv"].write_bytes(table.getvalue().encode("utf-8-sig"))
    files["ics"].write_bytes(_ics(doc["title"], days).encode("utf-8"))
    return files
