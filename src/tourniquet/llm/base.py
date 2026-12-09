"""Provider-neutral conversation interface.

The investigator drives a tool loop through ``Conversation.send``. Each provider keeps
its own native message history (Claude needs its content blocks, including thinking
blocks, appended back unchanged), so the framework never round-trips provider data
through a lossy common format.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from tourniquet.core.models import Usage


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class ToolResult:
    tool_use_id: str
    content: str
    is_error: bool = False
    tool_name: str = ""
    evidence_id: str | None = None


@dataclass
class LLMTurn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end_turn"
    usage: Usage = field(default_factory=Usage)


class Conversation(Protocol):
    def send(self, content: str | list[ToolResult]) -> LLMTurn: ...


class LLMProvider(Protocol):
    name: str
    model: str

    def start(self, system: str, tools: list[dict[str, Any]]) -> Conversation: ...


class LLMRefusalError(RuntimeError):
    def __init__(self, message: str, category: str | None = None) -> None:
        super().__init__(message)
        self.category = category


# USD per million tokens (input, output). Estimates for the bench's cost column;
# check current pricing before quoting numbers. Unknown models report $0.
PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int,
                  cache_read: int = 0, cache_write: int = 0) -> float:
    key = model.removeprefix("anthropic.").removeprefix("global.anthropic.").removeprefix("us.anthropic.")
    p_in, p_out = PRICES.get(key, (0.0, 0.0))
    return (
        input_tokens * p_in + output_tokens * p_out + cache_read * p_in * 0.1 + cache_write * p_in * 1.25
    ) / 1_000_000
