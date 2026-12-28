"""Phase 6: the clip from Meta AI (render_plan.py, meta_render.py). Contract in providers.py.

Runs in the Meta AI account's Chrome profile, taken with account_checks.ready_profile(…, "make"):
that holds the profile for this step alone (so the queue and the clip page never drive one account at
the same time), checks a stale sign-in again first, and refuses an account that cannot make clips.

Tests swap the page with ``provider.meta_pages(profile) -> open_page``. With ``SHOPEE_AUTO_NO_AI=1`` in
the environment the real Meta AI page is never opened.
"""
import os

import account_checks
import clip_store
from errors import ServiceError
import meta_render

NO_AI = "SHOPEE_AUTO_NO_AI"


def pages_for(provider):
    pages = getattr(provider, "meta_pages", None)
    if pages:
        return pages
    if os.environ.get(NO_AI) == "1":
        raise ServiceError("technical", "ปิดการเปิด Meta AI ไว้ (SHOPEE_AUTO_NO_AI)", nothing_sent=True)
    return meta_render.chrome_pages


def _kept(provider, task, folder, result):
    """A finished clip is also listed on the post queue page (features/media.py)."""
    clip = folder / "clip.mp4"
    if isinstance(result, dict) and not result.get("wait") and not result.get("stop") and clip.is_file():
        from features import media
        try:
            media.adopt(provider.engine.root, task["id"], clip)
        except ValueError:      # kept as evidence; the render checks already judged it
            pass
    return result


def perform(provider, task, state, step):
    if not (task.get("creative") or {}).get("parts"):
        raise ServiceError("technical", "ยังไม่มีบทพูดที่ผ่านการตรวจ", nothing_sent=True)
    account_id = (task.get("config") or {}).get("ai")
    if not account_id or not any(a["id"] == account_id and a["service"] == "ai" for a in state["accounts"]):
        raise ServiceError("technical", "ชุดนี้ยังไม่ได้เลือกบัญชี Meta AI", nothing_sent=True)
    clip_store.require_room(provider.engine.root)
    pages = pages_for(provider)       # before any Chrome is touched, also the sign-in check
    folder = provider.engine.root / "tasks" / task["id"]
    join = getattr(provider, "join_parts", None) or meta_render.plan_mod.join_parts
    try:
        with account_checks.ready_profile(provider, account_id, "make",
                                          reserved=account_checks.queue_keys(task, state, step)) as (account, profile):
            if task["creative"].get("videoJob"):
                from meta_clip10.video import QueueHost, generate
                from meta_clip10.pipeline import NeedsConfirm
                import media_tools
                import video_artifact
                reference=folder/"reference.jpg"
                if not reference.is_file():
                    (getattr(provider,"fetch_reference",None) or meta_render.fetch_reference)(task["product"]["image"],reference)
                from .creative import ai_for
                host=QueueHost(pages(profile),bundled_ffmpeg=media_tools.BUNDLED,review_titles=ai_for(provider))
                host.errors=meta_render
                try:
                    clip=generate(host,folder,{"id":task["creative"]["videoJob"]},reference,folder/"clip.mp4")
                except meta_render.MetaPending:
                    return dict(wait=120,note="Meta กำลังสร้างวิดีโอ จะตรวจผลที่แชทเดิม")
                except NeedsConfirm:
                    return dict(wait=300,note="คำขอ Meta เดิมยังยืนยันไม่ได้ จะตรวจซ้ำโดยไม่ส่งเพิ่ม")
                tid=task["id"]
                artifact=video_artifact.build(tid,clip,source="meta",url=f"/api/clip-file?task={tid}&kind=clip",
                                             parts=len(task["creative"]["parts"]))
                return _kept(provider,task,folder,dict(video=artifact,note="สร้างวิดีโอจากเทมเพลตแล้ว"))
            result = meta_render.render(task, folder, pages(profile), join=join,
                                        fetch=getattr(provider, "fetch_reference", None))
        return _kept(provider, task, folder, result)
    except meta_render.MetaSignedOut as exc:
        raise ServiceError("login", str(exc) or "Meta AI ต้องเข้าสู่ระบบอีกครั้ง", nothing_sent=True) from exc
    except meta_render.MetaQuota as exc:
        raise ServiceError("credit", str(exc)[:200]) from exc
    except meta_render.MetaNotSent as exc:
        raise ServiceError("technical", str(exc)[:200], nothing_sent=True) from exc
    except ValueError as exc:       # the plan or the finished clip did not pass its checks
        return dict(stop=True, note=str(exc)[:300])
