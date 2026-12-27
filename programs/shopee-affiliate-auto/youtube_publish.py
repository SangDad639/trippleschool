"""YouTube Shorts on the chosen channel. The posting rules are the shared ones in facebook_publish.py.

Ported from Triple Bot (read only, never imported): ``youtube_publish.py`` (a "published" window is not proof
until the video reads back as public) and ``youtube_comment.py`` (a link comment is looked for on the kept video
id before one is written). Links in a Short's description and comments cannot be tapped by viewers; every answer
says so, next to where the link was put.

The browser side is youtube_site.py ("ยังไม่ได้ทดสอบกับบัญชีจริง").
"""
import re

import facebook_publish as flow
from errors import ServiceError
from youtube_site import YouTubeSite, open_site      # noqa: F401 - steps/youtube.py and the tests open it here

TITLE_MAX = 100
DESCRIPTION_MAX = 5000
SHORTS_NOTE = "ลิงก์ใน YouTube Shorts กดไม่ได้ ทั้งในคำอธิบายและคอมเมนต์ ผู้ชมต้องคัดลอกไปเปิดเอง"
WHERE = dict(caption="ลิงก์อยู่ในคำอธิบาย", comment="ลิงก์อยู่ในคอมเมนต์แรก")


def _clean(text, limit):
    """Studio refuses angle brackets in a title or description."""
    return re.sub(r"[<>]", "", text or "").strip()[:limit]


def title_of(task, caption):
    value = ((task.get("creative") or {}).get("captions") or {}).get("yt")
    title = value.get("title") if isinstance(value, dict) else ""
    first_line = caption.splitlines()[0] if caption else ""
    return _clean(title or first_line, TITLE_MAX)


def pick_channel(account, dest):
    """The channel saved on the Row, or the account's only channel. Anything else waits for a person:
    with several channels and none chosen, a Short is never posted to a guessed one."""
    channels = account.get("channels") or []
    if not channels:
        raise flow.hold("ยังไม่รู้ช่อง YouTube ของบัญชีนี้ กดตรวจบัญชีเพื่อโหลดช่อง", "target")
    wanted = str(dest.get("channel") or "")
    if not wanted and len(channels) > 1:
        raise flow.hold("บัญชีนี้มีหลายช่อง เลือกช่อง YouTube ในชุดก่อน", "target")
    wanted = wanted or str(channels[0].get("id"))
    channel = next((c for c in channels if str(c.get("id")) == wanted), None)
    if not channel:
        raise flow.hold("ไม่พบช่องที่เลือกในบัญชีนี้ กดตรวจบัญชีเพื่อโหลดช่องใหม่ หรือเลือกช่องใหม่ในชุด",
                        "target")
    return dict(channel)


def build_job(provider, task, state, step):
    dest = task["config"]["dest"][step]
    account = flow.find_account(state, dest, "yt")
    channel = pick_channel(account, dest)
    caption, marker = flow.caption_of(task, step), flow.marker_for(task["id"])
    placement, link = dest.get("link", "comment"), task.get("affiliate") or ""
    tail = (f"\n\n{flow.LINK_LEAD}{link}" if placement == "caption" else "") + "\n\n" + marker
    if caption and len(_clean(caption, DESCRIPTION_MAX)) + len(tail) > DESCRIPTION_MAX:
        raise ServiceError("technical", "คำอธิบาย YouTube ยาวเกินไป", nothing_sent=True)
    return flow.Job(dest=step, task_id=task["id"], account=account, target=channel, placement=placement,
                    folder=provider.engine.root / "tasks" / task["id"], leg=task["legs"][step], link=link,
                    caption=caption and _clean(caption, DESCRIPTION_MAX) + tail, title=title_of(task, caption),
                    clip=lambda: flow.clip_path(provider.engine.root, task),
                    where=WHERE.get(placement, ""), notes=[SHORTS_NOTE])
