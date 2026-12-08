"""NoteStore: keeps notes in memory and, optionally, in a JSON file."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from notes.models import Note


class NotFound(KeyError):
    pass


class NoteStore:
    def __init__(self, path: str | None = None) -> None:
        self.path = path
        self._notes: dict[int, Note] = {}
        self._next_id = 1
        if path and os.path.exists(path):
            self._load()

    def add(self, title: str, body: str = "") -> Note:
        if not title.strip():
            raise ValueError("title must not be empty")
        note = Note(
            id=self._next_id,
            title=title.strip(),
            body=body,
            created_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        self._notes[note.id] = note
        self._next_id += 1
        self._save()
        return note

    def get(self, note_id: int) -> Note:
        try:
            return self._notes[note_id]
        except KeyError:
            raise NotFound(note_id) from None

    def list(self) -> list[Note]:
        return sorted(self._notes.values(), key=lambda n: n.id)

    def update(self, note_id: int, title: str | None = None, body: str | None = None) -> Note:
        note = self.get(note_id)
        if title is not None:
            if not title.strip():
                raise ValueError("title must not be empty")
            note.title = title.strip()
        if body is not None:
            note.body = body
        self._save()
        return note

    def delete(self, note_id: int) -> None:
        self.get(note_id)
        del self._notes[note_id]
        self._save()

    def _load(self) -> None:
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        for item in data.get("notes", []):
            note = Note.from_dict(item)
            self._notes[note.id] = note
        self._next_id = max(self._notes, default=0) + 1

    def _save(self) -> None:
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"notes": [n.to_dict() for n in self.list()]}, f, indent=2)
        os.replace(tmp, self.path)
