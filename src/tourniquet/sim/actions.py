"""Typed actions over the simulated world. Wrong actions don't fix anything."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from tourniquet.actions.base import Action, ActionContext
from tourniquet.core.models import ActionProposal, ActionResult
from tourniquet.sim.world import SimWorld


class ServiceParams(BaseModel):
    model_config = {"extra": "forbid"}
    service: str


class ScaleParams(BaseModel):
    model_config = {"extra": "forbid"}
    service: str
    replicas: int | None = Field(default=None, ge=0, le=100)
    factor: float | None = Field(default=None, ge=0, le=10)

    @model_validator(mode="after")
    def one_of(self) -> ScaleParams:
        if (self.replicas is None) == (self.factor is None):
            raise ValueError("give exactly one of replicas or factor")
        return self


class FlagParams(BaseModel):
    model_config = {"extra": "forbid"}
    service: str
    flag: str
    enabled: bool


class _SimAction(Action):
    def __init__(self, world: SimWorld) -> None:
        self.world = world

    def _res(self, p: ActionProposal, ok: bool, out: str, token: dict | None = None) -> ActionResult:
        self.world.action_log.append(f"{p.action} {p.params} -> {out}")
        return ActionResult(proposal_id=p.id, action=p.action, success=ok, output=out, rollback_token=token)

    def _known(self, service: str) -> bool:
        return service in self.world.services


class RollbackRelease(_SimAction):
    name = "rollback_release"
    description = "Roll a service back to its previous release."
    params_model = ServiceParams

    def execute(self, proposal: ActionProposal, params: ServiceParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        svc = self.world.services.get(params.service)
        if svc is None or not svc.previous_version:
            return self._res(proposal, False, f"no previous release recorded for {params.service}")
        fixed = []
        for i, f in enumerate(self.world.faults):
            if f.active and f.service == params.service and f.type in ("bad_deploy", "retry_storm", "benign_deploy"):
                f.active = False
                fixed.append(i)
        token = {"service": svc.name, "version": svc.version, "faults": fixed}
        svc.version, svc.previous_version = svc.previous_version, svc.version
        return self._res(proposal, True, f"{svc.name} rolled back to {svc.version}", token)

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        t = result.rollback_token or {}
        svc = self.world.services[t["service"]]
        svc.previous_version, svc.version = svc.version, t["version"]
        for i in t.get("faults", []):
            self.world.faults[i].active = True
        return ActionResult(proposal_id=result.proposal_id, action=self.name, success=True,
                            output=f"{svc.name} restored to {svc.version}")


class ScaleDeployment(_SimAction):
    name = "scale_deployment"
    description = "Set a service's replica count (replicas) or multiply it (factor)."
    params_model = ScaleParams

    def _target(self, params: ScaleParams) -> int:
        cur = self.world.services[params.service].replicas
        return params.replicas if params.replicas is not None else round(cur * (params.factor or 1))

    def blast_radius(self, params: ScaleParams, ctx: ActionContext) -> int:  # type: ignore[override]
        if not self._known(params.service):
            return 1
        return max(1, abs(self._target(params) - self.world.services[params.service].replicas))

    def execute(self, proposal: ActionProposal, params: ScaleParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        if not self._known(params.service):
            return self._res(proposal, False, f"unknown service {params.service}")
        svc = self.world.services[params.service]
        old, new = svc.replicas, self._target(params)
        svc.replicas = new
        fixed = []
        for i, f in enumerate(self.world.faults):
            if f.active and f.type == "traffic_spike" and f.service == svc.name and new >= f.params["required_replicas"]:
                f.active = False
                fixed.append(i)
        return self._res(proposal, True, f"{svc.name} scaled {old} -> {new}",
                         {"service": svc.name, "replicas": old, "faults": fixed})

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        t = result.rollback_token or {}
        self.world.services[t["service"]].replicas = t["replicas"]
        for i in t.get("faults", []):
            self.world.faults[i].active = True
        return ActionResult(proposal_id=result.proposal_id, action=self.name, success=True,
                            output=f"{t['service']} scaled back to {t['replicas']}")


class RestartDeployment(_SimAction):
    name = "restart_deployment"
    description = "Rolling restart of a service's pods (clears leaked memory/connections; not a root-cause fix)."
    params_model = ServiceParams
    reversible = False

    def blast_radius(self, params: ServiceParams, ctx: ActionContext) -> int:  # type: ignore[override]
        svc = self.world.services.get(params.service)
        return svc.replicas if svc else 1

    def execute(self, proposal: ActionProposal, params: ServiceParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        if not self._known(params.service):
            return self._res(proposal, False, f"unknown service {params.service}")
        for f in self.world.faults:
            if f.active and f.service == params.service and f.type in ("memory_leak", "connection_leak"):
                f.active = False
        return self._res(proposal, True, f"{params.service} restarted")


class ToggleFeatureFlag(_SimAction):
    name = "toggle_feature_flag"
    description = "Turn a feature flag on or off for a service."
    params_model = FlagParams

    def execute(self, proposal: ActionProposal, params: FlagParams, ctx: ActionContext) -> ActionResult:  # type: ignore[override]
        svc = self.world.services.get(params.service)
        if svc is None or params.flag not in svc.flags:
            return self._res(proposal, False, f"flag {params.flag} not found on {params.service}")
        old = svc.flags[params.flag]
        svc.flags[params.flag] = params.enabled
        fixed = []
        for i, f in enumerate(self.world.faults):
            if f.active and f.type == "flag_misfire" and f.service == svc.name and \
                    f.params.get("flag") == params.flag and not params.enabled:
                f.active = False
                fixed.append(i)
        return self._res(proposal, True, f"{svc.name} flag {params.flag}: {old} -> {params.enabled}",
                         {"service": svc.name, "flag": params.flag, "previous": old, "faults": fixed})

    def rollback(self, result: ActionResult, ctx: ActionContext) -> ActionResult | None:
        t = result.rollback_token or {}
        self.world.services[t["service"]].flags[t["flag"]] = t["previous"]
        for i in t.get("faults", []):
            self.world.faults[i].active = True
        return ActionResult(proposal_id=result.proposal_id, action=self.name, success=True,
                            output=f"flag {t['flag']} restored to {t['previous']}")


def sim_actions(world: SimWorld) -> list[Action]:
    return [cls(world) for cls in (RollbackRelease, ScaleDeployment, RestartDeployment, ToggleFeatureFlag)]


class SimProbe:
    """Verifier probe: reads the world directly, independent of anything the agent said."""

    def __init__(self, world: SimWorld) -> None:
        self.world = world

    def measure(self, check, alert) -> float | None:  # type: ignore[no-untyped-def]
        service = check.service.replace("{{service}}", alert.service)
        if not check.metric:
            return None
        return self.world.metric(service, check.metric)
