"""Azure: Log Analytics (KQL) and Azure Monitor metrics. 🧪

Auth uses ``DefaultAzureCredential`` (managed identity, workload identity, az login...).
Claude on Microsoft Foundry is configured via ``llm.platform: foundry``. For AKS
remediation, use the Kubernetes action pack; Azure-native actions (Container Apps
revisions, App Service slots) are on the roadmap.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema


def _cred():  # type: ignore[no-untyped-def]
    try:
        from azure.identity import DefaultAzureCredential
    except ImportError as exc:  # pragma: no cover
        raise ImportError("pip install 'baselyst-tourniquet[azure]'") from exc
    return DefaultAzureCredential()


class LogAnalyticsQuery(Tool):
    name = "azure_log_analytics"
    description = ("Run a KQL query against a Log Analytics workspace, e.g. "
                   "\"ContainerLogV2 | where LogMessage has 'error' | take 50\".")
    input_schema = schema({"kql": {"type": "string"}, "minutes": {"type": "integer"}})

    def __init__(self, workspace_id: str | None) -> None:
        self.workspace_id = workspace_id

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        from azure.monitor.query import LogsQueryClient

        if not self.workspace_id:
            return ToolOutput("ERROR: azure toolset needs options.workspace_id")
        res = LogsQueryClient(_cred()).query_workspace(
            self.workspace_id, args["kql"], timespan=timedelta(minutes=int(args.get("minutes", 30))))
        rows = []
        for table in getattr(res, "tables", []) or []:
            cols = [c if isinstance(c, str) else getattr(c, "name", str(c)) for c in table.columns]
            rows += [dict(zip(cols, r, strict=False)) for r in table.rows[:50]]
        return ToolOutput(f"{len(rows)} row(s)", rows[:50])


class AzureMetrics(Tool):
    name = "azure_metrics"
    description = "Azure Monitor metrics for a resource URI, e.g. requests or 'Http5xx' for an App Service."
    input_schema = schema({"resource_uri": {"type": "string"},
                           "metric_names": {"type": "array", "items": {"type": "string"}},
                           "minutes": {"type": "integer"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        from azure.monitor.query import MetricsQueryClient

        res = MetricsQueryClient(_cred()).query_resource(
            args["resource_uri"], metric_names=args["metric_names"],
            timespan=timedelta(minutes=int(args.get("minutes", 30))))
        out = {}
        for m in res.metrics:
            pts = [p for ts in m.timeseries for p in ts.data]
            out[m.name] = [{"t": p.timestamp.isoformat(), "avg": p.average, "max": p.maximum, "total": p.total}
                           for p in pts[-30:]]
        return ToolOutput(f"{len(out)} metric(s) for {args['resource_uri'].split('/')[-1]}", out)


def azure_tools(workspace_id: str | None = None) -> list[Tool]:
    return [LogAnalyticsQuery(workspace_id), AzureMetrics()]
