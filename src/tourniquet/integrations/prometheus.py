"""Prometheus: an investigation tool (instant/range PromQL) and the verifier's probe. 🧪"""

from __future__ import annotations

from typing import Any

import httpx

from tourniquet.core.models import Alert
from tourniquet.runbooks.schema import VerifyCheck
from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema


class PrometheusQueryTool(Tool):
    name = "prometheus_query"
    description = "Run an instant PromQL query against Prometheus. Returns up to 20 series."
    input_schema = schema({"promql": {"type": "string"}})

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        r = httpx.get(f"{self.url}/api/v1/query", params={"query": args["promql"]}, timeout=self.timeout)
        r.raise_for_status()
        result = r.json()["data"]["result"][:20]
        rows = [{"metric": s.get("metric", {}), "value": s.get("value", [None, None])[1]} for s in result]
        return ToolOutput(f"{len(rows)} series for `{args['promql']}`", rows)


class PrometheusProbe:
    """Verifier probe. Give it its own read-only network path/credentials in production."""

    def __init__(self, url: str, metric_queries: dict[str, str], timeout: float = 10.0) -> None:
        self.url = url.rstrip("/")
        self.metric_queries = metric_queries
        self.timeout = timeout

    def measure(self, check: VerifyCheck, alert: Alert) -> float | None:
        service = check.service.replace("{{service}}", alert.service)
        query = check.promql or (self.metric_queries.get(check.metric or "") or "")
        if not query:
            return None
        query = query.replace("{service}", service).replace("{{service}}", service)
        try:
            r = httpx.get(f"{self.url}/api/v1/query", params={"query": query}, timeout=self.timeout)
            r.raise_for_status()
            result = r.json()["data"]["result"]
            return float(result[0]["value"][1]) if result else None
        except Exception:
            return None  # unmeasurable counts as not verified
