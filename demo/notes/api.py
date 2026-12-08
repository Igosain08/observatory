"""A small JSON API over a NoteStore, as a WSGI app.

Routes:
    GET    /notes          list notes
    POST   /notes          create a note: {"title": ..., "body": ...}
    GET    /notes/<id>     one note
    PUT    /notes/<id>     change title and/or body
    DELETE /notes/<id>     delete a note
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable

from notes.store import NoteStore, NotFound

NOTE_PATH = re.compile(r"^/notes/(\d+)$")

STATUS = {
    200: "200 OK",
    201: "201 Created",
    204: "204 No Content",
    400: "400 Bad Request",
    404: "404 Not Found",
    405: "405 Method Not Allowed",
}


def make_app(store: NoteStore) -> Callable:
    def app(environ: dict, start_response: Callable) -> Iterable[bytes]:
        method = environ["REQUEST_METHOD"]
        path = environ.get("PATH_INFO", "/")
        try:
            status, payload = route(store, method, path, environ)
        except NotFound:
            status, payload = 404, {"error": "not found"}
        except ValueError as e:
            status, payload = 400, {"error": str(e)}
        body = b"" if status == 204 else json.dumps(payload).encode("utf-8")
        headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body)))]
        start_response(STATUS[status], headers)
        return [body]

    return app


def route(store: NoteStore, method: str, path: str, environ: dict) -> tuple[int, object]:
    if path == "/notes":
        if method == "GET":
            return 200, [n.to_dict() for n in store.list()]
        if method == "POST":
            data = read_json(environ)
            note = store.add(str(data.get("title", "")), str(data.get("body", "")))
            return 201, note.to_dict()
        return 405, {"error": "method not allowed"}

    m = NOTE_PATH.match(path)
    if m:
        note_id = int(m.group(1))
        if method == "GET":
            return 200, store.get(note_id).to_dict()
        if method == "PUT":
            data = read_json(environ)
            note = store.update(note_id, title=data.get("title"), body=data.get("body"))
            return 200, note.to_dict()
        if method == "DELETE":
            store.delete(note_id)
            return 204, None
        return 405, {"error": "method not allowed"}

    return 404, {"error": "not found"}


def read_json(environ: dict) -> dict:
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    raw = environ["wsgi.input"].read(length) if length else b""
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        raise ValueError("body must be JSON") from None
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")
    return data
