"""Keep the bridge usable with either a virtualenv or the installed Python."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import triple_bridge


class BridgeRuntime(TestCase):
    def test_runtime_supports_source_install_without_virtualenv(self):
        with TemporaryDirectory() as temp, patch.object(triple_bridge, "APP", Path(temp)):
            app = Path(temp)
            with self.assertRaisesRegex(ValueError, "TRIPLE_APP"):
                triple_bridge.python_runtime()
            (app/"triple_bot_app").mkdir()
            self.assertEqual(triple_bridge.python_runtime(), Path(triple_bridge.sys.executable))
            virtual = app/".venv/Scripts/python.exe"
            virtual.parent.mkdir(parents=True)
            virtual.touch()
            self.assertEqual(triple_bridge.python_runtime(), virtual)
