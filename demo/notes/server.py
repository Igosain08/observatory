"""Run the notes API: python3 -m notes.server [port]"""

from __future__ import annotations

import sys
from wsgiref.simple_server import make_server

from notes.api import make_app
from notes.store import NoteStore


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    app = make_app(NoteStore("notes.json"))
    with make_server("127.0.0.1", port, app) as httpd:
        print(f"notes API on http://127.0.0.1:{port}/notes")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
