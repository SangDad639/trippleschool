import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import meta_media


class RenderError(Exception):
    pass


class QuotaError(RenderError):
    pass


class MetaRecovery(unittest.TestCase):
    def test_submission_requires_a_new_message_in_a_stable_conversation(self):
        prompt = "Imagine a square product photo"
        url = "https://www.meta.ai/prompt/00000000-0000-0000-0000-000000000000"
        reads = []

        class Driver:
            sent = False

            async def _type_and_send(self, conn, session, text):
                self.sent = True

            async def _eval(self, conn, session, expression, **kwargs):
                reads.append(expression)
                return dict(url=url if self.sent else "https://www.meta.ai/", messages=[prompt] if self.sent else [])

        client = meta_media.make_client(SimpleNamespace(CdpMetaAi=Driver))
        with patch.object(meta_media.asyncio, "sleep", new=AsyncMock()):
            asyncio.run(client._type_and_send(None, "session", prompt))
        self.assertEqual(reads, [meta_media.SUBMISSION_JS] * 3)

    def test_empty_home_page_after_send_is_a_lost_submission(self):
        class Driver:
            async def _type_and_send(self, *args):
                pass

            async def _eval(self, *args, **kwargs):
                return dict(url="https://www.meta.ai/", messages=[])

            async def _capture_debug(self, *args):
                return {"url": "https://www.meta.ai/"}, None

        client = meta_media.make_client(SimpleNamespace(CdpMetaAi=Driver))
        with patch.object(meta_media.asyncio, "sleep", new=AsyncMock()), self.assertRaises(meta_media.SubmissionLost):
            asyncio.run(client._type_and_send(None, "session", "Imagine a photo"))

    def test_lost_submission_can_retry_once(self):
        result = object()
        client = SimpleNamespace(generate=AsyncMock(side_effect=[meta_media.SubmissionLost(), result]))
        provider = SimpleNamespace(MetaAiRenderError=RenderError)
        with TemporaryDirectory() as tmp:
            actual = asyncio.run(meta_media.generate(client, provider, Path(tmp), "", "studio", "prompt", media="image"))
        self.assertIs(actual, result)
        self.assertEqual(client.generate.await_count, 2)

    def test_lost_submission_does_not_retry_indefinitely(self):
        client = SimpleNamespace(generate=AsyncMock(side_effect=meta_media.SubmissionLost()))
        provider = SimpleNamespace(MetaAiRenderError=RenderError)
        with TemporaryDirectory() as tmp, self.assertRaises(meta_media.SubmissionLost):
            asyncio.run(meta_media.generate(client, provider, Path(tmp), "", "studio", "prompt", media="image"))
        self.assertEqual(client.generate.await_count, 2)

    def test_completed_broken_result_refreshes_the_same_chat_once(self):
        conn = SimpleNamespace(cmd=AsyncMock())
        url = "https://www.meta.ai/prompt/00000000-0000-0000-0000-000000000000"

        class Driver:
            async def _eval(self, conn, session, expression, **kwargs):
                if expression == meta_media.RESULT_IMAGES_JS:
                    return ["https://example.test/result"] if conn.cmd.await_count else []
                if expression == meta_media.BROKEN_RESULT_JS:
                    return dict(url=url, broken=True, typing=False)
                return False

            async def _wait_composer(self, *args):
                pass

        client = meta_media.make_client(SimpleNamespace(CdpMetaAi=Driver, _BUSY_JS="busy"))

        async def check():
            for _ in range(2):
                self.assertEqual(await client._eval(conn, "session", meta_media.RESULT_IMAGES_JS), [])
            self.assertEqual(await client._eval(conn, "session", meta_media.RESULT_IMAGES_JS), ["https://example.test/result"])
            await client._eval(conn, "session", meta_media.RESULT_IMAGES_JS)

        asyncio.run(check())
        conn.cmd.assert_awaited_once_with("Page.navigate", {"url":url}, session_id="session")

    def test_busy_or_unfinished_user_input_is_not_refreshed(self):
        for typing, busy in [(True, False), (False, True)]:
            conn = SimpleNamespace(cmd=AsyncMock())

            class Driver:
                async def _eval(self, conn, session, expression, **kwargs):
                    if expression == meta_media.RESULT_IMAGES_JS:
                        return []
                    if expression == meta_media.BROKEN_RESULT_JS:
                        return dict(url="https://www.meta.ai/prompt/00000000-0000-0000-0000-000000000000", broken=True, typing=typing)
                    return busy

            client = meta_media.make_client(SimpleNamespace(CdpMetaAi=Driver, _BUSY_JS="busy"))

            async def check():
                for _ in range(4):
                    await client._eval(conn, "session", meta_media.RESULT_IMAGES_JS)

            asyncio.run(check())
            conn.cmd.assert_not_awaited()

    def run_generate(self, folder, error):
        client = SimpleNamespace(generate=AsyncMock(side_effect=error))
        provider = SimpleNamespace(MetaAiRenderError=RenderError)
        return meta_media.generate(client, provider, folder, "", "studio", "expected prompt", media="image")

    def test_finished_image_is_recovered_without_another_generation(self):
        error = RenderError("no image")
        error.debug = {"url": "https://www.meta.ai/prompt/test"}
        result = object()
        with TemporaryDirectory() as tmp, patch.object(meta_media, "recover", new=AsyncMock(return_value=result)) as recover:
            self.assertIs(asyncio.run(self.run_generate(Path(tmp), error)), result)
            self.assertEqual(recover.await_args.args[-1], "expected prompt")
            self.assertTrue((Path(tmp) / "meta-page-debug.json").is_file())

    def test_quota_and_other_provider_refusals_are_not_retried(self):
        error = QuotaError("quota")
        error.debug = {}
        with TemporaryDirectory() as tmp, patch.object(meta_media, "recover", new=AsyncMock()) as recover:
            with self.assertRaises(QuotaError):
                asyncio.run(self.run_generate(Path(tmp), error))
            recover.assert_not_awaited()

    def test_missing_recovery_keeps_the_original_error(self):
        error = RenderError("no image")
        error.debug = {}
        with TemporaryDirectory() as tmp, patch.object(meta_media, "recover", new=AsyncMock(return_value=None)):
            with self.assertRaises(RenderError) as caught:
                asyncio.run(self.run_generate(Path(tmp), error))
            self.assertIs(caught.exception, error)
