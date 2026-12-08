# Notes

A tiny notes app with a JSON API. Python 3.11+, standard library only.

```sh
python3 -m notes.server 8000      # serve on http://127.0.0.1:8000/notes
python3 -m unittest -q            # run the tests
```

Notes are kept in `notes.json` in the working directory. The API is described in
[docs/api.md](docs/api.md).

## Layout

- `notes/models.py`: the `Note` record
- `notes/store.py`: `NoteStore`, in memory with optional JSON file persistence
- `notes/api.py`: the WSGI app and its routes
- `notes/server.py`: runs the app with `wsgiref`
- `tests/`: `unittest` tests for the store and the API
