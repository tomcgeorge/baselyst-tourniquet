"""Grafana Loki log search. 🧪"""

from __future__ import annotations

import time
from typing import Any

import httpx

from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema


class LokiQueryTool(Tool):
    name = "loki_query"
    description = 'Search logs with LogQL, e.g. {app="checkout"} |~ "(?i)error|exception". Returns up to 50 lines.'
    input_schema = schema({"logql": {"type": "string"}, "minutes": {"type": "integer"}})

    def __init__(self, url: str, timeout: float = 15.0) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        end = time.time_ns()
        start = end - int(args.get("minutes", 30)) * 60 * 1_000_000_000
        r = httpx.get(f"{self.url}/loki/api/v1/query_range",
                      params={"query": args["logql"], "start": start, "end": end, "limit": 50, "direction": "backward"},
                      timeout=self.timeout)
        r.raise_for_status()
        lines = [v[1] for stream in r.json()["data"]["result"] for v in stream.get("values", [])][:50]
        return ToolOutput(f"{len(lines)} line(s) for `{args['logql']}`", lines)
