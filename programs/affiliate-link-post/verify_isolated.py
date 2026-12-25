"""Run desktop UI tests in a disposable workspace without workers or remote authentication."""
import os
import secrets
import subprocess
import tempfile
import threading
from unittest.mock import patch

from start import APP, DesktopAccount, Engine, Handler, Provider, Server


def main():
    with tempfile.TemporaryDirectory() as data, Server(("127.0.0.1", 0), Handler) as server:
        server.engine = Engine(data)
        server.engine.provider = Provider(server.engine)
        server.token = secrets.token_urlsafe(32)
        # The test exercises Run validation, with no scheduler thread or live connectors.
        server.ui_only = False
        account = server.account = DesktopAccount(data, server.server_port)
        env = dict(os.environ, AFFILIATE_TEST_URL=f"http://127.0.0.1:{server.server_port}/")
        output = APP / ".test-data" / "alp-review"
        output.mkdir(parents=True, exist_ok=True)
        authorized = threading.Event()

        def auth(path, body=None, token=None):
            if path == "/refresh":
                authorized.set()
            if path == "/logout":
                return {}
            assert path in ("/login", "/refresh")
            return {"token":"test-token", "user":{"id":1,"email":"preview@example.com",
                    "edition":"full" if authorized.is_set() else "free"}}

        with (patch.object(account, "remote", auth), patch("desktop_google.open_chrome"),
              patch.object(server.engine.provider, "connect"), patch("start.import_connections", return_value={})):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                for test in ("verify_account.cjs", "verify_ui.cjs", "verify_start.cjs"):
                    subprocess.run(["node", str(APP / test)], cwd=output, env=env, check=True)
            finally:
                server.shutdown()
                server.engine.close()


if __name__ == "__main__":
    main()
