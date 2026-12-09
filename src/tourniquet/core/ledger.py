"""Evidence Ledger: every observation gets an ID; every claim must cite one.

The ledger is the single source of truth for "what did the agent actually see?".
Diagnoses and proposals cite evidence IDs; the framework (not the model) checks that
each cited ID exists in *this* incident's ledger. Uncited or mis-cited claims are
surfaced as hallucinations rather than silently trusted.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from tourniquet.core.models import Evidence
from tourniquet.security import redact_secrets, scan_for_injection, wrap_untrusted

MAX_LLM_CHARS = 6000  # per-evidence budget before truncation in prompts


def _stable_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, default=str)


class EvidenceLedger:
    def __init__(self) -> None:
        self._items: dict[str, Evidence] = {}
        self._seq = 0

    def add(self, tool: str, args: dict[str, Any], summary: str, data: Any = None) -> Evidence:
        self._seq += 1
        ev_id = f"ev_{self._seq:03d}"
        payload = _stable_json({"tool": tool, "args": args, "data": data})
        text_view = f"{summary}\n{_stable_json(data) if data is not None else ''}"
        ev = Evidence(
            id=ev_id,
            tool=tool,
            args=args,
            summary=redact_secrets(summary),
            data=data,
            sha256=hashlib.sha256(payload.encode()).hexdigest(),
            injection_flags=scan_for_injection(text_view),
        )
        self._items[ev_id] = ev
        return ev

    def get(self, ev_id: str) -> Evidence | None:
        return self._items.get(ev_id)

    @property
    def ids(self) -> list[str]:
        return list(self._items)

    def all(self) -> list[Evidence]:
        return list(self._items.values())

    def by_tool(self, tool: str) -> list[Evidence]:
        return [e for e in self._items.values() if e.tool == tool]

    def validate_citations(self, cited: list[str]) -> tuple[list[str], list[str]]:
        """Split cited IDs into (valid, invalid) against this ledger."""
        valid = [c for c in cited if c in self._items]
        invalid = [c for c in cited if c not in self._items]
        return valid, invalid

    def render_for_llm(self, ev: Evidence) -> str:
        body = ev.summary
        if ev.data is not None:
            body += "\n" + redact_secrets(_stable_json(ev.data))
        if len(body) > MAX_LLM_CHARS:
            body = body[:MAX_LLM_CHARS] + f"\n... [truncated {len(body) - MAX_LLM_CHARS} chars]"
        return wrap_untrusted(ev.id, ev.tool, body, ev.injection_flags)

    def flagged(self) -> list[Evidence]:
        return [e for e in self._items.values() if e.injection_flags]
