"""Kubernetes tools (read-only) and actions (scale / restart / rollback). 🧪

Works for any conformant cluster: EKS, AKS, GKE, kind. Give the investigator a
read-only ServiceAccount and the executor a separate, narrowly scoped one (see
docs/safety-model.md for an example RBAC split).
"""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from tourniquet.actions.base import Action, ActionContext
from tourniquet.core.models import ActionProposal, ActionResult
from tourniquet.tools.base import Tool, ToolContext, ToolOutput, schema


def _clients():  # type: ignore[no-untyped-def]
    try:
        from kubernetes import client, config
    except ImportError as exc:  # pragma: no cover
        raise ImportError("pip install 'baselyst-tourniquet[kubernetes]'") from exc
    try:
        config.load_incluster_config()
    except Exception:
        config.load_kube_config()
    return client.CoreV1Api(), client.AppsV1Api()


_NS = {"type": "string", "description": "Kubernetes namespace"}


class K8sPods(Tool):
    name = "k8s_get_pods"
    description = "List pods for a label selector with phase, restarts and last termination reason."
    input_schema = schema({"namespace": _NS, "label_selector": {"type": "string", "description": "e.g. app=checkout"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        core, _ = _clients()
        pods = core.list_namespaced_pod(args["namespace"], label_selector=args["label_selector"]).items
        rows = []
        for p in pods[:30]:
            st = (p.status.container_statuses or [None])[0]
            term = getattr(getattr(getattr(st, "last_state", None), "terminated", None), "reason", None)
            rows.append({"pod": p.metadata.name, "phase": p.status.phase,
                         "restarts": st.restart_count if st else 0, "last_termination": term})
        return ToolOutput(f"{len(rows)} pod(s) for {args['label_selector']}", rows)


class K8sEvents(Tool):
    name = "k8s_get_events"
    description = "Recent Kubernetes events for an object name (pods, deployments) in a namespace."
    input_schema = schema({"namespace": _NS, "name": {"type": "string"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        core, _ = _clients()
        evs = core.list_namespaced_event(args["namespace"], field_selector=f"involvedObject.name={args['name']}").items
        rows = [{"type": e.type, "reason": e.reason, "message": e.message, "count": e.count} for e in evs[-25:]]
        return ToolOutput(f"{len(rows)} event(s) for {args['name']}", rows)


class K8sRolloutHistory(Tool):
    name = "k8s_rollout_history"
    description = "ReplicaSet revisions of a deployment with images and creation time (recent changes)."
    input_schema = schema({"namespace": _NS, "deployment": {"type": "string"}})

    def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        _, apps = _clients()
        rss = apps.list_namespaced_replica_set(args["namespace"]).items
        rows = []
        for rs in rss:
            owners = rs.metadata.owner_references or []
            if any(o.name == args["deployment"] for o in owners):
                rows.append({
                    "revision": (rs.metadata.annotations or {}).get("deployment.kubernetes.io/revision"),
                    "created": rs.metadata.creation_timestamp.isoformat() if rs.metadata.creation_timestamp else None,
                    "images": [c.image for c in rs.spec.template.spec.containers],
                    "replicas": rs.status.replicas,
                })
        rows.sort(key=lambda r: int(r["revision"] or 0), reverse=True)
        return ToolOutput(f"{len(rows)} revision(s) of {args['deployment']}", rows[:10])


def kubernetes_tools(default_namespace: str = "default") -> list[Tool]:
    return [K8sPods(), K8sEvents(), K8sRolloutHistory()]


class DeployParams(BaseModel):
    model_config = {"extra": "forbid"}
    service: str = Field(description="Deployment name")
    namespace: str = "default"


class ScaleParams(DeployParams):
    replicas: int = Field(ge=0, le=200)


class K8sScale(Action):
    name = "scale_deployment"
    description = "Set a Deployment's replica count."
    params_model = ScaleParams

    def execute(self, proposal: ActionProposal, params: ScaleParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        _, apps = _clients()
        cur = apps.read_namespaced_deployment_scale(params.service, params.namespace).spec.replicas
        if not ctx.dry_run:
            apps.patch_namespaced_deployment_scale(params.service, params.namespace, {"spec": {"replicas": params.replicas}})
        return ActionResult(proposal_id=proposal.id, action=self.name, success=True,
                            output=f"{params.namespace}/{params.service} {cur} -> {params.replicas}",
                            rollback_token={"service": params.service, "namespace": params.namespace, "replicas": cur})

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        t = result.rollback_token or {}
        _, apps = _clients()
        apps.patch_namespaced_deployment_scale(t["service"], t["namespace"], {"spec": {"replicas": t["replicas"]}})
        return ActionResult(proposal_id=result.proposal_id, action=self.name, success=True,
                            output=f"scaled back to {t['replicas']}")


class K8sRestart(Action):
    name = "restart_deployment"
    description = "Rolling restart of a Deployment (like `kubectl rollout restart`)."
    params_model = DeployParams
    reversible = False

    def execute(self, proposal: ActionProposal, params: DeployParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        _, apps = _clients()
        patch = {"spec": {"template": {"metadata": {"annotations": {
            "kubectl.kubernetes.io/restartedAt": datetime.now(UTC).isoformat()}}}}}
        if not ctx.dry_run:
            apps.patch_namespaced_deployment(params.service, params.namespace, patch)
        return ActionResult(proposal_id=proposal.id, action=self.name, success=True,
                            output=f"restarted {params.namespace}/{params.service}")


class K8sRollback(Action):
    name = "rollback_release"
    description = "Roll a Deployment back to its previous revision (`kubectl rollout undo`)."
    params_model = DeployParams

    def _kubectl(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=60, check=False)

    def execute(self, proposal: ActionProposal, params: DeployParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        if ctx.dry_run:
            return ActionResult(proposal_id=proposal.id, action=self.name, success=True, output="dry run")
        p = self._kubectl("rollout", "undo", f"deployment/{params.service}", "-n", params.namespace)
        return ActionResult(proposal_id=proposal.id, action=self.name, success=p.returncode == 0,
                            output=(p.stdout or p.stderr).strip(),
                            rollback_token={"service": params.service, "namespace": params.namespace})

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        t = result.rollback_token or {}
        p = self._kubectl("rollout", "undo", f"deployment/{t['service']}", "-n", t["namespace"])
        return ActionResult(proposal_id=result.proposal_id, action=self.name, success=p.returncode == 0,
                            output=(p.stdout or p.stderr).strip())


def kubernetes_actions() -> list[Action]:
    return [K8sScale(), K8sRestart(), K8sRollback()]
