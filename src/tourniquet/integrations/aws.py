"""AWS: CloudWatch Logs Insights, CloudWatch metrics, ECS state (tools) and ECS actions. 🧪

Claude on Amazon Bedrock is configured separately via ``llm.platform: bedrock``.
For EKS, use the Kubernetes integration.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from tourniquet.actions.base import Action, ActionContext
from tourniquet.core.models import ActionProposal, ActionResult
from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema


def _boto(service: str, region: str | None):  # type: ignore[no-untyped-def]
    try:
        import boto3
    except ImportError as exc:  # pragma: no cover
        raise ImportError("pip install 'baselyst-tourniquet[aws]'") from exc
    return boto3.client(service, region_name=region)


class _AwsTool(Tool):
    def __init__(self, region: str | None) -> None:
        self.region = region


class CloudWatchLogsInsights(_AwsTool):
    name = "aws_logs_insights"
    description = ("Run a CloudWatch Logs Insights query, e.g. "
                   "'fields @timestamp, @message | filter @message like /ERROR/ | sort @timestamp desc | limit 50'.")
    input_schema = schema({"log_group": {"type": "string"}, "query": {"type": "string"}, "minutes": {"type": "integer"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        logs = _boto("logs", self.region)
        end = datetime.now(UTC)
        start = end - timedelta(minutes=int(args.get("minutes", 30)))
        qid = logs.start_query(logGroupName=args["log_group"], startTime=int(start.timestamp()),
                               endTime=int(end.timestamp()), queryString=args["query"], limit=50)["queryId"]
        for _ in range(30):
            res = logs.get_query_results(queryId=qid)
            if res["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
                break
            time.sleep(1)
        rows = [{f["field"]: f["value"] for f in row} for row in res.get("results", [])]
        return ToolOutput(f"{len(rows)} row(s) from {args['log_group']} ({res['status']})", rows)


class CloudWatchMetric(_AwsTool):
    name = "aws_cloudwatch_metric"
    description = "Get a CloudWatch metric series (1-minute points)."
    input_schema = schema({
        "namespace": {"type": "string", "description": "e.g. AWS/ApplicationELB"},
        "metric_name": {"type": "string"},
        "dimensions_json": {"type": "string", "description": 'e.g. {"LoadBalancer": "app/x/123"}'},
        "stat": {"type": "string", "description": "Average | Sum | Maximum | p99"},
        "minutes": {"type": "integer"},
    })

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        cw = _boto("cloudwatch", self.region)
        end = datetime.now(UTC)
        dims = [{"Name": k, "Value": v} for k, v in json.loads(args.get("dimensions_json") or "{}").items()]
        stat = args.get("stat", "Average")
        kw: dict[str, Any] = {"ExtendedStatistics": [stat]} if stat.startswith("p") else {"Statistics": [stat]}
        res = cw.get_metric_statistics(Namespace=args["namespace"], MetricName=args["metric_name"], Dimensions=dims,
                                       StartTime=end - timedelta(minutes=int(args.get("minutes", 30))), EndTime=end,
                                       Period=60, **kw)
        pts = sorted(res.get("Datapoints", []), key=lambda p: p["Timestamp"])
        series = [{"t": p["Timestamp"].isoformat(), "v": p.get(stat) or p.get("ExtendedStatistics", {}).get(stat)}
                  for p in pts]
        return ToolOutput(f"{len(series)} point(s) for {args['namespace']}/{args['metric_name']} {stat}", series)


class EcsServiceState(_AwsTool):
    name = "aws_ecs_service"
    description = "ECS service deployments (task definitions, rollout state) and the latest service events."
    input_schema = schema({"cluster": {"type": "string"}, "service": {"type": "string"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        ecs = _boto("ecs", self.region)
        svc = ecs.describe_services(cluster=args["cluster"], services=[args["service"]])["services"][0]
        data = {
            "desired": svc["desiredCount"], "running": svc["runningCount"],
            "deployments": [{"task_definition": d["taskDefinition"], "status": d["status"],
                             "rollout": d.get("rolloutState"), "created": str(d.get("createdAt"))}
                            for d in svc["deployments"]],
            "events": [e["message"] for e in svc["events"][:10]],
        }
        return ToolOutput(f"{args['service']}: {data['running']}/{data['desired']} running", data)


def aws_tools(region: str | None = None) -> list[Tool]:
    return [CloudWatchLogsInsights(region), CloudWatchMetric(region), EcsServiceState(region)]


class EcsParams(BaseModel):
    model_config = {"extra": "forbid"}
    cluster: str
    service: str
    region: str | None = None


class EcsScaleParams(EcsParams):
    desired_count: int = Field(ge=0, le=500)


class EcsTaskDefParams(EcsParams):
    task_definition: str = Field(description="family:revision or full ARN")


class EcsScale(Action):
    name = "aws_ecs_scale_service"
    description = "Set an ECS service's desired task count."
    params_model = EcsScaleParams

    def execute(self, proposal: ActionProposal, params: EcsScaleParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        ecs = _boto("ecs", params.region)
        cur = ecs.describe_services(cluster=params.cluster, services=[params.service])["services"][0]["desiredCount"]
        if not ctx.dry_run:
            ecs.update_service(cluster=params.cluster, service=params.service, desiredCount=params.desired_count)
        return ActionResult(proposal_id=proposal.id, action=self.name, success=True,
                            output=f"{params.service} desired {cur} -> {params.desired_count}",
                            rollback_token={**params.model_dump(), "desired_count": cur})

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        t = result.rollback_token or {}
        _boto("ecs", t.get("region")).update_service(cluster=t["cluster"], service=t["service"],
                                                     desiredCount=t["desired_count"])
        return ActionResult(proposal_id=result.proposal_id, action=self.name, success=True,
                            output=f"desired count restored to {t['desired_count']}")


class EcsSetTaskDefinition(Action):
    name = "aws_ecs_set_task_definition"
    description = "Point an ECS service at a specific task definition (e.g. the previous revision to roll back)."
    params_model = EcsTaskDefParams

    def execute(self, proposal: ActionProposal, params: EcsTaskDefParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        ecs = _boto("ecs", params.region)
        cur = ecs.describe_services(cluster=params.cluster, services=[params.service])["services"][0]["taskDefinition"]
        if not ctx.dry_run:
            ecs.update_service(cluster=params.cluster, service=params.service, taskDefinition=params.task_definition)
        return ActionResult(proposal_id=proposal.id, action=self.name, success=True,
                            output=f"{params.service}: {cur} -> {params.task_definition}",
                            rollback_token={**params.model_dump(), "task_definition": cur})

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        t = result.rollback_token or {}
        _boto("ecs", t.get("region")).update_service(cluster=t["cluster"], service=t["service"],
                                                     taskDefinition=t["task_definition"])
        return ActionResult(proposal_id=result.proposal_id, action=self.name, success=True,
                            output=f"task definition restored to {t['task_definition']}")


class EcsForceNewDeployment(Action):
    name = "aws_ecs_force_new_deployment"
    description = "Replace all tasks of an ECS service with fresh ones (a restart)."
    params_model = EcsParams
    reversible = False

    def execute(self, proposal: ActionProposal, params: EcsParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        if not ctx.dry_run:
            _boto("ecs", params.region).update_service(cluster=params.cluster, service=params.service,
                                                       forceNewDeployment=True)
        return ActionResult(proposal_id=proposal.id, action=self.name, success=True,
                            output=f"forced new deployment of {params.service}")


def aws_actions() -> list[Action]:
    return [EcsScale(), EcsSetTaskDefinition(), EcsForceNewDeployment()]
