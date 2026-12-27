"""The phone page's own check, line by line: what this computer needs before any phone can work.

Pure: every line comes from the last scan and the files of this program, so showing it runs nothing and
changes nothing. What each phone needs is on that phone's card (``discovery.check``), in the same shape.
"""
LABELS = dict(adb="เครื่องมือ ADB ของโปรแกรม", server="ตัวกลางเชื่อมมือถือ (ADB server)", phones="มือถือที่เสียบอยู่",
              helper="ไฟล์ติดตั้งตัวช่วยพิมพ์ไทย")
NO_HELPER_FILE = ("โปรแกรมชุดนี้ยังไม่มีไฟล์ติดตั้ง · มือถือที่ Triple Bot ติดตั้งตัวช่วยไว้แล้วใช้ได้เลย "
                  "เครื่องอื่นให้อัปเดตโปรแกรมก่อน")


def line(key, status, text, fix=""):
    return dict(key=key, label=LABELS[key], status=status, text=text, fix=fix)


def _phones(devices, none_fix):
    if not devices:
        return line("phones", "warn", "ยังไม่พบมือถือ", none_fix)
    ready = sum(d["state"] == "ready" for d in devices)
    if ready < len(devices):
        return line("phones", "warn", f"พบ {len(devices)} เครื่อง ใช้ได้ {ready} เครื่อง",
                    "ทำตามคำแนะนำที่การ์ดของเครื่องที่ยังไม่พร้อม")
    return line("phones", "pass", f"พบ {len(devices)} เครื่อง เชื่อมต่อได้ทุกเครื่อง")


def lines(live, helper_file):
    """``live`` is the last scan of this launch (None: not looked yet)."""
    helper = line("helper", "warn", "ไม่พบไฟล์", NO_HELPER_FILE)
    if helper_file:
        helper = line("helper", "pass", "มีไฟล์ที่ตรวจแล้ว · ติดตั้งเมื่อคุณกดปุ่มที่การ์ดของเครื่องเท่านั้น")
    if not live:
        return [*(line(k, "unknown", "ยังไม่ได้ตรวจในรอบนี้", "กดค้นหาเครื่องใหม่")
                  for k in ("adb", "server", "phones")), helper]
    if live["code"] == "adb_missing":
        return [line("adb", "fail", live["reason"], live["fix"]), line("server", "unknown", "รอเครื่องมือ ADB ก่อน"),
                line("phones", "unknown", "รอเครื่องมือ ADB ก่อน"), helper]
    adb = line("adb", "pass", "พร้อมใช้ · เป็นรุ่นที่ตรวจแล้ว")
    if not live["ok"]:
        return [adb, line("server", "fail", live["reason"], live["fix"]),
                line("phones", "unknown", "รอตัวกลางเชื่อมมือถือก่อน"), helper]
    return [adb, line("server", "pass", "ตอบปกติ"), _phones(live["devices"], live["fix"]), helper]
