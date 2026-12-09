"""Append-only, hash-chained audit log.

Each record stores the SHA-256 of the previous record, so any edit, deletion or
re-ordering breaks the chain and `tourniquet audit verify` reports where.

The loop is **fail-closed**: if the audit log cannot be written, no action executes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tourniquet.core.models import utcnow

GENESIS = "0" * 64


class AuditUnavailableError(RuntimeError):
    """Raised when the audit log cannot be written. Callers must stop, not continue."""


class AuditLog:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _last_hash(self) -> str:
        if not self.path.exists():
            return GENESIS
        last = GENESIS
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    last = json.loads(line)["hash"]
        return last

    @staticmethod
    def _digest(prev: str, body: dict[str, Any]) -> str:
        return hashlib.sha256((prev + json.dumps(body, sort_keys=True, default=str)).encode()).hexdigest()

    def record(self, actor: str, event: str, incident_id: str | None = None, **data: Any) -> str:
        body = {
            "at": utcnow().isoformat(),
            "actor": actor,
            "event": event,
            "incident_id": incident_id,
            "data": data,
        }
        try:
            prev = self._last_hash()
            h = self._digest(prev, body)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({**body, "prev": prev, "hash": h}, default=str) + "\n")
            return h
        except OSError as exc:  # disk full, permissions, read-only FS...
            raise AuditUnavailableError(f"audit log unavailable: {exc}") from exc

    def verify(self) -> tuple[bool, str]:
        """Walk the chain. Returns (ok, message)."""
        if not self.path.exists():
            return True, "no audit log yet"
        prev = GENESIS
        n = 0
        with self.path.open("r", encoding="utf-8") as f:
            for n, line in enumerate(f, start=1):  # noqa: B007
                if not line.strip():
                    continue
                rec = json.loads(line)
                body = {k: rec[k] for k in ("at", "actor", "event", "incident_id", "data")}
                if rec["prev"] != prev:
                    return False, f"line {n}: chain broken (prev hash mismatch)"
                if self._digest(prev, body) != rec["hash"]:
                    return False, f"line {n}: record was modified"
                prev = rec["hash"]
        return True, f"ok: {n} records, head {prev[:12]}"

    def entries(self, incident_id: str | None = None) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    if incident_id is None or rec.get("incident_id") == incident_id:
                        out.append(rec)
        return out
