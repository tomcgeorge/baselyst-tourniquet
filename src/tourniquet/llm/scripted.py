"""Deterministic scripted provider for demos and tests (no API key, no network).

A script is a list of turns. Each turn may call tools and/or say something. Inside tool
inputs, the placeholder ``{{ev:<tool_name>}}`` is replaced with the evidence ID(s) the
framework returned for that tool, so scripted diagnoses cite *real* ledger entries and
go through exactly the same validation as a live model.

This is clearly a replay, not intelligence: the demo labels it as such.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from tourniquet.core.models import Usage
from tourniquet.llm.base import LLMTurn, ToolCall, ToolResult

_PLACEHOLDER = re.compile(r"^\{\{ev:(\w+)\}\}$")


class ScriptedProvider:
    name = "scripted"

    def __init__(self, turns: list[dict[str, Any]], model: str = "scripted-replay") -> None:
        self.turns = turns
        self.model = model

    def start(self, system: str, tools: list[dict[str, Any]]) -> ScriptedConversation:
        return ScriptedConversation(copy.deepcopy(self.turns))


class ScriptedConversation:
    def __init__(self, turns: list[dict[str, Any]]) -> None:
        self.turns = turns
        self.i = 0
        self.seen: dict[str, list[str]] = {}

    def _resolve(self, value: Any) -> Any:
        if isinstance(value, str):
            m = _PLACEHOLDER.match(value)
            if m:
                ids = self.seen.get(m.group(1), [])
                return ids[-1] if ids else value
            return value
        if isinstance(value, list):
            out: list[Any] = []
            for v in value:
                m = _PLACEHOLDER.match(v) if isinstance(v, str) else None
                out.extend(self.seen.get(m.group(1), [v]) if m else [self._resolve(v)])
            return out
        if isinstance(value, dict):
            return {k: self._resolve(v) for k, v in value.items()}
        return value

    def send(self, content: str | list[ToolResult]) -> LLMTurn:
        if isinstance(content, list):
            for r in content:
                if r.evidence_id:
                    self.seen.setdefault(r.tool_name, []).append(r.evidence_id)
        if self.i >= len(self.turns):
            return LLMTurn(text="(script finished)", stop_reason="end_turn", usage=Usage(llm_calls=1))
        turn = self.turns[self.i]
        self.i += 1
        calls = [
            ToolCall(id=f"call_{self.i}_{n}", name=c["name"], input=self._resolve(c.get("input", {})))
            for n, c in enumerate(turn.get("tool_calls", []))
        ]
        return LLMTurn(
            text=turn.get("text", ""),
            tool_calls=calls,
            stop_reason="tool_use" if calls else "end_turn",
            usage=Usage(llm_calls=1),
        )
