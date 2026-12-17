"""Only an explicit provider quota refusal should offer the Meta One shortcut."""
import asyncio
import sys
import tempfile
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import core
import studio
import triple_bridge


class MetaQuota(unittest.TestCase):
    def test_bridge_marks_only_explicit_quota_errors(self):
        class QuotaExhausted(ValueError):
            pass

        provider = ModuleType("triple_bot_app.cdp_meta_ai")
        provider.MetaAiQuotaExhausted = QuotaExhausted
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for error, marked in [(RuntimeError("check quota or login"), False), (QuotaExhausted("out of credits"), True)]:
                with self.subTest(marked=marked), patch.dict(sys.modules, {"triple_bot_app.cdp_meta_ai": provider}), patch.object(
                    sys, "argv", ["triple_bridge.py", "render", str(folder)]
                ), patch.object(triple_bridge, "run", new=AsyncMock(side_effect=error)):
                    with self.assertRaises(type(error)):
                        asyncio.run(triple_bridge.main())
                    self.assertEqual((folder / "service-error.json").exists(), marked)
                    diagnostic = core.read(folder / "service-diagnostic.json")
                    self.assertEqual(diagnostic["error_type"], type(error).__name__)
                    self.assertEqual(diagnostic["message"], str(error))

    def test_studio_does_not_reuse_a_previous_quota_error(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(studio, "PROFILES", Path(temp)):
            folder = Path(temp) / "frame"
            folder.mkdir()
            (Path(temp) / "persist-meta_ai-studio" / "Default").mkdir(parents=True)
            error_file = folder / "service-error.json"

            def refusal(*args, **kwargs):
                core.write(error_file, dict(code="meta_quota_exhausted"))
                return SimpleNamespace(returncode=1)

            with patch.object(studio.subprocess, "run", side_effect=refusal):
                with self.assertRaises(studio.ServiceFailure) as caught:
                    studio.triple("render", folder)
                self.assertEqual(caught.exception.code, "meta_quota_exhausted")
            with patch.object(studio.subprocess, "run", return_value=SimpleNamespace(returncode=1)):
                with self.assertRaises(ValueError) as caught:
                    studio.triple("render", folder)
                self.assertNotIsInstance(caught.exception, studio.ServiceFailure)
                self.assertFalse(error_file.exists())

    def test_worker_clears_quota_code_before_retry(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(studio, "DATA", Path(temp)):
            folder = studio.create(dict(mode="sample", keyword="test"))
            failure = studio.ServiceFailure("meta_quota_exhausted", "Meta AI โควตาไม่พอ")
            with patch.object(studio, "produce", side_effect=failure):
                studio.run(folder, "create")
            self.assertEqual(core.read(folder / "status.json")["error_code"], failure.code)
            with patch.object(studio, "produce", side_effect=ValueError("Meta AI ตรวจการล็อกอิน")):
                studio.run(folder, "create")
            self.assertIsNone(core.read(folder / "status.json")["error_code"])
