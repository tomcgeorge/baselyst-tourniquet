"""Progressive trust: autonomy is earned with verified outcomes, not configured by hope.

Every (action, service) pair starts at APPROVE (a human approves each run). After
``promote_after`` consecutive *verifier-confirmed* successes it graduates to AUTO. Any
failed verification or rollback drops it straight back to the starting level.

The effective autonomy for a proposal is ``min(global cap, environment cap, earned)``,
so a production cap of APPROVE always wins over earned AUTO.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from tourniquet.core.models import Autonomy


class TrustRecord(BaseModel):
    level: Autonomy = Autonomy.APPROVE
    streak: int = 0
    successes: int = 0
    failures: int = 0


class TrustStore:
    def __init__(self, path: str | Path, promote_after: int = 3, start: Autonomy = Autonomy.APPROVE):
        self.path = Path(path)
        self.promote_after = promote_after
        self.start = start
        self._data: dict[str, TrustRecord] = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._data = {k: TrustRecord(**v) for k, v in raw.items()}

    @staticmethod
    def key(action: str, service: str) -> str:
        return f"{action}@{service}"

    def get(self, action: str, service: str) -> TrustRecord:
        return self._data.get(self.key(action, service), TrustRecord(level=self.start))

    def level(self, action: str, service: str) -> Autonomy:
        return self.get(action, service).level

    def record(self, action: str, service: str, verified: bool) -> TrustRecord:
        rec = self.get(action, service)
        if verified:
            rec.successes += 1
            rec.streak += 1
            if rec.streak >= self.promote_after and rec.level < Autonomy.AUTO:
                rec.level = Autonomy(rec.level + 1)
                rec.streak = 0
        else:
            rec.failures += 1
            rec.streak = 0
            rec.level = self.start
        self._data[self.key(action, service)] = rec
        self.save()
        return rec

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({k: v.model_dump(mode="json") for k, v in self._data.items()}, indent=2),
            encoding="utf-8",
        )

    def all(self) -> dict[str, TrustRecord]:
        return dict(self._data)
