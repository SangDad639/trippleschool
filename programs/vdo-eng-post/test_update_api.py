"""start.py's in-app update: the banner's data and the restart that hands over to launch.py."""
import asyncio
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

import start


class UpdateApi(TestCase):
    def setUp(self):
        # No lifespan: the endpoints only read app.state and the worker table.
        signed_in = patch.object(start.desktop_auth, "allowed", return_value=True)
        signed_in.start()
        self.addCleanup(signed_in.stop)
        self.client = TestClient(start.app, base_url=start.URL, headers={"origin": start.URL})
        start.app.state.update_latest = None
        start.app.state.server = None

    def tearDown(self):
        start.app.state.update_latest = None
        start.db.workers.clear()

    def test_status_reports_current_latest_and_busy(self):
        start.app.state.update_latest = "9.9.9"
        body = self.client.get("/api/update").json()
        self.assertEqual(body["latest"], "9.9.9")
        self.assertEqual(body["current"], start.current_version())
        self.assertFalse(body["busy"])

    def test_restart_refused_without_release_or_while_a_clip_is_made(self):
        with patch.object(start, "find_update"), patch("subprocess.Popen") as popen:
            self.assertEqual(self.client.post("/api/update/restart").status_code, 409)
            start.app.state.update_latest = "9.9.9"
            loop = asyncio.new_event_loop()
            job = loop.create_future()  # never done: a clip in progress
            start.db.workers[("c", "t")] = job
            r = self.client.post("/api/update/restart")
            self.assertEqual(r.status_code, 409)
            self.assertIn("คลิป", r.json()["error"])
            popen.assert_not_called()
            loop.close()

    def test_restart_launches_the_updater_with_restart_flag_and_stops_the_server(self):
        start.app.state.update_latest = "9.9.9"

        class Server:
            should_exit = False
        start.app.state.server = server = Server()
        with patch("subprocess.Popen") as popen, patch.dict(start.os.environ, {"VDO_ENG_LAUNCHED": "1"}):
            r = self.client.post("/api/update/restart")
        self.assertEqual(r.status_code, 200)
        args, kwargs = popen.call_args
        self.assertTrue(args[0][1].endswith("launch.py"))
        self.assertEqual(kwargs["env"]["VDO_ENG_RESTART"], "1")
        self.assertNotIn("VDO_ENG_LAUNCHED", kwargs["env"])  # the new start.py must go through the updater

    def test_restart_is_refused_from_another_origin(self):
        other = TestClient(start.app, base_url=start.URL, headers={"origin": "http://evil.example"})
        start.app.state.update_latest = "9.9.9"
        with patch("subprocess.Popen") as popen:
            self.assertEqual(other.post("/api/update/restart").status_code, 403)
        popen.assert_not_called()

    def test_signed_out_gets_no_update_endpoints(self):
        with patch.object(start.desktop_auth, "allowed", return_value=False):
            self.assertEqual(self.client.get("/api/update").status_code, 401)
