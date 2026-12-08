# Status of agent "core"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- Step 1 (committed): Note fields, normalize_tags in models.py; NoteStore add/update/list/search with tags, pinned, archived, sort/order/offset/limit, ranked search; tests.
- Step 2 (committed): history/undo/redo in store.py, saved as {"notes", "history"}, old files load; tests. 28 tests pass.
- Step 3 (committed): API routes, docs/api.md, tests/test_api.py. 34 tests pass.
- Step 4 (done): all done-when items verified against tests; 34 tests pass in ~0.08s.

## Half-done
- nothing (working tree clean, all committed)

## Decisions
- Revision dicts stored without rev/current; history() adds rev (1-based) and current. Store file keeps {"revisions": [...], "current": idx} per id.
- undo/redo restore title/body/tags/pinned/archived and set updated_at to the revision's "at".
- update() always records a revision, even if nothing changed.
- list(): pinned first via stable sort; _save writes notes sorted by id.
- Step 3 to do: GET /notes ?tag,sort,order,offset,limit,archived=1 (ints parsed, bad ints -> 400); GET /search?q,tag,limit; GET /notes/<id>/history; POST /notes/<id>/undo|redo (200); POST/PUT accept tags (list of str), pinned/archived (bool), wrong types -> 400. Update docs/api.md for every route. Set "Last step: yes" when starting step 4.

## Open questions
- none
