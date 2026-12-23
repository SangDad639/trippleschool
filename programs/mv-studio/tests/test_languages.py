"""Offline coverage for Chinese own-song analysis and source text preservation."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import sys
import tempfile
from types import SimpleNamespace
import unittest
import numpy as np
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]
import flow


class Languages(unittest.TestCase):
    def test_selected_language_reaches_transcriber(self):
        for language, code in [('จีน', 'zh'), ('ไทย', 'th'), ('อังกฤษ', 'en'),
                               ('ญี่ปุ่น', 'ja'), ('เกาหลี', 'ko'), ('', 'auto')]:
            with self.subTest(language=language), tempfile.TemporaryDirectory() as tmp:
                d = Path(tmp)
                (d / 'song').mkdir()
                (d / 'song/song_1.mp3').write_bytes(b'fixture')
                with patch.object(flow, 'job_for', return_value={'song': {'language': language}}), \
                     patch.object(flow, 'pro', return_value=False), \
                     patch.object(flow.reviews, 'check_project'), \
                     patch.object(flow, 'run_tool') as run, \
                     patch.object(flow.statusio, 'read', return_value={}), \
                     patch.object(flow.statusio, 'update'), patch.object(sys, 'stdout', Mock()), patch.object(sys, 'stderr', Mock()):
                    flow.analyze(d, 1, own=True)
                run.assert_called_once_with(d, 'pro/craft/transcribe.py', 'song/song.mp3',
                                            'song/lines.json', '--lang', code)

    def test_transcription_uses_selected_language_and_keeps_chinese(self):
        for language in ['zh', 'th', 'en', 'ja', 'ko', 'auto']:
            with self.subTest(language=language), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / 'lines.json'
                word = SimpleNamespace(word='你好世界', start=0.1, end=1.2)
                segment = SimpleNamespace(start=0.1, end=1.2, text='你好世界', words=[word])
                model = Mock()
                model.transcribe.return_value = (iter([segment]), SimpleNamespace(language=language))
                fake = SimpleNamespace(WhisperModel=Mock(return_value=model))
                with patch.dict(sys.modules, {'faster_whisper': fake}), \
                     patch('subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=b'\x00\x00' * 100)), \
                     patch.object(sys, 'argv', ['transcribe.py', 'fixture.mp3', str(out), '--lang', language]), \
                     patch.object(sys, 'stdout', Mock()), patch.object(sys, 'stderr', Mock()):
                    runpy.run_path(str(ROOT / 'pro/craft/transcribe.py'), run_name='__main__')
                self.assertEqual(model.transcribe.call_args.kwargs['language'], None if language == 'auto' else language)
                self.assertEqual(json.loads(out.read_text(encoding='utf8'))[0]['words'][0]['w'], '你好世界')


if __name__ == '__main__':
    unittest.main()

