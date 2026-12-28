"""Starts the editor:  python -m editor [roster.db]"""

import argparse
import os
import shutil
import subprocess
import webbrowser

from . import APP_NAME
from .roster import RosterError
from .server import Editor, make_server
from .settings import Settings


def open_window(url):
    """Opens Edge or Chrome without tabs or an address bar, or else the default browser."""
    program_dirs = [os.environ.get(name) for name in
                    ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData")]
    candidates = [os.path.join(d, *app) for app in
                  (("Microsoft", "Edge", "Application", "msedge.exe"),
                   ("Google", "Chrome", "Application", "chrome.exe"))
                  for d in program_dirs if d]
    candidates += filter(None, map(shutil.which, ("google-chrome", "chromium", "microsoft-edge")))
    for browser in candidates:
        if os.path.isfile(browser):
            try:
                subprocess.Popen([browser, f"--app={url}", "--window-size=1320,860"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except OSError:
                continue
    webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(prog="editor")
    parser.add_argument("roster", nargs="?", help="roster .db file to open")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-window", action="store_true", help="only print the address")
    args = parser.parse_args()

    editor = Editor(Settings())
    if args.roster:
        try:
            editor.open(args.roster)
        except RosterError as ex:
            print(ex)

    server = make_server(editor, args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"{APP_NAME} is running at {url}\nClose this window to quit.", flush=True)
    if not args.no_window:
        open_window(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
