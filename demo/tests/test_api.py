import io
import json
import unittest

from notes.api import make_app
from notes.store import NoteStore


def call(app, method, path, body=None):
    raw = json.dumps(body).encode() if body is not None else b""
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
    }
    seen = {}

    def start_response(status, headers):
        seen["status"] = int(status.split()[0])

    out = b"".join(app(environ, start_response))
    return seen["status"], (json.loads(out) if out else None)


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.app = make_app(NoteStore())

    def test_create_list_get(self):
        status, note = call(self.app, "POST", "/notes", {"title": "Hello", "body": "world"})
        self.assertEqual(status, 201)
        self.assertEqual(note["title"], "Hello")
        status, notes = call(self.app, "GET", "/notes")
        self.assertEqual((status, len(notes)), (200, 1))
        status, one = call(self.app, "GET", f"/notes/{note['id']}")
        self.assertEqual(one["body"], "world")

    def test_update_and_delete(self):
        call(self.app, "POST", "/notes", {"title": "a"})
        status, note = call(self.app, "PUT", "/notes/1", {"body": "changed"})
        self.assertEqual((status, note["body"]), (200, "changed"))
        status, _ = call(self.app, "DELETE", "/notes/1")
        self.assertEqual(status, 204)
        status, _ = call(self.app, "GET", "/notes/1")
        self.assertEqual(status, 404)

    def test_bad_input(self):
        status, err = call(self.app, "POST", "/notes", {"title": ""})
        self.assertEqual(status, 400)
        self.assertIn("title", err["error"])
        status, _ = call(self.app, "PATCH", "/notes")
        self.assertEqual(status, 405)
        status, _ = call(self.app, "GET", "/nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
