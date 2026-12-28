"""Smart Budget Director: what this song can look like for the money, keeping some for fixes.

quote() is arithmetic on the storyboard: for every resolution, the price of the clips that are not made yet, and which
quiet shots would have to be still pictures to fit. Nothing is sent and nothing is written. apply() saves the choice as
an ordinary storyboard edit; making the clips still needs the price confirmation in the job page.
"""
import hashlib
import json
import math
from pathlib import Path

import reviews
import spend
import statusio
import storyboard
import timeline
from timeline_ops import FPS, length

RESOLUTIONS = ("1080P", "720P", "480P")
IMAGE_PRICE = {"nano-banana-3": 6, "gpt-image-2-6": 15, "agent-nano-banana": 0, "agent-gpt-image": 0}  # credits per picture
MAX_STILL_SHARE = 0.5
FEW_STILLS = 0.2
STILL_S = (1.0, 8.0)  # a shorter one cannot be a clip, a longer one looks frozen


def _amounts(credits, reserve):
    if any(type(n) not in (int, float) or not math.isfinite(n) for n in (credits, reserve)) or credits <= 0 or not 0 <= reserve < credits:
        raise reviews.Blocked("ใส่งบมากกว่า 0 และเงินสำรองน้อยกว่างบ")


def _job(d):
    return statusio.read(Path(d) / "job.json", {}) if (Path(d) / "job.json").exists() else {}


def image_price(job):
    """Credits per picture, None when this image model has no known price."""
    return IMAGE_PRICE.get((job.get("models") or {}).get("imageId"))


def _billed(plan):
    """Billed video seconds of the clips that are still to be made."""
    import clips
    return sum(clips.call_window(c)[1] for c in plan["clips"] if storyboard.is_plan(c) and not c.get("still"))


def _candidates(tl):
    """Shots that may stand still, best first: long and wordless before short ones."""
    fits = [s for s in tl["shots"] if not s["locked"] and not s["sung"] and STILL_S[0] <= length(s) / FPS <= STILL_S[1]
            and not (tl["cast"].get(s["clip"]) or {}).get("still")]
    return sorted(fits, key=lambda s: (-length(s), s["start"]))


def _ladder(tl, cj):
    """[(ids of still shots, billed video seconds)]: each step replaces one more shot and is cheaper than the last."""
    steps = [([], _billed(cj))]
    now, order = tl, [s["id"] for s in tl["shots"]]
    limit = MAX_STILL_SHARE * tl["frames"]
    for shot in _candidates(tl):
        ids, secs = steps[-1]
        near = {order[k] for k in (order.index(shot["id"]) - 1, order.index(shot["id"]) + 1) if 0 <= k < len(order)}
        used = sum(length(s) for s in tl["shots"] if s["id"] in ids)
        if near & set(ids) or used + length(shot) > limit:  # two stills in a row look like a slide show
            continue
        try:
            tried = storyboard.still(now, shot["id"], True)
            _, plan, _ = storyboard.settle(tl, tried, cj)
        except reviews.Blocked:
            continue
        cheaper = _billed(plan or cj)
        if cheaper < secs:
            now = tried
            steps.append(([*ids, shot["id"]], cheaper))
    return steps


def _option(tl, res, rate, steps, image, spendable, existing):
    price = lambda step: step[1] * rate + (existing + len(step[0])) * (image or 0)  # noqa: E731
    allowed = steps if image is not None else steps[:1]
    chosen = next((s for s in allowed if price(s) <= spendable), min(allowed, key=price))
    ids, credits = chosen[0], price(chosen)
    share = sum(length(s) for s in tl["shots"] if s["id"] in ids) / tl["frames"]
    return {"res": res, "credits": credits, "baht": credits * spend.BAHT, "seconds": chosen[1], "stills": ids,
            "images": (existing + len(ids)) * (image or 0), "stillShare": round(share, 3),
            "fits": credits <= spendable and (image is not None or not existing)}


def quote(d, *, credits=None, reserve=None):
    d = Path(d)
    return _quote(d, timeline.view(d), credits, reserve)


def _quote(d, tl, credits, reserve):
    import clips
    import stills
    job = _job(d)
    credits = credits if credits is not None else spend.cap_of(d)
    reserve = reserve if reserve is not None else spend.reserve_of(d)
    _amounts(credits, reserve)
    credits, reserve = float(credits), float(reserve)
    cj = statusio.read(d / "clips/clips.json")
    image, steps = image_price(job), _ladder(tl, cj)
    spendable = credits - spend.reserve_left(d, reserve) - spend.used_of(d) - spend.held_everywhere(d)
    started = any(not storyboard.is_plan(c) for c in cj["clips"])
    names = [clips.video_resolution(d) or "480P"] if started else RESOLUTIONS
    missing = sum(bool(c.get("still")) and storyboard.is_plan(c) and not stills.picture(d, c["id"]) for c in cj["clips"])
    options = [_option(tl, res, clips.RATE[res], steps, image, spendable, missing) for res in names]
    key = [tl["rev"], credits, reserve, spendable, job.get("models"), options]
    fingerprint = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    fits = [o for o in options if o["fits"]]  # sharper pictures are not worth turning much of the song into stills
    best = next((o["res"] for o in fits if o["stillShare"] <= FEW_STILLS), fits[0]["res"] if fits else None)
    needs = min(o["credits"] for o in options) + credits - spendable
    return {"quote": fingerprint, "rev": tl["rev"], "credits": credits, "reserve": reserve,
            "spendable": spendable, "options": options, "best": best, "needs": needs,
            "advice": _advice(best, needs, image)}


def _advice(best, needs, image):
    unknown = "" if image is not None else " · ยังไม่ทราบราคาภาพของโมเดลนี้ จึงไม่เสนอภาพนิ่ง"
    if best is None:
        return f"งบไม่พอสำหรับเพลงนี้ ต้องมีอย่างน้อย {needs:,.0f} เครดิต (~฿{needs * spend.BAHT:,.0f}){unknown}"
    return f"ทำได้ที่ {best}{unknown}"


def apply(d, *, res, stills, credits, reserve, rev, request, quote_id=None):
    """Save a proposal: still shots, resolution, cap and reserve. Sends nothing."""
    d = Path(d)
    _amounts(credits, reserve)
    if res not in RESOLUTIONS:
        raise reviews.Blocked("เลือกความละเอียดที่รองรับ")
    def edit(tl):
        current = _quote(d, tl, credits, reserve)
        if quote_id is not None and quote_id != current["quote"]:
            raise timeline.Stale("ราคาเปลี่ยนแล้ว กรุณาคำนวณงบใหม่")
        if not any(o["res"] == res and o["stills"] == stills and o["fits"] for o in current["options"]):
            raise reviews.Blocked("แผนนี้เกินงบหรือใช้กับงานปัจจุบันไม่ได้ กรุณาคำนวณอีกครั้ง")
        for sid in stills:
            tl = storyboard.still(tl, sid, True)
        return {**tl, "budgetSettings": {"res": res, "limits": {"capCredits": credits, "reserveCredits": reserve}}}
    return timeline.change(d, edit, rev=rev, request=request)
