# Notes app

- Python 3.11+, standard library only. Do not add dependencies.
- Test: `python3 -m unittest -q`. Keep the tests fast (well under a few seconds).
- `notes/store.py` owns storage, `notes/api.py` owns HTTP routes, `docs/api.md`
  documents the API. Keep the API docs in step with the routes.
