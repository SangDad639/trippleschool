"""Run only in Triple Bot's own interpreter. Never open its account store."""

import asyncio
import os
import sys
from pathlib import Path
from core import APP_ROOT, ROOT, read, write, project, verification_request, clear_verification, pending_verification, update

def bridge_path():
    configured = os.getenv("TRIPLE_APP")
    if configured:
        return Path(configured).expanduser()
    for parent in APP_ROOT.parents:
        candidate = parent / "Triple-Bot" / "app"
        if (candidate / "triple_bot_app").is_dir():
            return candidate
    return APP_ROOT.parent / "Triple-Bot" / "app"


APP = bridge_path()
PROFILES = ROOT / "profiles"


def python_runtime():
    if not (APP / "triple_bot_app").is_dir():
        raise ValueError("ไม่พบไฟล์ Triple Bot กรุณาตรวจตำแหน่ง TRIPLE_APP")
    virtual = APP / ".venv/Scripts/python.exe"
    if virtual.is_file():
        return virtual
    current = Path(sys.executable)
    if not current.is_file():
        raise ValueError("ไม่พบ Python สำหรับบริการค้นหาและสร้างสื่อ")
    return current


async def search_with_focus(provider, folder, *, scheduled=False, **kwargs):
    """Route a focus click only to the search window already offered to the user."""
    original = provider.offer_wall_to_operator
    focus = folder / "shopee-focus.json"

    async def watch(proc):
        while proc.poll() is None:
            await asyncio.sleep(0.4)
            if not focus.is_file():
                continue
            try:
                target = read(focus)
                focus.unlink()
            except FileNotFoundError:
                continue
            request = pending_verification(folder)
            if (request and request["source"] == "search" and request["id"] == target
                    and proc.poll() is None):
                await asyncio.to_thread(provider.show_in_taskbar, proc)

    async def offer(conn, session, proc, *args, **options):
        if scheduled:
            # Decline the interactive prompt. Triple Bot returns the verification
            # error and closes its search session without retrying the request.
            return False
        watcher = asyncio.create_task(watch(proc))
        try:
            return await original(conn, session, proc, *args, **options)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)

    # This interpreter runs one isolated bridge command. The provider's progress
    # callback supplies only text, the offer hook owns the actual browser process.
    provider.offer_wall_to_operator = offer
    try:
        return await provider.fetch_offer_feeds(**kwargs)
    finally:
        provider.offer_wall_to_operator = original


async def run():
    sys.path.insert(0, str(APP))
    # Triple Bot also ships dependencies beside its source for the system Python.
    if not (APP / ".venv/Scripts/python.exe").is_file():
        deps = APP / f".pydeps{sys.version_info.major}{sys.version_info.minor}"
        if deps.is_dir():
            sys.path.insert(0, str(deps))
    os.environ["TRIPLE_META_MODE"] = "browser"
    from triple_bot_app.cdp_meta_ai import CdpMetaAi
    from triple_bot_app import cdp_shopee
    from triple_bot_app.cdp_shopee import ShopeeCdpError
    from triple_bot_app.launcher import find_chrome

    action, folder = sys.argv[1:3]
    d = Path(folder)
    if action == "probe":
        print("Triple Bot / Shopee + Meta AI", bool(find_chrome()))
    elif action == "pages":
        from triple_bot_app.facebook_cdp_dom import discover_js

        sys.stdout.buffer.write(discover_js().encode("utf-8"))
    elif action == "discover":
        from triple_bot_app.cdp_shopee import VERIFY_PROMPT
        job = read(d / "job.json")
        owner = project(job["id"])
        if d.parent == owner / "reserve":
            owner = d.parent

        async def progress(message):
            if message == VERIFY_PROMPT:
                verification_request(owner, "search")
            else:
                clear_verification(owner)

        words = read(d / "keywords.json")
        products = {}
        batches = [words] if job.get("single_batch") else [[word] for word in words]
        for batch in batches:
            try:
                raw = await search_with_focus(cdp_shopee, owner,
                    scheduled=bool(job.get("scheduled_search") and job.get("single_batch")),
                    profile=PROFILES / "shopee",
                    keywords=batch,
                    count=min(job.get("pull_count") or 40, 40),
                    comm_xtra=job.get("extra", False),
                    want_tabs=False,
                    progress=progress,
                )
            except ShopeeCdpError as exc:
                if not job.get("pull_count") or str(exc) not in {
                    "captcha",
                    "antibot",
                    "verify_traffic",
                    "http_429",
                    "not_logged_in",
                }:
                    raise
                write(d / "partial.json", str(exc))
                break
            finally:
                clear_verification(owner)
            for product in raw["products"]:
                if job.get("extra"):
                    product["isCommXtra"] = True
                products[(str(product.get("shopId")), str(product.get("itemId")))] = (
                    product
                )
            if raw.get("wall"):
                write(d / "partial.json", str(raw["wall"]))
                break
        write(d / "feed.json", list(products.values()))
    elif action == "render":
        from triple_bot_app import cdp_meta_ai as meta_provider
        import meta_media
        meta_media.configure(meta_provider)
        row = read(d / "product.json")
        client = meta_media.make_client(meta_provider, find_chrome(), PROFILES)
        for i, prompt in enumerate(row["prompts"]):
            if i not in row.get("frames", range(5)):
                continue
            file = d / f"raw{i}.png"
            clip = d / f"scene{i}.mp4"
            animate = i > 0 and row.get("motion")
            full_prompt = prompt + ". Preserve the exact product in the reference. Square 1:1."
            identity = meta_media.frame_identity(d,row,i,full_prompt)
            if meta_media.cached_frame(file,identity) and (not animate or clip.exists()):
                continue
            client.frame_file = d / f"raw{i}.request.json"
            client.frame_identity = identity
            async def progress(message):
                owner=project(row["owner"]) if row.get("owner") else d.parent
                status_file = owner / "status.json"
                if status_file.exists():
                    status = read(status_file)
                    if status.get("state") == "running" and status.get("stage") in ("create","regenerate"):
                        frames = row.get("frames", list(range(5)))
                        update(owner, message=f"ภาพ {frames.index(i) + 1}/{len(frames)} · " + message)

            await progress("กำลังเตรียมรับภาพจาก Meta AI")
            result = None if animate else await meta_media.recover(client, meta_provider, d, full_prompt)
            if result is None:
                if not animate and client.frame_file.exists() and read(client.frame_file).get("identity")==identity:
                    raise ValueError("ยังยืนยันภาพจากแชตเดิมไม่ได้ เก็บคำขอไว้โดยไม่หักโควตาซ้ำ")
                result = await meta_media.generate(client, meta_provider, d,
                    "",
                    "studio",
                    full_prompt,
                    media="image_video" if animate else "image",
                    options={
                        "aspect": "1:1",
                        "promptVideo": row.get(
                            "movement",
                            "Gentle cinematic camera movement around this exact product.",
                        )
                        + " Keep product shape, colors and label unchanged. No extra text or speech.",
                    },
                    attachments=[str(d / "reference.jpg")],
                    on_step=progress,
                )
            data = result.image_data if animate else result.data
            if not data or not result.mime.startswith(
                "video/" if animate else "image/"
            ):
                raise RuntimeError("Meta AI did not return an image")
            meta_media.save_frame(file,identity,data)
            await progress("บันทึกไฟล์ภาพแล้ว")
            if animate:
                temp = clip.with_suffix(".part")
                temp.write_bytes(result.data)
                temp.replace(clip)


async def main():
    try:
        await run()
    except Exception as error:
        from triple_bot_app.cdp_meta_ai import MetaAiQuotaExhausted
        if sys.argv[1] == "render":
            write(Path(sys.argv[2]) / "service-diagnostic.json", dict(
                error_type=type(error).__name__, message=str(error)[:2000],
            ))
            if isinstance(getattr(error, "debug", None), dict):
                write(Path(sys.argv[2]) / "meta-page-debug.json", error.debug)
            if isinstance(getattr(error, "screenshot", None), bytes):
                (Path(sys.argv[2]) / "meta-page-debug.png").write_bytes(error.screenshot)
        if isinstance(error, MetaAiQuotaExhausted) and sys.argv[1] == "render":
            write(Path(sys.argv[2]) / "service-error.json", dict(code="meta_quota_exhausted"))
        elif type(error).__name__ == "MetaAiSessionExpired" or str(error) == "not_logged_in":
            write(Path(sys.argv[2]) / "service-error.json", dict(code="login_required"))
        elif str(error).lower() == "captcha":
            write(Path(sys.argv[2]) / "service-error.json", dict(code="captcha"))
        raise


if __name__ == "__main__":
    asyncio.run(main())
