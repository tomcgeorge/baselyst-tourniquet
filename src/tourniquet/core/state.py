"""Durable incident state.

v0.1 persists one JSON document per incident after every stage transition, which is
enough to resume after a crash and to replay incidents in the bench. The interface is
deliberately small so a Postgres or Temporal-backed store can replace it (roadmap).
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from tourniquet.core.models import Incident


class StateStore(Protocol):
    def save(self, incident: Incident) -> None: ...
    def load(self, incident_id: str) -> Incident | None: ...
    def list(self) -> list[Incident]: ...


class FileStateStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, incident_id: str) -> Path:
        return self.root / f"{incident_id}.json"

    def save(self, incident: Incident) -> None:
        tmp = self._path(incident.id).with_suffix(".tmp")
        tmp.write_text(incident.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(self._path(incident.id))  # atomic on POSIX and Windows

    def load(self, incident_id: str) -> Incident | None:
        p = self._path(incident_id)
        return Incident.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None

    def list(self) -> list[Incident]:
        return sorted(
            (Incident.model_validate_json(p.read_text(encoding="utf-8")) for p in self.root.glob("*.json")),
            key=lambda i: i.started_at,
            reverse=True,
        )


class MemoryStateStore:
    def __init__(self) -> None:
        self._items: dict[str, Incident] = {}

    def save(self, incident: Incident) -> None:
        self._items[incident.id] = incident.model_copy(deep=True)

    def load(self, incident_id: str) -> Incident | None:
        return self._items.get(incident_id)

    def list(self) -> list[Incident]:
        return list(self._items.values())
