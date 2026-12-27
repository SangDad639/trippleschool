"""Studio's adapter for Meta result tiles whose CDN preview failed to load."""
import asyncio
import hashlib
import json
from io import BytesIO
import re
from urllib.parse import urlsplit

from core import read, write

RESULT_IMAGES_JS = r"""(() => [...document.querySelectorAll('img')]
  .filter(i => /^gallery\//.test(i.alt || '')
    || !!i.closest('[aria-label="View media"],[aria-label="ดูสื่อ"]'))
  .filter(i => !i.closest('nav,[aria-label="Your message"],[aria-label="ข้อความของคุณ"]'))
  .filter(i => !/^(Open|เปิด) /.test((i.closest('[aria-label]') || {getAttribute: () => ''})
    .getAttribute('aria-label') || ''))
  .map(i => i.currentSrc || i.src)
  .filter(src => /^https:\/\//.test(src)))()"""


def validate_image(data):
    from PIL import Image
    with Image.open(BytesIO(data)) as image:
        if min(image.size) < 256:
            raise ValueError("Meta AI ส่งภาพขนาดเล็กเกินไป")
        image.verify()


def frame_identity(folder, row, index, prompt):
    source = hashlib.sha256((folder/"reference.jpg").read_bytes()).hexdigest()
    detail = [row["key"],index,prompt,source]
    return hashlib.sha256(json.dumps(detail,ensure_ascii=False).encode()).hexdigest()


def cached_frame(file, identity):
    marker = file.with_suffix(".frame.json")
    if not marker.exists() or not file.is_file():
        return False
    record = read(marker)
    if record.get("identity") != identity:
        return False
    try:
        data = file.read_bytes()
        if record.get("image") != hashlib.sha256(data).hexdigest():
            return False
        validate_image(data)
        return True
    except (OSError,ValueError):
        return False


def save_frame(file, identity, data):
    validate_image(data)
    temporary = file.with_suffix(".part")
    temporary.write_bytes(data)
    temporary.replace(file)
    write(file.with_suffix(".frame.json"),dict(identity=identity,image=hashlib.sha256(data).hexdigest()))


def configure(provider):
    # A marked result URL remains usable even when <img>.naturalWidth is zero.
    provider._RESULT_IMAGES_JS = RESULT_IMAGES_JS


BROKEN_RESULT_JS = r"""(() => {
  const images = [...document.querySelectorAll('img')].filter(i => /^gallery\//.test(i.alt || '')
    && !i.closest('nav,[aria-label="Your message"],[aria-label="ข้อความของคุณ"]')
    && !/^(Open|เปิด) /.test((i.closest('[aria-label]') || {getAttribute: () => ''}).getAttribute('aria-label') || ''));
  const composer = document.querySelector('[data-testid="composer-input"]');
  return {url:location.href, broken:images.some(i=>i.complete && !i.naturalWidth),
    typing:!!composer && !!(composer.innerText||'').trim()};
})()"""

SUBMISSION_JS = r"""(() => ({
  url:location.href,
  messages:[...document.querySelectorAll('[aria-label="Your message"],[aria-label="ข้อความของคุณ"]')]
    .map(e=>e.innerText||'')
}))()"""


class SubmissionLost(Exception):
    pass


def make_client(provider, *args):
    class StudioMetaAi(provider.CdpMetaAi):
        def __init__(self, *values):
            super().__init__(*values)
            self.refreshed_results = set()
            self.broken_polls = {}

        async def _type_and_send(self, conn, session, text):
            await asyncio.sleep(0.8)
            prefix = " ".join(text.split())[:60]
            before = await super()._eval(conn, session, SUBMISSION_JS) or {}
            baseline = sum(prefix in " ".join(message.split()) for message in before.get("messages", []))
            await super()._type_and_send(conn, session, text)
            state = {}
            confirmed_url = None
            for _ in range(15):
                state = await super()._eval(conn, session, SUBMISSION_JS) or {}
                matches = sum(prefix in " ".join(message.split()) for message in state.get("messages", []))
                parsed = urlsplit(state.get("url", ""))
                if matches > baseline and re.fullmatch(r"/prompt/[a-f0-9-]{36}", parsed.path):
                    if confirmed_url == state["url"]:
                        if getattr(self,"frame_file",None):
                            write(self.frame_file,dict(identity=self.frame_identity,url=confirmed_url))
                        return
                    confirmed_url = state["url"]
                else:
                    confirmed_url = None
                await asyncio.sleep(1)
            parsed = urlsplit(state.get("url", ""))
            debug, screenshot = await self._capture_debug(conn, session)
            if (parsed.scheme == "https" and parsed.hostname in ("meta.ai", "www.meta.ai")
                    and parsed.path in ("", "/") and not state.get("messages")):
                error = SubmissionLost("Meta AI กลับหน้าเริ่มต้นก่อนบันทึกคำขอ")
                error.debug, error.screenshot = debug, screenshot
                raise error
            raise provider.MetaAiRenderError("ยังยืนยันไม่ได้ว่า Meta AI รับข้อความแล้ว", debug=debug, screenshot=screenshot)

        async def _eval(self, conn, session, expression, **kwargs):
            result = await super()._eval(conn, session, expression, **kwargs)
            if expression != RESULT_IMAGES_JS or result:
                return result
            state = await super()._eval(conn, session, BROKEN_RESULT_JS) or {}
            url = state.get("url", "")
            parsed = urlsplit(url)
            if (not state.get("broken") or state.get("typing") or url in self.refreshed_results
                    or parsed.scheme != "https" or parsed.hostname not in ("meta.ai", "www.meta.ai")
                    or not re.fullmatch(r"/prompt/[a-f0-9-]{36}", parsed.path)):
                return result
            if await super()._eval(conn, session, provider._BUSY_JS):
                return result
            self.broken_polls[url] = self.broken_polls.get(url, 0) + 1
            if self.broken_polls[url] < 3:
                return result
            self.refreshed_results.add(url)
            await conn.cmd("Page.navigate", {"url": url}, session_id=session)
            await self._wait_composer(conn, session)
            return await super()._eval(conn, session, expression, **kwargs)

    return StudioMetaAi(*args)


def save_debug(folder, error):
    if isinstance(getattr(error, "debug", None), dict):
        write(folder / "meta-page-debug.json", error.debug)
    if isinstance(getattr(error, "screenshot", None), bytes):
        (folder / "meta-page-debug.png").write_bytes(error.screenshot)


async def generate(client, provider, folder, *args, **kwargs):
    for attempt in range(2):
        try:
            return await generate_once(client, provider, folder, *args, **kwargs)
        except SubmissionLost as error:
            save_debug(folder, error)
            if attempt or kwargs.get("media") != "image":
                raise
            if kwargs.get("on_step"):
                await kwargs["on_step"]("คำขอไม่ถูกบันทึก กำลังเปิดแชตใหม่เพื่อลองอีกครั้ง")
    raise AssertionError("unreachable")


async def generate_once(client, provider, folder, *args, **kwargs):
    try:
        return await client.generate(*args, **kwargs)
    except provider.MetaAiRenderError as error:
        # Account, quota, security and content refusals require their own handling.
        # Only a plain no-image result with a known conversation can be recovered.
        if (type(error) is not provider.MetaAiRenderError or kwargs.get("media") != "image"
                or not isinstance(getattr(error, "debug", None), dict)):
            raise
        save_debug(folder, error)
        if kwargs.get("on_step"):
            await kwargs["on_step"]("กำลังรับภาพจากแชตเดิมอีกครั้ง")
        result = await recover(client, provider, folder, args[2])
        if result:
            return result
        raise


async def recover(client, provider, folder, prompt):
    """Read the same completed conversation before spending usage on a new turn."""
    debug_file = folder / "meta-page-debug.json"
    request = getattr(client,"frame_file",None)
    receipt = read(request) if request and request.exists() else {}
    confirmed = bool(receipt and receipt.get("identity")==client.frame_identity)
    if not confirmed and (not debug_file.exists() or request):
        return None
    debug = receipt if confirmed else read(debug_file)
    url = str(debug.get("url", ""))
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in ("meta.ai", "www.meta.ai"):
        return None
    if not re.fullmatch(r"/prompt/[a-f0-9-]{36}", parsed.path):
        return None
    text = provider.build_prompt(prompt, {"aspect": "1:1"}).strip()
    messages = debug.get("user", [])
    if not confirmed and (not messages or " ".join(str(messages[-1]).split())!=" ".join(text.split())):
        return None
    proc, endpoint = await client._launch_debuggable(client._persist_dir("studio"))
    try:
        async with provider.websockets.connect(endpoint, max_size=None, proxy=None) as ws:
            conn = provider._Conn(ws)
            session = await client._attach_page(conn)
            await conn.cmd("Page.navigate", {"url": url}, session_id=session)
            await client._wait_composer(conn, session)
            for _ in range(20):
                snapshot = await client._eval(conn, session, SUBMISSION_JS) or {}
                current = snapshot.get("messages") or []
                if (urlsplit(snapshot.get("url","")).path != parsed.path or not current
                        or " ".join(text.split()) != " ".join(current[-1].split())):
                    await asyncio.sleep(0.5)
                    continue
                sources = await client._eval(conn, session, RESULT_IMAGES_JS) or []
                if sources:
                    data, mime = await client._download(conn, session, sources[-1])
                    validate_image(data)
                    write(folder / "recovered-image.json", dict(conversation=url))
                    return provider.MetaAiResult(data=data, mime=mime, url=sources[-1])
                await asyncio.sleep(0.5)
    except provider.MetaAiSessionExpired:
        raise
    except (provider.MetaAiRenderError, OSError, ValueError):
        return None
    finally:
        await asyncio.to_thread(provider._kill_tree, proc)
    return None
