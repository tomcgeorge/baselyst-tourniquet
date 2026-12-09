"""Consume an external MCP server's tools as read-only evidence tools. 🧪

    toolsets:
      - kind: mcp
        options:
          command: npx
          args: ["-y", "some-prometheus-mcp-server"]
          allow: ["query", "list_metrics"]     # allow-list: only read tools

Only allow-listed tools are exposed to the investigator. Each call opens a short-lived
session (simple and robust; pooling is on the roadmap).
"""

from __future__ import annotations

import asyncio
from typing import Any

from tourniquet.tools.base import Tool, ToolContext, ToolOutput


def _require_mcp():  # type: ignore[no-untyped-def]
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError as exc:  # pragma: no cover
        raise ImportError("pip install 'baselyst-tourniquet[mcp]'") from exc
    return ClientSession, StdioServerParameters, stdio_client


class MCPToolset:
    def __init__(self, command: str, args: list[str], allow: list[str] | None = None, prefix: str = "mcp_") -> None:
        self.command = command
        self.args = args
        self.allow = set(allow) if allow else None
        self.prefix = prefix

    async def _with_session(self, fn):  # type: ignore[no-untyped-def]
        ClientSession, StdioServerParameters, stdio_client = _require_mcp()
        params = StdioServerParameters(command=self.command, args=self.args)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return await fn(session)

    def tools(self) -> list[Tool]:
        async def _list(session):  # type: ignore[no-untyped-def]
            return (await session.list_tools()).tools

        remote = asyncio.run(self._with_session(_list))
        return [MCPTool(self, t.name, t.description or "", t.inputSchema or {"type": "object", "properties": {}})
                for t in remote if self.allow is None or t.name in self.allow]

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        async def _call(session):  # type: ignore[no-untyped-def]
            res = await session.call_tool(name, arguments)
            return "\n".join(getattr(c, "text", str(c)) for c in res.content)

        return asyncio.run(self._with_session(_call))


class MCPTool(Tool):
    def __init__(self, toolset: MCPToolset, remote_name: str, description: str, input_schema: dict[str, Any]) -> None:
        self.toolset = toolset
        self.remote_name = remote_name
        self.name = f"{toolset.prefix}{remote_name}"
        self.description = f"[via MCP] {description}"
        self.input_schema = input_schema

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        text = self.toolset.call(self.remote_name, args)
        return ToolOutput(text[:4000])
