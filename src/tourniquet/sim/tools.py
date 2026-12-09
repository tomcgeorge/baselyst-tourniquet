"""Read-only tools over the simulated world (same shape as the real integrations)."""

from __future__ import annotations

from typing import Any

from tourniquet.sim.world import HEALTHY, TOPOLOGY, SimWorld
from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema

_SERVICE = {"type": "string", "description": "Service name, e.g. checkout"}


class _SimTool(Tool):
    def __init__(self, world: SimWorld) -> None:
        self.world = world


class QueryLogs(_SimTool):
    name = "query_logs"
    description = "Search recent log lines of a service with a regex pattern."
    input_schema = schema({"service": _SERVICE, "pattern": {"type": "string"},
                           "minutes": {"type": "integer", "description": "Look-back window"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        lines = self.world.search_logs(args["service"], args.get("pattern") or ".")
        return ToolOutput(f"{len(lines)} matching line(s) in {args['service']} (last {args.get('minutes', 30)}m)",
                          lines[-20:])


class QueryMetrics(_SimTool):
    name = "query_metrics"
    description = ("Current value and 30-minute baseline for a service metric. Metrics: error_rate, "
                   "latency_p99_ms, cpu_pct, memory_pct, db_connections, restarts.")
    input_schema = schema({"service": _SERVICE, "metric": {"type": "string"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        s, m = args["service"], args["metric"]
        if m not in HEALTHY:
            return ToolOutput(f"ERROR: unknown metric '{m}'. Known: {', '.join(HEALTHY)}")
        now, base = self.world.metric(s, m), HEALTHY[m]
        return ToolOutput(f"{s} {m}={now:g} (30m ago {base:g})", {"service": s, "metric": m, "now": now,
                                                                     "baseline_30m": base})


class GetRecentDeploys(_SimTool):
    name = "get_recent_deploys"
    description = "Deployments in the last 120 minutes. Use service='*' for all services."
    input_schema = schema({"service": _SERVICE})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        svc = args.get("service", "*")
        rows = [d for d in self.world.deploys if svc in ("*", "", d["service"])]
        if not rows:
            return ToolOutput(f"no deploys for {svc} in the last 120 minutes", [])
        text = "; ".join(f"{d['service']}: {d['version']} deployed {d['minutes_ago']} minutes ago by {d['by']} "
                         f"(previous {d['previous']}), change: '{d['change']}'" for d in rows)
        return ToolOutput(text, rows)


class DescribeService(_SimTool):
    name = "describe_service"
    description = "Replicas, version, restarts, last termination reason and resource usage for a service."
    input_schema = schema({"service": _SERVICE})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        s = args["service"]
        svc = self.world.services.get(s)
        if svc is None:
            return ToolOutput(f"ERROR: unknown service '{s}'. Known: {', '.join(TOPOLOGY)}")
        restarts = int(self.world.metric(s, "restarts"))
        leak = any(f.active and f.type == "connection_leak" and f.service == s for f in self.world.faults)
        info = {
            "replicas": svc.replicas, "version": svc.version, "restarts": restarts,
            "last_termination": "OOMKilled" if restarts else "none",
            "cpu_pct": self.world.metric(s, "cpu_pct"), "memory_pct": self.world.metric(s, "memory_pct"),
            "open_db_connections": 82 if leak else 4,
        }
        return ToolOutput(" ".join(f"{k}={v}" for k, v in info.items()), info)


class GetServiceTopology(_SimTool):
    name = "get_service_topology"
    description = "Service dependency graph (who calls whom), from traces."
    input_schema = schema({})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        edges = [f"{a} -> {b}" for a, deps in TOPOLOGY.items() for b in deps]
        return ToolOutput("; ".join(edges), TOPOLOGY)


class GetFeatureFlags(_SimTool):
    name = "get_feature_flags"
    description = "Feature flags for a service and when they last changed."
    input_schema = schema({"service": _SERVICE})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        s = args["service"]
        svc = self.world.services.get(s)
        if not svc or not svc.flags:
            return ToolOutput(f"no feature flags changed recently for {s}", {})
        parts = []
        for flag, on in svc.flags.items():
            mins = self.world.flag_changes.get((s, flag))
            parts.append(f"{flag}={'true' if on else 'false'}" + (f" (changed {mins} minutes ago)" if mins else ""))
        return ToolOutput("; ".join(parts), svc.flags)


def sim_tools(world: SimWorld) -> list[Tool]:
    return [cls(world) for cls in (QueryLogs, QueryMetrics, GetRecentDeploys, DescribeService,
                                   GetServiceTopology, GetFeatureFlags)]
