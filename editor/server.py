"""Local web server behind the editor window. Only this computer can reach it."""

import html
import json
import os
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import APP_NAME
from .roster import Roster, RosterError

WEB = Path(__file__).parent / "web"
STATIC = {
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/icon.ico": ("../../STEEL.ico", "image/x-icon"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/fonts/Archivo-Regular.ttf": ("fonts/Archivo-Regular.ttf", "font/ttf"),
    "/fonts/Archivo-SemiBold.ttf": ("fonts/Archivo-SemiBold.ttf", "font/ttf"),
    "/fonts/BigShouldersDisplay-Bold.ttf": ("fonts/BigShouldersDisplay-Bold.ttf", "font/ttf"),
}
MAX_BODY = 64 * 1024


class PickerUnavailable(Exception):
    pass


def pick_file(start_dir):
    """Path chosen in the system's Open dialog, or None if it was cancelled."""
    package_root = str(Path(__file__).parent.parent)
    result = subprocess.run(
        [sys.executable, "-m", "editor.pick_file", start_dir],
        cwd=package_root, capture_output=True)
    if result.returncode:
        raise PickerUnavailable(
            "Couldn't show the Open dialog. Drag a roster onto the launcher instead.")
    return result.stdout.decode("utf-8") or None


class Editor:
    """The open roster and the recent list, shared by all requests."""

    def __init__(self, settings, picker=pick_file):
        self.settings = settings
        self.picker = picker
        self.roster = None
        self.lock = threading.Lock()

    def open(self, path):
        path = os.path.abspath(path)
        roster = Roster(path)
        with self.lock:
            self.roster = roster
            self.settings.add_recent(path)

    def pick(self):
        recent = self.settings.recent()
        start = self.roster.path if self.roster else recent[0] if recent else ""
        path = self.picker(os.path.dirname(start) or str(Path.home()))
        if path:
            self.open(path)
        return bool(path)

    def state(self):
        def describe(path):
            return {"path": path, "name": os.path.basename(path),
                    "folder": os.path.basename(os.path.dirname(path))}
        roster = self.roster
        return {
            "file": describe(roster.path) if roster else None,
            "recent": [describe(p) for p in self.settings.recent()],
        }


def make_server(editor, port=0):
    """A server on 127.0.0.1. Port 0 picks a free one."""
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value, status=200):
            self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _error(self, status, message):
            self._json({"error": message}, status)

        def _allowed(self):
            """Other web pages can send requests here too, so check both the address
            they used and, for data, the token that only our own page is given."""
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                self._error(403, "Wrong address.")
                return False
            if self.path.startswith("/api/") and not secrets.compare_digest(
                    self.headers.get("X-Editor-Token", "").encode(), token.encode()):
                self._error(403, "Reload the page to reconnect.")
                return False
            return True

        def do_GET(self):
            if not self._allowed():
                return
            path = self.path.split("?")[0]
            if path == "/":
                page = (WEB / "index.html").read_text(encoding="utf-8")
                page = page.replace("{{TOKEN}}", token).replace("{{APP}}", html.escape(APP_NAME))
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            elif path in STATIC:
                name, content_type = STATIC[path]
                self._send(200, (WEB / name).read_bytes(), content_type)
            elif path == "/api/state":
                self._json(editor.state())
            elif path == "/api/index":
                roster = editor.roster
                if roster:
                    self._json(roster.index())
                else:
                    self._error(409, "No roster is open.")
            elif path.startswith("/api/ratings/"):
                self._ratings(path.rsplit("/", 1)[1])
            else:
                self._error(404, "Not found.")

        def _ratings(self, player_id):
            roster = editor.roster
            groups = roster.ratings(int(player_id)) if roster and player_id.isdecimal() else None
            if groups is None:
                self._error(404, "That player isn't in this roster.")
            else:
                self._json(groups)

        def do_POST(self):
            if not self._allowed():
                return
            try:
                if self.path == "/api/pick":
                    opened = editor.pick()
                    self._json({**editor.state(), "opened": opened})
                elif self.path == "/api/open":
                    length = int(self.headers.get("Content-Length") or 0)
                    if not 0 < length <= MAX_BODY:
                        raise ValueError
                    editor.open(json.loads(self.rfile.read(length))["path"])
                    self._json({**editor.state(), "opened": True})
                else:
                    self._error(404, "Not found.")
            except RosterError as ex:
                self._error(422, str(ex))
            except PickerUnavailable as ex:
                self._error(501, str(ex))
            except (ValueError, KeyError, TypeError):
                self._error(400, "Bad request.")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server
