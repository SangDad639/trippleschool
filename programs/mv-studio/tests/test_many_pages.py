"""Several pages opened at the same moment: every script of the page must arrive.

A page asks for about fifteen files at once. When the waiting line of the local server is short the system refuses the rest,
and a page without editor/core.js has no storyboard."""
import socket
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import start  # noqa: E402

PAGES, FILES = 4, 15


class ManyPagesTest(unittest.TestCase):
    def test_requests_that_arrive_together_wait_for_their_turn(self):
        server = start.Server(("127.0.0.1", 0), start.Handler)  # nobody answers yet: all of them have to wait
        self.addCleanup(server.server_close)
        waiting = 0
        for _ in range(PAGES * FILES):
            line = socket.socket()
            self.addCleanup(line.close)
            line.settimeout(0.3)
            try:
                line.connect(server.server_address)
            except OSError:
                break
            waiting += 1
        self.assertEqual(waiting, PAGES * FILES)

    def test_main_uses_this_server(self):
        source = Path(start.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count("http.server.ThreadingHTTPServer("), 0)


if __name__ == "__main__":
    unittest.main()
