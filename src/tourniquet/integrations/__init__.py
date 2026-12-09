"""Adapters to real infrastructure. Each one implements the same Tool / Action / Probe
contracts as the simulator, so the loop does not change between sim and production.

Status legend used in docs/integrations.md:
  ✅ exercised by tests (via the simulator contract)
  🧪 written against the vendor SDK/API docs; not yet exercised against a live system
"""

from __future__ import annotations

from tourniquet.actions.base import Action
from tourniquet.config import TourniquetConfig
from tourniquet.tools.base import Tool


def build_toolsets(cfg: TourniquetConfig) -> list[Tool]:
    tools: list[Tool] = []
    for ts in cfg.toolsets:
        o = ts.options
        if ts.kind == "prometheus":
            from tourniquet.integrations.prometheus import PrometheusQueryTool

            tools.append(PrometheusQueryTool(o.get("url", cfg.verifier.prometheus_url)))
        elif ts.kind == "loki":
            from tourniquet.integrations.loki import LokiQueryTool

            tools.append(LokiQueryTool(o.get("url", "http://localhost:3100")))
        elif ts.kind == "kubernetes":
            from tourniquet.integrations.kubernetes import kubernetes_tools

            tools += kubernetes_tools(o.get("namespace", "default"))
        elif ts.kind == "aws":
            from tourniquet.integrations.aws import aws_tools

            tools += aws_tools(o.get("region"))
        elif ts.kind == "azure":
            from tourniquet.integrations.azure import azure_tools

            tools += azure_tools(o.get("workspace_id"))
        elif ts.kind == "github":
            from tourniquet.integrations.github import github_tools

            tools += github_tools(o["repo"])
        elif ts.kind == "mcp":
            from tourniquet.mcp.client import MCPToolset

            tools += MCPToolset(o["command"], o.get("args", []), allow=o.get("allow")).tools()
    return tools


def build_action_packs(cfg: TourniquetConfig) -> list[Action]:
    actions: list[Action] = []
    for pack in cfg.action_packs:
        if pack == "kubernetes":
            from tourniquet.integrations.kubernetes import kubernetes_actions

            actions += kubernetes_actions()
        elif pack == "aws":
            from tourniquet.integrations.aws import aws_actions

            actions += aws_actions()
    return actions


def build_probe(cfg: TourniquetConfig):  # type: ignore[no-untyped-def]
    from tourniquet.integrations.prometheus import PrometheusProbe

    return PrometheusProbe(cfg.verifier.prometheus_url, cfg.verifier.metric_queries)
