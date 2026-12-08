"""The Note record."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Note:
    id: int
    title: str
    body: str = ""
    created_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Note:
        return cls(
            id=int(data["id"]),
            title=str(data["title"]),
            body=str(data.get("body", "")),
            created_at=str(data.get("created_at", "")),
        )
