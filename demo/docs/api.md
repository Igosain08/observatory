# Notes API

All requests and responses are JSON. A note looks like:

```json
{"id": 1, "title": "Groceries", "body": "milk", "created_at": "2026-12-07T22:00:00Z"}
```

| Method | Path | Body | Response |
|---|---|---|---|
| `GET` | `/notes` | | `200`, list of notes ordered by id |
| `POST` | `/notes` | `{"title": "...", "body": "..."}` | `201`, the new note |
| `GET` | `/notes/<id>` | | `200`, the note |
| `PUT` | `/notes/<id>` | `{"title": "..."}` and/or `{"body": "..."}` | `200`, the changed note |
| `DELETE` | `/notes/<id>` | | `204` |

Errors return `{"error": "..."}` with `400` (bad input, such as an empty title),
`404` (unknown note or path) or `405` (wrong method).
