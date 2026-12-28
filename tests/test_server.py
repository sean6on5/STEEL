import http.client
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path

from editor.server import Editor, make_server
from editor.settings import Settings
from tests.make_roster import write_roster


class ServerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.roster = str(write_roster(self.folder / "Roster.db"))
        self.picked = None
        self.settings_path = self.folder / "settings.json"
        editor = Editor(Settings(self.settings_path), picker=lambda start: self.picked)
        self.server = make_server(editor)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        page = self.request("GET", "/", token=None)[1].decode()
        self.token = re.search(r'editor-token" content="([^"]+)"', page).group(1)

    def request(self, method, path, body=None, token="ours", host=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if token:
            headers["X-Editor-Token"] = self.token if token == "ours" else token
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response.status, response.read()

    def json(self, *args, **kwargs):
        status, body = self.request(*args, **kwargs)
        return status, json.loads(body)

    def test_open_then_browse(self):
        self.assertEqual(self.json("GET", "/api/index")[0], 409)
        status, state = self.json("POST", "/api/open", json.dumps({"path": self.roster}))
        self.assertEqual((status, state["file"]["name"]), (200, "Roster.db"))
        self.assertEqual(len(self.json("GET", "/api/index")[1]["players"]), 4)
        self.assertEqual(self.json("GET", "/api/ratings/100")[0], 200)
        self.assertEqual(self.json("GET", "/api/ratings/999")[0], 404)
        self.assertEqual(self.json("GET", "/api/ratings/x")[0], 404)
        self.assertEqual(Settings(self.settings_path).recent(), [self.roster])

    def test_pick(self):
        self.assertFalse(self.json("POST", "/api/pick", "{}")[1]["opened"])
        self.picked = self.roster
        self.assertTrue(self.json("POST", "/api/pick", "{}")[1]["opened"])

    def test_failed_open_keeps_the_current_roster(self):
        self.json("POST", "/api/open", json.dumps({"path": self.roster}))
        bad = self.folder / "bad.db"
        bad.write_bytes(b"nope")
        status, answer = self.json("POST", "/api/open", json.dumps({"path": str(bad)}))
        self.assertEqual(status, 422)
        self.assertIn("isn't a roster", answer["error"])
        self.assertEqual(self.json("GET", "/api/state")[1]["file"]["name"], "Roster.db")

    def test_bad_requests(self):
        for body in ("", "[]", "{}", "not json", '{"path": 5}'):
            self.assertEqual(self.json("POST", "/api/open", body)[0], 400, body)

    def test_other_sites_are_refused(self):
        self.assertEqual(self.request("GET", "/api/state", token=None)[0], 403)
        self.assertEqual(self.request("GET", "/api/state", token="wrong")[0], 403)
        self.assertEqual(self.request("GET", "/", host="evil.example")[0], 403)

    def test_only_listed_files_are_served(self):
        self.assertEqual(self.request("GET", "/app.js")[0], 200)
        self.assertEqual(self.request("GET", "/../server.py")[0], 404)


if __name__ == "__main__":
    unittest.main()
