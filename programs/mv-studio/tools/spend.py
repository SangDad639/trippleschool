"""Rules that keep KIE credits safe: what is already promised, what the user approved, what may have been billed."""
import reviews
import statusio

BAHT = 0.17        # rough baht per KIE credit, for people
UNITS = "units.json"  # clips/units.json: reshoots (reshoot.py), rows like clips.json
UNSURE = ("{ids}: ส่งคำสั่งสร้างไปแล้วแต่ไม่ได้รับคำตอบ อาจคิดเครดิตไปแล้ว จึงไม่ส่งซ้ำเอง · เปิดประวัติที่ kie.ai/logs\n"
          "  พบงานนี้ → clips.py adopt . <คลิป> <task id>  (รับผลงานโดยไม่จ่ายซ้ำ)\n"
          "  ไม่พบ → ถามผู้ใช้ก่อน แล้วสั่งเดิมซ้ำโดยเติม --resend")


def unsure(clip):
    """The paid request was sent, but no task id came back (no answer, or the program was closed)."""
    return bool(clip.get("sent")) and not clip.get("task")


def unsure_text(clips):
    return UNSURE.format(ids=", ".join(c["id"] for c in clips))


def is_remake(clip):
    """A reshoot, or a clip that already has a picture. Remakes are agreed one by one, apart from the price of the plan."""
    return clip["id"].startswith("r") or bool(clip.get("version"))


def promised(clip):
    """The held credits of one row, while they may still be billed: a reshoot that was agreed, or a clip that is being
    made or was sent. A clip that stopped before anything was sent promises nothing."""
    import clips
    if clip.get("state") in ("done", "cancelled"):
        return 0
    under_way = clip.get("state") == "run" and not clips.stale_run(clip)
    return (clip.get("held") or 0) if clip["id"].startswith("r") or clip.get("task") or clip.get("sent") or under_way else 0


def held_everywhere(d, except_ids=(), remakes=True):
    """Credits promised to clips and reshoots that are not finished yet."""
    rows = [c for name in ("clips.json", UNITS) for c in statusio.read(d / "clips" / name, {"clips": []})["clips"]]
    return sum(promised(c) for c in rows if c["id"] not in except_ids and (remakes or not is_remake(c)))


def cap_of(d):
    job = statusio.read(d / "job.json", {}) if (d / "job.json").exists() else {}
    try:
        return float((job.get("budget") or {}).get("capCredits") or 0)
    except (TypeError, ValueError):
        return 0


def reserve_of(d):
    """Credits the user keeps for fixes: first takes may not use them, remakes may."""
    job = statusio.read(d / "job.json", {}) if (d / "job.json").exists() else {}
    try:
        return float((job.get("budget") or {}).get("reserveCredits") or 0)
    except (TypeError, ValueError):
        return 0


def reserve_left(d, reserve=None):
    """The part of the reserve that remakes did not take yet. Their credits are in used and held already."""
    st = statusio.read(d / "status.json", {}) if (d / "status.json").exists() else {}
    taken = float(st.get("remakeCredits") or 0) + held_everywhere(d) - held_everywhere(d, remakes=False)
    return max(0, (reserve_of(d) if reserve is None else reserve) - taken)


def used_of(d):
    st = statusio.read(d / "status.json", {}) if (d / "status.json").exists() else {}
    return float(st.get("creditsUsed") or 0)


def over_cap(d, chosen, estimate):
    """(text, over) for creditsUsed + held + estimate against job.json budget.capCredits. ("", False) without a cap.
    First takes also leave alone what the user keeps for fixes."""
    cap = cap_of(d)
    if not cap or not estimate:
        return "", False
    used, waiting = used_of(d), held_everywhere(d, {c["id"] for c in chosen})
    total = used + waiting + estimate
    kept = 0 if all(map(is_remake, chosen)) else reserve_left(d)
    limit = f"cap {cap:g}" + (f" - {kept:g} kept for fixes" if kept else "")
    parts = f"{used:g} credits used + {f'{waiting:g} held + ' if waiting else ''}{estimate:g} estimate"
    if total <= cap - kept:
        return f"budget: {parts} = {total:g} of {limit}", False
    return (f"OVER BUDGET: {parts} for {len(chosen)} clips = {total:g} > {limit} (job.json budget). "
            "Ask the user, then pass --over-cap to spend anyway."), True


def check_price(d, chosen, estimate):
    """The confirmed price covers the clips it was confirmed for. A dearer run cancels that confirmation."""
    path = d / "status.json"
    st = statusio.read(path) if path.exists() else {}
    approved = (st.get("approvals") or {}).get("video") or {}
    if "credits" not in approved:  # confirmed in 1.x: the cap still applies
        return
    spent = max(0.0, float(st.get("creditsUsed") or 0) - float(approved.get("used") or 0))
    left = approved["credits"] - spent - held_everywhere(d, {c["id"] for c in chosen}, remakes=False)
    if estimate <= left + 1e-6:
        return
    statusio.update(path, lambda state: reviews.invalidate(state, "video"))
    raise reviews.Blocked(f"ราคาใหม่ {estimate:g} เครดิต สูงกว่าส่วนที่ยืนยันไว้และยังเหลือ {max(0.0, left):g} เครดิต · "
                          "ยกเลิกการยืนยันเดิมแล้ว ต้องให้ผู้ใช้ยืนยันราคาอีกครั้ง")


def separate_remake(d, credits):
    """These credits were spent on a remake, which is agreed on its own: they do not count against the price confirmed
    for the first takes, and they come out of the reserve."""
    def fn(st):
        st["remakeCredits"] = float(st.get("remakeCredits") or 0) + credits
        approved = (st.get("approvals") or {}).get("video") or {}
        if "credits" in approved:
            approved["used"] = float(approved.get("used") or 0) + credits
    if (d / "status.json").exists():
        statusio.update(d / "status.json", fn)
