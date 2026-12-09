"""Tool contract.

A *tool* is a read-only data source (logs, metrics, traces, deploy history, topology,
runbook search). Tools never mutate anything: mutations are *actions* and go through
the policy engine. Keeping the two apart is what lets the investigator run with
read-only credentials.
"""

from __future__ import annotations

import importlib.metadata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from tourniquet.core.ledger import EvidenceLedger
from tourniquet.core.models import Alert, Evidence


@dataclass
class ToolContext:
    alert: Alert
    environment: str = "production"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolOutput:
    summary: str
    data: Any = None


class Tool(ABC):
    name: str
    description: str
    # JSON Schema for the arguments. Keep every property `required` and
    # `additionalProperties: false` so it works with strict tool use.
    input_schema: dict[str, Any]

    @abstractmethod
    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput: ...

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}


def schema(properties: dict[str, Any]) -> dict[str, Any]:
    """Helper: a strict-mode-compatible object schema where every property is required."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        for t in tools or []:
            self.register(t)

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def specs(self) -> list[dict[str, Any]]:
        return [t.spec() for t in self._tools.values()]

    def call(self, name: str, args: dict[str, Any], ctx: ToolContext, ledger: EvidenceLedger) -> Evidence:
        """Run a tool and record the result (or the error) as evidence."""
        tool = self._tools.get(name)
        if tool is None:
            return ledger.add(name, args, f"ERROR: unknown tool '{name}'. Available: {', '.join(self.names())}")
        try:
            out = tool.run(args, ctx)
            return ledger.add(name, args, out.summary, out.data)
        except Exception as exc:  # tools talk to the outside world; never crash the loop
            return ledger.add(name, args, f"ERROR: {type(exc).__name__}: {exc}")

    def load_entry_points(self, group: str = "tourniquet.tools") -> None:
        """Discover third-party tools registered as Python entry points."""
        for ep in importlib.metadata.entry_points(group=group):
            obj = ep.load()
            self.register(obj() if isinstance(obj, type) else obj)
