"""Phase 6: the script and the three captions (creative_plan.py). Contract in providers.py.

The script gets one correction round. A new video example has a separate cached style analysis. An accepted plan is saved before it is returned,
so a program closed right after the answer does not ask again.

A look-only test ("ดูสินค้าและลิงก์ 1 ครั้ง") ends here without asking anything: it promised a product
and a link only. Scripts and clips for it are made on the clip page, when the person asks. A clip test
(``task["clipTest"]``) goes on to the script and the clip, and stops there: nothing is ever posted.

Tests swap the AI with ``provider.creative_ai`` (same signature as ``ai.cli_json``). With
``SHOPEE_AUTO_NO_AI=1`` in the environment the real Codex is never called.
"""
import os

import ai
import creative_plan
from errors import ServiceError
import legs

LOOK_ONLY = "เลือกสินค้าและสร้างลิงก์แล้ว · เขียนบทและสร้างคลิปทดลองได้ที่หน้าทดลองสร้างคลิป"
NO_AI = "SHOPEE_AUTO_NO_AI"
STYLES_WAIT = 60


def _refuse(request, folder, images=()):
    raise ServiceError("technical", "ปิดการเรียก Codex ไว้ (SHOPEE_AUTO_NO_AI)", nothing_sent=True)


def ai_for(provider):
    """The function that writes the script: the provider's own when it has one, else Codex."""
    ask = getattr(provider, "creative_ai", None) or getattr(provider, "cli_json", None)
    if ask:
        return ask
    return _refuse if os.environ.get(NO_AI) == "1" else ai.cli_json


def perform(provider, task, state, step):
    if legs.intent_of(task) == "preview" and not task.get("clipTest"):
        return dict(stop=True, asked=True, note=LOOK_ONLY)
    folder = provider.engine.root / "tasks" / task["id"]
    catalog = provider.catalog()
    try:
        frozen = creative_plan.ensure_style_set(task, catalog, folder)
    except creative_plan.StylesUnavailable as exc:
        return dict(wait=STYLES_WAIT, note=str(exc))
    except ValueError as exc:
        return dict(stop=True, note=str(exc))
    options = creative_plan.style_set(task)
    selected = next((style for style in options if style["id"] == task.get("design")), options[0] if options else None)
    if selected and selected.get("video"):
        from meta_clip10.video import prepare
        from meta_clip10.store import ClipError
        destinations = [k for k, v in (task.get("config", {}).get("dest") or {}).items() if v]
        channel = "basket" if destinations == ["ph"] else "none"
        try:
            ask = ai_for(provider)
            if ask is ai.cli_json:
                import meta_render
                folder.mkdir(parents=True, exist_ok=True)
                reference = folder / "reference.jpg"
                if not reference.is_file():
                    (getattr(provider, "fetch_reference", None) or meta_render.fetch_reference)(task["product"]["image"], reference)
                from pathlib import Path
                from meta_clip10.reference_style import planner
                ask = planner(ai.cli_json, provider.center, selected,
                              Path(__file__).resolve().parents[1] / "bin" / "ffmpeg")
            job = prepare(folder, selected["video"], task["product"], ask, channel)
        except ClipError as exc:
            return dict(stop=True, note=str(exc))
        plan = job["plan"]
        captions = dict(fb=plan["caption"], yt=plan["caption"][:100], ph=plan["caption"][:150])
        return dict(styleSet=frozen, creative=dict(style=selected["id"], styleName=selected["name"],
                    length=job["seconds"], parts=[scene["speech"] for scene in plan["scenes"]],
                    script=" ".join(scene["speech"] for scene in plan["scenes"]),
                    captions=captions, videoJob=job["id"]))
    kept = creative_plan.saved(task, folder)
    if kept:
        return dict(creative=kept, styleSet=creative_plan.ensure_style_set(task, None, folder))
    try:
        plan = creative_plan.create_creative(task, catalog, ai_for(provider), folder)
    except creative_plan.StylesUnavailable as exc:      # offline, not withdrawn: wait, nothing was asked
        return dict(wait=STYLES_WAIT, note=str(exc))
    except creative_plan.CreativeRejected as exc:
        return dict(stop=True, note=str(exc) + " · แก้บทเองได้ที่หน้าทดลองสร้างคลิป")
    except ValueError as exc:       # the task itself lacks what a script needs: nothing to retry
        return dict(stop=True, note=str(exc))
    # the styles frozen before the AI was asked (style-set.json) go back onto the task with the plan
    return dict(creative=plan, styleSet=task.get("styleSet"))
